"""T88 paper book: forward test of the "88% trades" from the user's virtual trading (25 trades, 88% wins, 25 Nov - 14 Dec).

Those were the trades where the 4-rule signal was ON, entry was 09:20-12:00 and the contract was not the same-day expiry.
The full-year backtest of these rules LOST money (about -Rs 8 lakh at 10 lots with the +3/-6 exit; option prices
modelled from NIFTY + VIX). This book trades them on LIVE Kite option prices to check that result. Paper only:
it reads Kite data and never places an order.

SIGNAL (checked every minute from t88_first to t88_last on completed bars):
  * trend: t88_align (5) of the 6 checks agree - RSI 5m, MACD 5m, +DI/-DI, close vs 21-EMA, Supertrend, MACD 15m
    (same indicators as the main 4-rule pattern, strategy.py);
  * StochRSI 5m between 40 and 80 in the trade direction;
  * NIFTY moved at least t88_move (10) points in the trade direction over the last 15 minutes;
  * the last 1-min candle closed in the trade direction;
  * one direction per day (the first trade's side), max t88_maxn (5) trades, wait t88_cool (3) min after a loss,
    stop for the day after 3 losses in a row.
TRADE: ATM weekly option, never the contract expiring today, t88_lots lots, bought at LTP + 0.5 slippage.
EXIT, two versions tracked side by side on the same entry:
  A (your style): +t88_target (3) option points, -t88_stop (6) points, or after t88_hold (3) minutes;
  B (wider):      +t88_target2 (5) points,       -t88_stop (6) points, or after t88_hold2 (5) minutes;
  both out by t88_flat (12:15). Sells at LTP - 0.5. Charges at the bot's 2026 rates (strategy.charges).
Results: /t88.
"""
import datetime as dt
import json
import os

import strategy as S

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BOOK = os.path.join(DATA, "t88_paper.json")
LOG = os.path.join(DATA, "t88_signals.csv")
NIFTY_TOKEN = 256265
SLIP = 0.5

DEFAULTS = dict(t88_on=True, t88_lots=10, t88_align=5, t88_move=10.0, t88_target=3.0, t88_stop=6.0, t88_hold=3,
                t88_target2=5.0, t88_hold2=5, t88_maxn=5, t88_cool=3, t88_first="09:20", t88_last="12:00",
                t88_flat="12:15")
VARIANTS = ("A", "B")


def g(cfg, k):
    return cfg.get(k, DEFAULTS[k])


def load():
    try:
        with open(BOOK) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return dict(open=None, closed=[], days={})


def save(B):
    os.makedirs(DATA, exist_ok=True)
    tmp = BOOK + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(B, fh, indent=1)
    os.replace(tmp, BOOK)


def hhmm(s):
    return dt.datetime.strptime(s, "%H:%M").time()


def leg_rules(cfg, v):
    if v == "A":
        return g(cfg, "t88_target"), g(cfg, "t88_stop"), int(g(cfg, "t88_hold"))
    return g(cfg, "t88_target2"), g(cfg, "t88_stop"), int(g(cfg, "t88_hold2"))


def signal(n1, at, cfg):
    """n1 = NIFTY 1-min candles (several days, completed bars only, ending before `at`).
    Returns (side or None, detail text)."""
    c2 = dict(min_align=int(g(cfg, "t88_align")), stoch_low=40, stoch_high=80, first_entry="00:00",
              last_entry="23:59", adx_strong=0)
    ev = S.evaluate(n1, at, c2)
    if ev.get("error"):
        return None, ev["error"]
    today = n1[n1.index.date == at.date()]
    if len(today) < 16:
        return None, "not enough 1-min bars today"
    mv15 = float(today.close.iloc[-1] - today.close.iloc[-16])
    last = today.iloc[-1]
    mv1 = float(last.close - last.open)
    txt = (f"CE {ev['CE']['align']}/6 stoch {ev['CE']['stoch_dir']:.0f} | PE {ev['PE']['align']}/6 stoch "
           f"{ev['PE']['stoch_dir']:.0f} | 15m {mv15:+.1f} | 1m {mv1:+.1f}")
    side = ev.get("dir")
    if not side:
        return None, txt
    s = 1 if side == "CE" else -1
    if s * mv15 < g(cfg, "t88_move"):
        return None, txt + " (15-min move too small)"
    if s * mv1 <= 0:
        return None, txt + " (last 1-min candle against)"
    return side, txt


class Engine:
    def __init__(self):
        self.day, self.hist, self.lot = None, None, 65
        self.last_min, self.last_px = None, 0.0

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
        self.day = today
        B["days"].setdefault(today.isoformat(), dict(n=0, side=None, streak=0, wait=None, note="trading"))
        tg.send(f"\U0001f9ea T88 paper {today:%d %b}: forward test of your 88% trades. Checks "
                f"{g(cfg, 't88_first')}-{g(cfg, 't88_last')}, {g(cfg, 't88_lots')} lots x {self.lot}. "
                f"Exits A +{g(cfg, 't88_target'):g}/-{g(cfg, 't88_stop'):g} pts {g(cfg, 't88_hold')} min, "
                f"B +{g(cfg, 't88_target2'):g}/-{g(cfg, 't88_stop'):g} pts {g(cfg, 't88_hold2')} min.")
        return True

    def tick(self, cfg, kite, tg, now):
        if not g(cfg, "t88_on") or now.weekday() >= 5:
            return
        t = now.time()
        flat = hhmm(g(cfg, "t88_flat"))
        if not (dt.time(9, 16) <= t <= dt.time(15, 29)):
            return
        minute = now.strftime("%H:%M")
        new_min = minute != self.last_min
        B = load()
        if not new_min and not (B.get("open") and now.timestamp() - self.last_px >= 2):
            return
        if not B.get("open") and t > flat:
            return
        if not kite.logged_in():
            return
        self.last_px = now.timestamp()
        if new_min:
            self.last_min = minute
        if self.day != now.date() and not self._start_day(kite, tg, cfg, now.date(), B):
            return
        D = B["days"].setdefault(now.date().isoformat(), dict(n=0, side=None, streak=0, wait=None, note="trading"))
        msgs = []
        p = B.get("open")
        if p:
            self._manage(cfg, kite, now, B, D, p, msgs)
        if new_min and not B.get("open"):
            self._check(cfg, kite, now, B, D, msgs)
        save(B)
        for x in msgs:
            tg.send(x)

    def _manage(self, cfg, kite, now, B, D, p, msgs):
        try:
            ltp = kite.ltp([p["sym"]])[p["sym"]]
        except Exception as e:
            print("t88 ltp failed:", e)
            return
        p["last"] = ltp
        held = (now - dt.datetime.fromisoformat(p["time"])).total_seconds() / 60
        old_day = p["time"][:10] != now.date().isoformat()
        for v in VARIANTS:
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
        if all(p["legs"][v].get("exit") is not None for v in VARIANTS):
            B["closed"].append(p)
            B["open"] = None
            a = p["legs"]["A"]["net"]
            D["streak"] = D["streak"] + 1 if a < 0 else 0
            if a < 0:
                D["wait"] = (dt.datetime.fromisoformat(p["legs"]["A"]["exit_time"])
                             + dt.timedelta(minutes=int(g(cfg, "t88_cool")))).isoformat(timespec="seconds")

    def _check(self, cfg, kite, now, B, D, msgs):
        t = now.time()
        if not (hhmm(g(cfg, "t88_first")) <= t < hhmm(g(cfg, "t88_last"))):
            return
        if D["n"] >= int(g(cfg, "t88_maxn")) or D["streak"] >= 3:
            return
        if D.get("wait") and now < dt.datetime.fromisoformat(D["wait"]):
            return
        today = now.date()
        start = dt.datetime.combine(today, dt.time(9, 15))
        at = now.replace(second=0, microsecond=0)
        c = kite.candles(NIFTY_TOKEN, start, at, "minute")
        c = c[c.index < at]                      # completed bars only
        import pandas as pd
        n1 = pd.concat([self.hist, c]) if self.hist is not None else c
        n1 = n1[~n1.index.duplicated(keep="last")]
        side, txt = signal(n1, pd.Timestamp(at), cfg)
        if not side:
            return
        if D.get("side") and side != D["side"]:
            self._log(now, "signal against today's side", side + " " + txt)
            return
        spot = float(c.close.iloc[-1])
        strike = int(round(spot / 50) * 50)
        o = kite.option(strike, side, today)
        if not o:
            self._log(now, f"no contract {strike}{side}", txt)
            return
        ltp = kite.ltp([o["symbol"]])[o["symbol"]]
        entry = ltp + SLIP
        q = int(g(cfg, "t88_lots")) * self.lot
        B["open"] = dict(sym=o["symbol"], side=side, strike=strike, qty=q, entry=round(entry, 2), last=ltp,
                         time=now.isoformat(timespec="seconds"), spot=spot, signal=txt, legs={v: {} for v in VARIANTS})
        D["n"] += 1
        D["side"] = D.get("side") or side
        msgs.append(f"\U0001f9ea T88 PAPER BUY {o['symbol']} {q} @ {entry:,.2f} | NIFTY {spot:,.1f}\n{txt}\n"
                    f"A: +{g(cfg, 't88_target'):g}/-{g(cfg, 't88_stop'):g} pts, {g(cfg, 't88_hold')} min | "
                    f"B: +{g(cfg, 't88_target2'):g}/-{g(cfg, 't88_stop'):g} pts, {g(cfg, 't88_hold2')} min")
        self._log(now, "BUY " + side, txt)

    def _log(self, now, what, txt):
        new = not os.path.exists(LOG)
        try:
            with open(LOG, "a") as fh:
                if new:
                    fh.write("date,time,result,detail\n")
                fh.write(f"{now.date()},{now:%H:%M},{what},\"{txt}\"\n")
        except OSError:
            pass


def report(cfg):
    B = load()
    out = [f"\U0001f9ea T88 PAPER BOOK ({'ON' if g(cfg, 't88_on') else 'OFF'}) - forward test of your 88% trades",
           f"{g(cfg, 't88_first')}-{g(cfg, 't88_last')} | {g(cfg, 't88_align')}/6 checks + StochRSI 40-80 + 15m move >= "
           f"{g(cfg, 't88_move'):g} + last 1m with you | one side a day, max {g(cfg, 't88_maxn')} | {g(cfg, 't88_lots')} lots",
           "Backtest (1 year, modelled prices): A -Rs 8.1L, B -Rs 7.6L. This book checks it on live prices."]
    p = B.get("open")
    if p:
        out.append(f"OPEN {p['sym']} {p['qty']} @ {p['entry']:,.2f} ({p['time'][11:19]}) -> {p['last']:,.2f}")
    cl = B["closed"]
    if not cl:
        out.append("Closed: none yet")
    for v in VARIANTS:
        tgt, stp, hold = leg_rules(cfg, v)
        legs = [c["legs"][v] for c in cl if c["legs"][v].get("net") is not None]
        if not legs:
            continue
        w = [x for x in legs if x["net"] > 0]
        tot = sum(x["net"] for x in legs)
        out.append(f"{v} (+{tgt:g}/-{stp:g}, {hold} min): {len(legs)} trades, wins {100 * len(w) / len(legs):.0f}%, "
                   f"total Rs {tot:+,.0f}, avg Rs {tot / len(legs):+,.0f}")
    if cl:
        days = sorted({c["time"][:10] for c in cl})
        out.append(f"Since {days[0]} ({len(days)} trading days with trades)")
        for c in cl[-6:]:
            out.append(f"  {c['time'][5:16].replace('T', ' ')} {c['side']} {c['strike']} @ {c['entry']:,.2f}: "
                       f"A Rs {c['legs']['A']['net']:+,.0f} ({c['legs']['A']['why']}), "
                       f"B Rs {c['legs']['B']['net']:+,.0f} ({c['legs']['B']['why']})")
    out.append("Paper only - no real orders. /t88 on | off | reset | lots 10 | target 3 | stop 6 | hold 3 | "
               "target2 5 | hold2 5 | align 5 | move 10")
    return "\n".join(out)
