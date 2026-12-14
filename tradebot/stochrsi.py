#!/usr/bin/env python3
"""StochRSI dip in leaders - 1 to 2 week swing ideas (paper / research only, no orders).

  /stochrsi        -> today's list
  /stochrsi test   -> re-run the backtest on the NIFTY 500 (7 years) and send the numbers

Rule (chosen from a test on 122 local NSE shares, 2019-2026, 0.2% costs, buy next day's open):
  price above its 200-day avg AND the 200-day avg rising (vs 20 days ago)
  AND 3-month return > 15% (a leader)
  AND StochRSI %K (14,14,3,3) < 20 (short-term pullback / oversold)
  AND traded value > Rs 5 cr/day.
  Hold 10 sessions (2 weeks). Test: +1.02% avg per trade, median +0.46%, 54% winners
  (any trending share held 10 days: +0.47%). 15 sessions: +1.61%. A -5% stop made results worse.
  StochRSI < 20 alone (no leader filter) was almost no better than random trending shares.
"""
import datetime as dt
import os
import statistics as st
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as S  # noqa: E402

COST = 0.2
MIN_VALUE = 5e7  # Rs 5 cr traded per day (20-day avg)


def sma(x, n):
    o = [None] * len(x)
    for i in range(n - 1, len(x)):
        w = x[i - n + 1:i + 1]
        if None not in w:
            o[i] = sum(w) / n
    return o


def rsi(c, n=14):
    r, g, l = [None] * len(c), 0.0, 0.0
    for i in range(1, len(c)):
        d = c[i] - c[i - 1]
        up, dn = max(d, 0), max(-d, 0)
        if i <= n:
            g += up / n
            l += dn / n
        else:
            g = (g * (n - 1) + up) / n
            l = (l * (n - 1) + dn) / n
        if i >= n:
            r[i] = 100 if l == 0 else 100 - 100 / (1 + g / l)
    return r


def stochrsi(c):
    """-> (%K, %D, RSI) lists, StochRSI 14,14,3,3."""
    r = rsi(c)
    s = [None] * len(c)
    for i in range(27, len(c)):
        w = r[i - 13:i + 1]
        if None not in w:
            hi, lo = max(w), min(w)
            s[i] = 50 if hi == lo else 100 * (r[i] - lo) / (hi - lo)
    k = sma(s, 3)
    return k, sma(k, 3), r


def signal(B, i, k, s200, val):
    c = B[i]["c"]
    if i < 220 or None in (k[i], s200[i], s200[i - 20], val[i]):
        return None
    if not (c > s200[i] > s200[i - 20]) or val[i] < MIN_VALUE:
        return None
    r63 = 100 * (c / B[i - 63]["c"] - 1)
    if r63 <= 15 or k[i] >= 20:
        return None
    return r63


def prep(B):
    c = [b["c"] for b in B]
    k, d, r = stochrsi(c)
    return c, k, d, r, sma(c, 200), sma(c, 50), sma([b["c"] * b["v"] for b in B], 20)


def screen(cfg, kite):
    data = S.load_all(kite, 2, cfg)
    rows = []
    for s, B in data.items():
        c, k, d, r, s200, s50, val = prep(B)
        i = len(B) - 1
        r63 = signal(B, i, k, s200, val)
        if r63 is None:
            continue
        hi20 = max(b["h"] for b in B[i - 19:i + 1])
        turn = k[i] > d[i]
        rows.append((r63, s, c[i], k[i], r[i], 100 * (c[i] / hi20 - 1), c[i] > s50[i], turn))
    rows.sort(key=lambda x: -x[0])
    day = data[next(iter(data))][-1]["d"] if data else dt.date.today().isoformat()
    out = [f"\U0001f4c9 STOCHRSI DIP IN LEADERS {day} - {len(rows)} shares (1-2 week swing ideas, paper / research only)",
           "Rule: above rising 200-day avg + up 15%+ in 3 months + StochRSI %K < 20. Strongest first.",
           "Tested (122 shares, 2019-26): hold 10 sessions +1.0% avg, 54% win (any trending share +0.5%). Not a guarantee.", ""]
    for n, (r63, s, px, kk, rr, off, a50, turn) in enumerate(rows[:25], 1):
        out.append(f"{n}. {s} {px:.2f} | 3M {r63:+.0f}% | StochRSI {kk:.0f}" + (" turning up" if turn else "")
                   + f" | RSI {rr:.0f} | {off:+.1f}% from 20-day high | {'above' if a50 else 'below'} 50-day")
    if not rows:
        out.append("none today")
    out += ["", "Plan: buy next session, sell after 10 sessions (2 weeks). In the test a -5% stop lowered results,",
            "so size small instead (risk you can accept if it falls 10%). Check /plan SYMBOL before buying."]
    return "\n".join(out)


def run_test(cfg, kite, years=7):
    data = S.load_all(kite, years, cfg)
    res = {}
    for s, B in data.items():
        c, k, d, r, s200, s50, val = prep(B)
        nxt = {"rule": 0, "trend": 0}
        for i in range(220, len(B) - 16):
            up = s200[i] is not None and s200[i - 20] is not None and c[i] > s200[i] > s200[i - 20] and (val[i] or 0) >= MIN_VALUE
            tags = (["trend"] if up else []) + (["rule"] if signal(B, i, k, s200, val) is not None else [])
            for t in tags:
                if nxt[t] > i:
                    continue
                e = B[i + 1]["o"]
                for h in (5, 10, 15):
                    res.setdefault((t, h), []).append((100 * (c[i + h] / e - 1) - COST, B[i]["d"][:4]))
                nxt[t] = i + 10
    out = [f"\U0001f4c9 STOCHRSI TEST - {len(data)} NIFTY 500 shares, {years} years, buy next open, {COST}% costs",
           "rule = above rising 200d + 3M > 15% + StochRSI %K < 20 | trend = any share above rising 200d (comparison)", ""]
    for (t, h), v in sorted(res.items()):
        x = [a for a, _ in v]
        yrs = {}
        for a, y in v:
            yrs.setdefault(y, []).append(a)
        out.append(f"{t:5} hold {h:2}: {len(x):5} trades, avg {st.mean(x):+.2f}%, median {st.median(x):+.2f}%, "
                   f"win {100 * sum(a > 0 for a in x) / len(x):.0f}%, worst {min(x):.1f}%, "
                   f"years positive {sum(st.mean(z) > 0 for z in yrs.values())}/{len(yrs)}")
    return "\n".join(out)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    mode = sys.argv[1] if len(sys.argv) > 1 else "screen"
    cfg = S.load_cfg()
    kite = S.Kite(cfg)
    if not kite.logged_in():
        S.tg_send(cfg, "StochRSI: Kite not logged in - send /login first.")
        return
    try:
        text = run_test(cfg, kite) if mode == "test" else screen(cfg, kite)
    except Exception as e:
        text = f"StochRSI {mode} failed: {type(e).__name__}: {e}"
    S.tg_send(cfg, text)
    print(text)


if __name__ == "__main__":
    main()
