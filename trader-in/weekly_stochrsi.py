"""Weekly NIFTYBEES swing signal: Stochastic RSI (14,14,3,3) on NIFTY 50 weekly closes.

Signal = this week's %K below 5 (deeply oversold on the weekly chart).
Plan when it fires: buy NIFTYBEES at next Monday's open (CNC), exit at +10% / -10% or after 8 weeks.
Alert only, never places an order.

Usage: python3 -I weekly_stochrsi.py <kite daily candles json>
"""
import json, sys
import pandas as pd

K_BUY = 5.0


def load(path):
    raw = json.load(open(path))
    rows = raw["data"] if isinstance(raw, dict) else raw
    d = pd.DataFrame(rows)
    d["date"] = pd.to_datetime(d["date"]).dt.tz_localize(None)
    return d.set_index("date").sort_index()["close"].astype(float)


def rsi(c, n=14):
    x = c.diff()
    up = x.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-x.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn)


def stochrsi(c, n=14, st=14, ks=3, ds=3):
    r = rsi(c, n)
    lo, hi = r.rolling(st).min(), r.rolling(st).max()
    raw = (r - lo) / (hi - lo) * 100
    k = raw.rolling(ks).mean()
    return k, k.rolling(ds).mean()


def main(path):
    c = load(path)
    w = c.resample("W-FRI").last().dropna()
    last_day = c.index[-1].normalize()
    w.index = [min(i, last_day) for i in w.index]  # partial week -> its last trading day
    k, d = stochrsi(w)
    out = {"last_weeks": [{"week_end": str(i.date()), "close": round(float(w[i]), 2),
                           "k": round(float(k[i]), 1), "d": round(float(d[i]), 1)} for i in w.index[-4:]]}
    kk = float(k.iloc[-1])
    out["signal"] = kk < K_BUY
    out["plan"] = ("BUY NIFTYBEES at next Monday's open (CNC); exit +10% / -10% / 8 weeks"
                   if out["signal"] else "no signal (weekly %%K not below %g)" % K_BUY)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main(sys.argv[1])
