"""T88 paper book: forward test of the "88% trades" from the user's virtual trading (25 trades, 88% wins, 25 Nov - 14 Dec).

Those were the trades where the 4-rule signal was ON, entry was 09:20-12:00 and the contract was not the same-day expiry.
The full-year backtest of these rules LOST money (about -Rs 8 lakh at 10 lots with the +3/-6 exit; option prices
modelled from NIFTY + VIX). This book trades them on LIVE Kite option prices to check that result. Paper only:
it reads Kite data and never places an order.

SIGNAL (from t88_first to t88_last, on completed bars):
  * trend: t88_align (5) of the 6 checks agree - RSI 5m, MACD 5m, +DI/-DI, close vs 21-EMA, Supertrend, MACD 15m
    (same indicators as the main 4-rule pattern, strategy.py);
  * StochRSI 5m between 40 and 80 in the trade direction;
  * NIFTY moved at least t88_move (10) points in the trade direction over the last 15 minutes;
  * TRIGGER:
      A and B: the last 1-min candle closed in the trade direction (checked once a minute);
      C:       the last 30-SECOND candle closed in the trade direction (checked every 30 s). Kite has no 30-second
               history, so the bot builds these candles itself from the NIFTY price it reads every ~2-3 seconds.
               C can only be forward tested (no backtest possible).
  * one direction per day (the first trade's side), max t88_maxn (5) trades, wait t88_cool (3) min after a loss,
    stop for the day after 3 losses in a row. A/B and C keep separate counts.
TRADE: ATM weekly option, never the contract expiring today, t88_lots lots, bought at LTP + 0.5 slippage.
EXITS:
  A (your style): +t88_target (3) option points, -t88_stop (6) points, or after t88_hold (3) minutes;
  B (wider):      +t88_target2 (5) points,       -t88_stop (6) points, or after t88_hold2 (5) minutes;
                  (A and B share the same entry)
  C (30-s entry): same exit as A;
  all out by t88_flat (12:15). Sells at LTP - 0.5. Charges at the bot's 2026 rates (strategy.charges).
Results: /t88.
"""
import datetime as dt
import json
import os

import pandas as pd

import strategy as S

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BOOK = os.path.join(DATA, "t88_paper.json")
LOG = os.path.join(DATA, "t88_signals.csv")
NIFTY_TOKEN = 256265
SLIP = 0.5

DEFAULTS = dict(t88_on=True, t88_lots=10, t88_align=5, t88_move=10.0, t88_target=3.0, t88_stop=6.0, t88_hold=3,
                t88_target2=5.0, t88_hold2=5, t88_maxn=5, t88_cool=3, t88_first="09:20", t88_last="12:00",
                t88_flat="12:15", t88_c=True)
BOOKS = {"open": ("A", "B"), "openC": ("C",)}       # position slot -> exit versions on that entry
CLOSED = {"open": "closed", "openC": "closedC"}
NAMES = {"A": "A (1-min entry, +{t}/-{s}, {h} min)", "B": "B (1-min entry, +{t}/-{s}, {h} min)",
         "C": "C (30-s entry, +{t}/-{s}, {h} min)"}


def g(cfg, k):
    return cfg.get(k, DEFAULTS[k])


def load():
    try:
        with open(BOOK) as fh:
            B = json.load(fh)
    except (OSError, ValueError):
        B = {}
    for k, v in (("open", None), ("openC", None), ("closed", []), ("closedC", []), ("days", {})):
        B.setdefault(k, v)
    return B


def save(B):
    os.makedirs(DATA, exist_ok=True)
    tmp = BOOK + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(B, fh, indent=1)
    os.replace(tmp, BOOK)


def hhmm(s):
    return dt.datetime.strptime(s, "%H:%M").time()


def leg_rules(cfg, v):
    if v == "B":
        return g(cfg, "t88_target2"), g(cfg, "t88_stop"), int(g(cfg, "t88_hold2"))
    return g(cfg, "t88_target"), g(cfg, "t88_stop"), int(g(cfg, "t88_hold"))


def base_signal(n1, at, cfg):
    """Trend part of the signal (no trigger). n1 = NIFTY 1-min candles over several days, completed bars only.
    Returns (side or None, detail text, last 1-min candle close-open)."""
    c2 = dict(min_align=int(g(cfg, "t88_align")), stoch_low=40, stoch_high=80, first_entry="00:00",
              last_entry="23:59", adx_strong=0)
    ev = S.evaluate(n1, at, c2)
    if ev.get("error"):
        return None, ev["error"], 0.0
    today = n1[n1.index.date == at.date()]
    if len(today) < 16:
        return None, "not enough 1-min bars today", 0.0
    mv15 = float(today.close.iloc[-1] - today.close.iloc[-16])
    last = today.iloc[-1]
    mv1 = float(last.close - last.open)
    txt = (f"CE {ev['CE']['align']}/6 stoch {ev['CE']['stoch_dir']:.0f} | PE {ev['PE']['align']}/6 stoch "
           f"{ev['PE']['stoch_dir']:.0f} | 15m {mv15:+.1f} | 1m {mv1:+.1f}")
    side = ev.get("dir")
    if not side:
        return None, txt, mv1
    if (1 if side == "CE" else -1) * mv15 < g(cfg, "t88_move"):
        return None, txt + " (15-min move too small)", mv1
    return side, txt, mv1


def new_day_state():
    return dict(n=0, side=None, streak=0, wait=None)


class Engine:
    def __init__(self):
        self.day, self.hist, self.lot = None, None, 65
        self.last_min, self.last_px, self.last_spot = None, 0.0, 0.0
        self.base = (None, "", 0.0)             # trend signal of the latest completed minute
        self.c30 = None                         # 30-second candle being built

    def _start_day(self, kite, tg, cfg, today, B):
        try:
            self.hist = kite.candles(NIFTY_TOKEN, today - dt.timedelta(days=8), dt.datetime.combine(today, dt.time(9, 0)),
                                     "minute")
            inst = kite.instruments()
            if "lot_size" in inst:
                exps = sorted(e for e in inst["expiry"].unique() if e >= today)
                self.lot = int(inst[inst["expiry"] == exps[0]]["lot_size"].iloc[0])
        except Exception as e:
            print("t88: day start failed:", e)
            return False
        self.day, self.base, self.c30 = today, (None, "", 0.0), None
        B["days"].setdefault(today.isoformat(), dict(AB=new_day_state(), C=new_day_state()))
        tg.send(f"\U0001f9ea T88 paper {today:%d %b}: forward test of your 88% trades. Checks "
                f"{g(cfg, 't88_first')}-{g(cfg, 't88_last')}, {g(cfg, 't88_lots')} lots x {self.lot}. "
                f"A/B enter on a 1-min candle, C on a 30-second candle"
                + ("" if g(cfg, "t88_c") else " (C is off)") + ".")
        return True

    # ---- 30-second candles from the live NIFTY price ----
    def _sample(self, kite, now):
        """Adds the current NIFTY price to the 30-second candle; returns the candle that just completed or None."""
        try:
            px = float(kite.kc.ltp(["NSE:NIFTY 50"])["NSE:NIFTY 50"]["last_price"])
        except Exception as e:
            print("t88: nifty ltp failed:", e)
            return None
        self.last_spot = px
        b = now.replace(second=0 if now.second < 30 else 30, microsecond=0)
        done = None
        if self.c30 and self.c30["t"] != b:
            done = self.c30
            if (b - done["t"]).total_seconds() > 30 or done["n"] < 3:
                done = None                      # gap (bot busy / restarted) or too few prices: not a usable candle
        if not self.c30 or self.c30["t"] != b:
            self.c30 = dict(t=b, o=px, h=px, l=px, c=px, n=1)
        else:
            c = self.c30
            c.update(h=max(c["h"], px), l=min(c["l"], px), c=px, n=c["n"] + 1)
        return done

    def tick(self, cfg, kite, tg, now):
        if not g(cfg, "t88_on") or now.weekday() >= 5:
            return
        t = now.time()
        if not (dt.time(9, 16) <= t <= dt.time(15, 29)):
            return
        flat = hhmm(g(cfg, "t88_flat"))
        first, last = hhmm(g(cfg, "t88_first")), hhmm(g(cfg, "t88_last"))
        minute = now.strftime("%H:%M")
        new_min = minute != self.last_min
        B = load()
        busy = B.get("open") or B.get("openC")
        sampling = bool(g(cfg, "t88_c")) and dt.time(9, 19) <= t < last
        if not new_min and not ((busy or sampling) and now.timestamp() - self.last_px >= 2):
            return
        if not busy and t > flat:
            return
        if not kite.logged_in():
            return
        self.last_px = now.timestamp()
        if new_min:
            self.last_min = minute
        if self.day != now.date() and not self._start_day(kite, tg, cfg, now.date(), B):
            return
        D = B["days"].setdefault(now.date().isoformat(), dict(AB=new_day_state(), C=new_day_state()))
        msgs = []
        for slot in BOOKS:
            if B.get(slot):
                self._manage(cfg, kite, now, B, D, slot, msgs)
        done30 = self._sample(kite, now) if sampling else None
        if new_min and first <= t < last:
            self._update_base(cfg, kite, now)
            side, txt, mv1 = self.base
            if side and (1 if side == "CE" else -1) * mv1 > 0 and not B.get("open"):
                self._enter(cfg, kite, now, B, D, "open", side, txt, msgs)
        if done30 and first <= t < last and not B.get("openC"):
            side, txt, _ = self.base
            m30 = done30["c"] - done30["o"]
            if side and (1 if side == "CE" else -1) * m30 > 0:
                self._enter(cfg, kite, now, B, D, "openC", side,
                            txt + f" | 30s {done30['t']:%H:%M:%S} {m30:+.1f}", msgs)
        save(B)
        for x in msgs:
            tg.send(x)

    def _update_base(self, cfg, kite, now):
        at = now.replace(second=0, microsecond=0)
        try:
            c = kite.candles(NIFTY_TOKEN, dt.datetime.combine(now.date(), dt.time(9, 15)), at, "minute")
        except Exception as e:
            print("t88: candles failed:", e)
            return
        c = c[c.index < at]                      # completed bars only
        n1 = pd.concat([self.hist, c]) if self.hist is not None else c
        n1 = n1[~n1.index.duplicated(keep="last")]
        self.base = base_signal(n1, pd.Timestamp(at), cfg)
        if len(c):
            self.last_spot = float(c.close.iloc[-1])

    def _enter(self, cfg, kite, now, B, D, slot, side, txt, msgs):
        st = D.setdefault("AB" if slot == "open" else "C", new_day_state())
        if st["n"] >= int(g(cfg, "t88_maxn")) or st["streak"] >= 3:
            return
        if st.get("wait") and now < dt.datetime.fromisoformat(st["wait"]):
            return
        if st.get("side") and side != st["side"]:
            self._log(now, slot, "signal against today's side", side + " " + txt)
            return
        try:
            spot = float(kite.kc.ltp(["NSE:NIFTY 50"])["NSE:NIFTY 50"]["last_price"])
        except Exception:
            spot = self.last_spot
        strike = int(round(spot / 50) * 50)
        o = kite.option(strike, side, now.date())
        if not o:
            self._log(now, slot, f"no contract {strike}{side}", txt)
            return
        ltp = kite.ltp([o["symbol"]])[o["symbol"]]
        entry = ltp + SLIP
        q = int(g(cfg, "t88_lots")) * self.lot
        vers = BOOKS[slot]
        B[slot] = dict(sym=o["symbol"], side=side, strike=strike, qty=q, entry=round(entry, 2), last=ltp,
                       time=now.isoformat(timespec="seconds"), spot=spot, signal=txt, legs={v: {} for v in vers})
        st["n"] += 1
        st["side"] = st.get("side") or side
        rules = " | ".join(f"{v}: +{leg_rules(cfg, v)[0]:g}/-{leg_rules(cfg, v)[1]:g} pts, {leg_rules(cfg, v)[2]} min"
                           for v in vers)
        msgs.append(f"\U0001f9ea T88 {'/'.join(vers)} PAPER BUY {o['symbol']} {q} @ {entry:,.2f} | NIFTY {spot:,.1f}\n"
                    f"{txt}\n{rules}")
        self._log(now, slot, "BUY " + side, txt)

    def _manage(self, cfg, kite, now, B, D, slot, msgs):
        p = B[slot]
        try:
            ltp = kite.ltp([p["sym"]])[p["sym"]]
        except Exception as e:
            print("t88 ltp failed:", e)
            return
        p["last"] = ltp
        held = (now - dt.datetime.fromisoformat(p["time"])).total_seconds() / 60
        old_day = p["time"][:10] != now.date().isoformat()
        for v in BOOKS[slot]:
            L = p["legs"][v]
            if L.get("exit") is not None:
                continue
            tgt, stp, hold = leg_rules(cfg, v)
            why = None
            if old_day:
                why = "left open from an earlier day (bot was off)"
            elif ltp >= p["entry"] + tgt:
                why = f"target +{tgt:g}"
            elif ltp <= p["entry"] - stp:
                why = f"stop -{stp:g}"
            elif held >= hold:
                why = f"time {hold} min"
            elif now.time() >= hhmm(g(cfg, "t88_flat")):
                why = "flat " + g(cfg, "t88_flat")
            if why:
                sell = ltp - SLIP
                q = p["qty"]
                net = (sell - p["entry"]) * q - S.charges(p["entry"] * q, sell * q)
                L.update(exit=round(sell, 2), exit_time=now.isoformat(timespec="seconds"), why=why, net=round(net))
                msgs.append(f"\U0001f9ea T88 {v} SELL {p['sym']} @ {sell:,.2f} ({why}) {sell - p['entry']:+.2f} pts = "
                            f"Rs {net:+,.0f} after charges")
        if all(p["legs"][v].get("exit") is not None for v in BOOKS[slot]):
            B[CLOSED[slot]].append(p)
            B[slot] = None
            lead = BOOKS[slot][0]
            st = D.setdefault("AB" if slot == "open" else "C", new_day_state())
            net = p["legs"][lead]["net"]
            st["streak"] = st["streak"] + 1 if net < 0 else 0
            if net < 0:
                st["wait"] = (dt.datetime.fromisoformat(p["legs"][lead]["exit_time"])
                              + dt.timedelta(minutes=int(g(cfg, "t88_cool")))).isoformat(timespec="seconds")

    def _log(self, now, slot, what, txt):
        new = not os.path.exists(LOG)
        try:
            with open(LOG, "a") as fh:
                if new:
                    fh.write("date,time,book,result,detail\n")
                fh.write(f"{now.date()},{now:%H:%M:%S},{'/'.join(BOOKS[slot])},{what},\"{txt}\"\n")
        except OSError:
            pass


def report(cfg):
    B = load()
    out = [f"\U0001f9ea T88 PAPER BOOK ({'ON' if g(cfg, 't88_on') else 'OFF'}) - forward test of your 88% trades",
           f"{g(cfg, 't88_first')}-{g(cfg, 't88_last')} | {g(cfg, 't88_align')}/6 checks + StochRSI 40-80 + 15m move >= "
           f"{g(cfg, 't88_move'):g} | one side a day, max {g(cfg, 't88_maxn')} | {g(cfg, 't88_lots')} lots | "
           f"C (30-s entry) {'on' if g(cfg, 't88_c') else 'off'}",
           "Backtest (1 year, modelled prices): A -Rs 8.1L, B -Rs 7.6L, C cannot be backtested. Live prices decide."]
    for slot in BOOKS:
        p = B.get(slot)
        if p:
            out.append(f"OPEN {'/'.join(BOOKS[slot])} {p['sym']} {p['qty']} @ {p['entry']:,.2f} ({p['time'][11:19]}) "
                       f"-> {p['last']:,.2f}")
    allc = B["closed"] + B["closedC"]
    if not allc:
        out.append("Closed: none yet")
    for slot in BOOKS:
        for v in BOOKS[slot]:
            tgt, stp, hold = leg_rules(cfg, v)
            legs = [c["legs"][v] for c in B[CLOSED[slot]] if c["legs"][v].get("net") is not None]
            if not legs:
                continue
            w = [x for x in legs if x["net"] > 0]
            tot = sum(x["net"] for x in legs)
            out.append(f"{NAMES[v].format(t=f'{tgt:g}', s=f'{stp:g}', h=hold)}: {len(legs)} trades, "
                       f"wins {100 * len(w) / len(legs):.0f}%, total Rs {tot:+,.0f}, avg Rs {tot / len(legs):+,.0f}")
    if allc:
        days = sorted({c["time"][:10] for c in allc})
        out.append(f"Since {days[0]} ({len(days)} trading days with trades). Latest:")
        for c in sorted(allc, key=lambda c: c["time"])[-6:]:
            legs = ", ".join(f"{v} Rs {L['net']:+,.0f} ({L['why']})" for v, L in c["legs"].items())
            out.append(f"  {c['time'][5:19].replace('T', ' ')} {c['side']} {c['strike']} @ {c['entry']:,.2f}: {legs}")
    out.append("Paper only - no real orders. /t88 on | off | reset | c on | c off | lots 10 | target 3 | stop 6 | "
               "hold 3 | target2 5 | hold2 5 | align 5 | move 10")
    return "\n".join(out)
