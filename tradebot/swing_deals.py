#!/usr/bin/env python3
"""NSE block deals (bulk deals optional: setting sw_deal_kinds "all") for the stock swing desk.

Sources (public NSE data, published after the close):
  today      https://nsearchives.nseindia.com/content/equities/block.csv  and  bulk.csv
  history    https://www.nseindia.com/api/historical/block-deals?from=DD-MM-YYYY&to=DD-MM-YYYY  (and bulk-deals; needs NSE
             cookies, may be blocked) -> plus our own archive data/deals/*.csv, saved every evening, so history builds up anyway.
A client who bought AND sold the same stock on the same day is a trader (round trip), not an investor: ignored in net totals.

  python swing_deals.py              print the last 30 days of deals summary (manual check)
  python swing_deals.py today        latest session's block deals -> Telegram (bot: /blockdeals; every weekday morning at
                                     sw_deals_time, 08:30 = yesterday's deals)
  python swing_deals.py week         last 7 days accumulated -> Telegram (bot: /blockweek; Monday mornings with the daily one)
"""
import csv
import datetime as dt
import io
import json
import os
import re
import time
import sys

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ARCH = os.path.join(HERE, "data", "deals")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36",
      "Accept": "text/csv,application/json,*/*", "Referer": "https://www.nseindia.com/"}
TODAY_CSV = {"block": "https://nsearchives.nseindia.com/content/equities/block.csv",
             "bulk": "https://nsearchives.nseindia.com/content/equities/bulk.csv"}
HIST_API = "https://www.nseindia.com/api/historical/{kind}-deals?from={a}&to={b}"


class NSEHist:
    """NSE historical block/bulk deals. NSE wants a browser-like visit (home page + the deals report page) for its
    cookies before the API answers, and has used two API addresses; we try both and remember the one that works."""
    ENDPOINTS = ["https://www.nseindia.com/api/historicalOR/bulk-block-short-deals?optionType={kind}_deals&from={a}&to={b}",
                 HIST_API]
    PAGE = "https://www.nseindia.com/report-detail/display-bulk-and-block-deals"
    BASE = {"User-Agent": UA["User-Agent"], "Accept-Language": "en-US,en;q=0.9", "Accept-Encoding": "gzip, deflate",
            "Connection": "keep-alive"}

    def __init__(self, session=None):
        self.s = session or requests.Session()
        self.pref = 0
        self.last_error = ""
        self.warm()

    def warm(self):
        html = dict(self.BASE, Accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8")
        for url in ("https://www.nseindia.com/", self.PAGE):
            try:
                self.s.get(url, headers=html, timeout=20)
            except requests.RequestException as e:
                self.last_error = f"warm-up {url}: {type(e).__name__}"
            time.sleep(0.8)

    def get(self, kind, a, b):
        """JSON for one window (a, b are dates) or None; self.last_error says why."""
        api = dict(self.BASE, Accept="application/json, text/plain, */*", Referer=self.PAGE)
        order = [self.pref] + [i for i in range(len(self.ENDPOINTS)) if i != self.pref]
        for i in order:
            url = self.ENDPOINTS[i].format(kind=kind, a=a.strftime("%d-%m-%Y"), b=b.strftime("%d-%m-%Y"))
            for attempt in range(2):
                try:
                    r = self.s.get(url, headers=api, timeout=30)
                    if r.status_code in (401, 403) and attempt == 0:
                        self.last_error = f"HTTP {r.status_code} on {url.split('/api/')[1].split('?')[0]}"
                        self.warm()
                        continue
                    if r.status_code != 200:
                        self.last_error = f"HTTP {r.status_code} on {url.split('/api/')[1].split('?')[0]}"
                        break
                    js = r.json()
                    self.pref = i
                    return js
                except ValueError:
                    self.last_error = f"not JSON from {url.split('/api/')[1].split('?')[0]} (NSE sent a web page)"
                    break
                except requests.RequestException as e:
                    self.last_error = f"{type(e).__name__} on {url.split('/api/')[1].split('?')[0]}"
                    break
        return None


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
    out = []
    try:
        nh = NSEHist(session)
        end = dt.date.today()
        for kind in kinds:
            b = end
            while (end - b).days < days:  # 90-day windows (NSE refuses long ranges)
                a = max(b - dt.timedelta(days=89), end - dt.timedelta(days=days))
                js = nh.get(kind, a, b)
                if js is None:
                    raise RuntimeError(nh.last_error)
                out += parse_api(js, kind)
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


def _ltp(kite, syms):
    try:
        q = kite.kc.ltp(["NSE:" + x for x in syms]) if kite and syms else {}
        return {k.split(":", 1)[1]: v["last_price"] for k, v in q.items()}
    except Exception:
        return {}


def _qty(q):
    return f"{q/1e7:,.2f} cr sh" if q >= 1e7 else f"{q/1e5:,.2f} lakh sh" if q >= 1e5 else f"{q:,.0f} sh"


def _n(n, word):
    return f"{n} {word}" + ("" if n == 1 else "s")


def _cr(x):
    return f"Rs {x:,.1f} cr" if abs(x) < 1000 else f"Rs {x:,.0f} cr"


def report_today(rows, kite=None, day=None):
    """All block deals of the latest NSE trading day (or `day`), grouped by stock."""
    if not rows:
        return "\U0001f4bc Block deals today: NSE file not available (download failed or not published yet)."
    day = day or max(r["date"] for r in rows)
    today = [r for r in rows if r["date"] == day]
    if not today:
        return f"\U0001f4bc Block deals {day}: none."
    by = {}
    for r in today:
        by.setdefault(r["symbol"], []).append(r)
    px = _ltp(kite, list(by))
    now = dt.datetime.now()
    if day == dt.date.today().isoformat():
        note = " (today)"
    elif now.hour < 16:
        note = f" (previous session, {dt.date.fromisoformat(day):%A})"
    else:
        note = f"  (NSE has not published today's file yet; latest is {day})"
    out = [f"\U0001f4bc BLOCK DEALS {day}: {_n(len(today), 'deal')} in {_n(len(by), 'stock')}, total {_cr(sum(r['cr'] for r in today))}{note}"]
    for sym, rs in sorted(by.items(), key=lambda kv: -sum(x["cr"] for x in kv[1])):
        trip = {x["client"] for x in rs if x["side"] == "BUY"} & {x["client"] for x in rs if x["side"] == "SELL"}
        buy = sum(x["cr"] for x in rs if x["side"] == "BUY" and x["client"] not in trip)
        sell = sum(x["cr"] for x in rs if x["side"] == "SELL" and x["client"] not in trip)
        tag = ("NET BUY" if buy > sell + 0.05 else "NET SELL" if sell > buy + 0.05
               else "BALANCED (different buyer and seller: stake changed hands)" if buy > 0 else "round trips only (traders)")
        avg = sum(x["qty"] * x["price"] for x in rs) / sum(x["qty"] for x in rs)
        now = f", now {px[sym]:,.2f} ({100*(px[sym]/avg-1):+.1f}% vs deal)" if sym in px else ""
        amt = "" if tag.startswith(("BALANCED", "round")) else " " + _cr(abs(buy - sell))
        out.append(f"\n\u2022 {sym}: {tag}{amt}{now}")
        for x in sorted(rs, key=lambda x: -x["cr"])[:4]:
            side = "\U0001f7e2 BUY " if x["side"] == "BUY" else "\U0001f534 SELL"
            out.append(f"   {side} {x['client'][:40]}: {_qty(x['qty'])} @ {x['price']:,.2f} = {_cr(x['cr'])}"
                       + ("  (bought+sold same day: trading)" if x["client"] in trip else ""))
        if len(rs) > 4:
            out.append(f"   +{len(rs) - 4} more")
    return "\n".join(out)


def report_week(rows, kite=None, days=7):
    """Accumulated block deals of the last `days` calendar days: net per stock, main parties, price since."""
    cut = (dt.date.today() - dt.timedelta(days=days)).isoformat()
    wk = [r for r in rows if r["date"] > cut]
    if not wk:
        return f"\U0001f4c5 Block deals last {days} days: none in the data (the archive fills up from the first evening the bot runs)."
    S = summarize(wk)
    px = _ltp(kite, list(S))
    dates = sorted({r["date"] for r in wk})
    out = [f"\U0001f4c5 BLOCK DEALS last {days} days ({dates[0]} to {dates[-1]}, deals on {_n(len(dates), 'day')}): {_n(len(wk), 'deal')}, "
           f"{_n(len(S), 'stock')}, total {_cr(sum(r['cr'] for r in wk))}. Same-day round trips excluded from net."]
    buys = sorted([x for x in S.items() if x[1]["net_cr"] > 0], key=lambda kv: -kv[1]["net_cr"])
    sells = sorted([x for x in S.items() if x[1]["net_cr"] < 0], key=lambda kv: kv[1]["net_cr"])
    for title, group in (("\U0001f7e2 NET BUYING", buys), ("\U0001f534 NET SELLING", sells)):
        out.append(f"\n{title} ({len(group)})")
        for sym, d in group[:15]:
            ref = d["buy_px"] if d["net_cr"] > 0 and d.get("buy_px") else None
            now = f", now {px[sym]:,.2f}" + (f" ({100*(px[sym]/ref-1):+.1f}% vs avg buy)" if ref else "") if sym in px else ""
            out.append(f"\u2022 {sym}: net {_cr(abs(d['net_cr']))} (buy {d['buy_cr']:,.1f} / sell {d['sell_cr']:,.1f}), last {d['last'][5:]}{now}")
            out += ["   " + ln for ln in d["lines"][:2]]
        if len(group) > 15:
            out.append(f"   +{len(group) - 15} more")
    parties = {}
    for r in wk:
        k = (r["client"][:40], r["side"])
        parties[k] = parties.get(k, 0) + r["cr"]
    top = sorted(parties.items(), key=lambda kv: -kv[1])[:6]
    out.append("\nBiggest parties this week: " + "; ".join(f"{c} {s} {_cr(v)}" for (c, s), v in top))
    return "\n".join(out)


def run_report(mode):
    """python swing_deals.py today|week  -> Telegram (block deals; bulk too if sw_deal_kinds is all)."""
    sys.path.insert(0, HERE)
    from backtest import load_cfg
    import stock_swing as SS
    cfg = load_cfg()
    kinds = ("block", "bulk") if cfg.get("sw_deal_kinds", "block") == "all" else ("block",)
    kite = None
    try:
        from kite_io import Kite
        k = Kite(cfg)
        kite = k if k.logged_in() else None
    except Exception:
        pass
    rows = load_recent(10, kinds)
    parts = []
    if mode in ("today", "both"):
        parts.append(report_today(rows, kite))
    if mode in ("week", "both"):
        parts.append(report_week(rows, kite))
    if kite is None:
        parts[-1] += "\n(Kite not logged in: current prices not shown)"
    for p in parts:
        SS.tg_send(cfg, p, module="deals")
        try:
            print(p)
        except Exception:
            pass


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    if len(sys.argv) > 1 and sys.argv[1] in ("today", "week", "both"):
        run_report(sys.argv[1])
        sys.exit()
    S = summarize(load_recent(30, ("block", "bulk") if "--bulk" in sys.argv else ("block",)))
    for sym, d in sorted(S.items(), key=lambda kv: -kv[1]["net_cr"])[:40]:
        print(sym, one_line(d))
        for ln in d["lines"]:
            print("   ", ln)
