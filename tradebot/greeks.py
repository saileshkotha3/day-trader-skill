"""/greeks, /ce, /pe: live NIFTY option Greeks and the best strike to buy right now.

Information only - this never places an order.

Uses next week's expiry when today is an expiry day (same rule as the bot), live Kite quotes
(LTP, best bid/ask, volume, OI), and Black-Scholes to get each option's IV from its price and
then delta, gamma, theta and vega. "Best" suits quick 2-10 point scalps:
  delta near 0.60 (moves ~0.6 pt per NIFTY pt), tight bid-ask spread (less slippage),
  low theta as a % of premium (less decay while holding), and real volume / OI.
"""
import datetime as dt
import math

R = 0.065            # risk-free rate used for Black-Scholes
STEP = 50            # NIFTY strike step
WING = 6             # strikes each side of ATM that are scanned
DELTA_GOAL = 0.60



def inr(x):
    """Indian grouping: 157924 -> 1,57,924."""
    n = str(int(round(x)))
    if len(n) <= 3:
        return n
    head, tail = n[:-3], n[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:]); head = head[:-2]
    return ",".join(([head] if head else []) + parts) + "," + tail


def fo_close(cfg=None):
    """F&O closing time (default 15:45; cash market closes 15:30). Setting: fo_close."""
    try:
        return dt.datetime.strptime(str((cfg or {}).get("fo_close", "15:45")), "%H:%M").time()
    except ValueError:
        return dt.time(15, 45)

def _ncdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def _npdf(x):
    return math.exp(-x * x / 2) / math.sqrt(2 * math.pi)


def bs_price(s, k, t, v, side):
    if t <= 0 or v <= 0:
        return max(0.0, s - k) if side == "CE" else max(0.0, k - s)
    d1 = (math.log(s / k) + (R + v * v / 2) * t) / (v * math.sqrt(t))
    d2 = d1 - v * math.sqrt(t)
    if side == "CE":
        return s * _ncdf(d1) - k * math.exp(-R * t) * _ncdf(d2)
    return k * math.exp(-R * t) * _ncdf(-d2) - s * _ncdf(-d1)


def implied_vol(price, s, k, t, side):
    """IV from the option price by bisection; None if the price is below intrinsic value."""
    if t <= 0 or price <= 0:
        return None
    lo, hi = 0.005, 3.0
    if price < bs_price(s, k, t, lo, side) - 0.05:
        return None
    for _ in range(80):
        mid = (lo + hi) / 2
        if bs_price(s, k, t, mid, side) > price:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def greeks(s, k, t, v, side):
    """delta, gamma (per NIFTY point), theta (Rs per unit per calendar day), vega (per 1% IV)."""
    sq = math.sqrt(t)
    d1 = (math.log(s / k) + (R + v * v / 2) * t) / (v * sq)
    d2 = d1 - v * sq
    gamma = _npdf(d1) / (s * v * sq)
    vega = s * _npdf(d1) * sq / 100
    common = -s * _npdf(d1) * v / (2 * sq)
    if side == "CE":
        delta = _ncdf(d1)
        theta = common - R * k * math.exp(-R * t) * _ncdf(d2)
    else:
        delta = _ncdf(d1) - 1
        theta = common + R * k * math.exp(-R * t) * _ncdf(-d2)
    return delta, gamma, theta / 365, vega


def _expiry(kite, today):
    df = kite.instruments()
    exps = sorted(e for e in df["expiry"].unique() if e >= today)
    if exps and exps[0] == today:      # never the expiring contract
        exps = exps[1:]
    return (exps[0] if exps else None), df


def _label(k, atm, side):
    n = int(round((k - atm) / STEP))
    if n == 0:
        return "ATM"
    itm = (n < 0) if side == "CE" else (n > 0)
    return ("ITM" if itm else "OTM") + str(abs(n))


def _score(o):
    """Higher is better for a quick scalp buy."""
    sc = -abs(abs(o["delta"]) - DELTA_GOAL) * 10          # 0.60 delta best
    sc -= (o["spread"] if o["spread"] is not None else 0.5) * 2   # each point of spread costs
    sc -= o["theta_pct"] * 0.2                             # decay as % of premium per day
    if o["volume"] < 50000:
        sc -= 2
    if o["oi"] < 100000:
        sc -= 1
    return sc


def scan(kite, now, cfg=None):
    """Quotes and Greeks for ATM +-WING strikes, both sides. Returns a dict for build_text."""
    q = kite.kc.ltp(["NSE:NIFTY 50", "NSE:INDIA VIX"])
    spot = q["NSE:NIFTY 50"]["last_price"]
    vix = (q.get("NSE:INDIA VIX") or {}).get("last_price")
    exp, df = _expiry(kite, now.date())
    if exp is None:
        return {"error": "No NIFTY weekly expiry found in the instrument list."}
    atm = int(round(spot / STEP) * STEP)
    lo, hi = atm - WING * STEP, atm + WING * STEP
    rows = df[(df["expiry"] == exp) & (df["strike"] >= lo) & (df["strike"] <= hi)]
    if rows.empty:
        return {"error": f"No strikes found near {atm} for {exp}."}
    syms = {"NFO:" + r["tradingsymbol"]: r for _, r in rows.iterrows()}
    quotes = kite.kc.quote(list(syms))
    exp_dt = dt.datetime.combine(exp, fo_close(cfg))
    t = max((exp_dt - now).total_seconds(), 60) / (365 * 86400)
    opts = {"CE": [], "PE": []}
    for key, r in syms.items():
        x = quotes.get(key)
        if not x:
            continue
        side, k = r["instrument_type"], float(r["strike"])
        ltp = x.get("last_price") or 0
        d = x.get("depth") or {}
        bid = ((d.get("buy") or [{}])[0] or {}).get("price") or 0
        ask = ((d.get("sell") or [{}])[0] or {}).get("price") or 0
        px = (bid + ask) / 2 if bid > 0 and ask > 0 else ltp
        if px <= 0:
            continue
        iv = implied_vol(px, spot, k, t, side)
        if iv is None:
            continue
        de, ga, th, ve = greeks(spot, k, t, iv, side)
        opts[side].append(dict(sym=r["tradingsymbol"], strike=int(k), label=_label(k, atm, side), ltp=ltp, bid=bid, ask=ask,
                               spread=(ask - bid) if bid > 0 and ask > 0 else None, iv=iv * 100, delta=de, gamma=ga,
                               theta=th, theta_pct=-th / px * 100, vega=ve, volume=x.get("volume") or 0,
                               oi=x.get("oi") or 0, lot=int(r.get("lot_size") or 65)))
    for side in opts:
        opts[side].sort(key=lambda o: o["strike"])
        for o in opts[side]:
            o["score"] = _score(o)
    return dict(spot=spot, vix=vix, exp=exp, atm=atm, now=now, days=(exp_dt - now).total_seconds() / 86400, opts=opts)


def _signal_line(kite, now, cfg):
    """The bot's own 4-rule signal right now, if it can be worked out."""
    try:
        import strategy as S
        from kite_io import NIFTY_TOKEN
        c = kite.candles(NIFTY_TOKEN, now - dt.timedelta(days=6), now)
        ev = S.evaluate(c[c.index < now.replace(second=0, microsecond=0)], now, dict(cfg, first_entry="00:00", last_entry="23:59"))
        d = ev.get("dir")
        parts = [f"{s} {ev[s]['align']}/6" for s in ("CE", "PE") if isinstance(ev.get(s), dict) and "align" in ev[s]]
        return f"Bot 4-rule signal now: {d or 'none'}" + (f" ({', '.join(parts)} rules agree)" if parts else "")
    except Exception:
        return ""


def _card(o, spot, days):
    lot = o["lot"]
    up10 = abs(o["delta"]) * 10 + 0.5 * o["gamma"] * 100        # option points for a 10-pt NIFTY move your way
    dn10 = abs(o["delta"]) * 10 - 0.5 * o["gamma"] * 100        # ... and 10 pts against you
    cost = (o["ask"] or o["ltp"]) * lot
    hrs = 6.25
    spr = o["spread"] if o["spread"] is not None else 0.0
    q10 = lot * 10
    try:
        import strategy as S
        chg_pts = S.charges(o["ltp"] * q10, o["ltp"] * q10) / q10
    except Exception:
        chg_pts = 0.6
    be = spr + chg_pts
    lines = [
        f"⭐ BEST {o['sym'][-2:]}: {o['sym']} ({o['label']})",
        (f"LTP {o['ltp']:.2f} | bid {o['bid']:.2f} / ask {o['ask']:.2f} (spread {o['spread']:.2f})" if o["spread"] is not None
         else f"LTP {o['ltp']:.2f} | no live bid/ask (market closed)"),
        f"Delta {o['delta']:+.2f}: NIFTY +-10 pts -> option ~ +{up10:.1f} / -{dn10:.1f} pts",
        f"Gamma {o['gamma']:.4f}: delta changes {o['gamma'] * 10:.3f} per 10 NIFTY pts",
        f"Theta {o['theta']:.1f}/day ({o['theta_pct']:.1f}% of premium) = ~{abs(o['theta']) / hrs:.1f} pts per market hour",
        f"Vega {o['vega']:.1f} pts per 1% IV | IV {o['iv']:.1f}%",
        f"Volume {o['volume']:,} | OI {o['oi']:,}",
        f"1 lot ({lot}) ~ Rs {cost:,.0f} | 10 lots ~ Rs {cost * 10:,.0f}",
        f"-6 pt stop = Rs {6 * lot:,.0f} per lot | +5 pt target = Rs {5 * lot:,.0f} per lot (before costs)",
        f"Break-even: ~{be:.1f} pts (spread {spr:.2f} + charges {chg_pts:.2f} pts at 10 lots, 2026 rates)",
    ]
    return "\n".join(lines)


def _rows(opts, n_each=3):
    """ITM3..OTM2 around ATM for one side, one line each."""
    out = []
    for o in opts:
        lab = o["label"]
        if lab == "ATM" or (lab[:3] == "ITM" and int(lab[3:]) <= n_each) or (lab[:3] == "OTM" and int(lab[3:]) <= 2):
            out.append(f"{'*' if o.get('best') else ' '}{o['strike']}{o['sym'][-2:]} {lab:<4} {o['ltp']:7.2f}  d{abs(o['delta']):.2f}  "
                       f"th{o['theta']:6.1f} ({o['theta_pct']:.1f}%)  iv{o['iv']:4.1f}  " + (f"spr{o['spread']:.2f}" if o['spread'] is not None else "spr -"))
    return out


def build_text(kite, now, cfg, side=None):
    s = scan(kite, now, cfg)
    if "error" in s:
        return s["error"]
    head = [f"\U0001f9ee NIFTY Greeks {now:%d %b %H:%M}",
            f"NIFTY {s['spot']:,.2f} | VIX {s['vix']:.2f}" if s["vix"] else f"NIFTY {s['spot']:,.2f}",
            f"Expiry {s['exp']:%d %b} ({s['days']:.1f} days left; the expiring contract is never used)"]
    if not dt.time(9, 15) <= now.time() <= fo_close(cfg) or now.weekday() >= 5:
        head.append("Market closed: prices are the last traded ones.")
    sig = _signal_line(kite, now, cfg)
    if sig:
        head.append(sig)
    out = ["\n".join(head)]
    for sd in ([side] if side else ["CE", "PE"]):
        opts = s["opts"][sd]
        if not opts:
            out.append(f"No {sd} quotes available.")
            continue
        best = max(opts, key=lambda o: o["score"])
        best["best"] = True
        if s["vix"]:
            gap = best["iv"] - s["vix"]
            ivn = ("IV is close to VIX: fairly priced" if abs(gap) < 1 else
                   f"IV {gap:+.1f} vs VIX: {'expensive - premium can shrink even if NIFTY moves your way' if gap > 0 else 'cheap vs VIX'}")
        else:
            ivn = ""
        out.append(_card(best, s["spot"], s["days"]) + ("\n" + ivn if ivn else ""))
        if side:
            out.append(f"{sd} strikes (* = best):\n" + "\n".join(_rows(opts)))
    if not side:
        out.append("Send /ce or /pe for the full strike list of one side. Type 'good' for the short line.")
    out.append("Best = delta near 0.60, tight spread, low decay, real volume. Information only - not advice, no order is placed.")
    return "\n\n".join(out)


LAST_BEST = {}   # side -> {"sym", "strike", "px"} of the last compact line (for its Buy buttons)


def buy_buttons(cfg=None):
    """None unless setting good_buy_buttons is true (default off: buy with the keyboard's Buy CE / Buy PE instead).
    Inline Buy buttons for the contracts in the last compact line: one tap = paper buy (manual.py's book) and the
    Live chart opens with the Sell button under the picture (live.py)."""
    if not (cfg or {}).get("good_buy_buttons", False):
        return None
    dot = {"CE": "\U0001f7e2", "PE": "\U0001f534"}
    row = [{"text": dot.get(sd, "") + f" Buy {sd} {b['strike']}" + (f" @ {b['px']:.1f}" if b.get("px") else ""),
            "callback_data": "tb:lv:go:" + b["sym"]} for sd, b in LAST_BEST.items()]   # paper buy + opens the Live chart
    return [row] if row else None


def compact(kite, now, cfg=None, side=None, manual=False):
    """One short line: index, week (expiry) and the best CE / PE strike.
    Auto alerts (manual=False) return None when the market is not live; a typed 'good' always answers."""
    s = scan(kite, now, cfg)
    if "error" in s:
        return s["error"] if manual else None
    best = {sd: max(o, key=lambda x: x["score"]) for sd, o in s["opts"].items() if o}
    if not manual and (len(best) < 2 or all(b["spread"] is None for b in best.values())):   # no live bid/ask: holiday
        return None
    sides = [sd for sd in (side and [side] or ["CE", "PE"]) if sd in best]
    show_amt = bool((cfg or {}).get("greeks_amount", True))
    px = {sd: (best[sd]["ask"] or best[sd]["ltp"]) for sd in sides}
    LAST_BEST.clear()
    LAST_BEST.update({sd: dict(sym=best[sd]["sym"], strike=best[sd]["strike"], px=px[sd], t=now) for sd in sides})
    short = (cfg or {}).get("good_short", True)
    lots = int((cfg or {}).get("man_lots") or (cfg or {}).get("fav_lots", 10) or 10)
    if short:   # short + crisp: one line per side, the amount for your lots on the same line
        dot = {"CE": "\U0001f7e2", "PE": "\U0001f534"}
        line = f"NIFTY \u00b7 {s['exp']:%d %b} expiry" + "".join(
            f"\n{dot[sd]} {sd} {best[sd]['strike']}" + (f" \u20b9{px[sd]:.1f}" if px[sd] else "")
            + (f" \u00b7 {lots} lots \u20b9{inr(px[sd] * best[sd]['lot'] * lots)}" if show_amt and px[sd] else "") for sd in sides)
        show_amt = False
    else:
        parts = [f"{sd} {best[sd]['strike']}" + (f" Rs {px[sd]:.1f}" if show_amt and px[sd] else "") for sd in sides]
        line = f"NIFTY {s['exp']:%d %b} | " + " | ".join(parts)
    if show_amt:
        lots = int((cfg or {}).get("man_lots") or (cfg or {}).get("fav_lots", 10) or 10)
        amts = [f"{sd} Rs {inr(px[sd] * best[sd]['lot'] * lots)}" for sd in sides if px[sd]]
        if amts:
            line += f"\n{lots} lots: " + " | ".join(amts)
    if manual and (not dt.time(9, 15) <= now.time() <= fo_close(cfg) or now.weekday() >= 5):
        line += " (market closed)"
    flow = direction_lines(kite, now, short=short)
    if short:
        kl = key_levels(kite, now, cfg)
        flow = (flow + "\n" if flow else "") + kl if kl else flow
    try:
        import dip   # dip-reversal CE setup (5-min, 10:30-13:00, up-days) - paper-tracked
        dl = dip.line(kite, now, LAST_BEST.get("CE"), cfg)
    except Exception as e:
        print("dip line failed:", e)
        dl = ""
    try:
        import rangebar   # range bars + CPR in plain words (setting rangebar_alert)
        rb = rangebar.line(kite, now, cfg)
    except Exception as e:
        print("range bar line failed:", e)
        rb = ""
    return line + ("\n" + flow if flow else "") + ("\n" + dl if dl else "") + ("\n" + rb if rb else "")


def direction_split(closes, first_open=None):
    """Share of the points NIFTY travelled that were up vs down, from 1-minute closes.
    Returns (up %, down %, net points)."""
    prev = first_open if first_open is not None else (closes[0] if closes else 0)
    up = down = 0.0
    for c in closes:
        d = c - prev
        if d > 0:
            up += d
        else:
            down -= d
        prev = c
    tot = up + down
    if tot <= 0:
        return 50, 50, 0.0
    u = int(round(up / tot * 100))
    return u, 100 - u, (closes[-1] - (first_open if first_open is not None else closes[0])) if closes else 0.0


def key_levels(kite, now, cfg=None):
    """'Key S 25456 (-218) | R 25690 (+16)' = nearest 5-min swing low below / swing high above (today + yesterday),
    plus one warning line when price is close to it: CE near resistance, PE near support (good_near_pts, default 20)."""
    try:
        from kite_io import NIFTY_TOKEN
        c = kite.candles(NIFTY_TOKEN, now - dt.timedelta(days=4), now, "5minute")
        c = c[c.index.date >= sorted(set(c.index.date))[-2]] if len(c) else c
        if len(c) < 15:
            return ""
        h, l, px, n = list(c["high"]), list(c["low"]), float(c["close"].iloc[-1]), 3
        hi = [h[i] for i in range(n, len(h) - n) if h[i] == max(h[i - n:i + n + 1])]
        lo = [l[i] for i in range(n, len(l) - n) if l[i] == min(l[i - n:i + n + 1])]
        hi += [max(h)]; lo += [min(l)]   # day/yesterday extremes count too
        R = min([x for x in hi if x > px + 2], default=None)
        S = max([x for x in lo if x < px - 2], default=None)
        if R is None and S is None:
            return ""
        out = "Key " + " | ".join(t for t in (S and f"S {S:,.0f} ({S - px:+.0f})", R and f"R {R:,.0f} ({R - px:+.0f})") if t)
        near = float((cfg or {}).get("good_near_pts", 20) or 20)
        w = []
        if R is not None and R - px <= near:
            w.append(f"CE: resistance only {R - px:.0f} pts away")
        if S is not None and px - S <= near:
            w.append(f"PE: support only {px - S:.0f} pts away")
        return out + ("\n\u26a0\ufe0f " + " \u00b7 ".join(w) if w else "")
    except Exception as e:
        print("key levels failed:", e)
        return ""


def direction_lines(kite, now, cfg_sr=True, short=False):
    """'Running 15 min (10:15-10:22)': the current 15-min candle so far, from its 10:15 open to now; then
    'Last 15 min' / 'Last 5 min' = the last 15 / 5 one-minute candles. All from NIFTY 1-min candles."""
    try:
        from kite_io import NIFTY_TOKEN
        import time as _t
        for i in range(3):   # Kite refuses >3 candle calls a second (charts fetch at the same time): retry, don't drop the lines
            try:
                c = kite.candles(NIFTY_TOKEN, now - dt.timedelta(minutes=40), now)
                break
            except Exception:
                if i == 2:
                    raise
                _t.sleep(0.8)
        c = c[c.index.date == now.date()] if len(c) else c
        if len(c) < 2:
            return ""
        out = []
        px = float(c.iloc[-1]["close"])

        def sr(w):   # support = lowest low, resistance = highest high of that window, in points from the price now
            if not cfg_sr:
                return ""
            a, b = float(w['low'].min()) - px, float(w['high'].max()) - px
            return f" \u00b7 S{a:+.0f} R{b:+.0f}" if short else f" | S {a:+.0f} / R {b:+.0f}"
        arrow = lambda u, d: f"{d}%\u2193" if d > u else f"{u}%\u2191"   # show the stronger side: 60%↓ or 60%↑
        start = now.replace(minute=now.minute - now.minute % 15, second=0, microsecond=0)   # 10:22 -> 10:15
        r = c[c.index >= start]
        if len(r):
            u, d, net = direction_split(list(r["close"]), r.iloc[0]["open"])
            out.append(f"Run 15m {arrow(u, d)} {net:+.0f}{sr(r)}" if short else
                       f"Running 15 min ({start:%H:%M}-{r.index[-1]:%H:%M}): {u}% up / {d}% down ({net:+.0f} pts){sr(r)}")
        for n in (15, 5):
            w = c.iloc[-n:]
            before = c.iloc[-n - 1]["close"] if len(c) > n else w.iloc[0]["open"]
            u, d, net = direction_split(list(w["close"]), before)
            out.append(f"Last {n}m {arrow(u, d)} {net:+.0f}{sr(w)}" if short else f"Last {n} min: {u}% up / {d}% down ({net:+.0f} pts){sr(w)}")
        return "\n".join(out)
    except Exception:
        return ""


class Auto:
    """From greeks_first to greeks_last on weekdays, send the compact line to Telegram at minutes greeks_at
    ("2,3") of every 5-minute block: 09:32, 09:33, 09:37, 09:38 ...
    greeks_at "none" = once every greeks_every minutes instead. Setting greeks_auto turns it on/off."""
    def __init__(self):
        self.sent = None

    def tick(self, cfg, kite, tg, now):
        if not cfg.get("greeks_auto", True) or now.weekday() >= 5:
            return
        every = int(cfg.get("greeks_every", 15) or 15)
        first = dt.datetime.strptime(cfg.get("greeks_first", "09:30"), "%H:%M").time()
        last = dt.datetime.strptime(cfg.get("greeks_last", "15:40"), "%H:%M").time()
        if not first <= now.time() <= last:
            return
        offs = str(cfg.get("greeks_at", "1,2,3")).strip().lower()
        if offs not in ("", "none", "off"):          # minutes inside each block, e.g. 2,3 -> 09:32, 09:33, 09:37, 09:38 ...
            if now.minute % 5 not in {int(x) for x in offs.split(",") if x.strip()}:
                return
        else:
            mins = now.hour * 60 + now.minute
            start = first.hour * 60 + first.minute
            if (mins - start) % every:
                return
        slot = now.strftime("%Y-%m-%d %H:%M")
        if slot == self.sent:
            return
        self.sent = slot                        # one try per slot, even if it fails
        if cfg.get("greeks_hold", True):         # a paper trade is open (Live chart): hold alerts until it is sold
            try:
                import manual
                if manual.load().get("open"):
                    return
            except Exception:
                pass
        line = compact(kite, now, cfg)
        if line:
            try:   # live web chart: the alert pops up there (with Buy buttons)
                import webchart
                webchart.WEB.post_alert(line, LAST_BEST, now)
                if webchart.WEB.viewing() and cfg.get("web_alerts_only", True):
                    return   # chart page is open: no Telegram message / picture (no double alerts)
            except Exception as e:
                print("web alert failed:", e)
            pic = None
            if cfg.get("greeks_chart", True):   # render first, so the picture follows the message straight away
                try:
                    import chart
                    if chart.ready():
                        pic = chart.render(kite, now, cfg, str(cfg.get("greeks_chart_tf", "1m,5m,15m,30m")),
                                           candles=int(cfg.get("greeks_chart_candles", 15) or 15))
                except Exception as e:
                    print("alert chart failed, sending text only:", e)
            tg.send(line, inline=buy_buttons(cfg))   # 1) full message + Buy buttons -> paper trade panel (manual.py)
            if pic:                                # 2) then the chart picture, last = at the bottom of the chat
                try:
                    tg.send_photo(pic, f"NIFTY 1m 5m 15m 30m - last {int(cfg.get('greeks_chart_candles', 15) or 15)} candles {now:%H:%M}")
                except Exception as e:
                    print("alert chart send failed:", e)
