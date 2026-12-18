#!/usr/bin/env python3
"""Send NSE block deals (and optionally bulk deals) to Telegram once a day.

Reads NSE's public end-of-day files (no login):
  https://nsearchives.nseindia.com/content/equities/block.csv
  https://nsearchives.nseindia.com/content/equities/bulk.csv
and posts a summary to a Telegram chat through your own bot.

Setup (once):
  1. In Telegram, message @BotFather -> /newbot -> copy the bot token.
  2. Send any message to your new bot, then open
     https://api.telegram.org/bot<TOKEN>/getUpdates in a browser and copy "chat":{"id": ...}.
  3. Set them as environment variables (never paste them into a chat or commit them):
       TELEGRAM_BOT_TOKEN=123456:ABC...   TELEGRAM_CHAT_ID=123456789
  4. Test:   python3 nse_block_deals_telegram.py --dry-run
     Send:   python3 nse_block_deals_telegram.py
  5. Schedule it on weekdays after NSE posts the files (about 6-7 PM IST), e.g. cron:
       45 18 * * 1-5  TELEGRAM_BOT_TOKEN=... TELEGRAM_CHAT_ID=... /usr/bin/python3 /path/nse_block_deals_telegram.py
     or Windows Task Scheduler with the same command.

Options: --kind block|bulk|all (default block), --min-cr N (skip deals below N crore),
         --offline FILE (read a saved CSV instead of NSE), --dry-run (print, don't send),
         --state FILE (remembers which day was sent, so a day is never sent twice).
Standard library only, Python 3.8+. Public data, published after the close: not early, not inside information.
"""
import argparse, csv, io, json, os, sys, time, urllib.parse, urllib.request

URLS = {"block": "https://nsearchives.nseindia.com/content/equities/block.csv",
        "bulk": "https://nsearchives.nseindia.com/content/equities/bulk.csv"}
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36"


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/csv,*/*", "Referer": "https://www.nseindia.com/"})
    for attempt in (1, 2):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except Exception as exc:
            if attempt == 2:
                raise SystemExit(f"Could not download {url}: {exc}")
            time.sleep(3)


def parse(text, kind):
    rows = []
    for raw in csv.DictReader(io.StringIO(text.lstrip("﻿"))):
        r = {(k or "").strip(): (v or "").strip() for k, v in raw.items()}
        if not r.get("Symbol"):
            continue
        try:
            qty = int(float(r.get("Quantity Traded", "0").replace(",", "")))
            px = float(r.get("Trade Price / Wght. Avg. Price", "0").replace(",", ""))
        except ValueError:
            continue
        rows.append(dict(kind=kind, date=r.get("Date", ""), symbol=r["Symbol"], name=r.get("Security Name", ""),
                         client=r.get("Client Name", ""), side=r.get("Buy/Sell", "").upper(), qty=qty, price=px,
                         cr=qty * px / 1e7))
    return rows


def fmt_qty(n):
    s = str(n)
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:]); head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts) + "," + tail          # Indian grouping: 1,44,04,126


def build_messages(rows, kinds):
    if not rows:
        return [f"NSE {'/'.join(kinds)} deals: none reported in today's file."]
    day = rows[0]["date"]
    rows.sort(key=lambda r: (-r["cr"], r["symbol"], r["side"]))
    lines = [f"📊 NSE {' + '.join(k.title() for k in kinds)} deals — {day}",
             f"{len(rows)} entries, total ₹{sum(r['cr'] for r in rows):,.1f} Cr (buy and sell legs both counted)", ""]
    by_sym = {}
    for r in rows:
        by_sym.setdefault((r["kind"], r["symbol"]), []).append(r)
    for (kind, sym), rs in sorted(by_sym.items(), key=lambda kv: -max(x["cr"] for x in kv[1])):
        both = {x["client"] for x in rs if x["side"] == "BUY"} & {x["client"] for x in rs if x["side"] == "SELL"}
        lines.append(f"• {sym} ({rs[0]['name']}) [{kind}]")
        for x in rs:
            tag = "  ⚠ bought and sold same day (trading, not a position)" if x["client"] in both else ""
            lines.append(f"   {'🟢 BUY ' if x['side'] == 'BUY' else '🔴 SELL'} {x['client']}: {fmt_qty(x['qty'])} sh @ ₹{x['price']:,.2f} = ₹{x['cr']:,.2f} Cr{tag}")
    lines += ["", "Public NSE data published after the close — not a buy/sell recommendation."]
    msgs, cur = [], ""
    for ln in lines:                                  # Telegram limit: 4096 characters per message
        if len(cur) + len(ln) + 1 > 3900:
            msgs.append(cur); cur = ""
        cur += ln + "\n"
    msgs.append(cur)
    return msgs


def send(token, chat, text):
    data = urllib.parse.urlencode({"chat_id": chat, "text": text, "disable_web_page_preview": "true"}).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendMessage", data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        ok = json.loads(r.read().decode()).get("ok")
    if not ok:
        raise SystemExit("Telegram did not accept the message (check the token and chat id).")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--kind", choices=["block", "bulk", "all"], default="block")
    ap.add_argument("--min-cr", type=float, default=0.0)
    ap.add_argument("--offline", help="saved block.csv / bulk.csv to read instead of NSE")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--state", default=os.path.expanduser("~/.nse_deals_telegram_state.json"))
    a = ap.parse_args()
    kinds = ["block", "bulk"] if a.kind == "all" else [a.kind]
    rows = []
    for k in kinds:
        text = open(a.offline, encoding="utf-8").read() if a.offline else fetch(URLS[k])
        rows += [r for r in parse(text, k) if r["cr"] >= a.min_cr]
    day = rows[0]["date"] if rows else time.strftime("%d-%b-%Y").upper()
    state = {}
    if os.path.exists(a.state):
        try: state = json.load(open(a.state))
        except Exception: state = {}
    key = f"{a.kind}:{day}"
    msgs = build_messages(rows, kinds)
    if a.dry_run:
        print("\n---\n".join(msgs)); return
    if state.get("last_sent") == key:
        print(f"Already sent {key}; nothing to do."); return
    token, chat = os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        raise SystemExit("Set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID first (see the top of this file).")
    for m in msgs:
        send(token, chat, m); time.sleep(1)
    state["last_sent"] = key
    json.dump(state, open(a.state, "w"))
    print(f"Sent {len(msgs)} message(s) for {key}.")


if __name__ == "__main__":
    main()
