#!/usr/bin/env python3
"""INTRADAY MOVERS: the strongest NIFTY 500 shares right now + an entry level for a 1-2% intraday move.

  /movers            -> now: top shares (one Kite quote call for all 500), with sector, entry / stop / targets
  /movers auto on    -> repeat every intraday_every minutes (5-15) in market hours, sending only NEW names
  /movertest         -> backtest the same rule on ~90 days of 5-min data (PC, 5-10 min) - does 1-2% work after costs?

MOVER (all must pass, at the moment of the check):
  up >= +1.5% and <= +6% vs yesterday's close | price above VWAP (today's average price) | in the top 30% of
  today's range | volume on pace for >= 2x its 20-day average | average traded value >= Rs 20 cr/day
ENTRY: buy only if price breaks today's high (+0.1%) within the next 30 minutes - no chasing an old move.
STOP:  the higher of VWAP and 1% under the entry. TARGETS: +1% and +2%. Square off by 15:15.
Costs used in the test: 0.08% per round trip (MIS). Research only - the bot never places orders.
"""
import datetime as dt
import json
import os
import statistics as st
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as S  # noqa: E402

COST = 0.08
M5 = os.path.join(S.DATA, "m5_cache")
AVGV = os.path.join(S.DATA, "intraday_avgvol.json")
SEEN = os.path.join(S.DATA, "intraday_seen.json")
RULE = dict(min_up=1.5, max_up=6.0, range_pos=0.7, vol_pace=2.0, min_value_cr=20)


def avg_volumes(kite, cfg):
    """{sym: (token, 20-day avg volume, 20-day avg value Rs)} from the daily cache - refreshed once a day."""
    try:
        c = json.load(open(AVGV))
        if c.get("day") == dt.date.today().isoformat() and all(len(v) >= 7 for v in c["v"].values()):  # rebuild older caches
            return c["v"]
    except (OSError, ValueError):
        pass
    out = {}
    start = dt.date.today() - dt.timedelta(days=330)
    for s, tok in S.universe(kite, cfg):
        try:
            B = S.daily(kite, s, tok, start)
        except Exception:
            continue
        B = [b for b in B if b["d"] < dt.date.today().isoformat()]
        c = [b["c"] for b in B]
        up = len(c) >= 221 and c[-1] > sum(c[-200:]) / 200 > sum(c[-220:-20]) / 200  # above a rising 200-day avg
        lv = (B[-1]["h"], max(b["h"] for b in B[-20:]), max(b["h"] for b in B[-250:])) if B else (0, 0, 0)  # resistance levels
        B = B[-20:]
        if len(B) >= 10:
            out[s] = (tok, sum(b["v"] for b in B) / len(B), sum(b["v"] * b["c"] for b in B) / len(B), up) + lv
    json.dump(dict(day=dt.date.today().isoformat(), v=out), open(AVGV, "w"))
    return out


def movers_now(kite, cfg, now=None):
    now = now or dt.datetime.now()
    av = avg_volumes(kite, cfg)
    syms = [s for s, v in av.items() if v[2] >= RULE["min_value_cr"] * 1e7]
    q = {}
    for k in range(0, len(syms), 450):
        try:
            q.update(kite.kc.quote(["NSE:" + s for s in syms[k:k + 450]]))
        except Exception as e:
            print("quote failed:", e)
    frac = max(S.vol_fraction(now.time()), 0.05)
    rows = []
    for s in syms:
        d = q.get("NSE:" + s) or {}
        ltp, o = d.get("last_price"), d.get("ohlc") or {}
        prev, hi, lo, vwap, vol = o.get("close"), o.get("high"), o.get("low"), d.get("average_price"), d.get("volume") or 0
        if not (ltp and prev and hi and lo and vwap):
            continue
        up = 100 * (ltp / prev - 1)
        pos = (ltp - lo) / (hi - lo) if hi > lo else 0
        pace = vol / frac / (av[s][1] or 1e18)
        if RULE["min_up"] <= up <= RULE["max_up"] and ltp > vwap and pos >= RULE["range_pos"] and pace >= RULE["vol_pace"]:
            entry = round(hi * 1.001, 2)
            stop = round(max(vwap, entry * 0.99), 2)
            rows.append(dict(s=s, trend=bool(av[s][3]) if len(av[s]) > 3 else None, ltp=ltp, up=up, pace=pace, vwap=vwap, hi=hi, entry=entry, stop=stop,
                             t1=round(entry * 1.01, 2), t2=round(entry * 1.02, 2), score=pace * up))
    rows.sort(key=lambda r: -r["score"])
    return rows


def movers_text(kite, cfg, rows, only_new=False):
    sec = {}
    try:
        import sectors
        im = sectors.industry_map()
        st_ = {r["label"]: r for r in sectors.status(kite, max_age_min=10)}
        for r in rows:
            lab = im.get(r["s"])
            if lab and lab in st_:
                sec[r["s"]] = f"{lab} {st_[lab]['d1']:+.1f}%"
    except Exception as e:
        print("sector info:", e)
    seen = set()
    if only_new:
        try:
            c = json.load(open(SEEN))
            seen = set(c["s"]) if c.get("day") == dt.date.today().isoformat() else set()
        except (OSError, ValueError):
            pass
        rows = [r for r in rows if r["s"] not in seen]
        json.dump(dict(day=dt.date.today().isoformat(), s=sorted(seen | {r["s"] for r in rows[:10]})), open(SEEN, "w"))
        if not rows:
            return ""
    out = [f"⚡ INTRADAY MOVERS {dt.datetime.now():%H:%M} - {len(rows)} shares: up 1.5-6%, above VWAP, near today's high, "
           "volume on pace 2x+"]
    for n, r in enumerate(rows[:10], 1):
        out.append(f"{n}. {r['s']} {r['ltp']:,.2f} ({r['up']:+.1f}%, vol {r['pace']:.1f}x)" + (f" | sector {sec[r['s']]}" if r["s"] in sec else "")
                   + (" | uptrend \u2705 (CNC ok)" if r.get("trend") else " | NO uptrend \u274c (skip for CNC)" if r.get("trend") is False else "")
                   + f"\n   BUY above {r['entry']:,.2f} (today's high) | stop {r['stop']:,.2f} ({100 * (r['stop'] / r['entry'] - 1):+.1f}%)"
                   f" | no fixed target: hold to 15:15 (tested best), or book at {r['t2']:,.2f} (+2%)")
    if not rows:
        out.append("none right now")
    out.append("CNC (delivery): buy only \u2705 uptrend names, NIFTY above its 50-day; hold with the SWING exits (stop 10-day low"
               " max 8%, sell on a close below the 21-EMA after day 5, 40 days) - tested NIFTY 500 7 yrs: +2.70%/trade, 40% win, ~17 days;"
               " +2%/-2% or +3%/-3% targets about 0% after 0.25% costs; 5-day hold +0.79%.")
    out.append("INTRADAY test (436 shares, 41 days): hold to 15:15 +0.11%/trade after costs, +2% target +0.08%, +1% target -0.02%;"
               " only 19/41 days positive - WEAK edge, watch or paper only. Only if the price breaks the BUY level in the next"
               " 30 min. Research only - the bot never places orders.")
    return "\n".join(out)


# ---------------- backtest ----------------
def m5(kite, sym, tok, days=95):
    """~95 days of 5-min bars, cached (refreshed once a day)."""
    os.makedirs(M5, exist_ok=True)
    p = os.path.join(M5, sym.replace("&", "_") + ".json")
    try:
        c = json.load(open(p))
        if c.get("day") == dt.date.today().isoformat():
            return c["b"]
    except (OSError, ValueError):
        pass
    to = dt.datetime.now()
    rows = kite.kc.historical_data(tok, to - dt.timedelta(days=days), to, "5minute")
    b = [(str(r["date"])[:16].replace("T", " "), r["open"], r["high"], r["low"], r["close"], r["volume"]) for r in rows]
    json.dump(dict(day=dt.date.today().isoformat(), b=b), open(p, "w"))
    time.sleep(0.35)
    return b


CHECKS = ("10:00", "10:30", "11:00", "11:30", "12:00", "13:00")
EXITS = [("target +1% / stop VWAP or -1%", 1.0, None), ("target +1.5% / stop VWAP or -1%", 1.5, None),
         ("target +2% / stop VWAP or -1%", 2.0, None), ("target +1% / stop -0.5%", 1.0, 0.5),
         ("no target, stop VWAP or -1%, sell 15:15", None, None)]


def day_trades(bars, prev_close, avgv, filt=True):
    """bars: one day's 5-min (t, o, h, l, c, v). Returns list of (check_time, {exit_name: ret%})."""
    out, done = [], False
    cum_pv = cum_v = 0.0
    hi, lo = -1e18, 1e18
    for k, (t, o, h, l, c, v) in enumerate(bars):
        cum_pv += (h + l + c) / 3 * v
        cum_v += v
        hi, lo = max(hi, h), min(lo, l)
        hm = t[11:16]
        end = (dt.datetime.strptime(hm, "%H:%M") + dt.timedelta(minutes=5)).strftime("%H:%M")  # bar close time
        if done or end not in CHECKS:
            continue
        vwap = cum_pv / cum_v if cum_v else c
        up = 100 * (c / prev_close - 1)
        pos = (c - lo) / (hi - lo) if hi > lo else 0
        pace = cum_v / max(S.vol_fraction(dt.time(int(end[:2]), int(end[3:]))), 0.05) / (avgv or 1e18)
        if filt and not (RULE["min_up"] <= up <= RULE["max_up"] and c > vwap and pos >= RULE["range_pos"] and pace >= RULE["vol_pace"]):
            continue
        entry_lvl = hi * 1.001
        j = next((x for x in range(k + 1, min(k + 7, len(bars))) if bars[x][2] >= entry_lvl), None)
        if j is None:
            continue
        entry = max(bars[j][1], entry_lvl)
        done = True
        res = {}
        for name, tgt, stp in EXITS:
            stop = entry * (1 - stp / 100) if stp else max(vwap, entry * 0.99)
            px = None
            for x in range(j, len(bars)):
                tt, oo, hh, ll, cc, _ = bars[x]
                if ll <= stop and (x > j or cc < entry):  # entry bar: stop only if it also closed below the entry (cautious)
                    px = min(oo, stop)
                    break
                if tgt and hh >= entry * (1 + tgt / 100) and not (x == j and oo < entry):
                    px = entry * (1 + tgt / 100)
                    break
                if tt[11:16] >= "15:10":
                    px = cc
                    break
            if px is None:
                px = bars[-1][4]
            res[name] = 100 * (px / entry - 1) - COST
        out.append((end, res))
    return out


def run_test(cfg, kite):
    av = avg_volumes(kite, cfg)
    syms = [(s, v[0]) for s, v in av.items() if v[2] >= RULE["min_value_cr"] * 1e7]
    res = {n: [] for n, _, _ in EXITS}
    base = {n: [] for n, _, _ in EXITS}
    by_time, by_day = {}, {}
    for n, (s, tok) in enumerate(syms, 1):
        try:
            bars = m5(kite, s, tok)
        except Exception as e:
            print("skip", s, e)
            continue
        days = {}
        for b in bars:
            days.setdefault(b[0][:10], []).append(b)
        keys = sorted(days)
        vols = [sum(x[5] for x in days[k]) for k in keys]
        for i in range(21, len(keys)):
            d = days[keys[i]]
            if len(d) < 60:
                continue
            prev_close, avgv = days[keys[i - 1]][-1][4], sum(vols[i - 20:i]) / 20
            for when, r in day_trades(d, prev_close, avgv):
                for name, v in r.items():
                    res[name].append(v)
                by_time.setdefault(when, []).append(r[EXITS[0][0]])
                by_day.setdefault(keys[i], []).append(r[EXITS[0][0]])
            for when, r in day_trades(d, prev_close, avgv, filt=False):
                for name, v in r.items():
                    base[name].append(v)
        if n % 50 == 0:
            print(f"  {n}/{len(syms)}")
    line = lambda name, R: (f"{name[:42]:42s} n={len(R):5d} win {100 * sum(x > 0 for x in R) / len(R):3.0f}% avg {st.mean(R):+.3f}% "
                            f"total {sum(R):+7.0f}%" if R else f"{name}: no trades")
    out = [f"⚡ INTRADAY MOVERS TEST - {len(syms)} liquid NIFTY 500 shares, last ~{len(by_day)} trading days of 5-min data",
           f"MOVER rule at {', '.join(CHECKS)}: up 1.5-6%, above VWAP, top 30% of the day's range, volume pace 2x+; buy on a",
           "break of today's high within 30 min; 0.08% costs; stop checked before target in the same bar (cautious).", "",
           "MOVERS:"] + [line(n_, R) for n_, R in res.items()] + \
          ["", "BASELINE (same entry - break of the day's high - on ANY liquid share, no mover filter):"] + \
          [line(n_, R) for n_, R in base.items()] + ["", "By check time (target +1% / stop VWAP or -1%):"] + \
          [f"  {t}  n={len(v):4d} avg {st.mean(v):+.3f}% win {100 * sum(x > 0 for x in v) / len(v):.0f}%" for t, v in sorted(by_time.items())]
    good = sum(1 for v in by_day.values() if st.mean(v) > 0)
    out += [f"Days with a positive average: {good}/{len(by_day)}",
            "", "Read: avg is per trade after costs. Below +0.10% is not worth the risk and effort. Research only - no orders."]
    return "\n".join(out)


WAIT_CONFIRM = [  # what the 15 minutes (3 five-min bars) after the mover signal must show before buying
    ("no wait: buy at the signal", None),
    ("15 min: price up 0.3%+ and above VWAP", "up"),
    ("15 min: no dip below the signal price", "nodip"),
    ("15 min: new day high", "newhigh"),
    ("15 min: up 0.3%+, no dip, volume rising", "strong"),
]
WAIT_EXITS = [("+1% target / stop -1%", 1.0, 1.0), ("+1.5% target / stop -1%", 1.5, 1.0), ("+2% target / stop -1%", 2.0, 1.0),
              ("+1% target / stop -0.75%", 1.0, 0.75), ("+2% target / stop -1.5%", 2.0, 1.5)]


def wait_trades(allbars, k0, sig_close, vwap, dayhigh, avg5v):
    """allbars: all 5-min bars of the stock (many days); k0 = index of the signal bar.
    Returns {confirm_name: {exit_name: (intraday_ret, cnc_ret)}} for each confirmation that passed."""
    day = allbars[k0][0][:10]
    w = allbars[k0 + 1:k0 + 4]
    if len(w) < 3 or any(b[0][:10] != day for b in w):
        return {}
    c3 = w[-1][4]
    ok = {"up": c3 >= sig_close * 1.003 and c3 > vwap,
          "nodip": min(b[3] for b in w) >= sig_close * 0.998,
          "newhigh": max(b[2] for b in w) > dayhigh,
          "strong": c3 >= sig_close * 1.003 and min(b[3] for b in w) >= sig_close * 0.998 and sum(b[5] for b in w) >= 3 * avg5v}
    out = {}
    for name, key in WAIT_CONFIRM:
        if key and not ok[key]:
            continue
        e_idx = k0 if key is None else k0 + 3
        entry = allbars[e_idx][4]
        res = {}
        for ename, tgt, stp in WAIT_EXITS:
            t_px, s_px = entry * (1 + tgt / 100), entry * (1 - stp / 100)
            intra = cnc = None
            days_seen = {day}
            for x in range(e_idx + 1, len(allbars)):
                tt, oo, hh, ll, cc, _ = allbars[x]
                d = tt[:10]
                if d != day and intra is None:
                    intra = 100 * (allbars[x - 1][4] / entry - 1) - COST  # squared off at the last bar of the signal day
                if d not in days_seen:
                    days_seen.add(d)
                    if len(days_seen) > 6:  # CNC: carried 5 more sessions without target or stop -> sell
                        cnc = 100 * (allbars[x - 1][4] / entry - 1) - S.COST
                        break
                if d == day and tt[11:16] >= "15:15" and intra is None:
                    intra = 100 * (oo / entry - 1) - COST  # square off at 15:15
                hit = None
                if ll <= s_px:
                    hit = min(oo, s_px)
                elif hh >= t_px:
                    hit = max(oo, t_px) if d != day else t_px
                if hit is not None:
                    r = 100 * (hit / entry - 1)
                    if intra is None and d == day and tt[11:16] < "15:15":
                        intra = r - COST
                    cnc = r - S.COST
                    break
            if cnc is not None:
                res[ename] = (intra if intra is not None else cnc, cnc)
        out[name] = res
    return out


def wait_test(cfg, kite):
    av = avg_volumes(kite, cfg)
    syms = [(s, v[0]) for s, v in av.items() if v[2] >= RULE["min_value_cr"] * 1e7]
    R = {}
    ndays = set()
    for n, (s, tok) in enumerate(syms, 1):
        try:
            bars = m5(kite, s, tok)
        except Exception as e:
            print("skip", s, e)
            continue
        idx_by_day = {}
        for k, b in enumerate(bars):
            idx_by_day.setdefault(b[0][:10], []).append(k)
        keys = sorted(idx_by_day)
        vols = [sum(bars[k][5] for k in idx_by_day[d]) for d in keys]
        for i in range(21, len(keys)):
            ks = idx_by_day[keys[i]]
            if len(ks) < 60:
                continue
            prev_close, avgv = bars[idx_by_day[keys[i - 1]][-1]][4], sum(vols[i - 20:i]) / 20
            avg5v = avgv / 75
            cum_pv = cum_v = 0.0
            hi, lo = -1e18, 1e18
            for k in ks:
                t, o, h, l, c, v = bars[k]
                cum_pv += (h + l + c) / 3 * v
                cum_v += v
                hi_before, hi, lo = hi, max(hi, h), min(lo, l)
                end = (dt.datetime.strptime(t[11:16], "%H:%M") + dt.timedelta(minutes=5)).strftime("%H:%M")
                if end not in CHECKS:
                    continue
                vwap = cum_pv / cum_v
                up = 100 * (c / prev_close - 1)
                pos = (c - lo) / (hi - lo) if hi > lo else 0
                pace = cum_v / max(S.vol_fraction(dt.time(int(end[:2]), int(end[3:]))), 0.05) / (avgv or 1e18)
                if not (RULE["min_up"] <= up <= RULE["max_up"] and c > vwap and pos >= RULE["range_pos"] and pace >= RULE["vol_pace"]):
                    continue
                ndays.add(keys[i])
                for cname, ex in wait_trades(bars, k, c, vwap, hi, avg5v).items():
                    for ename, (ri, rc) in ex.items():
                        R.setdefault((cname, ename), []).append((ri, rc, keys[i]))
                break  # first signal per stock per day
        if n % 50 == 0:
            print(f"  {n}/{len(syms)}")
    out = [f"\u23f1 MOVERS: WAIT 15 MIN, THEN BUY FOR +1-2% - {len(syms)} shares, {len(ndays)} days with signals (5-min data)",
           "Signal = mover rule at 10:00-13:00 (first per share per day). Entry = close 15 min later if the confirmation passed",
           "(or at the signal for 'no wait'). INTRADAY = square off 15:15 (0.08% costs); CNC = carry up to 5 more sessions until",
           "target or stop (0.25% costs). Stop is checked before target in the same bar (cautious).", ""]
    for cname, _ in WAIT_CONFIRM:
        out.append(cname + ":")
        for ename, _, _ in WAIT_EXITS:
            v = R.get((cname, ename), [])
            if not v:
                continue
            ri, rc = [x[0] for x in v], [x[1] for x in v]
            pos_days = {}
            for x in v:
                pos_days.setdefault(x[2], []).append(x[1])
            good = sum(1 for d in pos_days.values() if st.mean(d) > 0)
            out.append(f"  {ename:26s} n={len(v):4d} | INTRADAY win {100 * sum(x > 0 for x in ri) / len(ri):3.0f}% avg {st.mean(ri):+.3f}% "
                       f"| CNC win {100 * sum(x > 0 for x in rc) / len(rc):3.0f}% avg {st.mean(rc):+.3f}% | CNC days + {good}/{len(pos_days)}")
        out.append("")
    out.append("Worth it only if clearly above +0.10%/trade AND better than 'no wait'. Research only - the bot never places orders.")
    return "\n".join(out)



def vol_test(cfg, kite):
    """VOLUME SURGE: 3 five-min bars in a row with rising volume, each >= 1.5x the normal volume for that time of day
    (20-day average of the same bar) and together >= 2.5x, 3 green bars with rising closes, price above VWAP, day change
    +0.5% to +6%, 09:35-14:00. Then the same 15-min confirmations and +1-2% exits as /movertest wait.
    Compared with PRICE ONLY (the same price pattern without the volume rule)."""
    av = avg_volumes(kite, cfg)
    syms = [(s, v[0]) for s, v in av.items() if v[2] >= RULE["min_value_cr"] * 1e7]
    G = {"VOLUME SURGE + price up": {}, "PRICE UP ONLY (no volume rule)": {}}
    ndays = set()
    for n, (s, tok) in enumerate(syms, 1):
        try:
            bars = m5(kite, s, tok)
        except Exception as e:
            print("skip", s, e)
            continue
        idx_by_day = {}
        for k, b in enumerate(bars):
            idx_by_day.setdefault(b[0][:10], []).append(k)
        keys = sorted(idx_by_day)
        for i in range(21, len(keys)):
            ks = idx_by_day[keys[i]]
            if len(ks) < 60:
                continue
            prof = {}
            for d in keys[i - 20:i]:
                for k in idx_by_day[d]:
                    prof.setdefault(bars[k][0][11:16], []).append(bars[k][5])
            prof = {t: sum(v) / len(v) for t, v in prof.items() if len(v) >= 10}
            prev_close = bars[idx_by_day[keys[i - 1]][-1]][4]
            cum_pv = cum_v = 0.0
            hi = -1e18
            done = set()
            for j, k in enumerate(ks):
                t, o, h, l, c, v = bars[k]
                cum_pv += (h + l + c) / 3 * v
                cum_v += v
                hi = max(hi, h)
                hm = t[11:16]
                if j < 4 or not ("09:35" <= hm <= "14:00"):
                    continue
                w = [bars[x] for x in ks[j - 2:j + 1]]
                vwap = cum_pv / cum_v
                up = 100 * (c / prev_close - 1)
                price_ok = (all(b[4] > b[1] for b in w) and w[0][4] < w[1][4] < w[2][4] and c > vwap and 0.5 <= up <= 6)
                if not price_ok:
                    continue
                pv = [prof.get(b[0][11:16]) for b in w]
                vol_ok = (None not in pv and w[0][5] < w[1][5] < w[2][5] and all(b[5] >= 1.5 * p for b, p in zip(w, pv))
                          and sum(b[5] for b in w) >= 2.5 * sum(pv))
                avg5v = sum(p for p in pv if p) / max(1, sum(1 for p in pv if p))
                for g, ok in (("VOLUME SURGE + price up", vol_ok), ("PRICE UP ONLY (no volume rule)", True)):
                    if not ok or g in done:
                        continue
                    done.add(g)
                    ndays.add(keys[i])
                    for cname, ex in wait_trades(bars, k, c, vwap, hi, avg5v).items():
                        for ename, (ri, rc) in ex.items():
                            G[g].setdefault((cname, ename), []).append((ri, rc, keys[i], hm))
        if n % 50 == 0:
            print(f"  {n}/{len(syms)}")
    out = [f"\U0001f4c8 VOLUME SURGE TEST - {len(syms)} liquid NIFTY 500 shares, {len(ndays)} days with signals (5-min data)",
           "VOLUME SURGE = 3 five-min bars: rising volume, each 1.5x+ the normal for that time (2.5x+ together), 3 green bars with",
           "rising closes, above VWAP, day +0.5% to +6%, 09:35-14:00; first signal per share per day. Then wait-15-min confirmations",
           "and +1-2% exits. INTRADAY = out by 15:15 (0.08%); CNC = carry up to 5 sessions (0.25%). News is NOT in this test.", ""]
    for g, R in G.items():
        out.append(f"== {g} ==")
        for cname, _ in WAIT_CONFIRM:
            rows = []
            for ename, _, _ in WAIT_EXITS:
                v = R.get((cname, ename), [])
                if not v:
                    continue
                ri, rc = [x[0] for x in v], [x[1] for x in v]
                rows.append(f"  {ename:26s} n={len(v):5d} | INTRADAY win {100 * sum(x > 0 for x in ri) / len(ri):3.0f}% avg {st.mean(ri):+.3f}% "
                            f"| CNC win {100 * sum(x > 0 for x in rc) / len(rc):3.0f}% avg {st.mean(rc):+.3f}%")
            if rows:
                out += [cname + ":"] + rows
        best = R.get(("no wait: buy at the signal", "+1% target / stop -1%"), [])
        if best:
            by_t = {}
            for x in best:
                by_t.setdefault(x[3][:2], []).append(x[0])
            out.append("  by hour (no wait, +1%/-1%, intraday): " + " | ".join(f"{h}h n={len(v)} {st.mean(v):+.2f}%" for h, v in sorted(by_t.items())))
        out.append("")
    out.append("Worth it only if VOLUME SURGE is clearly above +0.10%/trade AND better than PRICE UP ONLY. Research only - no orders.")
    return "\n".join(out)


M1 = os.path.join(S.DATA, "m1_cache")


def m1(kite, sym, tok, days=30):
    """~30 days of 1-minute bars (Kite allows 60 per call), cached for the day."""
    os.makedirs(M1, exist_ok=True)
    p = os.path.join(M1, sym.replace("&", "_") + ".json")
    try:
        c = json.load(open(p))
        if c.get("day") == dt.date.today().isoformat():
            return c["b"]
    except (OSError, ValueError):
        pass
    to = dt.datetime.now()
    rows = kite.kc.historical_data(tok, to - dt.timedelta(days=days), to, "minute")
    b = [(str(r["date"])[:16].replace("T", " "), r["open"], r["high"], r["low"], r["close"], r["volume"]) for r in rows]
    json.dump(dict(day=dt.date.today().isoformat(), b=b), open(p, "w"))
    time.sleep(0.35)
    return b


TRAILS = [("trail 1% from the top", 1.0), ("trail 1.5% from the top", 1.5), ("trail 2% from the top", 2.0)]
MWAIT = [("no wait: buy at the signal", 0), ("wait 5 min: higher and no dip", 5)]


def trail_exit(bars, e_idx, entry, trail, day):
    """Trailing stop from the highest price since entry (starts at entry - trail%).
    Returns (intraday_ret, cnc_ret, cnc_minutes). Intraday: out by 15:15. CNC: trail runs on, max 10 sessions."""
    peak, intra, seen = entry, None, {day}
    for x in range(e_idx + 1, len(bars)):
        t, o, h, l, c, _ = bars[x]
        d = t[:10]
        if d != day and intra is None:
            intra = 100 * (bars[x - 1][4] / entry - 1) - COST
        if d not in seen:
            seen.add(d)
            if len(seen) > 11:
                return intra, 100 * (bars[x - 1][4] / entry - 1) - S.COST, x - e_idx
        if d == day and t[11:16] >= "15:15" and intra is None:
            intra = 100 * (o / entry - 1) - COST
        stop = peak * (1 - trail / 100)
        if l <= stop:
            px = min(o, stop)
            if intra is None:
                intra = 100 * (px / entry - 1) - COST
            return intra, 100 * (px / entry - 1) - S.COST, x - e_idx
        peak = max(peak, h)
    last = bars[-1][4]  # still open when the data ends: valued at the last price
    return (intra if intra is not None else 100 * (last / entry - 1) - COST), 100 * (last / entry - 1) - S.COST, len(bars) - 1 - e_idx


def minute_test(cfg, kite, top=200):
    """BUYING PRESSURE on 1-minute bars: mover (day +1% to +6%, above VWAP) and in the last 5 minutes at least 4 green
    candles, closes rising, the last 3 volumes rising and 5-min volume >= 3x normal (daily avg / 375 per minute).
    Optional 5-min wait: higher than the signal and never below it. Exit: trailing stop 1 / 1.5 / 2% from the highest
    price (intraday: out by 15:15, 0.08%; CNC: trail continues up to 10 sessions, 0.25%). Baseline: mover only."""
    av = avg_volumes(kite, cfg)
    syms = sorted(((s, v) for s, v in av.items() if v[2] >= RULE["min_value_cr"] * 1e7), key=lambda x: -x[1][2])[:top]
    G = {"BUYING PRESSURE (1-min)": {}, "MOVER ONLY (no pressure rule)": {}}
    ndays = set()
    for n, (s, v) in enumerate(syms, 1):
        tok, avgv = v[0], v[1]
        try:
            bars = m1(kite, s, tok)
        except Exception as e:
            print("skip", s, e)
            continue
        per_min = avgv / 375 or 1
        idx = {}
        for k, b in enumerate(bars):
            idx.setdefault(b[0][:10], []).append(k)
        keys = sorted(idx)
        for i in range(1, len(keys)):
            ks = idx[keys[i]]
            if len(ks) < 300:
                continue
            day, prev_close = keys[i], bars[idx[keys[i - 1]][-1]][4]
            cum_pv = cum_v = 0.0
            done = set()
            for j, k in enumerate(ks):
                t, o, h, l, c, vol = bars[k]
                cum_pv += (h + l + c) / 3 * vol
                cum_v += vol
                hm = t[11:16]
                if j < 6 or not ("09:20" <= hm <= "14:30"):
                    continue
                up = 100 * (c / prev_close - 1)
                if not (1.0 <= up <= 6.0 and c > cum_pv / cum_v):
                    continue
                w = [bars[x] for x in ks[j - 4:j + 1]]
                press = (sum(b[4] > b[1] for b in w) >= 4 and all(w[x][4] >= w[x - 1][4] for x in range(1, 5)) and w[4][4] > w[0][4]
                         and w[2][5] < w[3][5] < w[4][5] and sum(b[5] for b in w) >= 3 * 5 * per_min)
                for g, ok in (("BUYING PRESSURE (1-min)", press), ("MOVER ONLY (no pressure rule)", True)):
                    if not ok or g in done:
                        continue
                    done.add(g)
                    ndays.add(day)
                    for wname, wn in MWAIT:
                        e_idx = k + wn
                        if e_idx >= len(bars) or bars[e_idx][0][:10] != day:
                            continue
                        if wn:
                            ww = bars[k + 1:k + wn + 1]
                            if not (bars[e_idx][4] > c and min(b[3] for b in ww) >= c):
                                continue
                        entry = bars[e_idx][4]
                        for tname, tr in TRAILS:
                            ri, rc, mins = trail_exit(bars, e_idx, entry, tr, day)
                            if ri is not None and rc is not None:
                                G[g].setdefault((wname, tname), []).append((ri, rc, hm, day))
        if n % 25 == 0:
            print(f"  {n}/{len(syms)}")
    out = [f"\u23f1 1-MINUTE BUYING PRESSURE TEST - top {len(syms)} liquid NIFTY 500 shares, {len(ndays)} days (1-min data, ~30 days)",
           "Signal 09:20-14:30 (first per share per day): day +1% to +6%, above VWAP, last 5 min: 4+ green candles, closes rising,",
           "last 3 volumes rising, 5-min volume 3x+ normal. Exit: trailing stop from the top. INTRADAY out by 15:15 (0.08%);",
           "CNC: trail keeps running up to 10 sessions (0.25%). Buy/sell order volume is not in Kite's history (live only).", ""]
    for g, R in G.items():
        out.append(f"== {g} ==")
        for wname, _ in MWAIT:
            for tname, _ in TRAILS:
                v = R.get((wname, tname), [])
                if not v:
                    continue
                ri, rc = [x[0] for x in v], [x[1] for x in v]
                dd = {}
                for x in v:
                    dd.setdefault(x[3], []).append(x[0])
                out.append(f"  {wname[:30]:30s} {tname:24s} n={len(v):5d} | INTRADAY win {100 * sum(x > 0 for x in ri) / len(ri):3.0f}% "
                           f"avg {st.mean(ri):+.3f}% days+ {sum(1 for q in dd.values() if st.mean(q) > 0)}/{len(dd)} | "
                           f"CNC win {100 * sum(x > 0 for x in rc) / len(rc):3.0f}% avg {st.mean(rc):+.3f}%")
        out.append("")
    out.append("Worth it only if BUYING PRESSURE is clearly above +0.10%/trade AND better than MOVER ONLY. Research only - no orders.")
    return "\n".join(out)


def _rsi(c, n=14):
    out, g, l = [None] * len(c), 0.0, 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n
        l = (l * (n - 1) + max(-d, 0)) / n
        if i >= n:
            out[i] = 100.0 if l == 0 else 100 - 100 / (1 + g / l)
    return out


def _stoch(h, l, c, n=14, k=3, d=3):
    raw = [None] * len(c)
    for i in range(n - 1, len(c)):
        hh, ll = max(h[i - n + 1:i + 1]), min(l[i - n + 1:i + 1])
        raw[i] = 100 * (c[i] - ll) / (hh - ll) if hh > ll else 50.0
    def sma(x, m):
        o = [None] * len(x)
        for i in range(len(x)):
            w = x[i - m + 1:i + 1] if i >= m - 1 else []
            if len(w) == m and None not in w:
                o[i] = sum(w) / m
        return o
    K = sma(raw, k)
    return K, sma(K, d)


STOCH_GROUPS = [("RSI>50 + %K crosses %D from below 20", 50, 20), ("RSI>50 + %K crosses %D from below 30", 50, 30),
                ("RSI>50 + any %K/%D cross below 50", 50, 50), ("NO RSI filter + cross from below 20", 0, 20)]
STOCH_TARGETS = (1.0, 1.5, 2.0)


def day_kinds(kite, cfg, days=90):
    """{date: CALL / PUT / MIXED} like the options bot: index rule (yesterday's NIFTY close vs its 20-day avg) and
    breadth rule (weighted % of regime.STOCKS above their 20-day avg, yesterday; PUT below rg_breadth_put = 50)."""
    import regime
    n = int(cfg.get("rg_sma_days", 20))
    start = dt.date.today() - dt.timedelta(days=days + 60)
    NB = S.daily(kite, "NIFTY_50_INDEX", S.NIFTY_TOKEN, start)
    stocks = {}
    for sym, (tok, w) in regime.STOCKS.items():
        try:
            stocks[sym] = (S.daily(kite, sym, int(tok), start), w)
        except Exception as e:
            print("breadth data", sym, e)
    out = {}
    for k in range(n, len(NB)):
        d = NB[k]["d"]
        prev = [b["c"] for b in NB[k - n:k]]
        idx = "PUT" if prev[-1] < sum(prev) / n else "CALL"
        tot = up = 0.0
        for B, w in stocks.values():
            c = [b["c"] for b in B if b["d"] < d][-n:]
            if len(c) == n:
                tot += w
                up += w if c[-1] > sum(c) / n else 0
        br = "PUT" if tot and 100 * up / tot < float(cfg.get("rg_breadth_put", 50)) else "CALL"
        out[d] = idx if idx == br else "MIXED"
    return out


def stoch_test(cfg, kite, lo=100.0, hi=150.0):
    """Shares priced Rs lo-hi in NIFTY 500 (Rs 5 cr+/day), 1-minute chart, 09:20-14:45: RSI(14) > 50 and Stochastic
    (14,3,3) %K crosses above %D while %K was below the level -> buy at that close. Sell at +1 / +1.5 / +2%, stop -1%,
    else at 15:15. One trade at a time per share. 0.08% costs (intraday)."""
    av = avg_volumes(kite, cfg)
    syms = []
    for s, v in av.items():
        px = v[2] / (v[1] or 1e18)  # average traded price over 20 days
        if v[2] >= 5e7 and lo * 0.85 <= px <= hi * 1.15:
            syms.append((s, v[0]))
    R, days = {}, set()
    try:
        kinds = day_kinds(kite, cfg)
    except Exception as e:
        print("day kinds failed:", e)
        kinds = {}
    for n, (s, tok) in enumerate(syms, 1):
        try:
            bars = m1(kite, s, tok)
        except Exception as e:
            print("skip", s, e)
            continue
        if len(bars) < 500:
            continue
        H, L, C = [b[2] for b in bars], [b[3] for b in bars], [b[4] for b in bars]
        rsi = _rsi(C)
        K, D = _stoch(H, L, C)
        for gname, rmin, lvl in STOCH_GROUPS:
            for tgt in STOCH_TARGETS:
                busy = -1
                for i in range(30, len(bars) - 1):
                    t = bars[i][0]
                    if i <= busy or not ("09:20" <= t[11:16] <= "14:45") or not (lo <= C[i] <= hi):
                        continue
                    if None in (K[i], D[i], K[i - 1], D[i - 1], rsi[i]):
                        continue
                    if not (K[i - 1] <= D[i - 1] and K[i] > D[i] and K[i - 1] < lvl and rsi[i] > rmin):
                        continue
                    entry, day = C[i], t[:10]
                    px, why, j = None, None, i
                    for j in range(i + 1, len(bars)):
                        tt, oo, hh, ll, cc, _ = bars[j]
                        if tt[:10] != day or tt[11:16] >= "15:15":
                            px, why = (oo if tt[:10] == day else bars[j - 1][4]), "15:15"
                            break
                        if ll <= entry * 0.99:
                            px, why = min(oo, entry * 0.99), "stop"
                            break
                        if hh >= entry * (1 + tgt / 100):
                            px, why = max(oo, entry * (1 + tgt / 100)), "target"
                            break
                    if px is None:
                        break
                    busy = j
                    days.add(day)
                    R.setdefault((gname, tgt), []).append((100 * (px / entry - 1) - COST, why, day, j - i, kinds.get(day, "?")))
        if n % 10 == 0:
            print(f"  {n}/{len(syms)}")
    out = [f"\U0001f4c9 STOCHASTIC 1-MIN TEST - {len(syms)} NIFTY 500 shares priced ~Rs {lo:.0f}-{hi:.0f}, {len(days)} days of 1-min data",
           "Buy when %K crosses above %D (Stoch 14,3,3) on the 1-minute chart, 09:20-14:45; sell at the target, stop -1%,",
           "else 15:15. One trade at a time per share. 0.08% costs. Stop checked before target in the same bar (cautious).",
           "Split by the options bot's day type (decided before the open): CALL = NIFTY above its 20-day avg AND breadth >= 50%.", ""]
    for gname, _, _ in STOCH_GROUPS:
        out.append(gname + ":")
        for tgt in STOCH_TARGETS:
            v = R.get((gname, tgt), [])
            if not v:
                continue
            r = [x[0] for x in v]
            dd = {}
            for x in v:
                dd.setdefault(x[2], []).append(x[0])
            out.append(f"  target +{tgt:g}%: n={len(v):5d} ({len(v) / max(1, len(dd)):.0f}/day) win {100 * sum(x > 0 for x in r) / len(r):3.0f}% "
                       f"avg {st.mean(r):+.3f}% | target {100 * sum(x[1] == 'target' for x in v) / len(v):.0f}% stop "
                       f"{100 * sum(x[1] == 'stop' for x in v) / len(v):.0f}% 15:15 {100 * sum(x[1] == '15:15' for x in v) / len(v):.0f}% "
                       f"| avg {st.mean(x[3] for x in v):.0f} min | days + {sum(1 for q in dd.values() if st.mean(q) > 0)}/{len(dd)}")
            for kd in ("CALL", "PUT", "MIXED"):
                w = [x for x in v if x[4] == kd]
                if w:
                    rk = [x[0] for x in w]
                    dk = {}
                    for x in w:
                        dk.setdefault(x[2], []).append(x[0])
                    out.append(f"      on {kd:5s} days ({len(dk)}): n={len(w):4d} win {100 * sum(x > 0 for x in rk) / len(rk):3.0f}% "
                               f"avg {st.mean(rk):+.3f}% | target {100 * sum(x[1] == 'target' for x in w) / len(w):.0f}% "
                               f"stop {100 * sum(x[1] == 'stop' for x in w) / len(w):.0f}% | days + {sum(1 for q in dk.values() if st.mean(q) > 0)}/{len(dk)}")
        out.append("")
    out.append("Worth it only if clearly above +0.10%/trade after costs, with more positive days than negative. Research only - no orders.")
    return "\n".join(out)

CNC_EXITS = [("next day close", dict(n=1)), ("3 days", dict(n=3)), ("5 days", dict(n=5)),
             ("+2% target / -2% stop, max 5 days", dict(t=2, s=2, n=5)), ("+3% / -3%, max 10 days", dict(t=3, s=3, n=10)),
             ("+5% / -3%, max 15 days", dict(t=5, s=3, n=15)), ("SWING exits (10-day low max 8%, 21-EMA after day 5, 40 days)", dict(swing=True))]


def cnc_test(cfg, kite, years=7):
    """Mover day (daily proxy: up 1.5-6%, close in top 30% of the range, close above (H+L+C)/3, volume 2x 50-day avg),
    bought at the close as CNC (0.25% costs), sold different ways."""
    data = S.load_all(kite, years, cfg)
    NB = S.daily(kite, "NIFTY_50_INDEX", S.NIFTY_TOKEN, dt.date.today() - dt.timedelta(days=int(years * 365.25) + 120))
    nc = [b["c"] for b in NB]
    nm = S.sma(nc, 50)
    nok = {b["d"]: (nm[k] is not None and nc[k] > nm[k]) for k, b in enumerate(NB)}
    R = {}
    for s, B in data.items():
        F = S.features(B)
        f = F["f"]
        last = -9
        for i in range(261, len(B) - 1):
            b, p = B[i], B[i - 1]["c"]
            up = 100 * (b["c"] / p - 1)
            pos = (b["c"] - b["l"]) / (b["h"] - b["l"]) if b["h"] > b["l"] else 0
            if i - last < 3 or not (1.5 <= up <= 6 and pos >= 0.7 and b["c"] > (b["h"] + b["l"] + b["c"]) / 3
                                    and b["v"] >= 2 * (f["v50"][i] or 1e18)):
                continue
            last = i
            groups = ["ALL movers"] + (["uptrend"] if F["D"][i] else ["DOWNtrend"]) + (["uptrend + NIFTY>50d"] if F["D"][i] and nok.get(b["d"]) else [])
            e = b["c"]
            for name, h in CNC_EXITS:
                r = None
                if h.get("swing"):
                    stop = S.initial_stop(B, i)
                    for j in range(i + 1, min(i + 41, len(B))):
                        if B[j]["l"] <= stop:
                            r = (100 * (min(B[j]["o"], stop) / e - 1) - S.COST, j - i)
                            break
                        if j - i > 5 and f["e21"][j] is not None and B[j]["c"] < f["e21"][j]:
                            r = (100 * (B[j]["c"] / e - 1) - S.COST, j - i)
                            break
                    if r is None and i + 40 < len(B):
                        r = (100 * (B[i + 40]["c"] / e - 1) - S.COST, 40)
                else:
                    for j in range(i + 1, min(i + h["n"] + 1, len(B))):
                        if h.get("s") and B[j]["l"] <= e * (1 - h["s"] / 100):
                            r = (100 * (min(B[j]["o"], e * (1 - h["s"] / 100)) / e - 1) - S.COST, j - i)
                            break
                        if h.get("t") and B[j]["h"] >= e * (1 + h["t"] / 100):
                            r = (100 * (max(B[j]["o"], e * (1 + h["t"] / 100)) / e - 1) - S.COST, j - i)
                            break
                    if r is None and i + h["n"] < len(B):
                        r = (100 * (B[i + h["n"]]["c"] / e - 1) - S.COST, h["n"])
                if r:
                    for g in groups:
                        R.setdefault(g, {}).setdefault(name, []).append(r)
    out = [f"\U0001f4e6 CNC MOVERS TEST - {len(data)} NIFTY 500 shares, {years} years (daily data): mover day bought at the close as CNC,"
           " 0.25% costs, one signal per share per 3 days"]
    for g in ("ALL movers", "uptrend", "uptrend + NIFTY>50d", "DOWNtrend"):
        if g not in R:
            continue
        out += ["", g + ":"]
        for name, _ in CNC_EXITS:
            v = R[g].get(name, [])
            if v:
                r = [x[0] for x in v]
                out.append(f"  {name[:58]:58s} n={len(r):5d} win {100 * sum(x > 0 for x in r) / len(r):3.0f}% avg {st.mean(r):+.2f}% "
                           f"days {st.mean(x[1] for x in v):4.1f}")
    out.append("\nResearch only - the bot never places orders.")
    return "\n".join(out)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    mode = sys.argv[1] if len(sys.argv) > 1 else "now"
    cfg = S.load_cfg()
    kite = S.Kite(cfg)
    if not kite.logged_in():
        S.tg_send(cfg, "Intraday movers: Kite not logged in - send /login first.")
        return
    try:
        if mode == "test":
            text = run_test(cfg, kite)
        elif mode == "cnc":
            text = cnc_test(cfg, kite)
        elif mode == "wait":
            text = wait_test(cfg, kite)
        elif mode == "volume":
            text = vol_test(cfg, kite)
        elif mode == "minute":
            text = minute_test(cfg, kite)
        elif mode == "stoch":
            text = stoch_test(cfg, kite)
        else:
            text = movers_text(kite, cfg, movers_now(kite, cfg), only_new=(mode == "auto"))
        if text:
            S.tg_send(cfg, text)
            if mode == "auto" and cfg.get("whatsapp_alerts"):
                import notify
                notify.whatsapp(cfg, text.split("\n")[0] + "\n" + "\n".join(x for x in text.split("\n")[1:7] if x[:1].isdigit()))
        print(text)
    except Exception as e:
        print("intraday failed:", e)
        S.tg_send(cfg, f"Intraday movers {mode} failed: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
