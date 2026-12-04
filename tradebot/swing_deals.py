#!/usr/bin/env python3
"""NSE block deals (bulk deals optional: setting sw_deal_kinds "all") for the stock swing desk.

Sources (public NSE data, published after the close):
  today      https://nsearchives.nseindia.com/content/equities/block.csv  and  bulk.csv
  history    https://www.nseindia.com/api/historical/block-deals?from=DD-MM-YYYY&to=DD-MM-YYYY  (and bulk-deals; needs NSE
             cookies, may be blocked) -> plus our own archive data/deals/*.csv, saved every evening, so history builds up anyway.
A client who bought AND sold the same stock on the same day is a trader (round trip), not an investor: ignored in net totals.

  python swing_deals.py              print the last 30 days of deals summary (manual check)
"""
import csv
import datetime as dt
import io
import json
import os
import re
import sys

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ARCH = os.path.join(HERE, "data", "deals")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
      "Accept": "text/csv,application/json,*/*", "Referer": "https://www.nseindia.com/"}
TODAY_CSV = {"block": "https://nsearchives.nseindia.com/content/equities/block.csv",
             "bulk": "https://nsearchives.nseindia.com/content/equities/bulk.csv"}
HIST_API = "https://www.nseindia.com/api/historical/{kind}-deals?from={a}&to={b}"


def _num(x):
    try:
        return float(str(x).replace(",", "").strip() or 0)
    except ValueError:
        return 0.0


def _date(x):
    x = str(x).strip()
    for f in ("%d-%b-%Y", "%d-%m-%Y", "%Y-%m-%d", "%d %b %Y"):
        try:
            return dt.datetime.strptime(x[:11], f).date()
        except ValueError:
            pass
    return None


def parse_csv(text, kind):
    rows = []
    rd = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    for r in rd:
        r = {k.strip(): (v or "").strip() for k, v in r.items() if k}
        if not r.get("Symbol"):
            continue
        qty, px = _num(r.get("Quantity Traded")), _num(r.get("Trade Price / Wght. Avg. Price"))
        d = _date(r.get("Date", ""))
        if not d or not qty:
            continue
        rows.append(dict(kind=kind, date=d.isoformat(), symbol=r["Symbol"], client=r.get("Client Name", ""),
                         side=r.get("Buy/Sell", "").upper(), qty=qty, price=px, cr=qty * px / 1e7))
    return rows


def parse_api(js, kind):
    """NSE historical API JSON -> rows. Field names vary a little, so match by keyword."""
    data = js.get("data", js) if isinstance(js, dict) else js
    rows = []
    for x in data or []:
        g = lambda *keys: next((x[k] for key in keys for k in x if k.upper() == "BD_" + key), None) or \
            next((x[k] for key in keys for k in x if key in k.upper()), "")
        d = _date(g("DT_DATE", "DATE"))
        qty, px = _num(g("QTY_TRD", "QTY")), _num(g("TP_WATP", "WATP", "PRICE"))
        sym = g("SYMBOL")
        if not (d and qty and sym):
            continue
        rows.append(dict(kind=kind, date=d.isoformat(), symbol=str(sym).strip(), client=str(g("CLIENT_NAME", "CLIENT")).strip(),
                         side=str(g("BUY_SELL", "BUYSELL")).upper().strip(), qty=qty, price=px, cr=qty * px / 1e7))
    return rows


def fetch_today(session=None, kinds=("block",)):
    """Download today's block.csv / bulk.csv and archive them by their trade date."""
    s = session or requests.Session()
    out = []
    os.makedirs(ARCH, exist_ok=True)
    for kind, url in TODAY_CSV.items():
        if kind not in kinds:
            continue
        try:
            r = s.get(url, headers=UA, timeout=25)
            r.raise_for_status()
            rows = parse_csv(r.text, kind)
            if rows:
                with open(os.path.join(ARCH, f"{kind}_{rows[0]['date']}.csv"), "w", encoding="utf-8") as fh:
                    fh.write(r.text)
            out += rows
        except Exception as e:
            print(kind, "deals download failed:", e)
    return out


def fetch_history(days=30, session=None, kinds=("block",)):
    s = session or requests.Session()
    out = []
    try:
        s.get("https://www.nseindia.com/", headers=UA, timeout=15)
        end = dt.date.today()
        for kind in kinds:
            b = end
            while (end - b).days < days:  # 90-day windows (NSE refuses long ranges)
                a = max(b - dt.timedelta(days=89), end - dt.timedelta(days=days))
                r = s.get(HIST_API.format(kind=kind, a=a.strftime("%d-%m-%Y"), b=b.strftime("%d-%m-%Y")), headers=UA, timeout=25)
                r.raise_for_status()
                out += parse_api(r.json(), kind)
                b = a - dt.timedelta(days=1)
    except Exception as e:
        print("NSE deal history not available (using the local archive):", e)
    return out


def load_archive(days=30, kinds=("block",)):
    out = []
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    if not os.path.isdir(ARCH):
        return out
    for fn in os.listdir(ARCH):
        m = re.match(r"(block|bulk)_(\d{4}-\d{2}-\d{2})\.csv$", fn)
        if m and m.group(2) >= cut and m.group(1) in kinds:
            with open(os.path.join(ARCH, fn), encoding="utf-8") as fh:
                out += parse_csv(fh.read(), m.group(1))
    return out


def load_recent(days=30, kinds=("block",)):
    s = requests.Session()
    rows = fetch_today(s, kinds) + fetch_history(days, s, kinds) + load_archive(days, kinds)
    seen, out = set(), []
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    for r in rows:
        k = (r["kind"], r["date"], r["symbol"], r["client"].upper()[:40], r["side"], int(r["qty"]))
        if k in seen or r["date"] < cut:
            continue
        seen.add(k)
        out.append(r)
    return out


def summarize(rows, days=None):
    """{symbol: dict(buy_cr, sell_cr, net_cr, last, lines, buy_px)} - same-day round trips excluded."""
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat() if days else ""
    by = {}
    for r in rows:
        if r["date"] >= cut:
            by.setdefault(r["symbol"], []).append(r)
    out = {}
    for sym, rs in by.items():
        trip = {(x["date"], x["client"]) for x in rs if x["side"] == "BUY"} & {(x["date"], x["client"]) for x in rs if x["side"] == "SELL"}
        keep = [x for x in rs if (x["date"], x["client"]) not in trip]
        buy = sum(x["cr"] for x in keep if x["side"] == "BUY")
        sell = sum(x["cr"] for x in keep if x["side"] == "SELL")
        bq = sum(x["qty"] for x in keep if x["side"] == "BUY")
        keep.sort(key=lambda x: -x["cr"])
        lines = [f"{'BUY ' if x['side'] == 'BUY' else 'SELL'} {x['client'][:38]} Rs {x['cr']:,.1f} cr @ {x['price']:,.2f} "
                 f"({x['date'][5:]}, {x['kind']})" for x in keep[:3]]
        out[sym] = dict(buy_cr=buy, sell_cr=sell, net_cr=buy - sell, last=max(x["date"] for x in rs), lines=lines,
                        buy_px=(sum(x["qty"] * x["price"] for x in keep if x["side"] == "BUY") / bq) if bq else None,
                        round_trips=len(trip), n=len(rs))
    return out


def last_deal(rows, sym):
    """Note on the most recent investor block deal in sym (round trips skipped), or None."""
    rs = [r for r in rows if r["symbol"] == sym]
    trip = {(x["date"], x["client"]) for x in rs if x["side"] == "BUY"} & {(x["date"], x["client"]) for x in rs if x["side"] == "SELL"}
    rs = [x for x in rs if (x["date"], x["client"]) not in trip]
    if not rs:
        return None
    day = max(x["date"] for x in rs)
    same = sorted([x for x in rs if x["date"] == day], key=lambda x: -x["cr"])
    ago = (dt.date.today() - dt.date.fromisoformat(day)).days
    parts = [f"{x['side']} {x['client'][:32]} Rs {x['cr']:,.1f} cr @ {x['price']:,.2f}" for x in same[:2]]
    return f"Last {same[0]['kind']} deal: {day} ({ago} days ago): " + "; ".join(parts) + (f" (+{len(same)-2} more)" if len(same) > 2 else "")


def one_line(d):
    if not d:
        return ""
    tag = "NET BUY" if d["net_cr"] > 0 else "NET SELL" if d["net_cr"] < 0 else "traders only"
    s = f"Block deals 30d: {tag} Rs {abs(d['net_cr']):,.1f} cr (buy {d['buy_cr']:,.1f} / sell {d['sell_cr']:,.1f}), last {d['last']}"
    if d["round_trips"]:
        s += f", {d['round_trips']} same-day round trip(s) ignored"
    return s


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    S = summarize(load_recent(30, ("block", "bulk") if "--bulk" in __import__("sys").argv else ("block",)))
    for sym, d in sorted(S.items(), key=lambda kv: -kv[1]["net_cr"])[:40]:
        print(sym, one_line(d))
        for ln in d["lines"]:
            print("   ", ln)
