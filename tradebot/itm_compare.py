"""ITM vs ATM comparison for the Put/Call-day paper strategy (strategy "regime"). Paper only.

Every time the strategy buys its ATM option, a SHADOW trade buys the option itm_steps strikes in the money (default 2):
CE strike = ATM - 100, PE strike = ATM + 100. It uses the same signal, the same lots and the same exits, with the point
stop / trail scaled by itm_scale (default 1.2, about delta 0.62 / 0.52):
  stop rg_stop_pts x scale, trail rg_trail_pts x scale once +rg_trail_start x scale.
Signal exits (1m MACD, 5m close below the dip low, time limit, manual) close the ITM trade together with the ATM one.
Each finished pair is saved to data/itm_compare.csv. /itm shows both side by side: win rate, average points and rupees
per trade, capital per lot and return on capital. Evaluate after 2-4 weeks before changing the live strike choice.
"""
import csv
import os

import strategy as S

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, "data", "itm_compare.csv")
DEFAULTS = dict(itm_compare=True, itm_steps=2, itm_scale=1.2)
FIELDS = ["date", "variant", "symbol", "side", "strike", "entry_time", "entry", "exit_time", "exit", "exit_reason",
          "qty", "points", "gross", "charges", "net", "capital_per_lot"]


def g(cfg, k):
    return cfg.get(k, DEFAULTS[k])


def _num(cfg, k, default):
    try:
        import regime
        return float(regime.C(cfg, k))
    except Exception:
        return float(cfg.get(k, default))


def _row(live, p, sell, why, variant):
    gross = (sell - p["entry"]) * p["qty"]
    ch = S.charges(p["entry"] * p["qty"], sell * p["qty"])
    lot = live.cfg.get("lot_size", S.LOT)
    return dict(date=live.day.isoformat(), variant=variant, symbol=p["symbol"], side=p["side"], strike=p.get("strike", ""),
                entry_time=p["t_in"].strftime("%H:%M:%S"), entry=round(p["entry"], 2), exit_time=live.now().strftime("%H:%M:%S"),
                exit=round(sell, 2), exit_reason=why, qty=p["qty"], points=round(sell - p["entry"], 2), gross=round(gross),
                charges=round(ch), net=round(gross - ch), capital_per_lot=round(p["entry"] * lot))


def _save(rows):
    os.makedirs(os.path.dirname(CSV), exist_ok=True)
    new = not os.path.exists(CSV)
    with open(CSV, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        for r in rows:
            w.writerow(r)


def open_shadow(live, side, spot, n):
    """Called right after RegimeLive.enter() opened the ATM position."""
    live.itm = None
    if not g(live.cfg, "itm_compare") or not live.pos:
        return
    try:
        atm = S.atm_strike(spot)
        step = 50 * int(g(live.cfg, "itm_steps"))
        strike = atm - step if side == "CE" else atm + step
        o = live.kite.option(strike, side, live.day)
        px = live.ltp(o["symbol"]) if o else None
        if not px:
            live.tg.send(f"ITM compare: no price for {strike}{side} - this signal is ATM only.")
            return
        px += _num(live.cfg, "rg_slippage", 0.5)
        sc = float(g(live.cfg, "itm_scale"))
        live.pos["strike"] = atm
        live.itm = {"side": side, "symbol": o["symbol"], "strike": strike, "entry": px, "qty": live.pos["qty"], "t_in": n,
                    "stop": px - _num(live.cfg, "rg_stop_pts", 10) * sc, "peak": px, "scale": sc}
        live.tg.send(f"ITM compare (paper): also bought {o['symbol']} @ {px:.2f} (ITM-{g(live.cfg, 'itm_steps')}), "
                     f"stop {live.itm['stop']:.2f}, trail {_num(live.cfg, 'rg_trail_pts', 8) * sc:g} pts once "
                     f"+{_num(live.cfg, 'rg_trail_start', 8) * sc:g}.")
    except Exception as e:
        live.itm = None
        print("itm open failed:", e)


def manage_shadow(live):
    """Called on every RegimeLive.manage(): the ITM trade's own price stop / trail."""
    p = getattr(live, "itm", None)
    if not p or p.get("done"):
        return
    px = live.ltp(p["symbol"])
    if not px:
        return
    sc = p["scale"]
    p["peak"] = max(p["peak"], px)
    if p["peak"] - p["entry"] >= _num(live.cfg, "rg_trail_start", 8) * sc:
        p["stop"] = max(p["stop"], p["peak"] - _num(live.cfg, "rg_trail_pts", 8) * sc)
    if px <= p["stop"]:
        why = "trailing stop" if p["stop"] > p["entry"] - _num(live.cfg, "rg_stop_pts", 10) * sc + 1e-9 else "stop"
        p["done"] = _row(live, p, px - _num(live.cfg, "rg_slippage", 0.5), why, "ITM")


def on_atm_close(live, atm_pos, sell, why):
    """Called from RegimeLive.close(): close the ITM leg if still open, save the pair, send one comparison line."""
    p = getattr(live, "itm", None)
    if not g(live.cfg, "itm_compare"):
        return
    rows = [_row(live, atm_pos, sell, why, "ATM")]
    if p:
        if not p.get("done"):
            px = live.ltp(p["symbol"]) or p["entry"]
            p["done"] = _row(live, p, px - _num(live.cfg, "rg_slippage", 0.5), why, "ITM")
        rows.append(p["done"])
    _save(rows)
    live.itm = None
    if len(rows) == 2:
        a, i = rows
        live.tg.send(f"ITM compare: ATM {a['points']:+.2f} pts = Rs {a['net']:+,} | ITM {i['points']:+.2f} pts = Rs {i['net']:+,} "
                     f"({i['exit_reason']}). Totals: /itm")


def report(cfg):
    rows = []
    if os.path.exists(CSV):
        with open(CSV) as f:
            rows = list(csv.DictReader(f))
    out = [f"ITM vs ATM - Put/Call-day paper trades ({'ON' if g(cfg, 'itm_compare') else 'OFF'}; ITM-{g(cfg, 'itm_steps')}, "
           f"stop/trail x{float(g(cfg, 'itm_scale')):g})"]
    if not rows:
        return "\n".join(out + ["No finished trades yet. Each new paper trade is now taken ATM and ITM side by side.",
                                "/itm on | off | reset | steps 2 | scale 1.2"])
    days = sorted({r["date"] for r in rows})
    out.append(f"{days[0]} .. {days[-1]} ({len(days)} days)")
    out.append(f"{'':4} {'trades':>6} {'win':>5} {'avg pts':>8} {'avg Rs':>8} {'total Rs':>10} {'cap/lot':>8} {'ret/trade':>9}")
    for v in ("ATM", "ITM"):
        X = [r for r in rows if r["variant"] == v]
        if not X:
            continue
        n = len(X)
        net = [float(r["net"]) for r in X]
        cap = sum(float(r["capital_per_lot"]) for r in X) / n
        lots = sum(float(r["qty"]) for r in X) / n / cfg.get("lot_size", S.LOT)
        ret = 100 * (sum(net) / n) / (cap * lots) if cap else 0
        out.append(f"{v:4} {n:6d} {100 * sum(x > 0 for x in net) / n:4.0f}% {sum(float(r['points']) for r in X) / n:+8.2f} "
                   f"{sum(net) / n:+8,.0f} {sum(net):+10,.0f} {cap:8,.0f} {ret:+8.2f}%")
    out.append("ret/trade = average net per trade / capital used (entry price x qty). Paper only - no real orders.")
    out.append("/itm on | off | reset | steps 2 | scale 1.2")
    return "\n".join(out)
