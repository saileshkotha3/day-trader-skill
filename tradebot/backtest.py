#!/usr/bin/env python3
"""Backtest the 4-rule pattern on real 1-min candles.

    python backtest.py 2026-11-20 2026-11-27            # fetch from Kite (needs login)
    python backtest.py 2026-11-27 2026-11-27 --nifty saved_nifty.json --opt 25850PE=file.json ...

Kite only serves history for option contracts that have NOT expired yet. For days whose
contracts are gone, the option price is modelled with Black-Scholes from NIFTY and India VIX
(flagged 'model' in the output) - treat those rows as an estimate only.
"""
import argparse
import json
import math
import os
import datetime as dt
import pandas as pd

import strategy as S
from kite_io import NIFTY_TOKEN, VIX_TOKEN, load_kite_json

HERE = os.path.dirname(os.path.abspath(__file__))


def load_cfg(path=None):
    path = path or os.path.join(HERE, "config.json")
    if not os.path.exists(path):
        path = os.path.join(HERE, "config.example.json")
    with open(path) as f:
        cfg = json.load(f)
    # settings added in newer versions: fill from config.example.json
    try:
        with open(os.path.join(HERE, "config.example.json")) as f:
            for k, v in json.load(f).items():
                if not k.startswith("_") and k not in cfg:
                    cfg[k] = v
    except (OSError, ValueError):
        pass
    return cfg


# ---- Black-Scholes fallback ----
def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def bs(S_, K, T, iv, side, r=0.065):
    T = max(T, 1 / (365 * 24 * 60))
    d1 = (math.log(S_ / K) + (r + iv * iv / 2) * T) / (iv * math.sqrt(T))
    d2 = d1 - iv * math.sqrt(T)
    if side == "CE":
        return S_ * _ncdf(d1) - K * math.exp(-r * T) * _ncdf(d2)
    return K * math.exp(-r * T) * _ncdf(-d2) - S_ * _ncdf(-d1)


def model_option(nifty1m, vix1m, strike, side, expiry):
    exp = pd.Timestamp(expiry) + pd.Timedelta(hours=15, minutes=30)
    iv = vix1m["close"].reindex(nifty1m.index, method="ffill").fillna(15) / 100
    rows = {}
    for col in ("open", "high", "low", "close"):
        rows[col] = [bs(s, strike, (exp - t).total_seconds() / (365 * 86400), v, side)
                     for t, s, v in zip(nifty1m.index, nifty1m[col], iv)]
    df = pd.DataFrame(rows, index=nifty1m.index)
    if side == "PE":  # NIFTY high -> put low
        df["high"], df["low"] = df[["high", "low"]].max(axis=1), df[["high", "low"]].min(axis=1)
    return df


def next_tuesday(d):
    return d + dt.timedelta(days=(1 - d.weekday()) % 7)


# ---- one day ----
def run_day(day, nifty1m, get_option, cfg, log=print):
    """Replay one session. get_option(strike, side, day) -> (symbol, df1m, source)."""
    lot = cfg.get("lot_size", S.LOT)
    today = nifty1m[nifty1m.index.date == day]
    if today.empty:
        return []
    trades, pos, armed, last_dir, day_net = [], None, {"CE": False, "PE": False}, None, 0.0
    first = pd.Timestamp.combine(day, S.hhmm(cfg["first_entry"]))
    flat = pd.Timestamp.combine(day, S.hhmm(cfg["flat_by"]))
    cur_sig, opt_df, sym, src = None, None, None, None
    pb = {}
    for t in today.index:
        bar_close = t + pd.Timedelta(minutes=1)
        # 5-min signal refresh at each 5-min boundary
        if bar_close.minute % 5 == 0 and bar_close >= first:
            ev = S.evaluate(nifty1m[nifty1m.index < bar_close], bar_close, cfg)
            d = ev.get("dir")
            for sd in ("CE", "PE"):
                if d == sd and last_dir != sd:
                    armed[sd] = True  # fresh signal -> one entry allowed
            if d != last_dir:
                log(f"{bar_close:%H:%M} signal {last_dir or 'OFF'} -> {d or 'OFF'} "
                    f"(CE {ev.get('CE', {}).get('align')} / PE {ev.get('PE', {}).get('align')}, stoch {ev.get('stoch5', 0):.0f})")
            last_dir = d
            if pos and cfg["runner"] and pos.half_done and d != pos.side:
                px = opt_df.loc[t, "close"] if t in opt_df.index else pos.entry
                pos.force_exit(t, px, "signal off (runner)")
            if d and not pos and armed[d] and len(trades) < cfg["max_trades_per_day"] \
                    and day_net > -cfg["capital"] * cfg["daily_loss_pct"] / 100:
                strike = S.atm_strike(ev["spot"])
                sym, opt_df, src = get_option(strike, d, day)
                cur_sig = d if opt_df is not None and not opt_df.empty else None
                pb = {}
            elif d != cur_sig:
                cur_sig = None
            if not pos:
                continue  # signal computed at this bar's close: earliest entry is the NEXT bar
        # manage open position on this option bar
        if pos and opt_df is not None and t in opt_df.index:
            b = opt_df.loc[t]
            pos.on_bar(t, b.open, b.high, b.low, b.close)
            if not pos.closed and bar_close >= flat:
                pos.force_exit(t, b.close, "time (flat by)")
            if pos.closed:
                g, ch, n = pos.pnl()
                day_net += n
                trades.append(_row(day, pos, src, g, ch, n))
                log(f"   exit {pos.symbol}: {', '.join(f'{x[3]} @{x[1]:.2f}' for x in pos.exits)} net {n:+.0f}")
                pos = None
            continue
        # entry: option breaks previous 1-min high while signal ON and armed
        if cur_sig and not pos and armed[cur_sig] and opt_df is not None and t in opt_df.index:
            i = opt_df.index.get_loc(t)
            if i == 0 or bar_close > flat:
                continue
            prev_h = opt_df.iloc[i - 1].high
            b = opt_df.iloc[i]
            if cfg.get("entry_mode", "breakout") == "pullback":
                # wait until the option dips pullback_pts below its price when the signal came, then take the breakout
                if pb.get("ref") is None:
                    pb["ref"] = opt_df.iloc[i - 1].close
                if not pb.get("dipped"):
                    if b.low <= pb["ref"] - cfg.get("pullback_pts", 3):
                        pb["dipped"] = True
                    continue
            if b.high > prev_h and t.time() < S.hhmm(cfg["last_entry"]):
                px = prev_h + cfg["slippage"]
                lots = S.cap_lots_by_premium(S.lots_for(cfg), px, cfg)
                pos = S.Position(cur_sig, sym, px, lots * lot, t, cfg)
                armed[cur_sig] = False
                log(f"{t:%H:%M} BUY {lots} lots {sym} @ {px:.2f} [{src}] stop {pos.stop:.2f} tgt {px + cfg['target_pts']:.2f}")
                # conservative: if this same bar also reached the stop, assume it was hit
                if b.close <= pos.stop:
                    pos.force_exit(t, pos.stop, "stop (entry bar)")
    if pos:  # end of data
        last = opt_df.iloc[-1]
        pos.force_exit(opt_df.index[-1], last.close, "end of data")
        g, ch, n = pos.pnl()
        trades.append(_row(day, pos, src, g, ch, n))
    return trades


def _row(day, pos, src, g, ch, n):
    return {"date": day, "side": pos.side, "symbol": pos.symbol, "entry_time": pos.t_in.strftime("%H:%M"),
            "entry": round(pos.entry, 2), "qty": pos.qty,
            "exits": "; ".join(f"{t:%H:%M} {why} @{px:.2f} x{q}" for t, px, q, why in pos.exits),
            "gross": round(g), "charges": round(ch), "net": round(n), "price_source": src}


# ---- driver ----
def backtest(start, end, cfg, kite=None, nifty_file=None, opt_files=None, out_xlsx=None, log=print):
    start, end = pd.Timestamp(start).date(), pd.Timestamp(end).date()
    if nifty_file:
        nifty = load_kite_json(nifty_file)
        vix = pd.DataFrame({"close": [15.0]}, index=[nifty.index[0]])
    else:
        nifty = kite.candles(NIFTY_TOKEN, start - dt.timedelta(days=7), pd.Timestamp(end) + pd.Timedelta(hours=16))
        vix = kite.candles(VIX_TOKEN, start - dt.timedelta(days=7), pd.Timestamp(end) + pd.Timedelta(hours=16))
    log(f"NIFTY 1-min candles: {len(nifty)}" + (f" ({nifty.index[0]:%d-%b %H:%M} to {nifty.index[-1]:%d-%b %H:%M})" if len(nifty) else " - NONE. Check Kite Connect historical-data access."))
    cache = {}

    def get_option(strike, side, day):
        key = (strike, side, day)
        if key in cache:
            return cache[key]
        name = f"{strike}{side}"
        if opt_files and name in opt_files:
            res = (name, load_kite_json(opt_files[name]), "real")
        elif kite is not None:
            o = kite.option(strike, side, day)
            df = None
            if o:
                df = kite.candles(o["token"], pd.Timestamp(day) + pd.Timedelta(hours=9, minutes=15),
                                  pd.Timestamp(day) + pd.Timedelta(hours=15, minutes=30))
            if df is not None and not df.empty:
                res = (o["symbol"], df, "real")
            else:
                exp = next_tuesday(day + dt.timedelta(days=1 if cfg.get("skip_expiry_day", True) else 0))
                res = (f"NIFTY {exp:%d%b} {strike} {side}", model_option(nifty[nifty.index.date == day], vix, strike, side, exp), "model")
        else:
            exp = next_tuesday(day + dt.timedelta(days=1))
            res = (f"NIFTY {exp:%d%b} {strike} {side}", model_option(nifty[nifty.index.date == day], vix, strike, side, exp), "model")
        cache[key] = res
        log(f"   option {strike}{side}: {res[0]} [{res[2]}] {0 if res[1] is None else len(res[1])} candles")
        return res

    all_trades = []
    for day in sorted({d for d in nifty.index.date if start <= d <= end}):
        log(f"== {day}")
        all_trades += run_day(day, nifty, get_option, cfg, log)
    df = pd.DataFrame(all_trades)
    summary = summarize(df)
    log(summary)
    if out_xlsx and not df.empty:
        with pd.ExcelWriter(out_xlsx) as w:
            df.to_excel(w, sheet_name="Trades", index=False)
            df.groupby("date")[["gross", "charges", "net"]].sum().to_excel(w, sheet_name="By day")
    return df, summary


def summarize(df):
    if df.empty:
        return "No trades."
    w = (df.net > 0).sum()
    gw, gl = df.net[df.net > 0].sum(), -df.net[df.net <= 0].sum()
    pf = gw / gl if gl else float("inf")
    return (f"Trades {len(df)} | won {w} ({w / len(df) * 100:.0f}%) | gross {df.gross.sum():+,.0f} | "
            f"charges {df.charges.sum():,.0f} | NET {df.net.sum():+,.0f} | profit factor {pf:.2f} | "
            f"modelled-price trades {int((df.price_source == 'model').sum())}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("start")
    ap.add_argument("end")
    ap.add_argument("--nifty", help="saved Kite NIFTY 1-min JSON (else fetch via Kite)")
    ap.add_argument("--opt", nargs="*", default=[], help="STRIKESIDE=file.json, e.g. 25850PE=pe.json")
    ap.add_argument("--xlsx", default=os.path.join(HERE, "data", "backtest.xlsx"))
    ap.add_argument("--config")
    a = ap.parse_args()
    cfg = load_cfg(a.config)
    os.makedirs(os.path.dirname(a.xlsx), exist_ok=True)
    kite = None
    if not a.nifty:
        from kite_io import Kite
        kite = Kite(cfg)
    backtest(a.start, a.end, cfg, kite, a.nifty, dict(x.split("=", 1) for x in a.opt), a.xlsx)
