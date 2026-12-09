"""PRESSURE paper trading: 1-minute buying pressure on movers, 2% trailing stop, Rs 50,000 paper capital.

Runs inside the bot every minute 09:20-15:29 (market closes 15:30) (setting pp_on). One Kite quote call per minute for the liquid NIFTY 500
shares (no orders, paper only).
SIGNAL (live, per share): day +1% to +6%, price above VWAP, last 5 one-minute snapshots: price higher in at least 4
of 5 minutes and higher than 5 minutes ago, the last 3 one-minute volumes rising, 5-minute volume >= 3x normal, and
pending BUY quantity >= 1.2x SELL quantity (Kite order book).
ENTRY: wait pp_wait minutes (default 5): buy only if the price is higher than at the signal and never dipped below it.
EXIT: trailing stop pp_trail% (default 2) below the highest price since the buy (checked every minute).
  pp_mode "cnc" (default): the trail keeps running on later days, max 10 sessions; costs 0.25%.
  pp_mode "intraday": also sold at 15:15 (MIS square-off); costs 0.08%. Signals 09:20-15:15 (with the 5-min wait).
SIZE: pp_capital (50,000) split into pp_max_pos (5) equal slots. Results: /pressure.  Research only - no real orders.
"""
import datetime as dt
import json
import os
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BOOK = os.path.join(DATA, "pressure_paper.json")
LOG = os.path.join(DATA, "pressure_signals.csv")


def load():
    try:
        with open(BOOK) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return dict(open=[], closed=[], cash=None)


def save(B):
    tmp = BOOK + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(B, fh, indent=1)
    os.replace(tmp, BOOK)


class Engine:
    def __init__(self):
        self.av, self.av_day, self.loading = {}, None, False
        self.snaps = {}      # sym -> list of (minute, ltp, volume)
        self.pending = {}    # sym -> dict(t, px, min_px, minutes)
        self.last_min = None
        self.why = {}        # sym -> last evaluation (for /pressure why SYMBOL)

    def _load_av(self, kite, cfg):
        try:
            import intraday
            self.av = {s: v for s, v in intraday.avg_volumes(kite, cfg).items() if v[2] >= 20e7}
            self.av_day = dt.date.today()
        except Exception as e:
            print("pressure: universe failed:", e)
        self.loading = False

    def tick(self, cfg, kite, tg, now):
        if not cfg.get("pp_on") or now.weekday() >= 5 or not kite.logged_in():
            return
        t = now.time()
        if not (dt.time(9, 16) <= t <= dt.time(15, 29)):
            return
        if self.av_day != now.date():
            if not self.loading:
                self.loading = True
                self.snaps, self.pending = {}, {}
                threading.Thread(target=self._load_av, args=(kite, cfg), daemon=True).start()
            return
        minute = now.strftime("%H:%M")
        if minute == self.last_min:
            return
        self.last_min = minute
        B = load()
        cap = float(cfg.get("pp_capital", 50000))
        if B.get("cash") is None:
            B["cash"] = cap
        held = {p["s"] for p in B["open"]}
        syms = list(self.av) + [s for s in held if s not in self.av]
        q = {}
        for k in range(0, len(syms), 450):
            try:
                q.update(kite.kc.quote(["NSE:" + s for s in syms[k:k + 450]]))
            except Exception as e:
                print("pressure quote failed:", e)
                return
        msgs = []
        mode = cfg.get("pp_mode", "cnc")
        trail = float(cfg.get("pp_trail", 2.0))
        cost = 0.08 if mode == "intraday" else 0.25
        # 1. manage open positions
        for p in list(B["open"]):
            d = q.get("NSE:" + p["s"]) or {}
            ltp = d.get("last_price")
            if not ltp:
                continue
            p["peak"] = max(p["peak"], ltp)
            p["last"] = ltp
            stop = p["peak"] * (1 - trail / 100)
            why = None
            if ltp <= stop:
                why = f"trailing stop ({trail:g}% under the top {p['peak']:,.2f})"
            elif mode == "intraday" and t >= dt.time(15, 15):
                why = "square off 15:15"
            elif mode == "cnc" and p.get("sessions", 1) > 10 and t >= dt.time(15, 25):
                why = "10 sessions"
            if why:
                ret = 100 * (ltp / p["entry"] - 1) - cost
                pnl = p["qty"] * (ltp - p["entry"]) - p["qty"] * p["entry"] * cost / 100
                B["cash"] += p["qty"] * ltp - p["qty"] * p["entry"] * cost / 100
                B["open"].remove(p)
                B["closed"].append(dict(p, exit=ltp, exit_time=now.isoformat(timespec="minutes"), why=why, ret=round(ret, 2), pnl=round(pnl)))
                msgs.append(f"\U0001f4dd PRESSURE PAPER SELL {p['qty']} {p['s']} @ {ltp:,.2f} ({why}) {ret:+.2f}% Rs {pnl:+,.0f}")
        # 2. snapshots and signals
        frac_min = 375.0
        for s, (tok, avgv, val, *_r) in self.av.items():
            d = q.get("NSE:" + s) or {}
            ltp, vol, o = d.get("last_price"), d.get("volume") or 0, d.get("ohlc") or {}
            if not ltp:
                continue
            sn = self.snaps.setdefault(s, [])
            sn.append((minute, ltp, vol))
            del sn[:-7]
            pend = self.pending.get(s)
            if pend:
                self.why[s] = dict(minute=minute, ltp=ltp, stage=f"WAITING {pend['minutes']}/{cfg.get('pp_wait', 5)} min after the signal at "
                                   f"{pend['t']} ({pend['px']:,.2f}); lowest since {pend['min_px']:,.2f}")
                pend["min_px"] = min(pend["min_px"], ltp)
                pend["minutes"] += 1
                if pend["minutes"] >= int(cfg.get("pp_wait", 5)):
                    self.pending.pop(s, None)
                    if ltp > pend["px"] and pend["min_px"] >= pend["px"] and s not in held:
                        slots = int(cfg.get("pp_max_pos", 5))
                        if len(B["open"]) < slots:
                            size = min(cap / slots, B["cash"])
                            qty = int(size // ltp)
                            if qty >= 1:
                                B["cash"] -= qty * ltp
                                B["open"].append(dict(s=s, qty=qty, entry=ltp, peak=ltp, last=ltp, time=now.isoformat(timespec="minutes"),
                                                      day=now.date().isoformat(), sessions=1, signal=pend["px"], ratio=pend["ratio"]))
                                held.add(s)
                                msgs.append(f"\U0001f4dd PRESSURE PAPER BUY {qty} {s} @ {ltp:,.2f} = Rs {qty * ltp:,.0f} | "
                                            f"buyers {pend['ratio']:.1f}x sellers | trail {trail:g}% (stop {ltp * (1 - trail / 100):,.2f})")
                    self._log(now, s, pend, ltp)
                continue
            if s in held:
                self.why[s] = dict(minute=minute, ltp=ltp, stage="HELD in the paper book")
                continue
            if len(sn) < 6 or not ("09:20" <= minute <= "15:15"):
                self.why[s] = dict(minute=minute, ltp=ltp, stage=f"warming up ({len(sn)}/6 minutes watched) or outside 09:20-15:15")
                continue
            prev, vwap = o.get("close"), d.get("average_price")
            if not prev or not vwap:
                continue
            up = 100 * (ltp / prev - 1)
            if not (1.0 <= up <= 6.0 and ltp > vwap):
                self.why[s] = dict(minute=minute, ltp=ltp, stage="not a mover", checks=[
                    (f"day {up:+.1f}% (needs +1% to +6%)", 1.0 <= up <= 6.0), (f"above VWAP {vwap:,.2f}", ltp > vwap)])
                continue
            px = [x[1] for x in sn[-6:]]
            mv = [sn[-6 + i + 1][2] - sn[-6 + i][2] for i in range(5)]  # volume traded in each of the last 5 minutes
            per_min = avgv / frac_min
            bq, sq = d.get("buy_quantity") or 0, d.get("sell_quantity") or 0
            ratio = bq / sq if sq else 0
            checks = [(f"day {up:+.1f}%, above VWAP", True),
                      (f"price up in {sum(px[i + 1] > px[i] for i in range(5))}/5 minutes (needs 4) and above 5 min ago",
                       sum(px[i + 1] > px[i] for i in range(5)) >= 4 and px[-1] > px[0]),
                      ("last 3 one-minute volumes rising (" + ", ".join(f"{x:,.0f}" for x in mv[2:]) + ")", mv[2] < mv[3] < mv[4]),
                      (f"5-min volume {sum(mv) / (5 * per_min):.1f}x normal (needs 3x)", sum(mv) >= 3 * 5 * per_min),
                      (f"buyers {ratio:.2f}x sellers (needs 1.2x)", ratio >= 1.2)]
            ok = all(c[1] for c in checks)
            self.why[s] = dict(minute=minute, ltp=ltp, stage="SIGNAL - now waiting 5 min" if ok else "mover, no buying burst now", checks=checks)
            if ok:
                self.pending[s] = dict(px=ltp, min_px=ltp, minutes=0, ratio=ratio, up=up, vol=sum(mv) / (5 * per_min), t=minute)
        if t >= dt.time(15, 27):
            for p in B["open"]:
                if p.get("counted") != now.date().isoformat():
                    p["counted"] = now.date().isoformat()
                    if p["day"] != now.date().isoformat():
                        p["sessions"] = p.get("sessions", 1) + 1
        save(B)
        for m in msgs:
            tg.send(m)

    def _log(self, now, s, pend, ltp):
        new = not os.path.exists(LOG)
        try:
            with open(LOG, "a") as fh:
                if new:
                    fh.write("date,signal_time,stock,signal_px,after_wait_px,min_px,buyers_vs_sellers,day_up_pct,vol_x\n")
                fh.write(f"{now.date()},{pend['t']},{s},{pend['px']},{ltp},{pend['min_px']},{pend['ratio']:.2f},{pend['up']:.2f},{pend['vol']:.1f}\n")
        except OSError:
            pass


def why_text(engine, sym, cfg):
    if not cfg.get("pp_on"):
        return "PRESSURE is OFF - send /pressure on (it then needs ~6 minutes of watching per share)."
    if sym not in engine.av and not engine.why.get(sym):
        return (f"{sym}: not in the PRESSURE list (needs NIFTY 500 + Rs 20 cr/day average traded value)"
                if engine.av else "PRESSURE is still loading the share list - try again in a minute.")
    w = engine.why.get(sym)
    if not w:
        return f"{sym}: no check yet (market closed or first minute)."
    out = [f"\U0001f50d PRESSURE {sym} at {w['minute']}: {w['ltp']:,.2f} - {w['stage']}"]
    out += [("  \u2705 " if ok else "  \u274c ") + txt for txt, ok in w.get("checks", [])]
    return "\n".join(out)


def report(cfg):
    B = load()
    cap = float(cfg.get("pp_capital", 50000))
    cash = B.get("cash") if B.get("cash") is not None else cap
    inv = sum(p["qty"] * p.get("last", p["entry"]) for p in B["open"])
    eq = cash + inv
    cl = B["closed"]
    out = [f"\U0001f4dd PRESSURE PAPER BOOK ({'ON' if cfg.get('pp_on') else 'OFF'}; mode {cfg.get('pp_mode', 'cnc')}, trail "
           f"{cfg.get('pp_trail', 2)}%, wait {cfg.get('pp_wait', 5)} min, {cfg.get('pp_max_pos', 5)} slots)",
           f"Capital Rs {cap:,.0f} -> now Rs {eq:,.0f} ({100 * (eq / cap - 1):+.2f}%) | cash Rs {cash:,.0f} | open Rs {inv:,.0f}"]
    for p in B["open"]:
        last = p.get("last", p["entry"])
        out.append(f"  OPEN {p['s']} {p['qty']} @ {p['entry']:,.2f} ({p['time'][5:16].replace('T', ' ')}) -> {last:,.2f} "
                   f"{100 * (last / p['entry'] - 1):+.2f}% | top {p['peak']:,.2f}, stop {p['peak'] * (1 - float(cfg.get('pp_trail', 2)) / 100):,.2f}")
    if cl:
        r = [c["ret"] for c in cl]
        w = [x for x in r if x > 0]
        out.append(f"Closed {len(cl)}: win {100 * len(w) / len(r):.0f}%, avg {sum(r) / len(r):+.2f}%/trade, total Rs {sum(c['pnl'] for c in cl):+,.0f}"
                   + (f", best {max(r):+.1f}%, worst {min(r):+.1f}%" if r else ""))
        for c in cl[-8:]:
            out.append(f"  {c['exit_time'][5:16].replace('T', ' ')} {c['s']} {c['ret']:+.2f}% Rs {c['pnl']:+,.0f} ({c['why'][:28]})")
    else:
        out.append("Closed: none yet")
    out.append("Paper only - no real orders. Commands: /pressure on | off | reset | mode cnc|intraday | trail 2 | why SYMBOL")
    return "\n".join(out)
