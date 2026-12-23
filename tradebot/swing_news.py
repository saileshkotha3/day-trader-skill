#!/usr/bin/env python3
"""News check for swing candidates: Google News (India edition) headlines + NSE corporate announcements, last N days.

Each headline is scored with a keyword list (no AI, no keys): positive (orders, profit up, upgrade, target raised,
approvals, promoter buying...) or negative (loss, downgrade, SEBI/probe, resignation, pledge, promoter selling, block
sale...). Upcoming results / board meetings are flagged as EVENTS (a gap risk for a new swing trade).
Used by stock_swing.py for the EARLY WATCH list and today's breakouts. News is information, not a tested signal.

  python swing_news.py NEULANDLAB "Neuland Laboratories"     (manual check)
"""
import datetime as dt
import html
import re
import sys
import time
import urllib.parse
from email.utils import parsedate_to_datetime

import requests

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
GNEWS = "https://news.google.com/rss/search?q={q}&hl=en-IN&gl=IN&ceid=IN:en"
NSE_HOME = "https://www.nseindia.com/"
NSE_ANN = ("https://www.nseindia.com/api/corporate-announcements?index=equities&symbol={s}"
           "&from_date={a}&to_date={b}")

POS = [r"order(s)? (win|worth|from|bag|secure)", r"\b(bags?|wins?|secures?|bagged|won|secured)\b.*\b(order|contract|deal|project)",
       r"\bprofit (rises|jumps|surges|soars|up|grows|climbs)", r"\b(revenue|sales|income) (rises|jumps|surges|up|grows|climbs)",
       r"\bbeats?\b.*(estimate|expectation)", r"\bupgrade[sd]?\b", r"\btarget (price )?(raised|hiked|upgraded)", r"\braises? target",
       r"\b(buy|outperform|overweight|accumulate) (rating|call)\b", r"\binitiates? .*\b(buy|outperform)", r"\brecord (high|profit|revenue|sales)",
       r"\b(approval|approves|approved|clearance|nod)\b", r"\b(usfda|fda)\b.*\b(approval|nod|clean|zero observations|eir)",
       r"\bexpansion\b", r"\bnew (plant|capacity|facility)", r"\b(bonus|buyback|special dividend)\b", r"\bstake (buy|purchase|hike)",
       r"\bpromoters? (buy|increase|raise)", r"\b(fii|dii|mutual funds?) (buy|raise|increase)", r"\bblock deal\b.*\b(buy|bought|acquire)",
       r"\b(rall(y|ies)|surges?|soars?|jumps?|zooms?|spurts?|hits? (52-week|record|all-time) high)\b", r"\bstrong (results|quarter|growth|q[1-4])"]
NEG = [r"\b(loss|losses)\b(?!.*\bnarrow)", r"\bprofit (falls|drops|declines|slumps|plunges|down|dips|tanks)",
       r"\b(revenue|sales) (falls|drops|declines|down|slumps)", r"\bmiss(es|ed)?\b.*(estimate|expectation)", r"\bdowngrade[sd]?\b",
       r"\btarget (price )?(cut|lowered|reduced|slashed)", r"\bcuts? target", r"\b(sell|underperform|underweight|reduce) (rating|call)\b",
       r"\b(sebi|ed|cbi|income tax|gst)\b.*\b(probe|notice|order|raid|penalty|search)", r"\b(probe|raid|fraud|scam|penalty|fine[sd]?|show.cause)\b",
       r"\b(resigns?|resignation|quits?|steps? down)\b", r"\bpledge[sd]?\b", r"\bpromoters? (sell|cut|offload|reduce|trim)",
       r"\b(stake sale|offload|ofs|offer for sale)\b", r"\bblock deal\b.*\b(sell|sold)", r"\b(default|insolvency|nclt|downgrade)\b",
       r"\b(warning letter|import alert|form 483|observations)\b", r"\b(recall|ban|strike|shutdown|fire|accident)\b",
       r"\b(slump|plunges?|tanks?|crash(es)?|tumbles?|slides?|sinks?|falls? \d|drops? \d|hits? 52-week low)\b", r"\bweak (results|quarter|guidance|demand)"]
EVENT = [r"\bboard meeting\b", r"\b(q[1-4]|quarterly|financial) results?\b.*\b(on|date|scheduled|to consider)\b",
         r"\bto consider\b.*\b(results|fund ?raising|dividend|bonus|split)", r"\bresults? (date|preview|today|tomorrow)\b", r"\bagm\b|\begm\b"]
POS_RE, NEG_RE, EVT_RE = [re.compile(p, re.I) for p in POS], [re.compile(p, re.I) for p in NEG], [re.compile(p, re.I) for p in EVENT]


def score(text):
    """+1 positive, -1 negative, 0 neutral/mixed; plus True if it announces an upcoming event."""
    p = sum(1 for r in POS_RE if r.search(text))
    n = sum(1 for r in NEG_RE if r.search(text))
    return (1 if p > n else -1 if n > p else 0), any(r.search(text) for r in EVT_RE)


def google_news(name, days=7, session=None):
    q = urllib.parse.quote(f'"{name}" when:{days}d')
    r = (session or requests).get(GNEWS.format(q=q), headers=UA, timeout=20)
    r.raise_for_status()
    return parse_rss(r.text)


def parse_rss(xml):
    out = []
    for it in re.findall(r"<item>(.*?)</item>", xml, re.S):
        t = re.search(r"<title>(.*?)</title>", it, re.S)
        d = re.search(r"<pubDate>(.*?)</pubDate>", it, re.S)
        src = re.search(r"<source[^>]*>(.*?)</source>", it, re.S)
        lk = re.search(r"<link>(.*?)</link>", it, re.S)
        if not t:
            continue
        title = html.unescape(re.sub(r"<!\[CDATA\[|\]\]>", "", t.group(1))).strip()
        if src:
            s = html.unescape(src.group(1)).strip()
            title = re.sub(r"\s+-\s+" + re.escape(s) + r"$", "", title)
        try:
            when = parsedate_to_datetime(d.group(1)).date() if d else None
        except (TypeError, ValueError):
            when = None
        out.append(dict(date=when, title=title, source=html.unescape(src.group(1)) if src else "Google News",
                        link=html.unescape(lk.group(1)).strip() if lk else ""))
    return out


class NSE:
    """NSE corporate announcements (the company's own filings). NSE needs browser-like cookies: visit home first."""

    def __init__(self):
        self.s = requests.Session()
        self.s.headers.update(dict(UA, **{"Accept": "application/json, text/plain, */*", "Referer": NSE_HOME}))
        self.ok = False

    def warm(self):
        try:
            self.s.get(NSE_HOME, timeout=15)
            self.ok = True
        except requests.RequestException:
            self.ok = False

    def announcements(self, symbol, days=7):
        if not self.ok:
            self.warm()
        b = dt.date.today()
        a = b - dt.timedelta(days=days)
        r = self.s.get(NSE_ANN.format(s=urllib.parse.quote(symbol), a=a.strftime("%d-%m-%Y"), b=b.strftime("%d-%m-%Y")), timeout=20)
        r.raise_for_status()
        out = []
        for x in r.json() if isinstance(r.json(), list) else r.json().get("data", []):
            when = None
            for k in ("an_dt", "sort_date", "exchdisstime"):
                try:
                    when = dt.datetime.strptime(str(x.get(k, ""))[:11].strip(), "%d-%b-%Y").date()
                    break
                except ValueError:
                    try:
                        when = dt.date.fromisoformat(str(x.get(k, ""))[:10])
                        break
                    except ValueError:
                        pass
            text = f"{x.get('desc', '')}: {x.get('attchmntText', '')}".strip(": ")
            out.append(dict(date=when, title=text[:220], source="NSE filing"))
        return out


def check(symbol, name, days=7, nse=None, session=None):
    """Summary dict: pos, neg, events, verdict (POSITIVE/NEGATIVE/MIXED/QUIET), top headlines, errors."""
    items, errs = [], []
    try:
        items += google_news(name or symbol, days, session)
    except Exception as e:
        errs.append(f"news: {type(e).__name__}")
    if nse is not None:
        try:
            items += nse.announcements(symbol, days)
        except Exception as e:
            errs.append(f"NSE: {type(e).__name__}")
    seen, rows = set(), []
    for x in items:
        k = x["title"].lower()[:80]
        if k in seen:
            continue
        seen.add(k)
        s, ev = score(x["title"])
        rows.append(dict(x, s=s, ev=ev))
    pos = sum(r["s"] > 0 for r in rows)
    neg = sum(r["s"] < 0 for r in rows)
    events = [r for r in rows if r["ev"]]
    verdict = ("QUIET" if not rows else "NEGATIVE" if neg >= 2 and neg > pos else "POSITIVE" if pos >= 2 and pos > neg
               else "MIXED" if pos and neg else "slightly positive" if pos else "slightly negative" if neg else "neutral")
    rows.sort(key=lambda r: (abs(r["s"]) + r["ev"], r["date"] or dt.date.min), reverse=True)
    # one line each, always in this order: best positive, worst negative, newest neutral
    fmt = lambda r, tag: f"{tag} {r['title'][:110]} ({r['date'] or '?'}, {r['source']})"
    best_pos = next((r for r in rows if r["s"] > 0), None)
    best_neg = next((r for r in rows if r["s"] < 0), None)
    neutral = max((r for r in rows if r["s"] == 0), key=lambda r: (r["ev"], r["date"] or dt.date.min), default=None)
    top = [fmt(r, tag) for r, tag in ((best_pos, "+ Positive:"), (best_neg, "- Negative:"), (neutral, "· Neutral:")) if r]
    return dict(symbol=symbol, n=len(rows), pos=pos, neg=neg, events=len(events), verdict=verdict, top=top,
                event_text=events[0]["title"][:110] if events else "", errors=errs)


def one_line(r):
    if not r:
        return ""
    s = f"News {r['verdict']} (+{r['pos']}/-{r['neg']} of {r['n']}, 7d)"
    if r["events"]:
        s += f" EVENT: {r['event_text']}"
    if r["errors"] and not r["n"]:
        s += " [news fetch failed: " + ", ".join(r["errors"]) + "]"
    return s


def check_many(pairs, days=7, use_nse=True, pause=0.6):
    """pairs: [(symbol, company name)] -> {symbol: summary}."""
    nse = NSE() if use_nse else None
    sess = requests.Session()
    out = {}
    for sym, name in pairs:
        out[sym] = check(sym, name, days, nse, sess)
        time.sleep(pause)
    return out


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    sym = sys.argv[1] if len(sys.argv) > 1 else "RELIANCE"
    name = sys.argv[2] if len(sys.argv) > 2 else sym
    r = check_many([(sym, name)])[sym]
    print(one_line(r))
    print("\n".join(r["top"]))
