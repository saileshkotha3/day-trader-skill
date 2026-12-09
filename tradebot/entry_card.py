#!/usr/bin/env python3
"""ENTRY SCORECARD for one stock: stage, index, all timeframes, support/resistance, decision. Used by /plan.

STAGES (daily chart, live price during market hours)
  AVOID            daily trend broken (needs price above a rising 200-day avg; setting sw_trend_rule)
  BASE BUILDING    trend OK, price more than 5% under the breakout level (20-day high)
  BREAKOUT WATCH   within 5% of the level (VCP = tight base, best setups)
  BREAKOUT ENTRY   price above the level today (live)
  BROKE OUT        breakout in the last 5 sessions, price 1-8% above the level: hold / wait for a retest
  RETEST ZONE      breakout in the last 5 sessions, price back within 1% of the level
  EXTENDED         more than 8% above the level: no new entry, wait for a new base or retest

WHAT DECIDES (tested on 2018-2026 breakouts, breakout + VCP + Daily trend, same exits)
  NIFTY 50 above its 50-day avg : +2.00%/trade vs -0.77% below  -> REQUIRED
  breakout volume >= 2x 50-day  : +2.52%/trade, 47% win (with NIFTY OK) vs +0.87% for weaker volume -> GRADE A
  volume 1.5-2x                 : GRADE B (still the tested entry)
  NIFTY above 20-day / up 5 days: small extra edge -> shown as index points
  RSI range, ADX, MACD, MA stack, Bollinger squeeze, weekly/monthly trend, room to resistance: did NOT improve results as
  filters (several made them worse) -> shown for reading the chart, never block an entry.
  Intraday trigger: the options rule on the 5-min chart (entry_style.py), as chosen in the settings.
"""
import datetime as dt
import math
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as SW  # noqa: E402


def _tf_line(name, H, L, C):
    """One timeframe: price vs 20-EMA, RSI, ADX with DI, MACD histogram, Bollinger %B."""
    if len(C) < 20:
        return f"{name:<4} not enough bars"
    e20, r = SW.ema(C, 20), SW.rsi(C)
    ad, p, m = SW.adx(H, L, C)
    mh = SW.macd_hist(C)
    w = C[-20:]
    mid = sum(w) / 20
    sd = math.sqrt(sum((x - mid) ** 2 for x in w) / 20)
    pb = (C[-1] - (mid - 2 * sd)) / (4 * sd) if sd else 0.5
    up = sum([C[-1] > (e20[-1] or C[-1]), (r[-1] or 50) > 50, bool(p[-1] and m[-1] and p[-1] > m[-1]), (mh[-1] or 0) > 0])
    trend = "UP" if up >= 3 else "DOWN" if up <= 1 else "MIXED"
    return (f"{name:<4} {trend:<5} | {'>' if C[-1] > (e20[-1] or 0) else '<'}EMA20 | RSI {r[-1] or 0:4.0f} | "
            f"ADX {ad[-1] or 0:3.0f} {'+DI' if (p[-1] or 0) > (m[-1] or 0) else '-DI'} | MACD {'+' if (mh[-1] or 0) > 0 else '-'}"
            f"{'^' if len(mh) > 1 and mh[-1] is not None and mh[-2] is not None and mh[-1] > mh[-2] else 'v'} | BB %B {pb:4.2f}")


def _resample(B, key):
    k, H, L, C = SW._resample(B, key)
    return H, L, C


def _intraday(kite, token, interval, days):
    try:
        rows = kite.kc.historical_data(token, dt.date.today() - dt.timedelta(days=days), dt.date.today(), interval)
        return [r["high"] for r in rows], [r["low"] for r in rows], [r["close"] for r in rows]
    except Exception:
        return [], [], []


def levels(B, px):
    """Supports under and resistances over the price: swing lows/highs (5 bars each side), 52-week high, round numbers."""
    H, L = [b["h"] for b in B], [b["l"] for b in B]
    n = len(B)
    sh = [H[i] for i in range(max(5, n - 250), n - 5) if H[i] == max(H[i - 5:i + 6])]
    sl = [L[i] for i in range(max(5, n - 120), n - 5) if L[i] == min(L[i - 5:i + 6])]
    res = sorted({round(h, 2) for h in sh if h > px * 1.002})[:3]
    sup = sorted({round(x, 2) for x in sl if x < px * 0.998}, reverse=True)[:3]
    step = 10 if px < 200 else 50 if px < 1000 else 100 if px < 5000 else 500
    rnd = math.ceil(px * 1.005 / step) * step
    return sup, res, max(H[-250:]), rnd


def card(kite, sym, token, B, F, live, cfg, asof=None):
    i = len(B) - 1
    f = F["f"]
    H = [b["h"] for b in B]
    px = live or B[i]["c"]
    out = []
    # ---------- 1. INDEX ----------
    try:
        NB = SW.daily(kite, "NIFTY_50_INDEX", SW.NIFTY_TOKEN, (asof or dt.date.today()) - dt.timedelta(days=200))
        if asof:
            NB = [b for b in NB if b["d"] <= asof.isoformat()]
        nc = [b["c"] for b in NB]
        n50, n20 = SW.sma(nc, 50)[-1], SW.sma(nc, 20)[-1]
        nlive = None
        try:
            if asof:
                raise ValueError("past date")
            nlive = (kite.kc.ltp(["NSE:NIFTY 50"]).get("NSE:NIFTY 50") or {}).get("last_price")
        except Exception:
            pass
        nx = nlive or nc[-1]
        idx_ok = nx > n50
        idx20 = nx > n20
        pts = [("NIFTY > 50-day avg (REQUIRED)", idx_ok), ("NIFTY > 20-day avg", nx > n20), ("NIFTY up over 5 days", nx > nc[-6])]
        out.append(f"① INDEX: NIFTY {nx:,.0f} (50d {n50:,.0f}, 20d {n20:,.0f}) " + " ".join(("✓" if ok else "✗") + nm for nm, ok in pts))
        try:
            if asof:
                raise ValueError("past date")
            import entry_style
            df = entry_style.intraday5(kite, "NIFTY_50_INDEX", SW.NIFTY_TOKEN, dt.date.today().isoformat())
            if df is not None and len(df) > 80:
                b = entry_style.signals(df, cfg).iloc[-1]
                out.append(f"   NIFTY 5-min (options rule): {int(b['align'])}/6 up-checks, StochRSI {b['stoch']:.0f} -> "
                           + ("UP momentum" if b["on"] else "no up signal"))
        except Exception:
            pass
    except Exception as e:
        idx_ok, idx20 = True, None
        out.append(f"① INDEX: check failed ({e})")
    # ---------- 2. STAGE ----------
    k = next((k for k in range(i, max(i - SW.RETEST_DAYS, 260) - 1, -1) if F["E"][k]), None)
    vcp = SW.early_vcp(B, F, i)
    v50 = f["v50"][i] or 1
    if k is not None:
        level = max(H[k - 20:k])
        bo_vol = B[k]["v"] / (f["v50"][k] or 1)
        gap = 100 * (px / level - 1)
        if gap < -2:
            stage = "FAILING"
            note = f" - more than 2% back under the level: breakout failing, no buy (needs a close back above {level:.2f})"
        elif gap < 0:
            stage = "BELOW LEVEL"
            note = f" - back under the level: buy only after price is back above {level:.2f} (5-min trigger) or a close above it"
        elif k == i:
            stage = "BREAKOUT ENTRY"
            note = " - this is the breakout close itself: the tested buy (at the close, +1.5%/trade)"
        else:
            stage = "RETEST ZONE" if gap <= 1 else "EXTENDED" if gap > 8 else "BROKE OUT"
            note = ""
        stage_txt = f"{stage}: broke {level:.2f} on {B[k]['d']} at {bo_vol:.1f}x volume, now {gap:+.1f}% vs the level" + note
    else:
        level = max(H[i - 19:i + 1])
        gap = 100 * (px / level - 1)
        bo_vol = None
        if live and px > level:
            stage = "BREAKOUT ENTRY"
            stage_txt = f"BREAKOUT ENTRY: live {px:.2f} is above the level {level:.2f} now"
        elif gap >= -5:
            stage = "BREAKOUT WATCH"
            stage_txt = f"BREAKOUT WATCH: {-gap:.1f}% under the level {level:.2f}" + (" with a VCP (tight base)" if vcp else " (no VCP yet - weaker)")
        else:
            stage = "BASE BUILDING"
            stage_txt = f"BASE BUILDING: {-gap:.1f}% under the level {level:.2f}"
    if not F["D"][i]:
        stage, stage_txt = "AVOID", f"AVOID: daily trend broken (needs {SW.trend_txt()})"
    out.append("② STAGE: " + stage_txt)
    # ---------- 3. TIMEFRAMES ----------
    tf = ["③ TIMEFRAMES (info - these did not improve results as filters):"]
    mH, mL, mC = _resample(B, lambda d: d[:7])
    wH, wL, wC = _resample(B, lambda d: dt.date.fromisoformat(d).isocalendar()[:2])
    tfs = [_tf_line("M", mH, mL, mC), _tf_line("W", wH, wL, wC),
           _tf_line("D", H, [b["l"] for b in B], [b["c"] for b in B])]
    for name, iv, days in (() if asof else (("60m", "60minute", 60), ("15m", "15minute", 15), ("5m", "5minute", 5))):
        a = _intraday(kite, token, iv, days)
        if a[2]:
            tfs.append(_tf_line(name, *a))
    up = {ln.split()[0]: ln.split()[1] == "UP" for ln in tfs if len(ln.split()) > 1}
    if live and B[-1]["d"] < dt.date.today().isoformat():
        tf.append(f"   (M/W/D use closes up to {B[-1]['d']}; today's move to {px:.2f} ({100 * (px / B[-1]['c'] - 1):+.1f}%) counts after today's close)")
    out += tf + ["   " + ln for ln in tfs]
    # ---------- 4. LEVELS ----------
    stop = max(min(b["l"] for b in B[i - 9:i + 1]), px * 0.92)
    sup, res, hi52, rnd = levels(B, px)
    e21 = f["e21"][i]
    s50 = f["s50"][i]
    sup_txt = ", ".join(f"{x:.2f}" for x in sup) or "-"
    res_txt = ", ".join(f"{x:.2f}" for x in res) or "none (at new highs)"
    out.append(f"④ LEVELS: breakout level {level:.2f} | 21-EMA {e21 or 0:.2f} | 50-day {s50 or 0:.2f} | stop if bought now (10-day low, max 8% under {px:.2f}) {stop:.2f}")
    out.append(f"   support (swing lows): {sup_txt} | resistance (swing highs): {res_txt} | 52w high {hi52:.2f} | round {rnd}")
    risk = px - stop
    if res and risk > 0:
        out.append(f"   reward to first resistance {res[0]:.2f}: {100*(res[0]/px-1):+.1f}% vs risk {100*risk/px:.1f}% "
                   f"-> R:R {(res[0]-px)/risk:.1f} (info: room to resistance did not change results)")
    elif risk > 0:
        out.append(f"   no resistance above (new highs) - risk {100*risk/px:.1f}% to the stop")
    # ---------- 5. DECISION ----------
    trig, trig_txt, pace = None, "", None
    if live:
        try:
            import entry_style
            t = dt.datetime.now()
            frac = max(SW.vol_fraction(t.time()), 0.05)
            q = kite.kc.quote(["NSE:" + sym]).get("NSE:" + sym) or {}
            pace = (q.get("volume") or 0) / frac / v50
            r = entry_style.live_entry(kite, sym, token, t.date(), t.time(), level, v50, dict(cfg, sw_entry_style=cfg.get("sw_entry_style", "option+volume")))
            trig = bool(r)
            trig_txt = f"options trigger {'FIRED' if r else 'not yet'} (price must be above {level:.2f}), today's volume on pace {pace:.1f}x"
            grade_src = "breakout-day volume" if bo_vol is not None else "today's volume on pace"
            bo_vol = bo_vol if bo_vol is not None else pace
        except Exception as e:
            trig_txt = f"trigger check failed ({e})"
    src = locals().get("grade_src", "breakout-day volume")
    grade = "" if bo_vol is None or stage == "AVOID" else ((f"A ({src} {bo_vol:.1f}x >= 2x: +2.5%/trade tested)" if bo_vol >= 2 else
                                         f"B ({src} {bo_vol:.1f}x, 1.5-2x)" if bo_vol >= 1.5 else
                                         f"C ({src} {bo_vol:.1f}x under 1.5x: weak, tested +0.9%)"))
    if stage == "AVOID":
        dec = "AVOID - trend broken"
    elif not idx_ok:
        dec = "NO NEW ENTRY - NIFTY below its 50-day average (tested -0.8%/trade)"
    elif stage in ("BREAKOUT ENTRY", "RETEST ZONE") and trig:
        dec = f"ENTER - {stage.lower()}, " + trig_txt
    elif stage in ("BREAKOUT ENTRY", "RETEST ZONE"):
        dec = f"READY - {stage.lower()}; wait for the 5-min trigger ({trig_txt or 'market closed: check live'})"
    elif stage == "BREAKOUT WATCH":
        dec = f"WAIT - buy only when price crosses {level:.2f} and the 5-min options trigger fires (best with volume >= 2x)"
    elif stage == "FAILING":
        dec = f"NO BUY - breakout failing (more than 2% under {level:.2f}); if you hold, keep the stop {stop:.2f}"
    elif stage == "BELOW LEVEL":
        dec = (f"WAIT - back under the breakout level {level:.2f}; buy only if price gets back above it and the 5-min trigger "
               f"fires, or on a daily close above it")
    elif stage == "BROKE OUT":
        dec = f"HOLD if in / WAIT if not - buy a retest to {level:.2f}-{level * SW.RETEST_BAND:.2f} (tested +2.1%/trade)"
    elif stage == "EXTENDED":
        dec = "WAIT - too far above the level; wait for a new base or a retest"
    else:
        dec = "WAIT - base still forming"
    out.append("⑤ DECISION: " + dec + (f"\n   grade {grade}" if grade else ""))
    # ---------- POINTS (one-glance summary, shown first) ----------
    def mark(ok):
        return "➖" if ok is None else "✅" if ok else "❌"
    intra = [up[x] for x in ("60m", "15m", "5m") if x in up]
    bv = locals().get("bo_vol")
    musts = [("Trend", bool(F["D"][i])), ("NIFTY>50d", idx_ok),
             ("Above level", px > level if stage != "BASE BUILDING" else False),
             ("Buy stage", stage in ("BREAKOUT ENTRY", "RETEST ZONE")),
             ("5m trigger", trig if live else None)]
    bonus = [("Vol≥1.5x", None if bv is None else bv >= 1.5), ("Vol≥2x", None if bv is None else bv >= 2),
             ("NIFTY>20d", idx20),
             ("W+D up", up.get("W", False) and up.get("D", False)),
             ("60/15/5m up", (sum(intra) >= 2) if intra else None),
             ("Vol today≥1x", None if pace is None else pace >= 1),
             ("Risk≤6%", 0 < px - stop <= 0.06 * px), ("Strong trend", bool(F["DS"][i]))]
    m_ok = sum(1 for _, v in musts if v)
    b_ok = sum(1 for _, v in bonus if v)
    if stage == "BELOW LEVEL" and all(v for _, v in musts[:2]):
        verdict = f"🟡 WAIT - back under the level; buy only when price is back above {level:.2f}"
    elif not all(v for _, v in musts[:3]):
        verdict = "🔴 NO BUY"
    elif stage in ("BROKE OUT", "EXTENDED"):
        chase = "+1.2%" if gap < 5 else "+0.85%" if gap < 8 else "+1.1% but 35% win"
        verdict = (f"🟢 HOLD if you bought the {B[k]['d']} breakout (it was the buy day: tested +1.5%/trade)\n"
                   f"   🟡 NOT IN? now {gap:+.1f}% above the level - chasing tested {chase}/trade with an 8% stop; "
                   f"or wait for a retest to {level:.2f}-{level * SW.RETEST_BAND:.2f} (tested +1.1% to +2.1%, safer stop)")
    elif not musts[3][1]:
        verdict = f"🟡 WAIT - not a buy stage yet ({stage})"
    elif musts[4][1] is None:
        verdict = "🟢 BUY ZONE at that close (no 5-min data for past days)" if asof else "🟡 SETUP OK - check live for the 5m trigger"
    elif not musts[4][1]:
        verdict = "🟡 WAIT for the 5m trigger"
    elif b_ok >= 5:
        verdict = "🟢 STRONG BUY setup"
    elif b_ok >= 3:
        verdict = "🟢 BUY setup"
    else:
        verdict = "🟡 WEAK - few extra points"
    pts = [f"🔢 POINTS: MUST {m_ok}/5 + EXTRA {b_ok}/{len(bonus)} -> {verdict}",
           "   MUST:  " + "  ".join(mark(v) + n for n, v in musts),
           "   EXTRA: " + "  ".join(mark(v) + n for n, v in bonus),
           "   (all MUST = entry allowed; EXTRA = strength. Tested edge: NIFTY>50d, Vol≥2x, retest. ➖ = needs live market)"]
    INFO.clear()
    INFO.update(s200=f["s200"][i], s200_20=f["s200"][i - 20] if i >= 20 else None, close=B[i]["c"],
                asof=asof.isoformat() if asof else None, px=px, live=live, stage=stage, level=level, gap=gap, stop=stop, e21=e21, idx_ok=idx_ok, trig=trig,
                musts=musts, m_ok=m_ok, b_ok=b_ok, grade=grade[:1], bo_vol=bv,
                bo_day=B[k]["d"] if k is not None else None,
                hold_stop=SW.initial_stop(B, k) if k is not None else None,
                level_stop=max(min(b["l"] for b in B[i - 9:i + 1]), level * 0.92))
    return "\n".join(pts + out)


INFO = {}  # key numbers of the last card, for the simple message


def rs(x):
    return f"\u20b9{x:,.2f}"


def simple(sym):
    """Plain-language version of the last card: what to do, why, buy price, stop, when to sell."""
    d = INFO
    px, lv, st, stage, gap = d["px"], d["level"], d["stop"], d["stage"], d["gap"]
    lo, hi = lv, lv * SW.RETEST_BAND
    hold = d.get("hold_stop")
    L = [f"\U0001f4cc {sym}  {rs(px)}" + ("" if d["live"] else f" (close on {d['asof']})" if d.get("asof") else " (last close)")]
    buy_stop = st
    if stage == "AVOID":
        L += ["\U0001f534 DON'T BUY", f"Why: the stock is not in an uptrend (needs {SW.trend_txt()})"]
        a200, a20 = d.get("s200"), d.get("s200_20")
        if a200 and a20 and SW.TREND["rule"] != "strict":
            ok, bad = "\u2705", "\u274c"
            above = ok if d["close"] > a200 else bad
            slope = (ok + " rising") if a200 > a20 else (bad + " still falling")
            note = " - after a big fall the average needs time to turn up" if d["close"] > a200 and a200 <= a20 else ""
            L.append(f"   {above} last close {rs(d['close'])} vs 200-day avg {rs(a200)} | {slope} ({rs(a20)} 20 days ago -> {rs(a200)}){note}")
        buy_stop = None
    elif not d["idx_ok"]:
        L += ["\U0001f534 DON'T BUY (any stock)", "Why: the market is weak - NIFTY is below its 50-day average"]
        buy_stop = None
    elif stage in ("BREAKOUT ENTRY", "RETEST ZONE"):
        where = "just crossed" if stage == "BREAKOUT ENTRY" else "is back near"
        if d["trig"]:
            L += ["\U0001f7e2 BUY NOW", f"Why: price {where} the breakout price {rs(lv)} and the 5-min buy signal fired",
                  f"\U0001f449 Buy around {rs(px)} (not above {rs(lv * 1.02)})"]
        elif d["live"]:
            L += ["\U0001f7e1 GET READY - not yet", f"Why: price {where} the breakout price {rs(lv)}, but the 5-min buy signal has not fired",
                  "\U0001f449 The bot will alert you when it fires (or send /plan again)"]
        else:
            L += ["\U0001f7e2 BUY ZONE at that close" if d.get("asof") else "\U0001f7e1 CHECK IN MARKET HOURS",
                  f"Why: price {where} the breakout price {rs(lv)}" + ("" if d.get("asof") else "; the buy signal needs the live market")]
    elif stage in ("BROKE OUT", "EXTENDED"):
        L += ["\U0001f7e1 WAIT - don't buy now", f"Why: it already went {gap:.1f}% above the breakout price {rs(lv)}, so the risk is too big",
              f"\U0001f449 Buy only if it comes back to {rs(lo)} - {rs(hi)}"]
        buy_stop = d["level_stop"]
    elif stage == "BELOW LEVEL":
        L += ["\U0001f7e1 WAIT", f"Why: it fell back below the breakout price {rs(lv)}",
              f"\U0001f449 Buy only if it goes back above {rs(lv)} and the 5-min signal fires"]
        buy_stop = d["level_stop"]
    elif stage == "FAILING":
        L += ["\U0001f534 DON'T BUY", f"Why: the breakout is failing - price is {-gap:.1f}% below the breakout price {rs(lv)}"]
        buy_stop = None
    elif stage == "BREAKOUT WATCH":
        L += ["\U0001f440 WATCH", f"Why: {-gap:.1f}% below the breakout price {rs(lv)}",
              f"\U0001f449 Buy only when it crosses {rs(lv)} (best with heavy volume) - the bot will alert you"]
        buy_stop = d["level_stop"]
    else:
        L += ["\u26aa NOT READY", f"Why: {-gap:.1f}% below the breakout price {rs(lv)} - still forming a base"]
        buy_stop = None
    if buy_stop:
        ref = px if stage in ("BREAKOUT ENTRY", "RETEST ZONE") else lv
        L.append(f"\U0001f6d1 Stop-loss if you buy: {rs(buy_stop)} ({100 * (buy_stop / ref - 1):.1f}%)")
        L.append(f"\U0001f6aa Sell when: stop-loss hit, or after day 5 a daily close below {rs(d['e21'] or 0)} (21-day avg), or after 40 days")
    if hold and stage != "AVOID" and d.get("bo_day") != d.get("asof"):
        L.append(f"\U0001f64b Already holding (bought {d['bo_day']})? " + ("Keep it. " if stage not in ("FAILING",) else "")
                 + f"Stop-loss {rs(hold)}")
    if d["grade"]:
        word = {"A": "strong", "B": "OK", "C": "weak"}[d["grade"]]
        L.append(f"\u2b50 Quality: {d['grade']} ({word} volume {d['bo_vol']:.1f}x normal)")
    names = {"Trend": "Uptrend", "NIFTY>50d": "Market OK", "Above level": "Above breakout", "Buy stage": "In buy zone",
             "5m trigger": "5-min signal"}
    L.append("Checks: " + "  ".join(("\u2796" if v is None else "\u2705" if v else "\u274c") + names[n] for n, v in d["musts"]))
    L.append(f"Details: /plan {sym} full" + (f" {dt.date.fromisoformat(d['asof']):%d-%m-%Y}" if d.get("asof") else ""))
    return "\n".join(L)
