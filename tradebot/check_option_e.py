#!/usr/bin/env python3
"""Long backtest of OPTION E (v6) - and F (v6 + strong-trend rule) for comparison - in TradeBot.

    cd /d E:\\tradebot
    python check_option_e.py                         # 1 Apr - 23 Oct 2026 (same as the Tradetron run)
    python check_option_e.py 2026-04-01 2026-11-27   # any range

Needs: Kite login today (tap Login in Telegram first). Paper/backtest only - places no orders,
does not change config.json or the running bot.

Option E = entries 10:00-12:00, pullback entry (option dips 3 pts, then breaks the previous
1-min high), stop 6, breakeven at +5, half out at +9, runner to signal-off, flat by 12:15,
StochRSI 40-80. F = E + StochRSI up to 95 when ADX >= 30.

Kite only has 1-min history for option contracts that have NOT expired. Older days use a
Black-Scholes price from NIFTY + India VIX ('model' rows) - an estimate, read with care.
Output: data\\option_e_check.xlsx (Summary, By month, By side, trades per variant).
"""
import datetime as dt
import json
import os
import sys
import time

import pandas as pd

import backtest as B
import strategy as S
from kite_io import Kite, NIFTY_TOKEN, VIX_TOKEN

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "data", "option_e_check.xlsx")

OPTION_E = {"first_entry": "10:00", "last_entry": "12:00", "flat_by": "12:15",
            "entry_mode": "pullback", "pullback_pts": 3,
            "stop_pts": 6, "be_trigger_pts": 5, "target_pts": 9, "runner": True,
            "runner_lock_pts": 0, "trail_pts": 0, "trail_start_pts": 0,
            "stoch_low": 40, "stoch_high": 80, "min_align": 4, "adx_strong": 0,
            "skip_expiry_day": True}
VARIANTS = {"E (v6)": OPTION_E,
            "F (v6 + ADX30 rule)": {**OPTION_E, "adx_strong": 30, "stoch_high_strong": 95}}
TRADETRON_V6 = "Tradetron v6 (plain -6/+9, NIFTY dip, 1 Apr-23 Oct): 175 trades, 44% won, net +Rs 14.8K, max DD Rs 22.3K"


def main():
    start = sys.argv[1] if len(sys.argv) > 1 else "2026-04-01"
    end = sys.argv[2] if len(sys.argv) > 2 else "2026-10-23"
    base = B.load_cfg()
    kite = Kite(base)
    if not kite.logged_in():
        sys.exit("Kite is not logged in today. Tap Login in Telegram, then run this again.")
    d0, d1 = pd.Timestamp(start).date(), pd.Timestamp(end).date()
    print(f"Fetching NIFTY + VIX 1-min {d0} .. {d1} (a few minutes for long ranges)...")
    fr, to = d0 - dt.timedelta(days=25), pd.Timestamp(d1) + pd.Timedelta(hours=16)
    nifty = kite.candles(NIFTY_TOKEN, fr, to)
    vix = kite.candles(VIX_TOKEN, fr, to)
    print(f"NIFTY candles: {len(nifty)}   VIX candles: {len(vix)}")
    if nifty.empty:
        sys.exit("No NIFTY data - check Kite Connect historical-data access.")

    cache, used = {}, {"real": 0, "model": 0}

    def get_option(strike, side, day):
        key = (strike, side, day)
        if key in cache:
            return cache[key]
        res = None
        o = kite.option(strike, side, day)
        # only trust a real contract that is the right weekly (<= 8 days away); an older day
        # would otherwise be matched to a far-month contract with very different prices
        if o and (o["expiry"] - day).days <= 8:
            time.sleep(0.35)  # Kite historical rate limit
            try:
                df = kite.candles(o["token"], pd.Timestamp(day) + pd.Timedelta(hours=9, minutes=15),
                                  pd.Timestamp(day) + pd.Timedelta(hours=15, minutes=30))
            except Exception:
                df = None
            if df is not None and not df.empty:
                res = (o["symbol"], df, "real")
        if res is None:
            exp = B.next_tuesday(day + dt.timedelta(days=1))
            res = (f"NIFTY {exp:%d%b} {strike} {side}",
                   B.model_option(nifty[nifty.index.date == day], vix, strike, side, exp), "model")
        used[res[2]] += 1
        cache[key] = res
        return res

    days = sorted({d for d in nifty.index.date if d0 <= d <= d1})
    results = {}
    for name, over in VARIANTS.items():
        cfg = {**base, **over}
        print(f"\n=== {name}: {len(days)} sessions, {S.lots_for(cfg)} lots per trade")
        rows = []
        for i, day in enumerate(days, 1):
            win = nifty[(nifty.index.date >= day - dt.timedelta(days=21)) & (nifty.index.date <= day)]
            rows += B.run_day(day, win, get_option, cfg, log=lambda *_: None)
            if i % 20 == 0:
                print(f"  {i}/{len(days)} days, {len(rows)} trades so far")
        df = pd.DataFrame(rows)
        results[name] = df
        print("  " + B.summarize(df))

    # ---- report ----
    summ, by_month, by_side = [], [], []
    for name, df in results.items():
        if df.empty:
            summ.append({"variant": name, "trades": 0})
            continue
        df["month"] = pd.to_datetime(df["date"]).dt.strftime("%Y-%m")
        eq = df.groupby("date").net.sum().cumsum()
        dd = (eq - eq.cummax().clip(lower=0)).min()
        daily = df.groupby("date").net.sum()
        top = df.net.nlargest(max(1, len(df) // 10)).sum()
        gw, gl = df.net[df.net > 0].sum(), -df.net[df.net <= 0].sum()
        summ.append({"variant": name, "trades": len(df), "win %": round((df.net > 0).mean() * 100),
                     "gross": df.gross.sum(), "charges": df.charges.sum(), "NET": df.net.sum(),
                     "profit factor": round(gw / gl, 2) if gl else None, "max DD": round(dd),
                     "green days": f"{(daily > 0).sum()}/{len(daily)}",
                     "NET without best 10%": df.net.sum() - top,
                     "model-price trades": int((df.price_source == "model").sum())})
        m = df.groupby("month").agg(trades=("net", "size"), won=("net", lambda s: (s > 0).sum()),
                                    net=("net", "sum")).reset_index()
        m.insert(0, "variant", name)
        by_month.append(m)
        s = df.groupby("side").agg(trades=("net", "size"), won=("net", lambda s: (s > 0).sum()),
                                   net=("net", "sum")).reset_index()
        s.insert(0, "variant", name)
        by_side.append(s)
    summ = pd.DataFrame(summ)
    pd.set_option("display.width", 200)
    print("\n" + "=" * 90)
    print(summ.to_string(index=False))
    if by_month:
        print("\nBy month (net Rs):")
        print(pd.concat(by_month).pivot(index="month", columns="variant", values="net").fillna(0).round().to_string())
        print("\nBy side:")
        print(pd.concat(by_side).to_string(index=False))
    print(f"\nFor comparison - {TRADETRON_V6}")
    print(f"Option prices used: {used['real']} real, {used['model']} modelled (Black-Scholes)")

    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    with pd.ExcelWriter(OUT) as w:
        summ.to_excel(w, sheet_name="Summary", index=False)
        if by_month:
            pd.concat(by_month).to_excel(w, sheet_name="By month", index=False)
            pd.concat(by_side).to_excel(w, sheet_name="By side", index=False)
        for name, df in results.items():
            df.to_excel(w, sheet_name=name.split(" ")[0] + " trades", index=False)
    print(f"\nSaved: {OUT}")


if __name__ == "__main__":
    main()
