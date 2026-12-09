"""Company check for alerts and /plan: fundamentals (good / average / weak) + recent results + recent price pattern.

Fundamentals come from Yahoo Finance (free, via the yfinance package; install once on the PC:  pip install yfinance).
Cached for 7 days in data/fund_cache.json. If Yahoo fails, the alert still goes out without this part.
INFO ONLY: these checks are NOT part of the tested swing rules (they were not backtested), and Yahoo data can be
late or wrong - check screener.in / the company's results before a big decision.
"""
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(HERE, "data", "fund_cache.json")
DAYS = 7


def _load():
    try:
        with open(CACHE) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _num(x):
    try:
        x = float(x)
        return None if x != x else x  # NaN -> None
    except (TypeError, ValueError):
        return None


def _fetch(sym):
    import yfinance as yf
    t = yf.Ticker(sym + ".NS")
    i = t.info or {}
    d = dict(name=i.get("longName") or i.get("shortName") or sym, sector=i.get("sector") or "", industry=i.get("industry") or "",
             mcap=_num(i.get("marketCap")), pe=_num(i.get("trailingPE")), roe=_num(i.get("returnOnEquity")),
             de=_num(i.get("debtToEquity")), margin=_num(i.get("profitMargins")), rev_g=_num(i.get("revenueGrowth")),
             eps_g=_num(i.get("earningsGrowth")), promoter=_num(i.get("heldPercentInsiders")), q=[])
    try:
        q = t.quarterly_income_stmt
        if q is not None and not q.empty:
            cols = list(q.columns)[:5][::-1]  # oldest -> newest
            def row(*names):
                for n in names:
                    if n in q.index:
                        return [_num(q.loc[n, c]) for c in cols]
                return [None] * len(cols)
            sales, profit = row("Total Revenue", "Operating Revenue"), row("Net Income", "Net Income Common Stockholders")
            d["q"] = [dict(p=str(c)[:7], s=s, n=n) for c, s, n in zip(cols, sales, profit)]
    except Exception:
        pass
    return d


def get(sym):
    """Fundamentals dict (cached), or None if unavailable."""
    c = _load()
    e = c.get(sym)
    if e and time.time() - e.get("t", 0) < DAYS * 86400:
        return e.get("d")
    try:
        d = _fetch(sym)
    except Exception as ex:
        print("fundamentals", sym, type(ex).__name__, ex)
        return e.get("d") if e else None  # stale is better than nothing
    c[sym] = dict(t=time.time(), d=d)
    try:
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w") as fh:
            json.dump(c, fh)
    except OSError:
        pass
    return d


def _trend(vals):
    v = [x for x in vals if x is not None]
    if len(v) < 3:
        return "n/a"
    up = sum(b > a for a, b in zip(v, v[1:]))
    if v[-1] < 0:
        return "LOSS last quarter"
    return "rising" if up == len(v) - 1 else "mostly rising" if up >= len(v) - 2 and v[-1] > v[0] else \
        "falling" if up == 0 else "mixed"


def _cr(x):
    return "-" if x is None else f"{x / 1e7:,.0f}"


def verdict(d):
    """(label, score, max, reasons) - simple quality score from the Yahoo numbers."""
    pts, reasons, n = 0, [], 0
    def chk(ok, good, bad):
        nonlocal pts, n
        if ok is None:
            return
        n += 1
        pts += bool(ok)
        reasons.append(("✅" if ok else "❌") + (good if ok else bad))
    chk(None if d.get("roe") is None else d["roe"] >= 0.15, f"ROE {100 * (d.get('roe') or 0):.0f}%", f"ROE {100 * (d.get('roe') or 0):.0f}% (<15%)")
    chk(None if d.get("de") is None else d["de"] < 100, f"debt/equity {(d.get('de') or 0) / 100:.1f}",
        f"debt/equity {(d.get('de') or 0) / 100:.1f} (high)")
    chk(None if d.get("margin") is None else d["margin"] >= 0.08, f"profit margin {100 * (d.get('margin') or 0):.0f}%",
        f"profit margin {100 * (d.get('margin') or 0):.0f}% (thin)")
    chk(None if d.get("rev_g") is None else d["rev_g"] >= 0.10, f"sales growth {100 * (d.get('rev_g') or 0):+.0f}%",
        f"sales growth {100 * (d.get('rev_g') or 0):+.0f}% (<10%)")
    chk(None if d.get("eps_g") is None else d["eps_g"] >= 0.10, f"profit growth {100 * (d.get('eps_g') or 0):+.0f}%",
        f"profit growth {100 * (d.get('eps_g') or 0):+.0f}% (<10%)")
    prof = [x["n"] for x in d.get("q", []) if x.get("n") is not None]
    chk(None if len(prof) < 3 else all(x > 0 for x in prof), "profit in every recent quarter", "a loss in a recent quarter")
    if n < 3:
        return "n/a", pts, n, reasons
    r = pts / n
    return ("GOOD" if r >= 0.75 else "AVERAGE" if r >= 0.45 else "WEAK"), pts, n, reasons


def fund_lines(sym, short=False):
    """Lines for an alert / plan. short=True: one line (alert headline, WhatsApp)."""
    try:
        d = get(sym)
    except Exception:
        d = None
    if not d:
        return ["\U0001f3e2 Fundamentals: not available (pip install yfinance on the PC, or Yahoo did not answer)"]
    lab, p, n, why = verdict(d)
    icon = {"GOOD": "\U0001f7e2", "AVERAGE": "\U0001f7e1", "WEAK": "\U0001f534"}.get(lab, "⚪")
    q = d.get("q", [])
    st, pt = _trend([x["s"] for x in q]), _trend([x["n"] for x in q])
    if short:
        return [f"\U0001f3e2 Company: {icon} {lab} ({p}/{n})" + (f", sales {st}, profit {pt}" if q else "")]
    out = [f"\U0001f3e2 COMPANY: {icon} {lab} fundamentals ({p}/{n}) - {d.get('name', sym)}"
           + (f" | {d['sector']}" if d.get("sector") else "")
           + (f" | m-cap ₹{_cr(d.get('mcap'))} cr" if d.get("mcap") else "")
           + (f" | P/E {d['pe']:.0f}" if d.get("pe") else ""),
           "   " + "  ".join(why)]
    if q:
        out.append(f"   Results (last {len(q)} qtrs, ₹ cr): sales " + " → ".join(_cr(x["s"]) for x in q) + f" ({st}) | "
                   f"profit " + " → ".join(_cr(x["n"]) for x in q) + f" ({pt})")
    if d.get("promoter") is not None:
        out[-1] += f" | promoters/insiders {100 * d['promoter']:.0f}%"
    out.append("   (info only - not part of the tested rules; Yahoo data can be late: check the latest results)")
    return out


def pattern_lines(B, F, nifty_closes=None, short=False):
    """Recent price pattern of the stock from daily bars (completed days)."""
    import stock_swing as SW
    i = len(B) - 1
    c = [b["c"] for b in B]
    f = F["f"]
    ret = lambda n: 100 * (c[i] / c[i - n] - 1) if i >= n else None
    r1, r3, r6 = ret(21), ret(63), ret(126)
    hi52 = max(b["h"] for b in B[max(0, i - 251):i + 1])
    off = 100 * (c[i] / hi52 - 1)
    tags = []
    s50, s150, s200 = f["s50"][i], f["s150"][i], f["s200"][i]
    if F.get("DS", F["D"])[i]:
        tags.append("steady uptrend (50>150>200)")
    elif s50 and s150 and s200 and c[i] > s200 and s50 < s150:
        tags.append("recovering after a correction")
    elif s200 and c[i] < s200:
        tags.append("downtrend (below 200-day)")
    if SW.early_vcp(B, F, i):
        tags.append("tight base (VCP)")
    big = [(B[k]["d"], 100 * (B[k]["c"] / B[k - 1]["c"] - 1)) for k in range(i - 9, i + 1)
           if abs(B[k]["c"] / B[k - 1]["c"] - 1) >= 0.07 and B[k]["v"] >= 3 * (f["v50"][k] or 1e18)]
    if big:
        tags.append(f"big news-type move {big[-1][1]:+.0f}% on {big[-1][0]} (check the news)")
    if off >= -5:
        tags.append("near 52-week high")
    elif off <= -25:
        tags.append(f"{-off:.0f}% below 52-week high")
    rel = ""
    if nifty_closes and len(nifty_closes) > 63 and r3 is not None:
        n3 = 100 * (nifty_closes[-1] / nifty_closes[-64] - 1)
        rel = f" (NIFTY {n3:+.1f}%: {'stronger' if r3 > n3 else 'weaker'} than the market)"
    txt = ", ".join(tags) or "no clear pattern"
    perf = " | ".join(f"{k} {v:+.1f}%" for k, v in (("1M", r1), ("3M", r3), ("6M", r6)) if v is not None)
    if short:
        return [f"\U0001f4c8 Pattern: {txt} | 3M {r3:+.1f}%" + rel if r3 is not None else f"\U0001f4c8 Pattern: {txt}"]
    return [f"\U0001f4c8 RECENT PATTERN: {txt}", f"   {perf}{rel} | {off:+.1f}% vs 52-week high {hi52:.2f}"]
