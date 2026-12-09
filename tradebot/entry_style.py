#!/usr/bin/env python3
"""OPTION-STYLE ENTRY for stock swing breakouts: the same entry rules as the NIFTY options strategy, on the stock's own
5-minute chart, used on the day a watchlist stock crosses its breakout level (pivot).

  python entry_style.py test     backtest: option-style entry vs the current early-alert entry, same breakout days -> Telegram + Excel

OPTION RULES (strategy.py, config min_align / stoch_low / stoch_high):
  6 checks on COMPLETED 5-min bars: RSI14 > 50, MACD hist 5m > 0, +DI > -DI, close > 21-EMA, Supertrend(10,3) up,
  MACD hist 15m > 0. Signal ON when >= min_align (4) agree AND StochRSI 5m is between stoch_low and stoch_high (40-80).
  Entry: the price breaks the HIGH of the previous completed 5-min bar (options: previous 1-min bar of the option).
Stock conditions added: the previous 5-min close is above the pivot, the day opened no more than 3% above it, entry window
sw_entry_first..sw_entry_last. Exits stay the tested swing exits (10-day-low stop max 8%, close < 21-day EMA after day 5,
40 days). Setting sw_entry_style chooses the live rule: "volume" (current: pivot cross + volume on pace for 1.5x),
"option" (the option rules), "option+volume" (both). Keep "volume" until /entrytest shows the option rules do better.
"""
import datetime as dt
import json
import os
import sys
import time

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as SW  # noqa: E402
import strategy as S  # noqa: E402

INTRA = os.path.join(SW.DATA, "intraday5")
CHECKS = ["RSI>50", "MACD5", "+DI", ">EMA21", "Supertrend", "MACD15"]
SLIP = 0.1  # % slippage on entry


# ---------------- indicators on a 5-min frame (all causal: value at bar i uses bars <= i only) ----------------
def signals(df, cfg):
    """df: 5-min bars (index = bar start, columns open/high/low/close/volume). Adds align, stoch, on."""
    c, h, l = df.close, df.high, df.low
    r = S.rsi(c)
    h5 = S.macd_hist(c)
    p, m, _, _ = S.dmi(h, l, c)
    e21 = c.ewm(span=21, adjust=False).mean()
    st = S.supertrend_dir(h, l, c)
    k = S.stochrsi_k(c)
    x15 = df.resample("15min", label="left", closed="left").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    h15 = S.macd_hist(x15.close)
    # 15-min value known at the end of a 5-min bar = last 15-min bar that had CLOSED by then
    end5 = df.index + pd.Timedelta(minutes=5)
    done15 = pd.Series(h15.values, index=x15.index + pd.Timedelta(minutes=15))
    h15_at = done15.reindex(done15.index.union(end5)).ffill().reindex(end5).values
    checks = np.vstack([(r > 50).values, (h5 > 0).values, (p > m).values, (c > e21).values, (st > 0).values,
                        np.nan_to_num(h15_at, nan=-1) > 0])
    out = df.copy()
    for name, row in zip(CHECKS, checks):
        out[name] = row
    out["align"] = checks.sum(axis=0)
    out["stoch"] = k.values
    out["on"] = (out["align"] >= cfg.get("min_align", 4)) & (out["stoch"] > cfg.get("stoch_low", 40)) & (out["stoch"] < cfg.get("stoch_high", 80))
    out.loc[out.index[:60], "on"] = False  # warm-up
    return out


def frame(bars):
    df = pd.DataFrame(bars)
    df.index = pd.to_datetime(df.pop("date").astype(str).str[:19])  # IST wall-clock time, no timezone
    return df[["open", "high", "low", "close", "volume"]].astype(float).sort_index()


# ---------------- intraday data (cached) ----------------
def intraday5(kite, sym, token, day):
    """5-min bars for `day` plus 4 calendar days of warm-up before it (cached per stock-day in data/intraday5)."""
    os.makedirs(INTRA, exist_ok=True)
    path = os.path.join(INTRA, f"{sym.replace('&', '_')}_{day}.json")
    try:
        with open(path) as fh:
            return frame(json.load(fh))
    except (OSError, ValueError):
        pass
    d = dt.date.fromisoformat(day)
    rows = kite.kc.historical_data(token, d - dt.timedelta(days=6), d, "5minute")
    time.sleep(0.35)
    bars = [dict(date=str(b["date"])[:19], open=b["open"], high=b["high"], low=b["low"], close=b["close"], volume=b["volume"]) for b in rows]
    if bars and day < dt.date.today().isoformat():
        with open(path, "w") as fh:
            json.dump(bars, fh)
    return frame(bars) if bars else None


# ---------------- entry rules on one day ----------------
def find_entry(sig, day, pivot, v50, style, cfg, last="15:00"):
    """First entry on `day` by rule `style`. sig = signals() frame. -> (time, price) or None."""
    first = S.hhmm(cfg.get("sw_entry_first", "09:20"))
    last_t = S.hhmm(last)
    d = sig[sig.index.date == dt.date.fromisoformat(day)]
    if len(d) < 3:
        return None
    if d.open.iloc[0] > pivot * 1.03:
        return None  # gapped too far above the level (same rule as the early alert)
    cumv = d.volume.cumsum()
    for j in range(1, len(d)):
        t_end_prev = d.index[j]  # previous bar (j-1) completed at the start of bar j
        if not (first <= t_end_prev.time() <= last_t):
            continue
        prev = d.iloc[j - 1]
        pace = cumv.iloc[j - 1] / max(SW.vol_fraction(t_end_prev.time()), 0.05) / v50 if v50 else 0
        b = d.iloc[j]
        if style == "volume":  # current early-alert rule: price crosses the pivot with volume on pace for 1.5x
            if b["high"] > pivot and pace >= 1.5:
                return d.index[j], max(b["open"], pivot) * (1 + SLIP / 100)
            continue
        if not (prev["on"] and prev["close"] > pivot):
            continue
        if style.startswith("option+volume") and pace < 1.5:
            continue
        if style.startswith("option6") and prev["align"] < 6:
            continue
        if b["high"] > prev["high"]:  # breaks the previous 5-min high
            return d.index[j], max(b["open"], prev["high"]) * (1 + SLIP / 100)
    return None


def daily_exit(B, i, entry):
    """Swing exits from entry day i (same as the backtest). -> (j, price, why) or (None,)*3 if still open."""
    f = SW.ema([b["c"] for b in B], 21)
    stop = max(min(b["l"] for b in B[i - 10:i]), entry * 0.92)
    if B[i]["l"] <= stop and B[i]["c"] < stop:
        return i, stop, "stop (same day)"
    for k in range(i + 1, min(i + 41, len(B))):
        if B[k]["l"] <= stop:
            return k, min(B[k]["o"], stop), "stop"
        if k - i > 5 and f[k] is not None and B[k]["c"] < f[k]:
            return k, B[k]["c"], "below 21-EMA"
    return (i + 40, B[i + 40]["c"], "40 days") if i + 40 < len(B) else (None, None, None)


STYLES = [("A volume: pivot cross + volume on pace 1.5x  [CURRENT LIVE RULE]", "volume", "15:00"),
          ("B option rules (4/6 + StochRSI 40-80) + break prev 5-min high, 09:20-15:00", "option", "15:00"),
          ("C option rules + volume on pace 1.5x", "option+volume", "15:00"),
          ("D option rules, 09:20-12:00 only (as the options strategy)", "option", "12:00"),
          ("E option rules with 6/6 checks", "option6", "15:00")]


def run_test(cfg, kite, years=4):
    """Candidate days = every day a stock on the early-alert setup (VCP + Daily + RSI>55 + NIFTY>50d at the previous
    close) traded above its pivot. Each style picks its own entry time/price on that day from 5-min bars."""
    data = SW.load_all(kite, years + 1.2, cfg)
    nok, _ = SW.nifty_ok(kite, years + 1.2)
    liq = cfg.get("sw_min_turnover_cr", 5) * 1e7
    first_day = (dt.date.today() - dt.timedelta(days=int(years * 365.25))).isoformat()
    cand = []
    for s, B in data.items():
        F = SW.features(B)
        f = F["f"]
        for i in range(261, len(B)):
            p = i - 1
            if B[i]["d"] < first_day:
                continue
            pivot = max(b["h"] for b in B[i - 20:i])
            if (F["D"][p] and nok.get(B[p]["d"], False) and f["rsi"][p] and f["rsi"][p] > 55 and f["v50"][p]
                    and (F["tv"][p] or 0) >= liq and SW.early_vcp(B, F, p) and B[i]["h"] > pivot and B[i]["o"] <= pivot * 1.03):
                cand.append((s, i, pivot, f["v50"][p]))
    print(f"{len(cand)} candidate breakout days; downloading 5-min bars (cached in data/intraday5)...")
    rows, skipped = [], 0
    for n, (s, i, pivot, v50) in enumerate(cand, 1):
        B = data[s]
        try:
            df = intraday5(kite, s, int(SW.TOKENS[s]), B[i]["d"])
        except Exception as e:
            print("  skip", s, B[i]["d"], e)
            df = None
        if df is None or len(df) < 80:
            skipped += 1
            continue
        sig = signals(df, cfg)
        for name, style, last in STYLES:
            e = find_entry(sig, B[i]["d"], pivot, v50, style, cfg, last)
            if not e:
                rows.append(dict(style=name, stock=s, day=B[i]["d"], entry_time="no entry", ret_pct=None))
                continue
            t, px = e
            j, xp, why = daily_exit(B, i, px)
            if j is None:
                continue
            rows.append(dict(style=name, stock=s, day=B[i]["d"], entry_time=t.strftime("%H:%M"), entry=round(px, 2),
                             vs_pivot_pct=round(100 * (px / pivot - 1), 2), exit_date=B[j]["d"], exit=round(xp, 2), exit_why=why,
                             days=max(j - i, 1), ret_pct=round(100 * (xp / px - 1) - SW.COST, 2)))
        if n % 100 == 0:
            print(f"  {n}/{len(cand)}")
    lines, table = [], []
    for name, _, _ in STYLES:
        g = [r for r in rows if r["style"] == name]
        t = [r for r in g if r["ret_pct"] is not None]
        if not t:
            continue
        rr = [r["ret_pct"] for r in t]
        w, l_ = [x for x in rr if x > 0], [x for x in rr if x <= 0]
        pf = sum(w) / -sum(l_) if l_ and sum(l_) else float("nan")
        days = sum(r["days"] for r in t) / len(t)
        avg = sum(rr) / len(rr)
        chase = sum(r["vs_pivot_pct"] for r in t) / len(t)
        mins = [int(r["entry_time"][:2]) * 60 + int(r["entry_time"][3:]) for r in t]
        avg_t = sum(mins) / len(mins)
        table.append(dict(style=name, candidate_days=len(g), trades=len(t), taken_pct=round(100 * len(t) / len(g)), win_pct=round(100 * len(w) / len(t)),
                          avg_pct=round(avg, 2), profit_factor=round(pf, 2), avg_days=round(days, 1), entry_above_pivot_pct=round(chase, 2),
                          avg_entry_time=f"{int(avg_t // 60):02d}:{int(avg_t % 60):02d}", total_pct=round(sum(rr), 1)))
        lines.append(f"{name}: {len(t)} trades ({100*len(t)/len(g):.0f}% of days), win {100*len(w)/len(t):.0f}%, avg {avg:+.2f}%, "
                     f"PF {pf:.2f}, entry {chase:+.1f}% above pivot at ~{int(avg_t // 60):02d}:{int(avg_t % 60):02d}, total {sum(rr):+.0f}%")
    out = os.path.join(SW.DATA, "entry_style_test.xlsx")
    files = []
    try:
        with pd.ExcelWriter(out) as xw:
            pd.DataFrame(table).to_excel(xw, sheet_name="Summary", index=False)
            pd.DataFrame(rows).to_excel(xw, sheet_name="All entries", index=False)
        files = [out]
    except Exception as e:
        print("Excel not written:", e)
    text = (f"ENTRY STYLE TEST: option-strategy entry rules vs the current early-alert entry, {years} years, "
            f"{len(cand) - skipped} breakout days with 5-min data ({skipped} skipped), {len(data)} stocks.\n"
            "Same days, same exits (10-day-low stop max 8%, close < 21-EMA after day 5, 40 days), 0.25% charges + 0.1% slippage.\n\n"
            + "\n".join(lines)
            + "\n\nCompare 'avg' (per trade) and 'total' (avg x how often it trades). A style that skips weak days can have a higher avg "
              "but a lower total. Pick with /set sw_entry_style volume | option | option+volume  (live early alerts follow it).")
    return text, files


# ---------------- live ----------------
def live_entry(kite, sym, token, today, now_t, pivot, v50, cfg):
    """Live check for one watchlist stock with the option rules -> (price, detail) or None.
    Replays today's COMPLETED 5-min bars with the backtest rule (find_entry), so a signal between two checks is not missed,
    plus the bar in progress (live price above the last completed bar's high). Alerts only if the live price is within 2%
    of the trigger price (no chasing)."""
    df = intraday5(kite, sym, token, today.isoformat())
    if df is None or len(df) < 80:
        return None
    now = pd.Timestamp(dt.datetime.combine(today, now_t))
    df = df[df.index + pd.Timedelta(minutes=5) <= now]  # completed bars only
    if len(df) < 80:
        return None
    sig = signals(df, cfg)
    style = cfg.get("sw_entry_style", "option+volume")
    last = cfg.get("sw_entry_last", "15:00")
    ltp = (kite.kc.ltp(["NSE:" + sym]).get("NSE:" + sym) or {}).get("last_price", 0)
    hit = find_entry(sig, today.isoformat(), pivot, v50, style, cfg, last)
    d = sig[sig.index.date == today]
    if not hit and len(d) and S.hhmm(cfg.get("sw_entry_first", "09:20")) <= now_t <= S.hhmm(last):
        prev = d.iloc[-1]  # bar in progress: live price breaks the last completed bar's high
        pace = d.volume.sum() / max(SW.vol_fraction(now_t), 0.05) / v50 if v50 else 0
        ok = prev["on"] and prev["close"] > pivot and d.open.iloc[0] <= pivot * 1.03 and ltp > prev["high"]
        ok = ok and (style != "option+volume" or pace >= 1.5) and (style != "option6" or prev["align"] >= 6)
        if ok:
            hit = (now, prev["high"] * (1 + SLIP / 100))
    if not hit or not ltp or ltp > hit[1] * 1.02 or ltp <= pivot:
        return None  # no trigger, price ran away (> 2% above the trigger) or price is back under the level
    t, trig = hit
    row = sig[sig.index < t].iloc[-1] if (sig.index < t).any() else d.iloc[-1]
    pace = d.volume.sum() / max(SW.vol_fraction(now_t), 0.05) / v50 if v50 else 0
    return ltp, (f"option-style entry: {int(row['align'])}/6 checks, StochRSI {row['stoch']:.0f}, broke the 5-min high "
                 f"at {t:%H:%M} (trigger {trig:.2f}), volume pace {pace:.1f}x")


def status_now(kite, sym, token, level, cfg, now=None):
    """One-line options-rule status on the latest COMPLETED 5-min bar, for /plan."""
    now = now or dt.datetime.now()
    df = intraday5(kite, sym, token, now.date().isoformat())
    if df is None or len(df) < 80:
        return "Options rule (5-min): not enough intraday data"
    df = df[df.index + pd.Timedelta(minutes=5) <= pd.Timestamp(now)]
    if len(df) < 80:
        return "Options rule (5-min): not enough intraday data"
    b = signals(df, cfg).iloc[-1]
    ticks = " ".join(("\u2713" if b[c] else "\u2717") + c for c in CHECKS)
    on = bool(b["on"])
    t = (f"Options rule now (5-min bar {b.name:%d-%b %H:%M}): {int(b['align'])}/6 [{ticks}], StochRSI {b['stoch']:.0f} "
         f"(needs {cfg.get('stoch_low', 40)}-{cfg.get('stoch_high', 80)}) -> {'ON' if on else 'OFF'}")
    if on and b["close"] > level:
        t += f"\n   BUY TRIGGER: price above {b['high']:.2f} (this 5-min bar's high), not more than 2% above it"
    elif on:
        t += f"\n   Signal ON, but the 5-min close {b['close']:.2f} is below the level {level:.2f}: wait for a close above it"
    else:
        t += "\n   No entry now: wait until >= %d checks agree and StochRSI is in range" % cfg.get("min_align", 4)
    return t


def live_retest(kite, sym, token, today, now_t, level, v50, cfg, day_low):
    """Intraday RETEST entry with the options rules: today the price dipped to within 1% of the breakout level
    (day_low), a completed 5-min bar closed back above the level with the signal ON, and the price breaks its high."""
    if not day_low or day_low > level * SW.RETEST_BAND:
        return None
    return live_entry(kite, sym, token, today, now_t, level, v50, dict(cfg, sw_entry_style="option"))


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    cfg = SW.load_cfg()
    kite = SW.Kite(cfg)
    if not kite.logged_in():
        SW.tg_send(cfg, "Entry style test: Kite not logged in - send /login, then /entrytest.")
        sys.exit()
    try:
        text, files = run_test(cfg, kite, int(sys.argv[2]) if len(sys.argv) > 2 else 4)
        SW.tg_send(cfg, text, files)
        SW.safe_print(text)
    except Exception as e:
        SW.tg_send(cfg, f"Entry style test failed: {type(e).__name__}: {e}")
        raise
