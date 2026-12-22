"""Live chart: the NIFTY 1m/5m/15m/30m picture redrawn in place every few seconds, with paper Buy / Sell under it.

"Live" button (or /live): the good message first, then the chart picture. The picture is swapped in the same
message every chart_live seconds (default 5) for chart_live_min minutes (default 10), and for as long as a paper
position is open. History is re-fetched only every 30-180 s; in between the live NIFTY price moves the last candle.
Buttons under the picture: Buy CE / Buy PE (the good-alert strikes, paper only - manual.py's book),
Sell #N (live P&L on the button), Stop live / Live again. Your entries show as dotted lines on the 1m and 5m charts.
Runs 09:15-15:30 on weekdays. Settings: /set chart_live 5 | /set chart_live_min 10
"""
import datetime as dt
import os
import threading
import time

import chart
import greeks
import manual

HERE = os.path.dirname(os.path.abspath(__file__))
PIC = os.path.join(HERE, "data", "chart_live.png")
TFS = ["1m", "5m", "15m", "30m"]


def _every(cfg):
    return max(5, int((cfg or {}).get("chart_live", 5) or 5))


def _mins(cfg):
    return max(1, int((cfg or {}).get("chart_live_min", 10) or 10))


def market_open(now):
    return now.weekday() < 5 and dt.time(9, 15) <= now.time() <= dt.time(15, 30)


class Live:
    def __init__(self, man):
        self.man = man          # bot's manual.Engine (the paper book shared with the Trade panel)
        self.s = None           # dict(chat, msg, on, until, best, last, note, fails)
        self.busy = False
        self.pl = {}            # live P&L text messages: pid -> dict(chat, msg, head)
        self.pl_on = False

    # ---------- live P&L on the buy message itself ----------
    def _pl_text(self, head, p):
        px = p.get("bid") or p.get("last") or p["entry"]
        gross, ch, net = manual._pnl(p, px)
        pts = px - p["entry"]
        icon = "\U0001f7e2" if net >= 0 else "\U0001f534"
        return (f"{head}\n\n{icon} LIVE P&L: {manual._rs(net)} net  ({pts:+.2f} pts, {manual._rs(gross)} gross, Rs {ch:,.0f} charges)\n"
                f"Now {px:.2f} (bid) vs bought {p['entry']:.2f} | updated {dt.datetime.now():%H:%M:%S}")

    def track(self, cfg, kite, tg, chat, note, btn):
        """Send the buy reply and keep editing it with the live P&L every pl_every sec (default 1) until sold."""
        mid = tg.send_get_id(note, chat, inline=btn)
        if not (mid and btn and note.startswith("\u2705 PAPER BUY")):
            return
        pid = int(note.split("#", 1)[1].split(":", 1)[0])
        self.pl[pid] = dict(chat=chat, msg=mid, head=note, btn=btn)
        if self.pl_on:
            return
        self.pl_on = True

        def run():
            try:
                nxt = time.time()
                while self.pl:
                    nxt += max(1.0, float((cfg or {}).get("pl_every", 1)))   # steady beat: 1 sec = every second
                    time.sleep(max(0.05, nxt - time.time()))
                    nxt = max(nxt, time.time() - 1)
                    try:
                        if getattr(kite, "quote_busy", lambda: False)():
                            B = manual.load()   # a chart just fetched prices (and saved them in the book): use those
                        else:
                            B = self.man._refresh_prices(kite)
                    except Exception:   # Kite allows about 1 price call a second: skip this beat, try the next
                        continue
                    opn = {p["id"]: p for p in B["open"]}
                    for pid, m in list(self.pl.items()):
                        if pid in opn:
                            px = opn[pid].get("bid") or opn[pid].get("last")
                            if px == m.get("px") and time.time() - m.get("t", 0) < 5:
                                continue   # price did not move: no edit (Telegram limits edits to about 1 a second)
                            m["px"], m["t"] = px, time.time()
                            tg.edit(m["chat"], m["msg"], self._pl_text(m["head"], opn[pid]), inline=m["btn"])
                        else:   # sold: final result on the same message, no button
                            c = next((x for x in reversed(manual.load()["closed"]) if x["id"] == pid), None)
                            end = (f"\n\n\u2705 SOLD @ {c['exit']:.2f} -> {manual._rs(c['net'])} net [{c.get('why', '')}]" if c else "\n\nClosed.")
                            tg.edit(m["chat"], m["msg"], m["head"] + end)
                            self.pl.pop(pid, None)
            finally:
                self.pl_on = False
        threading.Thread(target=run, daemon=True).start()

    # ---------- start / stop ----------
    def buy_now(self, cfg, kite, tg, chat, sym, now):
        """Buy button under a good message / alert: paper-buy that contract, then open the Live chart (Sell is under it)."""
        if not kite.logged_in():
            tg.send("Kite is not logged in - send /login first.", chat)
            return
        note = self.man.buy(cfg, kite, sym[-2:], now, symbol=sym)
        with manual.LOCK:
            B = manual.load()
            if B.get("panel"):   # no separate Trade panel message any more - the live chart shows the trade
                B["panel"] = None
                manual.save(B)
        # FAST: confirm the paper order at once (text + its own Sell button) - the live chart picture is drawn after,
        # in the background (it fetches 4 timeframes, which took long). /set buy_live_chart false = no chart at all.
        ok = note.startswith("PAPER BUY")
        btn = None
        if ok:
            pid = note.split("#", 1)[1].split(":", 1)[0]
            btn = [[{"text": f"\U0001f4b0 Sell #{pid} now", "callback_data": f"tb:ps:{pid}"}]]
        chart_on = ok and (cfg or {}).get("buy_live_chart", False)   # default: NO chart, only the 1-sec P&L message
        self.track(cfg, kite, tg, chat, ("\u2705 " if ok else "") + note +
                   ("\n\U0001f4c8 Live chart with P&L coming below..." if chart_on else ""), btn)
        if not chart_on:
            return

        def bg():
            self.busy = True
            try:
                self.start(cfg, kite, tg, chat, now, good=False, note=note, force={sym[-2:]: dict(sym=sym, strike=int(sym[-7:-2]))})
            except Exception as e:
                print("live chart after buy failed:", type(e).__name__, e)
            finally:
                self.busy = False
        threading.Thread(target=bg, daemon=True).start()

    def quick_buy(self, cfg, kite, tg, chat, side, now):
        """Typed /ce or /pe: paper-buy the ATM contract at once, text reply with its own Sell button. No chart."""
        if not kite.logged_in():
            tg.send("Kite is not logged in - send /login first.", chat)
            return
        # FRESH good strike at the tap: the same scan as the good message (delta ~0.60, spread, volume, OI), done now.
        # Its live prices are used for the fill (no second price call). If the scan fails: ATM.
        sym, why, prices = None, "", None
        if (cfg or {}).get("buy_fresh_good", True):
            try:
                sc = greeks.scan(kite, now, cfg)
                o = max(sc["opts"][side], key=lambda x: x["score"])
                sym, prices = o["sym"], (sc["spot"], o["ltp"], o["bid"], o["ask"])
                why = f"good {side} right now: {o['label']}, delta {abs(o['delta']):.2f}"
            except Exception as e:
                why = f"ATM - good scan failed ({type(e).__name__})"
        else:
            why = "ATM"
        note = self.man.buy(cfg, kite, side, now, symbol=sym, prices=prices)
        if note.startswith("PAPER BUY"):
            note += f"\n({why})"
        btn = None
        if note.startswith("PAPER BUY"):
            pid = note.split("#", 1)[1].split(":", 1)[0]
            btn = [[{"text": f"\U0001f4b0 Sell #{pid} now", "callback_data": f"tb:ps:{pid}"}]]
            note = "\u2705 " + note
        self.track(cfg, kite, tg, chat, note, btn)

    def quick_sell(self, cfg, kite, tg, chat, pid, now):
        """Sell button under the instant buy confirmation: paper-sell that position at once (text reply)."""
        if not kite.logged_in():
            tg.send("Kite is not logged in - send /login first.", chat)
            return
        if not any(str(p["id"]) == str(pid) for p in manual.load()["open"]):
            tg.send(f"Paper position #{pid} is already closed.", chat)
            return
        tg.send("\u2705 " + self.man.sell(kite, int(pid), now), chat)
        s = self.s
        if s and s.get("on"):
            s["last"] = 0   # live chart picture updates its buttons / P&L

    def start(self, cfg, kite, tg, chat, now, good=True, note="", force=None):
        if not kite.logged_in():
            tg.send("Kite is not logged in - send /login first.", chat)
            return
        if not chart.ready():
            tg.send("Installing the chart library (matplotlib) on this PC - try again in a minute.", chat)
            return
        if self.s and self.s.get("on"):
            self.stop(tg, "Live moved to the new chart below.")
        if good:
            try:
                txt = greeks.compact(kite, now, cfg, manual=True)
                if txt:
                    tg.send(txt, chat)
            except Exception as e:
                print("live: good text failed:", e)
        best = {sd: dict(v) for sd, v in greeks.LAST_BEST.items()}
        best.update(force or {})
        on = market_open(now)
        self.s = dict(chat=chat, msg=None, on=on, until=time.time() + _mins(cfg) * 60, best=best, last=time.time(),
                      note=note, note_t=time.time(), fails=0)
        try:
            path, cap = self._draw(cfg, kite, now)
        except Exception as e:
            self.s = None
            tg.send(f"Live chart failed: {type(e).__name__}: {e}", chat)
            return
        if not on:
            cap = "Market closed - the live chart runs 09:15-15:30 on weekdays.\n" + cap
        self.s["msg"] = tg.send_photo_get_id(path, cap, chat, inline=self.buttons())
        if not self.s["msg"]:
            self.s = None
            tg.send("Live chart picture could not be sent to Telegram - tap Live again (details in the bot window).", chat)

    def stop(self, tg, why="Live stopped."):
        s = self.s
        if not s or not s.get("msg"):
            return
        s["on"] = False
        tg.edit_caption(s["chat"], s["msg"], (s.get("note") + "\n" if s.get("note") else "") + why +
                        " Tap Live again to restart.", inline=self.buttons())

    def again(self, cfg, tg):
        if self.s:
            self.s.update(on=True, until=time.time() + _mins(cfg) * 60, last=0, fails=0)

    # ---------- buttons (tb:lv:...) ----------
    def on_button(self, cfg, kite, tg, chat, msg_id, act, now):
        s = self.s
        if not s or s.get("msg") != msg_id:
            tg.send("That live chart has ended - tap Live for a new one.", chat)
            return
        s["note_t"] = time.time()
        if act[0] == "buy":
            b = s["best"].get(act[1])
            s["note"] = self.man.buy(cfg, kite, act[1], now, symbol=b["sym"] if b else None)
            if s["note"].startswith("PAPER BUY"):   # instant reply that keeps showing the live P&L
                pid = s["note"].split("#", 1)[1].split(":", 1)[0]
                self.track(cfg, kite, tg, chat, "\u2705 " + s["note"],
                           [[{"text": f"\U0001f4b0 Sell #{pid} now", "callback_data": f"tb:ps:{pid}"}]])
            else:
                tg.send(s["note"], chat)
            if not s["on"] and market_open(now):
                self.again(cfg, tg)
        elif act[0] == "sell":
            s["note"] = self.man.sell(kite, None if act[1] == "all" else int(act[1]), now)
            if manual.load()["open"]:
                tg.send("\u2705 " + s["note"], chat)   # instant reply (chart updates on its next redraw)
            if not manual.load()["open"]:
                s["on"] = False
                sold, s["note"] = s["note"], ""
                try:
                    _, cap = self._draw(cfg, kite, now, picture=False)
                except Exception:
                    cap = ""
                tg.edit_caption(chat, msg_id, "\u2705 " + sold + "\nLive chart stopped." + ("\n" + cap if cap else ""),
                                inline=self.buttons())
                return
        elif act[0] == "stop":
            self.stop(tg)
            return
        elif act[0] == "again":
            if not market_open(now):
                tg.send("Market closed - the live chart runs 09:15-15:30 on weekdays.", chat)
                return
            self.again(cfg, tg)
        s["last"] = 0   # redraw now

    def buttons(self):
        s = self.s or {}
        best = s.get("best") or {}
        row = []
        for sd, icon in (("CE", "\U0001f7e2"), ("PE", "\U0001f534")):
            b = best.get(sd)
            row.append({"text": f"{icon} Buy {sd} " + (str(b["strike"]) if b else "ATM"), "callback_data": f"tb:lv:buy:{sd}"})
        rows = [row]
        B = manual.load()
        for p in B["open"][:4]:
            net = manual._pnl(p, p.get("bid") or p.get("last") or p["entry"])[2]
            rows.append([{"text": f"\U0001f4b0 Sell #{p['id']} {p['side']} {p['strike']} ({manual._rs(net)})",
                          "callback_data": f"tb:lv:sell:{p['id']}"}])
        if len(B["open"]) > 1:
            rows.append([{"text": "Sell all", "callback_data": "tb:lv:sell:all"}])
        rows.append([{"text": "\u23f9 Stop live", "callback_data": "tb:lv:stop"} if s.get("on") else
                     {"text": "\u25b6\ufe0f Live again", "callback_data": "tb:lv:again"}])
        return rows

    # ---------- drawing ----------
    def _draw(self, cfg, kite, now, picture=True):
        """Fetch live prices, update the paper book's last prices, draw the picture; return (path, caption)."""
        s = self.s
        B = manual.load()
        syms = list(dict.fromkeys([b["sym"] for b in s["best"].values()] + [p["symbol"] for p in B["open"]]))
        q = kite.kc.quote(["NSE:NIFTY 50"] + ["NFO:" + x for x in syms])
        spot = float((q.get("NSE:NIFTY 50") or {}).get("last_price") or 0) or None

        def px(sym):
            x = q.get("NFO:" + sym) or {}
            ltp = float(x.get("last_price") or 0)
            d = x.get("depth") or {}
            return ltp, float(((d.get("buy") or [{}])[0]).get("price") or 0) or ltp

        if B["open"]:
            B = manual.update_prices({p["symbol"]: px(p["symbol"]) for p in B["open"]})
        top = (f"\U0001f7e2 LIVE {now:%H:%M:%S} - redraws every {_every(cfg)} sec" +
               (" (while your trade is open)" if B["open"] else f" (till {now + dt.timedelta(seconds=max(0, s['until'] - time.time())):%H:%M})")
               if s["on"] else f"Chart {now:%d %b %H:%M:%S}")
        parts = [f"NIFTY {spot:,.1f}" if spot else "NIFTY"]
        for sd in ("CE", "PE"):
            b = s["best"].get(sd)
            if b:
                ltp = px(b["sym"])[0]
                parts.append(f"{sd} {b['strike']} Rs {ltp:.1f}" if ltp else f"{sd} {b['strike']}")
        lines = [top, " | ".join(parts)]
        tot = 0.0
        for p in B["open"][:4]:
            last = p.get("last") or p["entry"]
            gross, ch, net = manual._pnl(p, p.get("bid") or last)
            tot += net
            lines.append(f"OPEN #{p['id']} {p['side']} {p['strike']} {p['qty']} qty: {p['entry']:.2f} \u2192 {last:.2f} "
                         f"({last - p['entry']:+.2f})\n{manual._rs(gross)} gross | {manual._rs(net)} net")
        today = now.strftime("%Y-%m-%d")
        done = [c for c in B["closed"] if str(c["exit_time"]).startswith(today)]
        if done:
            dn = sum(c["net"] for c in done)
            tot += dn
            lines.append(f"Booked today: {manual._rs(dn)} net from {len(done)} trade(s)")
        if B["open"] or done:
            lines.append(f"Day total: {manual._rs(tot)} net | all out {manual.g(cfg, 'man_flat')}")
        if not B["open"]:
            lines.append("No open position - tap Buy (paper only)")
        else:
            lines.append("Paper only - no real order")
        if s.get("note") and time.time() - s.get("note_t", 0) > 120:   # the last Buy/Sell result shows for 2 minutes
            s["note"] = ""
        if s.get("note"):
            lines.insert(0, s["note"])
        cap = "\n".join(lines)
        if not picture:
            return None, cap
        marks = [(p["spot"], f"BUY #{p['id']} {p['side']} @ NIFTY {p['spot']:,.1f}") for p in B["open"] if p.get("spot")]
        path = chart.render(kite, now, cfg, TFS, path=PIC, live_px=spot if s["on"] else None, marks=marks)
        return path, cap

    # ---------- every loop ----------
    def tick(self, cfg, kite, tg, now):
        s = self.s
        if not s or not s.get("on") or not s.get("msg") or self.busy:
            return
        if time.time() - s["last"] < _every(cfg):
            return
        if not market_open(now) or not kite.logged_in():
            self.stop(tg, "Market closed - live chart stopped." if kite.logged_in() else "Kite logged out - live chart stopped.")
            return
        if time.time() > s["until"] and not manual.load()["open"]:
            self.stop(tg, f"Live chart stopped after {_mins(cfg)} min.")
            return
        s["last"] = time.time()
        self.busy = True
        threading.Thread(target=self._refresh, args=(cfg, kite, tg, now), daemon=True).start()

    def _refresh(self, cfg, kite, tg, now):
        s = self.s
        try:
            path, cap = self._draw(cfg, kite, now)
            if self.s is not s or not s.get("on"):
                return
            r = tg.edit_photo(s["chat"], s["msg"], path, cap, inline=self.buttons())
            if r.get("ok") or "not modified" in str(r.get("description", "")):
                s["fails"] = 0
            elif r.get("error_code") == 429:   # Telegram: too many edits - wait as told
                s["last"] = time.time() + int((r.get("parameters") or {}).get("retry_after", 10))
            elif "not found" in str(r.get("description", "")):   # the message was deleted
                s["on"] = False
            else:
                s["fails"] += 1
                print("live chart edit:", r)
        except Exception as e:
            s["fails"] += 1
            print("live chart failed:", type(e).__name__, e)
        finally:
            self.busy = False
            if s.get("fails", 0) >= 3 and s.get("on"):
                self.stop(tg, "Live chart stopped (3 errors in a row).")


class View:
    """View-only live chart in a separate Telegram group (setting live_view_chat = the group's chat id).
    Weekdays 09:15-15:30, TWO pictures in that group, no buttons, new pictures each day:
      1) NIFTY 1m/5m/15m/30m normal candles (+ range-bar boxes, UP/DOWN lines, CPR), redrawn every live_view_every sec (5)
      2) NIFTY Kite-style RANGE-BAR charts 1m/5m/15m/30m (CPR the Kite range-chart way), every live_view_range_every sec (30;
         0 = off)
    /view on | off | status from the main chat. Telegram allows about 20 messages a minute in a group:
    every 5 sec + every 30 sec = 14 a minute."""
    PIC = os.path.join(HERE, "data", "chart_view.png")
    PIC2 = os.path.join(HERE, "data", "chart_view_range.png")

    def __init__(self):
        self.msg = None
        self.msg2 = None        # second picture: the range-bar charts
        self.last2 = 0.0
        self.day = None
        self.closed = True
        self.off = False
        self.busy = False
        self.last = 0.0
        self.fails = 0
        self.link = None
        self.back = None
        self.save = None   # bot sets this: save(cfg, key, value) -> writes config.json

    @staticmethod
    def chat(cfg):
        return str((cfg or {}).get("live_view_chat") or "").strip()

    def status(self, cfg):
        c = self.chat(cfg)
        if not c:
            return ("View-only live chart group is not set.\n1) Make a Telegram group (e.g. 'SK Live Charts') and add this bot.\n"
                    "2) Type /start in that group - the bot replies with the group's chat id.\n3) Here, send: /set live_view_chat <that id>")
        return (f"View-only live chart group: {c}\nState: " + ("OFF (send /view on)" if self.off else "ON - runs 09:15-15:30 on weekdays") +
                f"\nRedraw every {max(5, int((cfg or {}).get('live_view_every', 5) or 5))} sec.")

    def _migrated(self, cfg, r):
        """Telegram upgraded the group to a supergroup: switch to the new chat id and save it."""
        new = ((r or {}).get("parameters") or {}).get("migrate_to_chat_id")
        if not new:
            return False
        print("live view group moved to", new)
        if self.save:
            self.save(cfg, "live_view_chat", str(new))
        else:
            cfg["live_view_chat"] = str(new)
        self.msg, self.msg2, self.link = None, None, None
        return True

    def tick(self, cfg, kite, tg, now):
        c = self.chat(cfg)
        if not c or self.off or self.busy:
            return
        if not market_open(now) or not kite.logged_in():
            if self.msg and not self.closed:
                why = " (market closed)" if kite.logged_in() else " (Kite logged out - send /login in the main chat)"
                tg.edit_caption(c, self.msg, f"NIFTY 1m 5m 15m 30m - live view stopped {now:%H:%M}" + why, inline=self.back)
                if self.msg2:
                    tg.edit_caption(c, self.msg2, f"NIFTY range bars 1m 5m 15m 30m - live view stopped {now:%H:%M}" + why,
                                    inline=self.back)
                self.closed = True
            return
        if self.day != now.date():
            self.msg, self.msg2, self.day = None, None, now.date()
        self.closed = False
        if time.time() - self.last < max(5, int(cfg.get("live_view_every", 5) or 5)):
            return
        self.last = time.time()
        self.busy = True
        threading.Thread(target=self._refresh, args=(cfg, kite, tg, now, c), daemon=True).start()

    def _refresh(self, cfg, kite, tg, now, c):
        try:
            spot = float(kite.kc.ltp(["NSE:NIFTY 50"])["NSE:NIFTY 50"]["last_price"])
            path = chart.render(kite, now, cfg, TFS, path=self.PIC, live_px=spot, ranges=True)
            cap = f"\U0001f7e2 LIVE NIFTY {spot:,.2f} | 1m 5m 15m 30m | {now:%H:%M:%S} - redraws every {max(5, int(cfg.get('live_view_every', 5) or 5))} sec"
            u = tg.username() if hasattr(tg, "username") else None
            back = self.back = [[{"text": "\u2b05\ufe0f Back to TradeBot", "url": f"https://t.me/{u}"}]] if u else None   # link only
            if not self.msg:
                self.msg = tg.send_photo_get_id(path, cap, c, inline=back)
                self.fails = 0 if self.msg else self.fails + 1
                if not self.msg:
                    self._migrated(cfg, getattr(tg, "last_error", None))
                return
            r = tg.edit_photo(c, self.msg, path, cap, inline=back)
            if self._migrated(cfg, r):
                return
            if r.get("ok") or "not modified" in str(r.get("description", "")):
                self.fails = 0
            elif r.get("error_code") == 429:
                self.last = time.time() + int((r.get("parameters") or {}).get("retry_after", 10))
            elif "not found" in str(r.get("description", "")):   # picture deleted: send a new one next time
                self.msg = None
            else:
                self.fails += 1
                print("live view edit:", r)
            self._refresh_ranges(cfg, kite, tg, now, c, spot, back)
        except Exception as e:
            self.fails += 1
            print("live view failed:", type(e).__name__, e)
        finally:
            if self.fails >= 5:
                self.last = time.time() + 60   # back off a minute after repeated errors
                self.fails = 0
            self.busy = False

    def _refresh_ranges(self, cfg, kite, tg, now, c, spot, back):
        """Second picture in the group: the Kite-style range-bar charts (1m 5m 15m 30m), every live_view_range_every sec."""
        every = int((cfg or {}).get("live_view_range_every", 30) or 0)
        if every <= 0 or time.time() - self.last2 < max(15, every):
            return
        self.last2 = time.time()
        try:
            path = chart.render(kite, now, cfg, chart.RANGES, path=self.PIC2, live_px=spot)
        except ValueError as e:   # e.g. not enough range bars yet early in the morning
            print("live view ranges:", e)
            return
        cap = (f"\U0001f4ca LIVE NIFTY RANGE BARS (Kite 1m 5m 15m 30m) {spot:,.2f} | {now:%H:%M:%S} - redraws every "
               f"{max(15, every)} sec | CPR = Kite range-chart way")
        if not self.msg2:
            self.msg2 = tg.send_photo_get_id(path, cap, c, inline=back)
            return
        r = tg.edit_photo(c, self.msg2, path, cap, inline=back)
        if r.get("error_code") == 429:
            self.last2 = time.time() + int((r.get("parameters") or {}).get("retry_after", 10))
        elif "not found" in str(r.get("description", "")):
            self.msg2 = None
