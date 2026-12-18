"""favtrade: the user's 5-minute flow rule, as a PAPER book on live Kite prices (never places an order).

RULE
  * Only from fav_first to fav_last (10:30-13:00) and only when India VIX is inside fav_vix (13-15; "none" = any).
  * At minute 3 of every 5-minute block (10:33, 10:38 ... 12:58) look at the last
    fav_window (5) completed 1-minute NIFTY candles: the share of the points NIFTY travelled that were up vs down
    (same numbers as the "Last 5 min: 80% up / 20% down" line of 'good').
  * Up share > fav_thr (80%) -> buy the best CE; down share > fav_thr -> buy the best PE.
    "Best" = the strike 'good' suggests at that moment (greeks.py: delta ~0.60, tight spread, low decay,
    volume/OI; next-week expiry on an expiry day).
  * fav_lots (10) lots, bought at the ask (LTP + 0.5 if no ask).
  * Exit as soon as the position is +fav_target (Rs 1000) NET after charges if sold at the bid,
    or -fav_stop (Rs 4000) net, or at the end of the entry minute (fav_hold = 1: bought 10:33 -> sold by
    10:33:55 at the latest), or at fav_flat (13:15). One position at a time.
  * Charges at the bot's 2026 rates (strategy.charges).

The one-year backtest of this rule (option prices modelled from NIFTY + VIX) LOST money in every month:
about 29 trades a day, 56-58% reached +1000 first, the -4000 stops took the rest. This book checks it on live
prices. The 10:30-13:00 + VIX 13-15 version also lost (about -Rs 6.5 to -7.3 lakh a year, 60% reach +1000,
0 of 9 months positive). At 80%: +1000 target -Rs 4.7-5.3 lakh; a nominal +100 target -Rs 5.7-6.4 lakh
(69-72% wins but the -4000 stops outweigh the small wins). Selling by the end of the entry minute:
-Rs 4.8-5.3 lakh; the +1000 target is reached within that minute in only 37-38% of trades. Results: /favtrade.
"""
import datetime as dt
import json
import os

import strategy as S

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BOOK = os.path.join(DATA, "fav_paper.json")
NIFTY_TOKEN = 256265

DEFAULTS = dict(fav_on=False, fav_lots=10, fav_thr=80, fav_window=5, fav_target=1000, fav_stop=4000,
                fav_first="10:30", fav_last="13:00", fav_flat="13:15", fav_vix="13-15", fav_hold=1)


def g(cfg, k):
    return cfg.get(k, DEFAULTS[k])


def hhmm(s):
    return dt.datetime.strptime(str(s), "%H:%M").time()


def load():
    try:
        with open(BOOK) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"open": None, "closed": []}


def save(B):
    os.makedirs(DATA, exist_ok=True)
    tmp = BOOK + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(B, fh, indent=1)
    os.replace(tmp, BOOK)


def net_if_sold(entry, sell, qty):
    return (sell - entry) * qty - S.charges(entry * qty, sell * qty)


def sell_price_for(entry, qty, net):
    """Option price at which selling gives this net Rs (after charges)."""
    s = entry + net / qty
    for _ in range(4):
        s = entry + (net + S.charges(entry * qty, s * qty)) / qty
    return s


def flow(kite, now, window):
    """Up share (%) of the last `window` completed 1-min NIFTY candles, net points. None if not enough data."""
    import greeks
    c = kite.candles(NIFTY_TOKEN, now - dt.timedelta(minutes=30), now)
    if not len(c):
        return None
    c = c[(c.index.date == now.date()) & (c.index < now.replace(second=0, microsecond=0))]
    if len(c) < window + 1:
        return None
    w = c.iloc[-window:]
    u, d, net = greeks.direction_split(list(w["close"]), c.iloc[-window - 1]["close"])
    return u, d, net


class Engine:
    def __init__(self):
        self.checked = None          # last 5-minute slot checked

    def tick(self, cfg, kite, tg, now):
        if not g(cfg, "fav_on") or now.weekday() >= 5:
            return
        B = load()
        if B.get("open"):
            self._manage(cfg, kite, tg, now, B)
            return
        if not hhmm(g(cfg, "fav_first")) <= now.time() <= hhmm(g(cfg, "fav_last")) or now.minute % 5 != 3:
            return
        slot = now.strftime("%Y-%m-%d %H:%M")
        if slot == self.checked:
            return
        self.checked = slot
        vr = str(g(cfg, "fav_vix")).strip().lower()
        if vr not in ("none", "off", ""):
            lo, hi = (float(x) for x in vr.split("-"))
            vix = (kite.kc.ltp(["NSE:INDIA VIX"]).get("NSE:INDIA VIX") or {}).get("last_price")
            if not vix or not lo <= vix <= hi:
                return
        f = flow(kite, now, int(g(cfg, "fav_window")))
        if not f:
            return
        u, d, net = f
        thr = float(g(cfg, "fav_thr"))
        side = "CE" if u > thr else "PE" if d > thr else None
        if side:
            self._enter(cfg, kite, tg, now, B, side, u, d, net)

    def _enter(self, cfg, kite, tg, now, B, side, u, d, net):
        import greeks
        s = greeks.scan(kite, now, cfg)
        opts = s.get("opts", {}).get(side) or []
        if not opts:
            return
        best = max(opts, key=lambda o: o["score"])
        if best["spread"] is None:          # no live bid/ask: market not trading
            return
        qty = int(g(cfg, "fav_lots")) * best["lot"]
        entry = best["ask"] if best["ask"] > 0 else best["ltp"] + 0.5
        tgt = sell_price_for(entry, qty, float(g(cfg, "fav_target")))
        stp = sell_price_for(entry, qty, -float(g(cfg, "fav_stop")))
        B["open"] = dict(sym=best["sym"], side=side, qty=qty, entry=round(entry, 2), time=now.isoformat(timespec="seconds"),
                         flow=f"{u}% up / {d}% down ({net:+.0f} pts)", tgt=round(tgt, 2), stp=round(stp, 2))
        save(B)
        tg.send(f"\U0001f7e2 FAVTRADE (paper) BUY {best['sym']} {qty} @ {entry:.2f}\n"
                f"Last {g(cfg, 'fav_window')} min: {u}% up / {d}% down ({net:+.0f} pts)\n"
                f"Target: sell >= {tgt:.2f} (+Rs {g(cfg, 'fav_target')} net) | Stop: sell <= {stp:.2f} (-Rs {g(cfg, 'fav_stop')} net)"
                + (f" | else sold by {now.replace(second=0) + dt.timedelta(minutes=int(g(cfg, 'fav_hold')), seconds=-5):%H:%M:%S}" if int(g(cfg, 'fav_hold') or 0) else ""))

    def _manage(self, cfg, kite, tg, now, B):
        p = B["open"]
        q = kite.kc.quote(["NFO:" + p["sym"]]).get("NFO:" + p["sym"]) or {}
        ltp = q.get("last_price") or 0
        bid = (((q.get("depth") or {}).get("buy") or [{}])[0] or {}).get("price") or 0
        sell = bid if bid > 0 else (ltp - 0.5 if ltp else 0)
        if sell <= 0:
            return
        net = net_if_sold(p["entry"], sell, p["qty"])
        t0 = dt.datetime.fromisoformat(p["time"]).replace(second=0, microsecond=0)
        hold = int(g(cfg, "fav_hold") or 0)
        deadline = t0 + dt.timedelta(minutes=hold, seconds=-5) if hold else None
        why = ("target" if net >= float(g(cfg, "fav_target")) else
               "stop" if net <= -float(g(cfg, "fav_stop")) else
               "1-min exit" if deadline and now >= deadline else
               "time" if now.time() >= hhmm(g(cfg, "fav_flat")) else None)
        if not why:
            return
        p.update(exit=round(sell, 2), exit_time=now.isoformat(timespec="seconds"), why=why, net=round(net, 2))
        B["closed"].append(p)
        B["open"] = None
        save(B)
        today = [t for t in B["closed"] if t["time"][:10] == now.date().isoformat()]
        tn = sum(t["net"] for t in today)
        tw = sum(t["net"] > 0 for t in today)
        icon = "\u2705" if net > 0 else "\U0001f534"
        tg.send(f"{icon} FAVTRADE (paper) SELL {p['sym']} @ {sell:.2f} ({why})\n"
                f"Net Rs {net:+,.0f} | today {len(today)} trades, {tw} wins, Rs {tn:+,.0f}")


def report(cfg):
    B = load()
    out = [f"\u2b50 FAVTRADE PAPER BOOK ({'ON' if g(cfg, 'fav_on') else 'OFF'})",
           f"Rule: VIX {g(cfg, 'fav_vix')}; at minute 3 of every 5 min ({g(cfg, 'fav_first')}-{g(cfg, 'fav_last')}), last {g(cfg, 'fav_window')} min "
           f"> {g(cfg, 'fav_thr')}% up -> best CE, > {g(cfg, 'fav_thr')}% down -> best PE; {g(cfg, 'fav_lots')} lots; "
           f"exit +Rs {g(cfg, 'fav_target')} / -Rs {g(cfg, 'fav_stop')} net, or after {g(cfg, 'fav_hold')} min, or {g(cfg, 'fav_flat')}."]
    p = B.get("open")
    if p:
        out.append(f"OPEN {p['sym']} {p['qty']} @ {p['entry']:.2f} ({p['time'][11:19]}), target {p['tgt']:.2f} / stop {p['stp']:.2f}")
    C = B.get("closed", [])
    days = {}
    for t in C:
        days.setdefault(t["time"][:10], []).append(t)
    for day in sorted(days)[-7:]:
        ts = days[day]
        out.append(f"{day}: {len(ts)} trades, {sum(t['net'] > 0 for t in ts)} wins "
                   f"({sum(t['net'] > 0 for t in ts) / len(ts) * 100:.0f}%), Rs {sum(t['net'] for t in ts):+,.0f}")
    if C:
        date_today = dt.date.today().isoformat()
        for t in [t for t in C if t["time"][:10] == date_today][-10:]:
            out.append(f"  {t['time'][11:16]} {t['sym'][-7:]} {t['entry']:.2f}->{t['exit']:.2f} {t['why']} {t['net']:+,.0f}")
        out.append(f"ALL: {len(C)} trades, win {sum(t['net'] > 0 for t in C) / len(C) * 100:.0f}%, "
                   f"Rs {sum(t['net'] for t in C):+,.0f}")
    else:
        out.append("No closed trades yet.")
    out.append("/favtrade on | off | reset | lots 10 | target 1000 | stop 4000 | thr 80 | hold 1 | vix 13-15 | vix none. Paper only - no orders.")
    return "\n".join(out)
