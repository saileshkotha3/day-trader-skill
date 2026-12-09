#!/usr/bin/env python3
"""IPO base breakout test: do new listings that break above their highest price since listing make good swing trades?
Run from Telegram with /ipotest (or on the PC: python ipo_test.py) after Kite login. 15-30 minutes the first time.

Universe: every NSE equity in Kite's instrument list (ETFs, SGBs, -BE/-SM series skipped) whose first daily candle is
inside the last ~5.2 years (= listed since about early 2021). Only stocks still listed today are in Kite's list, so
delisted failures are missing (results look somewhat better than reality).

Signal (daily close), 10 to 300 trading days after listing:
  close > highest high since listing (before that day)  AND  volume >= 1.5x its 20-day average
  AND 20-day average traded value >= Rs 5 cr.  One trade per stock at a time.
Entry at that close. Exits = the same tested swing exits: stop at the 10-day low (max 8% below entry),
after day 5 a close below the 21-day EMA, or 40 trading days. 0.25% charges.
Splits: age since listing, volume >= 2x, NIFTY above / below its 50-day average, first breakout vs later ones.
Reads data only - places no orders. Result -> Telegram + Excel (data/ipo_test.xlsx).
"""
import datetime as dt
import os
import statistics as st
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as S  # noqa: E402

WINDOW = 1890  # days: one Kite daily call per stock
SKIP_WORDS = ("ETF", "BEES", "FUND", "GILT", "LIQUID")


def candidates(kite):
    out = []
    for x in kite.kc.instruments("NSE"):
        s, name = x["tradingsymbol"], (x.get("name") or "").upper()
        if x.get("instrument_type") != "EQ" or x.get("segment") != "NSE" or "-" in s or s.startswith("SGB"):
            continue
        if any(w in s.upper() or w in name for w in SKIP_WORDS):
            continue
        out.append((s, int(x["instrument_token"])))
    return out


def run(B, i, e21):
    entry = B[i]["c"]
    stop = max(min(b["l"] for b in B[i - 10:i]), entry * 0.92)
    for j in range(i + 1, min(i + 41, len(B))):
        if B[j]["l"] <= stop:
            return j, min(B[j]["o"], stop), "stop"
        if j - i > 5 and B[j]["c"] < e21[j]:
            return j, B[j]["c"], "ema"
    j = i + 40
    return (j, B[j]["c"], "40d") if j < len(B) else (None, None, None)


def trades_for(sym, B, nok):
    C = [b["c"] for b in B]
    e21 = S.ema(C, 21)
    out, free, n_bo = [], 0, 0
    for i in range(10, min(len(B) - 1, 301)):
        ath = max(b["h"] for b in B[:i])
        if B[i]["c"] <= ath:
            continue
        lb = B[max(0, i - 20):i]
        vavg = sum(b["v"] for b in lb) / len(lb) or 1
        tv = sum(b["c"] * b["v"] for b in lb) / len(lb) / 1e7
        vx = B[i]["v"] / vavg
        if vx < 1.5 or tv < 5:
            continue
        n_bo += 1
        if i < free:
            continue
        j, px, why = run(B, i, e21)
        if j is None:
            continue
        free = j + 1
        out.append(dict(stock=sym, listed=B[0]["d"], day=B[i]["d"], age=i, vol_x=round(vx, 1),
                        nifty_ok=nok.get(B[i]["d"]), nth=n_bo, entry=round(B[i]["c"], 2), exit_day=B[j]["d"],
                        exit=round(px, 2), why=why, days=j - i, ret=round(100 * (px / B[i]["c"] - 1) - S.COST, 2)))
    return out


def stats(rows):
    if not rows:
        return "n=0"
    r = [x["ret"] for x in rows]
    return (f"n={len(r)} win {100 * sum(x > 0 for x in r) / len(r):.0f}% avg {st.mean(r):+.2f}% "
            f"median {st.median(r):+.1f}% days {st.mean(x['days'] for x in rows):.0f}")


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    cfg = S.load_cfg()
    kite = S.Kite(cfg)
    if not kite.logged_in():
        S.tg_send(cfg, "IPO test: Kite not logged in - send /login, then /ipotest.")
        return
    start = dt.date.today() - dt.timedelta(days=WINDOW)
    cand = candidates(kite)
    print(f"IPO test: checking {len(cand)} NSE equities for listings since {start} ...")
    NB = S.daily(kite, "NIFTY_50_INDEX", S.NIFTY_TOKEN, start - dt.timedelta(days=120))
    nc = [b["c"] for b in NB]
    nm = S.sma(nc, 50)
    nok = {b["d"]: (nm[k] is not None and nc[k] > nm[k]) for k, b in enumerate(NB)}
    rows, listed = [], 0
    for n, (sym, tok) in enumerate(cand, 1):
        try:
            B = S.daily(kite, sym, tok, start)
        except Exception as e:
            print(" ", sym, e)
            B = []
        if B and dt.date.fromisoformat(B[0]["d"]) > start + dt.timedelta(days=15) and len(B) >= 30:
            listed += 1
            rows += trades_for(sym, B, nok)
        if n % 100 == 0:
            print(f"  {n}/{len(cand)}  listings so far {listed}, trades {len(rows)}")
    if not rows:
        S.tg_send(cfg, f"IPO test: no trades found ({listed} new listings checked).")
        return
    g = lambda f: [x for x in rows if f(x)]
    lines = [f"\U0001f195 IPO BASE BREAKOUT TEST - {listed} NSE listings since {start:%b %Y} (still listed today)",
             "Signal: close above the highest price since listing, volume >= 1.5x 20-day avg, value >= Rs 5 cr/day,",
             "10-300 days after listing. Buy at that close; tested swing exits (10-day-low stop max 8%, 21-EMA after day 5, 40 days).",
             "",
             "ALL                         " + stats(rows),
             "NIFTY > 50-day avg          " + stats(g(lambda x: x["nifty_ok"])),
             "NIFTY < 50-day avg          " + stats(g(lambda x: x["nifty_ok"] is False)),
             "volume >= 2x                " + stats(g(lambda x: x["vol_x"] >= 2)),
             "volume >= 2x + NIFTY ok     " + stats(g(lambda x: x["vol_x"] >= 2 and x["nifty_ok"])),
             "first breakout only        " + stats(g(lambda x: x["nth"] == 1)),
             "age 10-60 days              " + stats(g(lambda x: x["age"] <= 60)),
             "age 61-150 days             " + stats(g(lambda x: 60 < x["age"] <= 150)),
             "age 151-300 days            " + stats(g(lambda x: x["age"] > 150)),
             ""]
    for y in sorted({x["day"][:4] for x in rows}):
        lines.append(f"{y}  " + stats(g(lambda x, y=y: x["day"][:4] == y)))
    lines += ["", "Compare: the normal breakout rule (300+ days of history) tested about +1.7%/trade, 41% win.",
              "Research only - the bot never places orders."]
    text = "\n".join(lines)
    files = []
    try:
        import pandas as pd
        path = os.path.join(S.DATA, "ipo_test.xlsx")
        pd.DataFrame(rows).to_excel(path, index=False)
        files.append(path)
    except Exception as e:
        text += f"\n(Excel failed: {e})"
    S.tg_send(cfg, text, files)
    print(text)


if __name__ == "__main__":
    main()
