#!/usr/bin/env python3
"""What happened after a big investor BOUGHT? 10 years of NSE BLOCK deals for one client (bulk only if asked).

  python deal_study.py "SOCIETE GENERALE"          (default client; about 5-10 minutes the first time)
  python deal_study.py "GOLDMAN SACHS" --years 5
  python deal_study.py "GOLDMAN SACHS" --bulk      (block + bulk; also when setting sw_deal_kinds is "all")
Telegram: /dealstudy SOCIETE GENERALE

Steps
 1. NSE historical block deals (bulk too with --bulk), 90-day windows (NSE refuses longer ranges), cached in data/deal_history/.
 2. Keep BUY deals whose client name contains the text (case-insensitive). A client that bought AND sold the same stock
    on the same day is trading/market-making, not investing: those round trips are dropped. Several buys of one stock on
    one day are merged (weighted average price).
 3. Kite daily prices for 63 trading days (~3 months) after each deal. Entry = next day's OPEN (you only see the deal
    after the close), charges 0.25%.
 4. Per deal: return after 5/10/20/40/63 days, best gain within 3 months and the day it came, worst drop, and a simple
    rule: sell at +10% target or -10% stop, else after 63 days. NIFTY 50 over the same days for comparison.
Result -> Telegram summary + data/deal_study_<client>.xlsx. Reads data only, places no orders.
Limits: stocks renamed or delisted since the deal have no Kite prices and are skipped (listed in the Excel).
"""
import datetime as dt
import json
import os
import re
import statistics as st
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from backtest import load_cfg  # noqa: E402
from kite_io import Kite  # noqa: E402
import swing_deals as SD  # noqa: E402
import stock_swing as SS  # noqa: E402

DATA = os.path.join(HERE, "data")
HIST = os.path.join(DATA, "deal_history")
COST, HOLD, TGT, STOP = 0.25, 63, 10.0, 10.0
MARKS = (5, 10, 20, 40, 63)


def nse_history(years, log=print, kinds=("block",)):
    """All block (and bulk if asked) deals for `years`, in 90-day windows; finished windows are cached on disk.
    Returns (rows, failed windows, last NSE error). Stops early if NSE refuses the first windows."""
    os.makedirs(HIST, exist_ok=True)
    nh = SD.NSEHist()
    end = dt.date.today()
    start = end - dt.timedelta(days=int(years * 365.25))
    rows, fails, tried = [], 0, 0
    for kind in kinds:
        b = end
        while b > start:
            a = max(b - dt.timedelta(days=89), start)
            path = os.path.join(HIST, f"{kind}_{a}_{b}.json")
            got = None
            if os.path.exists(path) and b < end - dt.timedelta(days=7):  # old windows never change
                with open(path) as fh:
                    got = json.load(fh)
            else:
                tried += 1
                got = nh.get(kind, a, b)
                if got is None:
                    time.sleep(5)
                    nh.warm()
                    got = nh.get(kind, a, b)
                if got is None:
                    fails += 1
                    log(f"  NSE {kind} {a}..{b} failed: {nh.last_error}")
                    if fails >= 3 and fails == tried:  # nothing works: stop instead of hammering NSE
                        return rows, fails, nh.last_error
                else:
                    with open(path, "w") as fh:
                        json.dump(got, fh)
                time.sleep(1.2)
            if got:
                rows += SD.parse_api(got, kind)
            b = a - dt.timedelta(days=1)
        log(f"  {kind} deals downloaded")
    return rows, fails, nh.last_error


def client_buys(rows, text):
    pat = re.compile(re.escape(text), re.I)
    mine = [r for r in rows if pat.search(r["client"] or "")]
    sells = {(r["date"], r["symbol"], r["client"]) for r in mine if r["side"].startswith("S")}
    out = {}
    for r in mine:
        if not r["side"].startswith("B") or (r["date"], r["symbol"], r["client"]) in sells:
            continue
        k = (r["date"], r["symbol"])
        o = out.setdefault(k, dict(date=r["date"], symbol=r["symbol"], qty=0.0, value=0.0, kinds=set(), clients=set()))
        o["qty"] += r["qty"]
        o["value"] += r["qty"] * r["price"]
        o["kinds"].add(r["kind"])
        o["clients"].add(r["client"])
    res = []
    for o in out.values():
        o["price"] = o["value"] / o["qty"]
        o["cr"] = o["value"] / 1e7
        o["kinds"] = "+".join(sorted(o["kinds"]))
        o["clients"] = "; ".join(sorted(o["clients"]))[:120]
        res.append(o)
    trips = len({(r["date"], r["symbol"]) for r in mine if (r["date"], r["symbol"], r["client"]) in sells})
    return sorted(res, key=lambda x: x["date"]), trips, len(mine)


def forward(B, deal_date):
    """Metrics for the 63 trading days after the deal (entry next day's open)."""
    idx = next((i for i, b in enumerate(B) if b["d"] > deal_date), None)
    if idx is None:
        return None
    e = B[idx]["o"]
    path = B[idx:idx + HOLD]
    if not path or e <= 0:
        return None
    m = dict(entry_date=B[idx]["d"], entry=e, days_available=len(path))
    for k in MARKS:
        m[f"ret_{k}d"] = round(100 * (path[k - 1]["c"] / e - 1) - COST, 2) if len(path) >= k else None
    hi = max(range(len(path)), key=lambda j: path[j]["h"])
    lo = min(range(len(path)), key=lambda j: path[j]["l"])
    m.update(best_pct=round(100 * (path[hi]["h"] / e - 1), 2), best_day=hi + 1,
             worst_pct=round(100 * (path[lo]["l"] / e - 1), 2), worst_day=lo + 1)
    t, sp = e * (1 + TGT / 100), e * (1 - STOP / 100)
    for j, b in enumerate(path):
        if b["l"] <= sp:  # stop first if both in one day (conservative)
            m.update(rule_exit="stop -10%", rule_pct=round(-STOP - COST, 2), rule_days=j + 1)
            break
        if b["h"] >= t:
            m.update(rule_exit="target +10%", rule_pct=round(TGT - COST, 2), rule_days=j + 1)
            break
    else:
        if len(path) >= HOLD:
            m.update(rule_exit="63 days", rule_pct=round(100 * (path[-1]["c"] / e - 1) - COST, 2), rule_days=len(path))
    return m


def stats(v):
    v = [x for x in v if x is not None]
    if not v:
        return "n/a"
    return f"avg {st.mean(v):+.2f}%, median {st.median(v):+.2f}%, win {100*sum(x > 0 for x in v)/len(v):.0f}% (n={len(v)})"


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    argv, years = sys.argv[1:], 10.0
    bulk = "--bulk" in argv
    argv = [a for a in argv if a != "--bulk"]
    if "--years" in argv:
        k = argv.index("--years")
        years = float(argv[k + 1])
        argv = argv[:k] + argv[k + 2:]
    client = " ".join(argv).strip() or "SOCIETE GENERALE"
    cfg = load_cfg()
    kinds = ("block", "bulk") if bulk or cfg.get("sw_deal_kinds", "block") == "all" else ("block",)
    label = " + ".join(kinds)
    kite = Kite(cfg)
    if not kite.logged_in():
        SS.tg_send(cfg, "Deal study: Kite not logged in - send /login, then /dealstudy again.")
        return
    SS.tg_send(cfg, f"Deal study started: {client}, {years:g} years of NSE {label} deals. This takes 5-15 minutes.")
    rows, fails, err = nse_history(years, kinds=kinds)
    if not rows:
        SS.tg_send(cfg, "Deal study: NSE refused the deal history (" + (err or "no data") + "). Windows already downloaded are "
                   "kept in data/deal_history, so a later run continues from there. Try again in a few hours; if it keeps "
                   "failing, send this message to Claude.")
        return
    buys, trips, n_client = client_buys(rows, client)
    tok = {i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("NSE")}
    start = dt.date.fromisoformat(min((b["date"] for b in buys), default=dt.date.today().isoformat())) - dt.timedelta(days=10)
    nifty = SS.daily(kite, "NIFTY_50_INDEX", SS.NIFTY_TOKEN, start)
    res, skipped = [], []
    for b in buys:
        t = tok.get(b["symbol"])
        if not t:
            skipped.append(dict(b, why="no Kite symbol today (renamed/delisted/SME)"))
            continue
        try:
            B = SS.daily(kite, b["symbol"], int(t), start)
        except Exception as e:
            skipped.append(dict(b, why=f"price download failed: {e}"))
            continue
        m = forward(B, b["date"])
        if not m:
            skipped.append(dict(b, why="no prices after the deal"))
            continue
        n = forward(nifty, b["date"])
        if n:
            m["nifty_ret_63d"] = n.get("ret_63d")
            m["excess_63d"] = round(m["ret_63d"] - n["ret_63d"], 2) if m.get("ret_63d") is not None and n.get("ret_63d") is not None else None
        res.append(dict(b, **m))
    full = [r for r in res if r.get("ret_63d") is not None]
    rule = [r for r in res if r.get("rule_pct") is not None]
    tgt = [r for r in rule if r["rule_exit"].startswith("target")]
    lines = [f"Deal study: '{client}' BUY deals, NSE {label} deals only, last {years:g} years",
             f"{n_client} deal rows matched; {trips} same-day buy+sell round trips dropped; {len(buys)} buys "
             f"(stock-days); {len(res)} with prices, {len(skipped)} skipped" + (f"; {fails} NSE windows failed" if fails else ""),
             "Entry = next day's open after the deal, 0.25% charges.", ""]
    for k in MARKS:
        lines.append(f"After {k:>2} days: " + stats([r.get(f"ret_{k}d") for r in res]))
    if full:
        lines += ["",
                  f"NIFTY same 63 days: avg {st.mean(r['nifty_ret_63d'] for r in full if r.get('nifty_ret_63d') is not None):+.2f}% "
                  f"-> excess over NIFTY {stats([r.get('excess_63d') for r in full])}",
                  f"Best gain within 3 months: avg {st.mean(r['best_pct'] for r in res):+.1f}%, median {st.median(r['best_pct'] for r in res):+.1f}%, "
                  f"reached on day {st.median(r['best_day'] for r in res):.0f} (median)",
                  f"Worst drop within 3 months: avg {st.mean(r['worst_pct'] for r in res):+.1f}%, median {st.median(r['worst_pct'] for r in res):+.1f}%"]
    if rule:
        lines += ["", f"Rule +10% target / -10% stop / max 63 days: {len(rule)} trades, avg {st.mean(r['rule_pct'] for r in rule):+.2f}%/trade, "
                      f"holding {st.mean(r['rule_days'] for r in rule):.0f} days avg",
                  f"  target hit {100*len(tgt)/len(rule):.0f}% (in {st.median(r['rule_days'] for r in tgt) if tgt else 0:.0f} days median), "
                  f"stop {100*sum(r['rule_exit'].startswith('stop') for r in rule)/len(rule):.0f}%, "
                  f"time exit {100*sum(r['rule_exit'] == '63 days' for r in rule)/len(rule):.0f}%"]
    yrs = {}
    for r in full:
        yrs.setdefault(r["date"][:4], []).append(r["ret_63d"])
    if yrs:
        lines += ["", "By year (avg 63-day return): " + ", ".join(f"{y} {st.mean(v):+.1f}% ({len(v)})" for y, v in sorted(yrs.items()))]
    big = sorted(res, key=lambda r: -r["cr"])[:8]
    if big:
        lines += ["", "Biggest buys:"] + [f"  {r['date']} {r['symbol']} Rs {r['cr']:,.0f} cr @ {r['price']:,.2f} -> 63d "
                                         f"{r.get('ret_63d') if r.get('ret_63d') is not None else 'n/a'}%, best {r['best_pct']:+.1f}% (day {r['best_day']})"
                                         for r in big]
    lines += ["", "Past results, paper research only. A bank like SocGen often buys for clients/derivative hedges, not as a view."]
    text = "\n".join(lines)
    safe = re.sub(r"[^A-Za-z0-9]+", "_", client).strip("_")[:30]
    out = os.path.join(DATA, f"deal_study_{safe}.xlsx")
    files = []
    try:
        import pandas as pd
        with pd.ExcelWriter(out) as xw:
            pd.DataFrame([{"line": x} for x in lines]).to_excel(xw, sheet_name="Summary", index=False)
            pd.DataFrame(res).to_excel(xw, sheet_name="Deals + 3 months", index=False)
            pd.DataFrame(skipped).to_excel(xw, sheet_name="Skipped", index=False)
        files = [out]
    except Exception as e:
        print("Excel not written:", e)
    SS.tg_send(cfg, text, files)
    print(text)


if __name__ == "__main__":
    main()
