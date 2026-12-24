"""Manual PAPER trading with Buy / Sell buttons and live P&L (no real orders - research only).

/trade (or the "Trade" button) shows a panel:
  [Buy CE] [Buy PE]   -> paper-buys the NIFTY ATM call / put on the nearest weekly expiry (the next one on expiry day),
                         man_lots lots, filled at once at the live ask (LTP if there is no ask).
  [Sell ...]          -> closes that position at the live bid (LTP if there is no bid).
  [Sell all] [Refresh]
While a position is open the panel is edited in place every man_refresh seconds (default 5) with the live price and
P&L (gross, charges, net). Optional auto exits: man_target / man_stop in Rs net (0 = off). Everything still open is
closed at man_flat: "auto" (default) = 15:40, 5 min before the F&O close (fo_close 15:45, NSE timings from 07 Dec 2026);
a contract that EXPIRES TODAY is closed at 15:25 (expiring index contracts stop trading at 15:30). Old saved values
15:15 / 15:20 are read as "auto". Cash market (and the NIFTY index) still runs 09:15-15:30.
/trade lots 10 | target 1000 | stop 1000 | refresh 5 | history | reset
Charges: Zerodha-style F&O option charges (strategy.charges).
"""
import datetime as dt
import json
import os

import strategy as S

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BOOK = os.path.join(DATA, "manual_paper.json")
DEFAULTS = dict(man_lots=10, man_target=0, man_stop=0, man_refresh=5, man_flat="auto")


def flat_time(cfg):
    """Panel square-off time: man_flat, or for "auto" (and the old defaults 15:15/15:20) fo_close - 5 min (15:40)."""
    v = str(g(cfg, "man_flat")).strip()
    if v.lower() in ("auto", "15:15", "15:20", ""):
        import greeks
        c = dt.datetime.combine(dt.date.today(), greeks.fo_close(cfg)) - dt.timedelta(minutes=5)
        return c.time()
    return S.hhmm(v)


EXPIRY_FLAT = dt.time(15, 25)   # contract expiring today: expiring index options stop trading at 15:30


def g(cfg, k):
    v = (cfg or {}).get(k)
    return DEFAULTS[k] if v is None else v


import threading
LOCK = threading.RLock()   # the book is now changed from two threads (fast button lane + main loop)


def update_prices(px):
    """px = {symbol: (ltp, bid)}: write the latest prices into the OPEN positions (re-read under the lock, so a
    buy / sell made meanwhile by the button lane is never overwritten)."""
    with LOCK:
        B = load()
        hit = False
        for p in B["open"]:
            v = px.get(p["symbol"])
            if v and v[0]:
                p["last"], p["bid"] = v
                hit = True
        if hit:
            save(B)
        return B


def load():
    try:
        with open(BOOK) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return dict(open=[], closed=[], panel=None, next_id=1)


def save(B):
    os.makedirs(DATA, exist_ok=True)
    tmp = BOOK + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(B, fh, indent=1, default=str)
    os.replace(tmp, BOOK)


def _quote(kite, sym):
    """(ltp, best bid, best ask) of an NFO symbol; bid/ask fall back to LTP."""
    q = kite.kc.quote(["NFO:" + sym])["NFO:" + sym]
    ltp = float(q.get("last_price") or 0)
    d = q.get("depth") or {}
    bid = float(((d.get("buy") or [{}])[0]).get("price") or 0) or ltp
    ask = float(((d.get("sell") or [{}])[0]).get("price") or 0) or ltp
    return ltp, bid, ask


def _pnl(p, sell_px):
    gross = (sell_px - p["entry"]) * p["qty"]
    ch = S.charges(p["entry"] * p["qty"], sell_px * p["qty"])
    return gross, ch, gross - ch


def _rs(x):
    return ("+" if x >= 0 else "-") + "Rs " + f"{abs(x):,.0f}"


class Engine:
    def __init__(self):
        self.last_edit = 0.0

    # ---------- actions ----------
    def buy(self, cfg, kite, side, now, symbol=None, prices=None):
        """Paper-buy the NIFTY ATM CE/PE, or the exact contract `symbol` (from a Greeks alert's Buy button)."""
        if not kite.logged_in():
            return "Kite is not logged in - send /login first."
        if now.weekday() >= 5 or not (dt.time(9, 15) <= now.time() < flat_time(cfg)):
            return f"Market closed for this panel (paper buys 09:15-{flat_time(cfg):%H:%M} on weekdays)."
        # prices = (spot, ltp, bid, ask) already fetched this instant (fresh good scan at the tap): no second call
        spot = float(prices[0]) if prices else float(kite.kc.ltp(["NSE:NIFTY 50"])["NSE:NIFTY 50"]["last_price"])
        inst = kite.instruments()
        if symbol:
            r = inst[inst["tradingsymbol"] == symbol]
            if r.empty:
                return f"{symbol} is not in today's NIFTY option list."
            r = r.iloc[0]
            o = {"token": int(r["instrument_token"]), "symbol": symbol}
            side, strike = symbol[-2:], int(r["strike"])
        else:
            strike = S.atm_strike(spot)
            o = kite.option(strike, side, now.date())
            if not o:
                return f"No NIFTY {strike} {side} contract found."
        row = inst[inst["instrument_token"] == o["token"]]
        lot = int(row["lot_size"].iloc[0]) if not row.empty and "lot_size" in row else int(cfg.get("lot_size", S.LOT))
        exp = str(row["expiry"].iloc[0])[:10] if not row.empty and "expiry" in row else ""
        if exp == now.date().isoformat() and now.time() >= EXPIRY_FLAT:
            return f"{o['symbol']} expires today and stops trading at 15:30 - no new paper buys after {EXPIRY_FLAT:%H:%M}."
        ltp, bid, ask = (prices[1], prices[2] or prices[1], prices[3] or prices[1]) if prices else _quote(kite, o["symbol"])
        if ask <= 0:
            return f"No live price for {o['symbol']} right now."
        with LOCK:
            B = load()
            qty = int(g(cfg, "man_lots")) * lot
            p = dict(id=B.get("next_id", 1), symbol=o["symbol"], side=side, strike=strike, qty=qty, lots=int(g(cfg, "man_lots")),
                     entry=ask, time=now.strftime("%Y-%m-%d %H:%M:%S"), spot=spot, last=ltp, expiry=exp)
            B["next_id"] = p["id"] + 1
            B["open"].append(p)
            save(B)
        return (f"PAPER BUY #{p['id']}: {o['symbol']} {p['lots']} lot(s) = {qty} qty @ {ask:.2f} "
                f"(amount Rs {ask * qty:,.0f}) | Nifty {spot:.1f}")

    def sell(self, kite, pid, now, why="your Sell"):
        quotes = {}
        for p in [x for x in load()["open"] if pid in (None, x["id"])]:   # prices first (network), outside the lock
            try:
                quotes[p["id"]] = _quote(kite, p["symbol"])
            except Exception as e:
                quotes[p["id"]] = e
        with LOCK:
            return self._sell_locked(pid, now, why, quotes)

    def _sell_locked(self, pid, now, why, quotes):
        B = load()
        out = []
        for p in [x for x in B["open"] if pid in (None, x["id"])]:
            q = quotes.get(p["id"])
            if q is None:
                continue   # bought after the prices were fetched - not part of this sell
            if isinstance(q, Exception):
                out.append(f"#{p['id']} {p['symbol']}: no price ({type(q).__name__}) - still open")
                continue
            ltp, bid, ask = q
            px = bid or ltp
            gross, ch, net = _pnl(p, px)
            B["open"].remove(p)
            B["closed"].append(dict(p, exit=px, exit_time=now.strftime("%Y-%m-%d %H:%M:%S"), why=why,
                                    gross=round(gross, 2), charges=round(ch, 2), net=round(net, 2)))
            out.append(f"PAPER SELL #{p['id']}: {p['symbol']} {p['qty']} qty @ {px:.2f} (bought {p['entry']:.2f}) -> "
                       f"{_rs(gross)} gross, Rs {ch:,.0f} charges, {_rs(net)} net [{why}]")
        save(B)
        return "\n".join(out) or "No open paper position to sell."

    # ---------- panel ----------
    def panel(self, cfg, kite, now):
        B = load()
        lines = [f"PAPER TRADE PANEL - NIFTY options, {g(cfg, 'man_lots')} lot(s) per buy  ({now:%H:%M:%S})"]
        tgt, stp = g(cfg, "man_target"), g(cfg, "man_stop")
        lines.append(f"Auto exit: target {('+Rs ' + str(tgt)) if tgt else 'off'}, stop {('-Rs ' + str(stp)) if stp else 'off'}, "
                     f"all out at {flat_time(cfg):%H:%M}")
        tot = 0.0
        if B["open"]:
            lines.append("")
            lines.append("OPEN:")
            for p in B["open"]:
                last = p.get("last") or p["entry"]
                gross, ch, net = _pnl(p, p.get("bid") or last)
                tot += net
                lines.append(f"#{p['id']} {p['symbol']} {p['qty']} qty | buy {p['entry']:.2f} -> now {last:.2f} "
                             f"({last - p['entry']:+.2f} pts) | {_rs(gross)} gross, {_rs(net)} net")
        else:
            lines.append("\nNo open position. Tap Buy CE or Buy PE.")
        today = now.strftime("%Y-%m-%d")
        done = [c for c in B["closed"] if str(c["exit_time"]).startswith(today)]
        if done:
            lines.append("")
            lines.append("CLOSED TODAY:")
            for c in done[-8:]:
                lines.append(f"#{c['id']} {c['symbol']} {c['entry']:.2f} -> {c['exit']:.2f} = {_rs(c['net'])} net ({c['why']})")
            dn = sum(c["net"] for c in done)
            lines.append(f"Booked today: {_rs(dn)} net from {len(done)} trade(s)")
            tot += dn
        if B["open"] or done:
            lines.append(f"Day total (booked + open): {_rs(tot)} net")
        lines.append("Paper only - no real order is placed.")
        return "\n".join(lines)

    def buttons(self):
        B = load()
        rows = [[{"text": "\U0001f7e2 Buy CE", "callback_data": "tb:man:buy:CE"},
                 {"text": "\U0001f534 Buy PE", "callback_data": "tb:man:buy:PE"}]]
        for p in B["open"][:6]:
            rows.append([{"text": f"Sell #{p['id']} {p['symbol']}", "callback_data": f"tb:man:sell:{p['id']}"}])
        last = [{"text": "\U0001f504 Refresh", "callback_data": "tb:man:panel"}]
        if len(B["open"]) > 1:
            last.insert(0, {"text": "Sell all", "callback_data": "tb:man:sell:all"})
        rows.append(last)
        return rows

    def show(self, cfg, kite, tg, chat, now, note="", msg_id=None):
        """Show the panel and remember it so the tick keeps it live. msg_id = the panel message that was tapped:
        it is updated in place (no new message); otherwise a fresh panel is sent."""
        self._refresh_prices(kite)
        text = (note + "\n\n" if note else "") + self.panel(cfg, kite, now)
        if msg_id:
            tg.edit(chat, msg_id, text, inline=self.buttons())
            mid = msg_id
        else:
            mid = tg.send_get_id(text, chat, inline=self.buttons())
        with LOCK:
            B = load()
            B["panel"] = dict(chat=chat, msg=mid) if mid else None
            save(B)

    def _refresh_prices(self, kite):
        B = load()
        if not B["open"]:
            return B
        try:
            q = kite.kc.quote(["NFO:" + p["symbol"] for p in B["open"]])
        except Exception:
            return B
        px = {}
        for p in B["open"]:
            x = q.get("NFO:" + p["symbol"]) or {}
            ltp = float(x.get("last_price") or 0)
            if ltp:
                d = x.get("depth") or {}
                px[p["symbol"]] = (ltp, float(((d.get("buy") or [{}])[0]).get("price") or 0) or ltp)
        return update_prices(px)

    # ---------- every loop ----------
    def tick(self, cfg, kite, tg, now):
        B = load()
        if not B["open"] or not kite.logged_in():
            return
        import time as _t
        if _t.time() - self.last_edit < max(2, int(g(cfg, "man_refresh"))):
            return
        self.last_edit = _t.time()
        B = self._refresh_prices(kite)
        msgs = []
        if now.time() >= flat_time(cfg) or now.weekday() >= 5:
            msgs.append(self.sell(kite, None, now, why=f"{flat_time(cfg):%H:%M} square-off"))
        else:
            for p in list(B["open"]):   # contract expiring today: out at 15:25 (it stops trading at 15:30)
                if p.get("expiry") == now.date().isoformat() and now.time() >= EXPIRY_FLAT:
                    msgs.append(self.sell(kite, p["id"], now, why=f"expiry day {EXPIRY_FLAT:%H:%M} square-off"))
            B = load()
            tgt, stp = float(g(cfg, "man_target")), float(g(cfg, "man_stop"))
            for p in list(B["open"]):
                net = _pnl(p, p.get("bid") or p.get("last") or p["entry"])[2]
                if tgt and net >= tgt:
                    msgs.append(self.sell(kite, p["id"], now, why=f"target +Rs {tgt:.0f}"))
                elif stp and net <= -stp:
                    msgs.append(self.sell(kite, p["id"], now, why=f"stop -Rs {stp:.0f}"))
        pan = load().get("panel")
        if msgs:
            for m in msgs:
                tg.send(m, pan["chat"] if pan else None)
            if pan:
                self.show(cfg, kite, tg, pan["chat"], now)
        elif pan:
            tg.edit(pan["chat"], pan["msg"], self.panel(cfg, kite, now), inline=self.buttons())

    def history(self, n=15):
        B = load()
        c = B["closed"]
        if not c:
            return "No closed paper trades yet."
        lines = [f"Last {min(n, len(c))} paper trades (of {len(c)}):"]
        for x in c[-n:]:
            lines.append(f"{x['exit_time'][:16]} #{x['id']} {x['symbol']} {x['entry']:.2f}->{x['exit']:.2f} {_rs(x['net'])} ({x['why']})")
        wins = sum(1 for x in c if x["net"] > 0)
        lines.append(f"All time: {len(c)} trades, {wins} winners, {_rs(sum(x['net'] for x in c))} net")
        return "\n".join(lines)
