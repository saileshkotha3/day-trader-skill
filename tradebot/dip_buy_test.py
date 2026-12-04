#!/usr/bin/env python3
"""Dip-buy test on NIFTY 200 stocks, 10 years of daily data.
Run on the PC after Kite login:   python dip_buy_test.py      (about 5 minutes)

Signal (daily close): stock is at least 3% below its 50-day average AND closes back above its 10-day EMA
(yesterday it was below). Buy next day's open. Stop -5%. Sell after 10 trading days. 0.25% charges.
Variants: all signals | only when NIFTY is also below its 50-day average | only when NIFTY is above it.
Also: NIFTY index itself, a "buy on a random day" baseline, and a 10-slot portfolio vs buying and holding NIFTY.
Note: uses TODAY's NIFTY 200 list, so stocks that fell out of the index are missing (survivorship bias ->
results look better than reality). The baseline uses the same stocks, so compare against it.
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

LIST_URL = "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv"
NIFTY_TOKEN, COST, STOP, HOLD, YEARS, SLOTS = 256265, 0.25, 5.0, 10, 10, 10


def daily(kite, token, start, end):
    """Daily candles in 1900-day chunks (Kite allows 2000 days per call for daily)."""
    out, s = [], start
    while s < end:
        e = min(s + pd.Timedelta(days=1900), end)
        out += kite.kc.historical_data(token, s.to_pydatetime(), e.to_pydatetime(), "day")
        s = e + pd.Timedelta(days=1)
        time.sleep(0.35)
    if not out:
        return None
    x = pd.DataFrame(out)
    x["date"] = pd.to_datetime(x["date"]).dt.tz_localize(None).dt.normalize()
    x = x.set_index("date")[["open", "high", "low", "close"]].sort_index()
    return x[~x.index.duplicated(keep="last")]


def signal(x):
    c = x.close
    m50, e10 = c.rolling(50).mean(), c.ewm(span=10, adjust=False).mean()
    return (c < m50 * 0.97) & (c > e10) & (c.shift() <= e10.shift()) & m50.notna()


def simulate(x, sig, cost=COST):
    o, l, c, idx = x.open.values, x.low.values, x.close.values, x.index
    out, busy = [], -1
    for i in np.where(sig.values)[0]:
        if i <= busy or i + HOLD >= len(idx):
            continue
        e = o[i + 1]
        st = e * (1 - STOP / 100)
        px, j, why = None, i + 1, "time"
        while j <= i + HOLD:
            if l[j] <= st:
                px, why = min(o[j], st), "stop"
                break
            j += 1
        if px is None:
            j, px = i + HOLD, c[i + HOLD]
        busy = j
        out.append(dict(signal_date=idx[i].date(), entry_date=idx[i + 1], exit_date=idx[j], entry=round(e, 2),
                        exit=round(px, 2), ret_pct=round((px / e - 1) * 100 - cost, 2), exit_why=why, days=j - i))
    return out


def portfolio(trades, nifty):
    """10 equal slots; take a signal only when a slot is free. Approximate, compounding."""
    eq, free, curve = 100000.0, [pd.Timestamp.min] * SLOTS, []
    for t in trades.sort_values("entry_date").itertuples():
        k = int(np.argmin(free))
        if free[k] > t.entry_date:
            continue
        free[k] = t.exit_date
        eq += eq / SLOTS * t.ret_pct / 100
        curve.append(t.entry_date)
    yrs = (nifty.index[-1] - nifty.index[0]).days / 365.25
    hold = 100000 * nifty.close.iloc[-1] / nifty.close.iloc[0]
    return eq, hold, len(curve), yrs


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
    start = end - pd.Timedelta(days=int(YEARS * 365.25) + 120)
    print(f"NIFTY 200: {len(syms)} stocks. Downloading {YEARS} years of daily data (about 5 minutes)...")
    data = {}
    for n, s in enumerate(syms, 1):
        if s in tok:
            try:
                x = daily(kite, int(tok[s]), start, end)
                if x is not None and len(x) >= 300:
                    data[s] = x
            except Exception as e:
                print("  skip", s, e)
        if n % 25 == 0:
            print(f"  {n}/{len(syms)}")
    nifty = daily(kite, NIFTY_TOKEN, start, end)
    n50 = nifty.close.rolling(50).mean()
    nbelow = nifty.close < n50

    rows, base = [], []
    for s, x in data.items():
        sig = signal(x)
        g = nbelow.reindex(x.index).fillna(False).astype(bool)
        for name, m in [("1) all signals", sig), ("2) NIFTY also below 50d", sig & g), ("3) NIFTY above 50d", sig & ~g)]:
            for t in simulate(x, m):
                rows.append(dict(t, variant=name, stock=s))
        f = (x.close.shift(-HOLD) / x.open.shift(-1) - 1) * 100 - COST   # random-day baseline, same hold
        base.append(f.dropna())
    for t in simulate(nifty, signal(nifty), cost=0.1):
        rows.append(dict(t, variant="4) NIFTY index (NIFTYBEES)", stock="NIFTY"))
    R = pd.DataFrame(rows)
    b = pd.concat(base)
    g = R.groupby("variant").agg(trades=("ret_pct", "size"), win_pct=("ret_pct", lambda v: (v > 0).mean() * 100),
                                 avg_ret_pct=("ret_pct", "mean"), median_pct=("ret_pct", "median"),
                                 worst_pct=("ret_pct", "min")).round(2)
    R["year"] = pd.to_datetime(R.entry_date).dt.year
    by = R.groupby(["variant", "year"]).ret_pct.agg(["size", "mean"]).round(2)
    lines = []
    for v in ["1) all signals", "2) NIFTY also below 50d"]:
        eq, hold, n, yrs = portfolio(R[R.variant == v], nifty)
        lines.append(f"{v[:2]} 10-slot portfolio: Rs 1L -> Rs {eq/1e5:.2f}L ({n} trades, "
                     f"{((eq/1e5)**(1/yrs)-1)*100:+.1f}%/yr) | buy & hold NIFTY: Rs {hold/1e5:.2f}L "
                     f"({((hold/1e5)**(1/yrs)-1)*100:+.1f}%/yr, plus ~1%/yr dividends)")

    out = os.path.join(HERE, "data", "dip_buy_test.xlsx")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with pd.ExcelWriter(out) as w:
        g.to_excel(w, sheet_name="Summary")
        by.to_excel(w, sheet_name="By year")
        R.to_excel(w, sheet_name="All trades", index=False)
    text = (f"Dip-buy test, NIFTY 200, {YEARS} years (3% under 50d avg, closes back above 10EMA; "
            f"buy next open, stop -{STOP:.0f}%, sell after {HOLD} days, {COST}% charges)\n\n"
            + "\n".join(f"{k}: {int(r.trades)} tr, win {r.win_pct:.0f}%, avg {r.avg_ret_pct:+.2f}%, "
                        f"median {r.median_pct:+.2f}%, worst {r.worst_pct:+.1f}%" for k, r in g.iterrows())
            + f"\nBaseline (buy any day, same stocks, {HOLD} days): win {(b > 0).mean()*100:.0f}%, avg {b.mean():+.2f}%\n\n"
            + "\n".join(lines)
            + "\n\nBy year (avg % per trade):\n"
            + "\n".join(f"{v[:2]} {y}: {int(r['size'])} tr, {r['mean']:+.2f}%" for (v, y), r in by.iterrows())
            + f"\n\nStocks with data: {len(data)} (today's list: survivorship bias, compare with baseline)")
    print("\n" + text + f"\n\nSaved: {out}")
    try:
        api = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}"
        for chat in cfg.get("telegram_chat_ids", []):
            for i in range(0, len(text), 4000):
                requests.post(api + "/sendMessage", data={"chat_id": chat, "text": text[i:i + 4000]}, timeout=15)
            with open(out, "rb") as f:
                requests.post(api + "/sendDocument", data={"chat_id": chat}, files={"document": f}, timeout=60)
        print("Sent to Telegram.")
    except Exception as e:
        print("Telegram send failed:", e)


if __name__ == "__main__":
    main()
