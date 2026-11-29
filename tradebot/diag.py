"""Diagnostics for 'No trades': python diag.py 2026-11-27  (uses today's saved Kite login)"""
import sys, platform, traceback
import pandas as pd, numpy as np
import strategy as S
from backtest import load_cfg
from kite_io import Kite, NIFTY_TOKEN

day = pd.Timestamp(sys.argv[1] if len(sys.argv) > 1 else "2026-11-27")
cfg = load_cfg()
print("python", platform.python_version(), "| pandas", pd.__version__, "| numpy", np.__version__)
print("config:", {k: cfg.get(k) for k in ("min_align", "stoch_low", "stoch_high", "first_entry", "last_entry", "flat_by")})
k = Kite(cfg)
print("kite logged in:", k.logged_in())
raw = k.kc.historical_data(NIFTY_TOKEN, (day - pd.Timedelta(days=7)).to_pydatetime(),
                           (day + pd.Timedelta(hours=16)).to_pydatetime(), "minute")
print("raw first row:", raw[0] if raw else None, "| type of date:", type(raw[0]["date"]) if raw else None)
n = k.candles(NIFTY_TOKEN, day - pd.Timedelta(days=7), day + pd.Timedelta(hours=16))
print("frame:", len(n), "rows | index dtype:", n.index.dtype, "| first:", n.index[0], "| last:", n.index[-1])
print(n.tail(3))
for hm in ("09:30", "10:30", "11:30"):
    at = pd.Timestamp(f"{day:%Y-%m-%d} {hm}")
    try:
        ev = S.evaluate(n[n.index < at], at, cfg)
        print(hm, "->", {x: ev.get(x) for x in ("dir", "error", "spot", "rsi5", "stoch5", "adx5", "st", "CE", "PE")})
    except Exception:
        traceback.print_exc()
