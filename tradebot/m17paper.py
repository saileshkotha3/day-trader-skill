"""M17 paper trading: NIFTY 30-min "minute-17" options rule, IMPROVED version.

Runs inside the bot every minute on weekdays while m17_on is true. Paper only: it reads Kite data and never
places an order.
CHECK at minute 17 of each 30-min candle anchored at 09:15, from m17_first (10:32: no trade before 10:15) to 15:02.
SIGNAL:
  * CALL if all three are up: the 30-min candle so far (NIFTY now > candle open), its first 15 minutes, and the
    last 1-min candle. PUT if all three are down.
  * NIFTY must have moved at least m17_min_move points (10) in the candle so far.
SKIP the whole day:
  * on the weekly expiry day;
  * when the previous day's India VIX closed inside m17_vix_skip (16-18).
TRADE: buy the ATM weekly option (m17_lots lots, default 10) at its live price. One position at a time.
EXIT:
  * stop m17_stop% (3) under the buy price;
  * once the option is up m17_trail_start% (10), the stop trails m17_trail% (5) under the highest price;
  * time exit m17_hold minutes (60) after the 30-min candle ends;
  * always out at 15:15.
Results: /m17.  The same rules are backtested by /m17test (m17_backtest.py).
"""
import datetime as dt
import json
import os

from m17_backtest import charges, CONFIG as BT

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BOOK = os.path.join(DATA, "m17_paper.json")
LOG = os.path.join(DATA, "m17_signals.csv")
NIFTY_TOKEN, VIX_TOKEN = 256265, 264969

DEFAULTS = dict(m17_on=True, m17_lots=10, m17_first="10:32", m17_min_move=10.0, m17_stop=3.0, m17_trail_start=10.0,
                m17_trail=5.0, m17_hold=60, m17_vix_skip="16-18")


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


def mins(t):
    return t.hour * 60 + t.minute


def hm(m):
    return "%02d:%02d" % (m // 60, m % 60)


class Engine:
    def __init__(self):
        self.day, self.day_ok, self.day_note, self.lot = None, False, "", 65
        self.last_min, self.last_px = None, 0.0

    # ---- once a day: expiry day? VIX band? ----
    def _start_day(self, cfg, kite, tg, today, B):
        self.day, self.day_ok = today, False
        try:
            inst = kite.instruments()
            exps = sorted(e for e in inst["expiry"].unique() if e >= today)
            if "lot_size" in inst:
                self.lot = int(inst[inst["expiry"] == exps[0]]["lot_size"].iloc[0])
            if exps and exps[0] == today:
                self.day_note = "skipped: weekly expiry day"
            else:
                v = kite.candles(VIX_TOKEN, today - dt.timedelta(days=10), today - dt.timedelta(days=1), "day")
                pv = float(v["close"].iloc[-1]) if len(v) else None
                band = str(g(cfg, "m17_vix_skip") or "").strip().lower()
                lo, hi = (float(x) for x in band.split("-")) if band not in ("", "none", "off") else (0, 0)
                if pv is not None and lo <= pv < hi:
                    self.day_note = f"skipped: India VIX closed {pv:.2f} yesterday (rule skips {lo:g}-{hi:g})"
                else:
                    self.day_ok = True
                    self.day_note = f"trading: VIX {pv:.2f}" if pv is not None else "trading (VIX not read)"
        except Exception as e:
            self.day, self.day_note = None, f"start failed: {e}"  # retried next minute
            print("m17: day start failed:", e)
            return
        B["days"][today.isoformat()] = self.day_note
        tg.send(f"\U0001f4c8 M17 paper {today:%d %b}: {self.day_note}. Checks {g(cfg, 'm17_first')}-15:02, "
                f"{g(cfg, 'm17_lots')} lots x {self.lot}.")

    def tick(self, cfg, kite, tg, now):
        if not g(cfg, "m17_on") or now.weekday() >= 5:
            return
        t = now.time()
        if not (dt.time(9, 16) <= t <= dt.time(15, 29)):
            return
        minute = now.strftime("%H:%M")
        new_min = minute != self.last_min
        B = load()
        # open position: price checked every ~5 seconds (closer to a real stop order); new signals once a minute
        if not new_min and not (B.get("open") and now.timestamp() - self.last_px >= 5):
            return
        if not kite.logged_in():
            return
        self.last_px = now.timestamp()
        if new_min:
            self.last_min = minute
        if new_min and self.day != now.date():
            self._start_day(cfg, kite, tg, now.date(), B)
            save(B)
        msgs = []
        m = mins(t)
        # 1. manage the open position
        p = B.get("open")
        if p:
            try:
                ltp = kite.ltp([p["sym"]])[p["sym"]]
            except Exception as e:
                if new_min:
                    print("m17 ltp failed:", e)
                ltp = None
            if ltp:
                p["last"], p["peak"] = ltp, max(p["peak"], ltp)
                if p["peak"] >= p["entry"] * (1 + g(cfg, "m17_trail_start") / 100):
                    p["stop"] = max(p["stop"], p["peak"] * (1 - g(cfg, "m17_trail") / 100))
                why = None
                if ltp <= p["stop"]:
                    why = "trailing stop" if p["stop"] > p["entry"] * (1 - g(cfg, "m17_stop") / 100) + 1e-9 else "stop -%g%%" % g(cfg, "m17_stop")
                elif p["time"][:10] != now.date().isoformat():
                    why = "left open from an earlier day (bot was off)"
                elif m >= min(p["end"], 15 * 60 + 15):
                    why = "time (15:15)" if m >= 15 * 60 + 15 else "time (30-min candle + %d min)" % g(cfg, "m17_hold")
                if why:
                    q = p["qty"]
                    pnl = (ltp - p["entry"]) * q - charges(p["entry"], ltp, q, BT)
                    B["closed"].append(dict(p, exit=ltp, exit_time=now.isoformat(timespec="minutes"), why=why,
                                            pct=round(100 * (ltp / p["entry"] - 1), 2), pnl=round(pnl)))
                    B["open"] = None
                    msgs.append(f"\U0001f4dd M17 PAPER SELL {p['sym']} {q} @ {ltp:,.2f} ({why}) "
                                f"{100 * (ltp / p['entry'] - 1):+.1f}% = Rs {pnl:+,.0f} after charges")
        # 2. minute-17 check
        first = mins(dt.datetime.strptime(g(cfg, "m17_first"), "%H:%M").time())
        s0 = 555 + ((m - 555) // 30) * 30           # start of the current 30-min candle
        if new_min and self.day_ok and m == s0 + 17 and first <= m <= 15 * 60 + 2:
            self._check(cfg, kite, now, s0, B, msgs)
        save(B)
        for x in msgs:
            tg.send(x)

    def _check(self, cfg, kite, now, s0, B, msgs):
        today = now.date()
        c = kite.candles(NIFTY_TOKEN, dt.datetime.combine(today, dt.time(9, 15)), now, "minute")
        c.index = [i.strftime("%H:%M") for i in c.index]
        chk = s0 + 17
        try:
            o30, now_px = c.loc[hm(s0), "open"], c.loc[hm(chk - 1), "close"]
            h15 = c.loc[hm(s0 + 14), "close"] > c.loc[hm(s0), "open"], c.loc[hm(s0 + 14), "close"] < c.loc[hm(s0), "open"]
            m1 = c.loc[hm(chk - 1), "close"] - c.loc[hm(chk - 1), "open"]
        except KeyError:
            self._log(now, "no candles", "")
            return
        move = now_px - o30
        up = move > 0 and h15[0] and m1 > 0
        dn = move < 0 and h15[1] and m1 < 0
        txt = (f"30m {move:+.1f} pts, 15m {'up' if h15[0] else 'down' if h15[1] else 'flat'}, "
               f"1m {m1:+.1f}")
        if not (up or dn):
            self._log(now, "no signal", txt)
            return
        if abs(move) < g(cfg, "m17_min_move"):
            self._log(now, "move too small", txt)
            return
        if B.get("open"):
            self._log(now, "signal, position already open", txt)
            return
        side = "CE" if up else "PE"
        spot = kite.kc.ltp(["NSE:NIFTY 50"])["NSE:NIFTY 50"]["last_price"]
        strike = int(round(spot / 50) * 50)
        o = kite.option(strike, side, today)
        if not o:
            self._log(now, f"no contract {strike}{side}", txt)
            return
        ltp = kite.ltp([o["symbol"]])[o["symbol"]]
        q = int(g(cfg, "m17_lots")) * self.lot
        stop = ltp * (1 - g(cfg, "m17_stop") / 100)
        B["open"] = dict(sym=o["symbol"], side=side, strike=strike, qty=q, entry=ltp, peak=ltp, last=ltp, stop=stop,
                         time=now.isoformat(timespec="minutes"), end=s0 + 30 + int(g(cfg, "m17_hold")), spot=spot, signal=txt)
        msgs.append(f"\U0001f4dd M17 PAPER BUY {o['symbol']} {q} @ {ltp:,.2f} = Rs {q * ltp:,.0f} | NIFTY {spot:,.1f}: {txt}\n"
                    f"Stop {stop:,.2f} (-{g(cfg, 'm17_stop'):g}%); from +{g(cfg, 'm17_trail_start'):g}% the stop trails "
                    f"{g(cfg, 'm17_trail'):g}% under the top; latest exit {hm(min(s0 + 30 + int(g(cfg, 'm17_hold')), 915))}")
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
    out = [f"\U0001f4c8 M17 PAPER BOOK ({'ON' if g(cfg, 'm17_on') else 'OFF'}) - NIFTY minute-17 options, improved rules",
           f"Checks {g(cfg, 'm17_first')}-15:02 | move >= {g(cfg, 'm17_min_move'):g} pts | stop -{g(cfg, 'm17_stop'):g}% | "
           f"trail {g(cfg, 'm17_trail'):g}% from +{g(cfg, 'm17_trail_start'):g}% | skip expiry day + VIX {g(cfg, 'm17_vix_skip')} | "
           f"{g(cfg, 'm17_lots')} lots"]
    if B["days"]:
        d = sorted(B["days"])[-1]
        out.append(f"Today ({d}): {B['days'][d]}")
    p = B.get("open")
    if p:
        out.append(f"OPEN {p['sym']} {p['qty']} @ {p['entry']:,.2f} ({p['time'][11:16]}) -> {p['last']:,.2f} "
                   f"{100 * (p['last'] / p['entry'] - 1):+.1f}% | top {p['peak']:,.2f}, stop {p['stop']:,.2f}")
    cl = B["closed"]
    if cl:
        w = [c for c in cl if c["pnl"] > 0]
        tot = sum(c["pnl"] for c in cl)
        days = sorted({c["time"][:10] for c in cl})
        out.append(f"Closed {len(cl)} trades on {len(days)} days since {days[0]}: wins {100 * len(w) / len(cl):.0f}%, "
                   f"total Rs {tot:+,.0f} after charges"
                   + (f" | avg win Rs {sum(c['pnl'] for c in w) / len(w):,.0f}" if w else "")
                   + (f", avg loss Rs {sum(c['pnl'] for c in cl if c['pnl'] <= 0) / max(1, len(cl) - len(w)):,.0f}" if len(w) < len(cl) else ""))
        mo = {}
        for c in cl:
            mo[c["time"][:7]] = mo.get(c["time"][:7], 0) + c["pnl"]
        out.append("By month: " + " | ".join(f"{k}: Rs {v:+,.0f}" for k, v in mo.items()))
        for c in cl[-8:]:
            out.append(f"  {c['time'][5:16].replace('T', ' ')} {c['side']} {c['strike']} {c['pct']:+.1f}% Rs {c['pnl']:+,.0f} ({c['why']})")
    else:
        out.append("Closed: none yet")
    out.append("Paper only - no real orders. /m17 on | off | reset | lots 10 | stop 3 | trail 5 | trailstart 10 | move 10 | vix 16-18 | vix none")
    return "\n".join(out)
