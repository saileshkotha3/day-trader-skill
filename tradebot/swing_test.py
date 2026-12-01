#!/usr/bin/env python3
"""Swing test on NIFTY 200 stocks (shares / delivery, not F&O). Run on the PC after Kite login:

    python swing_test.py            (or double-click swing_test.bat)

Rule tested: buy at the next day's open after a daily signal, sell at +2% (target) or -5% (stop)
or on day 10, whichever comes first. About 0.25% delivery charges deducted per trade.
Signals compared:
  - Failed rally in downtrend (contrarian buy): close < 50-day avg and 50-day avg falling, price
    touched the 20-day avg in the last 3 days but closed below it, Stoch(14,3,3) %K crosses down from > 50
  - Dip held in uptrend, Stoch(14) cross up from below 20, random buy (baseline)
Results: printed, saved to data\\swing_test.xlsx and sent to Telegram. Reads data only - places no orders.
"""
import io
import json
import os
import sys
import time

import numpy as np
import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from backtest import load_cfg  # noqa: E402
from kite_io import Kite  # noqa: E402

LIST_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv"
TARGET, STOP, DAYS, COST = 2.0, 5.0, 10, 0.25


def nifty200():
    r = requests.get(LIST_URL, headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    return [s.strip() for s in df["Symbol"].tolist()]


def signals(x):
    c, h, l = x.close, x.high, x.low
    m20, m50, m100 = c.rolling(20).mean(), c.rolling(50).mean(), c.rolling(100).mean()
    ll, hh = l.rolling(14).min(), h.rolling(14).max()
    K = ((c - ll) / (hh - ll) * 100).rolling(3).mean()
    D = K.rolling(3).mean()
    up = (K > D) & (K.shift() <= D.shift())
    dn = (K < D) & (K.shift() >= D.shift())
    valid = m100.notna()
    return {
        "Failed rally in downtrend (contrarian buy)": valid & (c < m50) & (m50 < m50.shift(10)) &
        (h.rolling(3).max() >= m20 * 0.99) & (c < m20) & dn & (K.shift() > 50),
        "Dip held in uptrend": valid & (c > m100) & (m50 > m50.shift(10)) & (l.rolling(3).min() <= m20 * 1.01) &
        (c > m20) & up & (K.shift() < 50),
        "Stoch(14) cross up from below 20": valid & up & (K.shift() < 20),
        "Random buy (any day)": valid,
    }


def trade(o, h, l, c, i):
    e = o[i + 1]
    for k in range(i + 1, min(i + 1 + DAYS, len(c))):
        if l[k] <= e * (1 - STOP / 100):
            return -STOP - COST, k - i
        if h[k] >= e * (1 + TARGET / 100):
            return TARGET - COST, k - i
    k = min(i + DAYS, len(c) - 1)
    return (c[k] / e - 1) * 100 - COST, DAYS


def main():
    cfg = load_cfg()
    kite = Kite(cfg)
    if not kite.logged_in():
        sys.exit("Kite not logged in - tap Login in Telegram first.")
    syms = nifty200()
    print(f"NIFTY 200 list: {len(syms)} stocks. Fetching 2 years of daily data (about 2 minutes)...")
    inst = pd.DataFrame(kite.kc.instruments("NSE"))
    tok = dict(zip(inst.tradingsymbol, inst.instrument_token))
    end = pd.Timestamp.now().normalize()
    rows, missing = [], []
    for n, s in enumerate(syms, 1):
        if s not in tok:
            missing.append(s)
            continue
        try:
            x = kite.candles(int(tok[s]), end - pd.Timedelta(days=760), end, interval="day")
            x = x[~x.index.duplicated(keep="last")]
        except Exception:
            missing.append(s)
            continue
        time.sleep(0.35)
        if len(x) < 150:
            continue
        o, h, l, c = x.open.values, x.high.values, x.low.values, x.close.values
        for name, m in signals(x).items():
            for i in np.where(m.values)[0]:
                if i + DAYS + 1 >= len(c):
                    continue
                r, d = trade(o, h, l, c, i)
                rows.append({"signal": name, "stock": s, "date": x.index[i].date(), "net_pct": round(r, 2),
                             "hit_target": r > 0 and abs(r - (TARGET - COST)) < 1e-9, "days": d})
        if n % 25 == 0:
            print(f"  {n}/{len(syms)} stocks done")
    R = pd.DataFrame(rows)
    g = R.groupby("signal").agg(trades=("net_pct", "size"), hit_2pct=("hit_target", "mean"),
                                avg_net_pct=("net_pct", "mean"), worst=("net_pct", "min"), avg_days=("days", "mean"))
    g["hit_2pct"] = (g.hit_2pct * 100).round(0)
    g = g.round(2).sort_values("avg_net_pct", ascending=False)
    fr = R[R.signal.str.startswith("Failed")].copy()
    fr["year"] = pd.to_datetime(fr.date).dt.year
    by_year = fr.groupby("year").agg(trades=("net_pct", "size"), hit=("hit_target", "mean"), avg=("net_pct", "mean")).round(2)
    out = os.path.join(HERE, "data", "swing_test.xlsx")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with pd.ExcelWriter(out) as w:
        g.to_excel(w, sheet_name="Summary")
        by_year.to_excel(w, sheet_name="Failed rally by year")
        R.to_excel(w, sheet_name="All trades", index=False)
    text = (f"Swing test NIFTY 200 (+{TARGET}% target, -{STOP}% stop, max {DAYS} days, {COST}% charges)\n\n"
            + "\n".join(f"{k}: {int(r.trades)} trades, hit +2% {r.hit_2pct:.0f}%, avg {r.avg_net_pct:+.2f}%/trade, "
                        f"worst {r.worst:+.1f}%, {r.avg_days:.1f} days" for k, r in g.iterrows())
            + "\n\nFailed rally by year:\n" + "\n".join(f"{y}: {int(r.trades)} tr, hit {r.hit*100:.0f}%, avg {r.avg:+.2f}%"
                                                         for y, r in by_year.iterrows())
            + (f"\n\nSkipped (no data): {len(missing)}" if missing else ""))
    print("\n" + text + f"\n\nSaved: {out}")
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
