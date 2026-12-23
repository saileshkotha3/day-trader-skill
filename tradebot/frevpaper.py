"""FAILED-BREAKOUT REVERSAL paper book (🔁). Paper only: reads Kite data, never places an order.

Idea (tested on 1 year of NIFTY 1-min data, Dec 2025 - Dec 2026, 10 lots, after charges):
  * a 5-min breakout above the last 20 candles' high (or breakdown below the low) HOLDS for 3 candles,
    then FAILS: a 5-min candle closes 0.5 ATR back beyond the level within the next 12 candles (= the dark-red
    "✗ failed" marker on the web chart; quick "fakes" are skipped);
  * then within 15 minutes the 1-min chart must agree with the reversal: price < EMA 9 < EMA 21, RSI 14 < 45,
    MACD histogram < 0 and -DI > +DI with ADX > 20 (mirror for a CE);
  * buy the opposite ATM option (failed CE breakout -> PE, failed PE breakdown -> CE), frev_lots lots;
  * exit when NIFTY touches the 5-min middle Bollinger band (20 x 5 min = 100-min average), or the stop just
    beyond the failed high/low (+0.1 ATR), or at 15:15.
  Backtest: 34 trades/year (2-3 a month), 81-92% wins, about +Rs 49,000/year at 10 lots, worst trade about
  -Rs 12,800, biggest drop about -Rs 14,800. Few trades: the real win rate could be anywhere from ~70% to ~90%.
  This book checks it on LIVE option prices. Results: /frev (🔁 button).
"""
import datetime as dt
import json
import os

import numpy as np
import pandas as pd

import strategy as S

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BOOK = os.path.join(DATA, "frev_paper.json")
NIFTY_TOKEN = 256265
SLIP = 0.5
DEFAULTS = dict(frev_on=True, frev_lots=10, frev_maxn=3, frev_wait=15, frev_last="14:45", frev_flat="15:15")
LOOK = 20


def g(cfg, k):
    return cfg.get(k, DEFAULTS[k])


def load():
    try:
        with open(BOOK) as fh:
            B = json.load(fh)
    except (OSError, ValueError):
        B = {}
    for k, v in (("open", None), ("closed", []), ("seen", []), ("pending", None), ("days", {})):
        B.setdefault(k, v)
    return B


def save(B):
    os.makedirs(DATA, exist_ok=True)
    B["seen"] = B["seen"][-300:]
    tmp = BOOK + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(B, fh, indent=1, default=str)
    os.replace(tmp, BOOK)


# ---------------- indicators (same formulas as the backtest) ----------------
def five_min(m1):
    """1-min bars (DatetimeIndex) -> 5-min bars aligned to 09:15, with ATR 14 and 20-bar middle band."""
    d = m1.index.normalize()
    slot = ((m1.index.hour * 60 + m1.index.minute - 555) // 5)
    grp = m1.groupby([d, slot])
    b = grp.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"))
    b["t"] = grp.apply(lambda x: x.index[0]).values
    b["n"] = grp.size().values
    b = b.reset_index(drop=True)
    tr = np.maximum(b.high - b.low, np.maximum(abs(b.high - b.close.shift()), abs(b.low - b.close.shift())))
    b["atr"] = tr.ewm(alpha=1 / 14, adjust=False).mean()
    b["mid"] = b.close.rolling(20).mean()
    b["day"] = b.t.dt.date
    b["mins"] = b.t.dt.hour * 60 + b.t.dt.minute - 555
    return b


def one_min_ind(m1):
    c = m1.close
    x = pd.DataFrame(index=m1.index)
    x["close"] = c
    x["e9"] = c.ewm(span=9, adjust=False).mean()
    x["e21"] = c.ewm(span=21, adjust=False).mean()
    dl = c.diff()
    up, dn = dl.clip(lower=0), -dl.clip(upper=0)
    x["rsi"] = 100 - 100 / (1 + up.ewm(alpha=1 / 14, adjust=False).mean() / dn.ewm(alpha=1 / 14, adjust=False).mean())
    macd = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
    x["macdh"] = macd - macd.ewm(span=9, adjust=False).mean()
    tr = np.maximum(m1.high - m1.low, np.maximum(abs(m1.high - c.shift()), abs(m1.low - c.shift())))
    atr = tr.ewm(alpha=1 / 14, adjust=False).mean()
    hd, ld = m1.high.diff(), -m1.low.diff()
    pdm = hd.where((hd > 0) & (hd > ld), 0)
    ndm = ld.where((ld > 0) & (ld > hd), 0)
    x["pdi"] = 100 * pdm.ewm(alpha=1 / 14, adjust=False).mean() / atr
    x["ndi"] = 100 * ndm.ewm(alpha=1 / 14, adjust=False).mean() / atr
    x["adx"] = (100 * abs(x.pdi - x.ndi) / (x.pdi + x.ndi)).ewm(alpha=1 / 14, adjust=False).mean()
    x["mid100"] = c.rolling(100).mean()      # = 5-min middle Bollinger band, updated every minute
    return x


def confirm(r, trade):
    """1-min agreement with the reversal trade ('PE' or 'CE')."""
    if trade == "PE":
        return r.close < r.e9 < r.e21 and r.rsi < 45 and r.macdh < 0 and r.ndi > r.pdi and r.adx > 20
    return r.close > r.e9 > r.e21 and r.rsi > 55 and r.macdh > 0 and r.pdi > r.ndi and r.adx > 20


def failed_setups(b, last_mins=330):
    """All FAILED breakouts in the 5-min bars b (completed bars only). Each: dict with the fail bar index k,
    trade side (opposite of the breakout), stop price, the fail bar's middle band, and a key."""
    H, L, C, A, MID, DAY, MINS, T = (b[k].values for k in ("high", "low", "close", "atr", "mid", "day", "mins", "t"))
    out = []
    for side in (1, -1):                     # side of the ORIGINAL breakout
        h, l, c = (H, L, C) if side > 0 else (-L, -H, -C)
        last = -99
        for i in range(LOOK + 1, len(b)):
            lvl = h[i - LOOK:i].max()
            prev = h[i - LOOK - 1:i - 1].max()
            if not c[i] > lvl or c[i - 1] > prev or i - last < 5:
                continue
            last = i
            if any(c[j] < lvl for j in range(i + 1, min(i + 4, len(b)))):
                continue                         # quick fake: skipped
            if i + 3 >= len(b):
                continue                         # not held 3 candles yet
            k = next((j for j in range(i + 4, min(i + 16, len(b))) if c[j] < lvl - 0.5 * A[i]), None)
            if k is None or DAY[k] != DAY[i] or MINS[k] > last_mins:
                continue
            ext = max(h[i:k + 1])
            stop = (ext + 0.1 * A[k]) if side > 0 else (-ext - 0.1 * A[k])
            out.append(dict(k=k, trade="PE" if side > 0 else "CE", stop=float(stop), mid=float(MID[k]),
                            lvl=float(lvl if side > 0 else -lvl), t_fail=pd.Timestamp(T[k]),
                            key=f"{pd.Timestamp(T[i]):%Y-%m-%d %H:%M}:{'up' if side > 0 else 'down'}"))
    return out


# ---------------- live engine ----------------
class Engine:
    def __init__(self):
        self.day, self.hist, self.lot, self.last_min, self.last_px = None, None, 65, None, 0.0
        self.ind = None

    def _bars(self, kite, now):
        today = now.date()
        if self.day != today:
            try:
                self.hist = kite.candles(NIFTY_TOKEN, today - dt.timedelta(days=6), dt.datetime.combine(today, dt.time(9, 0)))
                inst = kite.instruments()
                if "lot_size" in inst:
                    exps = sorted(e for e in inst["expiry"].unique() if e >= today)
                    self.lot = int(inst[inst["expiry"] == exps[0]]["lot_size"].iloc[0])
            except Exception as e:
                print("frev: day start failed:", e)
                return None
            self.day = today
        at = now.replace(second=0, microsecond=0)
        c = kite.candles(NIFTY_TOKEN, dt.datetime.combine(today, dt.time(9, 15)), at)
        c = c[c.index < at]                      # completed 1-min bars only
        m1 = pd.concat([self.hist, c]) if self.hist is not None else c
        return m1[~m1.index.duplicated(keep="last")].sort_index()

    def tick(self, cfg, kite, tg, now):
        if not g(cfg, "frev_on") or now.weekday() >= 5 or not (dt.time(9, 16) <= now.time() <= dt.time(15, 29)):
            return
        B = load()
        minute = now.strftime("%H:%M")
        new_min = minute != self.last_min
        if not new_min and not (B.get("open") and now.timestamp() - self.last_px >= 3):
            return
        if not kite.logged_in():
            return
        self.last_px = now.timestamp()
        msgs = []
        if new_min:
            self.last_min = minute
            try:
                m1 = self._bars(kite, now)
            except Exception as e:
                print("frev: candles failed:", e)
                m1 = None
            if m1 is not None and len(m1) > 150:
                self.ind = one_min_ind(m1)
                self._scan(cfg, kite, now, B, m1, msgs)
        if B.get("open"):
            self._manage(cfg, kite, now, B, msgs)
        save(B)
        for x in msgs:
            tg.send(x)

    def _scan(self, cfg, kite, now, B, m1, msgs):
        today = now.date().isoformat()
        D = B["days"].setdefault(today, dict(n=0))
        b = five_min(m1)
        b = b[b.t + pd.Timedelta(minutes=5) <= pd.Timestamp(now.replace(second=0, microsecond=0))]   # completed 5-min bars
        b = b.reset_index(drop=True)
        last = dt.datetime.strptime(g(cfg, "frev_last"), "%H:%M")
        for s in failed_setups(b, last.hour * 60 + last.minute - 555):
            if s["key"] in B["seen"] or s["t_fail"].date() != now.date():
                continue
            B["seen"].append(s["key"])
            end = s["t_fail"] + pd.Timedelta(minutes=5)
            if pd.Timestamp(now) - end > pd.Timedelta(minutes=int(g(cfg, "frev_wait"))):
                continue                          # found too late (bot was off): skip
            B["pending"] = dict(s, t_fail=str(s["t_fail"]), start=str(end),
                                until=str(end + pd.Timedelta(minutes=int(g(cfg, "frev_wait")))))
            msgs.append(f"\U0001f501 Failed {'breakout' if s['trade'] == 'PE' else 'breakdown'} at {s['lvl']:,.0f} (5m). "
                        f"Watching 1m for a {s['trade']} entry until {B['pending']['until'][11:16]}.")
        P = B.get("pending")
        if not P:
            return
        if pd.Timestamp(now) > pd.Timestamp(P["until"]):
            B["pending"] = None
            return
        if B.get("open") or D["n"] >= int(g(cfg, "frev_maxn")):
            return
        if self.ind.index[-1] < pd.Timestamp(P.get("start", P["t_fail"])):
            return                                # first 1-min candle AFTER the failed 5-min candle (as tested)
        r = self.ind.iloc[-1]
        if not confirm(r, P["trade"]):
            return
        spot = float(r.close)
        sg = -1 if P["trade"] == "PE" else 1
        if sg * (P["mid"] - spot) <= 0 or sg * (P["stop"] - spot) >= 0:
            B["pending"] = None                   # target already reached or stop already passed
            return
        self._enter(cfg, kite, now, B, D, P, spot, msgs)
        B["pending"] = None

    def _enter(self, cfg, kite, now, B, D, P, spot, msgs):
        side = P["trade"]
        strike = int(round(spot / 50) * 50)
        o = kite.option(strike, side, now.date())
        if not o:
            msgs.append(f"\U0001f501 {side} setup but no contract {strike}{side} found - skipped.")
            return
        ltp = kite.ltp([o["symbol"]])[o["symbol"]]
        entry = round(ltp + SLIP, 2)
        q = int(g(cfg, "frev_lots")) * self.lot
        B["open"] = dict(sym=o["symbol"], side=side, qty=q, entry=entry, last=ltp, spot=spot, stop=P["stop"],
                         mid=P["mid"], time=now.isoformat(timespec="seconds"), key=P["key"])
        D["n"] += 1
        msgs.append(f"\U0001f501 PAPER BUY {o['symbol']} {q} @ {entry:,.2f}\n"
                    f"NIFTY {spot:,.0f} · target mid band ~{P['mid']:,.0f} ({P['mid'] - spot:+.0f}) · stop {P['stop']:,.0f} ({P['stop'] - spot:+.0f})")

    def _manage(self, cfg, kite, now, B, msgs):
        p = B["open"]
        try:
            spot = float(kite.kc.ltp(["NSE:NIFTY 50"])["NSE:NIFTY 50"]["last_price"])
            ltp = kite.ltp([p["sym"]])[p["sym"]]
        except Exception as e:
            print("frev ltp failed:", e)
            return
        p["last"] = ltp
        sg = -1 if p["side"] == "PE" else 1
        tgt = float(self.ind["mid100"].iloc[-1]) if self.ind is not None and not np.isnan(self.ind["mid100"].iloc[-1]) else p["mid"]
        p["mid"] = tgt
        flat = dt.datetime.strptime(g(cfg, "frev_flat"), "%H:%M").time()
        why = None
        if p["time"][:10] != now.date().isoformat():
            why = "left open from an earlier day"
        elif sg * (spot - tgt) >= 0:
            why = "target: middle band"
        elif sg * (spot - p["stop"]) <= 0:
            why = "stop"
        elif now.time() >= flat:
            why = "time " + g(cfg, "frev_flat")
        if not why:
            return
        sell = round(ltp - SLIP, 2)
        q = p["qty"]
        net = (sell - p["entry"]) * q - S.charges(p["entry"] * q, sell * q)
        p.update(exit=sell, exit_time=now.isoformat(timespec="seconds"), why=why, net=round(net), exit_spot=spot)
        B["closed"].append(p)
        B["open"] = None
        tot = sum(x["net"] for x in B["closed"])
        msgs.append(f"\U0001f501 SELL {p['sym']} @ {sell:,.2f} ({why}) {sell - p['entry']:+.2f} pts = Rs {net:+,.0f}\n"
                    f"Book: {len(B['closed'])} trades, Rs {tot:+,.0f}")


def report(cfg):
    B = load()
    cl = B["closed"]
    wins = sum(1 for x in cl if x["net"] > 0)
    tot = sum(x["net"] for x in cl)
    out = [f"\U0001f501 FAILED-BREAKOUT PAPER ({'ON' if g(cfg, 'frev_on') else 'OFF'}) · {g(cfg, 'frev_lots')} lots",
           f"{len(cl)} trades · {wins} wins ({100 * wins / len(cl):.0f}%)" if cl else "No trades yet (about 2-3 a month expected).",
           f"Total Rs {tot:+,.0f} after charges" if cl else ""]
    p = B.get("open")
    if p:
        out.append(f"OPEN: {p['sym']} @ {p['entry']:,.2f}, now {p.get('last', 0):,.2f} · target ~{p['mid']:,.0f} stop {p['stop']:,.0f}")
    if B.get("pending"):
        out.append(f"Watching 1m for a {B['pending']['trade']} entry until {B['pending']['until'][11:16]}")
    for x in cl[-5:][::-1]:
        out.append(f"{x['time'][5:16].replace('T', ' ')} {x['side']} {x['entry']:,.1f}→{x['exit']:,.1f} {x['why']} Rs {x['net']:+,.0f}")
    out.append("Backtest: ~34 trades/yr, 81-92% wins, ~+Rs 49k/yr at 10 lots, worst trade ~-Rs 12.8k. Paper only.")
    return "\n".join(t for t in out if t)
