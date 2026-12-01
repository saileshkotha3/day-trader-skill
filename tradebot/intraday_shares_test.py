#!/usr/bin/env python3
"""Our F&O intraday rules applied to NIFTY 50 SHARES (intraday / MIS), held for hours, not days.
Run on the PC after Kite login:   python intraday_shares_test.py      (about 3-5 minutes)

Day type per stock (decided before the open, like our CALL/PUT day):
  CALL = stock's previous close above its 20-day average AND market CALL day (NIFTY above its 20-day avg
         and >= 50% of the NIFTY 50 stocks above theirs)  -> only BUY the shares
  PUT  = stock below its 20-day average AND market PUT day                                -> only SHORT (MIS)
Entries (same as the bot):
  CALL: 15m close > EMA21 and MACD hist > 0 or rising; 5m dip to BB-mid/EMA21 in last 6 bars, close > EMA21,
        Stoch(5,5,5) %K crosses above %D from below 50 -> buy when price breaks that 5m bar's high (within 15 min)
  PUT : 3m/5m/15m bearish (close < BB mid & EMA21, MACD hist < 0, -DI > +DI), 1m ADX > 25 with -DI > +DI,
        Stoch(5,3,3) bounce 50-90 under BB mid & EMA21, no upper-band touch in 15 bars, %K crosses below %D
        -> short at the next 1m open
  09:30-14:30, first signal per stock per day per side.
Exits: stop (% of price), trailing stop after the same % in profit, max hold (60 / 120 min / end of day), flat 15:15.
Costs 0.08% round trip (brokerage, STT, exchange, GST, stamp, small slippage).
Reads data only - places no orders. Result -> printed, Excel, Telegram.
"""
import io, os, sys, time
import numpy as np
import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from backtest import load_cfg
from kite_io import Kite

LIST_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty50list.csv"
NIFTY_TOKEN, COST = 256265, 0.08


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def macdh(c):
    m = ema(c, 12) - ema(c, 26)
    return m - ema(m, 9)


def dmi(x):
    h, l, c = x.high, x.low, x.close
    up, dn = h.diff(), -l.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=c.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=c.index)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
    p = 100 * pdm.ewm(alpha=1 / 14, adjust=False).mean() / atr
    m = 100 * mdm.ewm(alpha=1 / 14, adjust=False).mean() / atr
    return p, m, (100 * (p - m).abs() / (p + m)).ewm(alpha=1 / 14, adjust=False).mean()


def rs(d, m):
    x = d.resample(f"{m}min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    x.index = x.index + pd.Timedelta(minutes=m)  # stamp = time the bar is complete
    return x


def on_1m(series_at_close, idx):
    return series_at_close.reindex(idx, method="ffill").fillna(False).values


def signals(d):
    """Vectorised CALL (long) and PUT (short) entries on one stock's 1m bars. Returns two lists of (i, trigger)."""
    idx = d.index
    O, H, L, C = d.open.values, d.high.values, d.low.values, d.close.values
    tod = idx.hour * 60 + idx.minute
    day = idx.normalize()
    # ---- PUT (failed rally) on 1m, evaluated at bar close -> enter next bar
    c = d.close
    mid = c.rolling(20).mean()
    ub = (mid + 2 * c.rolling(20).std()).values
    ll, hh = d.low.rolling(5).min(), d.high.rolling(5).max()
    K = ((c - ll) / (hh - ll) * 100).rolling(3).mean()
    Dd = K.rolling(3).mean()
    p1, m1, a1 = dmi(d)
    bear = {}
    for m in (3, 5, 15):
        x = rs(d, m)
        p, mm, _ = dmi(x)
        b = (x.close < x.close.rolling(20).mean()) & (x.close < ema(x.close, 21)) & (macdh(x.close) < 0) & (mm > p)
        bear[m] = on_1m(b, idx + pd.Timedelta(minutes=1))
    e21 = ema(c, 21).values
    Kv, Dv, MID = K.values, Dd.values, mid.values
    cross_dn = np.r_[False, (Kv[:-1] > Dv[:-1]) & (Kv[1:] <= Dv[1:])]
    kprev = np.r_[np.nan, Kv[:-1]]
    touched = pd.Series(H >= ub, index=idx).rolling(16).max().fillna(1).astype(bool).values
    put_ok = (cross_dn & (kprev >= 50) & (kprev <= 90) & (C < MID) & (C < e21) & ~touched &
              (a1.values > 25) & (m1.values > p1.values) & bear[3] & bear[5] & bear[15] &
              (tod >= 570) & (tod <= 870))
    puts = [(i + 1, None) for i in np.where(put_ok)[0] if i + 1 < len(C) and day[i + 1] == day[i]]
    # ---- CALL (dip held) on 5m, evaluated at 5m close -> buy on break of that bar's high within 15 min
    x5 = rs(d, 5)
    x15 = rs(d, 15)
    c5 = x5.close
    e5, m5 = ema(c5, 21), c5.rolling(20).mean()
    k5l, k5h = x5.low.rolling(5).min(), x5.high.rolling(5).max()
    K5 = ((c5 - k5l) / (k5h - k5l) * 100).rolling(5).mean()
    D5 = K5.rolling(5).mean()
    h15 = macdh(x15.close)
    up15 = ((x15.close > ema(x15.close, 21)) & ((h15 > 0) | (h15 > h15.shift()))).reindex(x5.index, method="ffill").fillna(False)
    dip = (x5.low <= np.maximum(m5, e5) * 1.0005).rolling(6).max().fillna(0).astype(bool)
    sig5 = (K5 > D5) & (K5.shift() <= D5.shift()) & (K5.shift() < 50) & dip & (c5 > e5) & up15
    pos = {t: i for i, t in enumerate(idx)}
    calls = []
    for t in sig5[sig5].index:
        if not (570 <= t.hour * 60 + t.minute <= 870) or t not in pos:
            continue
        i, trig = pos[t], x5.high[t]
        for j in range(i, min(i + 15, len(C))):
            if day[j] != day[i]:
                break
            if H[j] > trig:
                calls.append((j, trig))
                break
    return calls, puts


def trade(d, j, trig, side, stop_pct, maxhold):
    O, H, L, C = d.open.values, d.high.values, d.low.values, d.close.values
    idx = d.index
    s = 1 if side == "long" else -1
    e = max(O[j], trig) if (side == "long" and trig) else O[j]
    best, stop = 0.0, -stop_pct
    for k in range(j, len(C)):
        t = idx[k].hour * 60 + idx[k].minute
        if idx[k].normalize() != idx[j].normalize() or t >= 915 or (maxhold and k - j >= maxhold):
            return s * (C[k - 1] / e - 1) * 100 - COST, k - j
        worst = s * ((L[k] if s > 0 else H[k]) / e - 1) * 100
        fav = s * ((H[k] if s > 0 else L[k]) / e - 1) * 100
        if worst <= stop:
            return stop - COST, k - j
        best = max(best, fav)
        if best >= stop_pct:
            stop = max(stop, best - stop_pct)
    return s * (C[-1] / e - 1) * 100 - COST, len(C) - j


def main():
    cfg = load_cfg()
    kite = Kite(cfg)
    if not kite.logged_in():
        sys.exit("Kite not logged in - tap Login in Telegram first.")
    r = requests.get(LIST_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    syms = [s.strip() for s in pd.read_csv(io.StringIO(r.text))["Symbol"]]
    inst = pd.DataFrame(kite.kc.instruments("NSE"))
    tok = dict(zip(inst.tradingsymbol, inst.instrument_token))
    now = pd.Timestamp.now()
    start1m = (now - pd.Timedelta(days=58)).normalize() + pd.Timedelta(hours=9, minutes=15)
    print(f"NIFTY 50: {len(syms)} stocks. Downloading ~2 months of 1-minute data + daily history...")
    daily, minute = {}, {}
    for n, s in enumerate(syms, 1):
        if s not in tok:
            continue
        try:
            dd = kite.candles(int(tok[s]), now - pd.Timedelta(days=200), now, interval="day")
            mm = kite.candles(int(tok[s]), start1m, now)
            daily[s] = dd[~dd.index.duplicated(keep="last")]
            minute[s] = mm[~mm.index.duplicated(keep="last")]
        except Exception as e:
            print("  skip", s, e)
        time.sleep(0.4)
        if n % 10 == 0:
            print(f"  {n}/{len(syms)}")
    nifty = kite.candles(NIFTY_TOKEN, now - pd.Timedelta(days=200), now, interval="day")
    nifty = nifty[~nifty.index.duplicated(keep="last")]
    closes = pd.DataFrame({s: x.close for s, x in daily.items()})
    breadth = (closes > closes.rolling(20).mean()).sum(axis=1) / closes.notna().sum(axis=1) * 100
    mkt_call = ((nifty.close > nifty.close.rolling(20).mean()).reindex(breadth.index).fillna(False) & (breadth >= 50)).shift(1)
    mkt_put = ((nifty.close < nifty.close.rolling(20).mean()).reindex(breadth.index).fillna(False) & (breadth < 50)).shift(1)
    rows = []
    variants = [(0.5, 60), (0.5, 120), (0.5, 0), (0.8, 120), (0.8, 0)]
    for s, d in minute.items():
        if len(d) < 3000 or s not in daily:
            continue
        x = daily[s]
        st_call = (x.close > x.close.rolling(20).mean()).shift(1)   # decided before the open
        calls, puts = signals(d)
        for side, lst in (("long", calls), ("short", puts)):
            seen = set()
            for j, trig in lst:
                day = d.index[j].normalize()
                if day in seen:
                    continue
                stock_ok = bool(st_call.get(day, False)) if side == "long" else (not bool(st_call.get(day, True)))
                mkt_ok = bool((mkt_call if side == "long" else mkt_put).get(day, False))
                seen.add(day)
                for stop_pct, hold in variants:
                    r, mins = trade(d, j, trig, side, stop_pct, hold)
                    rows.append({"stock": s, "time": d.index[j], "side": side, "stock_daytype_ok": stock_ok,
                                 "market_daytype_ok": mkt_ok, "stop_pct": stop_pct,
                                 "max_hold": f"{hold} min" if hold else "till 15:15", "net_pct": round(r, 3), "minutes": mins})
    R = pd.DataFrame(rows)
    R["filter"] = np.select([R.stock_daytype_ok & R.market_daytype_ok, R.stock_daytype_ok], ["stock + market day type", "stock day type only"], "no day-type filter")
    lines = []
    for filt in ["stock + market day type", "stock day type only", "no day-type filter"]:
        sub = R if filt == "no day-type filter" else (R[R["filter"] == filt] if filt == "stock + market day type" else R[R.stock_daytype_ok])
        g = sub.groupby(["side", "stop_pct", "max_hold"]).agg(trades=("net_pct", "size"), win=("net_pct", lambda v: (v > 0).mean() * 100),
                                                             avg=("net_pct", "mean"), mins=("minutes", "mean")).round(3)
        lines.append(f"\n== {filt}")
        for (side, sp, mh), r in g.iterrows():
            lines.append(f"{side:5} stop {sp}% hold {mh:10}: {int(r.trades):3} tr, win {r.win:.0f}%, avg {r.avg:+.3f}% "
                         f"(Rs {r.avg * 1000:+.0f} per Rs 1L), {r.mins:.0f} min")
    out = os.path.join(HERE, "data", "intraday_shares_test.xlsx")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    R.to_excel(out, index=False)
    text = ("Intraday SHARES test (NIFTY 50, last ~2 months, our F&O rules, 0.08% costs)" + "\n".join(lines)
            + f"\n\nStocks: {len(minute)}, days: {R.time.dt.normalize().nunique() if len(R) else 0}")
    print(text + f"\n\nSaved: {out}")
    try:
        base = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}"
        for chat in cfg.get("telegram_chat_ids", []):
            requests.post(base + "/sendMessage", data={"chat_id": chat, "text": text[:4000]}, timeout=15)
            with open(out, "rb") as f:
                requests.post(base + "/sendDocument", data={"chat_id": chat}, files={"document": f}, timeout=60)
        print("Sent to Telegram.")
    except Exception as e:
        print("Telegram send failed:", e)


if __name__ == "__main__":
    main()
