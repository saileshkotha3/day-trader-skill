"""Range bars + CPR in plain words, for the good alerts and the NIFTY charts (/chart, auto alert pictures, live chart).

Range bars (as on your Kite chart when you pick "Range bars" instead of candles):
  - a bar has no fixed time; it is finished only when NIFTY has moved a fixed number of points (the "range size")
  - built here from 5-minute closes; Kite's auto size was 136.6 pts in Dec 2026. Default = 0.53% of NIFTY (about the same);
    /set rangebar_pts 137 to use exactly the size your Kite chart shows (0 = auto)
  - the bar now forming lies between its low and high; it finishes as an UP bar when a 5-min close reaches low + size,
    or as a DOWN bar when a 5-min close reaches high - size. Those two prices are shown as "UP bar at" / "DOWN bar at".
CPR (Central Pivot Range, the pink box on Kite): from yesterday's high (H), low (L), close (C):
  pivot P = (H+L+C)/3, BC = (H+L)/2, TC = 2P - BC. Price above the box = buyers' side, below = sellers' side.

Honest note (1-year backtest, Dec 2025-Dec 2026): buying CE/PE only because a range bar finished LOST money; the CPR
breakout after 10:15 with a trailing stop was positive but fragile. So this is a map of where NIFTY is - not a buy signal.
Settings: rangebar_alert (text in the good alerts, default on), rangebar_chart (lines on the NIFTY 1m/5m/15m charts), rangebar_pts.
"""
import datetime as dt
import time

TOKEN = 256265          # NIFTY 50 index
AUTO_PCT = 0.0053       # Kite auto size 136.6 pts at NIFTY ~25,800
_cache = {"t": 0.0, "key": None, "v": None}


def _n(x):
    return f"{x:,.0f}"


def size(cfg, px):
    try:
        r = float((cfg or {}).get("rangebar_pts", 0) or 0)
    except (TypeError, ValueError):
        r = 0
    return (round(r, 2), False) if r > 0 else (round(px * AUTO_PCT, 1), True)


def build(closes, R):
    """closes = pandas Series of 5-min closes. Returns (finished bars [(time, kind, low, high)], forming low, forming high)."""
    bars = []
    hi = lo = float(closes.iloc[0])
    for t, c in closes.items():
        c = float(c)
        hi, lo = max(hi, c), min(lo, c)
        while hi - lo >= R:
            if c >= hi:
                bars.append((t, "UP", lo, lo + R)); start = lo + R
            else:
                bars.append((t, "DOWN", hi - R, hi)); start = hi - R
            hi, lo = max(start, c), min(start, c)
    return bars, lo, hi


def cpr(day_candles, today):
    """Today's CPR from the last full day before today: (TC, P, BC) with TC >= BC, or None."""
    prev = day_candles[day_candles.index.date < today]
    if not len(prev):
        return None
    d = prev.iloc[-1]
    p = (d["high"] + d["low"] + d["close"]) / 3
    bc = (d["high"] + d["low"]) / 2
    tc = 2 * p - bc
    return max(tc, bc), p, min(tc, bc)


def levels(kite, now, cfg=None):
    """All numbers for the text and the chart lines (cached 30 s). None when there is not enough data."""
    key = (now.date(), now.hour, now.minute // 5, (cfg or {}).get("rangebar_pts"))
    if _cache["v"] is not None and _cache["key"] == key and time.time() - _cache["t"] < 30:
        return _cache["v"]
    df = kite.candles(TOKEN, now - dt.timedelta(days=7), now, "5minute")
    if df is None or len(df) < 20:
        return None
    df = df[df.index.date <= now.date()]
    px = float(df["close"].iloc[-1])            # latest price (the 5-min candle still forming counts as "now")
    blk = now.replace(minute=now.minute - now.minute % 5, second=0, microsecond=0)
    done = df[df.index < blk]["close"]          # only finished 5-min candles build range bars (like Kite)
    if len(done) < 10:
        return None
    R, auto = size(cfg, float(done.iloc[-1]))
    bars, lo, hi = build(done, R)
    streak = 0
    if bars:
        for b in reversed(bars):
            if b[1] != bars[-1][1]:
                break
            streak += 1
    day = df.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    v = dict(R=R, auto=auto, px=px, last5=float(done.iloc[-1]), t5=done.index[-1] + dt.timedelta(minutes=5),
             lo=lo, hi=hi, up_at=lo + R, dn_at=hi - R, last=bars[-1] if bars else None, streak=streak,
             cpr=cpr(day, now.date()))
    _cache.update(t=time.time(), key=key, v=v)
    return v


def line(kite, now, cfg=None):
    """The plain-words block for the good alert ('' when off or no data)."""
    if not (cfg or {}).get("rangebar_alert", True):
        return ""
    try:
        v = levels(kite, now, cfg)
    except Exception as e:
        print("range bar levels failed:", e)
        return ""
    if not v:
        return ""
    px, R = v["px"], v["R"]
    out = [f"\U0001f4ca RANGE BARS ({R:g} pts{' auto' if v['auto'] else ''}) + CPR"]
    out.append(f"   Bar now forming: {_n(v['lo'])} - {_n(v['hi'])} | NIFTY {_n(px)}")
    out.append(f"   \U0001f7e2 UP bar finishes if a 5-min candle closes at/above {_n(v['up_at'])} ({v['up_at'] - px:+,.0f} pts away)")
    out.append(f"   \U0001f534 DOWN bar finishes if a 5-min candle closes at/below {_n(v['dn_at'])} ({v['dn_at'] - px:+,.0f} pts away)")
    if v["last"]:
        t, kind, a, b = v["last"]
        when = f"{t:%H:%M}" + ("" if t.date() == now.date() else f" {t:%d %b}")
        arrow = "\u2b06\ufe0f" if kind == "UP" else "\u2b07\ufe0f"
        run = f", {v['streak']} {kind} bars in a row" if v["streak"] > 1 else ""
        out.append(f"   Last finished bar: {arrow} {kind} {_n(a)} - {_n(b)} (at {when}{run})")
    if v["cpr"]:
        tc, p, bc = v["cpr"]
        if px > tc:
            where = f"ABOVE the box by {px - tc:,.0f} pts = buyers' side"
        elif px < bc:
            where = f"BELOW the box by {bc - px:,.0f} pts = sellers' side"
        else:
            where = "INSIDE the box = no side yet (wait for a 5-min close out of it)"
        out.append(f"   CPR box today (pink on Kite): {_n(bc)} - {_n(tc)} | NIFTY {where}")
    out.append("   \u2139\ufe0f A map, not a buy signal: range-bar breaks alone lost money in the 1-year test.")
    return "\n".join(out)


def draw(ax, v, tf):
    """Chart lines on one price panel: pink CPR box, green UP-bar line, red DOWN-bar line."""
    lo_, hi_ = ax.get_ylim()
    tr = ax.get_yaxis_transform()
    if v.get("cpr"):
        tc, p, bc = v["cpr"]
        if bc <= hi_ and tc >= lo_:
            ax.axhspan(bc, tc, color="#f8bbd0", alpha=0.45, zorder=0)
            ax.text(0.01, max(min(tc, hi_), lo_), f"CPR {bc:,.0f}-{tc:,.0f}", transform=tr, fontsize=7, color="#ad1457",
                    va="bottom", ha="left")
    if tf in ("1m", "5m", "15m"):
        for lvl, col, lab in ((v["up_at"], "#2e7d32", "UP bar at"), (v["dn_at"], "#c62828", "DOWN bar at")):
            if lo_ <= lvl <= hi_:
                ax.axhline(lvl, color=col, ls="--", lw=1.1)
                ax.text(0.55, lvl, f"{lab} {lvl:,.0f}", transform=tr, fontsize=7, color=col, fontweight="bold",
                        va="bottom" if col == "#2e7d32" else "top")
            else:
                ax.text(0.55, 0.97 if lvl > hi_ else 0.03, f"{lab} {lvl:,.0f} ({'above' if lvl > hi_ else 'below'})",
                        transform=ax.transAxes, fontsize=7, color=col, fontweight="bold", va="top" if lvl > hi_ else "bottom")
    ax.set_ylim(lo_, hi_)
