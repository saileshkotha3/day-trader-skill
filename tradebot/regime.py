"""Put/Call-day strategy (paper trading only).

Morning: PUT day if yesterday's NIFTY close < its 20-day SMA, else CALL day.

CALL day - ATM CE on dips (5-min chart, Stochastics 5,5,5):
  15m: close > EMA21 and MACD histogram > 0 or rising
  5m : a dip touched the BB(20,2) middle or EMA21 in the last 6 bars, close back above EMA21,
       Stoch %K crosses above %D with %K below 50 before the cross
  entry: NIFTY breaks the signal bar's high within the next 3 bars -> buy ATM CE
  extra exit: a 5m close below the dip's low

PUT day - failed-rally ATM PE (1-min chart, Stochastics 5,3,3), first signal of the day only:
  3m, 5m, 15m all bearish (close < BB mid and EMA21, MACD hist < 0, -DI > +DI)
  1m: ADX > 25 with -DI > +DI; %K bounced to 50-90 while price stays under BB mid and EMA21,
      no candle touched the upper band in the last 15 bars, then %K crosses below %D
  entry: next bar -> buy ATM PE
  extra exit: 1m MACD histogram crosses above 0

Both: stop -10 option points, trail 8 points below the best price once +8, flat by the time limit,
max trades a day, stop after 2 losing trades.
"""
import csv
import datetime as dt
import os

import numpy as np
import pandas as pd

import strategy as S

DEFAULTS = {
    "rg_lots": 5, "rg_stop_pts": 10, "rg_trail_start": 8, "rg_trail_pts": 8,
    "rg_max_trades": 2, "rg_max_losses": 2,
    "rg_call_first": "09:20", "rg_call_last": "12:00", "rg_call_flat": "12:15",
    "rg_put_first": "09:30", "rg_put_last": "15:10", "rg_put_flat": "15:20",
    "rg_sma_days": 20, "rg_slippage": 0.5,
}


def C(cfg, k):
    return cfg.get(k, DEFAULTS[k])


# ---------------- indicators ----------------
def ema(s, n):
    return s.ewm(span=n, adjust=False).mean()


def macdh(c):
    m = ema(c, 12) - ema(c, 26)
    return m - ema(m, 9)


def stoch(x, k=5, smooth=5, d=5):
    ll, hh = x.low.rolling(k).min(), x.high.rolling(k).max()
    K = ((x.close - ll) / (hh - ll) * 100).rolling(smooth).mean()
    return K, K.rolling(d).mean()


def completed(n1, minutes, at):
    """Bars of `minutes` that have fully closed by `at`."""
    x = S.resample(n1, f"{minutes}min")
    return x[x.index + pd.Timedelta(minutes=minutes) <= at]


def day_type(daily, day, cfg):
    prev = daily[daily.index.date < day]
    n = C(cfg, "rg_sma_days")
    if len(prev) < n:
        return None, None, None
    pc, sma = float(prev.close.iloc[-1]), float(prev.close.tail(n).mean())
    return ("PUT" if pc < sma else "CALL"), pc, sma


def bearish(x):
    if len(x) < 40:
        return False
    c = x.close
    p, m, _, _ = S.dmi(x.high, x.low, c)
    return bool(c.iloc[-1] < c.rolling(20).mean().iloc[-1] and c.iloc[-1] < ema(c, 21).iloc[-1]
                and macdh(c).iloc[-1] < 0 and m.iloc[-1] > p.iloc[-1])


def put_signal(n1, at):
    """Evaluate at a 1-min bar close. Returns dict or None."""
    x = n1[n1.index + pd.Timedelta(minutes=1) <= at]
    x = x.tail(400)
    if len(x) < 60 or x.index[-16].date() != x.index[-1].date():
        return None
    c = x.close
    K, D = stoch(x, 5, 3, 3)
    if not (K.iloc[-2] > D.iloc[-2] and K.iloc[-1] <= D.iloc[-1] and 50 <= K.iloc[-2] <= 90):
        return None
    mid = c.rolling(20).mean()
    ub = mid + 2 * c.rolling(20).std()
    if not (c.iloc[-1] < mid.iloc[-1] and c.iloc[-1] < ema(c, 21).iloc[-1]):
        return None
    if (x.high.tail(16) >= ub.tail(16)).any():
        return None
    p, m, adx, _ = S.dmi(x.high, x.low, c)
    if not (adx.iloc[-1] > 25 and m.iloc[-1] > p.iloc[-1]):
        return None
    if not all(bearish(completed(n1, k, at).tail(200)) for k in (3, 5, 15)):
        return None
    return {"side": "PE", "spot": float(c.iloc[-1]), "why": f"failed rally: %K {K.iloc[-2]:.0f}->{K.iloc[-1]:.0f} "
            f"crossed below %D, 1m ADX {adx.iloc[-1]:.0f} (-DI {m.iloc[-1]:.0f} > +DI {p.iloc[-1]:.0f}), 3m/5m/15m bearish"}


def call_signal(n1, at):
    """Evaluate at a 5-min bar close. Returns dict (with trigger = signal bar high) or None."""
    x5 = completed(n1, 5, at).tail(200)
    x15 = completed(n1, 15, at).tail(200)
    if len(x5) < 40 or len(x15) < 30:
        return None
    c15 = x15.close
    h15 = macdh(c15)
    if not (c15.iloc[-1] > ema(c15, 21).iloc[-1] and (h15.iloc[-1] > 0 or h15.iloc[-1] > h15.iloc[-2])):
        return None
    c = x5.close
    e21, mid = ema(c, 21), c.rolling(20).mean()
    K, D = stoch(x5, 5, 5, 5)
    if not (K.iloc[-2] <= D.iloc[-2] and K.iloc[-1] > D.iloc[-1] and K.iloc[-2] < 50):
        return None
    lvl = np.maximum(mid, e21).tail(6)
    if not (x5.low.tail(6) <= lvl * 1.0005).any():
        return None
    if not c.iloc[-1] > e21.iloc[-1]:
        return None
    return {"side": "CE", "spot": float(c.iloc[-1]), "trigger": float(x5.high.iloc[-1]),
            "dip_low": float(x5.low.tail(6).min()), "valid_until": at + pd.Timedelta(minutes=15),
            "why": f"dip to BB mid/EMA21 held, 5m Stoch %K {K.iloc[-2]:.0f}->{K.iloc[-1]:.0f} crossed above %D, 15m up"}


# ---------------- live paper engine ----------------
class RegimeLive:
    def __init__(self, cfg, kite, tg, now_fn, data_dir):
        self.cfg, self.kite, self.tg, self.now = cfg, kite, tg, now_fn
        self.csv = os.path.join(data_dir, "regime_trades.csv")
        self.paused = False
        self.reset_day(now_fn().date())

    # bot.py compatibility
    @property
    def trades(self):
        return self.day_trades

    def reset_day(self, day):
        self.day, self.pos, self.day_trades, self.day_net = day, None, [], 0.0
        self.losses, self.kind, self.pc, self.sma, self.announced = 0, None, None, None, False
        self.pending, self.put_done, self.last_1m, self.last_5m, self.login_nagged = None, False, None, None, False

    def _n1(self):
        n = self.now()
        return self.kite.candles(S_NIFTY, n - dt.timedelta(days=6), n)

    def _daily(self):
        n = self.now()
        return self.kite.candles(S_NIFTY, n - dt.timedelta(days=60), n, interval="day")

    def ensure_day_type(self):
        if self.kind is None:
            self.kind, self.pc, self.sma = day_type(self._daily(), self.day, self.cfg)
        return self.kind

    def window(self):
        k = "call" if self.kind == "CALL" else "put"
        return (S.hhmm(C(self.cfg, f"rg_{k}_first")), S.hhmm(C(self.cfg, f"rg_{k}_last")),
                S.hhmm(C(self.cfg, f"rg_{k}_flat")))

    def can_trade(self):
        return (len(self.day_trades) < C(self.cfg, "rg_max_trades") and self.losses < C(self.cfg, "rg_max_losses")
                and not (self.kind == "PUT" and self.put_done))

    def ltp(self, sym):
        """Option LTP by trading symbol (NFO)."""
        try:
            return float(self.kite.ltp([sym])[sym])
        except Exception:
            return None

    def spot(self):
        try:
            return float(self.kite.kc.ltp(["NSE:NIFTY 50"])["NSE:NIFTY 50"]["last_price"])
        except Exception:
            return None

    def tick(self):
        n = self.now()
        if n.date() != self.day:
            self.reset_day(n.date())
        if n.weekday() >= 5:
            return
        t = n.time()
        if dt.time(8, 45) <= t < dt.time(9, 15) and not self.login_nagged:
            self.login_nagged = True
            if not self.kite.logged_in():
                self.tg.send("Good morning. Kite is not logged in for today. Tap Login before 09:15.")
        if self.paused or t < dt.time(9, 16) or t > dt.time(15, 25):
            return
        if self.ensure_day_type() is None:
            return
        if not self.announced:
            self.announced = True
            self.tg.send(self.day_text() + "\nPaper trading only.")
        first, last, flat = self.window()
        minute = n.replace(second=0, microsecond=0)
        # ---- open position ----
        if self.pos:
            self.manage(n, minute, flat)
            return
        if not (first <= t < last) or not self.can_trade():
            self.pending = None
            return
        # ---- CALL day: wait for trigger break ----
        if self.kind == "CALL" and self.pending:
            if n > self.pending["valid_until"]:
                self.pending = None
            else:
                spot = self.spot()
                if spot and spot > self.pending["trigger"]:
                    self.enter(self.pending, spot, n)
                    self.pending = None
                return
        # ---- signal checks just after each bar closes ----
        if n.second < 3:
            return
        if self.kind == "PUT" and self.last_1m != minute:
            self.last_1m = minute
            sig = put_signal(self._n1(), pd.Timestamp(minute))
            if sig:
                self.enter(sig, sig["spot"], n)
        elif self.kind == "CALL" and minute.minute % 5 == 0 and self.last_5m != minute:
            self.last_5m = minute
            sig = call_signal(self._n1(), pd.Timestamp(minute))
            if sig:
                self.pending = sig
                self.tg.send(f"{minute:%H:%M} CALL SETUP: {sig['why']}. Buy ATM CE if NIFTY breaks "
                             f"{sig['trigger']:.1f} by {sig['valid_until']:%H:%M}.")

    def enter(self, sig, spot, n):
        o = self.kite.option(S.atm_strike(spot), sig["side"], self.day)
        if not o:
            self.tg.send(f"Signal {sig['side']} but option contract not found.")
            return
        px = self.ltp(o["symbol"])
        if not px:
            self.tg.send(f"Signal {sig['side']} but no price for {o['symbol']}.")
            return
        px += C(self.cfg, "rg_slippage")
        lots = int(C(self.cfg, "rg_lots"))
        qty = lots * self.cfg.get("lot_size", S.LOT)
        self.pos = {"side": sig["side"], "symbol": o["symbol"], "entry": px, "qty": qty, "t_in": n,
                    "stop": px - C(self.cfg, "rg_stop_pts"), "peak": px, "dip_low": sig.get("dip_low"), "why": sig["why"]}
        if sig["side"] == "PE":
            self.put_done = True
        self.tg.send(f"PAPER BUY {lots} lots ({qty}) {o['symbol']} @ {px:.2f}  [{self.kind} day]\n"
                     f"Why: {sig['why']}\nStop {self.pos['stop']:.2f}, trail {C(self.cfg, 'rg_trail_pts')} pts "
                     f"once +{C(self.cfg, 'rg_trail_start')}.")

    def manage(self, n, minute, flat):
        p = self.pos
        px = self.ltp(p["symbol"])
        if not px:
            return
        p["peak"] = max(p["peak"], px)
        if p["peak"] - p["entry"] >= C(self.cfg, "rg_trail_start"):
            p["stop"] = max(p["stop"], p["peak"] - C(self.cfg, "rg_trail_pts"))
        if px <= p["stop"]:
            return self.close(px, "trailing stop" if p["stop"] > p["entry"] - C(self.cfg, "rg_stop_pts") else "stop")
        if n.time() >= flat:
            return self.close(px, "time limit")
        if n.second >= 3:
            if p["side"] == "PE" and self.last_1m != minute:
                self.last_1m = minute
                x = self._n1()
                x = x[x.index + pd.Timedelta(minutes=1) <= pd.Timestamp(minute)]
                h = macdh(x.close)
                if len(h) > 2 and h.iloc[-1] > 0 >= h.iloc[-2]:
                    return self.close(px, "1m MACD crossed up")
            if p["side"] == "CE" and p.get("dip_low") and minute.minute % 5 == 0 and self.last_5m != minute:
                self.last_5m = minute
                x5 = completed(self._n1(), 5, pd.Timestamp(minute))
                if len(x5) and x5.close.iloc[-1] < p["dip_low"]:
                    return self.close(px, "5m close below dip low")

    def close(self, px, why):
        p = self.pos
        sell = px - C(self.cfg, "rg_slippage")
        gross = (sell - p["entry"]) * p["qty"]
        ch = S.charges(p["entry"] * p["qty"], sell * p["qty"])
        net = gross - ch
        self.day_net += net
        self.losses += net < 0
        row = {"date": self.day.isoformat(), "day_type": self.kind, "symbol": p["symbol"], "side": p["side"],
               "entry_time": p["t_in"].strftime("%H:%M:%S"), "entry": round(p["entry"], 2),
               "exit_time": self.now().strftime("%H:%M:%S"), "exit": round(sell, 2), "exit_reason": why,
               "qty": p["qty"], "gross": round(gross), "charges": round(ch), "net": round(net), "why_entry": p["why"]}
        self.day_trades.append(row)
        new = not os.path.exists(self.csv)
        with open(self.csv, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(row))
            if new:
                w.writeheader()
            w.writerow(row)
        self.tg.send(f"PAPER EXIT {p['symbol']} @ {sell:.2f} ({why})\nNet {net:+,.0f} (charges {ch:,.0f}) | day {self.day_net:+,.0f}")
        self.pos = None
        if not self.can_trade():
            self.tg.send("No more trades today (limit reached).")

    def force_flat(self):
        if self.pos:
            px = self.ltp(self.pos["symbol"])
            if px:
                self.close(px, "manual")

    # ---- texts for Telegram buttons ----
    def day_text(self):
        if self.kind is None:
            try:
                self.ensure_day_type()
            except Exception as e:
                return f"Day type unknown ({e}). Logged in?"
        if self.kind is None:
            return "Day type unknown (not enough daily data)."
        rel = "below" if self.kind == "PUT" else "above"
        plan = ("failed-rally ATM PE on 1m (first signal only)" if self.kind == "PUT"
                else "ATM CE on dips (5m/15m)")
        return (f"Today: {self.kind} DAY - yesterday's close {self.pc:,.0f} is {rel} the 20-day average "
                f"{self.sma:,.0f}.\nPlan: {plan}.")

    def signal_text(self):
        n = pd.Timestamp(self.now().replace(second=0, microsecond=0))
        out = [self.day_text()]
        try:
            n1 = self._n1()
            sig = put_signal(n1, n) if self.kind == "PUT" else call_signal(n1, n - pd.Timedelta(minutes=n.minute % 5))
            out.append(f"Signal now: {sig['why']}" if sig else "No signal on the last closed bar.")
        except Exception as e:
            out.append(f"Could not check: {e}")
        if self.pending:
            out.append(f"Waiting for NIFTY > {self.pending['trigger']:.1f} until {self.pending['valid_until']:%H:%M}.")
        return "\n".join(out)

    def status(self):
        lines = [f"Put/Call-day mode | {self.kind or '?'} day | trades {len(self.day_trades)}, net {self.day_net:+,.0f}"]
        for r in self.day_trades:
            lines.append(f" {r['entry_time'][:5]} {r['symbol']} {r['entry']}->{r['exit']} ({r['exit_reason']}) {r['net']:+}")
        if self.pos:
            p = self.pos
            lines.append(f"OPEN {p['symbol']} {p['qty']} @ {p['entry']:.2f}, stop {p['stop']:.2f}, best {p['peak']:.2f}")
        lines.append("Paused" if self.paused else "Running")
        return "\n".join(lines)

    def levels_text(self):
        if not self.pos:
            return "No open position.\n" + self.day_text()
        p = self.pos
        return f"OPEN {p['symbol']} {p['qty']} @ {p['entry']:.2f} | stop {p['stop']:.2f} | best {p['peak']:.2f}"


S_NIFTY = 256265
