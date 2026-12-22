"""Data for the interactive Modules page (/m on the web chart link): module messages with unread badges, live
tables (EARLY WATCH vs pivot, breakouts, block deals, long-term picks) and a daily chart for any stock you tap.
Paper / information only."""
import datetime as dt
import json
import os
import threading
import time

import inbox

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
_px = {"t": 0, "v": {}, "want": ()}
_tok = {}
_lock = threading.Lock()


def _load(p, d):
    try:
        with open(os.path.join(DATA, p), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return d


def _ltp(kite, syms):
    """Live prices for NSE stocks, at most one Kite call every 5 s for all page viewers."""
    syms = tuple(sorted(set(syms)))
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


def data(kite):
    B = inbox.load()
    items = {m: [dict(id=i, t=x["t"], text=x["text"], read=x["read"]) for i, x in enumerate(B["items"].get(m, []))][::-1]
             for m, _ in inbox.MODS}
    W = _load("swing_watch.json", {})
    L = _load("lt_list.json", {})
    deals = []
    try:
        import swing_deals as SD
        S = SD.summarize(SD.load_recent(10))
        deals = sorted(([s, d] for s, d in S.items() if abs(d["net_cr"]) >= 1), key=lambda x: -abs(x[1]["net_cr"]))[:25]
    except Exception as e:
        print("modules deals:", e)
    want = [s["stock"] for s in W.get("stocks", [])] + [r["stock"] for r in W.get("retests", [])] + list(L) + [s for s, _ in deals]
    px = _ltp(kite, want)
    alerted = set(W.get("alerted", []))
    watch = []
    for s in W.get("stocks", []):
        p = px.get(s["stock"])
        st = "BROKE OUT" if s["stock"] in alerted else ("above pivot" if p and p > s["pivot"] else "")
        watch.append(dict(sym=s["stock"], ltp=p, pivot=s["pivot"], stop=s["stop"], to_pivot=_pct(s["pivot"], p) if p else None,
                          status=st))
    watch.sort(key=lambda r: (r["status"] == "", r["to_pivot"] if r["to_pivot"] is not None else 99))
    brk = [r for r in watch if r["status"]]
    for r in W.get("retests", []):
        p = px.get(r["stock"])
        brk.append(dict(sym=r["stock"], ltp=p, pivot=r["level"], stop=r.get("stop"), to_pivot=_pct(r["level"], p) if p else None,
                        status="retest " + ("alerted" if r["stock"] in W.get("retest_alerted", []) else "zone")))
    dl = [dict(sym=s, net=round(d["net_cr"], 1), buy=round(d["buy_cr"], 1), sell=round(d["sell_cr"], 1), last=d["last"],
               ltp=px.get(s), vs=_pct(px.get(s), d.get("buy_px")) if d["net_cr"] > 0 else None) for s, d in deals]
    lt = [dict(sym=s, added=v.get("added"), price=v.get("price"), ltp=px.get(s), since=_pct(px.get(s), v.get("price")))
          for s, v in sorted(L.items())]
    return dict(counts=inbox.counts(B), labels=inbox.MODS, items=items, watch=watch, breakout=brk, deals=dl, lt=lt,
                scan=W.get("date"), live=bool(px), t=time.time())


def stock(kite, sym):
    """~9 months of daily candles + the levels the bot knows for this stock."""
    sym = sym.upper().strip()
    if not _tok:
        _tok.update({i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("NSE")})
    if sym not in _tok:
        return dict(error=f"{sym}: not an NSE stock")
    end = dt.datetime.now()
    df = kite.candles(_tok[sym], end - dt.timedelta(days=270), end, "day")
    bars = [dict(time=d.strftime("%Y-%m-%d"), open=r.open, high=r.high, low=r.low, close=r.close) for d, r in df.iterrows()]
    lines = []
    W = _load("swing_watch.json", {})
    for s in W.get("stocks", []):
        if s["stock"] == sym:
            lines += [dict(p=s["pivot"], c="#2962ff", t="buy above"), dict(p=s["stop"], c="#ef5350", t="stop")]
    for r in W.get("retests", []):
        if r["stock"] == sym:
            lines.append(dict(p=r["level"], c="#8e24aa", t="retest level"))
    v = _load("lt_list.json", {}).get(sym)
    if v and v.get("price"):
        lines.append(dict(p=v["price"], c="#f9a825", t="long-term added"))
    try:
        import swing_deals as SD
        d = SD.summarize([r for r in SD.load_recent(30) if r["symbol"] == sym]).get(sym)
        if d and d.get("buy_px"):
            lines.append(dict(p=round(d["buy_px"], 2), c="#26a69a", t="block buy avg"))
    except Exception:
        pass
    return dict(sym=sym, bars=bars, lines=lines)
