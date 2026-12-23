#!/usr/bin/env python3
"""Your modules in a few clean messages instead of many repeated alerts. Paper / information only.

  python brief.py morning   08:30 MORNING BRIEF: market news, block deals, today's EARLY WATCH (VCP setups + news),
                            news on your long-term picks. One message (Telegram splits it if it is long).
  python brief.py news      BIG NEWS check (bot runs it every news_every minutes, 09:15-15:30): a new clearly positive or
                            negative headline (Google News + NSE filings) for a stock on EARLY WATCH, in a swing paper
                            trade or on your long-term list -> one short alert. Each headline is sent only once.

Breakouts still come instantly (stock_swing early alerts) and the evening scan after the close (VCP, breakouts,
block deal watch, news). Long-term picks: weekly report + change alerts (long_term.py).
News scoring is keywords only (swing_news.py), information, not a tested signal.
"""
import datetime as dt
import json
import os
import sys
import time
import urllib.parse

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = os.path.join(HERE, "data")
SEEN = os.path.join(DATA, "news_seen.json")
NAMES_FILE = os.path.join(DATA, "names.json")
MARKET_Q = ["Sensex Nifty", "Indian stock market", "RBI OR FII OR DII stocks India"]
TAG = {1: "\U0001f7e2", -1: "\U0001f534", 0: "\u26aa"}


def _load(p, default):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def _save(p, x):
    os.makedirs(DATA, exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump(x, fh, indent=1)


def names():
    """NSE symbol -> company name (NIFTY 500 list, refreshed weekly) for better news searches."""
    N = _load(NAMES_FILE, {})
    if N.get("_t", 0) > time.time() - 7 * 86400:
        return N
    try:
        import csv, io
        from stock_swing import LIST_URLS
        r = requests.get(LIST_URLS["nifty500"], headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        for x in csv.DictReader(io.StringIO(r.text)):
            if x.get("Symbol"):
                N[x["Symbol"].strip()] = (x.get("Company Name") or "").replace(" Ltd.", "").replace(" Limited", "").strip()
        N["_t"] = time.time()
        _save(NAMES_FILE, N)
    except Exception as e:
        print("names list failed:", e)
    return N


def my_stocks():
    """{symbol: why} for EARLY WATCH, swing paper trades and the long-term list."""
    out = {}
    W = _load(os.path.join(DATA, "swing_watch.json"), {})
    for s in W.get("stocks", []):
        out.setdefault(s["stock"], "EARLY WATCH")
    for s in W.get("retests", []):
        out.setdefault(s["stock"], "retest watch")
    for p in _load(os.path.join(DATA, "swing_paper.json"), {}).get("open", []):
        if p.get("stock"):
            out[p["stock"]] = "swing paper trade"
    try:
        import long_term
        for s in long_term.load_list():
            out.setdefault(s, "long-term pick")
    except Exception:
        pass
    return out


def market_news(n=6):
    import swing_news as SN
    rows, seen = [], set()
    s = requests.Session()
    for q in MARKET_Q:
        try:
            r = s.get(SN.GNEWS.format(q=urllib.parse.quote(q + " when:1d")), headers=SN.UA, timeout=20)
            r.raise_for_status()
            for x in SN.parse_rss(r.text):
                k = x["title"].lower()[:70]
                if k not in seen:
                    seen.add(k)
                    rows.append(x)
        except Exception as e:
            print("market news failed:", e)
    rows.sort(key=lambda x: x["date"] or dt.date.min, reverse=True)
    return [f"{TAG[SN.score(x['title'])[0]]} {x['title'][:120]} ({x['source']})" for x in rows[:n]]


def morning(cfg):
    import swing_news as SN
    import swing_deals as SD
    today = dt.date.today()
    parts = []
    mk = market_news()
    parts.append(("news", f"\U0001f4f0 MARKET NEWS {today:%a %d %b}\n" + ("\n".join(mk) if mk else "no headlines found")))
    kinds = ("block", "bulk") if cfg.get("sw_deal_kinds", "block") == "all" else ("block",)
    try:
        rows = SD.load_recent(10, kinds)
        parts.append(("deals", SD.report_today(rows)))
        if today.weekday() == 0:
            parts.append(("deals", SD.report_week(rows)))
    except Exception as e:
        parts.append(("deals", f"\U0001f4bc Block deals: failed ({type(e).__name__})"))
    W = _load(os.path.join(DATA, "swing_watch.json"), {})
    st = W.get("stocks", [])
    N = names()
    news = {}
    try:
        pairs = [(s["stock"], N.get(s["stock"], s["stock"])) for s in st[:15]]
        L = my_stocks()
        pairs += [(s, N.get(s, s)) for s, why in L.items() if why != "EARLY WATCH" and s not in dict(pairs)][:15]
        news = SN.check_many(pairs, days=3, pause=0.5)
    except Exception as e:
        print("stock news failed:", e)
    lines = [f"\U0001f440 EARLY WATCH today ({len(st)}, VCP + trend setups from the last scan {W.get('date', '?')}): "
             "instant alert if one breaks out"]
    for s in st[:15]:
        r = news.get(s["stock"])
        lines.append(f"\u2022 {s['stock']}: buy above {s['pivot']:,.2f}, stop {s['stop']:,.2f}"
                     + (f"\n   {SN.one_line(r)}" if r and r["n"] else ""))
    if not st:
        lines.append("none (or the evening scan did not run)")
    parts.append(("watch", "\n".join(lines)))
    other = [(s, r) for s, r in news.items() if s not in {x["stock"] for x in st} and r["n"] and (r["pos"] or r["neg"] or r["events"])]
    if other:
        L = my_stocks()
        parts.append(("news", "\U0001f4c8 NEWS ON YOUR STOCKS\n" + "\n".join(
            f"\u2022 {s} ({L.get(s, '')}): {SN.one_line(r)}" + ("\n   " + r["top"][0] if r["top"] else "") for s, r in other)))
    _mark_seen(news)
    return parts


def _mark_seen(news):
    S = _load(SEEN, {})
    for s, r in news.items():
        for t in r.get("top", []):
            S[t[:90]] = time.time()
    cut = time.time() - 5 * 86400
    _save(SEEN, {k: v for k, v in S.items() if v > cut})


def store(sym, why, items):
    """Keep the latest headlines per stock for the Modules app (data/news_items.json)."""
    import swing_news as SN
    N = _load(os.path.join(DATA, "news_items.json"), {})
    old = {x["title"]: x for x in N.get(sym, {}).get("items", [])}
    for x in items:
        sc, ev = SN.score(x["title"])
        old[x["title"]] = dict(title=x["title"][:220], source=x.get("source", ""), date=str(x.get("date") or ""),
                               s=sc, ev=bool(ev), link=x.get("link", ""))
    rows = sorted(old.values(), key=lambda r: r["date"], reverse=True)[:12]
    N[sym] = dict(why=why, t=time.time(), items=rows)
    _save(os.path.join(DATA, "news_items.json"), N)


def big_news(cfg):
    """New strongly positive/negative headlines today for your stocks -> list of alert texts."""
    import swing_news as SN
    L = my_stocks()
    if not L:
        return []
    N = names()
    S = _load(SEEN, {})
    shown = " ".join(k for k in S if "|" not in k).lower()   # headlines already in the morning brief
    nse = SN.NSE()
    sess = requests.Session()
    today = dt.date.today()
    out = []
    for sym, why in list(L.items())[:40]:
        try:
            items = SN.google_news(N.get(sym, sym), 1, sess)
        except Exception:
            items = []
        try:
            items += nse.announcements(sym, 1)
        except Exception:
            pass
        store(sym, why, items)
        for x in items:
            sc, ev = SN.score(x["title"])
            key = f"{sym}|{x['title'][:80]}"
            if key in S or (x["date"] and x["date"] < today - dt.timedelta(days=1)):
                continue
            S[key] = time.time()
            if x["title"][:60].lower() in shown:
                continue
            if sc or (ev and why != "long-term pick"):
                head = "\U0001f7e2 GOOD NEWS" if sc > 0 else "\U0001f534 BAD NEWS" if sc < 0 else "\U0001f4c5 EVENT"
                out.append(f"{head} {sym} ({why})\n   {x['title'][:200]} ({x['source']})")
        time.sleep(0.5)
    cut = time.time() - 5 * 86400
    _save(SEEN, {k: v for k, v in S.items() if v > cut})
    return out[:8]


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    from backtest import load_cfg
    import stock_swing as SS
    cfg = load_cfg()
    mode = sys.argv[1] if len(sys.argv) > 1 else "morning"
    if mode == "morning":
        import inbox
        parts = morning(cfg)
        if inbox.on(cfg):   # each part waits in its module (unread count on the pinned MODULES message)
            for mod, txt in parts:
                print(txt)
                SS.tg_send(cfg, txt, module=mod)
        else:
            txt = f"\u2600\ufe0f MORNING BRIEF {dt.date.today():%a %d %b}\n\n" + "\n\n".join(t for _, t in parts)
            print(txt)
            SS.tg_send(cfg, txt)
    elif mode == "news":
        first = not os.path.exists(SEEN)
        msgs = big_news(cfg)
        if first:   # first run only learns today's headlines (no flood of old news)
            return
        if msgs:   # one message per check, however many stocks
            txt = f"\U0001f4f0 NEWS {dt.datetime.now():%H:%M} - new headlines on your stocks\n\n" + "\n\n".join(msgs)
            print(txt)
            SS.tg_send(cfg, txt, module="news")


if __name__ == "__main__":
    main()
