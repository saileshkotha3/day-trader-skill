"""Chart pictures for Telegram (NIFTY, indices or any NSE share), styled like your Kite chart.

Panels: candles + Bollinger bands (20, 2) + EMA 9 (red) / EMA 21 (teal) + first-15-min zone box + running 15-min block
        | volume (NIFTY current-month future - the index itself has no volume) | MACD (12, 26, 9) | ADX (14) with +DI / -DI
        | RSI (14, zones 80/20) | Stochastics (5, 5, 5 slow, zones 70/30) - the settings of your Kite chart.
With ranges=True (SK Live Charts group only) NIFTY price panels also get the range-bar boxes, UP/DOWN lines and the pink CPR box.
Used by: every auto "good" alert (setting greeks_chart, default on; tf greeks_chart_tf, default 1m) and /chart 1m|5m|15m|1d.
matplotlib is installed automatically the first time if it is missing (alerts go out as text until it is ready).
"""
import datetime as dt
import os
import subprocess
import sys
import threading

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
OUT = os.path.join(DATA, "chart.png")
_install = {"started": False}
_fut = {"day": None, "token": None, "sym": None}
SHOW = {"range1": 45, "range": 45, "range15": 45, "range30": 45, "1m": 120, "3m": 100, "5m": 75, "10m": 75, "15m": 60, "30m": 60, "1h": 60, "1d": 120, "1w": 104, "1mo": 66}


def ready():
    """True if matplotlib can be used; otherwise start a one-time background pip install and return False."""
    try:
        import matplotlib  # noqa: F401
        return True
    except ImportError:
        if not _install["started"]:
            _install["started"] = True
            threading.Thread(target=lambda: subprocess.run([sys.executable, "-m", "pip", "install", "-q", "matplotlib"],
                                                           capture_output=True), daemon=True).start()
        return False


# ---------- indicators ----------
def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def rsi(c, n=14):
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def adx(h, l, c, n=14):
    up, dn = h.diff(), -l.diff()
    pdm = np.where((up > dn) & (up > 0), up, 0.0)
    mdm = np.where((dn > up) & (dn > 0), dn, 0.0)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / n, adjust=False).mean()
    pdi = 100 * pd.Series(pdm, index=c.index).ewm(alpha=1 / n, adjust=False).mean() / atr
    mdi = 100 * pd.Series(mdm, index=c.index).ewm(alpha=1 / n, adjust=False).mean() / atr
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    return dx.ewm(alpha=1 / n, adjust=False).mean(), pdi, mdi


def stoch(h, l, c, k=5, ks=5, ds=5):
    lo, hi = l.rolling(k).min(), h.rolling(k).max()
    fast = 100 * (c - lo) / (hi - lo).replace(0, np.nan)
    kk = fast.rolling(ks).mean()
    return kk, kk.rolling(ds).mean()


# ---------- data ----------
def _future(kite, day):
    if _fut["day"] != day:
        try:
            df = pd.DataFrame(kite.kc.instruments("NFO"))
            df = df[(df["name"] == "NIFTY") & (df["instrument_type"] == "FUT")].copy()
            df["expiry"] = pd.to_datetime(df["expiry"]).dt.date
            r = df[df["expiry"] >= day].sort_values("expiry").iloc[0]
            _fut.update(day=day, token=int(r["instrument_token"]), sym=r["tradingsymbol"])
        except Exception:
            _fut.update(day=day, token=None, sym=None)
    return _fut["token"], _fut["sym"]


def _volume_unused(kite, start, end, interval):
    tok, sym = _future(kite, end.date())
    if not tok:
        return None, None
    try:
        out = kite.kc.historical_data(tok, start, end, interval)
        v = pd.DataFrame(out)
        v["date"] = pd.to_datetime(v["date"]).dt.tz_localize(None)
        return v.set_index("date")["volume"], sym
    except Exception:
        return None, sym


IV = {"1m": "minute", "3m": "3minute", "5m": "5minute", "10m": "10minute", "15m": "15minute",
      "30m": "30minute", "1h": "60minute", "1d": "day", "1w": "day", "1mo": "day",
      "range1": "minute", "range": "5minute", "range15": "5minute", "range30": "5minute"}   # range / range30 = Kite-style range bars from 5-min closes (rangebar.py): sizes of Kite's 5m / 30m range charts   # 1w / 1mo are built from daily candles
BACK = {"1m": 4, "3m": 8, "5m": 12, "10m": 20, "15m": 25, "30m": 50, "1h": 90, "1d": 420, "1w": 1500, "1mo": 1990, "range1": 6, "range": 30, "range15": 40, "range30": 45}   # days fetched (indicator warm-up)
TF_ALIAS = {"1": "1m", "1min": "1m", "3": "3m", "5": "5m", "5min": "5m", "10": "10m", "15": "15m", "15min": "15m",
            "30": "30m", "30min": "30m", "60": "1h", "60m": "1h", "1hr": "1h", "h": "1h", "d": "1d", "day": "1d",
            "daily": "1d", "1day": "1d", "w": "1w", "1wk": "1w", "week": "1w", "weekly": "1w",
            "mo": "1mo", "1month": "1mo", "month": "1mo", "monthly": "1mo",
            "r": "range", "rb": "range", "rangebar": "range", "rangebars": "range", "ranges": "range",
            "r1": "range1", "range1m": "range1", "r5": "range", "range5": "range", "range5m": "range",
            "r15": "range15", "range15m": "range15", "r30": "range30", "rb30": "range30", "range30m": "range30", "rangebar30": "range30"}
SYM_ALIAS = {"NIFTY": "NIFTY 50", "NIFTY50": "NIFTY 50", "BANKNIFTY": "NIFTY BANK", "BANK NIFTY": "NIFTY BANK",
             "FINNIFTY": "NIFTY FIN SERVICE", "MIDCPNIFTY": "NIFTY MID SELECT", "VIX": "INDIA VIX"}
_nse = {"day": None, "df": None}
LABEL = {"1d": "Daily", "1w": "Weekly", "1mo": "Monthly", "range1": "Range bars (Kite 1m)", "range": "Range bars (Kite 5m)",
         "range15": "Range bars (Kite 15m)", "range30": "Range bars (Kite 30m)"}


RANGES = ["range1", "range", "range15", "range30"]   # /chart ranges = Kite's 1m 5m 15m 30m range charts in one picture


def expand(words):
    """'ranges' / 'range4' -> the four range charts; everything else unchanged."""
    out = []
    for w in words:
        out += RANGES if str(w).lower().strip() in ("ranges", "range4", "rangeall", "allranges") else [w]
    return out


def tf_of(word):
    if word.strip() in ("1M", "M"):   # capital M = month (small m = minute)
        return "1mo"
    w = word.lower()
    w = TF_ALIAS.get(w, w)
    return w if w in IV else None


def resolve(kite, sym, day):
    """NSE share / index name -> (token, display name, is_index). Raises ValueError with suggestions if unknown."""
    if _nse["day"] != day:
        _nse.update(day=day, df=pd.DataFrame(kite.kc.instruments("NSE")))
    df = _nse["df"]
    s = SYM_ALIAS.get(sym.upper().strip(), sym.upper().strip())
    r = df[df["tradingsymbol"].str.upper() == s]
    if r.empty:
        r = df[(df["segment"] == "INDICES") & (df["name"].astype(str).str.upper() == s)]
    if r.empty:
        like = df[df["tradingsymbol"].str.upper().str.startswith(s[:4]) & (df["instrument_type"] == "EQ")]["tradingsymbol"].head(6)
        raise ValueError(f"'{sym}' not found on NSE." + (" Did you mean: " + ", ".join(like) + "?" if len(like) else ""))
    r = r.iloc[0]
    return int(r["instrument_token"]), r["tradingsymbol"], r["segment"] == "INDICES"


_CACHE = {}               # live chart: (token, interval) -> (fetched at, candles)
_LOCK = threading.Lock()  # one picture at a time (matplotlib is not thread-safe)


def _hist(kite, token, start, end, interval, ttl=0):
    """Kite candles. ttl > 0 (live chart) = reuse the copy fetched less than ttl seconds ago."""
    import time as _t
    if ttl:
        hit = _CACHE.get((token, interval))
        if hit and _t.time() - hit[0] < ttl:
            return hit[1].copy()
        _t.sleep(0.35)   # stay under Kite's 3 history requests per second
        df = _hist(kite, token, start, end, interval)
        _CACHE[(token, interval)] = (_t.time(), df)
        return df.copy()
    out = kite.kc.historical_data(token, start, end, interval)
    df = pd.DataFrame(out)
    if df.empty:
        return pd.DataFrame(columns=["open", "high", "low", "close", "volume"])
    df["date"] = pd.to_datetime(df["date"]).dt.tz_localize(None)
    return df.set_index("date").sort_index()


LIVE_TTL = {"1m": 30, "3m": 60, "5m": 60, "10m": 90, "15m": 120, "30m": 180, "1h": 300}
TF_MIN = {"1m": 1, "3m": 3, "5m": 5, "10m": 10, "15m": 15, "30m": 30, "1h": 60}


def frames(kite, now, tf="1m", sym="NIFTY 50", live=False, cfg=None):
    """Candles (+ volume) for a share or index at Kite's native interval. Index volume: NIFTY uses its future.
    live=True: history is re-fetched only every LIVE_TTL seconds (the live price moves the last candle in between)."""
    token, name, is_index = resolve(kite, sym, now.date())
    start = now - dt.timedelta(days=BACK[tf])
    ttl = LIVE_TTL.get(tf, 300) if live else 0
    c = _hist(kite, token, start, now, IV[tf], ttl)
    if tf.startswith("range"):   # Kite-style range bars from 5-min candles; size = rangebar_pts / rangebar30_pts (0 = auto)
        import rangebar
        c = c[["open", "high", "low", "close"]].dropna()
        if len(c) < 10:
            return c, name, None
        return rangebar.ohlc(c, rangebar.size(cfg, c, tf)[0], tf if (cfg or {}).get("rangebar_kite_cpr", True) else None), name, None
    if tf in ("1w", "1mo") and len(c):
        agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
        if "volume" in c:
            agg["volume"] = "sum"
        c = c.resample("W-FRI" if tf == "1w" else "MS").agg(agg).dropna(subset=["close"])
    vsrc = name
    if is_index:
        c = c.drop(columns=["volume"], errors="ignore")
        vsrc = None
        if name == "NIFTY 50" and tf not in ("1w", "1mo"):   # futures roll every month: no long volume history
            ftok, fsym = _future(kite, now.date())
            if ftok:
                try:
                    c["volume"] = _hist(kite, ftok, start, now, IV[tf], ttl)["volume"].reindex(c.index)
                    vsrc = fsym + " future"
                except Exception:
                    pass
    return c, name, vsrc


def live_candle(c, tf, now, px):
    """Move the last candle to the live price px; start a new candle if a new tf block has begun (09:15-based)."""
    if px is None or tf not in TF_MIN or not len(c):
        return c
    m = TF_MIN[tf]
    mins = (now.hour * 60 + now.minute) - (9 * 60 + 15)
    if mins < 0:
        return c
    blk = now.replace(hour=9, minute=15, second=0, microsecond=0) + dt.timedelta(minutes=mins // m * m)
    c = c.copy()
    if c.index[-1] < blk:   # the cached history does not have the current block yet
        row = {k: np.nan for k in c.columns}
        row.update(open=float(c["close"].iloc[-1]) if c.index[-1].date() == blk.date() else px, high=px, low=px, close=px)
        if "volume" in c:
            row["volume"] = 0
        c.loc[blk] = row
    else:
        i = c.index[-1]
        c.loc[i, "close"] = px
        c.loc[i, "high"] = max(float(c.loc[i, "high"]), px)
        c.loc[i, "low"] = min(float(c.loc[i, "low"]), px)
    return c


# ---------- drawing ----------
COMBO_SHOW = {"range1": 40, "range": 40, "range15": 40, "range30": 40, "1m": 90, "3m": 80, "5m": 66, "10m": 60, "15m": 50, "30m": 50, "1h": 50, "1d": 90, "1w": 60, "1mo": 60}   # candles per column when combined


def _draw(ax, c, name, vsrc, tf, now, title="", n=120, big=True, zone=True):
    from matplotlib.patches import Rectangle
    cl, hi, lo = c["close"], c["high"], c["low"]
    mid = cl.rolling(20).mean(); sd = cl.rolling(20).std()
    e9, e21 = ema(cl, 9), ema(cl, 21)
    macd = ema(cl, 12) - ema(cl, 26); sig = ema(macd, 9)
    ax_adx, pdi, mdi = adx(hi, lo, cl)
    r = rsi(cl); sk, sdd = stoch(hi, lo, cl)
    v = c.iloc[-n:]
    x = np.arange(len(v)); sl = slice(len(c) - len(v), len(c))

    p = ax[0]
    p.fill_between(x, (mid + 2 * sd).values[sl], (mid - 2 * sd).values[sl], color="#9e9e9e", alpha=0.22, lw=0)
    p.plot(x, (mid + 2 * sd).values[sl], color="black", lw=0.8); p.plot(x, (mid - 2 * sd).values[sl], color="black", lw=0.8)
    p.plot(x, mid.values[sl], color="black", lw=0.7)   # your Kite: top / median / bottom all black
    p.plot(x, e9.values[sl], color="#e57373", lw=1.2, label="EMA 9")
    p.plot(x, e21.values[sl], color="#4db6ac", lw=1.2, label="EMA 21")
    up = v["close"] >= v["open"]
    w = 0.6
    forming = tf.startswith("range") and c.attrs.get("forming")
    for i, (o, h_, l_, c_) in enumerate(zip(v["open"], v["high"], v["low"], v["close"])):
        col = "#26a69a" if c_ >= o else "#ef5350"
        al = 0.45 if forming and i == len(v) - 1 else 1   # range chart: the bar still forming is drawn faint
        p.vlines(i, l_, h_, color=col, lw=0.8, alpha=al)
        p.add_patch(Rectangle((i - w / 2, min(o, c_)), w, max(abs(c_ - o), 0.05), color=col, alpha=al))
    if tf.startswith("range"):   # per-day CPR boxes (pink, pivot line blue) over that day's bars, like Kite's range chart
        days = np.array(v.index.date)
        for d_, lv in (c.attrs.get("cpr") or {}).items():
            idx = np.where(days == d_)[0]
            if lv and len(idx):
                tc, pv, bc = lv
                p.add_patch(Rectangle((idx[0] - 0.5, bc), idx[-1] - idx[0] + 1, tc - bc, facecolor="#f8bbd0",
                                      edgecolor="#c2185b", lw=0.6, alpha=0.5, zorder=0))
                p.hlines(pv, idx[0] - 0.5, idx[-1] + 0.5, color="#1e40ff", lw=1.0, zorder=1)
        lv = (c.attrs.get("cpr") or {}).get(now.date()) or (c.attrs.get("cpr") or {}).get(v.index[-1].date())
        if lv:
            p.text(0.01, 0.01, f"CPR {lv[2]:,.0f} / P {lv[1]:,.0f} / {lv[0]:,.0f}" +
                   ("  (Kite range-chart way; alerts use the real CPR)" if c.attrs.get("kite_cpr") else ""),
                   transform=p.transAxes, fontsize=6.5, color="#ad1457", fontweight="bold", va="bottom", ha="left",
                   bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="none", alpha=0.8))
        if c.attrs.get("up_at"):   # green / red: where this chart's next UP / DOWN bar finishes (5-min close)
            for lvl, col, lab in ((c.attrs["up_at"], "#2e7d32", "UP bar at"), (c.attrs["dn_at"], "#c62828", "DOWN bar at")):
                p.axhline(lvl, color=col, ls="--", lw=1.1)
                p.text(0.80, lvl, f"{lab} {lvl:,.0f}", transform=p.get_yaxis_transform(), fontsize=7, color=col,
                       fontweight="bold", ha="right", va="bottom" if col == "#2e7d32" else "top")
    if tf in ("1m", "3m", "5m", "10m", "15m"):
        today = v[v.index.date == now.date()]
        f15 = today[today.index.time < dt.time(9, 30)]
        if len(f15) and zone:   # first-15-min zone box (hidden when the range-bar boxes are drawn), like the zone in the channel chart
            i0 = int(np.where(v.index == f15.index[0])[0][0])
            p.add_patch(Rectangle((i0 - 0.5, f15["low"].min()), len(v) - i0, f15["high"].max() - f15["low"].min(),
                                  facecolor="#fff3e0", edgecolor="#333", lw=0.8, alpha=0.55, zorder=0))
        if tf == "1m":   # running 15-min block
            start = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)
            blk = v[v.index >= start]
            if len(blk):
                i0 = len(v) - len(blk)
                col = "#c8e6c9" if blk["close"].iloc[-1] >= blk["open"].iloc[0] else "#ffcdd2"
                p.axvspan(i0 - 0.5, len(v) - 0.5, color=col, alpha=0.5, zorder=0)
    last = float(cl.iloc[-1])
    p.axhline(last, color="#43a047", ls="--", lw=0.8)
    # price tag ON the right price scale (like Kite), outside the plot, so the Bollinger band stays visible
    p.text(1.005, last, f"{last:,.2f}", va="center", ha="left", fontsize=8 if big else 7, color="white", fontweight="bold",
           transform=p.get_yaxis_transform(), clip_on=False, zorder=10,
           bbox=dict(boxstyle="larrow,pad=0.25", fc="#43a047", ec="none"))
    p.set_title(f"{name}  {LABEL.get(tf, tf)}" + (f" {c.attrs.get('R', 0):g} pts" if tf.startswith("range") else "") + f"  {now:%d %b %H:%M}" + (f"   {title}" if title else ""), loc="left", fontsize=11 if big else 10, fontweight="bold")
    p.legend(loc="upper left", fontsize=7, frameon=False)
    vb = ax[1]
    if "volume" in v and v["volume"].notna().any():
        vb.bar(x, v["volume"].fillna(0), color=np.where(up, "#80cbc4", "#ef9a9a"), width=0.8)
        vb.text(0.01, 0.8, f"volume ({vsrc})", transform=vb.transAxes, fontsize=7)
    else:
        vb.text(0.5, 0.5, "Volume not available", ha="center", va="center", transform=vb.transAxes, color="#999")
    m = ax[2]
    hfull = (macd - sig)
    hist = hfull.values[sl]
    rising = (hfull.diff() >= 0).values[sl]   # your Kite: increasing bar green, decreasing bar red
    m.bar(x, hist, color=np.where(rising, "#5cd65c", "#e53935"), width=0.8)
    m.plot(x, macd.values[sl], color="#222", lw=0.9); m.plot(x, sig.values[sl], color="#e53935", lw=0.9)
    m.text(0.01, 0.8, f"MACD (12,26,9)  {macd.iloc[-1]:.2f} / {sig.iloc[-1]:.2f}", transform=m.transAxes, fontsize=7)
    a = ax[3]
    a.plot(x, ax_adx.values[sl], color="#222", lw=0.9); a.plot(x, pdi.values[sl], color="#5cd65c", lw=0.9)
    a.plot(x, mdi.values[sl], color="#e53935", lw=0.9)
    a.text(0.01, 0.8, f"ADX (14,14) {ax_adx.iloc[-1]:.1f} | +DI {pdi.iloc[-1]:.1f} | -DI {mdi.iloc[-1]:.1f}", transform=a.transAxes, fontsize=7)
    rr = ax[4]
    rr.plot(x, r.values[sl], color="#222", lw=0.9)
    for y in (20, 80):   # your Kite RSI zones
        rr.axhline(y, color="#555", lw=0.6)
    rr.set_ylim(0, 100); rr.text(0.01, 0.78, f"RSI (14) {r.iloc[-1]:.1f}", transform=rr.transAxes, fontsize=7)
    s = ax[5]
    s.plot(x, sk.values[sl], color="#222", lw=0.9); s.plot(x, sdd.values[sl], color="#e53935", lw=0.9)
    for y in (30, 70):   # your Kite Stochastics zones
        s.axhline(y, color="#555", lw=0.6)
    s.set_ylim(0, 100); s.text(0.01, 0.78, f"Stochastics (5,5,5) {sk.iloc[-1]:.1f} / {sdd.iloc[-1]:.1f}", transform=s.transAxes, fontsize=7)
    for k_ in ax:
        k_.yaxis.tick_right(); k_.grid(color="#eee", lw=0.6); k_.set_xlim(-1, len(v) + 1)
    step = max(1, len(v) // (6 if big else 4))
    ticks = list(v.index[::step])
    if tf in ("1d", "1w", "1mo"):
        labels = [t.strftime({"1d": "%d %b", "1w": "%d %b %y", "1mo": "%b %Y"}[tf]) for t in ticks]
    else:   # time only; the date goes under the time where the day changes (when the window spans days)
        multi = len(set(v.index.date)) > 1
        labels = [t.strftime("%H:%M") + (t.strftime("\n%d %b") if multi and (i == 0 or t.date() != ticks[i - 1].date()) else "")
                  for i, t in enumerate(ticks)]
    s.set_xticks(x[::step]); s.set_xticklabels(labels)


def render(kite, now, cfg=None, tf="1m", title="", path=OUT, sym="NIFTY 50", candles=None, live_px=None, marks=None, ranges=False):
    """See _render. live_px = live price for the last candle (live chart); marks = [(level, label)] lines on 1m/5m.
    ranges=True: NIFTY candle charts also get the range-bar boxes, UP/DOWN lines and CPR box (used only in the
    SK Live Charts group). Main-chat charts (Chart, good, alerts, Live) stay plain candles."""
    with _LOCK:
        return _render(kite, now, cfg, tf, title, path, sym, candles, live_px, marks, ranges)


def _render(kite, now, cfg=None, tf="1m", title="", path=OUT, sym="NIFTY 50", candles=None, live_px=None, marks=None, ranges=False):
    """Draw the chart and return the PNG path (raises on failure; callers fall back to text).
    tf can be one timeframe ("5m") or several ("1m,5m,15m" / list): several = side-by-side columns in ONE picture.
    candles = how many recent candles each column shows (alerts: greeks_chart_candles, default 15); indicators still use full history."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    tfs = expand([t for t in (tf.replace(" ", ",").split(",") if isinstance(tf, str) else tf) if t])
    tfs = [tf_of(t) for t in tfs if tf_of(t)][:4] or ["1m"]
    data = []
    for t in tfs:
        c, name, vsrc = frames(kite, now, t, sym, live=live_px is not None, cfg=cfg)
        if not t.startswith("range"):
            c = live_candle(c, t, now, live_px)
        if len(c) < (12 if t.startswith("range") else 30):
            raise ValueError(f"not enough {t} candles yet" + (" - try a smaller /set rangebar_pts" if t.startswith("range") else ""))
        data.append((t, c, name, vsrc))
    k = len(tfs)
    zoom = {}   # setting chart_zoom "1m:20,5m:20" = in combined pictures show only the last 20 candles of 1m and 5m
    for part in str((cfg or {}).get("chart_zoom", "1m:20,5m:20") or "").split(","):
        if ":" in part and tf_of(part.split(":")[0].strip()) and part.split(":")[1].strip().isdigit():
            zoom[tf_of(part.split(":")[0].strip())] = max(10, int(part.split(":")[1]))
    plt.rcParams.update({"font.size": 9 if k == 1 else 8})
    hr = [5, 1.2, 1.4, 1.4, 1.2, 1.2]
    if k == 4:   # 2 x 2 grid (1m 5m / 15m 30m): tall picture that fits a phone held upright
        fig = plt.figure(figsize=(11.2, 19.5), dpi=110)
        outer = fig.add_gridspec(2, 2, hspace=0.12, wspace=0.16)
        cols = []
        for j in range(4):
            inner = outer[j // 2, j % 2].subgridspec(6, 1, height_ratios=hr, hspace=0.06)
            first = fig.add_subplot(inner[0])
            cols.append([first] + [fig.add_subplot(inner[i], sharex=first) for i in range(1, 6)])
            for a_ in cols[-1][:-1]:
                a_.tick_params(labelbottom=False)
    else:
        fig, ax = plt.subplots(6, k, figsize=(7.2 if k == 1 else 5.6 * k, 11.5), dpi=110, sharex="col", squeeze=False,
                               gridspec_kw={"height_ratios": hr, "hspace": 0.06, "wspace": 0.16})
        cols = [list(ax[:, j]) for j in range(k)]
    shown = []
    boxes_on = ranges and (cfg or {}).get("rangebar_chart", True) and (cfg or {}).get("rangebar_boxes", True)
    for j, (t, c, name, vsrc) in enumerate(data):
        shown.append(min(len(c), candles or (SHOW.get(t, 120) if k == 1 else zoom.get(t) or COMBO_SHOW.get(t, 60))))
        _draw(cols[j], c, name, vsrc, t, now, title if j == 0 else "", shown[j], big=k == 1,
              zone=not (boxes_on and name == "NIFTY 50" and t in ("1m", "5m", "15m", "30m")))
        if marks and t in ("1m", "5m"):   # your paper entries: dotted line at the NIFTY level you bought
            a0 = cols[j][0]
            lo_, hi_ = a0.get_ylim()
            for lvl, lab in marks:
                if lo_ <= lvl <= hi_:
                    a0.axhline(lvl, color="#1565c0", ls=":", lw=1.4)
                    a0.text(0.30, lvl, lab, color="#1565c0", fontsize=8, fontweight="bold", va="bottom",
                            transform=a0.get_yaxis_transform())
                else:
                    a0.text(0.30, 0.97 if lvl > hi_ else 0.03, f"{lab} ({'above' if lvl > hi_ else 'below'})", color="#1565c0",
                            fontsize=8, fontweight="bold", va="top" if lvl > hi_ else "bottom", transform=a0.transAxes)
                a0.set_ylim(lo_, hi_)
    if ranges and (cfg or {}).get("rangebar_chart", True) and any(d[2] == "NIFTY 50" for d in data):
        try:   # range-bar UP/DOWN lines + pink CPR box on the NIFTY price panels (rangebar.py)
            import rangebar
            rv = rangebar.levels(kite, now, cfg)
            if rv:
                RMAP = {"1m": "range1", "5m": "range", "15m": "range15", "30m": "range30"}
                for j, (t, c, name, vsrc) in enumerate(data):
                    if name == "NIFTY 50" and t in ("1m", "3m", "5m", "10m", "15m", "30m"):
                        v = dict(rv)
                        if t in RMAP and (cfg or {}).get("rangebar_boxes", True):
                            try:   # MERGED: that timeframe's own Kite range bars as boxes behind the candles
                                rb = frames(kite, now, RMAP[t], sym, cfg=cfg)[0]
                                rangebar.boxes(cols[j][0], c.index[-shown[j]:], rb, now)
                                v.update(up_at=rb.attrs["up_at"], dn_at=rb.attrs["dn_at"])
                            except Exception as e:
                                print("range boxes failed:", t, e)
                        rangebar.draw(cols[j][0], v, t)
        except Exception as e:
            print("range bar chart lines failed:", e)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    fig.savefig(path, bbox_inches="tight")
    plt.close(fig)
    return path
