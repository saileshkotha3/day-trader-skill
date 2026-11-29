"""4-rule NIFTY pattern: indicators, signal, sizing, charges, trade management.
Pure functions over pandas data; used by both backtest.py and live.py.
"""
import math
import datetime as dt
import numpy as np
import pandas as pd

LOT = 65  # NIFTY lot size (check NSE circulars; overridable in config)


# ---------------- indicators ----------------
def rsi(c, n=14):
    d = c.diff()
    u = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    l = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + u / l)


def macd_hist(c):
    m = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    return m - m.ewm(span=9, adjust=False).mean()


def dmi(h, l, c, n=14):
    up, dn = h.diff(), -l.diff()
    pdm = pd.Series(np.where((up > dn) & (up > 0), up, 0.0), index=h.index)
    mdm = pd.Series(np.where((dn > up) & (dn > 0), dn, 0.0), index=h.index)
    tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
    atr = tr.ewm(alpha=1 / n, adjust=False).mean()
    p = 100 * pdm.ewm(alpha=1 / n, adjust=False).mean() / atr
    m = 100 * mdm.ewm(alpha=1 / n, adjust=False).mean() / atr
    adx = (100 * (p - m).abs() / (p + m)).ewm(alpha=1 / n, adjust=False).mean()
    return p, m, adx, atr


def supertrend_dir(h, l, c, n=10, k=3):
    _, _, _, atr = dmi(h, l, c, n)
    hl = (h + l) / 2
    ub, lb, cc = (hl + k * atr).values, (hl - k * atr).values, c.values
    fu, fl, d = ub.copy(), lb.copy(), np.ones(len(c))
    for i in range(1, len(c)):
        fu[i] = ub[i] if ub[i] < fu[i - 1] or cc[i - 1] > fu[i - 1] else fu[i - 1]
        fl[i] = lb[i] if lb[i] > fl[i - 1] or cc[i - 1] < fl[i - 1] else fl[i - 1]
        d[i] = 1 if cc[i] > fu[i - 1] else (-1 if cc[i] < fl[i - 1] else d[i - 1])
    return pd.Series(d, index=c.index)


def stochrsi_k(c, n=14, k=14, s=3):
    r = rsi(c, n)
    return ((r - r.rolling(k).min()) / (r.rolling(k).max() - r.rolling(k).min()) * 100).rolling(s).mean()


def resample(df1m, rule):
    return df1m.resample(rule, label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()


# ---------------- signal ----------------
def evaluate(nifty1m, at, cfg):
    """Return dict with CE/PE alignment, stoch and the ON direction ('CE','PE' or None),
    using only 5-min / 15-min bars fully closed by `at`."""
    x5 = resample(nifty1m, "5min")
    x5 = x5[x5.index + pd.Timedelta(minutes=5) <= at]
    x15 = resample(nifty1m, "15min")
    x15 = x15[x15.index + pd.Timedelta(minutes=15) <= at]
    if len(x5) < 60 or len(x15) < 30:
        return {"dir": None, "error": "warm-up"}
    c, h, l = x5.close, x5.high, x5.low
    r = rsi(c).iloc[-1]
    h5 = macd_hist(c).iloc[-1]
    p, m, adx, _ = dmi(h, l, c)
    e21 = c.ewm(span=21, adjust=False).mean().iloc[-1]
    st = supertrend_dir(h, l, c).iloc[-1]
    h15 = macd_hist(x15.close).iloc[-1]
    k = stochrsi_k(c).iloc[-1]
    S = c.iloc[-1]
    out = {"spot": float(S), "rsi5": float(r), "stoch5": float(k), "adx5": float(adx.iloc[-1]),
           "st": "UP" if st > 0 else "DOWN", "dir": None, "bar": str(x5.index[-1] + pd.Timedelta(minutes=5))}
    lo, hi = cfg["stoch_low"], cfg["stoch_high"]
    # strong trend: allow a more stretched StochRSI (pattern v2)
    if cfg.get("adx_strong", 0) and adx.iloc[-1] >= cfg["adx_strong"]:
        hi = cfg.get("stoch_high_strong", hi)
    for side, s in (("CE", 1), ("PE", -1)):
        checks = [s * (r - 50) > 0, s * h5 > 0, s * (p.iloc[-1] - m.iloc[-1]) > 0,
                  s * (S - e21) > 0, s * st > 0, s * h15 > 0]
        al = int(sum(checks))
        kd = k if s > 0 else 100 - k
        out[side] = {"align": al, "stoch_dir": round(float(kd), 1)}
        if al >= cfg["min_align"] and lo < kd < hi:
            out["dir"] = side
    t = at.time()
    if not (hhmm(cfg["first_entry"]) <= t < hhmm(cfg["last_entry"])):
        out["dir"] = None
    return out


def hhmm(s):
    h, m = s.split(":")
    return dt.time(int(h), int(m))


def atm_strike(spot, step=50):
    return int(round(spot / step) * step)


# ---------------- sizing & charges ----------------
def lots_for(cfg):
    """Size from risk: lots = risk_per_trade / (stop_pts * lot), capped by max_lots and by capital."""
    lot = cfg.get("lot_size", LOT)
    risk_lots = int(cfg["capital"] * cfg["risk_per_trade_pct"] / 100 // (cfg["stop_pts"] * lot))
    return max(1, min(risk_lots, cfg["max_lots"]))


def cap_lots_by_premium(lots, premium, cfg):
    lot = cfg.get("lot_size", LOT)
    afford = int(cfg["capital"] // (premium * lot)) if premium > 0 else lots
    return max(1, min(lots, afford))


def charges(buy_val, sell_val, orders=2, stt=0.0015, txn=0.0003553):
    """Zerodha-style F&O option charges at 2026 rates. orders = executed orders (buy+sells)."""
    turnover = buy_val + sell_val
    t = txn * turnover
    sebi = turnover * 1e-6
    brok = 20 * orders
    return brok + stt * sell_val + t + sebi + 0.00003 * buy_val + 0.18 * (brok + t + sebi)


# ---------------- trade management ----------------
class Position:
    """One long option position with stop / breakeven / half-out / runner logic."""

    def __init__(self, side, symbol, entry, qty, t, cfg):
        self.side, self.symbol, self.entry, self.qty, self.t_in, self.cfg = side, symbol, entry, qty, t, cfg
        self.stop = entry - cfg["stop_pts"]
        self.be_done = False
        self.half_done = False
        self.open_qty = qty
        self.peak = entry
        self.exits = []  # (time, price, qty, reason)

    def _exit(self, t, px, q, why):
        q = min(q, self.open_qty)
        if q <= 0:
            return
        self.exits.append((t, px, q, why))
        self.open_qty -= q

    def on_bar(self, t, o, h, l, c):
        """1-min bar update (backtest). Conservative: if stop and a profit level are in the
        same bar, the stop is taken first."""
        cfg = self.cfg
        if self.open_qty <= 0:
            return
        if l <= self.stop:
            why = "trailing stop" if self.stop > self.entry - cfg["stop_pts"] + 1e-9 and cfg.get("trail_pts", 0) else \
                ("stop" if not self.be_done else "breakeven")
            self._exit(t, self.stop, self.open_qty, why)
            return
        # trailing stop: follows the highest price by trail_pts, never moves down
        self.peak = max(self.peak, h)
        if cfg.get("trail_pts", 0) > 0 and self.peak - self.entry >= cfg.get("trail_start_pts", 0):
            self.stop = max(self.stop, self.peak - cfg["trail_pts"])
        if not self.be_done and h >= self.entry + cfg["be_trigger_pts"]:
            self.be_done = True
            self.stop = max(self.stop, self.entry)
        tgt = self.entry + cfg["target_pts"]
        if cfg["target_pts"] > 0 and not self.half_done and h >= tgt:
            self.half_done = True
            if cfg["runner"] and self.qty >= 2 * cfg.get("lot_size", LOT):
                half = (self.qty // cfg.get("lot_size", LOT) // 2) * cfg.get("lot_size", LOT)
                self._exit(t, tgt, half, "target (half)")
                self.stop = max(self.stop, self.entry + cfg.get("runner_lock_pts", 0))
            else:
                self._exit(t, tgt, self.open_qty, "target")

    def on_tick(self, t, ltp):
        self.on_bar(t, ltp, ltp, ltp, ltp)

    def force_exit(self, t, px, why):
        self._exit(t, px, self.open_qty, why)

    @property
    def closed(self):
        return self.open_qty <= 0

    def pnl(self):
        lot = self.cfg.get("lot_size", LOT)
        buy = self.entry * self.qty
        sell = sum(px * q for _, px, q, _ in self.exits)
        gross = sell - buy
        ch = charges(buy, sell, orders=1 + len(self.exits))
        return gross, ch, gross - ch
