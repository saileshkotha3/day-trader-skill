"""
Tradebot backtest module: NIFTY 30-min "minute-17" momentum (ATM option buying).

Rules (all in CONFIG below):
  * NIFTY 30-min candles anchored at 09:15 (09:15, 09:45, 10:15 ...).
  * Check at minute 17 of each candle. Default: first check 10:32 (the 10:15
    candle), so no trade is taken before 10:15.
  * CALL if all three are up:
      - the 30-min candle so far (price now > candle open);
      - the first 15-min half of the candle;
      - the last 1-min candle.
    PUT if all three are down.
  * Buy the ATM option at the open of the next minute.
  * Exit at whichever comes first:
      - target +5% on the premium;
      - stop -3%;
      - the end of the 30-min candle;
      - 15:15.
  * No trades on the weekly expiry day, and none on days when the previous
    day's India VIX closed between 16 and 18 (lost in every version tested).
  * --improved: only if NIFTY moved >= 10 pts in the candle so far; no fixed
    target - once +10% the stop trails 5% below the high; may hold 60 min more.

Data:
  * NIFTY 1-min candles: /m17test downloads them with the bot's Kite login into
    data/m17_nifty_1min.csv. Standalone: a CSV (datetime,open,high,low,close), or
    --fetch with KITE_API_KEY and KITE_ACCESS_TOKEN environment variables.
  * Option premiums are MODELLED with Black-Scholes using India VIX (CSV
    date,close). Kite does not serve candles of expired contracts. Modelled
    premiums are smoother than real ones, so treat results as optimistic.
    Tradetron's real-price backtest of the same rules (all day, 3% stop) lost
    Rs 5.3 lakh over 2 years at 10 lots.
  * Within a 1-min candle the order of high and low is unknown. When both the
    stop and the target fall inside the candle, the STOP is assumed first
    (conservative).
  * Charges are Zerodha options charges plus slippage (CONFIG).

Telegram:  /m17test [days]   (default 365) downloads NIFTY 1-min + India VIX from Kite,
           runs the rules + a target/stop sweep, sends the summary and a trades CSV.

Usage:
  python m17_backtest.py bot 365             # what /m17test runs
  python m17_backtest.py                         # default rules, data/ CSVs
  python m17_backtest.py --first 09:32           # old behaviour (from 09:15 candle)
  python m17_backtest.py --target 0.10 --stop 0.05
  python m17_backtest.py --from 2026-01-01 --to 2026-06-30 --trades out.csv
  python m17_backtest.py --sweep                 # grid of target/stop/first-check
  python m17_backtest.py --fetch --days 365      # download NIFTY 1-min from Kite
"""
import argparse, csv, datetime as dt, math, os, sys, collections, itertools

HERE = os.path.dirname(os.path.abspath(__file__))

CONFIG = dict(
    nifty_csv=os.path.join(HERE, "data", "m17_nifty_1min.csv"),
    vix_csv=os.path.join(HERE, "data", "m17_india_vix_daily.csv"),
    lots=10, lot_size=65,
    first_check="10:32",      # minute 17 of the 10:15 candle -> no trades before 10:15
    last_check="15:02",
    check_minute=17,          # minute inside the 30-min candle when we look
    target=0.05, stop=0.03,   # on option premium
    square_off="15:15",
    skip_expiry_day=True,
    expiry_weekday=1,         # Tuesday (NIFTY weekly expiry since Sep 2025)
    need_1m=True, need_15m=True,
    max_trades_per_day=12,
    skip_vix=(16.0, 18.0),    # skip the day if the previous day's India VIX close is in [lo, hi); None = trade every day
    min_move=0,               # Nifty must have moved at least this many points in the 30-min candle so far
    trail=None,               # (start, gap): once premium is up `start`, stop trails `gap` below the high (replaces target)
    hold=0,                   # extra minutes a trade may stay open after the 30-min candle ends (with trail)
    one_position_at_a_time=True,
    strike_step=50,
    rate=0.065,
    vix_mult=1.0,             # scale VIX -> option IV
    brokerage_per_order=20.0, slippage_pct=0.0005,
)

# "improved" preset: skip small moves + trailing stop + skip VIX 16-18 (best on the Nov 2025-Dec 2026 test)
IMPROVED = dict(min_move=10, trail=(0.10, 0.05), hold=60, stop=0.03, skip_vix=(16.0, 18.0))

# ---------------------------------------------------------------- data
def hm(m):  return "%02d:%02d" % (m // 60, m % 60)
def mins(s): h, m = s.split(":"); return int(h) * 60 + int(m)

def load_nifty(path):
    days = collections.OrderedDict()
    with open(path) as f:
        for r in csv.DictReader(f):
            d, t = r["datetime"][:10], r["datetime"][11:16]
            if "09:15" <= t <= "15:29":
                days.setdefault(d, {})[t] = tuple(float(r[k]) for k in ("open", "high", "low", "close"))
    return collections.OrderedDict(sorted(days.items()))

def load_vix(path):
    v = {}
    if os.path.exists(path):
        with open(path) as f:
            for r in csv.DictReader(f): v[r["date"][:10]] = float(r["close"])
    return v

def fetch_kite(days, out):
    """Download NIFTY 50 1-min candles from Kite in 60-day chunks."""
    from kiteconnect import KiteConnect
    k = KiteConnect(api_key=os.environ["KITE_API_KEY"]); k.set_access_token(os.environ["KITE_ACCESS_TOKEN"])
    end = dt.datetime.now(); start = end - dt.timedelta(days=days); rows = []
    while start < end:
        e = min(start + dt.timedelta(days=59), end)
        rows += k.historical_data(256265, start, e, "minute"); start = e + dt.timedelta(minutes=1)
    with open(out, "w", newline="") as f:
        w = csv.writer(f); w.writerow(["datetime", "open", "high", "low", "close"])
        for r in rows: w.writerow([r["date"].strftime("%Y-%m-%d %H:%M"), r["open"], r["high"], r["low"], r["close"]])
    print(f"saved {len(rows)} candles -> {out}")

# ---------------------------------------------------------------- pricing
def _N(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def bs(S, K, T, s, cp, r):
    if T <= 0: return max((S - K) if cp == "CE" else (K - S), 0.05)
    d1 = (math.log(S / K) + (r + s * s / 2) * T) / (s * math.sqrt(T)); d2 = d1 - s * math.sqrt(T)
    p = S * _N(d1) - K * math.exp(-r * T) * _N(d2) if cp == "CE" else K * math.exp(-r * T) * _N(-d2) - S * _N(-d1)
    return max(p, 0.05)

def next_expiry(d, wd):
    e = d + dt.timedelta((wd - d.weekday()) % 7)
    return e

def charges(buy, sell, q, C):
    tb, ts = buy * q, sell * q
    exch = 0.0003503 * (tb + ts); sebi = 1e-6 * (tb + ts); brk = 2 * C["brokerage_per_order"]
    return brk + 0.001 * ts + exch + sebi + 0.00003 * tb + 0.18 * (brk + exch + sebi) + C["slippage_pct"] * (tb + ts)

# ---------------------------------------------------------------- engine
def run(days, vix, C, date_from=None, date_to=None):
    q = C["lots"] * C["lot_size"]; trades = []
    first, last, sq = mins(C["first_check"]), mins(C["last_check"]), mins(C["square_off"])
    vdates = sorted(vix)
    for d, B in days.items():
        if (date_from and d < date_from) or (date_to and d > date_to) or len(B) < 300: continue
        dd = dt.date.fromisoformat(d); exp = next_expiry(dd, C["expiry_weekday"])
        if C["skip_expiry_day"] and exp == dd: continue
        if exp == dd: exp += dt.timedelta(7)
        prev = [x for x in vdates if x < d]; pvix = vix[prev[-1]] if prev else 14.0
        if C.get("skip_vix") and C["skip_vix"][0] <= pvix < C["skip_vix"][1]: continue
        iv = pvix / 100 * C["vix_mult"]
        wdays = sum(1 for i in range(1, (exp - dd).days + 1) if (dd + dt.timedelta(i)).weekday() < 5)
        T = lambda m: (wdays * 375 + 930 - (m + 1)) / (375 * 252)
        busy_until, n_today = -1, 0
        for s0 in range(555, 915, 30):                     # 30-min candle starts 09:15 .. 14:45
            chk = s0 + C["check_minute"]                   # e.g. 10:15 + 17 = 10:32
            if chk < first or chk > last or n_today >= C["max_trades_per_day"]: continue
            if C["one_position_at_a_time"] and chk < busy_until: continue
            try:
                o30 = B[hm(s0)][0]; now = B[hm(chk - 1)][3]
                h15o, h15c = B[hm(s0)][0], B[hm(s0 + 14)][3]
                m1o, m1c = B[hm(chk - 1)][0], B[hm(chk - 1)][3]
            except KeyError: continue
            if abs(now - o30) < C.get("min_move", 0): continue
            up = now > o30 and (not C["need_15m"] or h15c > h15o) and (not C["need_1m"] or m1c > m1o)
            dn = now < o30 and (not C["need_15m"] or h15c < h15o) and (not C["need_1m"] or m1c < m1o)
            if not (up or dn): continue
            cp = "CE" if up else "PE"
            if hm(chk) not in B: continue
            S0 = B[hm(chk)][0]; K = round(S0 / C["strike_step"]) * C["strike_step"]
            entry = bs(S0, K, T(chk) + 1 / (375 * 252), iv, cp, C["rate"])
            tgt, stp = entry * (1 + C["target"]), entry * (1 - C["stop"])
            end = min(s0 + 30 + C.get("hold", 0), sq); exit_px, why, xt = None, None, None
            ts, gap = C.get("trail") or (None, None); peak = entry
            for m in range(chk, end):
                k = hm(m)
                if k not in B: continue
                o, h, l, c = B[k]
                worst = bs(l if cp == "CE" else h, K, T(m), iv, cp, C["rate"])
                best = bs(h if cp == "CE" else l, K, T(m), iv, cp, C["rate"])
                if worst <= stp: exit_px, why, xt = stp, ("trail" if stp > entry * (1 - C["stop"]) + 1e-9 else "stop"), m; break
                if ts is None and best >= tgt: exit_px, why, xt = tgt, "target", m; break
                if ts is not None:
                    peak = max(peak, best)
                    if peak >= entry * (1 + ts): stp = max(stp, peak * (1 - gap))
                exit_px, why, xt = bs(c, K, T(m), iv, cp, C["rate"]), "time", m + 1
            if exit_px is None: continue
            pnl = (exit_px - entry) * q - charges(entry, exit_px, q, C)
            trades.append(dict(date=d, entry=hm(chk), exit=hm(xt), side=cp, strike=K, spot=S0,
                               entry_px=round(entry, 2), exit_px=round(exit_px, 2), reason=why,
                               pct=round((exit_px / entry - 1) * 100, 2), pnl=round(pnl, 2)))
            busy_until, n_today = xt, n_today + 1
    return trades

def summary(trades, label=""):
    if not trades: return f"{label} no trades"
    n = len(trades); net = sum(t["pnl"] for t in trades); w = [t for t in trades if t["pnl"] > 0]
    days = len({t["date"] for t in trades}); by = collections.Counter(t["reason"] for t in trades)
    eq, peak, dd = 0, 0, 0
    for t in trades: eq += t["pnl"]; peak = max(peak, eq); dd = min(dd, eq - peak)
    avgw = sum(t["pnl"] for t in w) / len(w) if w else 0
    l = [t["pnl"] for t in trades if t["pnl"] <= 0]; avgl = sum(l) / len(l) if l else 0
    return (f"{label}trades {n} on {days} days | wins {len(w)/n:.0%} | target {by['target']} stop {by['stop']} "
            f"time {by['time']} trail {by['trail']} | avg win {avgw:,.0f} avg loss {avgl:,.0f} | NET Rs {net:,.0f} | max DD Rs {dd:,.0f}")

def monthly(trades):
    m = collections.OrderedDict()
    for t in trades: m.setdefault(t["date"][:7], []).append(t["pnl"])
    return "\n".join(f"  {k}: {len(v):3d} trades  Rs {sum(v):>10,.0f}" for k, v in m.items())

# ---------------------------------------------------------------- bot (/m17test)
def _save_csv(df, path, daily=False):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "close"] if daily else ["datetime", "open", "high", "low", "close"])
        for ts, r in df.iterrows():
            w.writerow([ts.strftime("%Y-%m-%d"), r["close"]] if daily else
                       [ts.strftime("%Y-%m-%d %H:%M"), r["open"], r["high"], r["low"], r["close"]])

def bot_run(days=365):
    for stream in (sys.stdout, sys.stderr):
        try: stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception: pass
    from backtest import load_cfg
    from kite_io import Kite, NIFTY_TOKEN, VIX_TOKEN
    from stock_swing import tg_send
    cfg = load_cfg(); kite = Kite(cfg)
    if not kite.logged_in():
        tg_send(cfg, "M17 test: Kite not logged in - send /login, then /m17test."); return
    C = dict(CONFIG); end = dt.datetime.now(); start = end - dt.timedelta(days=days)
    nifty = kite.candles(NIFTY_TOKEN, start, end, "minute")
    vix = kite.candles(VIX_TOKEN, start - dt.timedelta(days=10), end, "day")
    _save_csv(nifty, C["nifty_csv"]); _save_csv(vix, C["vix_csv"], daily=True)
    D, V = load_nifty(C["nifty_csv"]), load_vix(C["vix_csv"])
    lines = [f"M17 BACKTEST  {next(iter(D))} .. {next(reversed(D))} ({len(D)} days), {C['lots']} lots x {C['lot_size']}",
             "Option prices MODELLED (Black-Scholes + VIX): real fills are worse. Charges + 0.05% slippage included.", ""]
    T0 = run(D, V, C)
    CI = dict(C, **IMPROVED); T = run(D, V, CI)
    lines += [f"Both versions: first check {C['first_check']} (no trade before 10:15), no expiry day, skip days with VIX 16-18.", "",
              f"CURRENT (+{C['target']:.0%} / -{C['stop']:.0%}, exit at 30m end):", summary(T0), "",
              "IMPROVED (move >= 10 pts, trail 5% below high once +10%, stop -3%, hold up to 60 min more):", summary(T),
              "", "IMPROVED month by month:", monthly(T), "", "SWEEP, current exits (first check / target / stop):"]
    for first, tg, sl in itertools.product(["09:32", "10:32"], [0.05, 0.10, 0.15], [0.03, 0.05]):
        X = dict(C, first_check=first, target=tg, stop=sl); R = run(D, V, X)
        net = sum(t["pnl"] for t in R); w = sum(t["pnl"] > 0 for t in R)
        lines.append(f"  {first}  +{tg:.0%}/-{sl:.0%}: {len(R)} trades, wins {w/max(len(R),1):.0%}, NET Rs {net:,.0f}")
    out = os.path.join(HERE, "data", f"m17_trades_improved_{dt.date.today():%Y%m%d}.csv")
    if T:
        with open(out, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(T[0])); w.writeheader(); w.writerows(T)
    lines.append("\nPaper research only - this never places an order.")
    tg_send(cfg, "\n".join(lines), [out] if T else [])
    print("\n".join(lines))

# ---------------------------------------------------------------- cli
def main():
    if len(sys.argv) > 1 and sys.argv[1] == "bot":
        bot_run(int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 365); return
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--nifty"); p.add_argument("--vix")
    p.add_argument("--first"); p.add_argument("--last")
    p.add_argument("--target", type=float); p.add_argument("--stop", type=float)
    p.add_argument("--lots", type=int); p.add_argument("--max-trades", type=int)
    p.add_argument("--allow-expiry", action="store_true")
    p.add_argument("--improved", action="store_true", help="move>=10 pts, trail +10%%/5%%, hold +60 min, skip VIX 16-18")
    p.add_argument("--vix-skip", help="e.g. 16-18, or 'none'")
    p.add_argument("--from", dest="dfrom"); p.add_argument("--to", dest="dto")
    p.add_argument("--trades", help="write trades to this CSV")
    p.add_argument("--sweep", action="store_true"); p.add_argument("--monthly", action="store_true")
    p.add_argument("--fetch", action="store_true"); p.add_argument("--days", type=int, default=365)
    a = p.parse_args(); C = dict(CONFIG)
    for k, v in (("nifty_csv", a.nifty), ("vix_csv", a.vix), ("first_check", a.first), ("last_check", a.last),
                 ("target", a.target), ("stop", a.stop), ("lots", a.lots), ("max_trades_per_day", a.max_trades)):
        if v is not None: C[k] = v
    if a.allow_expiry: C["skip_expiry_day"] = False
    if a.improved: C.update(IMPROVED)
    if a.vix_skip: C["skip_vix"] = None if a.vix_skip == "none" else tuple(float(x) for x in a.vix_skip.split("-"))
    if a.fetch: fetch_kite(a.days, C["nifty_csv"]); return
    days, vix = load_nifty(C["nifty_csv"]), load_vix(C["vix_csv"])
    print(f"data: {len(days)} days {next(iter(days))} .. {next(reversed(days))} | {C['lots']} lots x {C['lot_size']} | option prices MODELLED (Black-Scholes + VIX)")
    if a.sweep:
        for first, tg, sl in itertools.product(["09:32", "10:32"], [0.05, 0.10, 0.15], [0.03, 0.05, 0.10]):
            X = dict(C, first_check=first, target=tg, stop=sl)
            print(summary(run(days, vix, X, a.dfrom, a.dto), f"first {first} tgt {tg:.0%} stop {sl:.0%}: "))
        return
    T = run(days, vix, C, a.dfrom, a.dto)
    print(f"rules: first check {C['first_check']}, " + (f"trail from +{C['trail'][0]:.0%} gap {C['trail'][1]:.0%}, hold +{C['hold']}m" if C.get('trail') else f"target +{C['target']:.0%}")
          + f", stop -{C['stop']:.0%}, min move {C['min_move']} pts, skip VIX {C['skip_vix']}, skip expiry day {C['skip_expiry_day']}")
    print(summary(T))
    if a.monthly: print(monthly(T))
    if a.trades and T:
        with open(a.trades, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(T[0])); w.writeheader(); w.writerows(T)
        print(f"trades -> {a.trades}")

if __name__ == "__main__":
    main()
