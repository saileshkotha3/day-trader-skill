#!/usr/bin/env python3
"""TradeBot: runs on YOUR computer. Telegram is the remote control.

  python bot.py

Telegram commands (only from chat ids listed in config.json):
  /login            Kite sign-in link (tap, log in with Zerodha, done)
  /token <url>      paste the redirected URL if the automatic callback can't reach this PC
  /signal           call, put or no trade right now (active strategy)
  /today            today's day type (NIFTY rule + stock breadth); buttons to override
  /callday /putday /notrade   your decision on a MIXED day
  /status           login, today's paper trades, open position
  /backtest A B     backtest dates A..B (YYYY-MM-DD), sends the Excel
  /pause /resume    stop / restart live paper trading (buttons Stop / Start)
  /levels           today's support/resistance levels (+ open position) (button Levels)
  /config           show all settings
  /hours            pick trading hours with buttons (button Hours)
  /set name value   change a setting, e.g. /set max_lots 5  (saved, active at once)
  send a .csv       your virtual-trade statement -> daily review scorecard
  /swing            stock swing scan now: NIFTY 500 watchlist, breakouts, swing paper positions
  /swingtest        stock swing backtest (8 years, layer by layer), sends the Excel (~5 min)
  /entrytest        options-style entry vs current early-alert entry on 4 years of breakout days (5-min data; 20-40 min first time)
  /swingpaper       swing paper trades: open positions with live P&L and stops, closed-trade stats | /swingpaper off / on
  /plan RBLBANK ITC simple answer: buy / wait / don't buy, why, buy price, stop-loss, when to sell (live price)
  /plan RBLBANK full  the full scorecard (points, timeframes, levels)
  /plan RBLBANK 04-12-2026  status as it was at that day's close + what happened next
  /whatsapptest     send a test WhatsApp message (setup: top of notify.py)
  /m17              M17 paper book (NIFTY options, live): minute-17 rule, improved version, 10 lots; /m17 on | off | reset
  /m17test [days]   NIFTY 30-min minute-17 options backtest: current (+5%/-3%) vs improved (trailing stop, move >= 10 pts); no trade before 10:15, on expiry day or when VIX is 16-18; default 365 days
  /chart            chart picture like your Kite chart (candles, Bollinger, EMA 9/21, volume, MACD, ADX, RSI, Stochastics) for NIFTY, BANKNIFTY or any NSE share, one or many timeframes side by side in ONE picture: /chart = NIFTY 1m+5m+15m+30m (2x2 grid) with the good text (best CE/PE, flow) and Buy buttons under it, /chart RELIANCE 1m 5m 15m, /chart BANKNIFTY 15m (1m 3m 5m 10m 15m 30m 1h 1d 1w 1M = month, up to 4; /chart RELIANCE monthly); tap the buttons under a chart to switch. The auto good alerts come as the 1m+5m+15m+30m 2x2 picture with the last 15 candles each (/set greeks_chart_candles 10; /set greeks_chart_tf 1m = only 1m; /set greeks_chart false = text only). /set rangebar_alert true = add a RANGE BARS block in plain words to the good text (off by default). /chart ranges = Kite's 1m 5m 15m 30m RANGE-BAR charts in one picture (/chart range1, range, range15, range30 = one). The SK Live Charts group (/view) shows TWO live pictures: normal candles with range-bar boxes + CPR, and the Kite range-bar charts (/set live_view_range_every 30, 0 = off) (/set rangebar_pts 77 = the size your Kite range chart uses, 0 = auto; /set rangebar_chart false = no range boxes in the SK Live picture)
  /trade            PAPER Buy CE / Buy PE / Sell buttons (NIFTY ATM, nearest weekly; the auto Greeks alerts at min 1,2,3 also carry Buy buttons for their best CE / PE), filled at the live price, P&L updated live every 5 s; /trade lots 10 (default 10) | target 1000 | stop 1000 | refresh 5 | history | reset (all out at 15:20)
  /favtrade         your 5-min flow rule, PAPER: 10:30-13:00 when VIX is 13-15, at min 3 of every 5 min, last 5 min > 80% up -> best CE, > 80% down -> best PE, 10 lots, exit +Rs 1000 / -Rs 4000 net or end of the entry minute; /favtrade on | off | reset | lots | target | stop | thr
  good              (just type it) one line: 'NIFTY 22 Dec | CE 25700 | PE 25750'; 'good ce' / 'good pe' for one side
  /greeks           live NIFTY option Greeks (next-week expiry): best CE and best PE to buy now - delta, gamma, theta, vega, IV, spread, cost per lot
  /greeks auto      'good' line at minutes 1, 2 and 3 of every 5 min (09:31, 09:32, 09:33, 09:36 ...) 09:30-15:40 (F&O closes 15:45), with premium + 10-lot amount; /greeks auto on | off | at 1,2,3 | 15; /set greeks_amount off = strikes only
  /ce  /pe          best CE (or PE) in detail + ITM3..OTM2 strike list with Greeks (details; type 'good' for the short line)
  /t88              T88 paper book: forward test of your 88% trades (4-rule signal + 09:20-12:00 + no same-day expiry), live prices, exits A +3/-6 3 min, B +5/-6 5 min, C = 30-second candle entry; /t88 on | off | reset | c on | c off
  /itm              ITM-2 vs ATM side by side on the Put/Call-day paper trades: win rate, avg pts and Rs, capital, return; /itm on | off | reset | steps 2 | scale 1.2
  /ipotest          test 'IPO base breakout' on all NSE listings of the last ~5 years (15-30 min)
  (forward a channel post)  the bot finds the shares in it, sends the plan, watches them 10 days, tracks the tip
  /tip <text>       same as forwarding a post
  /tips             how the tips did, per channel (after 1/2/10/20/25/30/40 days vs NIFTY)
  /tipchannels      status of the automatic channel reader (setup: top of channel_reader.py)
  /tipchannel add @name   add a channel for the auto-reader (also: remove @name, list)
  /tipchannel backfill 60  load the last 60 days of the channels' posts, so /tips can judge them at once
  /update           download the latest code from GitHub and restart (keeps config.json and data)
  /spikes          shares moving in the last 3 minutes on 2x+ volume (up and down), checked every minute
  /quick            QUICK paper book (Rs 50k): 1-3 min burst + room for 2% -> from +1% trail 1%, else sold next day 15:25 (no stop); /quick on | off | why SYMBOL
  /pressure         PRESSURE paper book (Rs 50k): 1-min buying pressure, 5-min wait, 2% trailing stop; /pressure on | off
  /movers           intraday: strongest shares now + BUY above / stop / +1% +2% targets
  /movers auto on 15   repeat every 15 min (5-30) with only NEW names; /movers auto off
  /movertest        test the intraday movers rule on ~90 days of 5-min data; /movertest cnc = bought as CNC, held days; /movertest wait = wait 15 min, then +1-2%; /movertest volume = volume surge; /movertest minute = 1-min buying pressure + trailing stop; /movertest stoch = Rs 100-150 shares, 1-min RSI>50 + %K/%D cross
  /stochrsi         StochRSI < 20 dips in leading shares (above rising 200d, 3M > 15%) for a 1-2 week hold | /stochrsi test
  /blockstudy       all block-deal buyers: avg holding days, profit, grouped FII / DII / promoter (CSVs in data\\block_csv or NSE)
  /blockstudy nse 20  download up to 20 years of block deals from NSE (all = 20) | /blockstudy both 10 = CSVs + NSE
  /blockfiles       list the block-deal CSV files (send an NSE CSV to the bot to add one; /blockfiles clear)
  /sectors          sector status: today / 1 week / 1 month / 3 months, vs NIFTY, strong or weak (/sectors today | 1w | 3m) + top moving shares in each sector
  /bigmove          today's candidates for a +20-30% move in 3-4 months (leader stocks, ranked)
  /bigtest          test which conditions came before +20-30% moves (NIFTY 500, 7 years; 10-20 min)
  /modules          pinned MODULES message: Block deals, News, VCP, Breakouts, Early watch, Long-term with unread
                    counts (like WhatsApp); tap one to read. Only breakouts ring (setting push_modules)
  /brief            MORNING BRIEF now (sent by itself weekdays 08:30): market news, block deals, EARLY WATCH + news, your stocks' news
  /news             BIG NEWS check now (by itself every 30 min in market hours): new clearly good/bad headlines for your stocks
  /blockdeals       latest session's NSE block deals (sent every weekday morning at sw_deals_time, 08:30 = yesterday's)
  /blockweek        block deals of the last 7 days, net buy/sell per stock (sent Monday mornings)
  /dealstudy ALL    every big investor block buy (>= sw_deal_min_cr) - largest sample for the strategy test
  /dealstudy NAME   10 years of NSE block BUY deals by a client (default SOCIETE GENERALE): returns over the
                    next 3 months, best gain and when, +10%/-10% rule; sends the Excel (5-15 min)
  (the swing scan also runs by itself after the close: settings sw_auto_scan, sw_scan_time)
  EARLY BREAKOUT alerts during market hours for the evening watchlist (settings sw_early_alerts, sw_early_every)
  with a news check per stock (Google News + NSE filings; settings sw_news, sw_news_veto)
  and NSE block deals (last block deal noted per stock); big investor buys get the full indicator panel (settings sw_deals, sw_deal_min_cr)
  /lt               LONG-TERM VISION report now: your long-term list + NIFTY 500 long-term screen (3-6 min)
  /lt add ITC RBLBANK   /lt remove ITC   /lt list      manage your long-term list
  /lttest           long-term backtest: zones + 6 portfolio rules vs NIFTY and an all-stocks yardstick, sends the Excel
  (sent every week on lt_day at lt_time, default Friday 16:30; on other weekdays an alert only when a stock on
   your list enters the BUY ZONE or falls below its 200-day avg - settings lt_weekly, lt_alerts)
Paper trading only: this program never places an order.
"""
import csv
import io
import json
import re
import os
import subprocess
import sys
import threading
import time
import traceback
import datetime as dt
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlparse, parse_qs

import pandas as pd
import requests

try:
    from zoneinfo import ZoneInfo
    IST = ZoneInfo("Asia/Kolkata")
except Exception:  # pragma: no cover
    IST = None

import strategy as S
import stock_swing
import long_term
import notify
import pressure
import m17paper
import itm_compare
import t88paper
import frevpaper
import viewers
import nightlock
import greeks
import favtrade
import manual
import live as livechart
import webchart
import inbox
import dip
import chart
import quick
import regime
from backtest import backtest, load_cfg, summarize
from kite_io import Kite, NIFTY_TOKEN

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
os.makedirs(DATA, exist_ok=True)
TRADES_CSV = os.path.join(DATA, "paper_trades.csv")


def now():
    t = dt.datetime.now(IST) if IST else dt.datetime.now()
    return t.replace(tzinfo=None)


# ---------------- Telegram ----------------
class Telegram:
    def __init__(self, token, chat_ids):
        self.base = f"https://api.telegram.org/bot{token}"
        self.file_base = f"https://api.telegram.org/file/bot{token}"
        self.chats = [int(c) for c in chat_ids if int(c)]
        self.offset = 0

    # Main buttons: pages on the left, fast paper trade on the right. Chart / Live / View / Trade / Levels / Backtest still work
    # as /chart /live /view /trade /levels /backtest (Menu button), they are just off the keyboard.
    # Right-hand layout: small icon row on top (🔑 login · 📅 today · ⚙️ settings · 🔄 update · 🔁 failed-breakout paper),
    # then the favourites: name on the LEFT, icon on the RIGHT - both buttons of a row do the same thing.
    KEYBOARD = {"keyboard": [["\U0001f511", "\U0001f4c5", "\u2699\ufe0f", "\U0001f504", "\U0001f501", "\U0001f4d2"],
                             ["Web chart", "\U0001f4ca"],
                             ["Modules", "\U0001f4cb"],
                             ["Buy CE", "\U0001f7e2"],
                             ["Buy PE", "\U0001f534"],
                             ["Sell all", "\U0001f4b0"]],
                "resize_keyboard": True, "is_persistent": True}
    COMMANDS = [  # Telegram's blue Menu button (max 100); order = most used first
        ("login", "Kite sign-in link (every morning)"), ("trade", "PAPER Buy CE / Buy PE / Sell buttons with live P&L"), ("web", "REAL-TIME NIFTY chart (works away from home)"), ("weblog", "Web chart link problem? Shows the reason"), ("modules", "Your modules with unread counts (pinned)"), ("brief", "Morning brief now: market news, block deals, EARLY WATCH, your stocks' news"), ("news", "Check big news on your stocks now"), ("buyce", "FAST paper buy ATM CE, live P&L every sec"), ("buype", "FAST paper buy ATM PE, live P&L every sec"), ("sell", "FAST paper sell all open"), ("chart", "NIFTY 1m 5m 15m 30m chart (or /chart RELIANCE 5m 1d)"), ("kc", "Kite-style chart of any share, all periods: /kc RELIANCE"), ("frev", "Failed-breakout paper trades: results (/frev on|off)"), ("day", "My day: chart with all my paper trades"), ("viewers", "People you share lists with (private)"), ("applink", "App link (for an OPEN button in the chat list)"), ("phoneapp", "Install the app on your phone (own icon)"), ("nightlock", "Night lock 23:00-06:00, unlock with your guardian's OTP"), ("live", "LIVE NIFTY chart every 5 sec + paper Buy/Sell under it"), ("view", "View-only live chart group: /view on | off"), ("dip", "Dip-reversal CE signal: paper log and record"), ("help", "All commands with details"), ("status", "Kite login + today's paper trades"),
        ("plan", "Buy / wait / don't buy: /plan RBLBANK (add a date or 'full')"), ("swing", "Stock swing scan now"),
        ("swingpaper", "Swing paper books (trail, run, big move)"), ("bigmove", "Big-move candidates (3-4 month holds)"),
        ("sectors", "Sector status: today / 1W / 1M / 3M"), ("movers", "Intraday movers now + levels"),
        ("spikes", "Shares moving in the last 3 minutes"), ("quick", "QUICK paper book: on / off / why SYMBOL"),
        ("pressure", "PRESSURE paper book: on / off / why SYMBOL"), ("tips", "Channel tips results"),
        ("tip", "Add a tip: /tip from Channel: SYMBOL"), ("tipchannels", "Channel reader status"),
        ("tipchannel", "Channels: add NAME / remove / backfill 60"), ("lt", "Long-term list: /lt add ITC"),
        ("blockdeals", "Latest NSE block deals"), ("blockweek", "Block deals of the last 7 days"),
        ("dealstudy", "After a client's block deals: /dealstudy NAME"),
        ("blockstudy", "Block-deal buyers study (add: nse 20 = download 20 yrs)"),
        ("stochrsi", "StochRSI<20 dip in leaders, 1-2 week ideas (test = backtest)"),
        ("blockfiles", "Block-deal CSV files loaded (send CSVs to add)"),
        ("today", "Options: PUT or CALL day today"), ("signal", "Options: call, put or no trade now"),
        ("levels", "Options: today's key levels"), ("callday", "Options: choose CALL day"), ("putday", "Options: choose PUT day"),
        ("notrade", "Options: no trade today"), ("m17", "Options: M17 paper book"), ("t88", "Options: T88 forward test (your 88% trades)"), ("greeks", "Options: best CE/PE by Greeks now"), ("favtrade", "Options: favtrade paper book (5-min flow > 80%)"), ("ce", "Options: best CE + Greeks"), ("pe", "Options: best PE + Greeks"), ("itm", "Options: ITM vs ATM paper comparison"),
        ("pause", "Pause live paper trading"), ("resume", "Resume live paper trading"), ("hours", "Pick trading hours"),
        ("config", "Settings"), ("set", "Change a setting: /set name value"), ("update", "Update the bot from GitHub"),
        ("whatsapptest", "Send a test WhatsApp"), ("token", "Finish login: /token <page address>"),
        ("swingtest", "TEST: stock swing (8 years)"), ("entrytest", "TEST: 5-min entry styles"), ("bigtest", "TEST: what precedes +20-30% moves"),
        ("movertest", "TEST: movers (add cnc / wait / volume / minute / stoch)"), ("ipotest", "TEST: IPO base breakouts"),
        ("lttest", "TEST: long-term vision (8 years)"), ("m17test", "TEST: NIFTY minute-17 options"),
        ("backtest", "TEST: options /backtest 2026-11-24 2026-11-27")]

    def keyboard_for(self, chat):
        """Main keyboard. With the https (Tailscale) link, Web chart and Modules open the page straight away inside
        Telegram (no message first). Private chats only; otherwise / without https they stay normal buttons."""
        try:
            lk = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "web_link.txt")).read().strip()
        except OSError:
            lk = ""
        if not lk.startswith("https://") or int(chat or 0) <= 0:
            return self.KEYBOARD
        mp = lk.replace("/?k=", "/m?k=")
        ap = lk.replace("/?k=", "/app?k=")   # 📊 opens the one app (live chart first in market hours, dashboard otherwise)
        if getattr(self, "_menu", {}).get(chat) != ap:   # Telegram's menu button (next to the message box) opens the app too
            try:
                requests.post(self.base + "/setChatMenuButton", timeout=10, data={"chat_id": chat, "menu_button": json.dumps(
                    {"type": "web_app", "text": "App", "web_app": {"url": ap}})})
                self.__dict__.setdefault("_menu", {})[chat] = ap
            except requests.RequestException:
                pass
        pages = {"\U0001f4d2": lk.replace("/?k=", "/d?k="), "\U0001f4ca Web chart": ap, "Web chart": ap, "\U0001f4ca": ap, "\U0001f4cb Modules": mp, "Modules": mp, "\U0001f4cb": mp}
        rows = [[{"text": b, "web_app": {"url": pages[b]}} if b in pages else b for b in row] for row in self.KEYBOARD["keyboard"]]
        return dict(self.KEYBOARD, keyboard=rows)

    def send(self, text, chat=None, keyboard=False, inline=None):
        for c in ([chat] if chat else self.chats):
            data = {"chat_id": c, "text": text[:4000], "disable_web_page_preview": True}
            if keyboard:
                data["reply_markup"] = json.dumps(self.keyboard_for(c))
            if inline:
                data["reply_markup"] = json.dumps({"inline_keyboard": inline})
            try:
                requests.post(self.base + "/sendMessage", timeout=15, data=data)
            except requests.RequestException as e:
                print("telegram send failed:", e)

    def send_get_id(self, text, chat, inline=None):
        """Send to one chat and return the message id (used by panels that are edited live)."""
        data = {"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True}
        if inline:
            data["reply_markup"] = json.dumps({"inline_keyboard": inline})
        try:
            return requests.post(self.base + "/sendMessage", timeout=15, data=data).json().get("result", {}).get("message_id")
        except (requests.RequestException, ValueError) as e:
            print("telegram send failed:", e)
            return None

    def send_photo(self, path, caption="", chat=None, inline=None):
        """Send a picture (chart) with a caption and optional inline buttons; returns True if Telegram took it."""
        ok = False
        for c in ([chat] if chat else self.chats):
            data = {"chat_id": c, "caption": caption[:1024]}
            if inline:
                data["reply_markup"] = json.dumps({"inline_keyboard": inline})
            try:
                with open(path, "rb") as f:
                    r = requests.post(self.base + "/sendPhoto", data=data, files={"photo": f}, timeout=60)
                ok = ok or r.ok
            except (requests.RequestException, OSError) as e:
                print("telegram photo failed:", e)
        return ok

    def send_photo_get_id(self, path, caption, chat, inline=None):
        """Send a picture to one chat and return its message id (the live chart edits it in place)."""
        data = {"chat_id": chat, "caption": caption[:1024]}
        if inline:
            data["reply_markup"] = json.dumps({"inline_keyboard": inline})
        try:
            with open(path, "rb") as f:
                r = requests.post(self.base + "/sendPhoto", data=data, files={"photo": f}, timeout=60)
            j = r.json()
            self.last_error = None if j.get("ok") else j
            if not j.get("ok"):
                print("telegram photo refused:", j)
            return j.get("result", {}).get("message_id")
        except (requests.RequestException, OSError, ValueError) as e:
            print("telegram photo failed:", e)
            return None

    def edit_photo(self, chat, msg_id, path, caption, inline=None):
        """Swap the picture + caption + buttons of a sent photo (live chart). Returns Telegram's JSON reply."""
        data = {"chat_id": chat, "message_id": msg_id,
                "media": json.dumps({"type": "photo", "media": "attach://pic", "caption": caption[:1024]})}
        if inline:
            data["reply_markup"] = json.dumps({"inline_keyboard": inline})
        try:
            with open(path, "rb") as f:
                return requests.post(self.base + "/editMessageMedia", data=data, files={"pic": f}, timeout=60).json()
        except (requests.RequestException, OSError, ValueError) as e:
            print("telegram photo edit failed:", e)
            return {}

    def edit_caption(self, chat, msg_id, caption, inline=None):
        data = {"chat_id": chat, "message_id": msg_id, "caption": caption[:1024]}
        if inline:
            data["reply_markup"] = json.dumps({"inline_keyboard": inline})
        try:
            return requests.post(self.base + "/editMessageCaption", timeout=15, data=data).json()
        except (requests.RequestException, ValueError) as e:
            print("telegram caption edit failed:", e)
            return {}

    def username(self):
        """The bot's @username (for a link back to the bot's chat), cached."""
        if not getattr(self, "_user", None):
            try:
                self._user = requests.get(self.base + "/getMe", timeout=15).json().get("result", {}).get("username")
            except (requests.RequestException, ValueError):
                self._user = None
        return self._user

    def invite_link(self, chat):
        """Invite link of a group (works when the bot is an admin there). Returns (link, Telegram's reply)."""
        try:
            j = requests.post(self.base + "/exportChatInviteLink", timeout=15, data={"chat_id": chat}).json()
            return (j.get("result") if j.get("ok") else None), j
        except (requests.RequestException, ValueError) as e:
            return None, {"description": str(e)}

    def edit(self, chat, msg_id, text, inline=None):
        data = {"chat_id": chat, "message_id": msg_id, "text": text[:4000], "disable_web_page_preview": True}
        if inline:
            data["reply_markup"] = json.dumps({"inline_keyboard": inline})
        try:
            requests.post(self.base + "/editMessageText", timeout=15, data=data)
        except requests.RequestException as e:
            print("telegram edit failed:", e)

    def setup_menu(self):
        """Replace the bot's old command menu (blue Menu button) with TradeBot's commands."""
        try:
            requests.post(self.base + "/setMyCommands", timeout=15,
                          data={"commands": json.dumps([{"command": c, "description": d} for c, d in self.COMMANDS])})
            requests.post(self.base + "/setChatMenuButton", timeout=15,
                          data={"menu_button": json.dumps({"type": "commands"})})
        except requests.RequestException as e:
            print("menu setup failed:", e)

    def answer_callback_quiet(self, cq_id):
        try:
            requests.post(self.base + "/answerCallbackQuery", timeout=15, data={"callback_query_id": cq_id})
        except requests.RequestException:
            pass

    def answer_callback(self, cq_id, text):
        try:
            requests.post(self.base + "/answerCallbackQuery", timeout=15,
                          data={"callback_query_id": cq_id, "text": text, "show_alert": True})
        except requests.RequestException:
            pass

    def send_file(self, path, caption="", chat=None):
        for c in ([chat] if chat else self.chats):
            with open(path, "rb") as f:
                requests.post(self.base + "/sendDocument", data={"chat_id": c, "caption": caption},
                              files={"document": f}, timeout=60)

    def updates(self, timeout=2):
        try:
            r = requests.get(self.base + "/getUpdates", timeout=timeout + 10,
                             params={"offset": self.offset, "timeout": timeout}).json()
        except (requests.RequestException, ValueError):
            return []
        out = []
        for u in r.get("result", []):
            self.offset = u["update_id"] + 1
            cq = u.get("callback_query")
            if cq and str(cq.get("data", "")).startswith("tb:"):  # TradeBot's own buttons
                out.append({"_cb": cq, "chat": (cq.get("message") or {}).get("chat", {})})
                continue
            if cq:  # inline buttons left on old messages by a previous app
                self.answer_callback(u["callback_query"]["id"],
                                     "That button belongs to the old app. Use the buttons at the bottom of the chat.")
                continue
            m = u.get("message") or {}
            out.append(m)
        return out

    def download(self, file_id, dest):
        info = requests.get(self.base + "/getFile", params={"file_id": file_id}, timeout=15).json()
        data = requests.get(self.file_base + "/" + info["result"]["file_path"], timeout=60).content
        with open(dest, "wb") as f:
            f.write(data)
        return dest


# ---------------- Kite login callback (works over Tailscale or on the same PC) ----------------
def start_callback_server(port, on_token):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            q = parse_qs(urlparse(self.path).query)
            tok = (q.get("request_token") or [None])[0]
            msg = "TradeBot: no request_token in this URL."
            if tok:
                msg = on_token(tok)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(msg.encode())

        def log_message(self, *a):
            pass

    srv = HTTPServer(("0.0.0.0", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


# ---------------- live paper engine ----------------
class Live:
    def __init__(self, cfg, kite, tg):
        self.cfg, self.kite, self.tg = cfg, kite, tg
        self.paused = False
        self.reset_day(now().date())

    def reset_day(self, day):
        self.day = day
        self.pos = None
        self.trades = []
        self.day_net = 0.0
        self.last_dir = None
        self.armed = {"CE": False, "PE": False}
        self.opt = None          # dict(symbol, token, prev_high, minute)
        self.last_eval = None
        self.login_nagged = False

    def nifty(self):
        n = now()
        return self.kite.candles(NIFTY_TOKEN, n - dt.timedelta(days=6), n)

    def evaluate(self):
        n = now().replace(second=0, microsecond=0)
        df = self.nifty()
        df = df[df.index < n]
        return S.evaluate(df, pd.Timestamp(n), self.cfg)

    def tick(self):
        cfg, n = self.cfg, now()
        if n.date() != self.day:
            self.reset_day(n.date())
        if n.weekday() >= 5:
            return
        t = n.time()
        if dt.time(8, 45) <= t < dt.time(9, 15) and not self.login_nagged:
            self.login_nagged = True
            if not self.kite.logged_in():
                self.tg.send("Good morning. Kite is not logged in for today. Send /login and tap the link before 09:15.")
        first, last, flat = S.hhmm(cfg["first_entry"]), S.hhmm(cfg["last_entry"]), S.hhmm(cfg["flat_by"])
        flat_end = (dt.datetime.combine(self.day, flat) + dt.timedelta(minutes=1)).time()
        if not (first <= t <= flat_end) or self.paused:
            return
        # 5-min boundary: refresh signal (5 s after the bar closes)
        mark = n.replace(second=0, microsecond=0)
        if mark.minute % 5 == 0 and n.second >= 5 and self.last_eval != mark and t < dt.time(flat.hour, flat.minute):
            self.last_eval = mark
            ev = self.evaluate()
            d = ev.get("dir")
            if d and self.last_dir != d:
                self.armed[d] = True
            if d != self.last_dir and cfg.get("send_signal_alerts", True):
                self.alert_signal(ev, d)
            self.last_dir = d
            if self.pos and cfg["runner"] and self.pos.half_done and d != self.pos.side:
                self.close(self.ltp(self.pos.symbol), "signal off (runner)")
            if d and not self.pos and self.armed[d] and self.can_trade():
                o = self.kite.option(S.atm_strike(ev["spot"]), d, self.day)
                self.opt = dict(o, side=d, prev_high=None, minute=None) if o else None
            elif not d:
                self.opt = None
        # open position: manage on every poll
        if self.pos:
            px = self.ltp(self.pos.symbol)
            if px:
                self.pos.on_tick(n, px)
                if not self.pos.closed and t >= flat:
                    self.close(px, "time (flat by)")
                elif self.pos.closed:
                    self.finish()
            return
        # waiting for entry: option must break its previous completed 1-min high
        if self.opt and self.armed.get(self.opt["side"]) and t < last and self.can_trade():
            minute = n.replace(second=0, microsecond=0)
            if self.opt["minute"] != minute:
                c = self.kite.candles(self.opt["token"], minute - dt.timedelta(minutes=5), minute)
                c = c[c.index < minute]
                self.opt["prev_high"] = float(c.high.iloc[-1]) if len(c) else None
                self.opt["minute"] = minute
            px = self.ltp(self.opt["symbol"])
            if px and cfg.get("entry_mode", "breakout") == "pullback":
                if self.opt.get("ref") is None:
                    self.opt["ref"] = px
                if not self.opt.get("dipped"):
                    if px <= self.opt["ref"] - cfg.get("pullback_pts", 3):
                        self.opt["dipped"] = True
                        self.tg.send(f"{self.opt['symbol']} pulled back to {px:.2f}. Waiting for it to break the previous 1-min high.")
                    return
            if px and self.opt["prev_high"] and px > self.opt["prev_high"]:
                entry = px + cfg["slippage"]
                lots = S.cap_lots_by_premium(S.lots_for(cfg), entry, cfg)
                self.pos = S.Position(self.opt["side"], self.opt["symbol"], entry, lots * cfg["lot_size"], n, cfg)
                self.armed[self.opt["side"]] = False
                self.tg.send(f"PAPER BUY {lots} lots ({lots * cfg['lot_size']}) {self.opt['symbol']} @ {entry:.2f}\n"
                             f"Stop {self.pos.stop:.2f} | breakeven at {entry + cfg['be_trigger_pts']:.2f} | "
                             f"target {entry + cfg['target_pts']:.2f}" + (" (half), runner to signal-off" if cfg["runner"] else ""))

    def can_trade(self):
        return len(self.trades) < self.cfg["max_trades_per_day"] and \
            self.day_net > -self.cfg["capital"] * self.cfg["daily_loss_pct"] / 100

    def ltp(self, sym):
        try:
            return float(self.kite.ltp([sym])[sym])
        except Exception:
            return None

    def close(self, px, why):
        if self.pos and px:
            self.pos.force_exit(now(), px, why)
            self.finish()

    def finish(self):
        g, ch, net = self.pos.pnl()
        self.day_net += net
        row = {"date": self.day.isoformat(), "symbol": self.pos.symbol, "side": self.pos.side,
               "entry_time": self.pos.t_in.strftime("%H:%M:%S"), "entry": round(self.pos.entry, 2),
               "qty": self.pos.qty, "exits": "; ".join(f"{t:%H:%M:%S} {w} @{p:.2f} x{q}" for t, p, q, w in self.pos.exits),
               "gross": round(g), "charges": round(ch), "net": round(net)}
        self.trades.append(row)
        new = not os.path.exists(TRADES_CSV)
        with open(TRADES_CSV, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(row))
            if new:
                w.writeheader()
            w.writerow(row)
        self.tg.send(f"PAPER EXIT {row['symbol']}: {row['exits']}\nNet {net:+,.0f} (charges {ch:,.0f}) | day {self.day_net:+,.0f}")
        if self.day_net <= -self.cfg["capital"] * self.cfg["daily_loss_pct"] / 100:
            self.tg.send("Daily loss limit reached. No more paper trades today.")
        self.pos = None

    def alert_signal(self, ev, d):
        if d:
            self.tg.send(f"{ev['bar'][11:16]} SIGNAL {d} ON | trend {ev[d]['align']}/6, StochRSI {ev[d]['stoch_dir']:.0f}, "
                         f"ADX {ev['adx5']:.0f} | NIFTY {ev['spot']:.0f}, ATM {S.atm_strike(ev['spot'])}\n"
                         f"Enter on break of the option's previous 1-min high. Stop -{self.cfg['stop_pts']}, "
                         f"target +{self.cfg['target_pts']}, {S.lots_for(self.cfg)} lots.")
        else:
            self.tg.send(f"{ev.get('bar', '')[11:16]} signal OFF - no new entries.")

    def status(self):
        lines = [f"Paper trades today: {len(self.trades)}, net {self.day_net:+,.0f}"]
        for r in self.trades:
            lines.append(f" {r['entry_time'][:5]} {r['symbol']} @{r['entry']} -> {r['net']:+}")
        if self.pos:
            lines.append(f"OPEN {self.pos.symbol} {self.pos.open_qty} @ {self.pos.entry:.2f}, stop {self.pos.stop:.2f}")
        lines.append("Paused" if self.paused else "Running")
        return "\n".join(lines)


# ---------------- commands ----------------
def handle(m, cfg, kite, tg, live):
    chat = (m.get("chat") or {}).get("id")
    if chat not in tg.chats:
        txt = m.get("text", "") or ""
        if txt.startswith("/start v_"):   # one-time invite link from 🔒 private sharing
            who = (m.get("from") or {})
            name = (who.get("first_name", "") + " " + who.get("last_name", "")).strip() or who.get("username", "")
            if viewers.join(chat, txt.split("v_", 1)[1].strip(), name):
                tg.send("\U0001f512 Done. You will receive the lists the owner shares with you here.\n"
                        "Type any share name (e.g. RBLBANK or RBL bank) to get its chart with support/resistance and fake/failed marks.", chat)
                for c in tg.chats:
                    if int(c) > 0:
                        tg.send(f"\U0001f512 {name or chat} joined your viewers. Share with \U0001f4e4 under a module message.", c)
            else:
                tg.send("This invite link is used or expired. Ask for a new one.", chat)
            return
        if txt.startswith("/start g_"):   # 🌙 guardian (wife) joins the night lock
            who = (m.get("from") or {})
            name = (who.get("first_name", "") + " " + who.get("last_name", "")).strip() or who.get("username", "")
            if nightlock.join(chat, txt.split("g_", 1)[1].strip(), name):
                tg.send("\U0001f319 You are now the night-lock guardian. When TradeBot is locked at night, the unlock OTP comes "
                        "to you here. Only you can switch the lock off: /nightlock off  (and /nightlock on).", chat)
                for c in tg.chats:
                    if int(c) > 0:
                        tg.send(f"\U0001f319 {name or chat} joined as your night-lock guardian.\n" + nightlock.status(), c)
            else:
                tg.send("This guardian link is used or expired. Ask for a new one.", chat)
            return
        if nightlock.is_guardian(chat):   # guardian: only on / off / status
            t = txt.strip().lower()
            if t in ("/nightlock off", "/nightlock on"):
                S = nightlock.load()
                S["on"] = t.endswith("on")
                nightlock.save(S)
                tg.send("\U0001f319 Night lock " + ("ON" if S["on"] else "OFF") + ".", chat)
                for c in tg.chats:
                    if int(c) > 0:
                        tg.send("\U0001f319 Your guardian switched the night lock " + ("ON." if S["on"] else "OFF."), c)
            else:
                tg.send(nightlock.status() + "\nYou can send: /nightlock off  or  /nightlock on", chat)
            return
        if viewers.is_viewer(chat):   # viewers: type a share name -> its chart picture (S/R, fake/failed), nothing else
            if txt.startswith("/start") or not txt.strip():
                tg.send("\U0001f512 You get the lists the owner shares with you.\nType a share name for its chart, e.g. RBLBANK or RBL bank.", chat)
            else:
                viewers.chart_request(cfg, kite, chat, txt)
            return
        if txt.startswith("/start"):
            if str(chat).startswith("-"):   # a group: offer it as the view-only live chart group
                tg.send(f"This group's chat id is {chat}.\nTo show the live 4-chart view here, send this in your main TradeBot chat:\n"
                        f"/set live_view_chat {chat}", chat)
            else:
                tg.send(f"Not authorised. Your chat id is {chat}. Put it in config.json -> telegram_chat_ids.", chat)
        return
    if nightlock.is_locked():   # 🌙 night lock: only Request unlock / the 6-digit OTP work
        txt = (m.get("text") or "").strip()
        cbd = (m.get("_cb") or {}).get("data", "")
        if m.get("_cb"):
            tg.answer_callback_quiet(m["_cb"]["id"])
        if cbd == "tb:nl:req" or txt.lower() in ("/unlock", "unlock"):
            tg.send(nightlock.request(cfg), chat)
        elif txt.isdigit() and len(txt) == 6:
            ok, msg = nightlock.check(cfg, txt)
            tg.send(msg, chat, keyboard=ok)
        else:
            tg.send(nightlock.locked_text(), chat, inline=nightlock.locked_buttons())
        return
    if m.get("_cb"):
        cq = m["_cb"]
        data = cq["data"][3:]
        tg.answer_callback_quiet(cq["id"])
        if data == "nl:add":
            tg.send("\U0001f319 Send this ONE-TIME link to your wife (WhatsApp). She opens it on HER phone and taps Start. "
                    "Valid 24 h:\n" + nightlock.invite(cfg), chat)
            return
        if data == "nl:on":
            S = nightlock.load()
            S["on"] = True
            nightlock.save(S)
            tg.send(nightlock.status(), chat)
            return
        if data.startswith("ch:"):   # timeframe buttons under a chart: tb:ch:<symbol>:<tf>
            _, sym, tf = data.split(":", 2)
            send_charts(cfg, kite, tg, chat, [sym, tf])
        elif data.startswith("lv:"):   # buttons under the live chart: tb:lv:buy:CE / sell:3 / stop / again
            act = data.split(":")[1:]
            if act[0] == "go":   # Buy under a good message / alert: paper buy + Live chart opens
                LIVE.buy_now(cfg, kite, tg, chat, act[1], now())
            else:
                LIVE.on_button(cfg, kite, tg, chat, (cq.get("message") or {}).get("message_id"), act, now())
        elif data.startswith("ps:"):   # Sell button under the instant paper-buy confirmation
            LIVE.quick_sell(cfg, kite, tg, chat, data.split(":")[1], now())
        elif data.startswith("man:"):
            act = data.split(":")[1:]
            msg = cq.get("message") or {}
            here = msg.get("message_id") if "text" in msg else None   # tapped on the panel itself -> update it in place
            if not kite.logged_in():
                tg.send("Kite is not logged in - send /login first.", chat)
            elif act[0] == "buy":
                MAN.show(cfg, kite, tg, chat, now(), MAN.buy(cfg, kite, act[1], now()), msg_id=here)
            elif act[0] == "sym":   # Buy button under a Greeks ("good") alert: that exact contract
                MAN.show(cfg, kite, tg, chat, now(), MAN.buy(cfg, kite, act[1][-2:], now(), symbol=act[1]))
            elif act[0] == "sell":
                MAN.show(cfg, kite, tg, chat, now(), MAN.sell(kite, None if act[1] == "all" else int(act[1]), now()), msg_id=here)
            else:
                MAN.show(cfg, kite, tg, chat, now(), msg_id=here)
        elif data.startswith("pc:"):   # "Open on my PC": open the page in the PC's browser
            pg = data.split(":", 1)[1]
            if pg == "chart" or not getattr(webchart.WEB, "local", None):
                webchart.WEB.start(cfg, kite, MAN, tg)
            err = webchart.open_on_pc(pg)
            tg.send(err or ("\U0001f5a5 Opened on your PC's screen" + (" (Modules page)." if pg == "modules" else f" ({pg[2:]} chart)." if pg.startswith("s/") else " (live chart).")), chat)
        elif data.startswith("mod:"):   # pinned MODULES message: show this module's new messages
            mod = data.split(":", 1)[1]
            for t in inbox.read(cfg, mod):
                tg.send(t, chat, inline=[[{"text": "\U0001f4e4 Share privately", "callback_data": f"tb:shrpick:{mod}"}]]
                        if "nothing yet" not in t else None)
        elif data.startswith("shrpick:"):   # 🔒 pick who gets this module's latest list
            tg.send("\U0001f512 Send to whom? (forward-protected, only that person)", chat, inline=viewers.picker(data.split(":", 1)[1]))
        elif data.startswith("shr:"):
            _, mod, to = data.split(":", 2)
            text = inbox.latest(mod)
            sent = viewers.send(cfg, text, to, kite if kite.logged_in() else None) if text else []
            n = min(len(viewers.share_syms(text)), viewers.MAX_CHARTS) if kite.logged_in() else 0
            tg.send((f"\U0001f512 Sent to {', '.join(sent)}." + (f" {n} chart pictures follow (fake/failed marked)." if n else ""))
                    if sent else "Nothing sent (no viewer or no list yet).", chat)
        elif data == "vw:add":
            tg.send("\u2795 Send this ONE-TIME link to the person (WhatsApp/SMS). They open it and tap Start. Valid 24 h, works once:\n"
                    + viewers.invite(cfg), chat)
        elif data.startswith("vw:del:"):
            v = viewers.remove(data.split(":", 2)[2])
            tg.send(f"\u2716 Removed {v['name']}." if v else "Already removed.", chat)
        elif data.startswith("day:"):
            if hasattr(live, "set_choice"):
                tg.send(live.set_choice(data.split(":", 1)[1]) + "\n" + live.day_text(), chat)
            else:
                tg.send("Day choice is used by the Put/Call-day strategy only.", chat)
        elif data.startswith("hours:"):
            tg.send(set_hours(cfg, data.split(":", 1)[1]), chat, inline=settings_menu(cfg))
        elif data == "back":
            tg.send("Settings - tap one to change it:", chat, inline=settings_menu(cfg))
        elif data.startswith("menu:"):
            label, key, choices = MENU[int(data.split(":")[1])]
            if choices is None:
                tg.send(f"Entries start {cfg['first_entry']}. Tap the LAST ENTRY time (positions close 15 min later):",
                        chat, inline=hours_buttons(cfg))
            else:
                b = [{"text": t + (" \u2705" if cfg.get(key, regime.DEFAULTS.get(key)) == v else ""), "callback_data": f"tb:val:{data.split(':')[1]}:{j}"}
                     for j, (v, t) in enumerate(choices)]
                tg.send(f"{label} - now {fmt_val(key, cfg.get(key, regime.DEFAULTS.get(key)))}. Choose:", chat,
                        inline=grid(b) + [[{"text": "\u2b05 Back", "callback_data": "tb:back"}]])
        elif data.startswith("val:"):
            _, i, j = data.split(":")
            label, key, choices = MENU[int(i)]
            v = choices[int(j)][0]
            tg.send(set_config(cfg, [key, json.dumps(v) if isinstance(v, bool) else str(v)]), chat, inline=settings_menu(cfg))
        elif data.startswith("bt:"):
            a, b = trading_days_back(int(data.split(":")[1]))
            handle({"chat": m["chat"], "text": f"/backtest {a} {b}"}, cfg, kite, tg, live)
        return
    text = (m.get("text") or "").strip()
    if m.get("document"):
        doc = m["document"]
        fname = os.path.basename(doc.get("file_name") or "file.csv").replace("..", "_")
        if fname.lower().endswith(".csv"):  # NSE block / bulk deal export? -> data/block_csv (used by /blockstudy)
            tmp = os.path.join(DATA, "incoming_" + fname)
            os.makedirs(DATA, exist_ok=True)
            tg.download(doc["file_id"], tmp)
            try:
                with open(tmp, encoding="utf-8-sig", errors="replace") as fh:
                    head = fh.readline().upper()
                    body = fh.readlines()
            except OSError:
                head, body = "", []
            if "CLIENT NAME" in head and "BUY" in head and "SYMBOL" in head:
                bdir = os.path.join(DATA, "block_csv")
                os.makedirs(bdir, exist_ok=True)
                os.replace(tmp, os.path.join(bdir, fname))
                dates = [ln.split(",")[0].strip().strip('"') for ln in body if ln.strip()]
                nfiles = len([f for f in os.listdir(bdir) if f.lower().endswith(".csv")])
                tg.send(f"\U0001f4e5 Saved {fname} to data\\block_csv: {len(dates)} deals"
                        + (f" ({dates[0]} .. {dates[-1]})" if dates else "") + f". Files there now: {nfiles}"
                        + (" (bulk-deal file: it is studied together with the block deals)" if "BULK" in fname.upper() else "")
                        + ". Duplicates across files are removed automatically. Send /blockstudy when all files are in.", chat)
                return
            dest = os.path.join(DATA, "statements", fname)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            os.replace(tmp, dest)
            files = sorted(os.path.join(os.path.dirname(dest), f) for f in os.listdir(os.path.dirname(dest)) if f.endswith(".csv"))
            out = subprocess.run([sys.executable, os.path.join(HERE, "review.py")] + files, capture_output=True, text=True)
            tg.send("Statement saved.\n" + (out.stdout or out.stderr)[-3900:], chat)
            return
        dest = os.path.join(DATA, "statements", doc.get("file_name", "statement.csv"))
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        tg.download(doc["file_id"], dest)
        files = sorted(os.path.join(os.path.dirname(dest), f) for f in os.listdir(os.path.dirname(dest)) if f.endswith(".csv"))
        out = subprocess.run([sys.executable, os.path.join(HERE, "review.py")] + files, capture_output=True, text=True)
        tg.send("Statement saved.\n" + (out.stdout or out.stderr)[-3900:], chat)
        return
    fwd = m.get("forward_origin") or {}
    fsrc = ((fwd.get("chat") or {}).get("title") or (fwd.get("sender_user") or {}).get("first_name") or fwd.get("sender_user_name")
            or (m.get("forward_from_chat") or {}).get("title") or (m.get("forward_from") or {}).get("first_name"))
    if (fwd or m.get("forward_from_chat") or m.get("forward_from") or m.get("forward_sender_name")) and not text.startswith("/"):
        body = text or (m.get("caption") or "")
        if body.strip():
            import tips
            tips.add_inbox(body, fsrc or m.get("forward_sender_name") or "forwarded", manual=True)
            tg.send("\U0001f4e8 Tip received" + (f" from {fsrc}" if fsrc else "") + " - checking the shares in it (under a minute"
                    + ("" if kite.logged_in() else "; send /login first - it is kept until then") + ").", chat)
        else:
            tg.send("That forwarded post has no text to read (an image only?). Forward the text, or send /tip followed by the text.", chat)
        return
    if "request_token=" in text and not text.lower().startswith("/token"):
        text = "/token " + text.split()[-1]  # pasted the login page address directly
    ICONS = {"\U0001f511": "/login", "\U0001f4c5": "/today", "\u2699": "/config", "\U0001f504": "/update", "\U0001f501": "/frev",
             "\U0001f4ca": "/web", "\U0001f4cb": "/modules", "\U0001f4d2": "/day"}
    if text.strip().replace("\ufe0f", "") in ICONS:   # icon-only keyboard buttons (left half)
        text = ICONS[text.strip().replace("\ufe0f", "")]
    word = "".join(ch for ch in text.lower() if ch.isalpha() or ch == " ").strip()
    if not text.startswith("/") and word in BUTTONS:  # keyboard buttons (and plain words) -> commands
        text = BUTTONS[word]
    cmd, *args = text.split() or [""]
    cmd = cmd.lower().split("@")[0]
    if cmd in ALIASES:
        cmd = ALIASES[cmd]
    if cmd in ("/start", "/help", "/menu"):
        tg.send(__doc__, chat, keyboard=True)
    elif cmd == "/hours":
        tg.send(f"Trading hours now: entries {cfg['first_entry']} to {cfg['last_entry']}, closed by {cfg['flat_by']}.\n"
                "Tap the LAST ENTRY time (positions close 15 min later). 12:00 = your morning rule.", chat, inline=hours_buttons(cfg))
    elif cmd == "/ok":
        tg.send("\U0001f44d", chat)
    elif cmd in ("/callday", "/putday", "/notrade") and hasattr(live, "set_choice"):
        tg.send(live.set_choice({"/callday": "CALL", "/putday": "PUT", "/notrade": "NONE"}[cmd]) + "\n" + live.day_text(), chat)
    elif cmd == "/today" and hasattr(live, "choice_buttons"):
        tg.send(live.day_text() + "\n(Change today's choice:)", chat, inline=live.choice_buttons())
    elif cmd == "/today":
        tg.send(live.day_text() if hasattr(live, "day_text") else "Today's day type is used by the Put/Call-day strategy. "
                "Switch: Settings -> Strategy -> Put/Call day.", chat)
    elif cmd == "/levels" and hasattr(live, "levels_text"):
        tg.send(live.levels_text(), chat)
    elif cmd == "/levels":
        if live.pos:
            p = live.pos
            tg.send(f"OPEN {p.symbol} {p.open_qty} qty\nEntry {p.entry:.2f} | stop {p.stop:.2f} | breakeven at "
                    f"{p.entry + cfg['be_trigger_pts']:.2f} | target {p.entry + cfg['target_pts']:.2f}"
                    + (" (half done, runner on)" if p.half_done else ""), chat)
        else:
            try:
                ev = live.evaluate()
                atm = S.atm_strike(ev["spot"])
                tg.send(f"No open position. NIFTY {ev['spot']:.0f}, ATM {atm}.\n"
                        f"Plan per trade: stop -{cfg['stop_pts']}, breakeven at +{cfg['be_trigger_pts']}, "
                        f"target +{cfg['target_pts']}" + (" (half), runner to signal-off" if cfg['runner'] else "")
                        + f", {S.lots_for(cfg)} lots. Entries {cfg['first_entry']}-{cfg['last_entry']}, flat by {cfg['flat_by']}.", chat)
            except Exception as e:
                tg.send(f"Could not read levels: {e}", chat)
    elif cmd == "/backtest" and len(args) < 2:
        tg.send("Backtest which days? (or type /backtest 2026-11-24 2026-11-27)", chat, inline=backtest_buttons())
    elif cmd == "/login":
        tg.send("Tap to sign in to Zerodha (Kite):\n" + kite.login_url() +
                "\nIf the page after login doesn't load, copy its address and send: /token <address>", chat)
    elif cmd == "/token" and args:
        a = args[0]
        tok = parse_qs(urlparse(a).query).get("request_token", [a])[0]
        tg.send(do_login(kite, tok), chat)
    elif cmd == "/signal" and hasattr(live, "signal_text"):
        tg.send(live.signal_text(), chat)
    elif cmd == "/signal":
        try:
            ev = live.evaluate()
            d = ev.get("dir")
            tg.send(f"{'CALL' if d == 'CE' else 'PUT' if d == 'PE' else 'NO TRADE'} | NIFTY {ev['spot']:.0f} | "
                    f"CE {ev['CE']['align']}/6 stoch {ev['CE']['stoch_dir']:.0f} | PE {ev['PE']['align']}/6 stoch {ev['PE']['stoch_dir']:.0f} | "
                    f"ADX {ev['adx5']:.0f} | Supertrend {ev['st']}", chat)
        except Exception as e:
            tg.send(f"Could not check: {e}. Logged in? Send /login.", chat)
    elif cmd == "/status":
        tg.send(("Kite: logged in" if kite.logged_in() else "Kite: NOT logged in (/login)") + "\n" + live.status(), chat)
    elif cmd == "/modules":
        inbox.dashboard(cfg, chat)
    elif cmd == "/brief":
        run_brief("morning")
        tg.send("Making the MORNING BRIEF (market news, block deals, EARLY WATCH, news on your stocks)... about 1 min", chat)
    elif cmd == "/news":
        run_brief("news")
        tg.send("Checking for new big news on your stocks (EARLY WATCH, swing trades, long-term picks)... "
                "only NEW clearly good/bad headlines are sent.", chat)
    elif cmd in ("/blockdeals", "/blockweek"):
        run_deals_report("today" if cmd == "/blockdeals" else "week")
        tg.send("Fetching NSE block deals" + (" for today" if cmd == "/blockdeals" else " for the last 7 days") + "... (under a minute)", chat)
    elif cmd == "/dealstudy":
        who = " ".join(args).strip() or "SOCIETE GENERALE"
        log = open(os.path.join(DATA, "deal_study.log"), "a", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        subprocess.Popen([sys.executable, os.path.join(HERE, "deal_study.py"), who], cwd=HERE, stdout=log, stderr=log,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
        tg.send(f"Deal study for '{who}' started (10 years of NSE block deals; 5-15 minutes). Results + Excel will arrive here.", chat)
    elif cmd in ("/swing", "/swingtest"):
        tg.send(run_swing("test" if cmd == "/swingtest" else "scan"), chat)
    elif cmd == "/entrytest":
        log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        subprocess.Popen([sys.executable, os.path.join(HERE, "entry_style.py"), "test"] + args[:1], cwd=HERE, stdout=log, stderr=log,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
        tg.send("Entry style test started: option-strategy entry vs the current early-alert entry on 4 years of breakout days "
                "(downloads 5-min bars; 20-40 minutes the first time). Results + Excel will arrive here.", chat)
    elif cmd == "/m17test":
        days = args[0] if args and args[0].isdigit() else "365"
        log = open(os.path.join(DATA, "m17.log"), "a", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        subprocess.Popen([sys.executable, os.path.join(HERE, "m17_backtest.py"), "bot", days], cwd=HERE, stdout=log, stderr=log,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
        tg.send(f"M17 backtest started: {days} days of NIFTY 1-min from Kite, first check 10:32 (no trade before 10:15), "
                "current +5%/-3% vs improved (trailing stop, move >= 10 pts), no expiry day, VIX 16-18 days skipped, plus a sweep "
                "(2-5 minutes). Results + trades CSV will arrive here.", chat)
    elif cmd == "/ipotest":
        log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        subprocess.Popen([sys.executable, os.path.join(HERE, "ipo_test.py")], cwd=HERE, stdout=log, stderr=log,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
        tg.send("IPO base breakout test started: every NSE listing of the last ~5 years, breakouts above the "
                "highest price since listing (15-30 minutes the first time). Results + Excel will arrive here.", chat)
    elif cmd == "/tip":
        body = text.split(None, 1)[1] if len(text.split(None, 1)) > 1 else ""
        if not body:
            tg.send("Usage: /tip <the post text>   or   /tip from DhanValue: KOVAI COFORGE ...   (or just FORWARD the post to me)", chat)
        else:
            import tips
            mm = re.match(r"(?is)^from\s+([^:\n]{2,40}):\s*(.*)$", body)
            src, body = (mm.group(1).strip(), mm.group(2)) if mm else ("manual /tip", body)
            tips.add_inbox(body, src, manual=True)
            tg.send("\U0001f4e8 Tip received - checking the shares in it (under a minute).", chat)
    elif cmd == "/tips":
        log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        subprocess.Popen([sys.executable, os.path.join(HERE, "tips.py"), "report"], cwd=HERE, stdout=log, stderr=log,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
        tg.send("Tip tracker report coming (under a minute).", chat)
    elif cmd == "/tipchannels":
        import tips
        T = tips.load()
        rd = TIP_READER.get("proc")
        state_txt = ("running" if rd and rd.poll() is None else "not running") if cfg.get("tip_reader") else "off (tip_reader false)"
        tg.send(f"Channel reader: {state_txt}\nChannels: {', '.join(map(str, cfg.get('tip_channels', []))) or 'none set'}\n"
                f"Login file: {'present' if os.path.exists(os.path.join(DATA, 'tg_user.session')) else 'missing (run: python channel_reader.py login)'}\n"
                f"Tips recorded: {len(T.get('tips', []))} | on live watch: {len(tips.watch_list(now().date()))}\n"
                "Forwarding posts to me always works too. Setup: top of channel_reader.py", chat)
    elif cmd == "/update":
        if os.name != "nt":
            tg.send("/update works on the Windows PC only (it uses self_update.bat).", chat)
        else:
            import shutil
            import tempfile
            tmp = os.path.join(tempfile.gettempdir(), "tradebot_self_update.bat")
            shutil.copy(os.path.join(HERE, "self_update.bat"), tmp)
            tg.send("\U0001f504 Updating from GitHub - the bot restarts in about a minute and tells you the new version. "
                    "(If nothing comes in 5 minutes: run update_from_github.bat on the PC.)", chat)
            tg.updates(timeout=0)  # confirm /update so the restarted bot does not run it again
            rd = TIP_READER.get("proc")
            if rd and rd.poll() is None:
                rd.terminate()
            flags = (getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
                     | getattr(subprocess, "CREATE_NO_WINDOW", 0))
            subprocess.Popen(["cmd", "/c", tmp, HERE, sys.executable], cwd=tempfile.gettempdir(), creationflags=flags, close_fds=True)
            os._exit(0)
    elif cmd == "/tipchannel":
        sub = (args[0].lower() if args else "list")
        name = " ".join(args[1:]).strip()
        if sub == "backfill":
            days = next((int(x) for x in args[1:2] if x.isdigit()), 60)
            msg = set_config(cfg, ["tip_backfill_days", str(min(365, max(1, days)))])
            rd = TIP_READER.get("proc")
            if rd and rd.poll() is None:
                rd.terminate()
            TIP_READER["t"] = 0
            tg.send(msg + f"\nThe channel reader restarts and loads the last {days} days of posts (once per channel). "
                    "In a few minutes you get 'Loaded past tips', then send /tips.", chat)
            return
        chans = [str(x) for x in cfg.get("tip_channels", [])]
        if sub in ("add", "remove") and not name:
            tg.send("Usage: /tipchannel add @channelname   |   /tipchannel remove @channelname   |   /tipchannel list", chat)
            return
        if sub == "add" and name not in chans:
            chans.append(name)
        elif sub == "remove":
            chans = [c for c in chans if c.lower() != name.lower()]
        if sub in ("add", "remove"):
            cfg["tip_channels"] = chans
            if sub == "add":
                cfg["tip_reader"] = True
            path = os.path.join(HERE, "config.json")
            with open(path) as f:
                disk = json.load(f)
            disk["tip_channels"], disk["tip_reader"] = chans, cfg.get("tip_reader", False)
            with open(path, "w") as f:
                json.dump(disk, f, indent=2)
            rd = TIP_READER.get("proc")
            if rd and rd.poll() is None:
                rd.terminate()
            TIP_READER["t"] = 0  # reader restarts with the new list within a minute
        ready = os.path.exists(os.path.join(DATA, "tg_user.session")) and cfg.get("tg_api_id") and cfg.get("tg_api_hash")
        tg.send("Tip channels: " + (", ".join(chans) or "none") + "\n"
                + ("Auto-reader: ready - it restarts with this list within a minute (check /tipchannels)." if ready else
                   "Auto-reader not set up yet (needs a one-time login on the PC - see the top of channel_reader.py). "
                   "Until then FORWARD the channel's posts to me."), chat)
    elif cmd == "/spikes":
        tg.send(quick.spikes(QUICK, cfg), chat)
    elif cmd == "/quick":
        sub = (args[0].lower() if args else "")
        msg = ""
        if sub in ("on", "off"):
            msg = set_config(cfg, ["qp_on", "true" if sub == "on" else "false"])
        elif sub == "mode" and args[1:2] and args[1].lower() in ("cnc", "intraday", "nextday"):
            msg = set_config(cfg, ["qp_mode", args[1].lower()])
        elif sub in ("target", "stop", "capital", "trail") and args[1:2]:
            msg = set_config(cfg, ["qp_" + sub, args[1]])
        elif sub == "trailstart" and args[1:2]:
            msg = set_config(cfg, ["qp_trail_start", args[1]])
        elif sub == "why" and args[1:2]:
            tg.send(quick.why_text(QUICK, args[1].upper().replace("NSE:", ""), cfg), chat)
            return
        elif sub == "reset":
            if os.path.exists(quick.BOOK):
                os.replace(quick.BOOK, quick.BOOK + f".{now():%Y%m%d%H%M}.bak")
            msg = "QUICK paper book reset (old one kept as a .bak file)."
        tg.send((msg + "\n\n" if msg else "") + quick.report(cfg), chat)
    elif cmd == "/m17":
        sub = (args[0].lower() if args else "")
        msg = ""
        keys = {"lots": "m17_lots", "stop": "m17_stop", "trail": "m17_trail", "trailstart": "m17_trail_start",
                "move": "m17_min_move", "vix": "m17_vix_skip", "first": "m17_first", "hold": "m17_hold"}
        if sub in ("on", "off"):
            msg = set_config(cfg, ["m17_on", "true" if sub == "on" else "false"])
        elif sub in keys and args[1:2]:
            msg = set_config(cfg, [keys[sub], args[1]])
        elif sub == "reset":
            if os.path.exists(m17paper.BOOK):
                os.replace(m17paper.BOOK, m17paper.BOOK + f".{now():%Y%m%d%H%M}.bak")
            msg = "M17 paper book reset (old one kept as a .bak file)."
        tg.send((msg + "\n\n" if msg else "") + m17paper.report(cfg), chat)
    elif cmd == "/dip":
        tg.send(dip.report(), chat)
    elif cmd == "/view":
        sub = (args[0].lower() if args else "")
        if sub in ("on", "start"):
            VIEW.off = False
        elif sub in ("off", "stop"):
            VIEW.off = True
        link, why, note = str(cfg.get("live_view_link") or "").strip() or VIEW.link, "", ""
        if not link and VIEW.chat(cfg):
            link, j = tg.invite_link(VIEW.chat(cfg))
            new = (j.get("parameters") or {}).get("migrate_to_chat_id")
            if new:   # Telegram upgraded the group (e.g. after adding an admin): new chat id
                set_config(cfg, ["live_view_chat", str(new)])
                note = f"\n(The group got a new id from Telegram: {new} - saved.)"
                link, j = tg.invite_link(str(new))
            why = "" if link else str(j.get("description", ""))
            VIEW.link = link
        btn = [[{"text": "\U0001f4fa Open SK Live Charts", "url": link}]] if link else None
        txt = VIEW.status(cfg) + note
        if VIEW.chat(cfg) and not link:
            txt += ("\n\nNo 'Open' button yet" + (f" - Telegram says: {why}" if why else "") +
                    "\nFix: in the group, make the bot an admin (Group info > Edit > Administrators > Add admin), "
                    "or send here: /set live_view_link <the group's invite link>")
        tg.send(txt, chat, inline=btn)
    elif cmd == "/web":
        send_web(cfg, kite, tg, chat)
    elif cmd == "/weblog":   # web chart link troubleshooting: version + cloudflared state + log tail, right here in Telegram
        out = []
        try:
            with open(os.path.join(DATA, "update_info.txt"), encoding="utf-8", errors="replace") as f:
                out.append("Version: " + f.read().strip()[:120])
        except OSError:
            out.append("Version: unknown (no data/update_info.txt)")
        exe = os.path.join(DATA, "cloudflared.exe" if os.name == "nt" else "cloudflared")
        out.append("cloudflared: " + (f"present ({os.path.getsize(exe) // 1048576} MB)" if os.path.exists(exe) else "MISSING (download failed or antivirus removed it)"))
        w = webchart.WEB
        out.append(f"Web chart started: {w.started} | link: {'yes' if w.link() else 'no'} | running: {bool(w.cf and w.cf.poll() is None)}")
        if w.err:
            out.append("Last error: " + w.err)
        if w.fail:
            out.append(w.fail)
        if w.diag:
            out.append("Checks: " + w.diag)
        if w.link():
            out.append("Link: " + w.link().split("?")[0])
        try:
            with open(os.path.join(DATA, "cloudflared.log"), encoding="utf-8", errors="replace") as f:
                lines = [x.rstrip() for x in f if x.strip()]
            out.append(f"\ncloudflared.log (last {min(25, len(lines))} of {len(lines)} lines):\n" + "\n".join(x[-160:] for x in lines[-25:]))
        except OSError:
            out.append("No data/cloudflared.log yet (needs the latest update).")
        tg.send("\n".join(out)[-3900:], chat)
    elif cmd == "/live":
        LIVE.start(cfg, kite, tg, chat, now())
    elif cmd in ("/kc", "/stock"):   # Kite-style interactive chart of any share (all timeframes + periods) on the Modules page
        sym = (args[0] if args else "").upper().replace("NSE:", "")
        if not sym:
            tg.send("Send the share name: /kc RELIANCE", chat)
        else:
            webchart.WEB.start(cfg, kite, MAN, tg)
            lk = inbox.page_link()
            rows = []
            if lk and int(chat) > 0:
                rows.append([{"text": f"\U0001f4c8 {sym} chart", "web_app": {"url": lk + "#s/" + sym}}])
            elif webchart.WEB.link():
                rows.append([{"text": f"\U0001f310 {sym} chart in browser", "url": webchart.WEB.link().replace("/?k=", "/m?k=") + "#s/" + sym}])
            rows.append([{"text": "\U0001f5a5 Open on my PC", "callback_data": "tb:pc:s/" + sym}])
            tg.send(f"\U0001f4c8 {sym} - Kite-style chart: 1m 3m 5m 15m 30m 1h 1D 1W 1M, periods 1D to Max, volume, buyers/sellers, S/R and breakout checks.", chat, inline=rows)
    elif cmd == "/chart":
        send_charts(cfg, kite, tg, chat, args)
    elif cmd == "/trade":
        sub = (args[0].lower() if args else "")
        keys = {"lots": "man_lots", "target": "man_target", "stop": "man_stop", "refresh": "man_refresh", "flat": "man_flat"}
        if sub in keys and args[1:2]:
            tg.send(set_config(cfg, [keys[sub], args[1]]), chat)
        elif sub == "history":
            tg.send(MAN.history(), chat)
            return
        elif sub == "reset":
            if os.path.exists(manual.BOOK):
                os.replace(manual.BOOK, manual.BOOK + f".{now():%Y%m%d%H%M}.bak")
            tg.send("Manual paper book reset (old one kept as a .bak file).", chat)
        if not kite.logged_in():
            tg.send("Kite is not logged in - send /login first, then /trade.", chat)
        else:
            MAN.show(cfg, kite, tg, chat, now())
    elif cmd == "/favtrade":
        sub = (args[0].lower() if args else "")
        msg = ""
        keys = {"lots": "fav_lots", "target": "fav_target", "stop": "fav_stop", "thr": "fav_thr", "window": "fav_window", "vix": "fav_vix", "hold": "fav_hold"}
        if sub in ("on", "off"):
            msg = set_config(cfg, ["fav_on", "true" if sub == "on" else "false"])
        elif sub in keys and args[1:2]:
            msg = set_config(cfg, [keys[sub], args[1]])
        elif sub == "reset":
            if os.path.exists(favtrade.BOOK):
                os.replace(favtrade.BOOK, favtrade.BOOK + f".{now():%Y%m%d%H%M}.bak")
            msg = "favtrade paper book reset (old one kept as a .bak file)."
        tg.send((msg + "\n\n" if msg else "") + favtrade.report(cfg), chat)
    elif cmd == "/good":
        side = {"ce": "CE", "call": "CE", "pe": "PE", "put": "PE"}.get((args[0].lower() if args else ""))
        if not kite.logged_in():
            tg.send("Kite is not logged in - send /login first.", chat)
        else:
            if not side and cfg.get("greeks_chart", True) and chart.ready() and send_charts(cfg, kite, tg, chat, []):
                return   # 'good' = NIFTY chart picture with the good text + Buy buttons under it
            try:
                tg.send(greeks.compact(kite, now(), cfg, side, manual=True), chat, inline=greeks.buy_buttons(cfg))
            except Exception as e:
                tg.send(f"Good options failed: {e}", chat)
    elif cmd in ("/greeks", "/ce", "/pe"):
        if cmd == "/greeks" and args[:1] and args[0].lower() == "auto":
            if args[1:2] and args[1].lower() in ("on", "off"):
                msg = set_config(cfg, ["greeks_auto", "true" if args[1].lower() == "on" else "false"])
            elif args[1:2] and args[1].isdigit():
                msg = set_config(cfg, ["greeks_every", args[1]]) + "\n" + set_config(cfg, ["greeks_at", "none"])
            elif args[1:2] and args[1].lower() == "at" and args[2:3]:
                msg = set_config(cfg, ["greeks_at", args[2]])
            else:
                msg = ""
            tg.send((msg + "\n" if msg else "") + f"Good-option alert: {'ON' if cfg.get('greeks_auto', True) else 'OFF'}, "
                    + (f"at minutes {cfg.get('greeks_at', '1,2,3')} of every 5 min"
                       if str(cfg.get('greeks_at', '1,2,3')).lower() not in ('', 'none', 'off') else f"every {cfg.get('greeks_every', 5)} min")
                    + f", {cfg.get('greeks_first', '09:30')}-{cfg.get('greeks_last', '15:40')}. "
                    "/greeks auto on | off | at 2,3 | 15 (= every 15 min)", chat)
            return
        side = {"/ce": "CE", "/pe": "PE"}.get(cmd) or {"ce": "CE", "call": "CE", "pe": "PE", "put": "PE"}.get((args[0].lower() if args else ""))
        if not kite.logged_in():
            tg.send("Kite is not logged in - send /login first, then /greeks again.", chat)
        else:
            try:
                tg.send(greeks.build_text(kite, now(), cfg, side), chat)
            except Exception as e:
                tg.send(f"Greeks failed: {e}", chat)
    elif cmd in ("/day", "/mytrades"):   # 📒 one day's chart with your paper trades
        webchart.WEB.start(cfg, kite, MAN, tg)
        lk = webchart.WEB.link() or getattr(webchart.WEB, "local", None) or ""
        if not lk:
            tg.send("Web chart is not running yet - tap \U0001f4ca Web chart first.", chat)
        else:
            lk = lk.replace("/?k=", "/d?k=")
            row = [{"text": "\U0001f310 Open in browser", "url": lk}]
            if lk.startswith("https://"):
                row.insert(0, {"text": "\U0001f4d2 My day", "web_app": {"url": lk}})
            tg.send("\U0001f4d2 My day: NIFTY chart with your paper trades and the day's P&L.", chat, inline=[row])
    elif cmd == "/applink":   # the app's fixed link, for BotFather -> Configure Mini App (an OPEN button in the chat list)
        webchart.WEB.start(cfg, kite, MAN, tg)
        lk = webchart.WEB.link() or ""
        if not lk.startswith("https://"):
            tg.send("The app needs the Tailscale https link first (tap \U0001f4ca Web chart once, then /applink again).", chat)
        else:
            tg.send("\U0001f3e0 Your app link (stays the same every day; opens only on your own Tailscale devices):\n\n"
                    + lk.replace("/?k=", "/app?k=") + "\n\nTo get an OPEN button next to this bot in your chat list:\n"
                    "BotFather -> /mybots -> this bot -> Bot Settings -> Configure Mini App -> Enable Mini App -> paste the link.", chat)
    elif cmd in ("/phoneapp", "/install"):   # 📲 install the app on the phone (PWA via Chrome)
        webchart.WEB.start(cfg, kite, MAN, tg)
        lk = webchart.WEB.link() or ""
        if not lk.startswith("https://"):
            tg.send("The phone app needs the Tailscale https link (Tailscale on the PC). Tap \U0001f4ca Web chart once, then /phoneapp again.", chat)
        else:
            tg.send("\U0001f4f2 Install the 369Krishna phone app (own icon, full screen):\n\n1. Long-press this link -> Copy:\n"
                    + lk.replace("/?k=", "/app?k=") + "\n\n2. Open Chrome on the phone, paste it, open it (Tailscale must be ON).\n"
                    "3. Tap the blue \U0001f4f2 Install card on Home - or Chrome menu \u22ee -> Install app / Add to Home screen.\n"
                    "4. The 369Krishna icon appears on your home screen.\n\nDon't share this link: it opens your account (only on your own Tailscale devices anyway).", chat)
    elif cmd == "/apppin":   # forgot the app PIN: /apppin off (removes PIN and fingerprint lock; set again in the app)
        if args[:1] == ["off"]:
            for fn in ("app_pin.json", "app_bio.json"):
                try:
                    os.remove(os.path.join(HERE, "data", fn))
                except OSError:
                    pass
            tg.send("\U0001f513 App PIN and fingerprint lock removed. Set them again in the app: \u2699\ufe0f Settings.", chat)
        else:
            tg.send("App lock is set in the app (\u2699\ufe0f Settings). Forgot the PIN? Send: /apppin off", chat)
    elif cmd == "/nightlock":   # 🌙 owner: status, add guardian, times, switch ON (only the guardian can switch OFF)
        S = nightlock.load()
        if args[:1] == ["times"] and len(args) >= 3:
            try:
                nightlock._t(args[1]), nightlock._t(args[2])
                S["start"], S["end"] = args[1], args[2]
                nightlock.save(S)
            except ValueError:
                tg.send("Use: /nightlock times 23:00 06:00", chat)
        elif args[:1] == ["on"]:
            S["on"] = True
            nightlock.save(S)
        elif args[:1] == ["off"]:
            if S["guardians"]:
                tg.send("\U0001f319 Only your guardian can switch the night lock off (from her phone: /nightlock off).", chat)
                return
            S["on"] = False
            nightlock.save(S)
        tg.send(nightlock.status(), chat, inline=nightlock.buttons())
    elif cmd == "/viewers":   # 🔒 people you share lists with
        txt, rows = viewers.manage()
        tg.send(txt, chat, inline=rows)
    elif cmd == "/frev":   # 🔁 failed-breakout reversal paper book: results / on / off
        if args and args[0].lower() in ("on", "off"):
            tg.send(set_config(cfg, ["frev_on", "true" if args[0].lower() == "on" else "false"]), chat)
        tg.send(frevpaper.report(cfg), chat)
    elif cmd == "/t88":
        sub = (args[0].lower() if args else "")
        msg = ""
        keys = {"lots": "t88_lots", "target": "t88_target", "stop": "t88_stop", "hold": "t88_hold",
                "target2": "t88_target2", "hold2": "t88_hold2", "align": "t88_align", "move": "t88_move"}
        if sub in ("on", "off"):
            msg = set_config(cfg, ["t88_on", "true" if sub == "on" else "false"])
        elif sub == "c" and args[1:2] and args[1].lower() in ("on", "off"):
            msg = set_config(cfg, ["t88_c", "true" if args[1].lower() == "on" else "false"])
        elif sub in keys and args[1:2]:
            msg = set_config(cfg, [keys[sub], args[1]])
        elif sub == "reset":
            if os.path.exists(t88paper.BOOK):
                os.replace(t88paper.BOOK, t88paper.BOOK + f".{now():%Y%m%d%H%M}.bak")
            msg = "T88 paper book reset (old one kept as a .bak file)."
        tg.send((msg + "\n\n" if msg else "") + t88paper.report(cfg), chat)
    elif cmd == "/itm":
        sub = (args[0].lower() if args else "")
        msg = ""
        if sub in ("on", "off"):
            msg = set_config(cfg, ["itm_compare", "true" if sub == "on" else "false"])
        elif sub in ("steps", "scale") and args[1:2]:
            msg = set_config(cfg, ["itm_" + sub, args[1]])
        elif sub == "reset":
            if os.path.exists(itm_compare.CSV):
                os.replace(itm_compare.CSV, itm_compare.CSV + f".{now():%Y%m%d%H%M}.bak")
            msg = "ITM compare log reset (old one kept as a .bak file)."
        tg.send((msg + "\n\n" if msg else "") + itm_compare.report(cfg), chat)
    elif cmd == "/pressure":
        sub = (args[0].lower() if args else "")
        msg = ""
        if sub in ("on", "off"):
            msg = set_config(cfg, ["pp_on", "true" if sub == "on" else "false"])
        elif sub == "mode" and args[1:2] and args[1].lower() in ("cnc", "intraday"):
            msg = set_config(cfg, ["pp_mode", args[1].lower()])
        elif sub == "trail" and args[1:2]:
            msg = set_config(cfg, ["pp_trail", args[1]])
        elif sub == "wait" and args[1:2]:
            msg = set_config(cfg, ["pp_wait", args[1]])
        elif sub == "capital" and args[1:2]:
            msg = set_config(cfg, ["pp_capital", args[1]])
        elif sub == "why" and args[1:2]:
            tg.send(pressure.why_text(PRESSURE, args[1].upper().replace("NSE:", ""), cfg), chat)
            return
        elif sub == "reset":
            if os.path.exists(pressure.BOOK):
                os.replace(pressure.BOOK, pressure.BOOK + f".{now():%Y%m%d%H%M}.bak")
            msg = "Pressure paper book reset (old one kept as a .bak file)."
        tg.send((msg + "\n\n" if msg else "") + pressure.report(cfg), chat)
    elif cmd in ("/movers", "/movertest"):
        if cmd == "/movers" and args[:1] == ["auto"]:
            on = (args[1:2] or ["on"])[0].lower() in ("on", "true", "yes", "1")
            every = next((int(x) for x in args[2:3] if x.isdigit()), int(cfg.get("intraday_every", 15)))
            tg.send(set_config(cfg, ["intraday_movers", "true" if on else "false"]) + "\n"
                    + set_config(cfg, ["intraday_every", str(min(30, max(5, every)))]), chat)
        elif not kite.logged_in():
            tg.send("Kite not logged in - send /login first.", chat)
        else:
            log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
            mode = ({"cnc": "cnc", "wait": "wait", "volume": "volume", "vol": "volume", "minute": "minute", "1min": "minute", "stoch": "stoch"}.get((args[:1] or [""])[0], "test")) if cmd == "/movertest" else "now"
            subprocess.Popen([sys.executable, os.path.join(HERE, "intraday.py"), mode], cwd=HERE,
                             stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
            tg.send(("CNC movers test started: NIFTY 500, 7 years of daily data (5-15 min)." if mode == "cnc" else
                     "Wait-15-min test started: movers confirmed 15 min later, +1-2% targets, intraday and CNC (5-10 min)." if mode == "wait" else
                     "Volume surge test started: rising volume pushing price up, 15-min confirmation, +1-2% targets (5-15 min)." if mode == "volume" else
                     "1-minute buying pressure test started: top 200 liquid shares, ~30 days of 1-min data, 1-2% trailing stops "
                     "(15-30 min the first time - big download)." if mode == "minute" else
                     "Stochastic 1-min test started: NIFTY 500 shares priced Rs 100-150, RSI>50 + %K/%D cross, +1-2% targets, -1% stop "
                     "(10-20 min the first time)." if mode == "stoch" else
                     "Intraday movers test started: ~90 days of 5-min data for liquid NIFTY 500 shares (5-10 min the first time).")
                    if cmd == "/movertest" else "Intraday movers coming (under a minute).", chat)
    elif cmd in ("/sectors", "/sector"):
        if not kite.logged_in():
            tg.send("Kite not logged in - send /login first.", chat)
        else:
            log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
            subprocess.Popen([sys.executable, os.path.join(HERE, "sectors.py")] + args[:1], cwd=HERE, stdout=log, stderr=log,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
            tg.send("Sector status coming (under a minute; the first time ~1 minute to download).", chat)
    elif cmd == "/blockfiles":
        bdir = os.path.join(DATA, "block_csv")
        fs = sorted(f for f in os.listdir(bdir) if f.lower().endswith(".csv")) if os.path.isdir(bdir) else []
        if args[:1] == ["clear"]:
            for f in fs:
                os.remove(os.path.join(bdir, f))
            tg.send(f"Removed {len(fs)} file(s) from data\\block_csv.", chat)
        else:
            tg.send("Block-deal files in data\\block_csv (" + str(len(fs)) + "):\n" + ("\n".join(fs) or "none")
                    + "\nSend more CSV files here (NSE export), then /blockstudy. /blockfiles clear = remove all.", chat)
    elif cmd == "/blockstudy":
        if not kite.logged_in():
            tg.send("Kite not logged in - send /login first.", chat)
        else:
            log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
            mode = next((a.lower() for a in args if a.lower() in ("nse", "both")), "auto")
            yrs = next((a.lower() for a in args if a.lower() == "all" or a.replace(".", "", 1).isdigit()), None)
            subprocess.Popen([sys.executable, os.path.join(HERE, "block_study.py"), mode] + ([yrs] if yrs else []), cwd=HERE, stdout=log,
                             stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
            n = len([f for f in os.listdir(os.path.join(DATA, "block_csv")) if f.endswith(".csv")]) if os.path.isdir(os.path.join(DATA, "block_csv")) else 0
            ytxt = "20 (all NSE has)" if yrs == "all" else f"{min(float(yrs), 20) if yrs else 5:g}"
            what = {"nse": f"NSE download only, {ytxt} years", "both": f"{n} CSV files + NSE download, {ytxt} years, duplicates removed"}.get(
                mode, f"{n} CSV files from data\\block_csv" if n else f"NSE download, {ytxt} years")
            tg.send(f"Block study started: all block-deal buyers, holding days, profit, FII/DII/promoter ({what}; 5-15 minutes, "
                    "first long download up to 30). Results + Excel will arrive here.\nOptions: /blockstudy nse 20 | /blockstudy both all", chat)
    elif cmd in ("/stochrsi", "/srsi"):
        if not kite.logged_in():
            tg.send("Kite not logged in - send /login first.", chat)
        else:
            mode = "test" if args and args[0].lower() == "test" else "screen"
            log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
            subprocess.Popen([sys.executable, os.path.join(HERE, "stochrsi.py"), mode], cwd=HERE, stdout=log, stderr=log,
                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
            tg.send("StochRSI " + ("test started: NIFTY 500, 7 years (10-20 min first time)." if mode == "test" else
                    "dip-in-leaders scan started (1-3 min): above rising 200d + 3M > 15% + StochRSI < 20, 1-2 week hold.")
                    + " Results will arrive here.", chat)
    elif cmd in ("/bigtest", "/bigmove"):
        log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        subprocess.Popen([sys.executable, os.path.join(HERE, "bigmove.py"), "test" if cmd == "/bigtest" else "screen"], cwd=HERE,
                         stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
        tg.send("Big move test started: NIFTY 500, 7 years - which conditions came before +20-30% in 3-4 months "
                "(10-20 minutes the first time). Results + Excel will arrive here." if cmd == "/bigtest" else
                "Big move candidates coming (2-5 minutes): LEADER stocks = uptrend + top 20% strength + near the 52-week high.", chat)
    elif cmd == "/whatsapptest":
        err = notify.whatsapp(cfg, "\u2705 TradeBot WhatsApp test - alerts will arrive here.", force=True)
        tg.send("WhatsApp test sent - check WhatsApp." if not err else "WhatsApp test failed: " + err
                + "\nSetup: see the top of notify.py (CallMeBot, about 2 minutes).", chat)
    elif cmd == "/swingpaper" and args and args[0].lower() in ("on", "off"):
        msg = set_config(cfg, ["sw_paper_on", args[0].lower()])
        tg.send(msg + ("\nSwing paper buys OFF: watchlist + breakout alerts still come; positions already open keep their "
                       "stops / exits. /swingpaper on to restart." if args[0].lower() == "off" else "\nSwing paper buys ON."), chat)
    elif cmd == "/swingpaper":
        prices = {}
        try:
            L = stock_swing.load_ledger()
            if L["open"] and kite.logged_in():
                q = kite.kc.ltp(["NSE:" + p["stock"] for p in L["open"]])
                prices = {k[4:]: v.get("last_price") for k, v in q.items()}
        except Exception as e:
            print("swingpaper prices:", e)
        tg.send(stock_swing.paper_report(cfg, prices) + ("" if prices else "\n(prices: last close - log in for live prices)"), chat)
    elif cmd == "/plan":
        syms = [a.upper().replace("NSE:", "").strip(",") for a in args if a.strip(",")]
        full = "FULL" in syms
        syms = [x for x in syms if x != "FULL"]
        asof = None
        for x in list(syms):
            for fmt in ("%d-%m-%Y", "%d/%m/%Y", "%Y-%m-%d", "%d-%m-%y", "%d/%m/%y", "%d.%m.%Y"):
                try:
                    asof = dt.datetime.strptime(x, fmt).date()
                    syms.remove(x)
                    break
                except ValueError:
                    pass
        if not syms:
            tg.send("Usage: /plan RBLBANK   (or several: /plan RBLBANK ITC FLUOROCHEM; add 'full' for all details; add a date like 04-12-2026 for a past day)", chat)
        elif not kite.logged_in():
            tg.send("Kite not logged in - send /login first.", chat)
        else:
            log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
            subprocess.Popen([sys.executable, os.path.join(HERE, "stock_swing.py"), "plan"] + syms[:10] + (["FULL"] if full else [])
                             + ([f"DATE={asof.isoformat()}"] if asof else []), cwd=HERE,
                             stdout=log, stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
            tg.send(f"Plan for {', '.join(syms[:10])}" + (f" as on {asof:%d-%m-%Y}" if asof else "") + " coming (under a minute).", chat)
    elif cmd == "/lttest":
        tg.send(run_long_term("test"), chat)
    elif cmd == "/lt":
        sub = args[0].lower() if args else ""
        if sub in ("add", "remove", "rm", "del"):
            if len(args) < 2:
                tg.send("Usage: /lt add ITC RBLBANK   or   /lt remove ITC", chat)
            else:
                tg.send(long_term.add(args[1:]) if sub == "add" else long_term.remove(args[1:]), chat)
        elif sub == "list":
            tg.send(long_term.show_list(), chat)
        elif sub in ("", "now", "report"):
            tg.send(run_long_term("report"), chat)
        else:
            tg.send("Usage: /lt (report now), /lt add ITC RBLBANK, /lt remove ITC, /lt list", chat)
    elif cmd == "/config":
        tg.send(f"Settings - tap one to change it. Lots per trade now: {S.lots_for(cfg)}", chat, inline=settings_menu(cfg))
    elif cmd == "/set":
        tg.send(set_config(cfg, args), chat)
    elif cmd == "/pause":
        live.paused = True
        tg.send("Live paper trading paused.", chat)
    elif cmd == "/resume":
        live.paused = False
        tg.send("Live paper trading resumed.", chat)
    elif cmd == "/backtest" and len(args) >= 2:
        tg.send(f"Backtesting {args[0]} to {args[1]}...", chat)
        logs = []
        try:
            xl = os.path.join(DATA, f"backtest_{args[0]}_{args[1]}.xlsx")
            df, summ = backtest(args[0], args[1], cfg, kite, out_xlsx=xl, log=logs.append)
            tg.send(summ + "\n\nLog:\n" + "\n".join(str(x) for x in logs[-40:]), chat)
            if os.path.exists(xl) and summ != "No trades.":
                tg.send_file(xl, "Backtest trades", chat)
        except Exception as e:
            tg.send(f"Backtest failed: {type(e).__name__}: {e}\n" + "\n".join(str(x) for x in logs[-15:]), chat)
    else:
        tg.send("Unknown command. Send /help.", chat)


def send_web(cfg, kite, tg, chat):
    """📊 Web chart: real-time NIFTY chart page (Kite live stream) through a secure link that works away from home."""
    if not cfg.get("web_chart", True):
        tg.send("Web chart is off. Turn on: /set web_chart true", chat)
        return
    webchart.WEB.start(cfg, kite, MAN, tg)
    link = webchart.WEB.link()
    if link:
        if webchart.WEB.fail:
            tg.send("Note: " + webchart.WEB.fail + "\nIf the link does not open, send /weblog to Claude.", chat)
        ts = ".ts.net" in link or link.startswith("http://100.")
        tg.send("\U0001f4ca LIVE NIFTY chart - moves with every tick (1m 5m 15m 30m, EMA, Bollinger, CPR, your paper trades).\n" +
                ("Via Tailscale: keep the Tailscale app ON on your phone (works on Wi-Fi and mobile data). "
                 "This link stays the same every day - you can bookmark it. Don't share it.\n" if ts else
                 "Works anywhere (mobile data too). The link is private: don't share it. It changes when the bot restarts.\n") +
                "Open it now. If it ever says 'not resolved', don't keep refreshing: wait 5 min, then try (or send /weblog).",
                chat, inline=webchart.buttons(link))
        return
    if not cfg.get("web_tunnel", True):
        tg.send(f"Web chart on this PC only: {webchart.WEB.local}\n(away-from-home link is off: /set web_tunnel true)", chat)
        return
    tg.send("Starting the secure link for the live chart - it comes in about 1-2 min...", chat)

    def wait():
        for i in range(200):
            if webchart.WEB.link():
                return send_web(cfg, kite, tg, chat)
            if webchart.WEB.fail and i >= 5:   # e.g. Tailscale not signed in on the PC
                tg.send("\u26a0\ufe0f Web chart link: " + webchart.WEB.fail +
                        f"\nOn this PC it works here: {webchart.WEB.local}", chat)
                return
            time.sleep(1)
        tg.send("Could not open the away-from-home link (" + (webchart.WEB.err or "no answer from Cloudflare") +
                f").\nOn this PC it works here: {webchart.WEB.local}", chat)
    threading.Thread(target=wait, daemon=True).start()


def send_charts(cfg, kite, tg, chat, args):
    """/chart [SHARE] [TF ...]  e.g. /chart RELIANCE 1m 5m 15m - several timeframes come side by side in ONE picture.
    No timeframe = NIFTY 50 1m,5m,15m,30m (setting chart_tf). Buttons under the picture switch timeframe,
    except on the plain Chart / good picture (no words typed), which comes without them."""
    words = chart.expand([w for a in args for w in a.replace(",", " ").split()])
    tfs = list(dict.fromkeys(chart.tf_of(w) for w in words if chart.tf_of(w)))[:4]
    sym = " ".join(w for w in words if not chart.tf_of(w)).strip() or "NIFTY 50"
    if not tfs:
        tfs = [t for t in (chart.tf_of(x) for x in str(cfg.get("chart_tf", "1m,5m,15m,30m")).split(",")) if t] or ["1m", "5m", "15m", "30m"]
    if not kite.logged_in():
        tg.send("Kite is not logged in - send /login first.", chat)
        return False
    if not chart.ready():
        tg.send("Installing the chart library (matplotlib) on this PC - try again in a minute.", chat)
        return False
    try:
        name = chart.resolve(kite, sym, now().date())[1]
        path = chart.render(kite, now(), cfg, tfs, path=os.path.join(DATA, "chart_req.png"), sym=sym)
    except ValueError as e:
        tg.send(str(e), chat)
        return False
    except Exception as e:
        tg.send(f"Chart {sym} failed: {type(e).__name__}: {e}", chat)
        return False
    key, cur = name.replace(":", "")[:36], ",".join(tfs)
    rng = ",".join(chart.RANGES)
    opts = [["1m,5m,15m,30m", rng, "1d,1w,1mo"], ["1m", "3m", "5m", "15m"], ["30m", "1h", "1d", "1w", "1mo"]]
    show = {rng: "Range 1m 5m 15m 30m", "1m,5m,15m,30m": "1m 5m 15m 30m", "1d,1w,1mo": "D + W + M", "1d": "1D", "1w": "1W", "1mo": "1M"}
    btns = [[{"text": ("\u2705 " if t == cur else "") + show.get(t, t), "callback_data": f"tb:ch:{key}:{t}"}
             for t in row] for row in opts]
    cap = f"{name} {' + '.join(chart.LABEL.get(t, t) for t in tfs)} chart {now():%d %b %H:%M}"
    if not words:   # plain 📈 Chart / good picture comes without buttons (as before)
        btns = None
    if name == "NIFTY 50" and not all(t.startswith("range") for t in tfs):   # NIFTY: first the full good-alert message with Buy buttons, then the picture (lands last, at the bottom)
        try:
            good = greeks.compact(kite, now(), cfg, manual=True)
            if good:
                tg.send(good, chat, inline=greeks.buy_buttons(cfg))
        except Exception as e:
            print("good text for chart failed:", e)
    return tg.send_photo(path, cap, chat, inline=btns)


BUTTONS = {"modules": "/modules", "module": "/modules", "web chart": "/web", "web": "/web", "chart": "/chart", "live": "/live", "view": "/view", "charts": "/view", "chart live": "/live", "live chart": "/live", "trade": "/trade", "buy": "/trade", "sell": "/trade", "today": "/today", "start": "/resume", "stop": "/pause", "status": "/status", "settings": "/config",
           "login": "/login", "levels": "/levels", "signal": "/signal", "backtest": "/backtest",
           "help": "/help", "menu": "/help", "hours": "/hours", "ok": "/ok", "paper": "/status",
           "swing": "/swing", "swingtest": "/swingtest",
           "blockdeals": "/blockdeals", "blockweek": "/blockweek", "longterm": "/lt", "swingpaper": "/swingpaper", "whatsapptest": "/whatsapptest", "ipotest": "/ipotest", "tips": "/tips", "tipchannels": "/tipchannels", "update": "/update", "bigmove": "/bigmove", "bigtest": "/bigtest", "sectors": "/sectors", "movers": "/movers", "movertest": "/movertest", "pressure": "/pressure", "quick": "/quick", "m17test": "/m17test", "m17": "/m17", "t88": "/t88", "favtrade": "/favtrade", "fav trade": "/favtrade", "greeks": "/greeks", "good ce": "/good ce", "good pe": "/good pe", "best ce": "/ce", "best pe": "/pe", "good call": "/good ce", "good put": "/good pe", "ce": "/ce", "pe": "/pe", "good option": "/good", "good": "/good", "alerts on": "/greeks auto on", "alerts off": "/greeks auto off", "good options": "/good", "greek": "/greeks", "itm": "/itm", "stochrsi": "/stochrsi"}
ALIASES = {"/tipschannels": "/tipchannels", "/tipchannel_list": "/tipchannels", "/paper": "/status", "/settings": "/config", "/stop": "/pause", "/menu": "/help"}

def run_swing(mode):
    """Start stock_swing.py in the background (it sends its own Telegram report)."""
    if os.path.exists(os.path.join(DATA, "swing.lock")) and \
            time.time() - os.path.getmtime(os.path.join(DATA, "swing.lock")) < 3600:
        return "A stock swing run is already in progress. The report will arrive here."
    log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    subprocess.Popen([sys.executable, os.path.join(HERE, "stock_swing.py"), mode], cwd=HERE,
                     stdout=log, stderr=log, creationflags=flags, env=env)
    return ("Stock swing backtest started (10-15 minutes the first time). Results and Excel will arrive here."
            if mode == "test" else "Stock swing scan started (2-4 minutes). Report will arrive here.")


def run_long_term(mode):
    """Start long_term.py report|check in the background (it sends its own Telegram messages)."""
    if os.path.exists(os.path.join(DATA, "lt.lock")) and \
            time.time() - os.path.getmtime(os.path.join(DATA, "lt.lock")) < 3600:
        return "A long-term run is already in progress. The report will arrive here."
    log = open(os.path.join(DATA, "long_term.log"), "a", encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    subprocess.Popen([sys.executable, os.path.join(HERE, "long_term.py"), mode], cwd=HERE, stdout=log, stderr=log,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
    if mode == "test":
        return "Long-term backtest started (8 years of NIFTY 500; 10-20 minutes the first time). Results + Excel will arrive here."
    return "Long-term vision report started (3-6 minutes; longer the first time). It will arrive here."


DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri"]


def lt_auto(cfg, kite, tg, state):
    """Weekdays at lt_time: the full weekly report on lt_day, a change-only alert check on the other weekdays."""
    if not (cfg.get("lt_weekly", True) or cfg.get("lt_alerts", True)):
        return
    n = now()
    if n.weekday() >= 5 or state.get("day") == n.date():
        return
    try:
        at = S.hhmm(cfg.get("lt_time", "16:30"))
    except Exception:
        at = dt.time(16, 30)
    if not (at <= n.time() <= dt.time(23, 0)):
        return
    state["day"] = n.date()
    weekly = DAYS[n.weekday()] == str(cfg.get("lt_day", "Fri"))[:3].title()
    if weekly and not cfg.get("lt_weekly", True) or not weekly and not cfg.get("lt_alerts", True):
        return
    if not long_term.load_list() and not weekly:
        return
    if kite.logged_in():
        run_long_term("report" if weekly else "check")
    elif weekly:
        tg.send("Long-term vision weekly report skipped: Kite not logged in. Send /login, then /lt.")


def run_deals_report(mode):
    """Start swing_deals.py today|week|both in the background (it sends its own Telegram message)."""
    log = open(os.path.join(DATA, "deals.log"), "a", encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    subprocess.Popen([sys.executable, os.path.join(HERE, "swing_deals.py"), mode], cwd=HERE, stdout=log, stderr=log,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)


def deals_auto(cfg, state):
    """Weekdays at sw_deals_time (08:30): the previous session's block deals; on Mondays also the last 7 days."""
    if not cfg.get("sw_deals_daily", True):
        return
    n = now()
    if n.weekday() >= 5 or state.get("day") == n.date():
        return
    try:
        at = S.hhmm(cfg.get("sw_deals_time", "08:30"))
    except Exception:
        at = dt.time(8, 30)
    if not (at <= n.time() <= dt.time(23, 0)):
        return
    state["day"] = n.date()
    if cfg.get("brief_on", True):   # block deals go inside the MORNING BRIEF (with market news, EARLY WATCH, your stocks' news)
        run_brief("morning")
    else:
        run_deals_report("both" if n.weekday() == 0 else "today")


def run_brief(mode):
    """Start brief.py morning|news in the background (it sends its own Telegram messages)."""
    log = open(os.path.join(DATA, "brief.log"), "a", encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return subprocess.Popen([sys.executable, os.path.join(HERE, "brief.py"), mode], cwd=HERE, stdout=log, stderr=log,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)


def news_auto(cfg, state):
    """Every news_every minutes 09:15-15:30 on weekdays: BIG NEWS check for your stocks (brief.py news)."""
    if not cfg.get("news_alerts", True):
        return
    n = now()
    if n.weekday() >= 5 or not (dt.time(9, 15) <= n.time() <= dt.time(15, 30)):
        return
    every = max(10, int(cfg.get("news_every", 30)))
    slot = (n.date(), (n.hour * 60 + n.minute) // every)
    p = state.get("proc")
    if state.get("slot") == slot or (p is not None and p.poll() is None):
        return
    state["slot"] = slot
    state["proc"] = run_brief("news")


FOCUS_OFF = ["m17_on", "t88_on", "spikes_on", "send_signal_alerts", "itm_compare", "intraday_movers", "qp_on", "pp_on", "fav_on"]


def apply_focus(cfg):
    """Once (22 Dec 2026, your choice): Telegram only for Block deals, News, VCP, Breakout, EARLY WATCH, Long-term picks
    (+ good CE/PE on the live chart). The other books/alerts are switched off; any can come back with /set name true."""
    flag = os.path.join(DATA, "focus_once.flag")
    if os.path.exists(flag) or not cfg.get("focus_mode", True):
        return
    for k in FOCUS_OFF:
        if cfg.get(k):
            try:
                set_config(cfg, [k, "false"])
            except Exception as e:
                print("focus:", k, e)
    os.makedirs(DATA, exist_ok=True)
    open(flag, "w").write("switched off once: " + ", ".join(FOCUS_OFF) + "\n")


def swing_early(cfg, kite, tg, state):
    """Every sw_early_every minutes 09:30-15:15 on weekdays: live check of tonight's watchlist for early breakouts."""
    if not cfg.get("sw_early_alerts", True):
        return
    n = now()
    if n.weekday() >= 5 or not (dt.time(9, 30) <= n.time() <= dt.time(15, 15)):
        return
    every = max(5, int(cfg.get("sw_early_every", 15)))
    if cfg.get("sw_entry_style", "option+volume") != "volume":
        every = 5  # the options rule works on 5-min bars: check every bar
    slot = (n.hour * 60 + n.minute) // every
    if state.get("slot") == (n.date(), slot):
        return
    state["slot"] = (n.date(), slot)
    try:
        for m in stock_swing.fake_check(cfg, kite):   # alerted breakouts that fell back below the level
            inbox.add(cfg, "breakout", m) if inbox.on(cfg) else tg.send(m)
        for m in stock_swing.early_check(cfg, kite, n.time(), n.date()):
            if inbox.on(cfg):
                inbox.add(cfg, "breakout", m)   # rings too while push_modules has breakout
            else:
                tg.send(m)
            if notify.enabled(cfg):
                err = notify.whatsapp(cfg, m)
                if err:
                    print("WhatsApp:", err)
    except Exception as e:
        print("swing early check failed:", e)


TIP_READER = {}
PRESSURE = pressure.Engine()
QUICK = quick.Engine()
M17 = m17paper.Engine()
T88 = t88paper.Engine()
FREV = frevpaper.Engine()   # 🔁 failed-breakout reversal paper book
GREEKS_AUTO = greeks.Auto()
FAV = favtrade.Engine()
MAN = manual.Engine()
LIVE = livechart.Live(MAN)   # live chart with paper Buy / Sell under the picture
DIP = dip.Tracker()          # dip-reversal CE paper log (signal shown in the good alerts)
VIEW = livechart.View()      # view-only live chart in a separate group (live_view_chat)
VIEW.save = lambda cfg, key, val: set_config(cfg, [key, val])   # follows a group -> supergroup upgrade (new chat id)


def intraday_auto(cfg, kite, state):
    """Every intraday_every minutes (09:30-14:30, weekdays) when intraday_movers is on: send NEW intraday movers."""
    if not cfg.get("intraday_movers"):
        return
    n = now()
    if n.weekday() >= 5 or not (dt.time(9, 30) <= n.time() <= dt.time(14, 30)) or not kite.logged_in():
        return
    every = min(30, max(5, int(cfg.get("intraday_every", 15))))
    slot = (n.date(), (n.hour * 60 + n.minute) // every)
    if state.get("slot") == slot:
        return
    state["slot"] = slot
    log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
    env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    subprocess.Popen([sys.executable, os.path.join(HERE, "intraday.py"), "auto"], cwd=HERE, stdout=log, stderr=log,
                     creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)


def tips_auto(cfg, kite, state):
    """Check new tips (forwarded or from the channel reader) and keep the channel reader running."""
    try:
        import tips
        p = state.get("proc")
        if tips.pending() and kite.logged_in() and (p is None or p.poll() is not None) and time.time() - state.get("t", 0) > 20:
            state["t"] = time.time()
            log = open(os.path.join(DATA, "swing.log"), "a", encoding="utf-8")
            env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
            state["proc"] = subprocess.Popen([sys.executable, os.path.join(HERE, "tips.py"), "process"], cwd=HERE, stdout=log,
                                             stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)
    except Exception as e:
        print("tips check failed:", e)
    if not (cfg.get("tip_reader") and cfg.get("tip_channels")) or not os.path.exists(os.path.join(DATA, "tg_user.session")):
        return
    rd = TIP_READER.get("proc")
    if (rd is None or rd.poll() is not None) and time.time() - TIP_READER.get("t", 0) > 300:
        TIP_READER["t"] = time.time()
        log = open(os.path.join(DATA, "channel_reader.log"), "a", encoding="utf-8")
        env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
        TIP_READER["proc"] = subprocess.Popen([sys.executable, os.path.join(HERE, "channel_reader.py")], cwd=HERE, stdout=log,
                                              stderr=log, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), env=env)


def swing_auto(cfg, kite, tg, state):
    """Once per weekday after sw_scan_time: run the evening swing scan (needs Kite login)."""
    if not cfg.get("sw_auto_scan", True):
        return
    n = now()
    if n.weekday() >= 5 or state.get("day") == n.date():
        return
    try:
        at = S.hhmm(cfg.get("sw_scan_time", "15:50"))
    except Exception:
        at = dt.time(15, 50)
    if n.time() < at or n.time() > dt.time(23, 0):
        return
    state["day"] = n.date()
    if kite.logged_in():
        run_swing("scan")
    else:
        tg.send("Stock swing evening scan skipped: Kite not logged in. Send /login, then /swing.")


SECRET_KEYS = {"telegram_bot_token", "telegram_chat_ids", "kite_api_key", "kite_api_secret", "kite_redirect_port",
               "whatsapp_apikey", "tg_api_id", "tg_api_hash"}


def set_config(cfg, args):
    """/set name value -> validate, apply immediately, save to config.json. Secrets can't be set from chat."""
    if len(args) < 2:
        return "Usage: /set name value   e.g. /set max_lots 5   (send /config to see names)"
    key, raw = args[0], " ".join(args[1:]).strip()
    if key in SECRET_KEYS:
        return f"{key} can only be changed in config.json on the PC (it is a secret)."
    if key not in cfg:  # settings added in newer versions: take the default from config.example.json
        with open(os.path.join(HERE, "config.example.json")) as f:
            ex = json.load(f)
        if key in ex and not key.startswith("_"):
            cfg[key] = ex[key]
    if key not in cfg or key.startswith("_"):
        return f"Unknown setting '{key}'. Send /config to see the names."
    old = cfg[key]
    try:
        if isinstance(old, bool):
            if raw.lower() not in ("true", "false", "on", "off", "yes", "no", "1", "0"):
                raise ValueError("use true or false")
            new = raw.lower() in ("true", "on", "yes", "1")
        elif isinstance(old, int):
            new = int(float(raw))
        elif isinstance(old, float):
            new = float(raw)
        else:
            new = raw
            if key in ("first_entry", "last_entry", "flat_by", "sw_scan_time", "sw_deals_time", "lt_time", "m17_first", "t88_first", "t88_last", "t88_flat", "greeks_first", "greeks_last", "fo_close", "fav_first", "fav_last", "fav_flat", "man_flat"):
                if not (key == "man_flat" and new.lower() == "auto"):
                    S.hhmm(new)  # raises if not HH:MM ("auto" allowed for man_flat = 5 min before the F&O close)
            if key == "lt_day" and new[:3].title() not in DAYS:
                raise ValueError("use Mon, Tue, Wed, Thu or Fri")
            if key == "lt_day":
                new = new[:3].title()
            if key in ("pp_mode", "qp_mode") and new not in ("cnc", "intraday") + (("nextday",) if key == "qp_mode" else ()):
                raise ValueError("use cnc or intraday")
            if key == "greeks_at" and new.lower() not in ("none", "off"):
                if not all(x.strip().isdigit() and 0 <= int(x) <= 4 for x in new.split(",")):
                    raise ValueError("use minutes 0-4 like 2,3 (or none)")
            if key == "fav_vix" and new.lower() not in ("none", "off"):
                lo, hi = (float(x) for x in new.split("-"))  # raises if not like 13-15
            if key == "m17_vix_skip" and new.lower() not in ("none", "off"):
                lo, hi = (float(x) for x in new.split("-"))  # raises if not like 16-18
            if key == "sw_trend_rule" and new not in ("200", "strict"):
                raise ValueError("use 200 or strict")
            if key == "sw_entry_style" and new not in ("volume", "option", "option+volume"):
                raise ValueError("use volume, option or option+volume")
        if isinstance(new, (int, float)) and not isinstance(new, bool) and new < 0:
            raise ValueError("must not be negative")
        if key in ("stoch_low", "stoch_high") and not 0 <= new <= 100:
            raise ValueError("must be 0-100")
        if key == "itm_steps" and not 1 <= new <= 6:
            raise ValueError("must be 1-6")
        if key == "itm_scale" and not 0.5 <= new <= 3:
            raise ValueError("must be 0.5-3")
        if key == "t88_align" and not 1 <= new <= 6:
            raise ValueError("must be 1-6")
        if key == "min_align" and not 1 <= new <= 6:
            raise ValueError("must be 1-6")
        if key in ("first_entry", "last_entry", "flat_by"):
            t = dict((k, S.hhmm(cfg[k])) for k in ("first_entry", "last_entry", "flat_by"))
            t[key] = S.hhmm(new)
            if not (S.dt.time(9, 15) <= t["first_entry"] < t["last_entry"] < t["flat_by"] <= S.dt.time(15, 30)):
                raise ValueError("use 24-hour time between 09:15 and 15:30, with first_entry < last_entry < flat_by "
                                 f"(now {t['first_entry']:%H:%M} / {t['last_entry']:%H:%M} / {t['flat_by']:%H:%M}). "
                                 "Example: 3:30 PM is 15:30")
    except ValueError as e:
        return f"Not changed: {key} {raw!r} is not valid ({e})."
    cfg[key] = new
    path = os.path.join(HERE, "config.json")
    with open(path) as f:
        disk = json.load(f)
    disk[key] = new
    with open(path, "w") as f:
        json.dump(disk, f, indent=2)
    return f"{key}: {json.dumps(old)} -> {json.dumps(new)} (saved, active now). Lots per trade: {S.lots_for(cfg)}"


# label, config key, choices (value, button text)
MENU = [
    ("\U0001f9e0 Strategy", "strategy", [("v6", "v6 pattern"), ("regime", "Put/Call day")]),
    ("\U0001f4e6 Put/Call-day lots", "rg_lots", [(1, "1"), (2, "2"), (3, "3"), (5, "5"), (10, "10")]),
    ("\U0001f6d1 Put/Call-day stop (pts)", "rg_stop_pts", [(6, "6"), (8, "8"), (10, "10"), (12, "12"), (15, "15")]),
    ("\U0001f4c9 Put/Call-day trail (pts)", "rg_trail_pts", [(4, "4"), (6, "6"), (8, "8"), (10, "10"), (12, "12")]),
    ("\U0001f522 Put/Call-day max trades", "rg_max_trades", [(1, "1"), (2, "2"), (3, "3")]),
    ("\U0001f465 Use stock breadth", "rg_use_breadth", [(True, "On"), (False, "Off")]),
    ("\U0001f4ca Breadth PUT below %", "rg_breadth_put", [(30, "30%"), (40, "40%"), (50, "50%")]),
    ("\U0001f522 Max PUT trades a day", "rg_put_max", [(1, "1"), (2, "2")]),
    ("\U0001f4c9 Put filter: below 50-day avg", "rg_f_trend50", [(True, "On"), (False, "Off")]),
    ("\U0001f9f2 Put filter: level rejection", "rg_f_levels", [(True, "On"), (False, "Off")]),
    ("\U0001f573 Put filter: skip FVG-filled bounce", "rg_f_fvg", [(True, "On"), (False, "Off")]),
    ("\U0001f440 EARLY WATCH alerts", "rg_early_watch", [(True, "On"), (False, "Off")]),
    ("\U0001f4c8 CALL-day trades", "rg_call_trades", [(False, "Off"), (True, "On")]),
    ("\u23f0 Trading hours", "last_entry", None),
    ("\u23f1 First entry time", "first_entry", [("09:20", "09:20"), ("09:45", "09:45"), ("10:00", "10:00"), ("10:15", "10:15")]),
    ("\U0001f3af Entry style", "entry_mode", [("breakout", "Breakout"), ("pullback", "Pullback")]),
    ("\u2198\ufe0f Pullback size (points)", "pullback_pts", [(2, "2"), (3, "3"), (4, "4"), (5, "5")]),
    ("\U0001f4b0 Capital", "capital", [(50000, "50k"), (100000, "1 lakh"), (200000, "2 lakh"), (300000, "3 lakh"), (500000, "5 lakh")]),
    ("\u2696\ufe0f Risk per trade %", "risk_per_trade_pct", [(1.0, "1%"), (1.5, "1.5%"), (2.0, "2%"), (2.5, "2.5%"), (3.0, "3%")]),
    ("\U0001f4e6 Max lots", "max_lots", [(1, "1"), (2, "2"), (3, "3"), (5, "5"), (8, "8"), (10, "10")]),
    ("\U0001f6d1 Stop (points)", "stop_pts", [(4, "4"), (5, "5"), (6, "6"), (8, "8"), (10, "10")]),
    ("\U0001f3af Target (points)", "target_pts", [(0, "Off"), (6, "6"), (8, "8"), (9, "9"), (12, "12"), (15, "15")]),
    ("\U0001f6e1 Breakeven at (points)", "be_trigger_pts", [(999, "Off"), (3, "+3"), (4, "+4"), (5, "+5"), (6, "+6")]),
    ("\U0001f4c9 Trailing stop (points)", "trail_pts", [(0, "Off"), (3, "3"), (4, "4"), (5, "5"), (6, "6"), (8, "8")]),
    ("\U0001f3c3 Runner (half out at target)", "runner", [(True, "On"), (False, "Off")]),
    ("\U0001f4ca Trend checks needed", "min_align", [(3, "3/6"), (4, "4/6"), (5, "5/6"), (6, "6/6")]),
    ("\U0001f4c8 StochRSI upper limit", "stoch_high", [(70, "70"), (75, "75"), (80, "80"), (85, "85"), (90, "90")]),
    ("\U0001f4c8 StochRSI lower limit", "stoch_low", [(30, "30"), (35, "35"), (40, "40"), (45, "45"), (50, "50")]),
    ("\U0001f522 Max trades a day", "max_trades_per_day", [(2, "2"), (3, "3"), (5, "5"), (8, "8"), (10, "10")]),
    ("\U0001f6a8 Daily loss limit %", "daily_loss_pct", [(2.0, "2%"), (3.0, "3%"), (4.5, "4.5%"), (6.0, "6%"), (10.0, "10%")]),
    ("\U0001f514 Signal alerts", "send_signal_alerts", [(True, "On"), (False, "Off")]),
    ("\U0001f4c8 Stock swing evening scan", "sw_auto_scan", [(True, "On"), (False, "Off")]),
    ("\u23f0 Stock swing scan time", "sw_scan_time", [("15:45", "15:45"), ("15:50", "15:50"), ("16:30", "16:30"), ("18:00", "18:00")]),
    ("\u2696\ufe0f Stock swing risk % per trade", "sw_risk_pct", [(0.5, "0.5%"), (1.0, "1%"), (1.5, "1.5%")]),
    ("\U0001f4ca Stock swing: buy only if NIFTY > 50-day avg", "sw_nifty_filter", [(True, "On"), (False, "Off")]),
    ("\U0001f30d Stock swing universe", "sw_universe", [("nifty500", "NIFTY 500"), ("nifty200", "NIFTY 200")]),
    ("\U0001f4a7 Stock swing min daily value (Rs cr)", "sw_min_turnover_cr", [(2, "2 cr"), (5, "5 cr"), (10, "10 cr"), (25, "25 cr")]),
    ("\u26a1 Stock swing EARLY breakout alerts", "sw_early_alerts", [(True, "On"), (False, "Off")]),
    ("\u23f1 Early check every (min)", "sw_early_every", [(5, "5"), (10, "10"), (15, "15"), (30, "30")]),
    ("\U0001f4dd Early alerts also paper-buy", "sw_early_paper", [(True, "On"), (False, "Off")]),
    ("\U0001f4f1 WhatsApp BUY alerts", "whatsapp_alerts", [(True, "On"), (False, "Off")]),
    ("\U0001f4dd Swing paper buys (all swing books)", "sw_paper_on", [(True, "On"), (False, "Off")]),
    ("\U0001f501 Retest buys (2nd chance) paper-buy", "sw_retest_paper", [(True, "On"), (False, "Off")]),
    ("\U0001f4c9 Swing trailing stop (starts once in that much profit)", "sw_trail_pct", [(0, "Off"), (2, "2%"), (3, "3%"), (5, "5%")]),
    ("\U0001f4bc Swing paper: max open positions per book", "sw_max_positions", [(5, "5"), (8, "8"), (10, "10"), (15, "15"), (0, "No limit")]),
    ("\U0001f680 BIG MOVE section in the evening scan", "sw_bigmove", [(True, "On"), (False, "Off")]),
    ("\U0001f3e2 Company check in alerts (fundamentals + pattern)", "sw_company", [(True, "On"), (False, "Off")]),
    ("\U0001f4c8 Swing trend rule", "sw_trend_rule", [("200", "Above rising 200-day (tested more trades)"), ("strict", "Strict 50>150>200")]),
    ("\U0001f3af Early alert entry rule", "sw_entry_style", [("option+volume", "Options + volume (tested best)"), ("option", "Options rules only"), ("volume", "Volume surge only")]),
    ("\U0001f4f0 Stock swing news check", "sw_news", [(True, "On"), (False, "Off")]),
    ("\u26d4 Skip paper buy on NEGATIVE news", "sw_news_veto", [(False, "Off"), (True, "On")]),
    ("\U0001f4b0 Block deals check", "sw_deals", [(True, "On"), (False, "Off")]),
    ("\U0001f4e6 Deals to include", "sw_deal_kinds", [("block", "Block only"), ("all", "Block + bulk")]),
    ("\U0001f4ec Daily block deals report", "sw_deals_daily", [(True, "On"), (False, "Off")]),
    ("\u23f0 Block deals report time", "sw_deals_time", [("07:30", "07:30"), ("08:00", "08:00"), ("08:30", "08:30"), ("09:00", "09:00"), ("18:00", "18:00 (same day)")]),
    ("\U0001f4b5 Deal watch: min net buy (Rs cr)", "sw_deal_min_cr", [(10, "10"), (25, "25"), (50, "50"), (100, "100")]),
    ("\U0001f52d Long-term weekly report", "lt_weekly", [(True, "On"), (False, "Off")]),
    ("\U0001f4c5 Long-term report day", "lt_day", [(d, d) for d in ("Mon", "Tue", "Wed", "Thu", "Fri")]),
    ("\u23f0 Long-term report/alert time", "lt_time", [("15:45", "15:45"), ("16:30", "16:30"), ("18:00", "18:00"), ("20:00", "20:00")]),
    ("\U0001f514 Long-term zone alerts (other days)", "lt_alerts", [(True, "On"), (False, "Off")]),
    ("\U0001f3c6 Long-term screen: how many picks", "lt_screen_top", [(5, "5"), (10, "10"), (20, "20")]),
]


def grid(buttons, per_row=3):
    return [buttons[i:i + per_row] for i in range(0, len(buttons), per_row)]


def fmt_val(key, v):
    if v is True:
        return "On"
    if v is False:
        return "Off"
    if key in ("target_pts", "trail_pts") and v == 0 or key == "be_trigger_pts" and v >= 999:
        return "Off"
    return str(v)


def settings_menu(cfg):
    rows = []
    for i, (label, key, _) in enumerate(MENU):
        cur = f"{cfg['first_entry']}-{cfg['last_entry']}" if key == "last_entry" else fmt_val(key, cfg.get(key, regime.DEFAULTS.get(key)))
        rows.append([{"text": f"{label}: {cur}", "callback_data": f"tb:menu:{i}"}])
    return rows


def hours_buttons(cfg):
    b = [{"text": t + (" \u2705" if cfg["last_entry"] == t else ""), "callback_data": "tb:hours:" + t}
         for t in ["10:00", "10:30", "11:00", "11:30", "12:00", "12:30", "13:00", "13:30", "14:00", "14:30", "15:00"]]
    return grid(b) + [[{"text": "\u2b05 Back to settings", "callback_data": "tb:back"}]]


def backtest_buttons():
    return grid([{"text": t, "callback_data": f"tb:bt:{n}"} for t, n in
                 [("Today", 1), ("Last 2 days", 2), ("Last 3 days", 3), ("Last 5 days", 5), ("Last 10 days", 10)]], 2)


def trading_days_back(n):
    d, out = now().date(), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= dt.timedelta(days=1)
    return out[-1], out[0]


def set_hours(cfg, last):
    """Set last_entry and flat_by (= last + 15 min) together, so their order never blocks the change."""
    t = S.hhmm(last)
    flat = (dt.datetime.combine(dt.date.today(), t) + dt.timedelta(minutes=15)).time()
    if not (S.hhmm(cfg["first_entry"]) < t and flat <= dt.time(15, 30)):
        return f"Not changed: {last} must be after {cfg['first_entry']} and close by 15:30."
    old = (cfg["last_entry"], cfg["flat_by"])
    cfg["last_entry"], cfg["flat_by"] = last, flat.strftime("%H:%M")
    path = os.path.join(HERE, "config.json")
    with open(path) as f:
        disk = json.load(f)
    disk["last_entry"], disk["flat_by"] = cfg["last_entry"], cfg["flat_by"]
    with open(path, "w") as f:
        json.dump(disk, f, indent=2)
    return (f"Trading hours set: entries {cfg['first_entry']} to {cfg['last_entry']}, all closed by {cfg['flat_by']} "
            f"(was {old[0]} / {old[1]}). Saved and active now.")


def make_live(cfg, kite, tg):
    if cfg.get("strategy", "v6") == "regime":
        return regime.RegimeLive(cfg, kite, tg, now, DATA)
    return Live(cfg, kite, tg)


def do_login(kite, tok):
    try:
        user = kite.complete_login(tok)
        return f"Kite login OK ({user}). Ready for today."
    except Exception as e:
        return f"Kite login failed: {e}. Send /login and try again (the link works once, within a few minutes)."


def main():
    # running hidden (pythonw / Task Scheduler) has no console: send output to data/bot.log
    if sys.stdout is None or "--background" in sys.argv:
        log = open(os.path.join(DATA, "bot.log"), "a", buffering=1, encoding="utf-8")
        sys.stdout = sys.stderr = log
        print(f"\n==== TradeBot start {dt.datetime.now():%Y-%m-%d %H:%M:%S} ====")
    # only one copy may run (two copies would fight over the Telegram bot)
    import socket
    global _lock
    _lock = socket.socket()
    try:
        _lock.bind(("127.0.0.1", 47653))
    except OSError:
        print("TradeBot is already running. Exiting this copy.")
        return
    cfg = load_cfg()
    stop_flag = os.path.join(DATA, "fav_stopped_once.flag")
    if not os.path.exists(stop_flag):   # you asked to stop favtrade (18 Dec 2026): turn it off once; /favtrade on brings it back
        try:
            set_config(cfg, ["fav_on", "false"])
            os.makedirs(DATA, exist_ok=True)
            open(stop_flag, "w").write("fav_on set to false once\n")
        except Exception as e:
            print("favtrade stop failed:", e)
    apply_focus(cfg)
    tg = Telegram(cfg["telegram_bot_token"], cfg["telegram_chat_ids"])
    kite = Kite(cfg)
    live = make_live(cfg, kite, tg)
    mode = cfg.get("strategy", "v6")

    def on_token(tok):
        msg = do_login(kite, tok)
        tg.send(msg)
        return msg + " You can close this page."

    start_callback_server(cfg.get("kite_redirect_port", 5005), on_token)
    tg.setup_menu()
    info = os.path.join(DATA, "update_info.txt")
    if os.path.exists(info):
        try:
            txt = open(info, encoding="utf-8", errors="replace").read().strip()
            chk = ""
            cp = os.path.join(DATA, "update_check.txt")
            if os.path.exists(cp):
                lines = open(cp, encoding="utf-8", errors="replace").read().splitlines()
                chk = "\n".join([x for x in lines if x.startswith("[FIX")][:8] + [x for x in lines if x.startswith("RESULT")])
                os.remove(cp)
            tg.send(("\u274c Update " + txt if txt.startswith("FAILED") else "\u2705 Updated to: " + txt)
                    + ("\nSelf-check: " + chk if chk else ""))
            os.remove(info)
        except Exception as e:
            print("update info:", e)
    tg.send("TradeBot started on your computer. Strategy: " + ("Put/Call day" if mode == "regime" else "v6 pattern")
            + ". Paper trading only. Use the buttons below or send /help.", keyboard=True)
    last_err = 0
    swing_state, swing_early_state, deals_state, lt_state, tips_state, intra_state, news_state = {}, {}, {}, {}, {}, {}, {}
    # FAST BUTTON LANE: a separate thread listens to Telegram all the time. Paper Buy / Sell taps are done
    # right there (about 1 sec); everything else is queued for the main loop below, as before.
    import queue
    inbox = queue.Queue()
    fast = ("tb:lv:go:", "tb:ps:", "tb:lv:sell:", "tb:man:buy:", "tb:man:sym:", "tb:man:sell:")

    def fast_text(m):
        """Typed /buyce, /buype, /sell: paper buy ATM / sell everything, answered from the fast lane."""
        t = (m.get("text") or "").strip().lower().split("@")[0]
        t = {"\U0001f7e2 buy ce": "/buyce", "\U0001f534 buy pe": "/buype", "\U0001f4b0 sell all": "/sell", "buy ce": "/buyce",
             "buy pe": "/buype", "sell all": "/sell", "\U0001f7e2": "/buyce", "\U0001f534": "/buype", "\U0001f4b0": "/sell"}.get(t, t)   # keyboard buttons
        chat = (m.get("chat") or {}).get("id")
        if t not in ("/buyce", "/buype", "/sell") or chat not in tg.chats:   # /ce and /pe stay the best-option info
            return False
        if t == "/sell":
            tg.send("\u2705 " + MAN.sell(kite, None, now()), chat)
        else:
            LIVE.quick_buy(cfg, kite, tg, chat, t[-2:].upper(), now())
        return True

    def listen():
        try:
            if kite.logged_in():
                kite.instruments()   # download the NFO list once now, not on your first Buy tap (took several sec)
        except Exception:
            pass
        while True:
            try:
                for m in tg.updates(timeout=20):
                    if not m.get("_cb") and fast_text(m):
                        continue
                    if str((m.get("_cb") or {}).get("data", "")).startswith(fast):
                        try:
                            handle(m, cfg, kite, tg, live)
                        except Exception as e:
                            traceback.print_exc()
                            tg.send(f"Paper button failed: {e}", (m.get("chat") or {}).get("id"))
                    else:
                        inbox.put(m)
            except Exception:
                traceback.print_exc()
                time.sleep(2)
    threading.Thread(target=listen, daemon=True).start()
    if cfg.get("web_chart", True):   # real-time web chart + its away-from-home link start with the bot
        try:
            webchart.WEB.start(cfg, kite, MAN, tg)
        except Exception as e:
            print("web chart start failed:", e)
    owner = next((c for c in tg.chats if int(c) > 0), None)
    webchart.WEB.post_cmd = lambda text: inbox.put({"chat": {"id": owner}, "text": text})   # app buttons -> bot commands

    def queued():
        out = []
        while True:
            try:
                out.append(inbox.get_nowait())
            except queue.Empty:
                return out

    while True:
        try:
            for m in queued():
                lines = [x.strip() for x in (m.get("text") or "").splitlines() if x.strip()]
                if len(lines) > 1 and all(x.startswith("/") for x in lines):
                    for x in lines:  # several commands in one message: run each in order
                        handle(dict(m, text=x), cfg, kite, tg, live)
                else:
                    handle(m, cfg, kite, tg, live)
            if cfg.get("strategy", "v6") != mode and not live.pos:  # strategy switched from Settings
                paused = live.paused
                live, mode = make_live(cfg, kite, tg), cfg.get("strategy", "v6")
                live.paused = paused
                tg.send("Strategy now: " + ("Put/Call day" if mode == "regime" else "v6 pattern") + ". Paper trading only.")
            live.tick()
            swing_auto(cfg, kite, tg, swing_state)
            swing_early(cfg, kite, tg, swing_early_state)
            deals_auto(cfg, deals_state)
            news_auto(cfg, news_state)
            lt_auto(cfg, kite, tg, lt_state)
            tips_auto(cfg, kite, tips_state)
            intraday_auto(cfg, kite, intra_state)
            PRESSURE.tick(cfg, kite, tg, now())
            QUICK.tick(cfg, kite, tg, now())
            try:
                M17.tick(cfg, kite, tg, now())
            except Exception as e:  # never let the M17 paper book stop the other books
                traceback.print_exc()
                print("m17 tick failed:", e)
            try:
                FREV.tick(cfg, kite, tg, now())
            except Exception as e:  # never let this paper book stop the others
                traceback.print_exc()
                print("frev tick failed:", e)
            try:
                T88.tick(cfg, kite, tg, now())
            except Exception as e:  # never let the T88 paper book stop the other books
                traceback.print_exc()
                print("t88 tick failed:", e)
            try:
                DIP.tick(cfg, kite, tg, now())
            except Exception as e:  # never let the dip tracker stop the bot
                print("dip tick failed:", e)
            try:
                VIEW.tick(cfg, kite, tg, now())
            except Exception as e:  # never let the view-only chart stop the bot
                print("live view tick failed:", e)
            try:
                LIVE.tick(cfg, kite, tg, now())
            except Exception as e:  # never let the live chart stop the bot
                print("live chart tick failed:", e)
            try:
                MAN.tick(cfg, kite, tg, now())
            except Exception as e:  # never let the manual paper panel stop the bot
                print("manual panel tick failed:", e)
            try:
                FAV.tick(cfg, kite, tg, now())
            except Exception as e:  # never let the favtrade paper book stop the bot
                print("favtrade tick failed:", e)
            try:
                GREEKS_AUTO.tick(cfg, kite, tg, now())
            except Exception as e:  # never let the 15-min option alert stop the bot
                print("greeks alert failed:", e)
        except Exception as e:
            traceback.print_exc()
            if time.time() - last_err > 300:
                tg.send(f"TradeBot error (still running): {e}")
                last_err = time.time()
        time.sleep(max(1, cfg.get("live_poll_seconds", 5) - 2))


if __name__ == "__main__":
    main()
