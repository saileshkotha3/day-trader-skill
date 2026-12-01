#!/usr/bin/env python3
"""Our F&O CALL-day rules translated to DAILY swing trades in shares, tested on NIFTY 500.
Run on the PC after Kite login:   python swing_rules_test.py      (about 4-5 minutes)

Rules (daily chart):  stock close > its 20-day avg; low of last 3 days touched the 20-day BB middle / EMA21
(within 0.5%) and close back above EMA21; Stochastics(5,5,5) %K crosses above %D from below 50; +DI > -DI.
Entry: buy-stop 0.1% above the signal day's high, valid 2 days.  Stop: 3-day low - 0.5%.
Target 2R, trailing stop highest close - 2 x ATR(14), time stop 15 days.  0.25% delivery charges.
Variants: rules only | + weekly trend up | + market gate (NIFTY above 20-day avg AND >= 50% of NIFTY 500 stocks
above their 20-day avg = our CALL day). Reads data only - places no orders. Result -> printed, Excel, Telegram.
"""
import io, os, sys, time
import numpy as np
import pandas as pd
import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from backtest import load_cfg
from kite_io import Kite

LIST_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv"
COST, NIFTY_TOKEN = 0.25, 256265


def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def signals(x):
    c, h, l = x.close, x.high, x.low
    e21, m20 = ema(c, 21), c.rolling(20).mean()
    wk = x.resample("W-FRI").agg({"close": "last"}).dropna()
    wup = (wk.close > ema(wk.close, 21)).shift(1).reindex(x.index, method="ffill").fillna(False)  # last completed week
    ll, hh = l.rolling(5).min(), h.rolling(5).max()
    K = ((c - ll) / (hh - ll) * 100).rolling(5).mean()
    D = K.rolling(5).mean()
    up, dn = h.diff(), -l.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=c.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=c.index)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
    pdi = 100 * pdm.ewm(alpha=1 / 14, adjust=False).mean() / atr
    mdi = 100 * mdm.ewm(alpha=1 / 14, adjust=False).mean() / atr
    base = ((c > m20) & (l.rolling(3).min() <= np.maximum(m20, e21) * 1.005) & (c > e21) &
            (K > D) & (K.shift() <= D.shift()) & (K.shift() < 50) & (pdi > mdi))
    return base, wup, atr


def simulate(x, sig, atr):
    O, H, L, C, A = x.open.values, x.high.values, x.low.values, x.close.values, atr.values
    out, busy = [], -1
    for i in np.where(sig.values)[0]:
        if i <= busy or i + 20 >= len(C):
            continue
        trig = H[i] * 1.001
        stop0 = L[max(0, i - 2):i + 1].min() * 0.995
        j = next((k for k in (i + 1, i + 2) if H[k] >= trig), None)
        if j is None:
            continue
        e = max(O[j], trig)
        risk = e - stop0
        if risk <= 0:
            continue
        stop, tgt, hc, why = stop0, e + 2 * risk, e, "time"
        k = j
        for k in range(j, min(j + 15, len(C))):
            if L[k] <= stop:
                r, why = (min(O[k], stop) if k > j else stop) / e - 1, "stop"
                break
            if H[k] >= tgt:
                r, why = tgt / e - 1, "target"
                break
            hc = max(hc, C[k])
            stop = max(stop, hc - 2 * A[k])
        else:
            k = min(j + 14, len(C) - 1)
            r = C[k] / e - 1
        out.append({"date": x.index[i].date(), "ret_pct": round(r * 100 - COST, 2), "R": round(r * e / risk, 2),
                    "exit": why, "days": k - j + 1})
        busy = k
    return out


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
    end = pd.Timestamp.now().normalize()
    start = end - pd.Timedelta(days=800)
    print(f"NIFTY 500: {len(syms)} stocks. Downloading 2 years of daily data (about 4 minutes)...")
    data = {}
    for n, s in enumerate(syms, 1):
        if s in tok:
            try:
                x = kite.candles(int(tok[s]), start, end, interval="day")
                x = x[~x.index.duplicated(keep="last")]
                if len(x) >= 150:
                    data[s] = x
            except Exception:
                pass
            time.sleep(0.35)
        if n % 50 == 0:
            print(f"  {n}/{len(syms)}")
    nifty = kite.candles(NIFTY_TOKEN, start, end, interval="day")
    nifty = nifty[~nifty.index.duplicated(keep="last")]
    closes = pd.DataFrame({s: x.close for s, x in data.items()})
    breadth = (closes > closes.rolling(20).mean()).sum(axis=1) / closes.notna().sum(axis=1) * 100
    gate = ((nifty.close > nifty.close.rolling(20).mean()).reindex(breadth.index).fillna(False) & (breadth >= 50))
    rows = []
    for s, x in data.items():
        base, wup, atr = signals(x)
        g = gate.reindex(x.index).fillna(False)
        for name, sig in [("1) rules only", base), ("2) rules + weekly up", base & wup),
                          ("3) rules + weekly + market gate (CALL day)", base & wup & g)]:
            for t in simulate(x, sig, atr):
                rows.append(dict(t, variant=name, stock=s))
    R = pd.DataFrame(rows)
    g = R.groupby("variant").agg(trades=("ret_pct", "size"), win_pct=("ret_pct", lambda v: (v > 0).mean() * 100),
                                 avg_ret_pct=("ret_pct", "mean"), avg_R=("R", "mean"), avg_days=("days", "mean")).round(2)
    R["year"] = pd.to_datetime(R.date).dt.year
    by = R.groupby(["variant", "year"]).ret_pct.agg(["size", "mean"]).round(2)
    out = os.path.join(HERE, "data", "swing_rules_test.xlsx")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with pd.ExcelWriter(out) as w:
        g.to_excel(w, sheet_name="Summary")
        by.to_excel(w, sheet_name="By year")
        R.to_excel(w, sheet_name="All trades", index=False)
    text = ("Swing test of our CALL-day rules on NIFTY 500 (daily, 2R target, trail 2xATR, 15 days, 0.25% charges)\n\n"
            + "\n".join(f"{k}: {int(r.trades)} tr, win {r.win_pct:.0f}%, avg {r.avg_ret_pct:+.2f}%/trade, "
                        f"avg {r.avg_R:+.2f}R, {r.avg_days:.1f} days" for k, r in g.iterrows())
            + "\n\nBy year:\n" + "\n".join(f"{v[:2]} {y}: {int(r['size'])} tr, avg {r['mean']:+.2f}%" for (v, y), r in by.iterrows())
            + f"\n\nStocks with data: {len(data)}")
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
