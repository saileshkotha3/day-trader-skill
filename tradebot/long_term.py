#!/usr/bin/env python3
"""LONG-TERM VISION section for TradeBot: your own long-term list + an automatic NIFTY 500 screen. Research only, never orders.

  python long_term.py report          full weekly report (your list + screen) -> Telegram
  python long_term.py check           your list only; alerts when a stock ENTERS the buy zone or BREAKS its 200-day avg
  python long_term.py add ITC RBLBANK  /  remove ITC  /  list
Telegram: /lt (report now), /lt add ITC, /lt remove ITC, /lt list.
The bot sends the report every week on lt_day at lt_time (default Friday 16:30, after the close, while Kite is still
logged in), and runs the alert check on the other weekdays at the same time (setting lt_alerts).

PER STOCK (daily data, about 4 years; only COMPLETED months are used for the monthly numbers)
  Trend     : price vs 200-day avg, 200-day avg rising (vs 60 days ago), monthly RSI14, monthly close vs 10-month avg
  Strength  : 1-year return vs NIFTY 50 (relative strength), 3-year return, distance from the 52-week high
  Score 0-6 : monthly RSI > 50 | month close > 10-month avg | price > 200-day avg | 200-day avg rising |
              beats NIFTY over 1 year | within 25% of the 52-week high
  ZONE      : BUY ZONE  - 200-day avg rising and price 0-8% above it (the usual long-term pullback entry)
              HEALTHY   - uptrend, 8-25% above the 200-day avg
              EXTENDED  - more than 25% above the 200-day avg (wait for a pullback)
              TESTING   - just below a RISING 200-day avg (support test, watch)
              BROKEN    - below a FALLING 200-day avg (review the reason you hold it)
SCREEN (NIFTY 500, liquid): score 6/6, monthly RSI > 60, 1-year return beats NIFTY by 10+ points, 3-year return > 0,
  and price in the BUY ZONE or HEALTHY; ranked by relative strength. Top lt_screen_top (10).
Plus the last block deal (365 days) and a 7-day news check for each stock on your list.
These rules are common long-term practice, NOT backtested here. Information, not advice.
"""
import datetime as dt
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as SW  # noqa: E402

DATA = SW.DATA
LIST = os.path.join(DATA, "lt_list.json")
STATE = os.path.join(DATA, "lt_state.json")
LOCK = os.path.join(DATA, "lt.lock")
YEARS = 4


# ---------------- your list ----------------
def load_list():
    try:
        with open(LIST) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def save_list(L):
    os.makedirs(DATA, exist_ok=True)
    with open(LIST, "w") as fh:
        json.dump(L, fh, indent=1)


def clean_sym(s):
    return s.strip().upper().replace("NSE:", "").strip(",;")


def add(syms, prices=None):
    L, out = load_list(), []
    for s in map(clean_sym, syms):
        if not s:
            continue
        if s in L:
            out.append(f"{s} already on the list")
            continue
        L[s] = dict(added=dt.date.today().isoformat(), price=(prices or {}).get(s))
        out.append(f"{s} added")
    save_list(L)
    return "; ".join(out) + f". Long-term list: {len(L)} stocks."


def remove(syms):
    L, out = load_list(), []
    for s in map(clean_sym, syms):
        out.append(f"{s} removed" if L.pop(s, None) is not None else f"{s} was not on the list")
    save_list(L)
    return "; ".join(out) + f". Long-term list: {len(L)} stocks."


def show_list():
    L = load_list()
    if not L:
        return "Long-term list is empty. Add stocks with /lt add ITC RBLBANK"
    return "Long-term list (" + str(len(L)) + "):\n" + "\n".join(
        f"{s}  added {v.get('added', '?')}" + (f" @ {v['price']:.2f}" if v.get("price") else "") for s, v in sorted(L.items()))


# ---------------- analysis ----------------
def month_rsi_and_trend(B):
    """Monthly RSI14 and close vs 10-month avg, from COMPLETED months only."""
    keys, _, _, mC = SW._resample(B, lambda d: d[:7])
    if keys and keys[-1] == B[-1]["d"][:7] and B[-1]["d"] < _month_last_trading_guess(B[-1]["d"]):
        mC = mC[:-1]
    r, s10 = SW.rsi(mC), SW.sma(mC, 10)
    if not mC or r[-1] is None or s10[-1] is None:
        return None, None
    return r[-1], mC[-1] > s10[-1]


def _month_last_trading_guess(d):
    """Last weekday of d's month (holidays ignored): a month counts as complete once its last weekday has a bar."""
    x = dt.date.fromisoformat(d)
    nxt = (x.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
    last = nxt - dt.timedelta(days=1)
    while last.weekday() >= 5:
        last -= dt.timedelta(days=1)
    return last.isoformat()


def ret(B, days):
    return (B[-1]["c"] / B[-1 - days]["c"] - 1) * 100 if len(B) > days else None


def analyse(B, nifty_1y):
    C = [b["c"] for b in B]
    s200 = SW.sma(C, 200)
    i, c = len(B) - 1, C[-1]
    if s200[i] is None:
        return None
    rising = s200[i - 60] is not None and s200[i] > s200[i - 60]
    gap = (c / s200[i] - 1) * 100
    hi52 = max(b["h"] for b in B[-250:])
    off_hi = (1 - c / hi52) * 100
    mrsi, mup = month_rsi_and_trend(B)
    r1, r3 = ret(B, 250), ret(B, 750)
    rs = None if r1 is None or nifty_1y is None else r1 - nifty_1y
    wk_rsi = SW.rsi(SW._resample(B, lambda d: dt.date.fromisoformat(d).isocalendar()[:2])[3])[-1]
    checks = [("mRSI>50", bool(mrsi and mrsi > 50)), ("M>10mAvg", bool(mup)), ("P>200DMA", c > s200[i]),
              ("200DMA up", rising), ("beats NIFTY 1y", bool(rs is not None and rs > 0)), ("<25% off high", off_hi < 25)]
    if rising and 0 <= gap <= 8:
        zone = "BUY ZONE"
    elif rising and 8 < gap <= 25:
        zone = "HEALTHY"
    elif gap > 25:
        zone = "EXTENDED"
    elif rising and gap < 0:
        zone = "TESTING"
    elif gap < 0:
        zone = "BROKEN"
    else:
        zone = "FLAT"  # above a falling/flat 200-day avg (0-25%)
    return dict(close=c, s200=s200[i], gap=gap, rising=rising, hi52=hi52, off_hi=off_hi, mrsi=mrsi, mup=mup, wrsi=wk_rsi,
                r1=r1, r3=r3, rs=rs, checks=checks, score=sum(ok for _, ok in checks), zone=zone, day=B[-1]["d"])


ZONE_ICON = {"BUY ZONE": "\U0001f7e2", "HEALTHY": "\U0001f535", "EXTENDED": "\U0001f7e0", "TESTING": "\U0001f7e1",
             "BROKEN": "\U0001f534", "FLAT": "⚪"}
ZONE_HINT = {"BUY ZONE": "near a rising 200-day avg - usual long-term accumulation area",
             "HEALTHY": "uptrend intact - add on dips toward the 200-day avg",
             "EXTENDED": "far above the 200-day avg - wait for a pullback before adding",
             "TESTING": "just below a rising 200-day avg - support test, watch the next weeks",
             "BROKEN": "below a falling 200-day avg - review the reason you hold it",
             "FLAT": "200-day avg flat/falling - no clear long-term trend yet"}


def pct(x):
    return "n/a" if x is None else f"{x:+.0f}%"


def stock_block(n, s, a, entry=None, news=None, deal=None):
    rs_txt = "n/a" if a["rs"] is None else f"{a['rs']:+.0f} pts vs NIFTY"
    t = (f"{n}. {ZONE_ICON[a['zone']]} {s} {a['close']:.2f}  {a['zone']}  score {a['score']}/6\n"
         f"   200-DMA {a['s200']:.2f} ({a['gap']:+.1f}%, {'rising' if a['rising'] else 'falling'}) | 52w high {a['hi52']:.2f} (-{a['off_hi']:.0f}%)\n"
         f"   1y {pct(a['r1'])} ({rs_txt}) | 3y {pct(a['r3'])} | RSI month {a['mrsi'] or 0:.0f} / week {a['wrsi'] or 0:.0f}\n"
         f"   {ZONE_HINT[a['zone']]}\n"
         f"   " + " ".join(("✓" if ok else "✗") + nm for nm, ok in a["checks"]))
    if entry and entry.get("price") and entry.get("added") != a["day"] and entry.get("added", "") < dt.date.today().isoformat():
        t += f"\n   since you added ({entry.get('added')}): {100 * (a['close'] / entry['price'] - 1):+.1f}%"
    if deal:
        t += "\n   \U0001f4bc " + deal
    if news:
        t += "\n   \U0001f4f0 " + news
    return t


def nifty_1y(kite):
    B = SW.daily(kite, "NIFTY_50_INDEX", SW.NIFTY_TOKEN, dt.date.today() - dt.timedelta(days=int(YEARS * 365.25) + 30))
    return ret(B, 250), B


def tokens(kite):
    if not SW.TOKENS:
        SW.TOKENS.update({i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("NSE")})
    return SW.TOKENS


def my_list_rows(cfg, kite, n1y, with_extras=True):
    L = load_list()
    tok = tokens(kite)
    start = dt.date.today() - dt.timedelta(days=int(YEARS * 365.25) + 30)
    rows, bad = [], []
    for s in sorted(L):
        if s not in tok:
            bad.append(f"{s}: not an NSE symbol (remove it with /lt remove {s})")
            continue
        try:
            B = SW.daily(kite, s, int(tok[s]), start)
            a = analyse(B, n1y) if len(B) >= 260 else None
            if a is None:
                bad.append(f"{s}: under 1 year of price history (new listing) - no long-term check yet")
                continue
            if not L[s].get("price"):  # first run after /lt add: remember the price as your reference
                L[s]["price"] = round(a["close"], 2)
            rows.append((s, a))
        except Exception as e:
            bad.append(f"{s}: check failed ({e})")
    save_list(L)
    extras = {}
    if with_extras and rows:
        names = [s for s, _ in rows]
        if cfg.get("sw_deals", True):
            try:
                import swing_deals
                dr = swing_deals.load_recent(365, ("block",))
                for s in names:
                    extras.setdefault(s, {})["deal"] = swing_deals.last_deal(dr, s) or "No block deal in the last 365 days"
            except Exception as e:
                print("deals check failed:", e)
        if cfg.get("sw_news", True):
            try:
                import swing_news
                if not SW.NAMES:
                    try:
                        SW.universe(kite, cfg)
                    except Exception:
                        pass
                res = swing_news.check_many([(s, SW.NAMES.get(s) or s) for s in names])
                for s, r in res.items():
                    extras.setdefault(s, {})["news"] = swing_news.one_line(r) + "".join("\n      " + t for t in r["top"][:1])
            except Exception as e:
                print("news check failed:", e)
    return L, rows, bad, extras


def screen(cfg, kite, n1y, exclude=()):
    data = SW.load_all(kite, YEARS, cfg)
    liq = cfg.get("sw_min_turnover_cr", 5) * 1e7
    out = []
    for s, B in data.items():
        if s in exclude or len(B) < 760:
            continue
        tv = SW.sma([b["c"] * b["v"] for b in B[-60:]], 50)[-1] or 0
        if tv < liq:
            continue
        a = analyse(B, n1y)
        if (a and a["score"] == 6 and (a["mrsi"] or 0) > 60 and a["rs"] is not None and a["rs"] >= 10
                and (a["r3"] or 0) > 0 and a["zone"] in ("BUY ZONE", "HEALTHY")):
            out.append((s, a))
    out.sort(key=lambda x: (x[1]["zone"] != "BUY ZONE", -x[1]["rs"]))
    return out, len(data)


def report(cfg, kite):
    n1y, NB = nifty_1y(kite)
    L, rows, bad, extras = my_list_rows(cfg, kite, n1y)
    day = NB[-1]["d"] if NB else dt.date.today().isoformat()
    order = {"BUY ZONE": 0, "TESTING": 1, "BROKEN": 2, "HEALTHY": 3, "FLAT": 4, "EXTENDED": 5}
    rows.sort(key=lambda x: (order[x[1]["zone"]], -x[1]["score"]))
    zones = {}
    for _, a in rows:
        zones[a["zone"]] = zones.get(a["zone"], 0) + 1
    head = (f"③ LONG-TERM VISION - week ending {day}. Research only, not advice.\n"
            f"NIFTY 50 1-year: {pct(n1y)}\n"
            f"Your list: {len(L)} stocks" + (" | " + ", ".join(f"{ZONE_ICON[z]} {z} {k}" for z, k in zones.items()) if zones else ""))
    mine = ("\n\n".join(stock_block(n, s, a, L.get(s), extras.get(s, {}).get("news"), extras.get(s, {}).get("deal"))
                        for n, (s, a) in enumerate(rows, 1))
            or "Your long-term list is empty. Add stocks: /lt add ITC RBLBANK")
    if bad:
        mine += "\n\nNot checked:\n" + "\n".join(bad)
    _save_state({s: a["zone"] for s, a in rows})
    msgs = [head + "\n\n" + mine]
    try:
        picks, n = screen(cfg, kite, n1y, exclude=set(L))
        top = picks[:int(cfg.get("lt_screen_top", 10))]
        msgs.append(f"③ LONG-TERM SCREEN: {len(picks)} of {n} NIFTY 500 stocks pass (score 6/6, monthly RSI > 60, "
                    f"beats NIFTY by 10+ pts over 1 year, 3-year return > 0, BUY ZONE or HEALTHY). Top {len(top)}:\n\n"
                    + ("\n\n".join(stock_block(k, s, a) for k, (s, a) in enumerate(top, 1)) or "none this week")
                    + "\n\nAdd one to your list: /lt add SYMBOL")
    except Exception as e:
        msgs.append(f"③ LONG-TERM SCREEN failed: {type(e).__name__}: {e}")
    return msgs


def _load_state():
    try:
        with open(STATE) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _save_state(z):
    with open(STATE, "w") as fh:
        json.dump(z, fh, indent=1)


def check(cfg, kite):
    """Alert only on a CHANGE: a stock on your list enters the BUY ZONE, or falls to TESTING/BROKEN."""
    n1y, _ = nifty_1y(kite)
    L, rows, bad, _ = my_list_rows(cfg, kite, n1y, with_extras=False)
    old, msgs = _load_state(), []
    for s, a in rows:
        was = old.get(s)
        if was is not None and was != a["zone"] and a["zone"] in ("BUY ZONE", "TESTING", "BROKEN"):
            msgs.append(f"③ LONG-TERM ALERT {s}: {was} -> {a['zone']}\n" + stock_block(1, s, a, L.get(s))[3:])
    _save_state({s: a["zone"] for s, a in rows})
    return msgs


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    mode = sys.argv[1] if len(sys.argv) > 1 else "report"
    if mode in ("add", "remove", "list"):
        print(add(sys.argv[2:]) if mode == "add" else remove(sys.argv[2:]) if mode == "remove" else show_list())
        return
    cfg = SW.load_cfg()
    os.makedirs(DATA, exist_ok=True)
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 3600:
        print("Another long-term run is in progress.")
        return
    open(LOCK, "w").close()
    try:
        kite = SW.Kite(cfg)
        if not kite.logged_in():
            SW.tg_send(cfg, "Long-term vision: Kite not logged in - send /login, then /lt.")
            return
        for part in (report(cfg, kite) if mode == "report" else check(cfg, kite)):
            SW.tg_send(cfg, part)
            SW.safe_print(part + "\n")
    except Exception as e:
        print("long_term failed:", e)
        SW.tg_send(cfg, f"Long-term vision {mode} failed: {type(e).__name__}: {e}")
    finally:
        try:
            os.remove(LOCK)
        except OSError:
            pass


if __name__ == "__main__":
    main()
