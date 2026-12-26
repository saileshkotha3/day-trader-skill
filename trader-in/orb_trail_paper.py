"""60-minute opening-range breakout on NIFTY, traded on paper with an ATM weekly option (1 lot).

Rules (rebuilt 15-Dec-2026; checked against the 10 and 11 Dec paper trades):
  * Range = high/low of 09:15-10:14 (1-min candles).
  * Signal = first 5-min candle from 10:15 to LAST_SIGNAL that CLOSES above the range high (CE)
    or below the range low (PE). Entry at that candle's close (its last minute). One trade a day.
  * Hard stop: NIFTY 0.3% against the entry.
  * Breakeven: once NIFTY is 0.3% in favour, the stop moves to the entry.
  * Trailing: the stop then follows 0.3% behind the best NIFTY price (never loosens).
  * Rupee stop (added 21-Dec-2026, from that day on): exit if the option falls Rs RS_STOP per lot below the entry
    (Rs 1,000 / 65 = 15.4 option pts), checked on the option's 1-min lows; whichever stop comes first.
  * Time exit 15:00. Option fills = the option's 1-min close in the entry/exit minute.
  * Charges: Zerodha options (Rs 20/order, STT 0.1% sell, NSE 0.03503%, SEBI, stamp 0.003% buy, GST 18%).
Paper only, never places an order.

Usage:
  python3 -I orb_trail_paper.py signal <nifty 1-min json> <YYYY-MM-DD>
  python3 -I orb_trail_paper.py pnl <nifty json> <date> <option 1-min json> <tradingsymbol>
  python3 -I orb_trail_paper.py pnl <nifty json> <date> <nifty json> NONE     (no-trade day)
  python3 -I orb_trail_paper.py total
"""
import json, os, sys
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
LEDGER = os.path.join(HERE, "orb_ledger.json")
LOT = 65
STOP_PCT = 0.003
BE_PCT = 0.003
TRAIL_PCT = 0.003
LAST_SIGNAL = "14:30"   # last 5-min candle start that may trigger
EXIT_AT = "15:00"
RS_STOP = 1000.0        # max option loss per lot before charges (0 = off)
RS_STOP_FROM = "2026-12-21"
# running total carried over from the scripts lost in the 14-Dec container reset
SEED = {"since": "2026-11-16", "through": "2026-12-11", "days": 19, "trades": 18, "winners": 8, "net": 13289.0}


def load(path):
    raw = json.load(open(path))
    rows = raw["data"] if isinstance(raw, dict) else raw
    d = pd.DataFrame(rows)
    d["date"] = pd.to_datetime(d["date"]).dt.tz_localize(None)
    return d.set_index("date").sort_index()[["open", "high", "low", "close"]].astype(float)


def signal(nifty, day):
    x = nifty[nifty.index.normalize() == pd.Timestamp(day)]
    if x.empty:
        return {"status": "no data"}
    rng = x.between_time("09:15", "10:14")
    hi, lo = float(rng.high.max()), float(rng.low.min())
    out = {"range_high": round(hi, 2), "range_low": round(lo, 2), "status": "no signal"}
    x5 = x.resample("5min", label="left", closed="left").agg(
        {"open": "first", "high": "max", "low": "min", "close": "last"}).dropna()
    x5 = x5[(x5.index.strftime("%H:%M") >= "10:15") & (x5.index.strftime("%H:%M") <= LAST_SIGNAL)]
    for t, b in x5.iterrows():
        side = "CE" if b.close > hi else ("PE" if b.close < lo else None)
        if not side:
            continue
        em = t + pd.Timedelta(minutes=4)
        if em not in x.index:            # incomplete candle (data still coming in)
            break
        e = float(x.loc[em, "close"])
        s = 1 if side == "CE" else -1
        stop = e * (1 - s * STOP_PCT)
        peak = e
        ex_t, why = None, None
        for tt, r in x[x.index > em].iterrows():
            if tt.strftime("%H:%M") > EXIT_AT:
                break
            if (s == 1 and r.low <= stop) or (s == -1 and r.high >= stop):
                ex_t, ex_px = tt, stop
                why = "stop" if abs(stop - e * (1 - s * STOP_PCT)) < 0.01 else ("breakeven" if abs(stop - e) < 0.01 else "trailing stop")
                break
            peak = max(peak, r.high) if s == 1 else min(peak, r.low)
            if s * (peak - e) >= e * BE_PCT:
                stop = max(stop, e) if s == 1 else min(stop, e)
                trail = peak - s * e * TRAIL_PCT
                stop = max(stop, trail) if s == 1 else min(stop, trail)
            if tt.strftime("%H:%M") == EXIT_AT:
                ex_t, ex_px, why = tt, float(r.close), "15:00 exit"
                break
        out.update(status="trade", side=side, signal_candle=t.strftime("%H:%M"), entry_minute=em.strftime("%H:%M"),
                   nifty_entry=round(e, 2), atm_strike=int(round(e / 50.0) * 50), initial_stop=round(e * (1 - s * STOP_PCT), 2))
        if ex_t is None:
            out.update(exit_minute=None, exit_reason="open (no exit yet)")
        else:
            out.update(exit_minute=ex_t.strftime("%H:%M"), exit_reason=why, nifty_exit=round(float(ex_px), 2),
                       nifty_points=round(s * (float(ex_px) - e), 1))
        return out
    return out


def charges(buy, sell):
    turn = buy + sell
    exch = turn * 0.0003503
    sebi = turn * 10 / 1e7
    return 40 + sell * 0.001 + exch + sebi + buy * 0.00003 + 0.18 * (40 + exch + sebi)


def ledger():
    if os.path.exists(LEDGER):
        return json.load(open(LEDGER))
    return {"seed": SEED, "days": {}}


def totals(L):
    s = dict(L["seed"])
    for d, r in sorted(L["days"].items()):
        s["days"] += 1
        if r.get("symbol"):
            s["trades"] += 1
            s["winners"] += r["net"] > 0
            s["net"] += r["net"]
    return s


def pnl(nifty_path, day, opt_path, symbol):
    sig = signal(load(nifty_path), day)
    L = ledger()
    if symbol == "NONE" or sig.get("status") != "trade":
        L["days"][day] = {"symbol": None, "range": [sig.get("range_low"), sig.get("range_high")]}
        line = "%s: range %s-%s | no signal (no trade)" % (day, sig.get("range_low"), sig.get("range_high"))
    else:
        o = load(opt_path)
        o = o[o.index.normalize() == pd.Timestamp(day)]
        em = pd.Timestamp(day + " " + sig["entry_minute"])
        xm = pd.Timestamp(day + " " + (sig["exit_minute"] or EXIT_AT))
        buy = float(o.loc[:em].close.iloc[-1])
        sell = float(o.loc[:xm].close.iloc[-1])
        if RS_STOP > 0 and day >= RS_STOP_FROM:   # rupee stop on the option, whichever comes first
            lvl = buy - RS_STOP / LOT
            for t, r in o[(o.index > em) & (o.index <= xm)].iterrows():
                if r.low <= lvl:
                    sell = min(lvl, float(r.open))   # gap below the stop fills at the open
                    sig = dict(sig, exit_minute=t.strftime("%H:%M"), exit_reason="Rs %.0f stop" % RS_STOP,
                               nifty_points=None)
                    break
        g = (sell - buy) * LOT
        ch = charges(buy * LOT, sell * LOT)
        net = g - ch
        L["days"][day] = dict(symbol=symbol, side=sig["side"], entry_minute=sig["entry_minute"], entry=buy,
                              exit_minute=sig["exit_minute"], exit=sell, reason=sig["exit_reason"],
                              nifty_points=sig.get("nifty_points"), gross=round(g, 2), charges=round(ch, 2), net=round(net, 2))
        line = ("%s: range %s-%s | signal on the %s candle -> BUY %s at %s @ %.2f (Nifty %.1f, stop %.1f)\n"
                "   exit %s (%s) @ %.2f | Nifty %+.1f pts | option %+.2f pts = Rs %s gross, Rs %.0f charges, Rs %s net (1 lot, paper)"
                % (day, sig["range_low"], sig["range_high"], sig["signal_candle"], symbol, sig["entry_minute"], buy,
                   sig["nifty_entry"], sig["initial_stop"], sig["exit_minute"], sig["exit_reason"], sell,
                   sig.get("nifty_points") or 0, sell - buy, format(g, "+,.0f"), ch, format(net, "+,.0f")))
    json.dump(L, open(LEDGER, "w"), indent=1)
    t = totals(L)
    print(line)
    print("   running total since %s: %d day(s), %d trade(s), %d winners, Rs %s net"
          % (t["since"], t["days"], t["trades"], t["winners"], format(t["net"], "+,.0f")))


if __name__ == "__main__":
    a = sys.argv[1:]
    if a and a[0] == "signal":
        print(json.dumps(signal(load(a[1]), a[2])))
    elif a and a[0] == "pnl":
        pnl(a[1], a[2], a[3], a[4])
    elif a and a[0] == "total":
        print(json.dumps(totals(ledger())))
    else:
        print(__doc__)
