#!/usr/bin/env python3
"""Tips from Telegram channels/groups: pick out NSE shares, check them with our rules, watch them, track the results.

How messages get here (both end up in data/tips_inbox.jsonl):
  1. FORWARD a channel post to the bot (works for any channel, nothing to set up), or send  /tip <text>.
  2. AUTO-READ: channel_reader.py, logged in as YOUR Telegram account, copies every new post of the channels in
     config "tip_channels" (setup: top of channel_reader.py).
For every share found:
  - records the tip (time, source, price at the tip, SL/target if the post has them) in data/tips.json
  - sends you the simple /plan for it
  - if our rules allow a buy setup (trend OK), watches it for 10 days: BUY ALERT if it crosses its breakout level
    with the 5-min signal (same as the scan's early alerts; the alert says it came from a tip)
/tips shows how each channel's tips did: return after 1/5/10/20 trading days, best and worst move, SL/target hit,
versus NIFTY over the same days.  Research only - the bot never places orders.
"""
import datetime as dt
import json
import os
import re
import statistics as st
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import stock_swing as S  # noqa: E402

INBOX = os.path.join(S.DATA, "tips_inbox.jsonl")
OFFSET = os.path.join(S.DATA, "tips_inbox.offset")
TIPS = os.path.join(S.DATA, "tips.json")
WATCH_DAYS = 14  # calendar days a tip stays on the live watch
STOP = set("""BUY SELL SL TGT TARGET TARGETS CMP NSE BSE NIFTY BANKNIFTY FINNIFTY SENSEX STOP LOSS ABOVE BELOW ADD HOLD
EXIT BOOK PROFIT ENTRY NEW STOCK STOCKS TODAY CALL PUT CE PE FUT FUTURE OPTION OPTIONS AND THE FOR WITH LONG SHORT TERM
SWING INTRADAY POSITIONAL BTST STBT RANGE ZONE NEAR AROUND UPDATE DONE HIT ACHIEVED TRADE TRADES RISK HIGH LOW PRICE
SUPPORT RESISTANCE BREAKOUT CHART DAILY WEEKLY MONTHLY VIEW JUST ONLY ALL NOT YES WAIT INR RS QTY LOT IPO GMP NEWS
RESULT RESULTS QUARTER EPS PAT FII DII MF ETF SIP USD""".split())


def add_inbox(text, source, link="", manual=False):
    os.makedirs(S.DATA, exist_ok=True)
    with open(INBOX, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(dict(t=time.time(), source=source or "unknown", text=text, link=link, manual=manual),
                            ensure_ascii=False) + "\n")


def pending():
    try:
        off = int(open(OFFSET).read().strip() or 0)
    except (OSError, ValueError):
        off = 0
    try:
        return os.path.getsize(INBOX) > off
    except OSError:
        return False


def load():
    try:
        with open(TIPS, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return dict(tips=[], watch=[])


def save(T):
    tmp = TIPS + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(T, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, TIPS)


def universe(kite):
    """NSE equity symbols + company names (ETFs, SGBs, -BE/-SM series skipped)."""
    syms, names = {}, {}
    for x in kite.kc.instruments("NSE"):
        s, nm = x["tradingsymbol"], (x.get("name") or "").upper().strip()
        if x.get("instrument_type") != "EQ" or x.get("segment") != "NSE" or "-" in s or s.startswith("SGB"):
            continue
        if any(w in s or w in nm for w in ("ETF", "BEES")):
            continue
        syms[s] = int(x["instrument_token"])
        if len(nm) >= 5:
            names[re.sub(r"\b(LIMITED|LTD|LTD\.|INDIA)\b\.?", "", nm).strip()] = s
    return syms, names


def extract(text, syms, names):
    """Shares named in a post: exact NSE symbols written in CAPITALS (or #SYM / $SYM), plus full company names."""
    found = []
    for tok in re.findall(r"[#$]?[A-Za-z][A-Za-z0-9&]{1,19}", text):
        tag = tok[0] in "#$"
        t = tok.lstrip("#$")
        u = t.upper()
        if u in syms and u not in STOP and (tag or (t == u and len(u) >= 3)):
            found.append(u)
    up = " " + re.sub(r"[^A-Z0-9& ]", " ", text.upper()) + " "
    for nm, s in sorted(names.items(), key=lambda kv: -len(kv[0])):
        if len(nm) >= 5 and f" {nm} " in up:
            found.append(s)
    return list(dict.fromkeys(found))[:5]


def levels(text):
    """SL / target numbers written in the post (if any)."""
    num = r"[:\-@\s]*(?:RS\.?|INR|₹)?\s*(\d+(?:\.\d+)?)"
    u = text.upper()
    sl = re.search(r"\b(?:SL|STOP ?LOSS|STOPLOSS)" + num, u)
    tg = re.search(r"\b(?:TGT|TARGETS?|T1)" + num, u)
    return (float(sl.group(1)) if sl else None), (float(tg.group(1)) if tg else None)


def process(cfg, kite):
    """Read new inbox lines, record tips, send plans, add watch entries."""
    try:
        off = int(open(OFFSET).read().strip() or 0)
    except (OSError, ValueError):
        off = 0
    try:
        with open(INBOX, encoding="utf-8") as fh:
            fh.seek(off)
            lines = fh.readlines()
            new_off = fh.tell()
    except OSError:
        return
    if not lines:
        return
    syms, names = universe(kite)
    S.TOKENS.update(syms)
    T = load()
    today = dt.date.today()
    for ln in lines:
        try:
            msg = json.loads(ln)
        except ValueError:
            continue
        text, src = msg.get("text") or "", msg.get("source") or "unknown"
        found = extract(text, syms, names)
        if not found:
            if msg.get("manual"):
                S.tg_send(cfg, f"\U0001f4e8 Tip from {src}: no NSE share name found (write the NSE symbol in CAPITALS, e.g. RBLBANK).")
            continue
        sl, tgt = levels(text)
        try:
            q = kite.kc.ltp(["NSE:" + s for s in found])
        except Exception:
            q = {}
        watched = []
        for s in found:
            px = (q.get("NSE:" + s) or {}).get("last_price")
            tid = f"{int(msg.get('t', time.time()))}-{s}"
            if any(t["id"] == tid for t in T["tips"]):
                continue
            T["tips"].append(dict(id=tid, stock=s, source=src, time=dt.datetime.fromtimestamp(msg.get("t", time.time())).isoformat(timespec="minutes"),
                                  price=px, sl=sl if len(found) == 1 else None, target=tgt if len(found) == 1 else None,
                                  text=text[:300], link=msg.get("link", "")))
            w = watch_entry(kite, s, syms[s])
            if w:
                w.update(src="tip", tip_source=src, until=(today + dt.timedelta(days=WATCH_DAYS)).isoformat())
                T["watch"] = [x for x in T["watch"] if x["stock"] != s] + [w]
                watched.append(f"{s} (alert if it crosses ₹{w['pivot']:,.2f} with the 5-min signal, stop ₹{w['stop']:,.2f})")
        save(T)
        head = (f"\U0001f4e8 TIP from {src}: {', '.join(found)}" + (f" | post SL {sl:g}" if sl else "") + (f" | post target {tgt:g}" if tgt else "")
                + "\n" + ("\U0001f440 Watching for 14 days: " + "; ".join(watched) if watched else
                          "\U0001f6ab Not on the buy watch: our rules don't allow a buy setup now (see below). The tip's result is tracked - /tips"))
        try:
            body = S.plan_cmd(cfg, kite, found)
        except Exception as e:
            body = f"plan failed: {e}"
        S.tg_send(cfg, head + "\n\n" + body)
        if cfg.get("whatsapp_alerts"):
            try:
                import notify
                notify.whatsapp(cfg, head)
            except Exception:
                pass
    with open(OFFSET, "w") as fh:
        fh.write(str(new_off))


def watch_entry(kite, s, tok):
    """Same fields as the scan's EARLY WATCH entries - only if our trend rule allows a buy setup."""
    B = S.daily(kite, s, tok, dt.date.today() - dt.timedelta(days=500))
    if B and B[-1]["d"] == dt.date.today().isoformat():
        B = B[:-1]
    if len(B) < 300:
        return None
    F = S.features(B)
    i, f = len(B) - 1, F["f"]
    if not F["D"][i]:
        return None
    k = next((k for k in range(i, i - S.RETEST_DAYS, -1) if F["E"][k]), None)
    if k is not None and B[i]["c"] >= max(b["h"] for b in B[k - 20:k]) * 0.98:
        pivot = max(b["h"] for b in B[k - 20:k])  # broke out in the last 5 days: alert on a move back above that level
    else:
        pivot = max(b["h"] for b in B[i - 19:i + 1])
    stop = max(min(b["l"] for b in B[i - 9:i + 1]), pivot * 0.92)
    return dict(stock=s, pivot=round(pivot, 2), stop=round(stop, 2), v50=f["v50"][i], close=B[i]["c"],
                rsi=round(f["rsi"][i] or 0, 1), w=bool(F["W"][i]), m=bool(F["M"][i]), token=tok)


def watch_list(today):
    """Active tip watch entries (used by stock_swing.early_check)."""
    T = load()
    return [w for w in T.get("watch", []) if w.get("until", "") >= today.isoformat() and not w.get("alerted")]


def mark_alerted(stock):
    T = load()
    for w in T.get("watch", []):
        if w["stock"] == stock:
            w["alerted"] = dt.date.today().isoformat()
    save(T)


def report(cfg, kite):
    T = load()
    tips = T.get("tips", [])
    if not tips:
        return "No tips recorded yet. Forward a channel post to the bot, or set up the channel reader (channel_reader.py)."
    if not S.TOKENS:
        S.TOKENS.update({x["tradingsymbol"]: x["instrument_token"] for x in kite.kc.instruments("NSE")})
    start = min(dt.date.fromisoformat(t["time"][:10]) for t in tips) - dt.timedelta(days=10)
    NB = S.daily(kite, "NIFTY_50_INDEX", S.NIFTY_TOKEN, start)
    nidx = {b["d"]: k for k, b in enumerate(NB)}
    rows, by = [], {}
    for t in tips:
        tok = S.TOKENS.get(t["stock"])
        if not tok:
            continue
        try:
            B = S.daily(kite, t["stock"], int(tok), start)
        except Exception:
            continue
        d0 = t["time"][:10]
        k = next((j for j, b in enumerate(B) if b["d"] >= d0), None)
        if k is None:
            continue
        p0 = t.get("price") or B[k]["c"]
        after = B[k + 1:] if B[k]["d"] == d0 and t["time"][11:16] >= "15:30" else B[k:]  # after-hours tip: next session
        r = lambda n: 100 * (after[n - 1]["c"] / p0 - 1) if len(after) >= n else None
        hi = max((b["h"] for b in after[:20]), default=p0)
        lo = min((b["l"] for b in after[:20]), default=p0)
        first = None
        if t.get("sl") or t.get("target"):
            for b in after[:40]:
                if t.get("sl") and b["l"] <= t["sl"]:
                    first = "SL hit"
                    break
                if t.get("target") and b["h"] >= t["target"]:
                    first = "target hit"
                    break
        n0 = nidx.get(B[k]["d"])
        nr = (lambda n: 100 * (NB[n0 + n]["c"] / NB[n0]["c"] - 1) if n0 is not None and n0 + n < len(NB) else None)
        row = dict(t=t, r1=r(1), r5=r(5), r10=r(10), r20=r(20), hi=100 * (hi / p0 - 1), lo=100 * (lo / p0 - 1),
                   first=first, n10=nr(10), now=100 * (B[-1]["c"] / p0 - 1))
        rows.append(row)
        by.setdefault(t["source"], []).append(row)
    avg = lambda v: (f"{st.mean(v):+.1f}%" if v else "-")
    out = [f"\U0001f4e8 TIP TRACKER: {len(rows)} tips from {len(by)} source(s)  (price at the tip -> later closes)"]
    for src, R in sorted(by.items(), key=lambda kv: -len(kv[1])):
        g = lambda key: [x[key] for x in R if x[key] is not None]
        good = sum(1 for x in R if x["hi"] >= 5 and not x["lo"] <= -5) if R else 0
        out += ["", f"\U0001f4e3 {src}: {len(R)} tips",
                f"   avg after 1 day {avg(g('r1'))} | 5 days {avg(g('r5'))} | 10 days {avg(g('r10'))} | 20 days {avg(g('r20'))}",
                f"   NIFTY over the same 10 days {avg(g('n10'))} | win after 10 days "
                + (f"{100 * sum(v > 0 for v in g('r10')) / len(g('r10')):.0f}%" if g("r10") else "-")
                + f" | reached +5% without first falling 5%: {good}/{len(R)}"]
        hits = [x["first"] for x in R if x["first"]]
        if hits:
            out.append(f"   posts with SL/target: target hit first {hits.count('target hit')}, SL hit first {hits.count('SL hit')}")
    out += ["", "Latest tips:"]
    for x in sorted(rows, key=lambda x: x["t"]["time"], reverse=True)[:15]:
        t = x["t"]
        out.append(f"{t['time'][:16].replace('T', ' ')} {t['stock']} @ {t.get('price') or 0:,.2f} ({t['source'][:20]}): now {x['now']:+.1f}%, "
                   f"best {x['hi']:+.1f}%, worst {x['lo']:+.1f}%" + (f", {x['first']}" if x["first"] else ""))
    out.append("\nResearch only - the bot never places orders.")
    return "\n".join(out)


def main():
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    mode = sys.argv[1] if len(sys.argv) > 1 else "process"
    cfg = S.load_cfg()
    S.set_trend(cfg)
    kite = S.Kite(cfg)
    if not kite.logged_in():
        S.tg_send(cfg, "Tips: Kite not logged in - send /login (the tip is kept and checked after login).")
        return
    if mode == "report":
        text = report(cfg, kite)
        S.tg_send(cfg, text)
        print(text)
    else:
        process(cfg, kite)


if __name__ == "__main__":
    main()
