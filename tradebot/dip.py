"""Dip-reversal CE signal (5-min NIFTY), added to the good alerts, with an automatic PAPER log (real option prices).

Setup (backtest 1 year, entries 10:30-13:00, up-days: 15 trades, 60-73% wins vs 21-25% for random entries -
a small sample, so this runs as a forward paper test):
  - entry time 10:30-13:00 (the signal candle is the last completed 5-min candle, 10:25-12:55)
  - up-day: NIFTY above yesterday's close
  - one of the 4 candles before closed BELOW the lower Bollinger band (20, 2)
  - the signal candle is green and closes back INSIDE the band
  - Stochastic (5,5,5) %K above %D, and %K was below 30 in those 4 candles
  - RSI (14) rising, and it was below 40 in those 4 candles; MACD bar rising; +DI rising
Paper trade (logged once per signal): buy the good-alert CE at the ask; exit when NIFTY touches the 5-min middle
band (target) or the option falls 5% below the buy price (stop), else at 15:20. 10 lots (man_lots), real charges.
/dip = the log and totals.
"""
import datetime as dt
import json
import os
import time

import pandas as pd

import chart
import strategy as S

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.path.join(HERE, "data", "dip_log.json")
TOKEN = 256265
W0, W1 = dt.time(10, 25), dt.time(12, 55)   # signal candle start times -> entries 10:30-13:00
_cache = {"t": 0.0, "df": None}


def _load():
    try:
        with open(LOG) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"trades": []}


def _save(L):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    tmp = LOG + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(L, fh, indent=1, default=str)
    os.replace(tmp, LOG)


def _rs(x):
    return ("+" if x >= 0 else "-") + "Rs " + f"{abs(x):,.0f}"


def frame(kite, now):
    """Completed 5-min NIFTY candles (last ~6 days) with the indicators; cached 30 s."""
    if _cache["df"] is not None and time.time() - _cache["t"] < 30:
        df = _cache["df"]
    else:
        df = kite.candles(TOKEN, now - dt.timedelta(days=6), now, "5minute")
        _cache.update(t=time.time(), df=df)
    blk = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
    df = df[df.index < blk].copy()          # drop the candle still forming
    if len(df) < 30:
        return None
    cl = df["close"]
    df["mid"] = cl.rolling(20).mean()
    df["lob"] = df["mid"] - 2 * cl.rolling(20).std()
    df["k"], df["d"] = chart.stoch(df["high"], df["low"], cl)
    df["rsi"] = chart.rsi(cl)
    macd = chart.ema(cl, 12) - chart.ema(cl, 26)
    df["hist"] = macd - chart.ema(macd, 9)
    df["adx"], df["pdi"], df["mdi"] = chart.adx(df["high"], df["low"], cl)
    return df


def check(kite, now):
    """The setup on the last completed 5-min candle, or None."""
    if now.weekday() >= 5 or not (dt.time(10, 30) <= now.time() <= dt.time(13, 4)):
        return None
    df = frame(kite, now)
    if df is None:
        return None
    t = df.index[-1]
    if t.date() != now.date() or not (W0 <= t.time() <= W1):
        return None
    prev = df[df.index.date < now.date()]
    if not len(prev):
        return None
    pc = float(prev["close"].iloc[-1])
    c, p4 = df.iloc[-1], df.iloc[-5:-1]
    if p4.index[0].date() != now.date():
        return None
    ok = ((p4["close"] < p4["lob"]).any() and c["close"] > c["open"] and c["close"] > c["lob"]
          and c["k"] > c["d"] and p4["k"].min() < 30 and c["rsi"] > df["rsi"].iloc[-2] and p4["rsi"].min() < 40
          and c["hist"] > df["hist"].iloc[-2] and c["pdi"] > df["pdi"].iloc[-2] and c["close"] > pc)
    if not ok:
        return None
    return dict(candle=t.strftime("%H:%M"), key=t.strftime("%Y-%m-%d %H:%M"), close=float(c["close"]), mid=float(c["mid"]),
                lob=float(c["lob"]), k=float(c["k"]), kmin=float(p4["k"].min()), rsi=float(c["rsi"]), rmin=float(p4["rsi"].min()))


def line(kite, now, best_ce=None, cfg=None):
    """Text for the good alert (empty when there is no setup). Logs the paper trade the first time it is seen."""
    try:
        s = check(kite, now)
    except Exception as e:
        print("dip check failed:", e)
        return ""
    if not s:
        return ""
    new = _log_new(kite, now, s, best_ce, cfg)
    ce = f" | Buy CE {best_ce['strike']}" if best_ce else ""
    return (f"\U0001f4c9\u2192\U0001f4c8 DIP-REVERSAL CE{' (NEW)' if new else ''} - {s['candle']} candle: fell below lower BB, "
            f"green back inside, Stoch {s['kmin']:.0f}\u2192{s['k']:.0f} up, RSI {s['rmin']:.0f}\u2192{s['rsi']:.0f} up{ce}\n"
            f"   Target: NIFTY touches middle BB {s['mid']:,.0f} | Stop: option -5% | paper-tracked (/dip)")


def _log_new(kite, now, s, best_ce, cfg):
    L = _load()
    if any(t["key"] == s["key"] for t in L["trades"]):
        return False
    rec = dict(key=s["key"], time=now.strftime("%Y-%m-%d %H:%M:%S"), nifty=s["close"], mid=s["mid"], status="open")
    if best_ce:
        try:
            q = kite.kc.quote(["NFO:" + best_ce["sym"]])["NFO:" + best_ce["sym"]]
            d = q.get("depth") or {}
            ltp = float(q.get("last_price") or 0)
            ask = float(((d.get("sell") or [{}])[0]).get("price") or 0) or ltp
            lots = int((cfg or {}).get("man_lots") or 10)
            row = kite.instruments()
            row = row[row["tradingsymbol"] == best_ce["sym"]]
            lot = int(row["lot_size"].iloc[0]) if len(row) else 65
            rec.update(sym=best_ce["sym"], entry=ask, qty=lots * lot)
        except Exception as e:
            rec.update(status="no price", note=str(e)[:80])
    else:
        rec.update(status="no CE")
    L["trades"].append(rec)
    _save(L)
    return True


class Tracker:
    """Every few seconds: manage the open dip paper trades (target = middle BB touch, stop = option -5%, 15:20 out)."""
    def __init__(self):
        self.last = 0.0
        self.last_check = 0.0

    def tick(self, cfg, kite, tg, now):
        if time.time() - self.last < 5:
            return
        self.last = time.time()
        if time.time() - self.last_check >= 60 and kite.logged_in():   # log a signal even if no alert went out (e.g. alerts on hold)
            self.last_check = time.time()
            try:
                import greeks
                line(kite, now, greeks.LAST_BEST.get("CE"), cfg)
            except Exception as e:
                print("dip check failed:", e)
        L = _load()
        opn = [t for t in L["trades"] if t.get("status") == "open"]
        if not opn or not kite.logged_in():
            return
        try:
            q = kite.kc.quote(["NSE:NIFTY 50"] + ["NFO:" + t["sym"] for t in opn])
            df = frame(kite, now)
        except Exception as e:
            print("dip tracker failed:", e)
            return
        spot = float((q.get("NSE:NIFTY 50") or {}).get("last_price") or 0)
        mid = float(df["mid"].iloc[-1]) if df is not None else None
        done = []
        for t in opn:
            x = q.get("NFO:" + t["sym"]) or {}
            ltp = float(x.get("last_price") or 0)
            d = x.get("depth") or {}
            bid = float(((d.get("buy") or [{}])[0]).get("price") or 0) or ltp
            if not bid:
                continue
            t["mid_now"] = mid
            why = None
            if now.time() >= dt.time(15, 20) or now.date().isoformat() != t["time"][:10]:
                why = "15:20 close"
            elif bid <= t["entry"] * 0.95:
                why = "stop -5%"
            elif mid and spot >= mid:
                why = "middle BB touched"
            if why:
                gross = (bid - t["entry"]) * t["qty"]
                ch = S.charges(t["entry"] * t["qty"], bid * t["qty"])
                t.update(status="closed", exit=bid, exit_time=now.strftime("%Y-%m-%d %H:%M:%S"), why=why,
                         gross=round(gross), net=round(gross - ch))
                done.append(f"\U0001f4c9\u2192\U0001f4c8 Dip-reversal PAPER result: {t['sym']} {t['entry']:.2f} \u2192 {bid:.2f} ({why}) = "
                            f"{_rs(t['net'])} net")
        _save(L)
        for m in done:
            tg.send(m + "\n" + report_short())


def report_short():
    c = [t for t in _load()["trades"] if t.get("status") == "closed"]
    if not c:
        return "No closed dip-reversal trades yet."
    w = sum(1 for t in c if t["net"] > 0)
    return f"Dip-reversal record: {len(c)} trades, {w} winners ({w * 100 // len(c)}%), total {_rs(sum(t['net'] for t in c))} net"


def report():
    L = _load()["trades"]
    if not L:
        return ("Dip-reversal CE (paper): no signal yet. It is checked with every good alert, 10:30-13:00 on up-days.\n"
                "Setup: a 5-min close below the lower BB, then a green candle back inside, Stoch <30 turning up, RSI <40 turning up.")
    lines = ["Dip-reversal CE - paper log (real option prices):"]
    for t in L[-12:]:
        if t.get("status") == "closed":
            lines.append(f"{t['time'][5:16]} {t['sym']} {t['entry']:.2f}\u2192{t['exit']:.2f} {t['why']} {_rs(t['net'])}")
        elif t.get("status") == "open":
            lines.append(f"{t['time'][5:16]} {t['sym']} bought {t['entry']:.2f} - OPEN (target NIFTY {t.get('mid_now') or t['mid']:,.0f})")
        else:
            lines.append(f"{t['time'][5:16]} signal, not tracked ({t['status']})")
    lines.append(report_short())
    return "\n".join(lines)
