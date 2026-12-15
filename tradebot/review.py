#!/usr/bin/env python3
"""Daily virtual-trade review. Usage: review.py statement1.csv [statement2.csv ...]
Dedupes trades across statements (symbol + entry time), scores each day against RULES,
and prints a trend table across all days."""
import csv, sys, os, datetime as dt, statistics as st, json

RULES = {
    "daily_loss_stop": -15000,      # stop for the day at this net P&L
    "giveback_pct": 0.40,           # stop when you give back 40% of the day's peak (peak > 25k)
    "giveback_min_peak": 25000,
    "last_entry": dt.time(12, 0) ,  # no new entries after this
    "max_trades": 20,
    "max_hold_loser_s": 180,        # a loser held longer than this = hope trade
    "max_loss_per_trade": -5000,
    "max_qty": 1950,                # 30 lots of 65
    "min_gap_s": 60,                # pause after each exit
}


# newer virtual-trading export (Enter Date, Exit Date, Instrument, ... NET P/L)
NEW_COLS = {"Enter Date": "Entry Time", "Exit Date": "Exit Time", "Instrument": "Symbol",
            "Quantity": "Qty", "Entry Price": "Avg Price", "Total Tax": "Charges", "NET P/L": "Net P&L"}


FORMATS = ("%m/%d/%Y %I:%M:%S %p",   # app export: 11/30/2026 01:08:02 pm
           "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M",   # re-saved in Excel (India): 1/12/2026 13:00
           "%Y-%m-%d %H:%M:%S", "%m/%d/%Y %H:%M")


def parse_time(s):
    s = s.strip()
    for f in FORMATS:
        try:
            return dt.datetime.strptime(s, f)
        except ValueError:
            pass
    raise ValueError(s)

def load(paths):
    seen, rows = set(), []
    for f in paths:
        r = list(csv.reader(open(f, encoding="utf-8-sig")))
        hi = next((i for i, x in enumerate(r) if x and x[0].strip() in ("Order ID", "Enter Date")), None)
        if hi is None:
            print("skipped %s: no 'Order ID' or 'Enter Date' header found" % os.path.basename(f))
            continue
        h = [c.strip() for c in r[hi]]
        if h[0] == "Enter Date":     # newer export: rename to the statement's column names
            h = [NEW_COLS.get(c, c) for c in h]
        for x in r[hi + 1:]:
            if len(x) < len(h) or not x[0] or x[0] == "TOTAL":
                continue
            d = dict(zip(h, x))
            if not d.get("Symbol") or not d["Symbol"].startswith(("NIFTY", "BANKNIFTY", "SENSEX", "FINNIFTY")):
                continue
            if "P&L" not in d and "Exit Price" in d:
                try:
                    d["P&L"] = str((float(d["Exit Price"]) - float(d["Avg Price"])) * float(d["Qty"]))
                except ValueError:
                    continue
            try:
                for k in ["Qty", "Avg Price", "Exit Price", "P&L", "Charges", "Net P&L"]:
                    d[k] = float(d[k])
                d["et"] = parse_time(d["Entry Time"])
                d["xt"] = parse_time(d["Exit Time"])
            except (ValueError, KeyError):
                continue
            key = (d["Symbol"], d["Entry Time"], d["Qty"])
            if key in seen:
                continue
            seen.add(key)
            d["hold"] = (d["xt"] - d["et"]).total_seconds()
            # corrected charges (statement uses old 0.1% STT): brokerage 2x20, STT 0.15% sell,
            # NSE 0.03553% both sides, SEBI Rs10/cr, stamp 0.003% buy, GST 18%
            b, s = d["Qty"] * d["Avg Price"], d["Qty"] * d["Exit Price"]
            txn, sebi = 0.0003553 * (b + s), (b + s) * 1e-6
            d["StmtCharges"] = d["Charges"]
            d["Charges"] = 40 + 0.0015 * s + txn + sebi + 0.00003 * b + 0.18 * (40 + txn + sebi)
            d["P&L"] = s - b
            d["Net P&L"] = d["P&L"] - d["Charges"]
            d["ret"] = (d["Exit Price"] / d["Avg Price"] - 1) * 100 if d["Avg Price"] else 0
            rows.append(d)
    rows.sort(key=lambda d: d["et"])
    return rows

def day_report(rs):
    R = RULES
    net = sum(d["Net P&L"] for d in rs); gross = sum(d["P&L"] for d in rs); chg = sum(d["Charges"] for d in rs)
    w = [d for d in rs if d["Net P&L"] > 0]; l = [d for d in rs if d["Net P&L"] <= 0]
    pf = sum(d["Net P&L"] for d in w) / -sum(d["Net P&L"] for d in l) if l and sum(d["Net P&L"] for d in l) else float("inf")
    # running P&L and the stop rule
    cum = pk = 0; stop_at = None; stop_cum = None; mdd = 0
    for d in sorted(rs, key=lambda d: d["xt"]):
        cum += d["Net P&L"]; pk = max(pk, cum); mdd = min(mdd, cum - pk)
        if stop_at is None and (cum <= R["daily_loss_stop"] or (pk >= R["giveback_min_peak"] and cum < pk * (1 - R["giveback_pct"]))):
            stop_at, stop_cum = d["xt"], cum
    after_stop = [d for d in rs if stop_at and d["et"] > stop_at]
    late = [d for d in rs if d["et"].time() >= R["last_entry"]]
    early = [d for d in rs if d["et"].time() < dt.time(9, 20)]
    hope = [d for d in rs if d["Net P&L"] < 0 and d["hold"] > R["max_hold_loser_s"]]
    big_loss = [d for d in rs if d["Net P&L"] < R["max_loss_per_trade"]]
    oversize = [d for d in rs if d["Qty"] > R["max_qty"]]
    # averaging down: new entry in same symbol while an earlier one is open, at a lower price
    avg_down = [d for d in rs if any(e is not d and e["Symbol"] == d["Symbol"] and e["et"] < d["et"] < e["xt"]
                                     and d["Avg Price"] < e["Avg Price"] for e in rs)]
    both_sides = [d for d in rs if any(e is not d and e["et"] <= d["et"] < e["xt"]
                                       and e["Symbol"][-2:] != d["Symbol"][-2:] for e in rs)]
    quick = []
    for a, b in zip(rs, rs[1:]):
        if (b["et"] - a["xt"]).total_seconds() < R["min_gap_s"]:
            quick.append(b)
    s = lambda xs: round(sum(d["Net P&L"] for d in xs))
    checks = [
        ("Trades <= %d" % R["max_trades"], len(rs) <= R["max_trades"], "%d trades" % len(rs), None),
        ("No entries after %s" % R["last_entry"].strftime("%H:%M"), not late, "%d late" % len(late), s(late)),
        ("No AMO / entry before 09:20", not early, "%d early" % len(early), s(early)),
        ("Respected daily stop", not after_stop, ("hit %s at %s, then %d more trades" % (round(stop_cum), stop_at.strftime("%H:%M"), len(after_stop))) if after_stop else ("hit, stopped" if stop_at else "not hit"), s(after_stop)),
        ("No averaging down", not avg_down, "%d adds to losers" % len(avg_down), s(avg_down)),
        ("Losers cut < %ds" % R["max_hold_loser_s"], not hope, "%d hope trades" % len(hope), s(hope)),
        ("No loss > %d" % -R["max_loss_per_trade"], not big_loss, "%d big losses" % len(big_loss), s(big_loss)),
        ("Qty <= %d" % R["max_qty"], not oversize, "%d oversize" % len(oversize), s(oversize)),
        ("Never CE+PE together", not both_sides, "%d overlaps" % len(both_sides), s(both_sides)),
        ("Wait %ds between trades" % R["min_gap_s"], not quick, "%d rushed re-entries" % len(quick), s(quick)),
    ]
    by_sym = {}
    for d in rs:
        by_sym.setdefault(d["Symbol"], []).append(d)
    return dict(n=len(rs), net=net, gross=gross, chg=chg, win=len(w) / len(rs) * 100, pf=pf,
                avgw=st.mean([d["ret"] for d in rs if d["P&L"] > 0] or [0]),
                avgl=st.mean([d["ret"] for d in rs if d["P&L"] < 0] or [0]),
                peak=pk, mdd=mdd, final=cum, stop_cum=stop_cum, checks=checks,
                morning=s([d for d in rs if d["et"].time() < R["last_entry"]]), afternoon=s(late),
                sym={k: (len(v), s(v)) for k, v in by_sym.items()},
                worst=sorted(rs, key=lambda d: d["Net P&L"])[:3])

def main():
    rows = load(sys.argv[1:])
    days = sorted({d["et"].date() for d in rows})
    reps = {day: day_report([d for d in rows if d["et"].date() == day]) for day in days}
    last = days[-1]; r = reps[last]
    print("=== %s ===" % last)
    print("trades %d | win %.0f%% | PF %.2f | gross %+.0f | charges %.0f | NET %+.0f" % (r["n"], r["win"], r["pf"], r["gross"], r["chg"], r["net"]))
    print("avg win %+.1f%% prem | avg loss %+.1f%% prem | peak %+.0f | max drawdown %.0f" % (r["avgw"], r["avgl"], r["peak"], r["mdd"]))
    print("before %s: %+d | after: %+d" % (RULES["last_entry"].strftime("%H:%M"), r["morning"], r["afternoon"]))
    print("by strike:", ", ".join("%s %d tr %+d" % (k[-7:], n, v) for k, (n, v) in sorted(r["sym"].items(), key=lambda kv: kv[1][1])))
    score = sum(ok for _, ok, _, _ in r["checks"])
    print("RULES %d/%d" % (score, len(r["checks"])))
    for name, ok, detail, cost in r["checks"]:
        print("  %s %-26s %s%s" % ("OK  " if ok else "MISS", name, detail, "" if ok or cost is None else "  (net %+d)" % cost))
    print("worst:", "; ".join("%s %s %d@%.2f->%.2f %ds %+d" % (d["et"].strftime("%H:%M"), d["Symbol"][-7:], d["Qty"], d["Avg Price"], d["Exit Price"], d["hold"], d["Net P&L"]) for d in r["worst"]))
    if r["stop_cum"] is not None:
        print("if you had stopped at the rule: %+.0f instead of %+.0f" % (r["stop_cum"], r["final"]))
    print("\n=== trend ===")
    print("%-10s %5s %5s %5s %9s %8s %9s %6s" % ("day", "n", "win%", "PF", "net", "charges", "peak", "rules"))
    tot = 0
    for day in days:
        x = reps[day]; tot += x["net"]
        print("%-10s %5d %5.0f %5.2f %+9.0f %8.0f %+9.0f %3d/%d" % (day, x["n"], x["win"], x["pf"], x["net"], x["chg"], x["peak"], sum(ok for _, ok, _, _ in x["checks"]), len(x["checks"])))
    print("cumulative net %+.0f over %d days" % (tot, len(days)))

if __name__ == "__main__":
    main()
