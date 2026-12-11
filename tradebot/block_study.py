#!/usr/bin/env python3
"""Block deals, ALL buyers: average holding days and profit per buyer, and buyers grouped as FII / DII / promoter / ...

  /blockstudy            (Telegram)  or   python block_study.py [years]      (PC, 5-15 minutes the first time)

DATA: NSE block-deal CSV exports put in data/block_csv/ (the "Block-Deals-dd-mm-yyyy-to-dd-mm-yyyy.csv" files from the
NSE website), else NSE's historical API (last `years`, default 5; cached in data/deal_history/).
METHOD
 1. Same-day buy + sell by one client in one stock = trading / market making: dropped. Several deals of one client in
    one stock on one day are merged.
 2. Each buyer's buys are matched with that buyer's LATER block SELLS of the same stock (first in, first out):
    REALISED trade = holding days and profit. Most big investors sell in the normal market (not visible here), so
    buys without a later block sale are valued at TODAY's price: OPEN = days held so far and profit so far.
 3. Prices: Kite daily prices are split/bonus-adjusted, block-deal prices are not. Each deal price is put on the same
    basis with factor = deal price / Kite close on the deal day (rounded to the split/bonus ratio when it is not ~1).
 4. Also the return 63 and 250 trading days after each buy (as if you had copied it at the deal price) vs NIFTY.
 5. Buyer type from the name (rules below - a best guess, check the Excel): DII (Indian mutual funds, insurance, EPF,
    AIF), Promoter / group (client name contains the company's own name), FII / FPI (foreign funds, banks, sovereign
    funds), Broker / prop, Bank / financial, Individual / HNI, Corporate / other.
OUTPUT: Telegram summary + data/block_study.xlsx (Categories, Buyers, Buys, Realised trades). Reads data only.
"""
import csv
import datetime as dt
import glob
import json
import os
import re
import statistics as st
import sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as S  # noqa: E402

CSV_DIR = os.path.join(S.DATA, "block_csv")

GENERIC = set("""LIMITED LTD INDIA INDIAN BANK FINANCE FINANCIAL INDUSTRIES INDUSTRY HOLDINGS HOLDING ENTERPRISES CORPORATION
TECHNOLOGIES TECHNOLOGY INTERNATIONAL PHARMA PHARMACEUTICALS SERVICES SOLUTIONS SYSTEMS PRODUCTS POWER ENERGY CAPITAL
INVESTMENT INVESTMENTS VENTURES TRUST FUND GLOBAL GROUP COMPANY PRIVATE LIFE INSURANCE HOUSING HOSPITALS HEALTHCARE
CHEMICALS STEEL CEMENT MOTORS AUTO INFRA INFRASTRUCTURE REALTY ESTATE PROPERTIES DEVELOPERS ELECTRICALS ELECTRIC FOODS
LABORATORIES LABS RETAIL FASHION TEXTILES PAPER PIPES TUBES METALS MINING HOTELS NETWORK MEDIA SECURITIES MARKETS ASSET
MANAGEMENT GENERAL NATIONAL UNITED EQUITY OPPORTUNITIES EMERGING ASIA PACIFIC SOUTH NORTH AMERICA AMERICAN BHARAT""".split())
FOREIGN_FIRST = ("GMBH", "STICHTING", "SOCIEDAD", "(US)", "L.L.C", " ICVC", "SICAV", " ODI", "FONDS", "INVESTERINGSFORENINGEN",
                 "NORDEA", "MARSHALL WACE", "NOMURA TRUST AND BANKING", "PTE", " LLC", "L.P.", " PLC", "MAURITIUS", "SINGAPORE",
                 "CAYMAN", "INVESTMENT AUTHORITY", "ISHARES", " PTY", "AUSTRALIANSUPER", "SUPERANNUATION", "SOCIAL INSURANCE",
                 "VANECK", "WISDOMTREE", "STATE STREET", "MSCI", "GOVERNMENT OF", "NORGES", "MONETARY AUTHORITY", "ABU DHABI", "QATAR", "KUWAIT",
                 "TEMASEK", "CPPIB", "CANADA PENSION", "ONTARIO", "LUXEMBOURG", "IRELAND", "SUB-FUND", "SUB FUND")
DII = ("MUTUAL FUND", " MF ", " MF-", "LIFE INSURANCE CORPORATION", "INSURANCE COMPANY", "GENERAL INSURANCE", "LIFE INSURANCE CO",
       "EMPLOYEES PROVIDENT", "PROVIDENT FUND", "NPS TRUST", "PENSION FUND MANAGEMENT", "ALTERNATIVE INVESTMENT", " AIF",
       "CATEGORY III", "CATEGORY II", "PORTFOLIO MANAGEMENT", "ASSET MANAGEMENT COMPANY", "AMC LTD", "AMC LIMITED")
FII = ("MORGAN STANLEY", "GOLDMAN", "SOCIETE GENERALE", "BNP", "CITIGROUP", "MERRILL", "BOFA", "J P MORGAN", "JPMORGAN",
       "J.P. MORGAN", "NOMURA", " UBS", "CLSA", "BARCLAYS", "HSBC", "DEUTSCHE", "VANGUARD", "BLACKROCK", "FIDELITY", " GIC",
       "FUND", " ETF", "MASTER", "OPPORTUNITIES", "GLOBAL", "EMERGING", "ASIA", " B.V", " BV ", " SA ", " AG ", " INC", " LP ", " CORP ")
BROKER = ("SECURITIES LIMITED", "SECURITIES LTD", "SECURITIES PRIVATE", "BROKING", "STOCK BROKER", "SHARE BROKER",
          "CAPITAL MARKETS", "FINVEST", "COMMODITIES", "SHARES & SECURITIES", "ERROR ACCOUNT")
CORP = ("LTD", "LIMITED", "LLP", "PVT", "PRIVATE", "FUND", "TRUST", "BANK", "CORPORATION", "COMPANY", " CO.", " INC", "CAPITAL",
        "INVEST", "HOLDING", "PARTNERS", "ADVISOR", "VENTURE", "ENTERPRISE", "FOUNDATION", "AUTHORITY", "GOVERNMENT",
        "INDUSTRIES", "FINANCE", "SECURITIES", "INSURANCE", "TRADERS", "TRADING", "EXPORTS", "AGENCIES", "& CO", "FIRM")


def category(client, security):
    c = " " + client.upper().replace(",", " ") + " "
    words = [w for w in re.findall(r"[A-Z]{5,}", (security or "").upper()) if w not in GENERIC]
    if any(k in c for k in FOREIGN_FIRST):
        return "FII / FPI (foreign)"
    if any(k in c for k in DII):
        return "DII (MF / insurance / AIF)"
    if "PROMOTER" in c or any(w in c for w in words):
        return "Promoter / group (name match)"
    if any(k in c for k in BROKER) and "FUND" not in c:
        return "Broker / prop trader"
    if any(k in c for k in FII):
        return "FII / FPI (foreign)"
    if " BANK" in c:
        return "Bank / financial"
    if not any(k in c for k in CORP):
        return "Individual / HNI"
    return "Corporate / other"


def read_csvs():
    rows = set()
    for f in glob.glob(os.path.join(CSV_DIR, "*.csv")):
        with open(f, encoding="utf-8-sig", errors="replace") as fh:
            r = csv.reader(fh)
            next(r, None)
            for x in r:
                if len(x) < 7 or not x[0].strip():
                    continue
                try:
                    d = dt.datetime.strptime(x[0].strip(), "%d-%b-%Y").date().isoformat()
                    q = int(float(x[5].replace(",", "").strip() or 0))
                    p = float(x[6].replace(",", "").strip() or 0)
                except ValueError:
                    continue
                rows.add((d, x[1].strip(), x[2].strip(), x[3].strip().upper(), x[4].strip().upper(), q, p))
    return sorted(rows)


def read_api(years, log):
    import deal_study
    got, fails, err = deal_study.nse_history(years, log=log)
    return sorted({(r["date"], r["symbol"], "", r["client"].upper(), r["side"], int(r["qty"]), float(r["price"])) for r in got}), fails, err


def build(rows):
    """-> (buys, realised) after merging same-day deals, dropping same-day round trips, FIFO matching."""
    agg, names = defaultdict(lambda: [0, 0.0]), {}
    for d, s, n, c, side, q, p in rows:
        if side not in ("BUY", "SELL") or not q or not p:
            continue
        a = agg[(d, s, c, side)]
        a[0] += q
        a[1] += q * p
        if n:
            names[s] = n
    sides = defaultdict(set)
    for (d, s, c, side) in agg:
        sides[(d, s, c)].add(side)
    deals = sorted((d, s, c, side, q, v / q) for (d, s, c, side), (q, v) in agg.items() if len(sides[(d, s, c)]) == 1)
    lots, buys, realised = defaultdict(list), [], []
    for d, s, c, side, q, p in deals:
        if side == "BUY":
            b = dict(date=d, sym=s, client=c, qty=q, price=p, left=q)
            buys.append(b)
            lots[(c, s)].append(b)
        else:
            rem = q
            while rem > 0 and lots[(c, s)]:
                b = lots[(c, s)][0]
                m = min(rem, b["left"])
                realised.append(dict(client=c, sym=s, buy_date=b["date"], sell_date=d, qty=m, buy=b["price"], sell=p))
                b["left"] -= m
                rem -= m
                if b["left"] <= 0:
                    lots[(c, s)].pop(0)
    return buys, realised, names


def factor(deal_px, close):
    """deal price / adjusted close -> 1 when no split/bonus since, else the split ratio (e.g. 2, 5, 10)."""
    if not close:
        return None
    f = deal_px / close
    if 0.85 <= f <= 1.15:
        return 1.0
    for r in (1.5, 2, 2.5, 3, 4, 5, 10, 20):
        if abs(f / r - 1) <= 0.12:
            return r
    return None  # unclear (big gap or bad data): skip


def run(cfg, kite, years=5, log=print, source="auto"):
    """source: auto = CSV files, else NSE; nse = NSE download only; both = CSV files + NSE download (duplicates removed)."""
    years = max(0.25, min(float(years), 20))
    csv_rows = read_csvs() if source in ("auto", "both") else []
    nfiles = len(glob.glob(os.path.join(CSV_DIR, "*.csv")))
    rows, parts = list(csv_rows), []
    if csv_rows:
        parts.append(f"{len(csv_rows)} deals from {nfiles} CSV files")
    if source in ("nse", "both") or not csv_rows:
        api, fails, err = read_api(years, log)
        have = {(d, s, c, side, q, round(p, 2)) for d, s, n, c, side, q, p in rows}
        new = [r for r in api if (r[0], r[1], r[3], r[4], r[5], round(r[6], 2)) not in have]
        rows += new
        first = min((r[0] for r in api), default=None)
        parts.append(f"{len(new)} {'new ' if csv_rows else ''}deals from NSE ({years:g} years asked"
                     + (f", data found from {first}" if first else "") + (f", {fails} windows failed: {err}" if fails else "") + ")")
    src = " + ".join(parts) if parts else "no deals"
    if not rows:
        return "Block study: no deals (put the NSE CSV files in data/block_csv, or NSE did not answer).", []
    buys, realised, names = build(rows)
    inst = {x["tradingsymbol"]: x for x in kite.kc.instruments("NSE")}
    for s, x in inst.items():
        names.setdefault(s, x.get("name") or "")
    start = min(dt.date.fromisoformat(b["date"]) for b in buys) - dt.timedelta(days=10)
    NB = S.daily(kite, "NIFTY_50_INDEX", S.NIFTY_TOKEN, start)
    nidx = {b["d"]: k for k, b in enumerate(NB)}
    px, skipped = {}, set()
    syms = sorted({b["sym"] for b in buys})
    for n, s in enumerate(syms, 1):
        if s not in inst:
            skipped.add(s)
            continue
        try:
            px[s] = S.daily(kite, s, int(inst[s]["instrument_token"]), start)
        except Exception as e:
            log(f"  {s}: {e}")
            skipped.add(s)
        if n % 50 == 0:
            log(f"  prices {n}/{len(syms)}")
    def at(B, d):
        """index of the bar on or just before date d"""
        lo, hi, k = 0, len(B) - 1, None
        while lo <= hi:
            mid = (lo + hi) // 2
            if B[mid]["d"] <= d:
                k, lo = mid, mid + 1
            else:
                hi = mid - 1
        return k
    today = dt.date.today()
    out_buys = []
    for b in buys:
        B = px.get(b["sym"])
        if not B:
            continue
        k = at(B, b["date"])
        if k is None:
            continue
        f = factor(b["price"], B[k]["c"])
        if f is None:
            continue
        ap = b["price"] / f
        r = lambda n: 100 * (B[k + n]["c"] / ap - 1) if k + n < len(B) else None
        n0 = nidx.get(B[k]["d"])
        nr = lambda n: (100 * (NB[n0 + n]["c"] / NB[n0]["c"] - 1) if n0 is not None and n0 + n < len(NB) else None)
        held = b["left"] / b["qty"]
        out_buys.append(dict(date=b["date"], sym=b["sym"], client=b["client"], cat=category(b["client"], names.get(b["sym"], "")),
                             cr=round(b["qty"] * b["price"] / 1e7, 2), price=round(b["price"], 2), adj_price=round(ap, 2),
                             r63=r(63), n63=nr(63), r250=r(250), n250=nr(250), now=100 * (B[-1]["c"] / ap - 1),
                             days_now=(today - dt.date.fromisoformat(b["date"])).days, still_held_share=round(held, 2)))
    out_real = []
    for t in realised:
        B = px.get(t["sym"])
        if not B:
            continue
        k1, k2 = at(B, t["buy_date"]), at(B, t["sell_date"])
        if k1 is None or k2 is None:
            continue
        f1, f2 = factor(t["buy"], B[k1]["c"]), factor(t["sell"], B[k2]["c"])
        if not f1 or not f2:
            continue
        ret = 100 * ((t["sell"] / f2) / (t["buy"] / f1) - 1)
        days = (dt.date.fromisoformat(t["sell_date"]) - dt.date.fromisoformat(t["buy_date"])).days
        out_real.append(dict(t, cat=category(t["client"], names.get(t["sym"], "")), ret=round(ret, 2), days=days,
                             cr=round(t["qty"] * t["buy"] / 1e7, 2)))
    # per buyer
    by = defaultdict(lambda: dict(buys=[], real=[]))
    for b in out_buys:
        by[b["client"]]["buys"].append(b)
    for t in out_real:
        by[t["client"]]["real"].append(t)
    def wavg(xs, key, w="cr"):
        tot = sum(x[w] for x in xs if x[key] is not None)
        return sum(x[key] * x[w] for x in xs if x[key] is not None) / tot if tot else None
    avg = lambda v: st.mean(v) if v else None
    buyers = []
    for c, v in by.items():
        bs, rs = v["buys"], v["real"]
        if not bs:
            continue
        opn = [b for b in bs if b["still_held_share"] > 0]
        buyers.append(dict(buyer=c, type=bs[0]["cat"], buys=len(bs), stocks=len({b["sym"] for b in bs}), bought_cr=round(sum(b["cr"] for b in bs)),
                           realised_trades=len(rs), realised_avg_days=avg([t["days"] for t in rs]), realised_avg_pct=avg([t["ret"] for t in rs]),
                           open_buys=len(opn), open_avg_days=avg([b["days_now"] for b in opn]), open_avg_pct=avg([b["now"] for b in opn]),
                           all_avg_pct_to_today=avg([b["now"] for b in bs]), value_wtd_pct_to_today=wavg(bs, "now"),
                           avg_days_held=avg([t["days"] for t in rs] + [b["days_now"] for b in opn]),
                           r63=avg([b["r63"] for b in bs if b["r63"] is not None]), nifty63=avg([b["n63"] for b in bs if b["n63"] is not None]),
                           r250=avg([b["r250"] for b in bs if b["r250"] is not None]), nifty250=avg([b["n250"] for b in bs if b["n250"] is not None]),
                           win250=(100 * sum(b["r250"] > 0 for b in bs if b["r250"] is not None) / max(1, sum(b["r250"] is not None for b in bs)))))
    # per category
    cats = defaultdict(list)
    for b in out_buys:
        cats[b["cat"]].append(b)
    rcat = defaultdict(list)
    for t in out_real:
        rcat[t["cat"]].append(t)
    f1 = lambda x: "-" if x is None else f"{x:+.1f}%"
    lines = [f"\U0001f4bc BLOCK DEAL BUYERS - {src}", f"{len(out_buys)} buys priced ({len(skipped)} stocks without Kite prices, e.g. "
             f"renamed/delisted), {len(out_real)} buys later SOLD in a block deal by the same buyer.", "",
             "BY TYPE (avg per buy; 'to today' = still held as far as block data shows; vs NIFTY same days):"]
    cat_rows = []
    for k, v in sorted(cats.items(), key=lambda kv: -sum(b["cr"] for b in kv[1])):
        r250 = [b["r250"] for b in v if b["r250"] is not None]
        n250 = [b["n250"] for b in v if b["n250"] is not None]
        r63 = [b["r63"] for b in v if b["r63"] is not None]
        rr = rcat.get(k, [])
        row = dict(type=k, buys=len(v), buyers=len({b["client"] for b in v}), bought_cr=round(sum(b["cr"] for b in v)),
                   r63=avg(r63), r250=avg(r250), nifty250=avg(n250), win250=100 * sum(x > 0 for x in r250) / len(r250) if r250 else None,
                   to_today=avg([b["now"] for b in v]), avg_days_to_today=avg([b["days_now"] for b in v]),
                   realised=len(rr), realised_days=avg([t["days"] for t in rr]), realised_pct=avg([t["ret"] for t in rr]))
        cat_rows.append(row)
        lines.append(f"{k}: {row['buys']} buys, {row['buyers']} buyers, Rs {row['bought_cr']:,} cr | 3M {f1(row['r63'])} | 1Y {f1(row['r250'])} "
                     f"(NIFTY {f1(row['nifty250'])}, win {row['win250'] or 0:.0f}%) | to today {f1(row['to_today'])} over "
                     f"{row['avg_days_to_today'] or 0:.0f} days" + (f" | sold in block: {len(rr)}, avg {row['realised_days']:.0f} days, "
                                                                     f"{f1(row['realised_pct'])}" if rr else ""))
    good = [b for b in buyers if b["buys"] >= 3 and b["r250"] is not None]
    good.sort(key=lambda b: -(b["r250"] - (b["nifty250"] or 0)))
    lines += ["", "BEST BUYERS (3+ buys; avg 1-year return after their buys minus NIFTY):"]
    for b in good[:12]:
        lines.append(f"  {b['buyer'][:42]} [{b['type'].split(' ')[0]}] {b['buys']} buys | 1Y {f1(b['r250'])} vs NIFTY {f1(b['nifty250'])} | "
                     f"held {b['avg_days_held'] or 0:.0f} days avg, to today {f1(b['all_avg_pct_to_today'])}")
    lines += ["", "WORST BUYERS:"]
    for b in good[-6:][::-1]:
        lines.append(f"  {b['buyer'][:42]} [{b['type'].split(' ')[0]}] {b['buys']} buys | 1Y {f1(b['r250'])} vs NIFTY {f1(b['nifty250'])}")
    big = sorted(buyers, key=lambda b: -b["bought_cr"])[:8]
    lines += ["", "BIGGEST BUYERS (Rs cr):"]
    for b in big:
        lines.append(f"  {b['buyer'][:42]} [{b['type'].split(' ')[0]}] Rs {b['bought_cr']:,} cr, {b['buys']} buys | 1Y {f1(b['r250'])} | "
                     f"to today {f1(b['all_avg_pct_to_today'])}")
    lines += ["", "Buyer type is guessed from the name - check the Excel (sheet Buyers). Full list: data/block_study.xlsx.",
              "Research only - the bot never places orders."]
    files = []
    try:
        import pandas as pd
        path = os.path.join(S.DATA, "block_study.xlsx")
        with pd.ExcelWriter(path) as xw:
            pd.DataFrame(cat_rows).to_excel(xw, sheet_name="Categories", index=False)
            pd.DataFrame(sorted(buyers, key=lambda b: -b["bought_cr"])).to_excel(xw, sheet_name="Buyers", index=False)
            pd.DataFrame(out_buys).to_excel(xw, sheet_name="Buys", index=False)
            pd.DataFrame(out_real).to_excel(xw, sheet_name="Realised trades", index=False)
            pd.DataFrame(sorted(skipped), columns=["no Kite prices"]).to_excel(xw, sheet_name="Skipped", index=False)
        files.append(path)
    except Exception as e:
        lines.append(f"(Excel failed: {e})")
    return "\n".join(lines), files


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    cfg = S.load_cfg()
    kite = S.Kite(cfg)
    if not kite.logged_in():
        S.tg_send(cfg, "Block study: Kite not logged in - send /login first.")
        return
    source, years = "auto", 5
    for a in sys.argv[1:]:
        a = a.lower()
        if a in ("nse", "both", "auto"):
            source = a
        elif a == "all":
            years = 20
        else:
            try:
                years = float(a)
            except ValueError:
                pass
    try:
        text, files = run(cfg, kite, years, source=source)
    except Exception as e:
        text, files = f"Block study failed: {type(e).__name__}: {e}", []
    S.tg_send(cfg, text, files)
    print(text)


if __name__ == "__main__":
    main()
