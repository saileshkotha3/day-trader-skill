"""Data for the Modules app (/m on the web chart link). Home = module tiles with unread badges + a live one-line
summary; each module has its own screen with live data; any stock opens a stock screen (chart, levels, news, deals).
Paper / information only."""
import datetime as dt
import json
import os
import threading
import time
import urllib.parse

import inbox

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
_px = {"t": 0, "v": {}}
_tok = {}
_lock = threading.Lock()
_mk = {"t": 0, "rows": [], "busy": False}
_sn = {}   # per-stock news cache: sym -> (t, rows)
MARKET_Q = ["Sensex Nifty", "Indian stock market today", "RBI OR FII OR DII India stocks"]


def _load(p, d):
    try:
        with open(os.path.join(DATA, p), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return d


def _ltp(kite, syms):
    """Live prices for NSE stocks, at most one Kite call every 5 s for all viewers."""
    syms = sorted(set(syms))
    with _lock:
        if syms and (time.time() - _px["t"] > 5 or not set(syms) <= set(_px["v"])):
            try:
                if kite.logged_in():
                    q = kite.kc.ltp(["NSE:" + s for s in syms])
                    _px["v"].update({k.split(":", 1)[1]: v["last_price"] for k, v in q.items()})
            except Exception as e:
                print("modules ltp:", e)
            _px["t"] = time.time()
        return dict(_px["v"])


def _pct(a, b):
    return round(100 * (a / b - 1), 2) if a and b else None


def _row(x):
    import swing_news as SN
    sc, ev = SN.score(x["title"])
    return dict(title=x["title"][:220], source=x.get("source", ""), date=str(x.get("date") or ""), s=sc, ev=bool(ev),
                link=x.get("link", ""))


def _market_news():
    """Top market headlines, refreshed in the background every 10 min (the page never waits for Google)."""
    if time.time() - _mk["t"] > 600 and not _mk["busy"]:
        _mk["busy"] = True

        def run():
            try:
                import requests
                import swing_news as SN
                rows, seen, s = [], set(), requests.Session()
                for q in MARKET_Q:
                    try:
                        r = s.get(SN.GNEWS.format(q=urllib.parse.quote(q + " when:1d")), headers=SN.UA, timeout=20)
                        for x in SN.parse_rss(r.text):
                            k = x["title"].lower()[:70]
                            if k not in seen:
                                seen.add(k)
                                rows.append(_row(x))
                    except Exception as e:
                        print("market news:", e)
                rows.sort(key=lambda r: r["date"], reverse=True)
                _mk.update(rows=rows[:25], t=time.time())
            finally:
                _mk["busy"] = False
        threading.Thread(target=run, daemon=True).start()
    return _mk["rows"]


def _stock_news(sym, name):
    t, rows = _sn.get(sym, (0, None))
    if rows is not None and time.time() - t < 900:
        return rows
    try:
        import swing_news as SN
        rows = [_row(x) for x in SN.google_news(name or sym, 7)][:12]
    except Exception as e:
        print("stock news:", e)
        rows = rows or []
    _sn[sym] = (time.time(), rows)
    return rows


def _deal_rows(days=10):
    try:
        import swing_deals as SD
        return SD.load_recent(days)
    except Exception as e:
        print("modules deals:", e)
        return []


def data(kite):
    B = inbox.load()
    items = {m: [dict(id=i, t=x["t"], text=x["text"], read=x["read"]) for i, x in enumerate(B["items"].get(m, []))][::-1]
             for m, _ in inbox.MODS}
    W = _load("swing_watch.json", {})
    S = _load("modules_scan.json", {})
    L = _load("lt_list.json", {})
    rows = _deal_rows(10)
    net = []
    try:
        import swing_deals as SD
        net = sorted(([s, d] for s, d in SD.summarize(rows).items() if abs(d["net_cr"]) >= 1), key=lambda x: -abs(x[1]["net_cr"]))[:30]
    except Exception as e:
        print("modules net:", e)
    last_day = max((r["date"] for r in rows), default=None)
    today = [r for r in rows if r["date"] == last_day]
    want = ([s["stock"] for s in W.get("stocks", [])] + [r["stock"] for r in W.get("retests", [])] + list(L)
            + [s for s, _ in net] + [b["sym"] for b in S.get("breakouts", [])] + [t["sym"] for t in S.get("traps", [])[:30]] + [t["sym"] for t in S.get("fbo", [])[:30]] + [v["sym"] for v in S.get("vcp", [])[:30]])
    px = _ltp(kite, want)
    alerted = set(W.get("alerted", []))

    watch = []
    for s in W.get("stocks", []):
        p = px.get(s["stock"])
        st = "BROKE OUT" if s["stock"] in alerted else ("above pivot" if p and p > s["pivot"] else "")
        watch.append(dict(sym=s["stock"], ltp=p, pivot=s["pivot"], stop=s["stop"], rsi=s.get("rsi"),
                          to_pivot=_pct(s["pivot"], p) if p else None, status=st))
    watch.sort(key=lambda r: (r["status"] == "", r["to_pivot"] if r["to_pivot"] is not None else 99))

    brk = []
    for b in S.get("breakouts", []):
        p = px.get(b["sym"])
        brk.append(dict(b, ltp=p, chg=_pct(p, b["close"]), src="evening scan " + str(S.get("day", ""))))
    for r in watch:
        if r["status"]:
            brk.insert(0, dict(sym=r["sym"], ltp=r["ltp"], level=r["pivot"], stop=r["stop"], src="live today", grade="",
                               live=r["status"]))
    retest = [dict(sym=r["stock"], ltp=px.get(r["stock"]), level=r["level"], stop=r.get("stop"),
                   dist=_pct(px.get(r["stock"]), r["level"]), alerted=r["stock"] in W.get("retest_alerted", []))
              for r in W.get("retests", [])]

    vcp = [dict(v, ltp=px.get(v["sym"]), gap_now=_pct(v["pivot"], px.get(v["sym"])) if px.get(v["sym"]) else v["gap"])
           for v in S.get("vcp", [])[:40]]

    traps = [dict(t, ltp=px.get(t["sym"]), now=_pct(px.get(t["sym"]), t["level"]) if px.get(t["sym"]) else None)
             for t in S.get("traps", [])[:30]]
    held = {p.get("stock") for p in _load("swing_paper.json", {}).get("open", [])}
    fbo = [dict(t, ltp=px.get(t["sym"]), now=_pct(px.get(t["sym"]), t["level"]) if px.get(t["sym"]) else None, held=t["sym"] in held)
           for t in S.get("fbo", [])[:30]]

    deals_today = [dict(sym=r["symbol"], side=r["side"], client=r["client"][:40], qty=r["qty"], price=r["price"],
                        cr=round(r["cr"], 1), ltp=px.get(r["symbol"])) for r in sorted(today, key=lambda r: -r["cr"])]
    deals_net = [dict(sym=s, net=round(d["net_cr"], 1), buy=round(d["buy_cr"], 1), sell=round(d["sell_cr"], 1), last=d["last"],
                      ltp=px.get(s), vs=_pct(px.get(s), d.get("buy_px")) if d["net_cr"] > 0 else None) for s, d in net]

    lt = [dict(sym=s, added=v.get("added"), price=v.get("price"), ltp=px.get(s), since=_pct(px.get(s), v.get("price")))
          for s, v in sorted(L.items())]

    NI = _load("news_items.json", {})
    mine = []
    for sym, v in NI.items():
        for x in v.get("items", [])[:4]:
            mine.append(dict(x, sym=sym, why=v.get("why", "")))
    mine.sort(key=lambda r: (r["date"], abs(r["s"])), reverse=True)
    market = _market_news()

    near = sum(1 for r in watch if r["to_pivot"] is not None and 0 <= r["to_pivot"] <= 2)
    buys = sum(1 for r in deals_net if r["net"] > 0)
    up = [r["since"] for r in lt if r["since"] is not None]
    pos = sum(1 for r in mine if r["s"] > 0)
    neg = sum(1 for r in mine if r["s"] < 0)
    summary = dict(
        deals=f"{len(deals_today)} deals {str(last_day or '')[5:]} · {buys} net buys (10 d)" if rows else "no deals data yet",
        news=f"{len(market)} market · {pos} good / {neg} bad on your stocks" if (market or mine) else "loading headlines…",
        vcp=f"{len(vcp)} setups · {sum(1 for v in vcp if (v['gap_now'] or 99) <= 3)} within 3% of pivot" if vcp else "after the 3:50 scan",
        breakout=f"{sum(1 for b in brk if b['src'] == 'live today')} live today · {len(S.get('breakouts', []))} in last scan"
        + (f" · {len(retest)} retest" if retest else ""),
        watch=f"{len(watch)} stocks · {near} near pivot · {len(alerted)} broke out" if watch else "after the 3:50 scan",
        trap=(f"{len(traps)} bounced up · {len(fbo)} fell back" + (f" · {sum(t['held'] for t in fbo)} you hold" if any(t['held'] for t in fbo) else "")
              if (traps or fbo) else "after the 3:50 scan"),
        lt=(f"{len(lt)} picks · avg {sum(up) / len(up):+.1f}%" if up else f"{len(lt)} picks") if lt else "add with /lt add ITC")
    ix = indices(kite)
    nf = next((r for r in ix["india"] if r["name"] == "NIFTY 50"), {})
    sp = next((r for r in ix["global_"] if r["name"] == "S&P 500"), {})
    fmt = lambda r: f"{r['name']} {r['pct']:+.2f}%" if r.get("pct") is not None else ""
    summary["indices"] = " · ".join(x for x in (fmt(nf), fmt(sp)) if x) or "loading…"
    return dict(counts=inbox.counts(B), labels=inbox.MODS, summary=summary, traps=traps, fbo=fbo, scan_day=S.get("day"), indices=ix, items=items, watch=watch, breakout=brk,
                retest=retest, vcp=vcp, deals_today=deals_today, deals_net=deals_net, deals_day=last_day, lt=lt,
                market=market, mine=mine[:40], scan=W.get("date"), market_line=S.get("market", ""), live=bool(px), t=time.time())


def stock(kite, sym):
    """Stock screen: ~9 months of daily candles, the bot's levels, news, block deals, which modules it is in."""
    sym = sym.strip()
    if sym.startswith("Y:"):   # global index / commodity: Yahoo daily candles
        y = sym[2:]
        name = next((n for s_, n, _ in GLOBAL if s_ == y), y)
        g = _gq["v"].get(y, {})
        return dict(sym=sym, name=name, ltp=g.get("ltp"), prev=g.get("prev"), lines=[], tags=["Global"],
                    news=_stock_news(sym, name), deals=[])
    if ":" in sym:   # Indian index (NSE:NIFTY BANK)
        sym = sym.split(":", 1)[1]
    sym = sym.upper()
    if not _tok:
        _tok.update({i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("NSE")})
    if sym not in _tok and "_bse" not in _tok:   # Sensex and other BSE-only names
        _tok.update({i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("BSE")
                     if i.get("segment") == "INDICES" or i["tradingsymbol"] not in _tok})
        _tok["_bse"] = 1
    if sym not in _tok:
        return dict(error=f"{sym}: not found on NSE/BSE")
    lines, tags = [], []
    W = _load("swing_watch.json", {})
    for s in W.get("stocks", []):
        if s["stock"] == sym:
            lines += [dict(p=s["pivot"], c="#2962ff", t="buy above"), dict(p=s["stop"], c="#ef5350", t="stop")]
            tags.append("Early watch" + (" · broke out" if sym in W.get("alerted", []) else ""))
    for r in W.get("retests", []):
        if r["stock"] == sym:
            lines.append(dict(p=r["level"], c="#8e24aa", t="retest level"))
            tags.append("Retest zone")
    S = _load("modules_scan.json", {})
    for b in S.get("breakouts", []):
        if b["sym"] == sym:
            tags.append(f"Breakout {S.get('day', '')} (grade {b['grade']}, {b['vol']}x vol)")
            if not any(l["t"] == "buy above" for l in lines):
                lines += [dict(p=b["level"], c="#2962ff", t="broke"), dict(p=b["stop"], c="#ef5350", t="stop")]
    for v in S.get("vcp", []):
        if v["sym"] == sym:
            tags.append("VCP " + " > ".join(f"{x}%" for x in v["r"]))
    v = _load("lt_list.json", {}).get(sym)
    if v:
        tags.append("Long-term pick")
        if v.get("price"):
            lines.append(dict(p=v["price"], c="#f9a825", t="long-term added"))
    deals = []
    try:
        import swing_deals as SD
        rs = [r for r in SD.load_recent(30) if r["symbol"] == sym]
        d = SD.summarize(rs).get(sym)
        if d and d.get("buy_px"):
            lines.append(dict(p=round(d["buy_px"], 2), c="#26a69a", t="block buy avg"))
        deals = [dict(date=r["date"], side=r["side"], client=r["client"][:40], qty=r["qty"], price=r["price"], cr=round(r["cr"], 1))
                 for r in sorted(rs, key=lambda r: r["date"], reverse=True)[:10]]
        if deals:
            tags.append("Block deals")
    except Exception:
        pass
    name = _load("names.json", {}).get(sym, sym)
    news = _stock_news(sym, name)
    q = _ltp(kite, [sym]).get(sym)
    prev = None
    try:
        if kite.logged_in():
            k = ("BSE:" if sym == "SENSEX" else "NSE:") + sym
            qq = kite.kc.quote([k])[k]
            q, prev = qq["last_price"], (qq.get("ohlc") or {}).get("close")
    except Exception:
        pass
    trade = None   # your open swing paper trade in this stock (entry, stop, qty)
    for t in _load("swing_paper.json", {}).get("open", []):
        if t.get("stock") == sym:
            trade = dict(entry=t.get("entry"), stop=t.get("stop"), qty=t.get("qty"), how=t.get("how", ""), since=t.get("entry_date"))
            lines += [dict(p=t["entry"], c="#131722", t="your entry")]
            break
    return dict(sym=sym, name=name, ltp=q, prev=prev, lines=lines, tags=tags, news=news, deals=deals, trade=trade)


# ---------------- 🌍 Indices module ----------------
INDIA = [("NSE:NIFTY 50", "NIFTY 50"), ("NSE:NIFTY BANK", "Bank NIFTY"), ("NSE:NIFTY FIN SERVICE", "Fin NIFTY"),
         ("BSE:SENSEX", "Sensex"), ("NSE:NIFTY MIDCAP 100", "Midcap 100"), ("NSE:NIFTY SMLCAP 100", "Smallcap 100"),
         ("NSE:INDIA VIX", "India VIX")]
SECTORS = [("NSE:NIFTY IT", "IT"), ("NSE:NIFTY AUTO", "Auto"), ("NSE:NIFTY PHARMA", "Pharma"), ("NSE:NIFTY FMCG", "FMCG"),
           ("NSE:NIFTY METAL", "Metal"), ("NSE:NIFTY REALTY", "Realty"), ("NSE:NIFTY ENERGY", "Energy"),
           ("NSE:NIFTY PSU BANK", "PSU Bank"), ("NSE:NIFTY PVT BANK", "Pvt Bank"), ("NSE:NIFTY MEDIA", "Media"),
           ("NSE:NIFTY INFRA", "Infra"), ("NSE:NIFTY CONSUMPTION", "Consumption")]
GLOBAL = [("^GSPC", "S&P 500", "US"), ("^IXIC", "Nasdaq", "US"), ("^DJI", "Dow Jones", "US"),
          ("^FTSE", "FTSE 100", "Europe"), ("^GDAXI", "DAX", "Europe"),
          ("^N225", "Nikkei 225", "Asia"), ("^HSI", "Hang Seng", "Asia"), ("000001.SS", "Shanghai", "Asia"),
          ("^KS11", "KOSPI", "Asia"), ("^STI", "Straits Times", "Asia"),
          ("CL=F", "Crude oil", "Commodity"), ("GC=F", "Gold", "Commodity"), ("DX-Y.NYB", "Dollar index", "Currency"),
          ("INR=X", "USD/INR", "Currency"), ("^TNX", "US 10Y yield", "Bond")]
_iq = {"t": 0, "v": {}}
_gq = {"t": 0, "v": {}, "busy": False}
YH = "https://query1.finance.yahoo.com/v8/finance/chart/{s}?range={r}&interval={i}"


def _yahoo(sym, rng="1d", iv="5m"):
    import requests
    r = requests.get(YH.format(s=urllib.parse.quote(sym), r=rng, i=iv), timeout=15,
                     headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    r.raise_for_status()
    return r.json()["chart"]["result"][0]


def _global():
    """Global indices / commodities, refreshed in the background every 60 s (Yahoo Finance public chart feed)."""
    if time.time() - _gq["t"] > 60 and not _gq["busy"]:
        _gq["busy"] = True

        def run():
            try:
                out = {}
                for s, _, _ in GLOBAL:
                    try:
                        m = _yahoo(s)["meta"]
                        p, pc = m.get("regularMarketPrice"), m.get("chartPreviousClose") or m.get("previousClose")
                        out[s] = dict(ltp=p, prev=pc, t=m.get("regularMarketTime"))
                    except Exception as e:
                        print("global", s, type(e).__name__)
                    time.sleep(0.15)
                if out:
                    _gq["v"].update(out)
                _gq["t"] = time.time()
            finally:
                _gq["busy"] = False
        threading.Thread(target=run, daemon=True).start()
    return _gq["v"]


def _india(kite):
    with _lock:
        if time.time() - _iq["t"] > 5:
            _iq["t"] = time.time()
            try:
                if kite.logged_in():
                    q = kite.kc.quote([k for k, _ in INDIA + SECTORS])
                    _iq["v"] = {k: dict(ltp=v["last_price"], prev=(v.get("ohlc") or {}).get("close")) for k, v in q.items()}
            except Exception as e:
                print("india indices:", e)
        return _iq["v"]


_gf = {"day": None, "sym": None, "t": 0, "v": {}}


def _gift(kite):
    """GIFT Nifty near-month future from Kite's NSEIX segment (needs NSE IX data on the account). {} if not available."""
    import time as _t
    if _t.time() - _gf["t"] < 5:
        return _gf["v"]
    _gf["t"] = _t.time()
    try:
        today = dt.date.today()
        if _gf["day"] != today:
            _gf["day"], _gf["sym"] = today, None
            try:
                rows = [r for r in kite.kc.instruments("NSEIX") if "NIFTY" in (r.get("name") or r.get("tradingsymbol") or "").upper()
                        and "BANK" not in (r.get("name") or "").upper() and "FIN" not in (r.get("name") or "").upper()
                        and r.get("instrument_type") == "FUT" and r.get("expiry") and r["expiry"] >= today]
                if rows:
                    _gf["sym"] = "NSEIX:" + min(rows, key=lambda r: r["expiry"])["tradingsymbol"]
            except Exception as e:
                print("GIFT Nifty instruments:", e)
            if not _gf["sym"]:
                _gf["sym"] = "NSEIX:GIFT NIFTY"
        q = kite.kc.quote([_gf["sym"]]).get(_gf["sym"]) or {}
        if q.get("last_price"):
            _gf["v"] = dict(ltp=q["last_price"], prev=(q.get("ohlc") or {}).get("close") or None)
    except Exception as e:
        print("GIFT Nifty:", e)
    return _gf["v"]


def indices(kite):
    I, G = _india(kite), _global()

    def row(k, name, q, **x):
        return dict(x, sym=k, name=name, ltp=q.get("ltp"), chg=(q["ltp"] - q["prev"]) if q.get("ltp") and q.get("prev") else None,
                    pct=_pct(q.get("ltp"), q.get("prev")))
    india = [row(k, n, I.get(k, {})) for k, n in INDIA]
    gq = _gift(kite) if kite else {}
    nf = I.get("NSE:NIFTY 50", {}).get("ltp")
    g = row("GIFT", "GIFT Nifty", gq, note=(f"{gq['ltp'] - nf:+,.0f} vs NIFTY" if gq.get("ltp") and nf else
                                            "" if gq.get("ltp") else "not in your Kite data (needs NSE IX)"))
    india.insert(1, g)
    sect = sorted((row(k, n, I.get(k, {})) for k, n in SECTORS), key=lambda r: -(r["pct"] if r["pct"] is not None else -99))
    glob = [row("Y:" + s, n, G.get(s, {}), region=g) for s, n, g in GLOBAL]
    return dict(india=india, sectors=sect, global_=glob)


# ---------------- Kite-style chart data (any timeframe / period) ----------------
IV = {"1m": ("minute", 60), "3m": ("3minute", 100), "5m": ("5minute", 100), "15m": ("15minute", 200),
      "30m": ("30minute", 200), "1h": ("60minute", 400), "1D": ("day", 2000), "1W": ("day", 2000), "1M": ("day", 2000)}
CAP = {"1m": 60, "3m": 100, "5m": 200, "15m": 400, "30m": 600, "1h": 1100, "1D": 9000, "1W": 9000, "1M": 9000}   # max days back
PERIOD = {"1D": 1, "5D": 7, "1M": 31, "3M": 92, "6M": 183, "1Y": 366, "3Y": 1096, "5Y": 1827, "Max": 9000}
YIV = {"1m": "1m", "3m": "2m", "5m": "5m", "15m": "15m", "30m": "30m", "1h": "60m", "1D": "1d", "1W": "1wk", "1M": "1mo"}
YCAP = {"1m": 7, "3m": 59, "5m": 59, "15m": 59, "30m": 59, "1h": 729}
_cc = {}


def _epoch(d):
    """IST wall clock -> chart seconds (the chart shows it as-is)."""
    import calendar
    return calendar.timegm(d.timetuple())


def _resample(bars, how):
    out = []
    for b in bars:
        d = dt.datetime.utcfromtimestamp(b["time"])
        k = (d - dt.timedelta(days=d.weekday())).date() if how == "1W" else d.date().replace(day=1)
        if out and out[-1]["_k"] == k:
            o = out[-1]
            o["high"], o["low"], o["close"] = max(o["high"], b["high"]), min(o["low"], b["low"]), b["close"]
            o["volume"] = o.get("volume", 0) + b.get("volume", 0)
        else:
            out.append(dict(b, _k=k, time=_epoch(dt.datetime.combine(k, dt.time()))))
    for o in out:
        o.pop("_k", None)
    return out


def _kite_bars(kite, token, iv, days, index=False):
    name, chunk = IV[iv]
    end = dt.datetime.now()
    start = end - dt.timedelta(days=days)
    rows, s = [], start
    while s < end:
        e = min(s + dt.timedelta(days=chunk), end)
        rows += kite.kc.historical_data(token, s, e, name)
        s = e + dt.timedelta(seconds=1)
    bars, seen = [], set()
    for r in rows:
        d = r["date"]
        d = d.replace(tzinfo=None) if hasattr(d, "tzinfo") and d.tzinfo else d
        if not isinstance(d, dt.datetime):
            d = dt.datetime.combine(d, dt.time())
        t = _epoch(d)
        if t in seen:
            continue
        seen.add(t)
        bars.append(dict(time=t, open=r["open"], high=r["high"], low=r["low"], close=r["close"], volume=r.get("volume", 0)))
    bars.sort(key=lambda b: b["time"])
    return _resample(bars, iv) if iv in ("1W", "1M") else bars


def _yahoo_bars(sym, iv, days):
    days = min(days, YCAP.get(iv, 99999))
    rng = next((r for r, n in (("1d", 1), ("5d", 5), ("1mo", 31), ("3mo", 92), ("6mo", 183), ("1y", 366), ("2y", 731),
                                  ("5y", 1827), ("10y", 3653)) if n >= days), "max")
    r = _yahoo(sym, rng, YIV[iv])
    q, ts = r["indicators"]["quote"][0], r.get("timestamp") or []
    off = (r["meta"].get("gmtoffset") or 0)
    bars = [dict(time=int(t) + off, open=o, high=h, low=l, close=c, volume=v or 0)
            for t, o, h, l, c, v in zip(ts, q["open"], q["high"], q["low"], q["close"], q.get("volume") or [0] * len(ts))
            if None not in (o, h, l, c)]
    if iv == "3m":   # Yahoo has 2m, not 3m: keep it simple and show 2m
        pass
    return bars, r["meta"].get("regularMarketPrice")


def chart(kite, sym, iv="1D", period="1Y", tail=False):
    """Bars for the Kite-style chart. tail=True -> only the last 2 days (live refresh)."""
    iv = iv if iv in IV else "1D"
    days = min(PERIOD.get(period, 366), CAP[iv])
    if tail:
        days = min(days, 4 if iv in ("1m", "3m", "5m", "15m", "30m", "1h") else 40)
    key = (sym, iv, days)
    hit = _cc.get(key)
    if hit and time.time() - hit[0] < (8 if tail else 30):
        return hit[1]
    note = "" if PERIOD.get(period, 366) <= CAP[iv] or tail else f"{iv} candles go back {CAP[iv]} days at most"
    if sym.startswith("Y:"):
        bars, ltp = _yahoo_bars(sym[2:], iv, days)
        if PERIOD.get(period, 366) > YCAP.get(iv, 99999) and not tail:
            note = f"{iv} candles for global markets go back {YCAP[iv]} days at most"
    else:
        name = sym.split(":", 1)[1] if ":" in sym else sym
        tok = _token(kite, name.upper())
        if not tok:
            return dict(error=f"{name}: not found on NSE/BSE")
        bars = _kite_bars(kite, tok, iv, days)
        ltp = None
    book = None
    if not sym.startswith("Y:"):   # live order book: total pending buy vs sell quantity (Kite quote)
        try:
            k = ("BSE:" if name.upper() == "SENSEX" else "NSE:") + name.upper()
            q = kite.kc.quote([k])[k]
            b, s_ = q.get("buy_quantity") or 0, q.get("sell_quantity") or 0
            ltp = q.get("last_price") or ltp
            if b + s_:
                book = dict(buy=b, sell=s_, pct=round(100 * b / (b + s_), 1))
        except Exception:
            pass
    out = dict(sym=sym, iv=iv, period=period, bars=bars, ltp=ltp or (bars[-1]["close"] if bars else None), note=note,
               intraday=iv not in ("1D", "1W", "1M"), book=book)
    _cc[key] = (time.time(), out)
    if len(_cc) > 60:
        for k in sorted(_cc, key=lambda k: _cc[k][0])[:20]:
            _cc.pop(k, None)
    return out


def _token(kite, name):
    if not _tok:
        _tok.update({i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("NSE")})
    if name not in _tok and "_bse" not in _tok:
        _tok.update({i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("BSE")
                     if i.get("segment") == "INDICES" or i["tradingsymbol"] not in _tok})
        _tok["_bse"] = 1
    return _tok.get(name)
