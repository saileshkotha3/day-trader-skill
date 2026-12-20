"""Range bars + CPR in plain words, for the good alerts and the NIFTY charts (/chart, auto alert pictures, live chart).

Range bars (as on your Kite chart when you pick "Range bars" instead of candles):
  - a bar has no fixed time; it is finished only when NIFTY has moved a fixed number of points (the "range size")
  - built here from 5-minute closes, like Kite's 5m range-bar chart (about 77 pts in Dec 2026; MACD/RSI/Stoch matched it).
    Auto size = Kite's own rule: 30 x (high - low of the last 300 candles of that interval) / chart height in pixels
    (rangebar_panel_px, default 230). /set rangebar_pts 77 (or any size your Kite chart shows) fixes it (0 = auto)
  - /chart ranges = Kite's 1m, 5m, 15m and 30m range charts in ONE picture (sizes ~18 / 78 / 100 / 134 pts;
    rangebar1_pts / rangebar_pts / rangebar15_pts / rangebar30_pts); /chart range1|range|range15|range30 = one of them
  - /chart range = the range-bar chart itself (bars, Bollinger, EMA 9/21, per-day pink CPR boxes, MACD/ADX/RSI/Stoch on the bars)
  - the bar now forming lies between its low and high; it finishes as an UP bar when a 5-min close reaches low + size,
    or as a DOWN bar when a 5-min close reaches high - size. Those two prices are shown as "UP bar at" / "DOWN bar at".
CPR (Central Pivot Range, the pink box on Kite): from yesterday's high (H), low (L), close (C):
  pivot P = (H+L+C)/3, BC = (H+L)/2, TC = 2P - BC. Price above the box = buyers' side, below = sellers' side.

Honest note (1-year backtest, Dec 2025-Dec 2026): buying CE/PE only because a range bar finished LOST money; the CPR
breakout after 10:15 with a trailing stop was positive but fragile. So this is a map of where NIFTY is - not a buy signal.
Settings: rangebar_alert (text in the good alerts, default OFF), rangebar_chart (lines on the NIFTY 1m/5m/15m charts), rangebar_pts.
"""
import datetime as dt
import time

TOKEN = 256265          # NIFTY 50 index
_cache = {"t": 0.0, "key": None, "v": None}


def _n(x):
    return f"{x:,.0f}"


KEY = {"range1": "rangebar1_pts", "range": "rangebar_pts", "range15": "rangebar15_pts", "range30": "rangebar30_pts"}
RULE = {"range1": None, "range": "5min", "range15": "15min", "range30": "30min"}   # the chart interval of each range chart
PANEL_PX = 230          # height (pixels) of the price panel on your Kite chart; 230 matched all four of your screenshots


def span300(c, tf="range"):
    """Highest high - lowest low of the LAST 300 candles of that chart's interval (1m / 5m / 15m / 30m)."""
    x = c[["high", "low", "close"]].dropna()
    rule = RULE.get(tf)
    if rule:
        x = x.resample(rule, label="left", origin="start_day", offset="15min").agg(
            {"high": "max", "low": "min", "close": "last"}).dropna()
    x = x.tail(300)
    return float(max(x["high"].max(), x["close"].max()) - min(x["low"].min(), x["close"].min()))


def size(cfg, c, tf="range"):
    """Range size in points for range chart tf -> (points, auto?).
    Its setting (rangebar1_pts / rangebar_pts / rangebar15_pts / rangebar30_pts) when > 0, else Kite's own auto rule
    (ChartIQ, the chart library inside Kite):  size = 30 x (high - low of the last 300 candles) / price-panel height px
    i.e. Kite makes each range bar about 30 pixels tall on your screen. c = candles (1-min for range1, else 5-min)."""
    try:
        r = float((cfg or {}).get(KEY.get(tf, "rangebar_pts"), 0) or 0)
    except (TypeError, ValueError):
        r = 0
    if r > 0:
        return round(r, 2), False
    try:
        px = float((cfg or {}).get("rangebar_panel_px", 0) or 0) or PANEL_PX
    except (TypeError, ValueError):
        px = PANEL_PX
    return round(max(30 * span300(c, tf) / px, 1.0), 1), True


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
    R, auto = size(cfg, df[df.index < blk])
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
    if not (cfg or {}).get("rangebar_alert", False):   # off by default: good message as before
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
    if v.get("cpr"):   # the range chart draws its own per-day CPR boxes
        tc, p, bc = v["cpr"]
        if bc <= hi_ and tc >= lo_:
            ax.axhspan(bc, tc, color="#f8bbd0", alpha=0.45, zorder=0)
            if lo_ <= p <= hi_:
                ax.axhline(p, color="#1e40ff", lw=1.3, zorder=1.5)   # pivot (blue line, like Kite)
            ax.text(0.01, max(min(tc, hi_), lo_), f"CPR {bc:,.0f} / P {p:,.0f} / {tc:,.0f}", transform=tr, fontsize=7,
                    color="#ad1457", va="bottom", ha="left", fontweight="bold",
                    bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))
    if tf in ("1m", "5m", "15m", "30m"):
        for lvl, col, lab in ((v["up_at"], "#2e7d32", "UP bar at"), (v["dn_at"], "#c62828", "DOWN bar at")):
            if lo_ <= lvl <= hi_:
                ax.axhline(lvl, color=col, ls="--", lw=1.1)
                ax.text(0.55, lvl, f"{lab} {lvl:,.0f}", transform=tr, fontsize=7, color=col, fontweight="bold",
                        va="bottom" if col == "#2e7d32" else "top",
                        bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))
            else:
                ax.text(0.55, 0.97 if lvl > hi_ else 0.03, f"{lab} {lvl:,.0f} ({'above' if lvl > hi_ else 'below'})",
                        transform=ax.transAxes, fontsize=7, color=col, fontweight="bold", va="top" if lvl > hi_ else "bottom")
    ax.set_ylim(lo_, hi_)


def boxes(ax, idx, rb, now=None):
    """MERGED view: draw each range bar as a see-through box behind the normal time candles.
    idx = times of the candles shown (x = 0..len-1); rb = range-bar frame from ohlc() (index = time each bar finished).
    A box runs from the candle where the bar started to the candle where it finished, between its open and close edge:
    green = UP bar, red = DOWN bar, dotted grey = the bar still forming."""
    import numpy as np
    from matplotlib.patches import Rectangle
    if rb is None or len(rb) < 2 or not len(idx):
        return 0
    idx = np.asarray(idx, dtype="datetime64[ns]")
    ends = np.asarray(rb.index, dtype="datetime64[ns]")
    n, drawn = len(idx), 0
    for i in range(1, len(rb)):
        t0, t1 = ends[i - 1], ends[i]
        if t1 < idx[0]:
            continue
        xs = max(int(np.searchsorted(idx, t0, side="right")) - 1, 0)
        xe = min(int(np.searchsorted(idx, t1, side="right")) - 1, n - 1)
        if i == len(rb) - 1 and rb.attrs.get("forming"):
            xe = n - 1
        if xe < 0:
            continue
        o, cl = float(rb["open"].iloc[i]), float(rb["close"].iloc[i])
        last = i == len(rb) - 1 and rb.attrs.get("forming")
        if last:
            lo_, hi_ = min(o, cl), max(o, cl)
            ax.add_patch(Rectangle((xs - 0.5, lo_), xe - xs + 1, max(hi_ - lo_, 0.01), facecolor="#9e9e9e", alpha=0.10,
                                   edgecolor="#616161", ls=":", lw=1.0, zorder=0.5))
        else:
            col = "#2e7d32" if cl >= o else "#c62828"
            ax.add_patch(Rectangle((xs - 0.5, min(o, cl)), xe - xs + 1, abs(cl - o), facecolor=col, alpha=0.13,
                                   edgecolor=col, lw=1.1, zorder=0.5))
        drawn += 1
    ax.text(0.01, 0.01, f"Boxes = range bars {rb.attrs.get('R', 0):g} pts (green UP / red DOWN / dotted = forming)",
            transform=ax.transAxes, fontsize=6.5, color="#424242", va="bottom", ha="left")
    return drawn


def ciq_bars(c, R):
    """Range bars built the way Kite's chart engine (ChartIQ calculateRangeBars) builds them, from candles c
    (open -> nearer of high/low -> the other -> close). Each bar is dated by the candle where it STARTED.
    UP bar: high = close, low = lowest price seen; DOWN bar: low = close, high = highest price seen.
    Returns a list of (start_time, open, high, low, close); the bar still forming is left out."""
    import math
    st = {"e": None, "hi": None, "lo": None, "co": None, "L": None}
    out = []

    def reset():
        st["hi"], st["lo"], st["co"] = st["e"] + R, st["e"] - R, st["e"]

    def move(t, r):
        while True:
            if st["L"] is None:
                st["L"] = t
            if st["e"] < r:
                st["e"] = min(r, st["hi"]); st["lo"] = max(st["lo"], st["e"] - R)
                if r < st["hi"]:
                    break
            else:
                st["e"] = max(r, st["lo"]); st["hi"] = min(st["hi"], st["e"] + R)
                if r > st["lo"]:
                    break
            out.append((st["L"], st["co"], st["hi"], st["lo"], st["e"]))
            st["L"] = None
            reset()

    rows = list(zip(c.index, c["open"].astype(float), c["high"].astype(float), c["low"].astype(float), c["close"].astype(float)))
    for z in range(1, len(rows)):
        t, o, h, l, cl = rows[z]
        if st["e"] is None:
            st["e"] = math.floor(o / R) * R
            reset()
            move(rows[z - 1][0], o)
        move(t, o)
        if h - o < o - l:
            move(t, h); move(t, l)
        else:
            move(t, l); move(t, h)
        move(t, cl)
    return out


def kite_cpr(bars, today):
    """CPR the way Kite's RANGE chart shows it for `today`: (TC, P, BC) from the range bars that STARTED on the
    previous bar-date (high = highest bar high, low = lowest bar low, close = that day's last bar close).
    It differs from the real CPR when a bar that started yesterday only finished this morning."""
    prev = sorted({b[0].date() for b in bars if b[0].date() < today})
    if not prev:
        return None
    x = [b for b in bars if b[0].date() == prev[-1]]
    h, l, c = max(b[2] for b in x), min(b[3] for b in x), x[-1][4]
    p = (h + l + c) / 3
    bc = (h + l) / 2
    tc = 2 * p - bc
    return max(tc, bc), p, min(tc, bc)


def ohlc(c5, R, tf=None):
    """5-min candles -> range-bar candles for the 'range' chart (like Kite's Range bars chart).
    A bar finishes when the 5-min CLOSES have moved R points; its body runs edge to edge (UP: low -> low + R,
    DOWN: high -> high - R) and its wicks are the 5-min highs / lows seen while it was forming.
    The last row is the bar still forming (attrs['forming'] = True). attrs: R, cpr = {date: (TC, P, BC)}."""
    import pandas as pd
    rows = []
    first = c5.iloc[0]
    hi = lo = start = float(first["close"])
    wh, wl, t0 = float(first["high"]), float(first["low"]), c5.index[0]
    for t, r in c5.iterrows():
        c = float(r["close"])
        hi, lo = max(hi, c), min(lo, c)
        wh, wl = max(wh, float(r["high"])), min(wl, float(r["low"]))
        while hi - lo >= R:
            if c >= hi:
                o, cl = lo, lo + R
            else:
                o, cl = hi, hi - R
            rows.append(dict(date=t, open=o, high=max(wh, o, cl), low=min(wl, o, cl), close=cl))
            start = cl
            hi, lo = max(start, c), min(start, c)
            wh, wl = max(start, c), min(start, c)
    last = c5.index[-1]
    cl = float(c5["close"].iloc[-1])
    rows.append(dict(date=last, open=start, high=max(wh, start, cl), low=min(wl, start, cl), close=cl))
    df = pd.DataFrame(rows).set_index("date")
    day = c5.resample("1D").agg({"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    dates = sorted(set(df.index.date))
    cp = {d: cpr(day, d) for d in dates}              # real CPR (fallback)
    kite = False
    if tf:                                           # copy Kite's RANGE-chart CPR (from ChartIQ-style range bars)
        try:
            src = c5[["open", "high", "low", "close"]].dropna()
            rule = RULE.get(tf)
            if rule:
                src = src.resample(rule, label="left", origin="start_day", offset="15min").agg(
                    {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
            kb = ciq_bars(src, R)
            for d in dates:
                v = kite_cpr(kb, d)
                if v:
                    cp[d] = v
                    kite = True
        except Exception as e:
            print("kite range cpr failed:", e)
    df.attrs.update(R=R, forming=True, up_at=lo + R, dn_at=hi - R, cpr=cp, kite_cpr=kite)
    return df
