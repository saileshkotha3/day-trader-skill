#!/usr/bin/env python3
"""Stock swing desk for TradeBot: Monthly -> Weekly -> Daily filters + VCP + breakout. Paper only, never orders.

  python stock_swing.py scan    evening scan: watchlist, today's breakouts, swing paper positions -> Telegram
  python stock_swing.py test    8-year layer-by-layer backtest -> Telegram summary + Excel   (about 5 minutes)
  python stock_swing.py plan RBLBANK ITC   breakout level, retest zone, stop-loss, exits for any stock -> Telegram
Telegram: /swing (scan now), /swingtest (backtest). The bot also runs the scan by itself after the close
(config: sw_auto_scan, sw_scan_time). Needs today's Kite login.

LAYERS (only COMPLETED weeks/months are used -> no look-ahead)
  M  monthly : RSI14 > 55 and close > 10-month SMA
  W  weekly  : RSI14 > 55, ADX14 > 20 with +DI > -DI, close > 30-week SMA
  D  daily   : C > SMA50 > SMA150 > SMA200, SMA200 rising (20 days), C >= 75% of 52w high, >= 130% of 52w low, RSI14 > 50
  V  VCP     : ranges of days -40..-21 > -20..-11 > -10..-1, last range <= 10%, 10-day volume < 50-day volume
ENTRY  : close > highest high of the previous 20 days on volume >= 1.5 x 50-day average
EXIT   : stop = lowest low of the 10 days before entry (never more than 8% below); after day 5 a close below the
         21-day EMA; time stop 40 trading days. Charges 0.25% round trip.
PAPER  : rule "breakout + VCP + Daily" (best in the 2018-2026 test). Size = sw_risk_pct of capital at risk to the stop.
EARLY  : (sw_early_alerts, default on) the evening scan saves tomorrow's setups (VCP + Daily trend + RSI > 55, NIFTY above
         its 50-day average) to data/swing_watch.json. During market hours the bot checks live quotes every sw_early_every
         minutes and alerts + paper-buys when price crosses the pivot (20-day high) with volume on pace for >= 1.5x the
         50-day average, opening no more than 3% above the pivot. Test 2019-2026: early entry +2.6%/trade vs +1.8% at the close.
NEWS   : (sw_news, on) Google News + NSE filings of the last 7 days for the EARLY WATCH list and today's breakouts,
         scored positive/negative by keywords, upcoming results/board meetings flagged (swing_news.py). Shown in the
         report and in each early alert. sw_news_veto (off): skip the paper buy when news is NEGATIVE. Not backtested.
DEALS  : (sw_deals, on) NSE BLOCK deals (bulk too if sw_deal_kinds is "all") of the last 30 days next to every stock in the
         report and alerts, plus a "last block deal" note (up to 365 days back) on each EARLY WATCH stock (swing_deals.py;
         same-day buy+sell round trips ignored). BLOCK DEAL WATCH: every stock with net investor
         buying >= sw_deal_min_cr (Rs 25 cr) in the last 10 days gets the full indicator panel (Daily/Weekly/Monthly trend,
         VCP, RSI, ADX/DI, MACD, StochRSI, volume, price vs deal price); those with Daily trend + RSI > 55 join the EARLY
         WATCH (marked "deal"). Not backtested at scale (a Nov 2025-Nov 2026 sample of 21 big buys hit +10% about half the time).
ENTRY  : sw_entry_style chooses the live early-alert trigger: "option+volume" (default from 09 Dec 2026 after /entrytest: +3.46%/trade,
         PF 2.22), "option" (the NIFTY options entry rules on the stock's 5-min chart: 4 of 6 checks + StochRSI 40-80, then a break
         of the previous 5-min high, above the pivot), "volume" (the earlier tested rule: pivot cross + volume on pace 1.5x)
         or "option+volume" (both: tested best). With an options style the bot checks every 5 min and also takes RETEST entries
         intraday: a breakout of the last 5 sessions that dips to within 1% of its level and triggers the options rule. /entrytest compares them (entry_style.py).
RETEST : (sw_retest_paper, on) second-chance entry: within 5 sessions of a breakout + VCP + Daily, a day that dips to within
         1% of the breakout level and CLOSES back above it -> paper buy at the close, normal stop. 2019-2026: +2.1%/trade,
         46% win vs +1.9% buying the breakout close. Selling just because the price closed back under the level tested WORSE
         (+1.0%), so the bot keeps the 10-day-low stop. /plan SYMBOL shows level, retest zone, SL and exits for any stock.
MARKET : sw_nifty_filter (default on): new paper buys only when NIFTY 50 closes above its 50-day average
         (in the 2019-2026 test this lifted the paper rule from +1.7% to +2.2%/trade and turned 2026 positive).
Universe: today's NIFTY 500 list (setting sw_universe: nifty500 / nifty200); stocks trading less than sw_min_turnover_cr
(default Rs 5 crore a day, 50-day average) are skipped. Survivorship bias in the backtest: compare with the baseline row.
"""
import collections
import csv
import datetime as dt
import io
import json
import math
import os
import statistics as st
import sys
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from backtest import load_cfg  # noqa: E402
from kite_io import Kite  # noqa: E402

DATA = os.path.join(HERE, "data")
CACHE = os.path.join(DATA, "swing_cache")
LEDGER = os.path.join(DATA, "swing_paper.json")
CLOSED_CSV = os.path.join(DATA, "swing_paper_trades.csv")
LOCK = os.path.join(DATA, "swing.lock")
WATCH = os.path.join(DATA, "swing_watch.json")
# share of a normal day's volume traded by this time (NSE, roughly U-shaped day)
VOL_CURVE = [("09:15", 0.0), ("09:30", 0.12), ("10:00", 0.24), ("10:30", 0.33), ("11:00", 0.41), ("12:00", 0.53),
             ("13:00", 0.63), ("14:00", 0.74), ("14:30", 0.81), ("15:00", 0.90), ("15:30", 1.0)]
LIST_URLS = {"nifty500": "https://www.niftyindices.com/IndexConstituent/ind_nifty500list.csv",
             "nifty200": "https://www.niftyindices.com/IndexConstituent/ind_nifty200list.csv"}
COST = 0.25
NAMES = {}  # symbol -> company name (from the index list), used for the news search
TOKENS = {}  # NSE symbol -> instrument token (all NSE stocks, for deal stocks outside the index)
NIFTY_TOKEN = 256265
FALLBACK = ("RELIANCE HDFCBANK ICICIBANK INFY TCS BHARTIARTL ITC LT SBIN AXISBANK KOTAKBANK HINDUNILVR BAJFINANCE M&M "
            "MARUTI SUNPHARMA HCLTECH NTPC TATASTEEL POWERGRID ULTRACEMCO TITAN ONGC ADANIPORTS ASIANPAINT JSWSTEEL "
            "BAJAJFINSV COALINDIA NESTLEIND GRASIM TECHM HINDALCO WIPRO SBILIFE HDFCLIFE CIPLA DRREDDY EICHERMOT TRENT "
            "BEL APOLLOHOSP HEROMOTOCO TATACONSUM SHRIRAMFIN INDUSINDBK BAJAJ-AUTO ETERNAL BHEL GLENMARK AUROPHARMA "
            "INDHOTEL CGPOWER CUMMINSIND BHARATFORG IDFCFIRSTB DMART PIIND TATAPOWER TIINDIA BRITANNIA HAL COFORGE "
            "PERSISTENT").split()


# ---------------- indicators ----------------
def sma(x, n):
    o, s = [None] * len(x), 0.0
    for i, v in enumerate(x):
        s += v
        if i >= n:
            s -= x[i - n]
        if i >= n - 1:
            o[i] = s / n
    return o


def ema(x, n):
    o, k, e = [None] * len(x), 2 / (n + 1), None
    for i, v in enumerate(x):
        e = v if e is None else e + k * (v - e)
        o[i] = e if i >= n - 1 else None
    return o


def rsi(c, n=14):
    o = [None] * len(c)
    if len(c) <= n:
        return o
    ag = sum(max(c[j] - c[j - 1], 0) for j in range(1, n + 1)) / n
    al = sum(max(c[j - 1] - c[j], 0) for j in range(1, n + 1)) / n
    for i in range(n, len(c)):
        if i > n:
            ag = (ag * (n - 1) + max(c[i] - c[i - 1], 0)) / n
            al = (al * (n - 1) + max(c[i - 1] - c[i], 0)) / n
        o[i] = 100 if al == 0 else 100 - 100 / (1 + ag / al)
    return o


def adx(h, l, c, n=14):
    N = len(c)
    pdi, mdi, ad = [None] * N, [None] * N, [None] * N
    if N <= n + 1:
        return ad, pdi, mdi
    tr, pdm, mdm = [0.0] * N, [0.0] * N, [0.0] * N
    for i in range(1, N):
        up, dn = h[i] - h[i - 1], l[i - 1] - l[i]
        pdm[i] = up if up > dn and up > 0 else 0
        mdm[i] = dn if dn > up and dn > 0 else 0
        tr[i] = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
    atr, sp, sm = sum(tr[1:n + 1]), sum(pdm[1:n + 1]), sum(mdm[1:n + 1])
    dxs = []
    for i in range(n, N):
        if i > n:
            atr, sp, sm = atr - atr / n + tr[i], sp - sp / n + pdm[i], sm - sm / n + mdm[i]
        if atr == 0:
            continue
        pdi[i], mdi[i] = 100 * sp / atr, 100 * sm / atr
        dxs.append(0 if pdi[i] + mdi[i] == 0 else 100 * abs(pdi[i] - mdi[i]) / (pdi[i] + mdi[i]))
        if len(dxs) == n:
            ad[i] = sum(dxs) / n
        elif len(dxs) > n and ad[i - 1] is not None:
            ad[i] = (ad[i - 1] * (n - 1) + dxs[-1]) / n
    return ad, pdi, mdi


def _resample(B, key):
    g = collections.OrderedDict()
    for i, b in enumerate(B):
        g.setdefault(key(b["d"]), []).append(i)
    keys, H, L, C = list(g.keys()), [], [], []
    for ix in g.values():
        H.append(max(B[j]["h"] for j in ix))
        L.append(min(B[j]["l"] for j in ix))
        C.append(B[ix[-1]]["c"])
    return keys, H, L, C


def features(B):
    """B: list of dict(d,o,h,l,c,v). Returns per-bar flags and helpers."""
    n = len(B)
    H, L, C, V = [b["h"] for b in B], [b["l"] for b in B], [b["c"] for b in B], [b["v"] for b in B]
    f = dict(s50=sma(C, 50), s150=sma(C, 150), s200=sma(C, 200), e21=ema(C, 21), rsi=rsi(C), v50=sma(V, 50), v10=sma(V, 10))
    wk = lambda d: dt.date.fromisoformat(d).isocalendar()[:2]
    mo = lambda d: d[:7]
    wK, wH, wL, wC = _resample(B, wk)
    mK, _, _, mC = _resample(B, mo)
    w_rsi, (w_adx, w_pdi, w_mdi), w_s30 = rsi(wC), adx(wH, wL, wC), sma(wC, 30)
    m_rsi, m_s10 = rsi(mC), sma(mC, 10)
    wpos, mpos = {k: i for i, k in enumerate(wK)}, {k: i for i, k in enumerate(mK)}
    M, W, D, VC, E, DS = [False] * n, [False] * n, [False] * n, [False] * n, [False] * n, [False] * n
    tv = sma([b["c"] * b["v"] for b in B], 50)  # 50-day average traded value (Rs)
    rng = lambda a, b: (max(H[a:b]) - min(L[a:b])) / max(H[a:b])
    for i, b in enumerate(B):
        j = wpos[wk(b["d"])] - 1
        if j >= 0 and None not in (w_rsi[j], w_adx[j], w_s30[j], w_pdi[j]):
            W[i] = w_rsi[j] > 55 and w_adx[j] > 20 and w_pdi[j] > w_mdi[j] and wC[j] > w_s30[j]
        k = mpos[mo(b["d"])] - 1
        if k >= 0 and None not in (m_rsi[k], m_s10[k]):
            M[i] = m_rsi[k] > 55 and mC[k] > m_s10[k]
        if i < 260:
            continue
        s50, s150, s200 = f["s50"][i], f["s150"][i], f["s200"][i]
        hi52, lo52 = max(H[i - 251:i + 1]), min(L[i - 251:i + 1])
        DS[i] = (None not in (s50, s150, s200, f["s200"][i - 20], f["rsi"][i]) and C[i] > s50 > s150 > s200
                 and s200 > f["s200"][i - 20] and C[i] >= 0.75 * hi52 and C[i] >= 1.3 * lo52 and f["rsi"][i] > 50)
        D[i] = DS[i] if TREND["rule"] == "strict" else (None not in (s200, f["s200"][i - 20]) and C[i] > s200
                                                         and s200 > f["s200"][i - 20])
        VC[i] = (rng(i - 40, i - 20) > rng(i - 20, i - 10) > rng(i - 10, i) and rng(i - 10, i) <= 0.10
                 and f["v10"][i - 1] is not None and f["v10"][i - 1] < f["v50"][i - 1])
        E[i] = f["v50"][i] is not None and C[i] > max(H[i - 20:i]) and V[i] >= 1.5 * f["v50"][i]
    return dict(f=f, M=M, W=W, D=D, DS=DS, V=VC, E=E, rng=rng, tv=tv)


def macd_hist(c):
    e12, e26 = ema(c, 12), ema(c, 26)
    m = [None if a is None or b is None else a - b for a, b in zip(e12, e26)]
    sig, e, k = [None] * len(c), None, 2 / 10
    for i, v in enumerate(m):
        if v is not None:
            e = v if e is None else e + k * (v - e)
            sig[i] = e
    return [None if a is None or b is None else a - b for a, b in zip(m, sig)]


def stoch_rsi(c):
    r = rsi(c)
    st_ = [None] * len(c)
    for i in range(13, len(c)):
        w = r[i - 13:i + 1]
        if None not in w:
            st_[i] = 50 if max(w) == min(w) else 100 * (r[i] - min(w)) / (max(w) - min(w))
    k, d = [None] * len(c), [None] * len(c)
    for i in range(2, len(c)):
        if None not in st_[i - 2:i + 1]:
            k[i] = sum(st_[i - 2:i + 1]) / 3
        if None not in k[i - 2:i + 1]:
            d[i] = sum(k[i - 2:i + 1]) / 3
    return k, d


def panel(B, F, deal=None):
    """Indicator panel on the last bar: list of (name, passed, text) and the score."""
    i = len(B) - 1
    c = [b["c"] for b in B]
    f = F["f"]
    ad, pdi, mdi = adx([b["h"] for b in B], [b["l"] for b in B], c)
    mh = macd_hist(c)
    k, d = stoch_rsi(c)
    v = (f["v10"][i] / f["v50"][i]) if f["v50"][i] else 0
    pivot = max(b["h"] for b in B[i - 19:i + 1])
    chk = [("Daily trend", F["D"][i], trend_txt()),
           ("Weekly", F["W"][i], ""), ("Monthly", F["M"][i], ""),
           ("VCP", early_vcp(B, F, i), ""),
           ("RSI>55", (f["rsi"][i] or 0) > 55, f"RSI {f['rsi'][i] or 0:.0f}"),
           ("ADX>20 +DI>-DI", bool(ad[i] and ad[i] > 20 and pdi[i] > mdi[i]), f"ADX {ad[i] or 0:.0f}, " + ("+DI leads" if (pdi[i] or 0) > (mdi[i] or 0) else "-DI leads")),
           ("MACD up", bool(mh[i] is not None and mh[i - 1] is not None and mh[i] > 0 and mh[i] > mh[i - 1]), ""),
           ("StochRSI up", bool(k[i] is not None and d[i] is not None and k[i] > d[i] and k[i] < 80), f"K {k[i] or 0:.0f}"),
           ("Vol dry-up", v < 1, f"vol10/50 {v:.2f}")]
    if deal and deal.get("buy_px"):
        chk.append(("Above deal price", c[i] >= deal["buy_px"], f"{100*(c[i]/deal['buy_px']-1):+.1f}% vs {deal['buy_px']:.2f}"))
    score = sum(1 for _, ok, _ in chk if ok)
    return chk, score, pivot


TREND = {"rule": "200"}  # "200": price above a rising 200-day avg (default) | "strict": price > 50 > 150 > 200-day avg


def set_trend(cfg):
    TREND["rule"] = "strict" if str(cfg.get("sw_trend_rule", "200")).lower() == "strict" else "200"


def trend_txt():
    return ("price > 50 > 150 > 200-day avg, 200-day rising, near the 52-week high" if TREND["rule"] == "strict"
            else "price above a rising 200-day avg")


def initial_stop(B, i):
    return max(min(b["l"] for b in B[i - 10:i]), B[i]["c"] * 0.92)


def sim_trade(B, f, i):
    entry, stop = B[i]["c"], initial_stop(B, i)
    for j in range(i + 1, min(i + 41, len(B))):
        if B[j]["l"] <= stop:
            return j, min(B[j]["o"], stop), "stop"
        if j - i > 5 and f["e21"][j] is not None and B[j]["c"] < f["e21"][j]:
            return j, B[j]["c"], "below 21-EMA"
    j = min(i + 40, len(B) - 1)
    return (j, B[j]["c"], "40 days") if j - i >= 40 else (None, None, None)


# ---------------- data ----------------
def universe(kite, cfg):
    name = cfg.get("sw_universe", "nifty500")
    try:
        r = requests.get(LIST_URLS.get(name, LIST_URLS["nifty500"]), headers={"User-Agent": "Mozilla/5.0"}, timeout=30)
        r.raise_for_status()
        rows = list(csv.DictReader(io.StringIO(r.text)))
        syms = [x["Symbol"].strip() for x in rows if x.get("Symbol")]
        NAMES.update({x["Symbol"].strip(): (x.get("Company Name") or "").replace(" Ltd.", "").replace(" Limited", "").strip()
                      for x in rows if x.get("Symbol")})
    except Exception as e:
        print(name, "list download failed, using built-in list:", e)
        syms = FALLBACK
    tok = {i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("NSE")}
    TOKENS.update(tok)
    return [(s, int(tok[s])) for s in syms if s in tok]


def daily(kite, sym, token, start):
    """Daily OHLCV from start to today, cached in data/swing_cache (only new days are downloaded)."""
    os.makedirs(CACHE, exist_ok=True)
    path = os.path.join(CACHE, sym.replace("&", "_") + ".json")
    bars = []
    try:
        with open(path) as fh:
            bars = json.load(fh)
    except (OSError, ValueError):
        pass
    today = dt.date.today()
    if not bars or bars[0]["d"] > (start + dt.timedelta(days=10)).isoformat():
        bars, s = [], start
    else:
        s = dt.date.fromisoformat(bars[-1]["d"]) - dt.timedelta(days=5)
        bars = [b for b in bars if b["d"] < s.isoformat()]
    while s <= today:
        e = min(s + dt.timedelta(days=1900), today)
        for b in kite.kc.historical_data(token, s, e, "day"):
            d = b["date"].date() if hasattr(b["date"], "date") else dt.date.fromisoformat(str(b["date"])[:10])
            if d.weekday() < 5:  # skip Muhurat (weekend) sessions
                bars.append(dict(d=d.isoformat(), o=b["open"], h=b["high"], l=b["low"], c=b["close"], v=b["volume"]))
        s = e + dt.timedelta(days=1)
        time.sleep(0.35)
    seen, out = set(), []
    for b in sorted(bars, key=lambda x: x["d"]):
        if b["d"] not in seen:
            seen.add(b["d"])
            out.append(b)
    with open(path, "w") as fh:
        json.dump(out, fh)
    return [b for b in out if b["d"] >= start.isoformat()]


def nifty_ok(kite, years):
    """{date: NIFTY 50 close > its 50-day average} plus today's close and average for the report."""
    start = dt.date.today() - dt.timedelta(days=int(years * 365.25) + 120)
    B = daily(kite, "NIFTY_50_INDEX", NIFTY_TOKEN, start)
    c = [b["c"] for b in B]
    m = sma(c, 50)
    ok = {b["d"]: (m[i] is not None and c[i] > m[i]) for i, b in enumerate(B)}
    return ok, (B[-1]["d"], c[-1], m[-1]) if B else (None, None, None)


def clean(B):
    """False if the price history looks broken: a price under Rs 1, or a one-day jump above 3x or below 1/3
    (data glitch or a split/bonus Kite did not adjust). One such bar once turned Rs 0.15 into a +379,066% 'trade'."""
    for a, b in zip(B, B[1:]):
        if b["c"] < 1 or b["l"] <= 0 or not (1 / 3 < b["o"] / a["c"] < 3 and 1 / 3 < b["c"] / a["c"] < 3):
            return False
    return bool(B) and B[0]["c"] >= 1


def load_all(kite, years, cfg, log=print):
    start = dt.date.today() - dt.timedelta(days=int(years * 365.25) + 30)
    syms = universe(kite, cfg)
    log(f"{len(syms)} stocks, {years} years of daily data...")
    data, bad = {}, []
    for n, (s, t) in enumerate(syms, 1):
        try:
            B = daily(kite, s, t, start)
            if len(B) >= 300 and clean(B):
                data[s] = B
            elif len(B) >= 300:
                bad.append(s)
        except Exception as e:
            print("  skip", s, e)
        if n % 50 == 0:
            log(f"  {n}/{len(syms)}")
    if bad:
        log(f"Skipped {len(bad)} stocks with bad price data: {', '.join(bad[:15])}")
    return data


# ---------------- Telegram ----------------
def tg_send(cfg, text, files=(), module=None):
    """module = deals/news/vcp/breakout/watch/lt -> goes to the module inbox (unread count) instead of ringing."""
    if module and not files:
        try:
            import inbox
            if inbox.on(cfg):
                return inbox.add(cfg, module, text)
        except Exception as e:
            print("inbox failed, sending normally:", e)
    api = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}"
    for chat in cfg.get("telegram_chat_ids", []):
        if not int(chat):
            continue
        try:
            for i in range(0, len(text), 4000):
                requests.post(api + "/sendMessage", data={"chat_id": chat, "text": text[i:i + 4000],
                                                          "disable_web_page_preview": True}, timeout=15)
            for p in files:
                with open(p, "rb") as fh:
                    requests.post(api + "/sendDocument", data={"chat_id": chat}, files={"document": fh}, timeout=60)
        except Exception as e:
            print("Telegram send failed:", e)


# ---------------- backtest ----------------
VARIANTS = [
    ("0 baseline (every 10th day)", lambda F, i: i % 10 == 0),
    ("1 breakout only", lambda F, i: F["E"][i]),
    ("2 breakout + Daily", lambda F, i: F["E"][i] and F["D"][i]),
    ("3 breakout + D + Weekly", lambda F, i: F["E"][i] and F["D"][i] and F["W"][i]),
    ("4 breakout + D + W + Monthly", lambda F, i: F["E"][i] and F["D"][i] and F["W"][i] and F["M"][i]),
    ("5 breakout + VCP", lambda F, i: F["E"][i] and F["V"][i]),
    ("6 breakout + VCP + Daily  [PAPER RULE, filter off]", lambda F, i: F["E"][i] and F["V"][i] and F["D"][i]),
    ("7 FULL: VCP + D + W + M", lambda F, i: F["E"][i] and F["V"][i] and F["D"][i] and F["W"][i] and F["M"][i]),
    ("0n baseline + NIFTY>50d", lambda F, i: i % 10 == 0 and F["N"][i]),
    ("2n breakout + Daily + NIFTY>50d", lambda F, i: F["E"][i] and F["D"][i] and F["N"][i]),
    ("6n PAPER + NIFTY>50d  [PAPER RULE, filter on]", lambda F, i: F["E"][i] and F["V"][i] and F["D"][i] and F["N"][i]),
    ("7n FULL + NIFTY>50d", lambda F, i: F["E"][i] and F["V"][i] and F["D"][i] and F["W"][i] and F["M"][i] and F["N"][i]),
]


def early_rows(data, feats, slip=0.1):
    """Early entry: setup at yesterday's close (VCP + Daily + RSI>55 + NIFTY>50d); buy when today's high crosses the
    pivot (max(open, pivot) + 0.1% slippage), day volume >= 1.5x 50-day avg, open <= pivot + 3%.
    Note: the full-day volume is used here; live, the bot uses volume on pace (VOL_CURVE)."""
    name, out = "8 EARLY: pivot cross + vol + RSI>55 + NIFTY>50d  [EARLY ALERT RULE]", []
    for s, B in data.items():
        F, i = feats[s], 261
        f = F["f"]
        while i < len(B) - 1:
            p = i - 1
            pivot = max(b["h"] for b in B[i - 20:i])
            ok = (F["D"][p] and F["N"][p] and f["rsi"][p] is not None and f["rsi"][p] > 55 and f["v50"][p]
                  and (F["tv"][p] or 0) >= F.get("liq", 0) and early_vcp(B, F, p)
                  and B[i]["h"] > pivot and B[i]["o"] <= pivot * 1.03 and B[i]["v"] >= 1.5 * f["v50"][p])
            if not ok:
                i += 1
                continue
            entry = max(B[i]["o"], pivot) * (1 + slip / 100)
            stop = max(min(b["l"] for b in B[i - 10:i]), entry * 0.92)
            if B[i]["l"] <= stop and B[i]["c"] < stop:
                j, px, why = i, stop, "stop (same day)"
            else:
                j, px, why = None, None, None
                for k in range(i + 1, min(i + 41, len(B))):
                    if B[k]["l"] <= stop:
                        j, px, why = k, min(B[k]["o"], stop), "stop"
                        break
                    if k - i > 5 and f["e21"][k] is not None and B[k]["c"] < f["e21"][k]:
                        j, px, why = k, B[k]["c"], "below 21-EMA"
                        break
                if j is None:
                    if i + 40 >= len(B):
                        break
                    j, px, why = i + 40, B[i + 40]["c"], "40 days"
            out.append(dict(variant=name, stock=s, entry_date=B[i]["d"], exit_date=B[j]["d"], entry=round(entry, 2),
                            exit=round(px, 2), days=max(j - i, 1), exit_why=why, ret_pct=round(100 * (px / entry - 1) - COST, 2)))
            i = j + 1
    return out


def early_vcp(B, F, i):
    """VCP measured on the 40 days ending at bar i (setup for a breakout on bar i+1)."""
    rng = F["rng"]
    return (i >= 40 and rng(i - 39, i - 19) > rng(i - 19, i - 9) > rng(i - 9, i + 1) and rng(i - 9, i + 1) <= 0.10
            and F["f"]["v10"][i] is not None and F["f"]["v10"][i] < F["f"]["v50"][i])


RETEST_DAYS = 5   # a retest must come within 5 sessions of the breakout
RETEST_BAND = 1.01  # the dip must reach within 1% of the breakout level


def find_retest(B, F, i, need=lambda F, k: F["E"][k] and F["V"][k] and F["D"][k]):
    """Retest BUY on bar i: a breakout k in the last RETEST_DAYS sessions (rule `need`), no close more than 2% under its
    level since, no earlier retest, and today: low within 1% of the level and close back above it. -> (k, level) or None."""
    for k in range(i - 1, max(i - RETEST_DAYS, 260) - 1, -1):
        if not need(F, k):
            continue
        level = max(b["h"] for b in B[k - 20:k])
        between = B[k + 1:i]
        if any(b["c"] < level * 0.98 for b in between) or any(b["l"] <= level * RETEST_BAND and b["c"] > level for b in between):
            return None
        if B[i]["l"] <= level * RETEST_BAND and B[i]["c"] > level:
            return k, level
        return None
    return None


def retest_rows(data, feats):
    """Backtest of the retest entry (tested Dec 2026: paper-rule stocks +2.1%/trade vs +1.9% buying the breakout close)."""
    name, out = "9 RETEST: dip to breakout level + close above (within 5 days) + NIFTY>50d", []
    for s, B in data.items():
        F, i = feats[s], 262
        need = lambda F, k: F["E"][k] and F["V"][k] and F["D"][k] and F["N"][k]
        while i < len(B) - 1:
            r = find_retest(B, F, i, need)
            if not r:
                i += 1
                continue
            entry, stop = B[i]["c"], max(initial_stop(B, i), B[i]["c"] * 0.92)
            j, px, why = None, None, None
            for k in range(i + 1, min(i + 41, len(B))):
                if B[k]["l"] <= stop:
                    j, px, why = k, min(B[k]["o"], stop), "stop"
                    break
                if k - i > 5 and F["f"]["e21"][k] is not None and B[k]["c"] < F["f"]["e21"][k]:
                    j, px, why = k, B[k]["c"], "below 21-EMA"
                    break
            if j is None:
                if i + 40 >= len(B):
                    break
                j, px, why = i + 40, B[i + 40]["c"], "40 days"
            out.append(dict(variant=name, stock=s, entry_date=B[i]["d"], exit_date=B[j]["d"], entry=round(entry, 2),
                            exit=round(px, 2), days=max(j - i, 1), exit_why=why, ret_pct=round(100 * (px / entry - 1) - COST, 2)))
            i = j + 1
    return out


def trade_plan(sym, B, F, live=None):
    """Breakout level, buy zones, stop-loss and exits for one stock (tested swing rules). live = last traded price."""
    i = len(B) - 1
    H = [b["h"] for b in B]
    px = live or B[i]["c"]
    f = F["f"]
    k = next((k for k in range(i, max(i - RETEST_DAYS, 260) - 1, -1) if F["E"][k]), None)
    hi52 = max(H[i - 249:i + 1])
    lines = [f"\U0001f3af PLAN {sym} {px:.2f}" + (" (live)" if live else f" (close {B[i]['d']})")
             + f" | RSI {f['rsi'][i] or 0:.0f} | trend {'OK' if F['D'][i] else 'NOT OK'} ({trend_txt()})" + (" | strong trend" if F["DS"][i] else "")
             + (" | VCP" if early_vcp(B, F, i) else "")]
    if k is None:
        level = max(H[i - 19:i + 1])
        stop = max(min(b["l"] for b in B[i - 9:i + 1]), level * 0.92)
        lines += [f"Status: BEFORE BREAKOUT. Breakout level {level:.2f} ({100*(level/px-1):+.1f}% away) = 20-day high",
                  f"BUY: above {level:.2f} when the options rule triggers on the 5-min chart (4/6 checks + StochRSI 40-80, "
                  "then a break of a 5-min high); see the line below",
                  f"SL: {stop:.2f} ({100*(1-stop/level):.1f}% below the level) = 10-day low, never more than 8%"]
    else:
        level = max(H[k - 20:k])
        bo_stop = initial_stop(B, k)
        after = B[k + 1:i + 1]
        failed = any(b["c"] < level * 0.98 for b in after)
        retest_today = k < i and B[i]["l"] <= level * RETEST_BAND and B[i]["c"] > level and not live
        left = RETEST_DAYS - (i - k)
        lines.append(f"Status: BROKE OUT on {B[k]['d']} above {level:.2f} (close {B[k]['c']:.2f}, {B[k]['v']/(f['v50'][k] or 1):.1f}x volume)")
        if failed:
            lines.append(f"Closed more than 2% under {level:.2f} since: no retest buy. If you hold, keep the stop below - "
                         "selling just because it slipped under the level tested WORSE (+1.0% vs +1.9%/trade)")
        elif retest_today:
            lines.append(f"✅ RETEST BUY today: dipped to {B[i]['l']:.2f}, closed back above {level:.2f} (tested +2.1%/trade, 46% win)")
        elif left > 0:
            lines.append(f"RETEST BUY zone {level:.2f}-{level*RETEST_BAND:.2f}: buy only if a day CLOSES back above {level:.2f} "
                         f"(next {left} session{'s' if left > 1 else ''}). Don't chase in between "
                         f"(now {100*(px/level-1):+.1f}% above the level)")
        else:
            lines.append("Retest window (5 days) is over: wait for a new base and breakout")
        r_stop = max(min(b["l"] for b in B[i - 9:i + 1]), px * 0.92)
        lines.append(f"SL: {bo_stop:.2f} if bought on the breakout ({100*(1-bo_stop/B[k]['c']):.1f}%), "
                     f"{r_stop:.2f} if bought now/on the retest ({100*(1-r_stop/px):.1f}%) = 10-day low, max 8%")
    lines.append(f"Resistance: 52-week high {hi52:.2f} ({100*(hi52/px-1):+.1f}%)" + (" - at NEW highs" if px >= hi52 else "")
                 + "; partial profit there is your choice (not tested)")
    lines.append(f"EXIT: SL hit / after day 5 a close below the 21-day EMA ({f['e21'][i] or 0:.2f} now) / 40 trading days")
    if not F["D"][i]:
        lines.append(f"⚠️ Daily trend not OK: the tested rules only buy stocks with {trend_txt()}")
    return "\n".join(lines)


def after_date(B, i):
    """What happened after bar i: price after 5/10/20 sessions, highest and lowest, and the result of the tested rules."""
    c0 = B[i]["c"]
    rest = B[i + 1:]
    if not rest:
        return ""
    pct = lambda x: f"{100 * (x / c0 - 1):+.1f}%"
    parts = [f"after {n} days {pct(B[i + n]['c'])}" for n in (5, 10, 20) if i + n < len(B)]
    hi = max(rest[:40], key=lambda b: b["h"])
    lo = min(rest[:40], key=lambda b: b["l"])
    F = features(B)
    j, px, why = None, None, None
    stop = initial_stop(B, i)
    for jj in range(i + 1, min(i + 41, len(B))):
        if B[jj]["l"] <= stop:
            j, px, why = jj, min(B[jj]["o"], stop), "stop-loss"
            break
        e = F["f"]["e21"][jj]
        if jj - i > 5 and e is not None and B[jj]["c"] < e:
            j, px, why = jj, B[jj]["c"], "close below 21-day avg"
            break
    if j is None and i + 40 < len(B):
        j, px, why = i + 40, B[i + 40]["c"], "40 days"
    rule = (f"bought at that close and sold by the rules: {pct(px)} on {B[j]['d']} ({why}, {j - i} days)" if j else
            f"bought at that close: still open by the rules, now {pct(B[-1]['c'])} (stop {stop:.2f})")
    return ("\U0001f50e WHAT HAPPENED NEXT: " + (", ".join(parts) + " | " if parts else "") + f"latest {B[-1]['c']:.2f} ({pct(B[-1]['c'])}) on {B[-1]['d']}\n"
            f"   highest {hi['h']:.2f} ({pct(hi['h'])}) on {hi['d']}, lowest {lo['l']:.2f} ({pct(lo['l'])}) on {lo['d']} (next 40 days)\n"
            f"   {rule}")


def company_lines(kite, sym, token=None, B=None, F=None, short=False):
    """Fundamentals (Yahoo, info only) + recent price pattern. Never raises."""
    out = []
    try:
        import fund
        out += fund.fund_lines(sym, short)
    except Exception as e:
        out.append(f"\U0001f3e2 Fundamentals: failed ({type(e).__name__})")
    try:
        import sectors
        sl = sectors.sector_line(kite, sym)
        if sl:
            out.append(sl)
    except Exception as e:
        print("sector line:", e)
    try:
        import fund
        if B is None:
            tok = token or int(TOKENS.get(sym, 0))
            B = daily(kite, sym, int(tok), dt.date.today() - dt.timedelta(days=500))
            if B and B[-1]["d"] == dt.date.today().isoformat():
                B = B[:-1]
            F = features(B)
        NB = daily(kite, "NIFTY_50_INDEX", NIFTY_TOKEN, dt.date.today() - dt.timedelta(days=200))
        out += fund.pattern_lines(B, F, [b["c"] for b in NB], short)
    except Exception as e:
        out.append(f"\U0001f4c8 Pattern: failed ({type(e).__name__})")
    return out


def young_plan(cfg, kite, sym, B, live, asof=None):
    """Info card for stocks with under 300 days of history (new listings): the tested rules need 300+ days."""
    i = len(B) - 1
    px = live or B[i]["c"]
    c = [b["c"] for b in B]
    rs = lambda x: f"\u20b9{x:,.2f}"
    pct = lambda a, b: f"{100 * (a / b - 1):+.1f}%"
    hi = max(B, key=lambda b: b["h"])
    lo = min(B, key=lambda b: b["l"])
    L = [f"\U0001f4cc {sym}  {rs(px)}" + ("" if live else f" (close on {B[i]['d']})"),
         f"\U0001f195 NEW LISTING: {len(B)} trading days of history (first day {B[0]['d']})",
         "\u26a0\ufe0f The tested swing rules need 300+ days (200-day avg). This is INFO ONLY - not a tested buy signal."]
    L.append(f"Since listing: first close {rs(B[0]['c'])} ({pct(px, B[0]['c'])} now) | high {rs(hi['h'])} on {hi['d']} "
             f"({pct(px, hi['h'])}) | low {rs(lo['l'])} on {lo['d']}")
    avg = lambda n: sum(c[-n:]) / n if len(c) >= n else None
    a20, a50, a100 = avg(20), avg(50), avg(100)
    tr = []
    for n, a in (("20", a20), ("50", a50), ("100", a100)):
        if a:
            tr.append(("\u2705" if px > a else "\u274c") + f"above {n}-day avg {a:,.0f}")
    if a50 and len(c) >= 70:
        a50_old = sum(c[-70:-20]) / 50
        tr.append(("\u2705" if a50 > a50_old else "\u274c") + "50-day avg rising")
    if tr:
        L.append("Trend: " + "  ".join(tr))
    if len(B) >= 21:
        lvl20 = max(b["h"] for b in B[-21:-1])
        v20 = sum(b["v"] for b in B[-21:-1]) / 20 or 1
        L.append(f"Breakout level (20-day high) {rs(lvl20)}: price {pct(px, lvl20)} | last day volume {B[i]['v'] / v20:.1f}x the 20-day avg")
        ath = max(b["h"] for b in B[:-1])
        if px > ath:
            L.append(f"\U0001f680 Above its highest price since listing ({rs(ath)}) - an 'IPO base breakout' (info only, untested here)")
        elif lvl20 >= ath * 0.98:
            L.append(f"\U0001f440 Near its highest price since listing {rs(ath)} ({pct(px, ath)}) - watch for a close above it on strong volume")
        stop = max(min(b["l"] for b in B[-10:]), px * 0.92)
        L.append(f"\U0001f6d1 If you buy anyway: stop-loss {rs(stop)} ({pct(stop, px)}) = 10-day low, max 8% | keep the size small")
    else:
        L.append("Under 20 days of trading: too early for levels - only the company check below.")
    return "\n".join(L)


def plan_cmd(cfg, kite, syms, full=False, asof=None):
    set_trend(cfg)
    if not TOKENS:
        TOKENS.update({x["tradingsymbol"]: x["instrument_token"] for x in kite.kc.instruments("NSE")})
    start = min(dt.date.today(), asof or dt.date.today()) - dt.timedelta(days=int(2.5 * 365.25) + 30)
    out = []
    try:
        q = kite.kc.ltp(["NSE:" + s for s in syms if s in TOKENS])
    except Exception:
        q = {}
    for s in syms:
        if s not in TOKENS:
            out.append(f"{s}: not an NSE symbol")
            continue
        try:
            B = daily(kite, s, int(TOKENS[s]), start)
            live = (q.get("NSE:" + s) or {}).get("last_price")
            later = ""
            if asof:
                n = len([b for b in B if b["d"] <= asof.isoformat()])
                if n < 1:
                    out.append(f"{s}: not listed yet on {asof}")
                    continue
                try:
                    later = after_date(B, n - 1) if n >= 15 else ""
                except Exception:
                    later = ""
                B, live = B[:n], None
            if len(B) < 300:
                if live and B and B[-1]["d"] == dt.date.today().isoformat():
                    B = B[:-1] or B
                text = young_plan(cfg, kite, s, B, live, asof)
                if cfg.get("sw_company", True):
                    F = features(B) if len(B) >= 60 else None
                    comp = company_lines(kite, s, B=B, F=F, short=not full) if F else []
                    if not F:
                        try:
                            import fund
                            comp = fund.fund_lines(s, not full)
                        except Exception:
                            comp = []
                    text += ("\n" + "\n".join(comp)) if comp else ""
                out.append(text + ("\n" + later if later else ""))
                continue
            if live and B[-1]["d"] == dt.date.today().isoformat():
                B = B[:-1]  # today's unfinished bar: plan from yesterday's close + live price
            F = features(B)
            text = trade_plan(s, B, F, live)
            try:
                import entry_card
                tp = text.split("\n")
                keep = [ln for ln in tp[1:] if ln.startswith(("SL:", "EXIT:", "\u26a0"))]
                text = "\n".join([tp[0], entry_card.card(kite, s, int(TOKENS[s]), B, F, live, cfg, asof)] + keep)
                comp = company_lines(kite, s, B=B, F=F, short=not full) if cfg.get("sw_company", True) else []
                if not full:
                    text = entry_card.simple(s)
                if comp:
                    text += "\n" + "\n".join(comp)
                if later:
                    text += "\n" + later
            except Exception as e:
                text += f"\nScorecard failed ({type(e).__name__}: {e})"
            if cfg.get("sw_deals", True):
                try:
                    import swing_deals
                    text += "\n\U0001f4bc " + (swing_deals.last_deal(swing_deals.load_recent(365), s) or "No block deal in 365 days")
                except Exception:
                    pass
            out.append(text)
        except Exception as e:
            out.append(f"{s}: plan failed ({e})")
    return "\n\n".join(out) + ("\n\nTested swing rules (2019-2026). Research only - the bot never places orders." if full
                                else "\n\nResearch only - the bot never places orders.")


def run_test(cfg, kite, years=8):
    set_trend(cfg)
    data = load_all(kite, years, cfg)
    nok, _ = nifty_ok(kite, years)
    feats = {s: features(B) for s, B in data.items()}
    liq = cfg.get("sw_min_turnover_cr", 5) * 1e7
    for s, B in data.items():
        F = feats[s]
        F["N"] = [nok.get(b["d"], False) for b in B]
        F["E"] = [e and (t or 0) >= liq for e, t in zip(F["E"], F["tv"])]  # skip illiquid breakouts
        F["liq"] = liq
    rows = []
    for name, cond in VARIANTS:
        for s, B in data.items():
            F, i = feats[s], 260
            while i < len(B) - 1:
                if cond(F, i):
                    j, px, why = sim_trade(B, F["f"], i)
                    if j is None:
                        break
                    rows.append(dict(variant=name, stock=s, entry_date=B[i]["d"], exit_date=B[j]["d"], entry=B[i]["c"],
                                     exit=round(px, 2), days=j - i, exit_why=why, ret_pct=round(100 * (px / B[i]["c"] - 1) - COST, 2)))
                    i = j + 1
                else:
                    i += 1
    rows += early_rows(data, feats) + retest_rows(data, feats)
    lines, by_year = [], []
    for name in [v for v, _ in VARIANTS] + sorted({x["variant"] for x in rows if x["variant"][:2] in ("8 ", "9 ")}):
        r = [x["ret_pct"] for x in rows if x["variant"] == name]
        if not r:
            continue
        w, l = [x for x in r if x > 0], [x for x in r if x <= 0]
        days = st.mean(x["days"] for x in rows if x["variant"] == name)
        pf = sum(w) / -sum(l) if l and sum(l) else float("nan")
        lines.append(f"{name}: {len(r)} tr, win {100*len(w)/len(r):.0f}%, avg {st.mean(r):+.2f}%, PF {pf:.2f}, "
                     f"{days:.0f} days, {st.mean(r)/days:+.3f}%/day")
        yrs = collections.defaultdict(list)
        for x in rows:
            if x["variant"] == name:
                yrs[x["entry_date"][:4]].append(x["ret_pct"])
        by_year.append(dict(variant=name, **{y: round(st.mean(v), 2) for y, v in sorted(yrs.items())}))
    out = os.path.join(DATA, "stock_swing_test.xlsx")
    try:
        import pandas as pd
        with pd.ExcelWriter(out) as xw:
            pd.DataFrame(by_year).to_excel(xw, sheet_name="By year", index=False)
            pd.DataFrame(rows).to_excel(xw, sheet_name="All trades", index=False)
        files = [out]
    except Exception as e:
        print("Excel not written:", e)
        files = []
    paper = next((x for x in by_year if "EARLY ALERT" in x["variant"]), {"variant": ""})
    text = (f"Stock swing test: {cfg.get('sw_universe', 'nifty500').upper()} (today's list), {years} years, {len(data)} stocks, breakouts only if 50-day avg traded value >= Rs {cfg.get('sw_min_turnover_cr', 5)} cr\n"
            "Entry: close > 20-day high on 1.5x volume. Exit: 10-day-low stop (max 8%), close < 21-EMA after day 5, "
            "40 days. 0.25% charges.\n\n" + "\n".join(lines)
            + "\n\nEarly alert rule by year (avg %/trade): " + ", ".join(f"{k} {v:+.2f}" for k, v in paper.items() if k != "variant")
            + "\n\nCompare each row with row 0 (%/day held); 'n' rows only trade when NIFTY 50 > its 50-day average. Survivorship bias: stocks that left the index are missing.")
    return text, files


# ---------------- evening scan + paper ledger ----------------
def load_ledger():
    try:
        with open(LEDGER) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"open": [], "last_date": None}


def save_ledger(L):
    with open(LEDGER, "w") as fh:
        json.dump(L, fh, indent=1)


BOOKS = (("trail", "2% TRAIL book"), ("run", "LET WINNERS RUN book"))
REPORT_BOOKS = BOOKS + (("big", "\U0001f680 BIG MOVE book"),)  # big: only BIG MOVE entries; stop -10%, sell after 80 trading days
BIG_STOP, BIG_DAYS = 10.0, 80


def open_big(cfg, L, stock, day, entry):
    """Paper-buy a BIG MOVE entry in its own book: stop -10%, hold up to 80 trading days (tested best on NIFTY 500)."""
    if not cfg.get("sw_paper_on", True):
        return "Paper buy off (/swingpaper on to restart)"
    mx = int(cfg.get("sw_max_positions", 8) or 0)
    mine = [q for q in L["open"] if q.get("book") == "big"]
    if any(q["stock"] == stock for q in mine):
        return ""
    if mx and len(mine) >= mx:
        return f"BIG MOVE paper buy {stock} skipped: book full ({mx})"
    cap, risk = cfg.get("capital", 100000), cfg.get("sw_risk_pct", 1.0)
    stop = round(entry * (1 - BIG_STOP / 100), 2)
    qty = max(1, min(int(cap * risk / 100 / (entry - stop)), int(cap * 0.25 / entry)))
    L["open"].append(dict(stock=stock, entry_date=day, entry=entry, stop=stop, qty=qty, checked=0, how="big move", book="big"))
    return f"BIG MOVE PAPER BUY {qty} {stock} @ {entry:.2f} = Rs {qty * entry:,.0f} (stop {stop:.2f}, sell after {BIG_DAYS} days)"


def open_paper(cfg, L, stock, day, entry, stop, how):
    """Open the same paper trade in both books (trail / run), each with its own capital and max open positions.
    Returns a text like 'PAPER BUY 34 @ 408.90 (trail + run books, risk Rs 980)' or why it was skipped."""
    if not cfg.get("sw_paper_on", True):  # master switch: alerts still come, no new paper buys (open ones still managed)
        return "Paper buy off (/swingpaper on to restart)"
    cap, risk = cfg.get("capital", 100000), cfg.get("sw_risk_pct", 1.0)
    mx = int(cfg.get("sw_max_positions", 8) or 0)
    qty = max(1, min(int(cap * risk / 100 / max(entry - stop, 0.01)), int(cap * 0.25 / entry)))
    done, full = [], []
    for book, _ in BOOKS:
        mine = [q for q in L["open"] if q.get("book", "trail") == book]
        if any(q["stock"] == stock for q in mine):
            continue
        if mx and len(mine) >= mx:
            full.append(book)
            continue
        L["open"].append(dict(stock=stock, entry_date=day, entry=entry, stop=round(stop, 2), qty=qty, checked=0, how=how, book=book))
        done.append(book)
    if not done:
        return f"PAPER BUY SKIPPED: {' + '.join(full) or 'both'} book full ({mx} open positions, setting sw_max_positions)"
    return (f"PAPER BUY {qty} @ {entry:.2f} = Rs {qty*entry:,.0f} ({' + '.join(done)} book{'s' if len(done) > 1 else ''}, "
            f"risk Rs {qty*(entry-stop):,.0f})" + (f"; {' + '.join(full)} book full" if full else ""))


def update_paper(cfg, data, feats, L, day, market_ok=True, market_retest=True):
    """Manage open paper positions with the same exits as the backtest, then open today's breakouts."""
    msgs, closed = [], []
    for p in list(L["open"]):
        B = data.get(p["stock"])
        if not B:
            continue
        F = feats[p["stock"]]["f"]
        idx = {b["d"]: k for k, b in enumerate(B)}
        i = idx.get(p["entry_date"])
        if i is None:
            continue
        trail = float(cfg.get("sw_trail_pct", 2) or 0)
        for j in range(i + p.get("checked", 0) + 1, len(B)):
            b, why, px = B[j], None, None
            if b["l"] <= p["stop"]:
                why, px = ("trailing stop" if p.get("trail_on") else "stop"), min(b["o"], p["stop"])
            elif p.get("book") != "big" and j - i > 5 and F["e21"][j] is not None and b["c"] < F["e21"][j]:
                why, px = "close below 21-EMA", b["c"]
            elif j - i >= (BIG_DAYS if p.get("book") == "big" else 40):
                why, px = f"{BIG_DAYS if p.get('book') == 'big' else 40} days", b["c"]
            p["checked"] = j - i
            if not why and trail > 0 and p.get("book", "trail") == "trail":  # trailing stop: starts once a close is +trail% above entry, follows the highest close
                p["peak"] = max(p.get("peak", p["entry"]), b["c"])
                if p["peak"] >= p["entry"] * (1 + trail / 100):
                    new_stop = round(p["peak"] * (1 - trail / 100), 2)
                    if new_stop > p["stop"]:
                        p["stop"], p["trail_on"] = new_stop, True
            if why:
                ret = 100 * (px / p["entry"] - 1) - COST
                pnl = p["qty"] * (px - p["entry"]) - p["qty"] * p["entry"] * COST / 100
                closed.append(dict(p, exit_date=b["d"], exit=round(px, 2), exit_why=why, ret_pct=round(ret, 2), pnl=round(pnl)))
                msgs.append(f"PAPER SELL {p['qty']} {p['stock']} @ {px:.2f} ({why}) {ret:+.2f}%, Rs {pnl:+,.0f} "
                            f"[{p.get('book', 'trail')} book]")
                L["open"].remove(p)
                break
    if closed:
        new = not os.path.exists(CLOSED_CSV)
        with open(CLOSED_CSV, "a", newline="") as fh:
            w = csv.DictWriter(fh, ["stock", "entry_date", "entry", "stop", "qty", "exit_date", "exit", "exit_why", "ret_pct", "pnl", "how", "book"],
                               extrasaction="ignore")
            if new:
                w.writeheader()
            w.writerows(closed)
    held = {p["stock"] for p in L["open"]}
    cap, risk = cfg.get("capital", 100000), cfg.get("sw_risk_pct", 1.0)
    for s, B in data.items():
        F, i = feats[s], len(B) - 1
        if not market_ok or B[i]["d"] != day or s in held or not (F["E"][i] and F["V"][i] and F["D"][i]):
            continue
        entry, stop = B[i]["c"], initial_stop(B, i)
        msgs.append(f"{s} breakout + VCP + Daily @ {entry:.2f}, stop {stop:.2f} ({100*(1-stop/entry):.1f}%): "
                    + open_paper(cfg, L, s, day, entry, stop, "breakout"))
        held.add(s)
    if market_retest and cfg.get("sw_retest_paper", True):
        for s, B in data.items():
            F, i = feats[s], len(B) - 1
            if B[i]["d"] != day or s in held or i < 262:
                continue
            r = find_retest(B, F, i)
            if not r:
                continue
            entry, stop = B[i]["c"], max(initial_stop(B, i), B[i]["c"] * 0.92)
            held.add(s)
            msgs.append(f"{s} RETEST of the {B[r[0]]['d']} breakout above {r[1]:.2f} @ {entry:.2f}, stop {stop:.2f} "
                        f"({100*(1-stop/entry):.1f}%): " + open_paper(cfg, L, s, day, entry, stop, "retest"))
    return msgs


LAST_TRAP = ""


def trap_rows(data, feats, day, look=10):
    """FAILED BREAKDOWN (bear trap): a close below the 20-day low (support) in the last `look` sessions, every close
    since then still below it, and TODAY the first close back above it. Watchlist only - NOT backtested."""
    out = []
    for s, B in data.items():
        F, i = feats[s], len(B) - 1
        if B[i]["d"] != day or i < 80:
            continue
        C, L = [b["c"] for b in B], [b["l"] for b in B]
        for j in range(i - 1, i - look - 1, -1):
            lvl = min(L[j - 20:j])
            if not C[j] < lvl or C[j - 1] < min(L[j - 21:j - 1]):   # j must be the FIRST close under support
                continue
            if C[i] > lvl and all(C[k] <= lvl for k in range(j, i)):
                low = min(L[j:i + 1])
                v50 = F["f"]["v50"][i] or 0
                out.append(dict(sym=s, close=round(C[i], 2), level=round(lvl, 2), low=round(low, 2), days=i - j,
                                dip=round(100 * (low / lvl - 1), 1), stop=round(low * 0.995, 2),
                                vol=round(B[i]["v"] / v50, 1) if v50 else None, rsi=round(F["f"]["rsi"][i] or 0),
                                trend=bool(F["D"][i]), up=round(100 * (C[i] / lvl - 1), 1),
                                kind="fake" if i - j <= 3 else "failed"))
            break
    out.sort(key=lambda r: (not r["trend"], -(r["vol"] or 0)))
    return out


def fbo_rows(data, feats, day, look=10):
    """FAILED BREAKOUT: a close above the 20-day high (resistance) in the last `look` sessions, every close since
    then still above it, and TODAY the first close back below it. A warning list (avoid / review if holding)."""
    out = []
    for s, B in data.items():
        F, i = feats[s], len(B) - 1
        if B[i]["d"] != day or i < 80:
            continue
        C, H = [b["c"] for b in B], [b["h"] for b in B]
        for j in range(i - 1, i - look - 1, -1):
            lvl = max(H[j - 20:j])
            if not C[j] > lvl or C[j - 1] > max(H[j - 21:j - 1]):   # j must be the FIRST close over resistance
                continue
            if C[i] < lvl and all(C[k] >= lvl for k in range(j, i)):
                top = max(H[j:i + 1])
                v50 = F["f"]["v50"][i] or 0
                out.append(dict(sym=s, close=round(C[i], 2), level=round(lvl, 2), top=round(top, 2), days=i - j,
                                peak=round(100 * (top / lvl - 1), 1), vol=round(B[i]["v"] / v50, 1) if v50 else None,
                                rsi=round(F["f"]["rsi"][i] or 0), trend=bool(F["D"][i]), down=round(100 * (C[i] / lvl - 1), 1),
                                kind="fake" if i - j <= 3 else "failed"))
            break
    out.sort(key=lambda r: -(r["vol"] or 0))
    return out


def trap_text(rows, day, fbo=()):
    head = (f"\U0001faa4 FAILED BREAKDOWNS {day} ({len(rows)})\nBroke below 20-day support, today closed back above it. "
            "Watchlist only - not tested; check the chart before any buy.\n\u2717 fake = back within 3 days, \u2717 failed = held 3+ days, then back")
    tail = ""
    if fbo:
        tail = ("\n\n\U0001f53b FAILED BREAKOUTS (%d) - broke above 20-day high, today closed back below it. Avoid new buys; "
                "review if you hold it.\n" % len(fbo)) + "\n".join(
            f"\U0001f53b {r['sym']} \u2717 {r.get('kind', 'failed')} {r['close']:,.2f} \u00b7 resistance {r['level']:,.2f} (went to {r['peak']:+.1f}%, {r['days']}d)"
            + (f" \u00b7 vol {r['vol']}x" if r['vol'] else "") for r in fbo[:30])
    if not rows:
        return head + "\n\nnone today" + tail
    OK, WARN = "\u2705", "\u26a0\ufe0f"   # no backslashes inside f-string braces (older Python)
    ln = [f"{OK if r['trend'] else WARN} {r['sym']} \u2717 {r.get('kind', 'failed')} {r['close']:,.2f} \u00b7 support {r['level']:,.2f} "
          f"(dipped {r['dip']:+.1f}%, {r['days']}d) \u00b7 SL {r['stop']:,.2f}" + (f" \u00b7 vol {r['vol']}x" if r['vol'] else "")
          for r in rows[:30]]
    return head + "\n\u2705 uptrend  \u26a0\ufe0f downtrend (riskier)\n\n" + "\n".join(ln) + tail


def run_scan(cfg, kite):
    set_trend(cfg)
    data = load_all(kite, 2.5, cfg)
    feats = {s: features(B) for s, B in data.items()}
    liq = cfg.get("sw_min_turnover_cr", 5) * 1e7
    data = {s: B for s, B in data.items() if (feats[s]["tv"][-1] or 0) >= liq}
    day = max(B[-1]["d"] for B in data.values())
    use_filter = cfg.get("sw_nifty_filter", True)
    try:
        nok, (nd, nc, nm) = nifty_ok(kite, 1)
        market_ok = nok.get(day, False) if use_filter else True
        _nb = daily(kite, "NIFTY_50_INDEX", NIFTY_TOKEN, dt.date.today() - dt.timedelta(days=120))
        _c = [b["c"] for b in _nb]
        _n20 = sum(_c[-20:]) / 20
        mline = (f"INDEX: NIFTY 50 {nc:,.0f} | {'above' if nc > _n20 else 'below'} 20-day avg {_n20:,.0f} | "
                 f"5 days {100*(_c[-1]/_c[-6]-1):+.1f}%\n"
                 f"NIFTY 50 {nc:,.0f} vs 50-day avg {nm:,.0f}: "
                 + ("ABOVE -> new paper buys allowed" if nc > nm else "BELOW -> new paper buys paused")
                 + ("" if use_filter else " (market filter OFF in settings)"))
    except Exception as e:
        market_ok, mline = True, f"NIFTY check failed ({e}); market filter skipped"
    watch, breakouts, retests = [], [], []
    app = dict(day=str(day), market=mline, breakouts=[], vcp=[])   # structured copy for the Modules app page
    for s, B in data.items():
        F, i = feats[s], len(B) - 1
        if B[i]["d"] != day:
            continue
        if F["E"][i] and F["D"][i]:
            lvl, stp = max(b["h"] for b in B[i - 20:i]), initial_stop(B, i)
            gr = "A" if B[i]["v"] >= 2 * (F["f"]["v50"][i] or 1) else "B"
            app["breakouts"].append(dict(sym=s, close=round(B[i]["c"], 2), level=round(lvl, 2), stop=round(stp, 2), grade=gr,
                                         vol=round(B[i]["v"] / (F["f"]["v50"][i] or 1), 1), vcp=bool(F["V"][i]),
                                         w=bool(F["W"][i]), m=bool(F["M"][i])))
            breakouts.append((s, f"[{gr}] {s} {B[i]['c']:.2f} broke {lvl:.2f} | retest zone {lvl:.2f}-{lvl*RETEST_BAND:.2f} | SL {stp:.2f}"
                              + (" VCP" if F["V"][i] else "") + (" W" if F["W"][i] else "") + (" M" if F["M"][i] else "")))
        rt = find_retest(B, F, i) if i >= 262 else None
        if rt:
            retests.append(f"{s} {B[i]['c']:.2f}: dipped to {B[i]['l']:.2f}, closed back above the {B[rt[0]]['d']} breakout level "
                           f"{rt[1]:.2f}; SL {max(initial_stop(B, i), B[i]['c'] * 0.92):.2f}")
        if F["M"][i] and F["W"][i] and F["D"][i]:
            rng = F["rng"]
            vcp = rng(i - 39, i - 19) > rng(i - 19, i - 9) > rng(i - 9, i + 1) and rng(i - 9, i + 1) <= 0.10
            pivot = max(b["h"] for b in B[i - 19:i + 1])
            stop = max(min(b["l"] for b in B[i - 9:i + 1]), pivot * 0.92)
            v = F["f"]["v10"][i] / F["f"]["v50"][i]
            if vcp:
                app["vcp"].append(dict(sym=s, close=round(B[i]["c"], 2), pivot=round(pivot, 2), stop=round(stop, 2),
                                       r=[round(100 * rng(i - 39, i - 19), 1), round(100 * rng(i - 19, i - 9), 1), round(100 * rng(i - 9, i + 1), 1)],
                                       vol=round(v, 2), gap=round(100 * (pivot / B[i]["c"] - 1), 1)))
            watch.append((not vcp, pivot / B[i]["c"] - 1, f"{'VCP ' if vcp else ''}{s}: {B[i]['c']:.2f}, buy above {pivot:.2f} "
                          f"({100*(pivot/B[i]['c']-1):+.1f}%) on 1.5x vol, stop {stop:.2f}, vol 10/50 {v:.2f}"))
    watch.sort()
    early_on = cfg.get("sw_early_alerts", True)
    tomorrow = []
    for s, B in data.items():
        F, i = feats[s], len(B) - 1
        f = F["f"]
        if B[i]["d"] == day and F["D"][i] and f["rsi"][i] and f["rsi"][i] > 55 and early_vcp(B, F, i):
            pivot = max(b["h"] for b in B[i - 19:i + 1])
            stop = max(min(b["l"] for b in B[i - 9:i + 1]), pivot * 0.92)
            tomorrow.append(dict(stock=s, pivot=round(pivot, 2), stop=round(stop, 2), v50=f["v50"][i], close=B[i]["c"],
                                 rsi=round(f["rsi"][i], 1), w=bool(F["W"][i]), m=bool(F["M"][i]), token=int(TOKENS.get(s, 0))))
    tomorrow.sort(key=lambda x: x["pivot"] / x["close"])
    news = {}
    if cfg.get("sw_news", True):
        want = [x["stock"] for x in tomorrow[:25]] + [b[0] for b in breakouts[:15]]
        want = list(dict.fromkeys(want))
        try:
            import swing_news
            news = swing_news.check_many([(w, NAMES.get(w) or w) for w in want])
        except Exception as e:
            print("news check failed:", e)
        for x in tomorrow:
            r = news.get(x["stock"])
            if r:
                x.update(news=swing_news.one_line(r), news_verdict=r["verdict"], news_top=r["top"][:3])
    D10, deal_items, deal_rows = {}, [], []
    if cfg.get("sw_deals", True):
        try:
            import swing_deals
            kinds = ("block", "bulk") if cfg.get("sw_deal_kinds", "block") == "all" else ("block",)
            deal_rows = swing_deals.load_recent(365, kinds)
            D10 = swing_deals.summarize(deal_rows, 10)
        except Exception as e:
            print("deals check failed:", e)
        big = sorted([s for s, d in D10.items() if d["net_cr"] >= cfg.get("sw_deal_min_cr", 25)], key=lambda s: -D10[s]["net_cr"])[:20]
        start = dt.date.today() - dt.timedelta(days=int(2.5 * 365.25) + 30)
        have = {x["stock"] for x in tomorrow}
        for s in big:
            it = dict(stock=s, deal=D10[s])
            deal_items.append(it)
            try:
                if s in data:
                    B, F = data[s], feats[s]
                elif s in TOKENS:
                    B = daily(kite, s, int(TOKENS[s]), start)
                    if len(B) < 300 or not clean(B):
                        it["skip"] = "not enough clean price history (new listing?)"
                        continue
                    F = features(B)
                    if (F["tv"][-1] or 0) < liq:
                        it["skip"] = f"trades under Rs {cfg.get('sw_min_turnover_cr', 5)} cr a day (illiquid)"
                        continue
                else:
                    it["skip"] = "not an NSE equity symbol"
                    continue
                chk, score, pivot = panel(B, F, D10[s])
                i, f = len(B) - 1, F["f"]
                rsi_v = f["rsi"][i] or 0
                stop = max(min(b["l"] for b in B[i - 9:i + 1]), pivot * 0.92)
                gap = 100 * (pivot / B[i]["c"] - 1)
                if not F["D"][i]:
                    verdict = f"AVOID for now: not in an uptrend (needs {trend_txt()})"
                elif rsi_v <= 55:
                    verdict = f"WAIT: trend OK, but RSI {rsi_v:.1f} must rise above 55"
                elif not market_ok:
                    verdict = "READY, but paused: NIFTY below its 50-day avg"
                elif gap <= 5:
                    verdict = f"READY: on EARLY WATCH, alert if it crosses {pivot:.2f} on a volume surge"
                else:
                    verdict = f"ON WATCH: {gap:.1f}% below the buy level {pivot:.2f}"
                if F["D"][i] and rsi_v > 55 and s not in have and B[i]["d"] == day:
                    tomorrow.append(dict(stock=s, pivot=round(pivot, 2), stop=round(stop, 2), v50=f["v50"][i], close=B[i]["c"],
                                         rsi=round(rsi_v, 1), w=bool(F["W"][i]), m=bool(F["M"][i]), src="deal",
                                         token=int(TOKENS.get(s, 0))))
                    have.add(s)
                it.update(close=B[i]["c"], chk=chk, score=score, pivot=pivot, stop=stop, gap=gap, verdict=verdict)
            except Exception as e:
                it["skip"] = f"check failed ({e})"
    # news for every stock in both segments (one fetch per stock)
    if cfg.get("sw_news", True):
        need = [x["stock"] for x in tomorrow[:25]] + [x["stock"] for x in deal_items]
        need = [w for w in dict.fromkeys(need) if w not in news]
        if need:
            try:
                import swing_news
                news.update(swing_news.check_many([(w, NAMES.get(w) or w) for w in need]))
            except Exception as e:
                print("news check failed:", e)
        for x in tomorrow:
            r = news.get(x["stock"])
            if r and "news" not in x:
                x.update(news=__import__("swing_news").one_line(r), news_verdict=r["verdict"], news_top=r["top"][:3])
    # rank: most likely to invest first (simple checklist, not a backtested score)
    for x in tomorrow:
        dist = 100 * (x["pivot"] / x["close"] - 1)
        risk = 100 * (x["pivot"] - x["stop"]) / x["pivot"]
        nv = x.get("news_verdict", "")
        pts, why = 0, []
        if dist <= 1:
            pts += 2; why.append("very close to buy price")
        elif dist <= 2.5:
            pts += 1; why.append("close to buy price")
        if x["w"]:
            pts += 1; why.append("weekly trend up")
        if x["m"]:
            pts += 1; why.append("monthly trend up")
        if 58 <= x["rsi"] <= 70:
            pts += 1; why.append("RSI healthy")
        elif x["rsi"] > 75:
            pts -= 1; why.append("RSI overheated")
        nscore = {"POSITIVE": 2, "slightly positive": 1, "slightly negative": -1, "NEGATIVE": -2}.get(nv, 0)
        pts += nscore
        if nscore:
            why.append(f"news {nv.lower()}")
        if risk <= 5:
            pts += 1; why.append(f"small risk {risk:.1f}%")
        elif risk > 8:
            pts -= 1; why.append(f"wide stop {risk:.1f}%")
        if x.get("src") == "deal":
            pts += 1; why.append("block deal buy")
        x["rank_pts"], x["rank_why"] = pts, why
    tomorrow.sort(key=lambda x: (-x["rank_pts"], x["pivot"] / x["close"]))
    for x in tomorrow:
        if cfg.get("sw_deals", True):
            x["last_block"] = (__import__("swing_deals").last_deal(deal_rows, x["stock"])
                               or "Last block deal: none in the last 365 days" + (" (archive still building)" if not deal_rows else ""))
    retest_watch = []  # breakouts (paper rule) of the last 5 sessions still above their level: intraday retest entries tomorrow
    for s, B in data.items():
        F, i = feats[s], len(B) - 1
        if B[i]["d"] != day or i < 262:
            continue
        for k in range(i, max(i - RETEST_DAYS + 1, 261) - 1, -1):
            if not (F["E"][k] and F["V"][k] and F["D"][k]):
                continue
            level = max(b["h"] for b in B[k - 20:k])
            after = B[k + 1:i + 1]
            if not any(b["c"] < level * 0.98 for b in after) and not any(b["l"] <= level * RETEST_BAND and b["c"] > level for b in after):
                retest_watch.append(dict(stock=s, level=round(level, 2), breakout=B[k]["d"], v50=F["f"]["v50"][i],
                                         stop=round(min(b["l"] for b in B[i - 8:i + 1]), 2), token=int(TOKENS.get(s, 0))))
            break
    try:
        app["traps"] = trap_rows(data, feats, day)
        app["fbo"] = fbo_rows(data, feats, day)
    except Exception as e:
        print("trap scan failed:", e)
    try:
        app["vcp"].sort(key=lambda x: x["gap"])
        with open(os.path.join(DATA, "modules_scan.json"), "w") as fh:
            json.dump(app, fh, indent=1, default=str)
    except Exception as e:
        print("modules_scan save failed:", e)
    with open(WATCH, "w") as fh:
        json.dump(dict(date=day, market_ok=market_ok, stocks=tomorrow, alerted=[], retests=retest_watch, retest_alerted=[]), fh, indent=1)
    L = load_ledger()
    msgs = (update_paper(cfg, data, feats, L, day, market_ok and not early_on, market_ok) if L.get("last_date") != day
            else ["(paper ledger already updated for today)"])
    L["last_date"] = day
    save_ledger(L)
    for p in L["open"]:
        p["last"] = data.get(p["stock"], [{}])[-1].get("c", p.get("last", p["entry"]))
    save_ledger(L)
    opens = []
    for p in L["open"]:
        last = data.get(p["stock"], [{}])[-1].get("c", p["entry"])
        opens.append(f"[{p.get('book', 'trail')}] {p['stock']} {p['qty']} @ {p['entry']:.2f} -> {last:.2f} ({100*(last/p['entry']-1):+.1f}%), "
                     f"stop {p['stop']:.2f}, day {p['checked']}")
    tot = []
    try:
        with open(CLOSED_CSV) as fh:
            tot = [float(r["pnl"]) for r in csv.DictReader(fh)]
    except OSError:
        pass

    def news_lines(s):
        r = news.get(s)
        if not r:
            return ""
        out = "\n   \U0001f4f0 " + __import__("swing_news").one_line(r)
        return out + "".join("\n      " + t for t in r["top"][:3])

    head = (f"\U0001f4ca Stock swing scan {day} ({len(data)} liquid {cfg.get('sw_universe', 'nifty500').upper()} stocks). Paper only.\n{mline}\n"
            f"EARLY WATCH: {len(tomorrow)} | BLOCK DEALS: {len(deal_items)} | breakouts today: {len(breakouts)}\n\n"
            "Paper actions:\n" + ("\n".join(msgs) if msgs else "none")
            + f"\n\nOpen swing paper positions: {len(opens)}\n" + ("\n".join(opens) if opens else "none")
            + (f"\n\nClosed swing paper trades: {len(tot)}, total Rs {sum(tot):+,.0f}" if tot else ""))
    seg1 = (f"\u2460 BREAKOUT WATCHING - EARLY WATCH for next session ({len(tomorrow)}, best first) - live check every {5 if cfg.get('sw_entry_style', 'option+volume') != 'volume' else cfg.get('sw_early_every', 15)} min, 09:30-15:15"
            + ("" if market_ok else "\nPAUSED: NIFTY below its 50-day avg (no alerts)") + "\n"
            + ("\n\n".join(
                f"{n}. {x['stock']}  buy above {x['pivot']:.2f} ({100*(x['pivot']/x['close']-1):+.1f}%) on volume surge | stop {x['stop']:.2f} "
                f"| RSI {x['rsi']:.0f}" + (" | W" if x['w'] else "") + (" M" if x['m'] else "") + (" | from block deal" if x.get("src") == "deal" else "")
                + f"\n   \u2b50 Rank {x.get('rank_pts', 0)}/9: " + (", ".join(x.get("rank_why", [])) or "no plus points")
                + news_lines(x["stock"]) + (("\n   \U0001f4bc " + x["last_block"]) if x.get("last_block") else "")
                for n, x in enumerate(tomorrow[:25], 1)) or "none")) if early_on else "\u2460 EARLY WATCH: off (setting sw_early_alerts)"
    if cfg.get("sw_deals", True):
        rows = []
        for n, it in enumerate(deal_items, 1):
            d = it["deal"]
            top = d["lines"][0] if d["lines"] else ""
            r = f"{n}. {it['stock']}" + (f" {it['close']:.2f}" if "close" in it else "") + f"  net BUY Rs {d['net_cr']:,.1f} cr (last {d['last']})"
            r += "".join("\n   \U0001f4bc " + ln for ln in d["lines"][:2])
            if d.get("buy_px") and "close" in it:
                r += f"\n   price {100*(it['close']/d['buy_px']-1):+.1f}% vs avg deal price {d['buy_px']:.2f}"
            r += news_lines(it["stock"])
            if "skip" in it:
                r += f"\n   \U0001f3af Entry: no check - {it['skip']}"
            else:
                r += (f"\n   \U0001f3af Entry: {it['verdict']}\n      buy above {it['pivot']:.2f} ({it['gap']:+.1f}%), stop {it['stop']:.2f} if bought there"
                      f"\n      checks {it['score']}/{len(it['chk'])}: " + " ".join(("\u2713" if ok else "\u2717") + nm for nm, ok, _ in it["chk"]))
            rows.append(r)
        seg2 = (f"\u2461 BLOCK DEALS: net investor buying >= Rs {cfg.get('sw_deal_min_cr', 25)} cr in the last 10 days ({len(deal_items)})\n"
                "(same-day buy+sell round trips ignored; entry check = our swing rules)\n" + ("\n\n".join(rows) or "none"))
    else:
        seg2 = "\u2461 BLOCK DEALS: off (setting sw_deals)"
    rw = ", ".join(f"{r['stock']} {r['level']:.2f}" for r in retest_watch[:20]) or "none"
    extra = (f"RETEST ZONE WATCH for next session (intraday entry with the options rules if it dips to the level): {rw}\n\n"
             f"RETEST BUYS today (breakout + VCP + Daily in the last 5 days, dipped to the level, closed back above; "
             f"tested +2.1%/trade): {len(retests)}\n" + ("\n".join(retests) if retests else "none") + "\n\n"
             f"BREAKOUT ENTRIES today (close > 20-day high, 1.5x vol, Daily trend OK; grade A = 2x vol): {len(breakouts)}\n"
             + ("\n".join(b[1] for b in breakouts[:40]) if breakouts else "none")
             + f"\n\nWatchlist (Monthly + Weekly + Daily pass): {len(watch)}, top 15\n" + "\n".join(w[2] for w in watch[:15]))
    bm = ""
    if cfg.get("sw_bigmove", True):
        try:
            import bigmove
            bm, short = bigmove.scan_section(data, feats, market_ok, day)
            if cfg.get("sw_bigmove_paper", True) and market_ok and bigmove.LAST_ENTRIES:
                L2 = load_ledger()
                bought = [m for m in (open_big(cfg, L2, s_, day, c_) for s_, c_ in bigmove.LAST_ENTRIES) if m]
                save_ledger(L2)
                if bought:
                    bm += "\n" + "\n".join(bought)
            if short and cfg.get("whatsapp_alerts"):
                import notify
                notify.whatsapp(cfg, short)
        except Exception as e:
            bm = f"BIG MOVE section failed: {type(e).__name__}: {e}"
    global LAST_TRAP
    try:
        LAST_TRAP = trap_text(app.get("traps", []), day, app.get("fbo", []))
    except Exception as e:
        LAST_TRAP = f"Failed-breakdown scan failed: {type(e).__name__}: {e}"
    return [head, seg1, seg2, paper_report(cfg)] + ([bm] if bm else []) + [extra]


def paper_report(cfg, prices=None):
    """\u2462 SWING PAPER TRADES: the 2% TRAIL book and the LET WINNERS RUN book side by side (same entries, different exits)."""
    L = load_ledger()
    prices = prices or {}
    cap = cfg.get("capital", 100000)
    trail = float(cfg.get("sw_trail_pct", 2) or 0)
    mx = int(cfg.get("sw_max_positions", 8) or 0)
    closed = []
    try:
        with open(CLOSED_CSV) as fh:
            closed = list(csv.DictReader(fh))
    except OSError:
        pass
    parts, summary = [], []
    for book, title in REPORT_BOOKS:
        rows, used, upnl = [], 0.0, 0.0
        mine = [q for q in L["open"] if q.get("book", "trail") == book]
        for n, q in enumerate(mine, 1):
            last = prices.get(q["stock"]) or q.get("last") or q["entry"]
            pnl = q["qty"] * (last - q["entry"])
            used += q["qty"] * q["entry"]
            upnl += pnl
            if book == "big":
                st_txt = f"stop {q['stop']:.2f} (-10%), sell after {BIG_DAYS} trading days"
            elif book == "trail" and q.get("trail_on"):
                st_txt = f"TRAIL stop {q['stop']:.2f}"
            elif book == "trail" and trail:
                st_txt = f"stop {q['stop']:.2f} (trail starts above {q['entry'] * (1 + trail / 100):.2f})"
            else:
                st_txt = f"stop {q['stop']:.2f}, exit on a close < 21-EMA after day 5"
            rows.append(f"{n}. {q['stock']} {q['qty']} @ {q['entry']:.2f} ({q['entry_date']}, {q.get('how', 'breakout')}) -> {last:.2f} "
                        f"{100*(last/q['entry']-1):+.1f}% Rs {pnl:+,.0f} | {st_txt} | day {q.get('checked', 0)}")
        cb = [r for r in closed if (r.get("book") or "trail") == book]
        rt = [float(r["ret_pct"]) for r in cb]
        pn = [float(r["pnl"]) for r in cb]
        exits = ("stop -10%, no target, sell after 80 trading days - tested best for big-move entries" if book == "big" else
                 "2% trail after +2%, 10-day-low stop, 21-EMA exit, 40 days" if book == "trail" and trail else
                 "10-day-low stop (max 8%), close < 21-EMA after day 5, 40 days")
        t = (f"{title} ({exits})\nOpen {len(mine)}/{mx or 'no limit'}: invested Rs {used:,.0f} of Rs {cap:,.0f}, "
             f"open P&L Rs {upnl:+,.0f}\n" + ("\n".join(rows) or "no open positions"))
        if cb:
            w = [x for x in rt if x > 0]
            t += (f"\nClosed {len(cb)}: win {100*len(w)/len(rt):.0f}%, avg {st.mean(rt):+.2f}%/trade, total Rs {sum(pn):+,.0f} | last: "
                  + "; ".join(f"{r['stock']} {float(r['ret_pct']):+.1f}% ({r['exit_why']})" for r in cb[-3:]))
            summary.append(f"{book}: Rs {sum(pn) + upnl:+,.0f}")
        else:
            t += "\nClosed: none yet"
            summary.append(f"{book}: Rs {upnl:+,.0f}")
        parts.append(t)
    return (f"\u2462 SWING PAPER TRADES - trail + run books: same entries, two exit styles; BIG MOVE book: big-move entries only (capital Rs {cap:,.0f} each, risk "
            f"{cfg.get('sw_risk_pct', 1.0)}%/trade, max {mx or 'no limit'} open)\nTotal so far (closed + open) - " + " | ".join(summary)
            + "\n\n" + "\n\n".join(parts)
            + "\n\nTested 2019-2026: trail +0.69%/trade (59% win, 9 days) vs let winners run +1.96% (43% win, 19 days)")


def vol_fraction(t):
    """Share of a normal day's volume done by time t (datetime.time)."""
    hm = t.strftime("%H:%M")
    for (a, fa), (b, fb) in zip(VOL_CURVE, VOL_CURVE[1:]):
        if a <= hm <= b:
            ta = int(a[:2]) * 60 + int(a[3:]); tb = int(b[:2]) * 60 + int(b[3:]); tm = t.hour * 60 + t.minute
            return fa + (fb - fa) * (tm - ta) / (tb - ta)
    return 1.0


def fake_check(cfg, kite):
    """Breakouts alerted today that fell back more than 1% below their level -> one warning each (possible fake breakout)."""
    try:
        with open(WATCH) as fh:
            W = json.load(fh)
    except (OSError, ValueError):
        return []
    piv = {x["stock"]: x["pivot"] for x in W.get("stocks", [])}
    todo = [s for s in W.get("alerted", []) if s in piv and s not in W.get("fake_warned", [])]
    if not todo:
        return []
    try:
        q = kite.kc.ltp(["NSE:" + s for s in todo])
    except Exception as e:
        print("fake check:", e)
        return []
    held = {p["stock"] for p in load_ledger().get("open", [])}
    out = []
    for s in todo:
        ltp = (q.get("NSE:" + s) or {}).get("last_price")
        if ltp and ltp < piv[s] * 0.99:
            W.setdefault("fake_warned", []).append(s)
            out.append(f"\u26a0\ufe0f POSSIBLE FAKE BREAKOUT {s}: now {ltp:,.2f}, back {100 * (1 - ltp / piv[s]):.1f}% below the breakout level "
                       f"{piv[s]:,.2f}." + (" You hold it on paper: the stop still protects it; a close below the level is a warning sign."
                                           if s in held else " Avoid chasing it until it closes back above the level."))
    if out:
        with open(WATCH, "w") as fh:
            json.dump(W, fh, indent=1)
    return out


def early_check(cfg, kite, now_t, today):
    set_trend(cfg)
    """Called by the bot during market hours. Returns Telegram messages for new early breakouts (paper-buys them)."""
    try:
        with open(WATCH) as fh:
            W = json.load(fh)
    except (OSError, ValueError):
        W = {}
    tipw = []
    try:
        import tips
        tipw = tips.watch_list(today)
    except Exception as e:
        print("tip watch failed:", e)
    wl_ok = bool(W.get("stocks") or W.get("retests")) and W.get("date", "") < today.isoformat()  # watchlist from a previous session
    if not wl_ok:
        if not tipw:
            return []
        W, save_w = dict(stocks=[], retests=[], market_ok=W.get("market_ok", True)), False
    else:
        save_w = True
    if cfg.get("sw_nifty_filter", True) and not W.get("market_ok", True):
        return []
    todo = [x for x in W["stocks"] if x["stock"] not in W.get("alerted", [])]
    have = {x["stock"] for x in W["stocks"]}
    todo += [x for x in tipw if x["stock"] not in have]
    if not todo and not W.get("retests"):
        return []
    q = kite.kc.quote(["NSE:" + x["stock"] for x in todo]) if todo else {}
    frac = max(vol_fraction(now_t), 0.05)
    style = cfg.get("sw_entry_style", "option+volume")
    if style != "volume" and not TOKENS and any(not x.get("token") for x in todo):
        TOKENS.update({i["tradingsymbol"]: i["instrument_token"] for i in kite.kc.instruments("NSE")})
    L = load_ledger()
    held = {p["stock"] for p in L["open"]}
    cap, risk = cfg.get("capital", 100000), cfg.get("sw_risk_pct", 1.0)
    msgs = []
    for x in todo:
        d = q.get("NSE:" + x["stock"])
        if not d:
            continue
        ltp, vol, op = d.get("last_price", 0), d.get("volume", 0) or d.get("volume_traded", 0), (d.get("ohlc") or {}).get("open", 0)
        pace = vol / frac / x["v50"] if x["v50"] else 0
        how = ""
        if style == "volume":
            if not (ltp > x["pivot"] and op <= x["pivot"] * 1.03 and pace >= 1.5):
                continue
        else:  # option-strategy entry rules on the stock's 5-min chart (entry_style.py)
            if not (ltp > x["pivot"] and op <= x["pivot"] * 1.03):
                continue
            try:
                import entry_style
                tok = x.get("token") or int(TOKENS.get(x["stock"], 0))
                r = entry_style.live_entry(kite, x["stock"], tok, today, now_t, x["pivot"], x["v50"], cfg) if tok else None
            except Exception as e:
                print("option-style check failed", x["stock"], e)
                r = None
            if not r:
                continue
            ltp, how = r
        if x.get("src") == "tip":
            try:
                import tips
                tips.mark_alerted(x["stock"])
            except Exception:
                pass
        else:
            W.setdefault("alerted", []).append(x["stock"])
        entry, stop = ltp, min(x["stop"], ltp * 0.995)
        stop = max(stop, entry * 0.92)
        grade = "A" if pace >= 2 else "B" if pace >= 1.5 else "C"
        head = (f"\U0001f7e2 BUY ALERT: {x['stock']} at \u20b9{ltp:,.2f}\n"
                f"Why: crossed its breakout price \u20b9{x['pivot']:,.2f} with the 5-min buy signal\n"
                f"\U0001f6d1 Stop-loss \u20b9{stop:,.2f} ({100*(stop/entry-1):.1f}%)\n"
                f"\u2b50 Quality {grade} (volume on pace {pace:.1f}x normal)\n"
                + ("\n".join(company_lines(kite, x["stock"], x.get("token"), short=True)) + "\n" if cfg.get("sw_company", True) else "")
                + f"Check first: /plan {x['stock']}  |  Research only - you decide\n---details---\n")
        line = head + (f"EARLY BREAKOUT {x['stock']} @ {ltp:.2f} (pivot {x['pivot']:.2f}, +{100*(ltp/x['pivot']-1):.1f}%), grade {grade}, "
                f"volume on pace for {pace:.1f}x normal, RSI {x['rsi']}" + (" W" if x["w"] else "") + (" M" if x["m"] else "")
                + f". Stop {stop:.2f} ({100*(1-stop/entry):.1f}%)." + (f"\n{how}" if how else ""))
        if x.get("src") == "deal":
            line += "\n(from the BLOCK DEAL WATCH - not part of the backtested rule)"
        if x.get("src") == "tip":
            line = f"\U0001f4e8 From a tip ({x.get('tip_source', 'channel')}) - our rules agree now\n" + line
        if x.get("deals"):
            line += "\n" + x["deals"]
        if x.get("last_block"):
            line += "\n" + x["last_block"]
        if x.get("news"):
            line += "\n" + x["news"] + "".join("\n  " + t for t in x.get("news_top", []))
        veto = cfg.get("sw_news_veto", False) and x.get("news_verdict") == "NEGATIVE"
        if veto:
            line += "\nPaper buy SKIPPED: negative news (setting sw_news_veto)."
        if cfg.get("sw_early_paper", True) and x["stock"] not in held and not veto and x.get("src") != "tip":
            held.add(x["stock"])
            line += "\n" + open_paper(cfg, L, x["stock"], today.isoformat(), entry, stop, "early")
        msgs.append(line)
    if style != "volume" and cfg.get("sw_retest_paper", True) and (not cfg.get("sw_nifty_filter", True) or W.get("market_ok", True)):
        rt = [r for r in W.get("retests", []) if r["stock"] not in W.get("retest_alerted", []) and r["stock"] not in held]
        rq = kite.kc.quote(["NSE:" + r["stock"] for r in rt]) if rt else {}
        for r in rt:
            d = rq.get("NSE:" + r["stock"]) or {}
            low, ltp = (d.get("ohlc") or {}).get("low", 0), d.get("last_price", 0)
            if not (low and ltp > r["level"] and low <= r["level"] * RETEST_BAND):
                continue
            try:
                import entry_style
                tok = r.get("token") or int(TOKENS.get(r["stock"], 0))
                hit = entry_style.live_retest(kite, r["stock"], tok, today, now_t, r["level"], r["v50"], cfg, low) if tok else None
            except Exception as e:
                print("retest check failed", r["stock"], e)
                hit = None
            if not hit:
                continue
            entry, how = hit
            stop = max(min(r["stop"], low), entry * 0.92)
            if stop >= entry:
                continue
            W.setdefault("retest_alerted", []).append(r["stock"])
            line = (f"\U0001f7e2 BUY ALERT (pullback): {r['stock']} at \u20b9{entry:,.2f}\n"
                    f"Why: came back to its breakout price \u20b9{r['level']:,.2f} and turned up (5-min buy signal)\n"
                    f"\U0001f6d1 Stop-loss \u20b9{stop:,.2f} ({100*(stop/entry-1):.1f}%)\n"
                    + ("\n".join(company_lines(kite, r["stock"], r.get("token"), short=True)) + "\n" if cfg.get("sw_company", True) else "")
                    + f"Check first: /plan {r['stock']}  |  Research only - you decide\n---details---\n"
                    f"RETEST ENTRY {r['stock']} @ {entry:.2f}: dipped to {low:.2f} (breakout level {r['level']:.2f} from {r['breakout']}), "
                    f"back above it. Stop {stop:.2f} ({100*(1-stop/entry):.1f}%).\n{how}\n(retest rule tested at the close: +2.1%/trade; "
                    "the intraday options trigger is not backtested)")
            held.add(r["stock"])
            line += "\n" + open_paper(cfg, L, r["stock"], today.isoformat(), entry, stop, "retest-option")
            msgs.append(line)
    save_ledger(L)
    if save_w:
        with open(WATCH, "w") as fh:
            json.dump(W, fh, indent=1)
    return msgs


def safe_print(text):
    try:
        print(text)
    except Exception:  # a Windows console/log in an old code page can't show emoji: never let that stop the report
        print(text.encode("ascii", "replace").decode())


def main():
    for stream in (sys.stdout, sys.stderr):  # Windows: write logs as UTF-8 (emoji in the report)
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    mode = sys.argv[1] if len(sys.argv) > 1 else "scan"
    cfg = load_cfg()
    os.makedirs(DATA, exist_ok=True)
    if os.path.exists(LOCK) and time.time() - os.path.getmtime(LOCK) < 3600:
        print("Another stock_swing run is in progress.")
        return
    open(LOCK, "w").close()
    try:
        kite = Kite(cfg)
        if not kite.logged_in():
            tg_send(cfg, "Stock swing: Kite not logged in - send /login, then /swing.")
            return
        if mode == "plan":
            args = [x.upper().replace("NSE:", "") for x in sys.argv[2:]]
            asof = next((dt.date.fromisoformat(x[5:]) for x in args if x.startswith("DATE=")), None)
            text = plan_cmd(cfg, kite, [x for x in args if x != "FULL" and not x.startswith("DATE=")] or ["RBLBANK"],
                            full="FULL" in args, asof=asof)
            tg_send(cfg, text)
            safe_print(text)
        elif mode == "test":
            text, files = run_test(cfg, kite)
            tg_send(cfg, text, files)
            safe_print(text)
        else:
            parts = run_scan(cfg, kite)
            mods = ["breakout", "watch", "deals", "breakout"] + ["vcp"] * (len(parts) - 4)   # head, EARLY WATCH, deals, paper, big move/watchlist
            for part, mod in zip(parts, mods):
                tg_send(cfg, part, module=mod)
                safe_print(part + "\n")
            if LAST_TRAP:
                tg_send(cfg, LAST_TRAP, module="trap")
                safe_print(LAST_TRAP + "\n")
    except Exception as e:
        print("stock_swing failed:", e)
        tg_send(cfg, f"Stock swing {mode} failed: {type(e).__name__}: {e}")
    finally:
        try:
            os.remove(LOCK)
        except OSError:
            pass


if __name__ == "__main__":
    main()
