#!/usr/bin/env python3
"""BIG MOVE finder: which conditions come BEFORE a +20-30% move in 3-4 months? (NIFTY 500, about 7 years)

  /bigtest  -> test (PC, 10-20 min the first time; uses the swing data cache)
  /bigmove  -> today's candidates with the conditions that tested best (ranked)

TEST: every 5th trading day, for every liquid NIFTY 500 stock (today's list), the conditions on that day are
recorded (no look-ahead), then what happened in the next 80 trading days (~4 months):
  - return after 60 and 80 trading days, share of cases with >= +20% and >= +30% after 80 days
  - "+20% first": price touched +20% before it touched -10% (a practical buy-with-stop view)
Each condition (and combination) is compared with the BASELINE = all stock-days. A condition is useful only if its
hit rates are clearly above the baseline in both halves of the period.
Uses today's NIFTY 500 list, so stocks that dropped out are missing: all numbers look better than reality, but the
comparison against the baseline is fair. Research only - the bot never places orders.
"""
import datetime as dt
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as S  # noqa: E402

YEARS, STEP, H = 7, 5, 80


def conditions(B, F, i, rs, nok):
    """Flags for stock bars B at index i. rs = 6-month return percentile in the universe that day (0-100)."""
    f, c = F["f"], B[i]["c"]
    hi52 = max(b["h"] for b in B[i - 251:i + 1])
    if "cmax" not in F:  # running highest high (all history in the cache, ~7 years)
        m, cm = 0.0, []
        for b in B:
            cm.append(m)
            m = max(m, b["h"])
        F["cmax"] = cm
    hi_prev = F["cmax"][i]  # highest high before today
    s200 = f["s200"][i]
    up = bool(s200 and c > s200 and s200 > (f["s200"][i - 20] or s200))
    near10 = c >= 0.90 * hi52
    near5 = c >= 0.95 * hi52
    vol = B[i]["v"] / (f["v50"][i] or 1e18)
    r63 = 100 * (c / B[i - 63]["c"] - 1)
    ath = c > hi_prev and vol >= 1.5
    d = {
        "uptrend (price above rising 200-day)": up,
        "strict trend (50>150>200, near 52w high)": bool(F["DS"][i]),
        "within 10% of 52-week high": near10,
        "within 5% of 52-week high": near5,
        "RS top 20% (6-month return vs all)": rs is not None and rs >= 80,
        "RS top 10%": rs is not None and rs >= 90,
        "already +20% in 3 months (momentum)": r63 >= 20,
        "breakout today (20-day high, 1.5x vol)": bool(F["E"][i]),
        "ALL-TIME-HIGH close on 1.5x vol": ath,
        "tight base (VCP)": bool(S.early_vcp(B, F, i)),
        "monthly trend up (monthly RSI>55)": bool(F["M"][i]),
        "NIFTY above 50-day": bool(nok),
    }
    d["LEADER: uptrend + RS top 20% + within 10% of 52w high"] = up and d["RS top 20% (6-month return vs all)"] and near10
    d["LEADER + breakout today"] = d["LEADER: uptrend + RS top 20% + within 10% of 52w high"] and d["breakout today (20-day high, 1.5x vol)"]
    d["LEADER + ATH close on volume"] = d["LEADER: uptrend + RS top 20% + within 10% of 52w high"] and ath
    d["LEADER + VCP"] = d["LEADER: uptrend + RS top 20% + within 10% of 52w high"] and d["tight base (VCP)"]
    d["LEADER + NIFTY above 50-day"] = d["LEADER: uptrend + RS top 20% + within 10% of 52w high"] and bool(nok)
    d["RS top 10% + ATH close on volume"] = d["RS top 10%"] and ath
    d["strict trend + RS top 20% + breakout today"] = d["strict trend (50>150>200, near 52w high)"] and d["RS top 20% (6-month return vs all)"] and d["breakout today (20-day high, 1.5x vol)"]
    return d


def outcome(B, i):
    c = B[i]["c"]
    r60 = 100 * (B[i + 60]["c"] / c - 1)
    r80 = 100 * (B[i + H]["c"] / c - 1)
    first = 0
    for b in B[i + 1:i + H + 1]:
        if b["l"] <= c * 0.90:
            first = -1
            break
        if b["h"] >= c * 1.20:
            first = 1
            break
    return r60, r80, first


EXITS = [
    ("A target +20% / stop -10%, max 80 days", dict(tgt=20, stop=10, maxd=80)),
    ("B target +30% / stop -10%, max 80 days", dict(tgt=30, stop=10, maxd=80)),
    ("C target +20% / stop -8%, max 80 days", dict(tgt=20, stop=8, maxd=80)),
    ("D swing exits (10-day low max 8%, 21-EMA after day 5, 40 days)", dict(swing=True)),
    ("E trend ride: stop -10%, sell on a close below the 50-day avg, max 120 days", dict(stop=10, ma50=True, maxd=120)),
    ("F trail: stop -10%; after +10% sell on a close 10% under the highest close, max 120 days", dict(stop=10, trail=10, maxd=120)),
    ("G hold 80 days with a -10% stop", dict(stop=10, maxd=80)),
]


def is_entry(B, F, i, rs, nok):
    """ENTRY TODAY setup: uptrend + RS top 20% + breakout (20-day high on 1.5x vol, includes all-time-high closes)."""
    if not F["E"][i]:
        return False
    f, c = F["f"], B[i]["c"]
    s200 = f["s200"][i]
    return bool(s200 and c > s200 and s200 > (f["s200"][i - 20] or s200) and rs is not None and rs >= 80)


def exit_trade(B, F, i, how):
    """(return %, days) or None if the trade is still open at the end of the data."""
    c0, f = B[i]["c"], F["f"]
    if how.get("swing"):
        stop = S.initial_stop(B, i)
        for j in range(i + 1, min(i + 41, len(B))):
            if B[j]["l"] <= stop:
                return 100 * (min(B[j]["o"], stop) / c0 - 1) - S.COST, j - i
            if j - i > 5 and f["e21"][j] is not None and B[j]["c"] < f["e21"][j]:
                return 100 * (B[j]["c"] / c0 - 1) - S.COST, j - i
        return (100 * (B[i + 40]["c"] / c0 - 1) - S.COST, 40) if i + 40 < len(B) else None
    stop = c0 * (1 - how["stop"] / 100)
    tgt = c0 * (1 + how["tgt"] / 100) if how.get("tgt") else None
    peak = c0
    for j in range(i + 1, min(i + how["maxd"] + 1, len(B))):
        b = B[j]
        if b["l"] <= stop:
            return 100 * (min(b["o"], stop) / c0 - 1) - S.COST, j - i
        if tgt and b["h"] >= tgt:
            return 100 * (max(b["o"], tgt) / c0 - 1) - S.COST, j - i
        if how.get("ma50") and f["s50"][j] is not None and b["c"] < f["s50"][j]:
            return 100 * (b["c"] / c0 - 1) - S.COST, j - i
        peak = max(peak, b["c"])
        if how.get("trail") and peak >= c0 * 1.10 and b["c"] <= peak * (1 - how["trail"] / 100):
            return 100 * (b["c"] / c0 - 1) - S.COST, j - i
    j = i + how["maxd"]
    return (100 * (B[j]["c"] / c0 - 1) - S.COST, how["maxd"]) if j < len(B) else None


def exits_test(data, rs, nok):
    """Same ENTRY TODAY signals, different ways to sell. One signal per stock per 10 days."""
    res = {name: [] for name, _ in EXITS}
    for s, B in data.items():
        F = S.features(B)
        last = -99
        for i in range(260, len(B) - 1):
            if i - last < 10 or not is_entry(B, F, i, rs.get(B[i]["d"], {}).get(s), nok.get(B[i]["d"])):
                continue
            last = i
            for name, how in EXITS:
                r = exit_trade(B, F, i, how)
                if r:
                    res[name].append((r[0], r[1], B[i]["d"][:4], bool(nok.get(B[i]["d"]))))
    out = ["", "\U0001f6aa HOW TO SELL a big-move entry (uptrend + RS top 20% + breakout on 1.5x vol, bought at the close):"]
    for name, R in res.items():
        if not R:
            continue
        r = [x[0] for x in R]
        d = st.mean(x[1] for x in R)
        yrs = {}
        for x in R:
            yrs.setdefault(x[2], []).append(x[0])
        worst = min(yrs.items(), key=lambda kv: st.mean(kv[1]))
        nk = [x[0] for x in R if x[3]]
        out.append(f"{name[:70]:70s} n={len(r)} win {100 * sum(v > 0 for v in r) / len(r):.0f}% avg {st.mean(r):+.2f}% "
                   f"days {d:.0f} per-day {st.mean(r) / d:+.3f}% | NIFTY>50d {st.mean(nk) if nk else 0:+.2f}% | "
                   f"worst year {worst[0]} {st.mean(worst[1]):+.1f}%")
    return out, res


def rs_table(data):
    """{date: {stock: percentile of 6-month return}}"""
    by = {}
    for s, B in data.items():
        for i in range(126, len(B)):
            by.setdefault(B[i]["d"], []).append((100 * (B[i]["c"] / B[i - 126]["c"] - 1), s))
    out = {}
    for d, lst in by.items():
        lst.sort()
        n = len(lst)
        out[d] = {s: 100 * k / max(1, n - 1) for k, (_, s) in enumerate(lst)} if n >= 20 else {}
    return out


def nifty_ok(kite):
    NB = S.daily(kite, "NIFTY_50_INDEX", S.NIFTY_TOKEN, dt.date.today() - dt.timedelta(days=int(YEARS * 365.25) + 150))
    nc = [b["c"] for b in NB]
    nm = S.sma(nc, 50)
    return {b["d"]: (nm[k] is not None and nc[k] > nm[k]) for k, b in enumerate(NB)}


def run_test(cfg, kite):
    data = S.load_all(kite, YEARS, cfg)
    rs = rs_table(data)
    nok = nifty_ok(kite)
    agg, mid = {}, None
    dates = sorted({b["d"] for B in data.values() for b in B})
    mid = dates[len(dates) // 2] if dates else "2023-01-01"
    rows = []
    for s, B in data.items():
        F = S.features(B)
        for i in range(260, len(B) - H - 1, STEP):
            d = conditions(B, F, i, rs.get(B[i]["d"], {}).get(s), nok.get(B[i]["d"]))
            r60, r80, first = outcome(B, i)
            half = 0 if B[i]["d"] < mid else 1
            for name, ok in [("BASELINE (all stock-days)", True)] + list(d.items()):
                if ok:
                    a = agg.setdefault(name, [[], []])
                    a[half].append((r60, r80, first))
            if d["LEADER + breakout today"] or d["LEADER + ATH close on volume"]:
                rows.append(dict(stock=s, day=B[i]["d"], close=B[i]["c"], r60=round(r60, 1), r80=round(r80, 1),
                                 first={1: "+20% first", -1: "-10% first", 0: "neither"}[first],
                                 ath=d["LEADER + ATH close on volume"]))

    def line(name, xs):
        if not xs:
            return None
        r80 = [x[1] for x in xs]
        return dict(name=name, n=len(xs), p20=100 * sum(v >= 20 for v in r80) / len(r80),
                    p30=100 * sum(v >= 30 for v in r80) / len(r80), avg80=st.mean(r80), med80=st.median(r80),
                    avg60=st.mean(x[0] for x in xs), first=100 * sum(x[2] == 1 for x in xs) / len(xs),
                    stop=100 * sum(x[2] == -1 for x in xs) / len(xs))
    res = []
    for name, (a, b) in agg.items():
        L = line(name, a + b)
        if L:
            L["p20_h1"] = line(name, a)["p20"] if a else None
            L["p20_h2"] = line(name, b)["p20"] if b else None
            res.append(L)
    base = next(x for x in res if x["name"].startswith("BASELINE"))
    res.sort(key=lambda x: -x["p20"])
    out = [f"\U0001f680 BIG MOVE TEST: {len(data)} NIFTY 500 stocks, {YEARS} years, every {STEP}th day, next {H} trading days (~4 months)",
           "p20 / p30 = share with >= +20% / +30% after 80 days | +20%first = touched +20% before -10% | halves = p20 in 1st / 2nd half",
           ""]
    for x in res:
        if x["n"] < 30:
            continue
        lift = x["p20"] / base["p20"] if base["p20"] else 0
        out.append(f"{x['name'][:52]:52s} n={x['n']:6d} p20 {x['p20']:4.0f}% (x{lift:.1f}) p30 {x['p30']:3.0f}% "
                   f"avg80 {x['avg80']:+5.1f}% +20%first {x['first']:3.0f}% vs -10%first {x['stop']:3.0f}% "
                   f"| halves {x['p20_h1'] or 0:.0f}%/{x['p20_h2'] or 0:.0f}%")
    ex_lines, ex_res = exits_test(data, rs, nok)
    out += ex_lines
    out += ["", "Read: x1.0 = no better than picking any stock. Prefer conditions with a high p20, a high '+20% first' and similar",
            "halves. /bigmove lists today's stocks that meet the best tested setups. Research only - the bot never places orders."]
    text = "\n".join(out)
    files = []
    try:
        import pandas as pd
        path = os.path.join(S.DATA, "bigmove_test.xlsx")
        with pd.ExcelWriter(path) as xw:
            pd.DataFrame(res).to_excel(xw, sheet_name="Conditions", index=False)
            pd.DataFrame(rows).to_excel(xw, sheet_name="Leader breakouts", index=False)
            pd.DataFrame([dict(exit=k, ret=x[0], days=x[1], year=x[2], nifty_ok=x[3]) for k, R in ex_res.items() for x in R]
                         ).to_excel(xw, sheet_name="Exit plans", index=False)
        files.append(path)
    except Exception as e:
        text += f"\n(Excel failed: {e})"
    return text, files


LAST_ENTRIES = []  # (stock, close) of the last scan_section call - the scan paper-buys them in the BIG MOVE book


def scan_section(data, feats, market_ok, day):
    """Evening-scan block: today's ENTRY TODAY stocks (uptrend + RS top 20% + breakout on 1.5x vol). -> (text, short)"""
    rs = rs_table(data)
    rows = []
    for s, B in data.items():
        i = len(B) - 1
        if i < 260 or B[i]["d"] != day:
            continue
        F = feats[s]
        r = rs.get(day, {}).get(s)
        if not is_entry(B, F, i, r, market_ok):
            continue
        top = B[i]["c"] > max(b["h"] for b in B[:i])
        vol = B[i]["v"] / (F["f"]["v50"][i] or 1e18)
        rows.append((r, s, B[i]["c"], vol, top, 100 * (B[i]["c"] / B[i - 126]["c"] - 1)))
    rows.sort(key=lambda x: -x[0])
    LAST_ENTRIES[:] = [(x[1], x[2]) for x in rows[:10]]
    head = (f"\U0001f680 BIG MOVE - ENTRY TODAY ({len(rows)}): strong stock (top 20% by 6-month return) + uptrend + breakout on "
            "1.5x volume. Tested NIFTY 500 2019-2026: +20% within 4 months ~32% of the time (any stock 25%). "
            "PLAN (tested best of 7 exits): stop -10%, no target, sell after 80 trading days (~4 months): "
            "+7.7%/trade, 40% win - few big winners pay for many -10% stops; keep each position small."
            + ("" if market_ok else "\n\u26a0\ufe0f NIFTY below its 50-day: weaker odds - smaller size or skip."))
    lines = [f"{n}. {s} {c:,.2f} | RS {r:.0f} | 6M {r6:+.0f}% | {v:.1f}x vol" + (" | highest close in 2.5 years" if top else "")
             + f" | stop {c * 0.9:,.2f}" for n, (r, s, c, v, top, r6) in enumerate(rows[:20], 1)]
    short = ("\U0001f680 BIG MOVE entries today: " + ", ".join(x[1] for x in rows[:10]) + " - check /plan") if rows else ""
    return head + "\n" + ("\n".join(lines) if lines else "none today"), short


def screen(cfg, kite):
    """Today's candidates, tuned to /bigtest (NIFTY 500, 2019-2026, 116k stock-days):
    strength (RS = 6-month return rank) was what mattered; breakout / all-time-high days add a little; VCP did not help.
      ENTRY TODAY: uptrend + RS top 20% + breakout or all-time-high close on 1.5x volume today
                   (tested: +20% within 4 months 31-33% vs 25% for any stock; touched +20% before -10% 43% vs 35%)
      LEADERS TO WATCH: uptrend + RS top 10% (32.5%) - wait for a breakout day."""
    data = S.load_all(kite, 2, cfg)
    rs = rs_table(data)
    nok = nifty_ok(kite)
    entry, watch = [], []
    for s, B in data.items():
        if len(B) < 300:
            continue
        F = S.features(B)
        i = len(B) - 1
        r = rs.get(B[i]["d"], {}).get(s)
        d = conditions(B, F, i, r, nok.get(B[i]["d"]))
        up, rs20, rs10 = d["uptrend (price above rising 200-day)"], d["RS top 20% (6-month return vs all)"], d["RS top 10%"]
        if not up or not rs20:
            continue
        hi52 = max(b["h"] for b in B[i - 251:i + 1])
        r3 = 100 * (B[i]["c"] / B[i - 63]["c"] - 1)
        r6 = 100 * (B[i]["c"] / B[i - 126]["c"] - 1)
        vol = B[i]["v"] / (F["f"]["v50"][i] or 1e18)
        trig = "ALL-TIME-HIGH close" if d["ALL-TIME-HIGH close on 1.5x vol"] else "breakout" if d["breakout today (20-day high, 1.5x vol)"] else ""
        row = (r or 0, s, B[i]["c"], r3, r6, 100 * (B[i]["c"] / hi52 - 1), vol, trig, d["strict trend (50>150>200, near 52w high)"])
        if trig:
            entry.append(row)
        elif rs10:
            watch.append(row)
    entry.sort(key=lambda x: -x[0])
    watch.sort(key=lambda x: -x[0])
    day = max(B[-1]["d"] for B in data.values()) if data else "-"
    mk = "NIFTY above 50-day \u2705" if nok.get(day) else "NIFTY BELOW its 50-day \u26a0\ufe0f (weaker odds - smaller size)"
    fmt = lambda n, x: (f"{n}. {x[1]} {x[2]:,.2f} | RS {x[0]:.0f} | 3M {x[3]:+.0f}% 6M {x[4]:+.0f}% | {x[5]:+.1f}% vs 52w high"
                        + (f" | {x[7]} on {x[6]:.1f}x vol" if x[7] else "") + (" | strict trend" if x[8] else ""))
    out = [f"\U0001f680 BIG MOVE CANDIDATES {day} | {mk}",
           "Tested on NIFTY 500 2019-2026: odds of +20% in 4 months ~32% (any stock 25%); +20% before -10%: 43% vs 35%.",
           "PLAN (tested best): stop -10%, no target, sell after 80 trading days: +7.7%/trade, 40% win, avg 46 days.",
           "", f"\U0001f525 ENTRY TODAY - strong stock + breakout / all-time-high close on volume ({len(entry)}):"]
    out += [fmt(n, x) for n, x in enumerate(entry[:15], 1)] or ["none today"]
    out += ["", f"\U0001f440 LEADERS TO WATCH - top 10% strength, uptrend; buy on a breakout day ({len(watch)}):"]
    out += [fmt(n, x) for n, x in enumerate(watch[:20], 1)] or ["none"]
    out += ["", "Check one with /plan SYMBOL. Good years 2021/2023, weak 2022/2024/2025 - odds drop in weak markets.",
            "Research only - the bot never places orders."]
    return "\n".join(out)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    mode = sys.argv[1] if len(sys.argv) > 1 else "screen"
    cfg = S.load_cfg()
    S.set_trend(cfg)
    kite = S.Kite(cfg)
    if not kite.logged_in():
        S.tg_send(cfg, "Big move: Kite not logged in - send /login first.")
        return
    try:
        if mode == "test":
            text, files = run_test(cfg, kite)
            S.tg_send(cfg, text, files)
        else:
            text = screen(cfg, kite)
            S.tg_send(cfg, text)
        print(text)
    except Exception as e:
        print("bigmove failed:", e)
        S.tg_send(cfg, f"Big move {mode} failed: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
