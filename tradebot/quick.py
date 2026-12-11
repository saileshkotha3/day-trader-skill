"""QUICK paper trading: 1-3 minute buying burst + room for 1-2% -> paper buy at once, +2% target / -1% stop.

Runs inside the bot every minute 09:20-15:29 (market closes 15:30) (setting qp_on), next to PRESSURE, with its own Rs 50,000 paper book.
SIGNAL (per share, 09:20-15:20): day +1% to +6% and above VWAP; in the last 3 minutes the price rose in at least 2
minutes and is above 3 minutes ago; 3-minute volume >= 2x normal; pending buy quantity >= 1.1x sell quantity;
ROOM: no resistance (yesterday's high, 20-day high, 52-week high) within +qp_target% above the price (above all of
them = new highs = open room). ENTRY: at once (paper). EXIT by qp_mode:
  "nextday" (default, your rule): NO stop; once the price is +qp_trail_start% (1) up, a qp_trail% (1) trailing stop under
             the highest price takes over (no fixed target); not sold by then -> sold tomorrow at 15:25; 0.25%.
             (qp_trail 0 = old rule: +qp_target% target, else sold tomorrow.)
  "cnc": +qp_target% target or -qp_stop% (1) stop, max 5 sessions, 0.25%.   "intraday": target/stop, out at 15:15 (MIS), 0.08%.
SIZE: qp_capital (50,000) in qp_max_pos (5) slots. /quick = book; /quick why SYMBOL = which check fails.
Research only - no real orders.
"""
import datetime as dt
import json
import os
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
BOOK = os.path.join(DATA, "quick_paper.json")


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
        self.snaps, self.why, self.last_min, self.live = {}, {}, None, {}

    def _load(self, kite, cfg):
        try:
            import intraday
            self.av = {s: v for s, v in intraday.avg_volumes(kite, cfg).items() if v[2] >= 20e7 and len(v) >= 7}
            self.av_day = dt.date.today()
        except Exception as e:
            print("quick: universe failed:", e)
        self.loading = False

    def tick(self, cfg, kite, tg, now):
        trade = bool(cfg.get("qp_on"))
        if not (trade or cfg.get("spikes_on", True)) or now.weekday() >= 5 or not kite.logged_in():
            return
        t = now.time()
        if not (dt.time(9, 16) <= t <= dt.time(15, 29)):
            return
        if self.av_day != now.date():
            if not self.loading:
                self.loading, self.snaps = True, {}
                threading.Thread(target=self._load, args=(kite, cfg), daemon=True).start()
            return
        minute = now.strftime("%H:%M")
        if minute == self.last_min:
            return
        self.last_min = minute
        B = load()
        cap = float(cfg.get("qp_capital", 50000))
        if B.get("cash") is None:
            B["cash"] = cap
        held = {p["s"] for p in B["open"]}
        syms = list(self.av) + [s for s in held if s not in self.av]
        q = {}
        for k in range(0, len(syms), 450):
            try:
                q.update(kite.kc.quote(["NSE:" + s for s in syms[k:k + 450]]))
            except Exception as e:
                print("quick quote failed:", e)
                return
        for s in self.av:  # 1-minute snapshots for every share (used by QUICK and by /spikes)
            d = q.get("NSE:" + s) or {}
            if d.get("last_price"):
                sn = self.snaps.setdefault(s, [])
                sn.append((minute, d["last_price"], d.get("volume") or 0))
                del sn[:-5]
                o = d.get("ohlc") or {}
                self.live[s] = dict(prev=o.get("close"), vwap=d.get("average_price"), bq=d.get("buy_quantity") or 0,
                                    sq=d.get("sell_quantity") or 0, minute=minute)
        if not trade:
            return
        mode = cfg.get("qp_mode", "nextday")
        tgt, stp = float(cfg.get("qp_target", 2.0)), float(cfg.get("qp_stop", 1.0))
        cost = 0.08 if mode == "intraday" else 0.25
        nostop = mode == "nextday" or float(cfg.get("qp_stop", 1.0)) <= 0
        trail, trail_start = float(cfg.get("qp_trail", 1.0)), float(cfg.get("qp_trail_start", 1.0))
        msgs = []
        for p in list(B["open"]):
            ltp = (q.get("NSE:" + p["s"]) or {}).get("last_price")
            if not ltp:
                continue
            p["last"] = ltp
            p["peak"] = max(p.get("peak", p["entry"]), ltp)
            trailing = mode == "nextday" and trail > 0
            if trailing and not p.get("trail_on") and p["peak"] >= p["entry"] * (1 + trail_start / 100):
                p["trail_on"] = True
            tstop = p["peak"] * (1 - trail / 100) if p.get("trail_on") else None
            why = (f"trailing stop {trail:g}% under the top {p['peak']:,.2f}" if tstop and ltp <= tstop else
                   "target" if not trailing and ltp >= p["target"] else "stop" if not nostop and ltp <= p["stop"] else
                   "square off 15:15" if mode == "intraday" and t >= dt.time(15, 15) else
                   "next-day exit 15:25" if mode == "nextday" and p["day"] != now.date().isoformat() and t >= dt.time(15, 25) else
                   "5 sessions" if mode == "cnc" and p.get("sessions", 1) > 5 and t >= dt.time(15, 25) else None)
            if why:
                ret = 100 * (ltp / p["entry"] - 1) - cost
                pnl = p["qty"] * (ltp - p["entry"]) - p["qty"] * p["entry"] * cost / 100
                B["cash"] += p["qty"] * ltp - p["qty"] * p["entry"] * cost / 100
                B["open"].remove(p)
                B["closed"].append(dict(p, exit=ltp, exit_time=now.isoformat(timespec="minutes"), why=why, ret=round(ret, 2), pnl=round(pnl)))
                msgs.append(f"⚡ QUICK PAPER SELL {p['qty']} {p['s']} @ {ltp:,.2f} ({why}) {ret:+.2f}% Rs {pnl:+,.0f}")
                held.discard(p["s"])
        today = now.date().isoformat()
        held |= {c["s"] for c in B["closed"] if c.get("exit_time", "")[:10] == today}  # no re-buy on the day it was sold
        per_min_k = 375.0
        for s, v in self.av.items():
            d = q.get("NSE:" + s) or {}
            ltp, vol, o = d.get("last_price"), d.get("volume") or 0, d.get("ohlc") or {}
            if not ltp:
                continue
            sn = self.snaps.get(s, [])
            if s in held:
                self.why[s] = dict(minute=minute, ltp=ltp, stage="HELD in the QUICK book (or already traded today)")
                continue
            if len(sn) < 4 or not ("09:20" <= minute <= "15:20"):
                self.why[s] = dict(minute=minute, ltp=ltp, stage=f"warming up ({len(sn)}/4 minutes watched) or outside 09:20-15:20")
                continue
            prev, vwap = o.get("close"), d.get("average_price")
            if not prev or not vwap:
                continue
            up = 100 * (ltp / prev - 1)
            if not (1.0 <= up <= 6.0 and ltp > vwap):
                self.why[s] = dict(minute=minute, ltp=ltp, stage="not a mover",
                                   checks=[(f"day {up:+.1f}% (needs +1% to +6%)", 1.0 <= up <= 6.0), (f"above VWAP {vwap:,.2f}", ltp > vwap)])
                continue
            px = [x[1] for x in sn[-4:]]
            mv = [sn[-4 + i + 1][2] - sn[-4 + i][2] for i in range(3)]
            per_min = v[1] / per_min_k
            bq, sq = d.get("buy_quantity") or 0, d.get("sell_quantity") or 0
            ratio = bq / sq if sq else 0
            res = [x for x in (v[4], v[5], v[6]) if x and x > ltp]
            room = 100 * (min(res) / ltp - 1) if res else None
            rising = sum(px[i + 1] > px[i] for i in range(3))
            checks = [(f"day {up:+.1f}%, above VWAP", True),
                      (f"price up in {rising}/3 minutes (needs 2) and above 3 min ago", rising >= 2 and px[-1] > px[0]),
                      (f"3-min volume {sum(mv) / (3 * per_min):.1f}x normal (needs 2x)", sum(mv) >= 2 * 3 * per_min),
                      (f"buyers {ratio:.2f}x sellers (needs 1.1x)", ratio >= 1.1),
                      ((f"room {room:.1f}% to the next resistance {min(res):,.2f} (needs {tgt:g}%)" if res else
                        "room: above yesterday's, 20-day and 52-week highs (open)"), room is None or room >= tgt)]
            ok = all(c[1] for c in checks)
            self.why[s] = dict(minute=minute, ltp=ltp, stage="SIGNAL - paper buy" if ok else "mover, no quick setup now", checks=checks)
            if not ok:
                continue
            slots = int(cfg.get("qp_max_pos", 5))
            if len(B["open"]) >= slots:
                continue
            qty = int(min(cap / slots, B["cash"]) // ltp)
            if qty < 1:
                continue
            B["cash"] -= qty * ltp
            B["open"].append(dict(s=s, qty=qty, entry=ltp, last=ltp, target=round(ltp * (1 + tgt / 100), 2),
                                  stop=round(ltp * (1 - stp / 100), 2), time=now.isoformat(timespec="minutes"),
                                  day=now.date().isoformat(), sessions=1, ratio=round(ratio, 2), room=room))
            held.add(s)
            msgs.append(f"⚡ QUICK PAPER BUY {qty} {s} @ {ltp:,.2f} = Rs {qty * ltp:,.0f} | "
                        + ("" if mode == "nextday" and trail > 0 else f"target {ltp * (1 + tgt / 100):,.2f} ")
                        + ("" if mode == "nextday" and trail > 0 else f"(+{tgt:g}%) ")
                        + (f"no stop; from +{trail_start:g}% ({ltp * (1 + trail_start / 100):,.2f}) trail {trail:g}% under the top; else sold tomorrow 15:25"
                           if mode == "nextday" and trail > 0 else "no stop, else sold tomorrow 15:25" if nostop and mode == "nextday"
                           else f"stop {ltp * (1 - stp / 100):,.2f}")
                        + f" | buyers {ratio:.1f}x | "
                        + (f"room {room:.1f}%" if room is not None else "at new highs"))
        if t >= dt.time(15, 27):
            for p in B["open"]:
                if p.get("counted") != now.date().isoformat():
                    p["counted"] = now.date().isoformat()
                    if p["day"] != now.date().isoformat():
                        p["sessions"] = p.get("sessions", 1) + 1
        save(B)
        for m in msgs:
            tg.send(m)


def spikes(engine, cfg, top=10):
    """Shares moving RIGHT NOW: last 3 minutes' price change and volume vs normal (from the 1-minute snapshots)."""
    if not (cfg.get("qp_on") or cfg.get("spikes_on", True)):
        return "Spikes are off (setting spikes_on)."
    if not engine.av:
        return "Still loading the share list (needs Kite login, market hours) - try again in a minute."
    up, down = [], []
    for s, sn in engine.snaps.items():
        if len(sn) < 4 or s not in engine.live:
            continue
        v = engine.av.get(s)
        lv = engine.live[s]
        per_min = (v[1] / 375.0) if v else 0
        if not per_min:
            continue
        ch3 = 100 * (sn[-1][1] / sn[-4][1] - 1)
        ch1 = 100 * (sn[-1][1] / sn[-2][1] - 1)
        vx = (sn[-1][2] - sn[-4][2]) / (3 * per_min)
        day = 100 * (sn[-1][1] / lv["prev"] - 1) if lv.get("prev") else 0
        ratio = lv["bq"] / lv["sq"] if lv.get("sq") else 0
        row = (s, sn[-1][1], ch3, ch1, vx, day, ratio, bool(lv.get("vwap") and sn[-1][1] > lv["vwap"]))
        if vx >= 2 and ch3 >= 0.3:
            up.append(row)
        elif vx >= 2 and ch3 <= -0.3:
            down.append(row)
    up.sort(key=lambda r: -(r[4] * r[2]))
    down.sort(key=lambda r: r[4] * r[2])
    m = next(iter(engine.live.values()), {}).get("minute", "-")
    fmt = lambda r: (f"{r[0]} {r[1]:,.2f} | 3 min {r[2]:+.2f}% (last min {r[3]:+.2f}%) | vol {r[4]:.1f}x normal | day {r[5]:+.1f}% | "
                     f"buyers {r[6]:.1f}x | {'above' if r[7] else 'below'} VWAP")
    out = [f"\U0001f6a8 SPIKES {m} - shares moving in the last 3 minutes on 2x+ normal volume"]
    out += ["\U0001f7e2 UP:"] + [f"{n}. {fmt(r)}" for n, r in enumerate(up[:top], 1)] + (["none"] if not up else [])
    out += ["\U0001f534 DOWN:"] + [f"{n}. {fmt(r)}" for n, r in enumerate(down[:5], 1)] + (["none"] if not down else [])
    out.append("A spike is information, not a buy signal (1-min strategies tested negative). Check: /quick why SYMBOL or /plan SYMBOL.")
    return "\n".join(out)


def why_text(engine, sym, cfg):
    if not cfg.get("qp_on"):
        return "QUICK is OFF - send /quick on (it then needs ~4 minutes of watching per share)."
    if sym not in engine.av and not engine.why.get(sym):
        return (f"{sym}: not in the QUICK list (needs NIFTY 500 + Rs 20 cr/day average traded value)"
                if engine.av else "QUICK is still loading the share list - try again in a minute.")
    w = engine.why.get(sym)
    if not w:
        return f"{sym}: no check yet (market closed or first minute)."
    return "\n".join([f"\U0001f50d QUICK {sym} at {w['minute']}: {w['ltp']:,.2f} - {w['stage']}"]
                     + [("  ✅ " if ok else "  ❌ ") + txt for txt, ok in w.get("checks", [])])


def report(cfg):
    B = load()
    cap = float(cfg.get("qp_capital", 50000))
    cash = B.get("cash") if B.get("cash") is not None else cap
    inv = sum(p["qty"] * p.get("last", p["entry"]) for p in B["open"])
    eq = cash + inv
    nd = cfg.get("qp_mode", "nextday") == "nextday"
    out = [f"⚡ QUICK PAPER BOOK ({'ON' if cfg.get('qp_on') else 'OFF'}; mode {cfg.get('qp_mode', 'nextday')}, "
           + ("" if nd and float(cfg.get("qp_trail", 1)) > 0 else f"target +{cfg.get('qp_target', 2)}%, ") + (f"no stop; from +{cfg.get('qp_trail_start', 1)}% trail {cfg.get('qp_trail', 1)}% under the top; else sold next day 15:25"
                                               if nd and float(cfg.get("qp_trail", 1)) > 0 else "no stop, else sold next day 15:25" if nd
                                               else f"stop -{cfg.get('qp_stop', 1)}%")
           + f", {cfg.get('qp_max_pos', 5)} slots)",
           f"Capital Rs {cap:,.0f} -> now Rs {eq:,.0f} ({100 * (eq / cap - 1):+.2f}%) | cash Rs {cash:,.0f} | open Rs {inv:,.0f}"]
    for p in B["open"]:
        last = p.get("last", p["entry"])
        out.append(f"  OPEN {p['s']} {p['qty']} @ {p['entry']:,.2f} ({p['time'][5:16].replace('T', ' ')}) -> {last:,.2f} "
                   f"{100 * (last / p['entry'] - 1):+.2f}% | top {p.get('peak', p['entry']):,.2f}"
                   + (f", TRAIL ON stop {p['peak'] * (1 - float(cfg.get('qp_trail', 1)) / 100):,.2f}" if p.get("trail_on") else
                      f", trail starts at {p['entry'] * (1 + float(cfg.get('qp_trail_start', 1)) / 100):,.2f}" if nd else
                      f", target {p['target']:,.2f}, stop {p['stop']:,.2f}"))
    cl = B["closed"]
    if cl:
        r = [c["ret"] for c in cl]
        out.append(f"Closed {len(cl)}: win {100 * sum(x > 0 for x in r) / len(r):.0f}%, avg {sum(r) / len(r):+.2f}%/trade, "
                   f"total Rs {sum(c['pnl'] for c in cl):+,.0f} | targets {sum(c['why'] == 'target' for c in cl)}, "
                   f"stops {sum(c['why'] == 'stop' for c in cl)}, trailing exits {sum(c['why'].startswith('trailing') for c in cl)}, next-day exits {sum(c['why'].startswith('next-day') for c in cl)}"
                   + f", worst {min(r):+.1f}%")
        for c in cl[-8:]:
            out.append(f"  {c['exit_time'][5:16].replace('T', ' ')} {c['s']} {c['ret']:+.2f}% Rs {c['pnl']:+,.0f} ({c['why']})")
    else:
        out.append("Closed: none yet")
    if nd:
        out.append("History (movers, uptrend + NIFTY ok): +1% target else next day: 66% hit, +0.12%/trade; +2%: 38% hit, +0.07%;"
                   " no stop -> 1 in 20 trades loses ~3%+, worst -9% to -14% (gaps).")
    out.append("Paper only - no real orders. /quick on | off | reset | mode nextday|cnc|intraday | trail 1 | trailstart 1 | target 2 | stop 1 | why SYMBOL")
    return "\n".join(out)
