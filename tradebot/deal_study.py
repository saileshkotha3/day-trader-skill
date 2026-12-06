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


def client_buys(rows, text, min_cr=0):
    """BUY deals of clients matching `text` ("ALL" = every client). Round trips dropped; with min_cr only buys of at
    least that size (Rs crore, per stock-day) are kept."""
    pat = re.compile("" if text.upper() == "ALL" else re.escape(text), re.I)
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
        if o["cr"] >= min_cr:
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


ENTRIES = [
    ("next open", "buy at the next day's open"),
    ("trend only", "next open, only if the stock is in a Daily uptrend (50>150>200 DMA) on the deal day"),
    ("wait 10d above deal", "after 10 days, buy only if the close is above the deal price"),
    ("wait 20d above deal", "after 20 days, buy only if the close is above the deal price"),
    ("dip then recover", "after a dip of 5%+ below the deal price, buy the first close back above it (within 60 days)"),
    ("breakout after deal", "buy the first close above the 20-day high (and above the deal price) within 40 days"),
]
EXITS = [
    ("+10/-10 (current)", dict(tgt=10, stop=10, hold=63)),
    ("hold 40d, no stop", dict(hold=40)),
    ("hold 63d, no stop", dict(hold=63)),
    ("-15% stop, hold 63d", dict(stop=15, hold=63)),
    ("+20/-15, hold 63d", dict(tgt=20, stop=15, hold=63)),
    ("+25/-12, hold 63d", dict(tgt=25, stop=12, hold=63)),
    ("21-EMA trail (after day 5), -10%, 63d", dict(stop=10, hold=63, ema=True)),
]


def entry_index(B, F, i0, deal_px, how):
    """Index of the entry bar (bought at its open) or None."""
    n = len(B)
    if how == "next open":
        return i0
    if how == "trend only":
        return i0 if i0 >= 1 and F["D"][i0 - 1] else None
    if how.startswith("wait"):
        k = i0 + (9 if "10d" in how else 19)
        return k + 1 if k + 1 < n and B[k]["c"] > deal_px else None
    if how == "dip then recover":
        dipped = False
        for k in range(i0, min(i0 + 60, n - 1)):
            dipped = dipped or B[k]["l"] <= deal_px * 0.95
            if dipped and B[k]["c"] > deal_px:
                return k + 1
        return None
    if how == "breakout after deal":
        for k in range(max(i0, 20), min(i0 + 40, n - 1)):
            if B[k]["c"] > max(b["h"] for b in B[k - 20:k]) and B[k]["c"] > deal_px:
                return k + 1
        return None


def exit_trade(B, F, e, x):
    """(exit index, exit price) for entry at B[e] open with exit rule x, or None if not enough data."""
    px = B[e]["o"]
    tg = px * (1 + x["tgt"] / 100) if x.get("tgt") else None
    sp = px * (1 - x["stop"] / 100) if x.get("stop") else None
    last = e + x["hold"] - 1
    if last >= len(B):
        return None
    for j in range(e, last + 1):
        b = B[j]
        if sp and b["l"] <= sp:
            return j, min(b["o"], sp) if j > e else sp
        if tg and b["h"] >= tg:
            return j, max(b["o"], tg) if j > e else tg
        if x.get("ema") and j - e >= 5 and F["f"]["e21"][j] is not None and b["c"] < F["f"]["e21"][j]:
            return j, b["c"]
    return last, B[last]["c"]


def strategy_table(deals, nifty_ok_by_date, nifty_bars):
    """deals: list of (deal dict, bars, feats). Every entry x exit x (NIFTY filter off/on) combination."""
    nidx = {b["d"]: i for i, b in enumerate(nifty_bars)}
    rows = []
    for en, _ in ENTRIES:
        for xn, x in EXITS:
            for nf in (False, True):
                tr = []
                for d, B, F in deals:
                    i0 = next((i for i, b in enumerate(B) if b["d"] > d["date"]), None)
                    if i0 is None:
                        continue
                    e = entry_index(B, F, i0, d["price"], en)
                    if e is None or e >= len(B):
                        continue
                    if nf and not nifty_ok_by_date.get(B[e - 1]["d"], False):
                        continue
                    ex = exit_trade(B, F, e, x)
                    if not ex:
                        continue
                    j, xp = ex
                    r = 100 * (xp / B[e]["o"] - 1) - COST
                    ni, nj = nidx.get(B[e]["d"]), nidx.get(B[j]["d"])
                    nr = 100 * (nifty_bars[nj]["c"] / nifty_bars[ni]["o"] - 1) if ni is not None and nj is not None else None
                    tr.append(dict(r=r, days=j - e + 1, date=B[e]["d"], deal=d["date"], ex=None if nr is None else r - nr))
                if len(tr) < 5:
                    continue
                v = [t["r"] for t in tr]
                w, l = [x_ for x_ in v if x_ > 0], [x_ for x_ in v if x_ <= 0]
                exs = [t["ex"] for t in tr if t["ex"] is not None]
                rows.append(dict(entry=en, exit=xn, nifty_filter="on" if nf else "off", trades=len(v),
                                 events=len({t["deal"] for t in tr}), win_pct=round(100 * len(w) / len(v)),
                                 avg_pct=round(st.mean(v), 2), median_pct=round(st.median(v), 2),
                                 pf=round(sum(w) / -sum(l), 2) if l and sum(l) else None,
                                 avg_days=round(st.mean(t["days"] for t in tr), 1),
                                 pct_per_day=round(st.mean(v) / st.mean(t["days"] for t in tr), 3),
                                 vs_nifty=round(st.mean(exs), 2) if exs else None,
                                 worst=round(min(v), 1)))
    return sorted(rows, key=lambda r: -r["avg_pct"])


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
    min_cr = cfg.get("sw_deal_min_cr", 25) if client.upper() == "ALL" else 0
    buys, trips, n_client = client_buys(rows, client, min_cr)
    tok = {i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("NSE")}
    start = dt.date.fromisoformat(min((b["date"] for b in buys), default=dt.date.today().isoformat())) - dt.timedelta(days=420)  # ~1 year before the first deal: trend filters need 200+ days of history
    nifty = SS.daily(kite, "NIFTY_50_INDEX", SS.NIFTY_TOKEN, start)
    res, skipped, study = [], [], []
    feats_cache = {}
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
        if len(B) >= 300:
            if b["symbol"] not in feats_cache:
                feats_cache[b["symbol"]] = SS.features(B)
            study.append((b, B, feats_cache[b["symbol"]]))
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
    strat = []
    if study:
        c = [b["c"] for b in nifty]
        m50 = SS.sma(c, 50)
        nok = {b["d"]: (m50[i] is not None and c[i] > m50[i]) for i, b in enumerate(nifty)}
        strat = strategy_table(study, nok, nifty)
        events = len({d["date"] for d, _, _ in study})
        good = [r for r in strat if r["trades"] >= max(8, len(study) // 4)]
        cur = next((r for r in strat if r["entry"] == "next open" and r["exit"].startswith("+10/-10") and r["nifty_filter"] == "off"), None)
        lines += ["", f"STRATEGY TEST ({len(study)} deals on {events} different days; {len(strat)} combinations, "
                      f"showing the best with at least {max(8, len(study) // 4)} trades):"]
        for r in good[:8]:
            lines.append(f"  {r['avg_pct']:+.2f}%/trade, win {r['win_pct']}%, PF {r['pf']}, {r['avg_days']:.0f} days, vs NIFTY "
                         f"{r['vs_nifty']:+.2f}% | {r['entry']} + {r['exit']}" + (" + NIFTY>50d" if r["nifty_filter"] == "on" else "")
                         + f" ({r['trades']} tr, {r['events']} days)")
        if cur:
            lines.append(f"  current rule: {cur['avg_pct']:+.2f}%/trade, win {cur['win_pct']}% (next open + {cur['exit']})")
        if events < 20:
            lines.append(f"  CAUTION: only {events} different deal days - the 'best' rule may be luck. Run /dealstudy ALL to test on "
                         "every big block buy before trusting it.")
        lines.append("  Entries: " + "; ".join(f"{n} = {d}" for n, d in ENTRIES))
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
            if strat:
                pd.DataFrame(strat).to_excel(xw, sheet_name="Strategies", index=False)
        files = [out]
    except Exception as e:
        print("Excel not written:", e)
    SS.tg_send(cfg, text, files)
    print(text)


if __name__ == "__main__":
    main()
