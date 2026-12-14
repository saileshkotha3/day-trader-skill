#!/usr/bin/env python3
"""Sector status: NSE sector indices from Kite - today, 1 week, 1 month, 3 months, strength vs NIFTY, trend.

  /sectors        -> the table (Telegram)
  sector_line()   -> one line for /plan and BUY alerts: the stock's sector and whether it is strong or weak
Stock -> sector comes from the NIFTY 500 list's "Industry" column (cached daily in data/industry.json), with a few
overrides (banks, defence). Status: STRONG = beating NIFTY by 2%+ over 1 month and above its 50-day avg;
WEAK = trailing NIFTY by 2%+ or below both its 50- and 200-day avg; otherwise NEUTRAL.
Info only: sector strength has not been backtested in our rules yet.
"""
import csv
import datetime as dt
import io
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as S  # noqa: E402

SECTORS = [  # (label, Kite index symbol, instrument token)
    ("Auto", "NIFTY AUTO", 263433), ("Bank", "NIFTY BANK", 260105), ("PSU Bank", "NIFTY PSU BANK", 262921),
    ("Pvt Bank", "NIFTY PVT BANK", 271113), ("Fin Services", "NIFTY FIN SERVICE", 257801),
    ("Capital Mkt", "NIFTY CAPITAL MKT", 414473), ("IT", "NIFTY IT", 259849), ("Pharma", "NIFTY PHARMA", 262409),
    ("Healthcare", "NIFTY HEALTHCARE", 288521), ("FMCG", "NIFTY FMCG", 261897), ("Consumption", "NIFTY CONSUMPTION", 257545),
    ("Cons Durables", "NIFTY CONSR DURBL", 288777), ("Metal", "NIFTY METAL", 263689), ("Realty", "NIFTY REALTY", 261129),
    ("Energy", "NIFTY ENERGY", 261641), ("Oil & Gas", "NIFTY OIL AND GAS", 289033), ("Infra", "NIFTY INFRA", 261385),
    ("Defence", "NIFTY IND DEFENCE", 413961), ("Chemicals", "NIFTY CHEMICALS", 420105), ("Media", "NIFTY MEDIA", 263945),
    ("Tourism", "NIFTY IND TOURISM", 414217), ("PSE", "NIFTY PSE", 262665), ("CPSE", "NIFTY CPSE", 268297),
    ("Commodities", "NIFTY COMMODITIES", 257289), ("Services", "NIFTY SERV SECTOR", 263177), ("MNC", "NIFTY MNC", 262153),
    ("Midcap 100", "NIFTY MIDCAP 100", 256777), ("Smallcap 100", "NIFTY SMLCAP 100", 267017),
]
INDUSTRY = {  # NIFTY 500 list "Industry" -> sector label
    "Automobile and Auto Components": "Auto", "Financial Services": "Fin Services", "Information Technology": "IT",
    "Healthcare": "Healthcare", "Fast Moving Consumer Goods": "FMCG", "Metals & Mining": "Metal", "Realty": "Realty",
    "Oil Gas & Consumable Fuels": "Oil & Gas", "Power": "Energy", "Capital Goods": "Infra", "Chemicals": "Chemicals",
    "Consumer Durables": "Cons Durables", "Construction": "Infra", "Construction Materials": "Infra",
    "Media Entertainment & Publication": "Media", "Consumer Services": "Consumption", "Services": "Services",
    "Telecommunication": "Services",
}
DEFENCE = {"HAL", "BEL", "BDL", "MAZDOCK", "COCHINSHIP", "GRSE", "DATAPATTNS", "BEML", "SOLARINDS", "ASTRAMICRO",
           "PARAS", "MIDHANI", "ZENTEC", "DCXINDIA", "APOLLO"}
STATUS = os.path.join(S.DATA, "sector_status.json")
IND = os.path.join(S.DATA, "industry.json")


def _pct(a, b):
    return 100 * (a / b - 1) if a and b else None


def status(kite, max_age_min=20):
    """[{label, sym, ltp, d1, w1, m1, m3, rel1m, rel3m, above50, above200, state}] - cached for max_age_min."""
    try:
        c = json.load(open(STATUS))
        if time.time() - c["t"] < max_age_min * 60:
            return c["rows"]
    except (OSError, ValueError, KeyError):
        pass
    syms = ["NSE:NIFTY 50"] + ["NSE:" + s for _, s, _ in SECTORS]
    try:
        q = kite.kc.quote(syms)
    except Exception:
        q = {}
    start = dt.date.today() - dt.timedelta(days=420)

    def series(sym, tok):
        B = S.daily(kite, "IDX_" + sym.replace(" ", "_"), tok, start)
        live = (q.get("NSE:" + sym) or {}).get("last_price")
        c = [b["c"] for b in B]
        if live and B and B[-1]["d"] == dt.date.today().isoformat():
            c[-1] = live
        elif live and B:
            c.append(live)
        prev = ((q.get("NSE:" + sym) or {}).get("ohlc") or {}).get("close")
        return c, live or (c[-1] if c else None), prev

    nc, _, nprev = series("NIFTY 50", S.NIFTY_TOKEN)
    n1m = _pct(nc[-1], nc[-22]) if len(nc) > 22 else None
    n3m = _pct(nc[-1], nc[-64]) if len(nc) > 64 else None
    rows = []
    for label, sym, tok in SECTORS:
        try:
            c, ltp, prev = series(sym, tok)
        except Exception as e:
            print("sector", sym, e)
            continue
        if len(c) < 60:
            continue
        a50 = sum(c[-50:]) / 50
        a200 = sum(c[-200:]) / 200 if len(c) >= 200 else None
        m1, m3 = _pct(c[-1], c[-22]), _pct(c[-1], c[-64])
        rel1 = m1 - n1m if m1 is not None and n1m is not None else None
        rel3 = m3 - n3m if m3 is not None and n3m is not None else None
        above50, above200 = c[-1] > a50, (c[-1] > a200 if a200 else None)
        if rel1 is not None and rel1 >= 2 and above50:
            state = "STRONG"
        elif (rel1 is not None and rel1 <= -2) or (not above50 and above200 is False):
            state = "WEAK"
        else:
            state = "NEUTRAL"
        rows.append(dict(label=label, sym=sym, ltp=ltp, d1=_pct(ltp, prev) if prev else _pct(c[-1], c[-2]),
                         w1=_pct(c[-1], c[-6]), m1=m1, m3=m3, rel1m=rel1, rel3m=rel3, above50=above50,
                         above200=above200, state=state))
    try:
        os.makedirs(S.DATA, exist_ok=True)
        json.dump(dict(t=time.time(), rows=rows, n1m=n1m), open(STATUS, "w"))
    except OSError:
        pass
    return rows


def industry_map(cfg=None):
    """{symbol: sector label} from the NIFTY 500 list (cached one day)."""
    try:
        c = json.load(open(IND))
        if time.time() - c["t"] < 86400:
            return c["m"]
    except (OSError, ValueError, KeyError):
        pass
    m, names = {}, {}
    try:
        import requests
        r = requests.get(S.LIST_URLS["nifty500"], headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        for x in csv.DictReader(io.StringIO(r.text)):
            s = (x.get("Symbol") or "").strip()
            ind = (x.get("Industry") or "").strip()
            name = (x.get("Company Name") or "").upper()
            if not s:
                continue
            names[s] = name
            if s in DEFENCE:
                m[s] = "Defence"
            elif ind == "Financial Services" and "BANK" in name:
                m[s] = "Bank"
            elif ind in INDUSTRY:
                m[s] = INDUSTRY[ind]
        json.dump(dict(t=time.time(), m=m), open(IND, "w"))
        json.dump(names, open(os.path.join(S.DATA, "industry_names.json"), "w"))
    except Exception as e:
        print("industry list failed:", e)
    return m


ICON = {"STRONG": "\U0001f7e2", "NEUTRAL": "\U0001f7e1", "WEAK": "\U0001f534"}


def sector_line(kite, sym):
    """'🏭 Sector: Auto 🟢 STRONG (1M +3.2% vs NIFTY, above 50-day)' or ''."""
    try:
        lab = industry_map().get(sym) or ("Defence" if sym in DEFENCE else None)
        if not lab:
            return ""
        row = next((r for r in status(kite) if r["label"] == lab), None)
        if not row:
            return ""
        rel = f"1M {row['rel1m']:+.1f}% vs NIFTY" if row["rel1m"] is not None else ""
        return (f"\U0001f3ed Sector: {lab} {ICON[row['state']]} {row['state']} ({rel}, today {row['d1']:+.1f}%, "
                f"{'above' if row['above50'] else 'below'} 50-day)")
    except Exception as e:
        print("sector line failed", sym, e)
        return ""


def report(kite, sort="1m"):
    rows = status(kite, max_age_min=5)
    if not rows:
        return "Sector data not available (Kite login?)."
    key = {"1d": "d1", "today": "d1", "1w": "w1", "3m": "rel3m"}.get(sort, "rel1m")
    rows = sorted(rows, key=lambda r: -(r.get(key) if r.get(key) is not None else -999))
    f = lambda v: (f"{v:+5.1f}%" if v is not None else "   -  ").rjust(7)
    out = [f"\U0001f4ca SECTORS {dt.datetime.now():%d-%m %H:%M}  (sorted by {'today' if key == 'd1' else '1 week' if key == 'w1' else '3M vs NIFTY' if key == 'rel3m' else '1M vs NIFTY'})",
           "<pre>" + f"{'Sector':<13}{'Today':>7}{'1W':>7}{'1M':>7}{'3M':>7}{'1MvsN':>7} T",
           ]
    for r in rows:
        tr = ("↑" if r["above50"] else "↓") + ("↑" if r["above200"] else "↓" if r["above200"] is False else "-")
        out.append(f"{r['label'][:12]:<13}{f(r['d1'])}{f(r['w1'])}{f(r['m1'])}{f(r['m3'])}{f(r['rel1m'])} {tr} {ICON[r['state']]}")
    out[-1] += "</pre>"
    out += ["T = above (↑) / below (↓) its 50-day and 200-day avg. \U0001f7e2 STRONG = beating NIFTY by 2%+ in a month and above 50-day;",
            "\U0001f534 WEAK = trailing NIFTY by 2%+ or below both averages. Sort: /sectors today | 1w | 3m",
            "Prefer swing buys in \U0001f7e2 sectors (info only - not backtested yet)."]
    return "\n".join(out)


PSU_BANKS = ("STATE BANK", "BANK OF BARODA", "PUNJAB NATIONAL", "CANARA BANK", "UNION BANK", "INDIAN BANK", "BANK OF INDIA",
             "BANK OF MAHARASHTRA", "UCO BANK", "CENTRAL BANK", "INDIAN OVERSEAS", "PUNJAB & SIND")


def members():
    """{sector label: [symbols]} from the NIFTY 500 industry list (banks also split PSU / private)."""
    out = {}
    names = {}
    try:
        names = json.load(open(os.path.join(S.DATA, "industry_names.json")))
    except (OSError, ValueError):
        pass
    for s, lab in industry_map().items():
        out.setdefault(lab, []).append(s)
        if lab == "Bank":
            nm = names.get(s, s).upper()
            out.setdefault("PSU Bank" if any(p in nm for p in PSU_BANKS) or s in ("SBIN", "PNB", "BANKBARODA", "CANBK",
                           "UNIONBANK", "INDIANB", "BANKINDIA", "MAHABANK", "UCOBANK", "CENTRALBK", "IOB", "PSB") else "Pvt Bank", []).append(s)
        if lab == "Defence":
            out.setdefault("Infra", []).append(s)
    return out


def stock_moves(kite, syms):
    """{symbol: dict(d1, w1, m1, m3)} - live price from Kite vs closes in data/swing_cache (no new downloads, fast)."""
    q = {}
    syms = list(syms)
    for i in range(0, len(syms), 200):
        try:
            q.update(kite.kc.quote(["NSE:" + s for s in syms[i:i + 200]]))
        except Exception as e:
            print("quote failed", e)
    today = dt.date.today().isoformat()
    out = {}
    for s in syms:
        x = q.get("NSE:" + s) or {}
        ltp, prev = x.get("last_price"), (x.get("ohlc") or {}).get("close")
        try:
            bars = json.load(open(os.path.join(S.CACHE, s.replace("&", "_") + ".json")))
            c = [b["c"] for b in bars if b["d"] < today]
        except (OSError, ValueError):
            c = []
        if ltp:
            c.append(ltp)
        if not c:
            continue
        out[s] = dict(d1=_pct(ltp, prev) if ltp and prev else None,
                      w1=_pct(c[-1], c[-6]) if len(c) > 6 else None,
                      m1=_pct(c[-1], c[-22]) if len(c) > 22 else None,
                      m3=_pct(c[-1], c[-64]) if len(c) > 64 else None)
    return out


def movers_report(kite, sort="1m", top=3):
    """Second message: the shares moving most inside each sector, same period and order as the table."""
    rows = status(kite, max_age_min=5)
    key = {"1d": "d1", "today": "d1", "1w": "w1", "3m": "rel3m"}.get(sort, "rel1m")
    skey = {"d1": "d1", "w1": "w1", "rel3m": "m3", "rel1m": "m1"}[key]
    rows = sorted(rows, key=lambda r: -(r.get(key) if r.get(key) is not None else -999))
    mem = members()
    mv = stock_moves(kite, {s for v in mem.values() for s in v})
    per = {"d1": "today", "w1": "1 week", "m1": "1 month", "m3": "3 months"}[skey]
    out = [f"\U0001f50e SHARES MOVING IN EACH SECTOR ({per}, NIFTY 500 members, top {top} up / weakest 1)"]
    none = []
    for r in rows:
        got = sorted(((s, mv[s][skey]) for s in mem.get(r["label"], []) if s in mv and mv[s][skey] is not None), key=lambda t: -t[1])
        if not got:
            none.append(r["label"])
            continue
        up = ", ".join(f"{s} {v:+.1f}%" for s, v in got[:top])
        low = f" | weakest {got[-1][0]} {got[-1][1]:+.1f}%" if len(got) > top else ""
        out.append(f"{ICON[r['state']]} {r['label']} ({len(got)}): {up}{low}")
    if none:
        out.append("No share list (index only): " + ", ".join(none))
    out.append("Shares from the NIFTY 500 'Industry' column; 1W/1M/3M use the saved daily closes (updated by the evening scan).")
    return "\n".join(out)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    cfg = S.load_cfg()
    kite = S.Kite(cfg)
    if not kite.logged_in():
        S.tg_send(cfg, "Sectors: Kite not logged in - send /login first.")
        return
    sort = (sys.argv[1] if len(sys.argv) > 1 else "1m").lower()
    text = report(kite, sort)
    send_html(cfg, text)
    print(text)
    try:
        more = movers_report(kite, sort)
    except Exception as e:
        more = f"Sector shares failed: {type(e).__name__}: {e}"
    send_html(cfg, more)
    print(more)


def send_html(cfg, text):
    """Telegram with HTML parse mode so the table lines up (<pre>)."""
    import requests
    api = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/sendMessage"
    body = text.replace("&", "&amp;").replace("<pre>", "\x00").replace("</pre>", "\x01").replace("<", "&lt;").replace(">", "&gt;")
    body = body.replace("\x00", "<pre>").replace("\x01", "</pre>")
    for chat in cfg.get("telegram_chat_ids", []):
        if int(chat):
            try:
                requests.post(api, data={"chat_id": chat, "text": body[:4000], "parse_mode": "HTML"}, timeout=15)
            except Exception as e:
                print("Telegram send failed:", e)


if __name__ == "__main__":
    main()
