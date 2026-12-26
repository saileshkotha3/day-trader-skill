"""Real-time NIFTY chart in your browser / inside Telegram, from anywhere (paper only, view-only page).

How it works
  1. Kite's live data stream (WebSocket, KiteTicker) pushes every NIFTY tick to the bot - several a second,
     and it does not use the 1-price-call-a-second limit. Ticks of your open paper trades come the same way.
  2. The bot serves a small web page on this PC (http://127.0.0.1:<web_port>, default 8050) that draws
     1m / 5m / 15m / 30m candles, EMA 9 / 21, Bollinger (20, 2), today's CPR + yesterday's high/low, your open
     paper trades (entry line + live net P&L). The page gets each tick at once (Server-Sent Events).
  3. Away from home: a free Cloudflare quick tunnel (cloudflared, downloaded once into data/) gives the page a
     secure https://....trycloudflare.com address. The address changes each time the bot starts, and a secret key
     (new at each start) is part of it, so only someone with your Telegram link can open it.
  4. Telegram: 📊 Web chart button / /web -> a button that opens the live chart inside Telegram (or the browser).

Good alerts pop up on the page at the alert times (instead of Telegram while the page is open, setting
web_alerts_only), with paper Buy CE / Buy PE; open paper trades show live P&L and a Sell button (paper only).
Settings: web_chart (true), web_port (8050), web_mode (auto = Tailscale if installed, else Cloudflare | tailscale |
cloudflare), web_tunnel (true), web_alerts_only (true).
"""
import calendar
import datetime as dt
import json
import os
import platform
import queue
import re
import secrets
import subprocess
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import manual

NIFTY = 256265
HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
CF_URL = {"Windows": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe",
          "Linux": "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"}


def _ts(t):
    """IST wall-clock datetime -> seconds, shown as-is by the chart (no timezone shift)."""
    return calendar.timegm(t.timetuple())


class Feed:
    """Live prices from Kite's WebSocket. Falls back to 1-sec price calls when the stream is down."""

    def __init__(self):
        self.px = {}            # token -> dict(ltp, bid, t)
        self.subs = set()
        self.ticker = None
        self.token = None       # access token the stream was opened with
        self.last_tick = 0.0
        self.listeners = []     # queues of the open pages
        self.lock = threading.Lock()

    def fresh(self, token, sec=3):
        x = self.px.get(token)
        return x if x and time.time() - x["t"] < sec else None

    def _push(self, ev):
        for q in list(self.listeners):
            try:
                q.put_nowait(ev)
            except queue.Full:
                pass

    def _on_ticks(self, ws, ticks):
        now = time.time()
        self.last_tick = now
        for k in ticks:
            tok = k.get("instrument_token")
            ltp = float(k.get("last_price") or 0)
            if not ltp:
                continue
            d = k.get("depth") or {}
            bid = float(((d.get("buy") or [{}])[0] or {}).get("price") or 0) or ltp
            self.px[tok] = dict(ltp=ltp, bid=bid, t=now, vol=k.get("volume_traded"))
        self._push("tick")

    def _on_connect(self, ws, resp):
        toks = list(self.subs | {NIFTY})
        ws.subscribe(toks)
        ws.set_mode(ws.MODE_FULL, toks)

    def ensure(self, kite, tokens):
        """(Re)open the stream when needed (new day's login) and subscribe the wanted tokens."""
        want = set(tokens) | {NIFTY}
        acc = getattr(kite.kc, "access_token", None)
        if not acc:
            return
        if self.ticker is None or acc != self.token:
            try:
                from kiteconnect import KiteTicker
            except ImportError:
                return
            if self.ticker is not None:
                try:
                    self.ticker.close()
                except Exception:
                    pass
            self.subs = want
            t = KiteTicker(kite.cfg["kite_api_key"], acc)
            t.on_ticks = self._on_ticks
            t.on_connect = self._on_connect
            self.ticker, self.token = t, acc
            try:
                t.connect(threaded=True)
            except Exception as e:
                print("web chart: live stream failed:", e)
                self.ticker = None
            return
        new = want - self.subs
        if new and self.ticker is not None:
            try:
                self.ticker.subscribe(list(new))
                self.ticker.set_mode(self.ticker.MODE_FULL, list(new))
                self.subs |= new
            except Exception:
                pass

    def poll(self, kite, syms):
        """Stream silent for 5 sec: one price call (only if nothing else just asked Kite)."""
        if time.time() - self.last_tick < 5 or getattr(kite, "quote_busy", lambda: False)():
            return
        try:
            keys = ["NSE:NIFTY 50"] + ["NFO:" + s for s in syms.values()]
            q = kite.kc.quote(keys)
        except Exception:
            return
        now = time.time()
        for key, x in q.items():
            tok = x.get("instrument_token") or (NIFTY if key == "NSE:NIFTY 50" else None)
            ltp = float(x.get("last_price") or 0)
            if tok and ltp:
                d = x.get("depth") or {}
                self.px[tok] = dict(ltp=ltp, bid=float(((d.get("buy") or [{}])[0] or {}).get("price") or 0) or ltp, t=now)
        self._push("tick")


FEED = Feed()


class Web:
    def __init__(self):
        self.key = self._load_key()
        self.url = None         # public https address (tunnel)
        self.started = False
        self.seed = None        # dict(candles, cpr, day)
        self.seed_t = 0.0
        self.minutes = {}       # minute ts -> [o, h, l, c] built from ticks today
        self.tokens = {}        # paper symbol -> instrument token
        self.cf = None
        self.err = ""
        self.fut = None
        self.alert = None       # last good alert shown as a pop-up: dict(id, time, text, best)
        self.man = self.tg = self.cfg = None
        self.fail = ""
        self.diag = ""
        self.metrics = None     # cloudflared metrics server host:port (its /ready page)

    # ---------- data ----------
    def _seed(self, kite, now):
        if self.seed and time.time() - self.seed_t < 60:
            return self.seed
        c = kite.candles(NIFTY, now - dt.timedelta(days=10), now)   # enough 30m bars for Bollinger 20
        cpr = None
        try:
            d = kite.candles(NIFTY, now - dt.timedelta(days=10), now, "day")
            import rangebar
            v = rangebar.cpr(d, now.date())
            prev = d[d.index.date < now.date()]
            if v:
                cpr = dict(tc=round(v[0], 2), p=round(v[1], 2), bc=round(v[2], 2), pdh=float(prev.iloc[-1]["high"]),
                           pdl=float(prev.iloc[-1]["low"]), pdc=float(prev.iloc[-1]["close"]))
        except Exception as e:
            print("web chart: CPR failed:", e)
        rows = [[_ts(t), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])] for t, r in c.iterrows()]
        self.seed, self.seed_t = dict(candles=rows, cpr=cpr), time.time()
        return self.seed

    def _trades(self, kite):
        out = []
        B = manual.load()
        for p in B["open"]:
            tok = self.tokens.get(p["symbol"])
            if tok is None:
                try:
                    inst = kite.instruments()
                    r = inst[inst["tradingsymbol"] == p["symbol"]]
                    tok = int(r.iloc[0]["instrument_token"]) if len(r) else 0
                except Exception:
                    tok = 0
                self.tokens[p["symbol"]] = tok
            x = FEED.fresh(tok, 10) if tok else None
            px = (x["bid"] if x else None) or p.get("bid") or p.get("last") or p["entry"]
            net = manual._pnl(p, px)[2]
            out.append(dict(id=p["id"], sym=p["symbol"], side=p["side"], entry=p["entry"], qty=p["qty"],
                            px=round(px, 2), net=round(net), spot=p.get("spot")))
        return out

    def snapshot(self, kite):
        now = dt.datetime.now()
        s = dict(self._seed(kite, now))
        n = FEED.fresh(NIFTY, 10)
        s["spot"] = n["ltp"] if n else (s["candles"][-1][4] if s["candles"] else None)
        s["trades"] = self._trades(kite)
        s["time"] = now.strftime("%H:%M:%S")
        s["alert"] = self.alert
        return s

    # ---------- good alert pop-up + paper Buy / Sell from the page ----------
    def viewing(self):
        """True while the chart page is open somewhere (its live connection is up)."""
        return bool(FEED.listeners)

    def post_alert(self, text, best, now):
        self.alert = dict(id=int(time.time() * 1000), time=now.strftime("%H:%M"), text=text,
                          best={sd: dict(sym=b["sym"], strike=b["strike"], px=b.get("px")) for sd, b in (best or {}).items()})
        FEED._push("alert")

    def good_now(self, kite):
        import greeks
        now = dt.datetime.now()
        txt = greeks.compact(kite, now, self.cfg, manual=True)
        if txt:
            self.post_alert(txt, greeks.LAST_BEST, now)
        return txt

    def buy(self, kite, side, sym):
        """Paper buy from the page: the alert's contract, or (no alert contract) the good one worked out now."""
        import greeks
        now = dt.datetime.now()
        prices = None
        if not sym:
            try:
                sc = greeks.scan(kite, now, self.cfg)
                o = max(sc["opts"][side], key=lambda x: x["score"])
                sym, prices = o["sym"], (sc["spot"], o["ltp"], o["bid"], o["ask"])
            except Exception:
                sym = None
        note = self.man.buy(self.cfg, kite, side, now, symbol=sym, prices=prices)
        self._trades(kite)
        FEED.ensure(kite, [t for t in self.tokens.values() if t])
        if self.tg and note.startswith("PAPER BUY"):
            self.tg.send("\u2705 " + note + "\n(bought on the live web chart - P&L and Sell are there)")
        FEED._push("trade")
        return note

    def sell(self, kite, pid):
        note = self.man.sell(kite, pid, dt.datetime.now(), why="Sell on web chart")
        if self.tg and "PAPER SELL" in note:
            self.tg.send("\u2705 " + note)
        FEED._push("trade")
        return note

    def tick(self, kite):
        n = FEED.fresh(NIFTY, 10)
        now = dt.datetime.now()
        return dict(spot=n["ltp"] if n else None, t=_ts(now), time=now.strftime("%H:%M:%S"), trades=self._trades(kite),
                    alert=self.alert)

    # ---------- web server ----------
    def _server(self, cfg, kite):
        web = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _ok(self, body, ctype):
                b = body.encode() if isinstance(body, str) else body
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_POST(self):
                u = urlparse(self.path)
                q = parse_qs(u.query)
                if q.get("k", [""])[0] != web.key:
                    self.send_response(403)
                    self.end_headers()
                    return
                if u.path == "/openpc":   # 🖥 icon on the pages: open this page in the PC's browser
                    err = open_on_pc(q.get("page", ["chart"])[0])
                    return self._ok(json.dumps({"ok": not err, "msg": err or "Opened on your PC"}), "application/json")
                if u.path == "/appcmd":   # 369Krishna app buttons: 🔄 Update runs the bot's /update (Telegram shows progress)
                    c = q.get("c", [""])[0]
                    if c == "update" and getattr(web, "post_cmd", None):
                        web.post_cmd("/update")
                        return self._ok(json.dumps({"msg": "Updating - the bot restarts in about a minute. Reopen the app after that."}), "application/json")
                    return self._ok(json.dumps({"msg": "Not available"}), "application/json")
                if u.path in ("/pinset", "/pincheck"):   # 🔢 app PIN (hash kept on the PC; 5 wrong = wait 5 min)
                    import hashlib
                    path = os.path.join(DATA, "app_pin.json")
                    try:
                        with open(path) as f:
                            P = json.load(f)
                    except (OSError, ValueError):
                        P = {}
                    H = lambda pin: hashlib.sha256((P.get("salt", "") + pin).encode()).hexdigest()
                    pin = q.get("pin", [""])[0]
                    if time.time() < P.get("wait", 0):
                        return self._ok(json.dumps({"ok": False, "msg": "Too many wrong PINs - wait 5 minutes"}), "application/json")
                    if u.path == "/pincheck" or (P.get("hash") and u.path == "/pinset"):
                        good = bool(P.get("hash")) and H(pin) == P["hash"]
                        if not good:
                            P["bad"] = P.get("bad", 0) + 1
                            if P["bad"] >= 5:
                                P["wait"], P["bad"] = time.time() + 300, 0
                            with open(path, "w") as f:
                                json.dump(P, f)
                            return self._ok(json.dumps({"ok": False, "msg": "Wrong PIN"}), "application/json")
                        P["bad"] = 0
                    if u.path == "/pinset":
                        new = q.get("new", [""])[0]
                        if new and not (new.isdigit() and len(new) == 4):
                            return self._ok(json.dumps({"ok": False, "msg": "PIN must be 4 digits"}), "application/json")
                        P["salt"] = secrets.token_hex(8)
                        P["hash"] = hashlib.sha256((P["salt"] + new).encode()).hexdigest() if new else ""
                    with open(path, "w") as f:
                        json.dump(P, f)
                    return self._ok(json.dumps({"ok": True}), "application/json")
                if u.path == "/bio":   # 👆 fingerprint lock on/off for the phone app (credential id kept on the PC)
                    path = os.path.join(DATA, "app_bio.json")
                    cid = q.get("id", [""])[0]
                    with open(path, "w") as f:
                        json.dump({"on": bool(cid), "id": cid}, f)
                    return self._ok(json.dumps({"ok": True}), "application/json")
                if u.path in ("/nlreq", "/nlotp"):   # 🌙 lock page: request the guardian OTP / unlock
                    import nightlock
                    if u.path == "/nlreq":
                        return self._ok(json.dumps({"msg": nightlock.request(web.cfg)}), "application/json")
                    ok, msg = nightlock.check(web.cfg, q.get("code", [""])[0])
                    return self._ok(json.dumps({"ok": ok, "msg": msg}), "application/json")
                import nightlock as _nl
                if _nl.is_locked():
                    return self._ok(json.dumps({"msg": "Locked for the night"}), "application/json")
                if u.path == "/sharesend":   # 🔒 Modules page: send this list to a viewer, forward-protected
                    import viewers
                    n = int(self.headers.get("Content-Length") or 0)
                    text = self.rfile.read(n).decode("utf-8", "replace") if n else ""
                    sent = viewers.send(web.cfg, text, q.get("to", ["all"])[0], kite if kite.logged_in() else None) if text.strip() else []
                    return self._ok(json.dumps({"ok": bool(sent), "msg": ("Sent to " + ", ".join(sent)) if sent else "Nothing sent"}),
                                    "application/json")
                if u.path == "/mread":   # Modules page: this module's messages are read now
                    try:
                        import inbox
                        inbox.read(web.cfg, q.get("m", [""])[0])
                    except Exception as e:
                        print("mread:", e)
                    return self._ok("{}", "application/json")
                try:
                    if web.man is None:
                        raise RuntimeError("paper book not connected")
                    if u.path == "/buy":
                        side = q.get("side", ["CE"])[0].upper()
                        msg = web.buy(kite, "PE" if side == "PE" else "CE", q.get("sym", [""])[0] or None)
                    elif u.path == "/sell":
                        pid = q.get("id", ["all"])[0]
                        msg = web.sell(kite, None if pid == "all" else int(pid))
                    elif u.path == "/good":
                        msg = web.good_now(kite) or "No good options right now."
                    else:
                        msg = "unknown"
                except Exception as e:
                    msg = f"Failed: {type(e).__name__}: {e}"
                self._ok(json.dumps(dict(msg=msg)), "application/json")

            def do_GET(self):
                u = urlparse(self.path)
                if u.path in ("/sw.js", "/icon-192.png", "/icon-512.png", "/icon-maskable.png", "/open.mp3"):   # 📲 phone app files (no data)
                    with open(os.path.join(HERE, "static", u.path[1:]), "rb") as f:
                        body = f.read()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/javascript" if u.path.endswith(".js") else "audio/mpeg" if u.path.endswith(".mp3") else "image/png")
                    self.send_header("Content-Length", str(len(body)))
                    if u.path == "/sw.js":
                        self.send_header("Service-Worker-Allowed", "/")
                        self.send_header("Cache-Control", "no-cache")
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if parse_qs(u.query).get("k", [""])[0] != web.key:
                    self.send_response(403)
                    self.end_headers()
                    return
                import nightlock as _nl
                if _nl.is_locked():   # 🌙 every page shows the lock screen; data stays closed
                    if u.path in ("/", "/app", "/m", "/d"):
                        return self._ok(_nl.page(), "text/html; charset=utf-8")
                    return self._ok(json.dumps({"error": "locked for the night"}), "application/json")
                if u.path == "/":
                    with open(os.path.join(HERE, "webchart.html"), encoding="utf-8") as f:
                        self._ok(f.read(), "text/html; charset=utf-8")
                elif u.path == "/app":   # one app: Home dashboard + live chart + Modules + My day (chart first in market hours)
                    with open(os.path.join(HERE, "app.html"), encoding="utf-8") as f:
                        self._ok(f.read().replace("<title>TradeBot</title>", (
                            '<title>369Krishna</title><link rel="manifest" href="/manifest.json?k=%s">'
                            '<meta name="theme-color" content="#131722"><link rel="apple-touch-icon" href="/icon-192.png">'
                            '<meta name="mobile-web-app-capable" content="yes"><meta name="apple-mobile-web-app-capable" content="yes">'
                        ) % web.key, 1), "text/html; charset=utf-8")
                elif u.path == "/appinfo":   # app: Kite login link + fingerprint state
                    try:
                        with open(os.path.join(DATA, "app_bio.json")) as f:
                            bio = json.load(f)
                    except (OSError, ValueError):
                        bio = {"on": False, "id": ""}
                    url = ""
                    try:
                        url = web.kite.login_url() if web.kite else ""
                    except Exception:
                        pass
                    li = False
                    try:
                        li = bool(web.kite and web.kite.logged_in())
                    except Exception:
                        pass
                    try:
                        with open(os.path.join(DATA, "app_pin.json")) as f:
                            pin_on = bool(json.load(f).get("hash"))
                    except (OSError, ValueError):
                        pin_on = False
                    self._ok(json.dumps({"bio": bio, "pin": pin_on, "kite_url": url, "kite_ok": li}), "application/json")
                elif u.path == "/manifest.json":   # 📲 makes /app installable as a phone app (own icon, full screen)
                    self._ok(json.dumps({
                        "name": "369Krishna", "short_name": "369Krishna", "id": "/app",
                        "start_url": "/app?k=" + web.key, "scope": "/", "display": "standalone",
                        "background_color": "#1565c0", "theme_color": "#1565c0",
                        "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                                  {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png"},
                                  {"src": "/icon-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}]}),
                        "application/manifest+json")
                elif u.path == "/d":   # 📒 My day: one day's chart with your paper trades
                    with open(os.path.join(HERE, "day.html"), encoding="utf-8") as f:
                        self._ok(f.read(), "text/html; charset=utf-8")
                elif u.path == "/daydata":
                    try:
                        import daytrades
                        qs = parse_qs(u.query)
                        out = daytrades.data(kite, qs.get("d", [""])[0] or None, qs.get("iv", ["1"])[0])
                    except Exception as e:
                        out = dict(error=f"{type(e).__name__}: {e}")
                    self._ok(json.dumps(out, default=str), "application/json")
                elif u.path == "/sr.js":
                    with open(os.path.join(HERE, "sr.js"), encoding="utf-8") as f:
                        self._ok(f.read(), "application/javascript; charset=utf-8")
                elif u.path == "/m":
                    with open(os.path.join(HERE, "modules.html"), encoding="utf-8") as f:
                        self._ok(f.read(), "text/html; charset=utf-8")
                elif u.path == "/viewers":
                    import viewers
                    self._ok(json.dumps([[c, v["name"]] for c, v in viewers.load()["viewers"].items()]), "application/json")
                elif u.path == "/names":   # share search list (NIFTY 500 symbols + names)
                    try:
                        import brief
                        N = brief.names()
                        out = sorted([k, v] for k, v in N.items() if not k.startswith("_"))
                    except Exception:
                        out = []
                    self._ok(json.dumps(out), "application/json")
                elif u.path in ("/mdata", "/stock", "/bars"):
                    try:
                        import modpage
                        qs = parse_qs(u.query)
                        g = lambda k, d="": qs.get(k, [d])[0]
                        out = (modpage.data(kite) if u.path == "/mdata" else
                               modpage.stock(kite, g("s")) if u.path == "/stock" else
                               modpage.chart(kite, g("s"), g("iv", "1D"), g("p", "1Y"), g("tail") == "1"))
                    except Exception as e:
                        out = dict(error=f"{type(e).__name__}: {e}")
                    self._ok(json.dumps(out, default=str), "application/json")
                elif u.path == "/data":
                    try:
                        self._ok(json.dumps(web.snapshot(kite)), "application/json")
                    except Exception as e:
                        self._ok(json.dumps(dict(error=f"{type(e).__name__}: {e}")), "application/json")
                elif u.path == "/stream":
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-store")
                    self.send_header("X-Accel-Buffering", "no")
                    self.end_headers()
                    q = queue.Queue(maxsize=50)
                    FEED.listeners.append(q)
                    try:
                        last = 0.0
                        while True:
                            try:
                                q.get(timeout=5)
                            except queue.Empty:
                                pass
                            while not q.empty():
                                q.get_nowait()
                            if time.time() - last < 0.25:   # at most 4 updates a second to the page
                                time.sleep(0.25 - (time.time() - last))
                            last = time.time()
                            self.wfile.write(("data: " + json.dumps(web.tick(kite)) + "\n\n").encode())
                            self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError, OSError):
                        pass
                    finally:
                        FEED.listeners.remove(q)
                else:
                    self.send_response(404)
                    self.end_headers()

        port = int(cfg.get("web_port", 8050) or 8050)
        self._H = H
        srv = ThreadingHTTPServer(("127.0.0.1", port), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return port

    # ---------- tunnel (away from home) ----------
    def _cloudflared(self):
        name = "cloudflared.exe" if platform.system() == "Windows" else "cloudflared"
        path = os.path.join(DATA, name)
        if not os.path.exists(path):
            src = CF_URL.get(platform.system())
            if not src:
                raise RuntimeError("no cloudflared download for this system")
            os.makedirs(DATA, exist_ok=True)
            urllib.request.urlretrieve(src, path + ".part")
            os.replace(path + ".part", path)
            if platform.system() != "Windows":
                os.chmod(path, 0o755)
        return path

    def _tunnel(self, port):
        while True:
            try:
                exe = self._cloudflared()
                flags = 0x08000000 if platform.system() == "Windows" else 0   # no console window
                # --protocol http2 = plain HTTPS over TCP 443 (the default QUIC uses UDP 7844, often blocked by home
                # routers / Indian ISPs: then the link never works - NXDOMAIN / NAME_NOT_RESOLVED on the phone)
                self.cf = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--protocol", self.cfg.get("web_protocol", "http2"),
                                            "--url", f"http://127.0.0.1:{port}"],
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=flags)
                log = open(os.path.join(DATA, "cloudflared.log"), "w", encoding="utf-8", errors="replace")
                for line in self.cf.stdout:
                    log.write(line)
                    log.flush()
                    mm = re.search(r"metrics server on (127\.0\.0\.1:\d+)", line)
                    if mm:
                        self.metrics = mm.group(1)
                    m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                    if m and not self.url and not getattr(self, "_pending", None):
                        self._pending = m.group(0)
                        threading.Thread(target=self._ready, args=(m.group(0),), daemon=True).start()
                self._pending = None
                self.url, self._pending = None, None
                self.err = "tunnel stopped - restarting"
            except Exception as e:
                self.url, self.err = None, f"tunnel failed: {type(e).__name__}: {e}"
                print("web chart:", self.err)
            time.sleep(10)

    def _ready(self, url):
        """Give the link out once cloudflared says it is connected (its /ready page on this PC), plus 30 sec so the new
        address is published everywhere. NO DNS lookups of the new address here: asking before it exists makes DNS
        servers (Google, your ISP, your phone) remember 'does not exist' for up to ~30 min = a dead-looking link."""
        t0, ok = time.time(), False
        while time.time() - t0 < 90:
            if self.metrics:
                try:
                    with urllib.request.urlopen(f"http://{self.metrics}/ready", timeout=4) as r:
                        body = r.read(200).decode(errors="replace")
                        self.diag = f"tunnel ready: {r.status} {body}"
                        if r.status == 200 and '"readyConnections":0' not in body:
                            ok = True
                            break
                except Exception as e:
                    self.diag = f"tunnel ready: {type(e).__name__}"
            time.sleep(2)
        time.sleep(30)
        self.url, self._pending = url, None
        self.fail = "" if ok else "cloudflared did not report a ready connection (" + self.diag + ")"

    # ---------- Tailscale (private network between your PC and phone: fixed address, very reliable) ----------
    def _load_key(self):
        """Secret key kept in data/web_key.txt so the Tailscale link stays the SAME every day."""
        path = os.path.join(DATA, "web_key.txt")
        try:
            with open(path) as f:
                k = f.read().strip()
            if len(k) >= 16:
                return k
        except OSError:
            pass
        k = secrets.token_urlsafe(16)
        try:
            os.makedirs(DATA, exist_ok=True)
            with open(path, "w") as f:
                f.write(k)
        except OSError:
            pass
        return k

    def _ts_exe(self):
        import shutil
        for c in (shutil.which("tailscale"), r"C:\Program Files\Tailscale\tailscale.exe",
                  r"C:\Program Files (x86)\Tailscale\tailscale.exe", "/usr/bin/tailscale"):
            if c and os.path.exists(c):
                return c
        return None

    def _ts(self, *args, timeout=25):
        flags = 0x08000000 if platform.system() == "Windows" else 0
        r = subprocess.run([self._ts_exe(), *args], capture_output=True, text=True, timeout=timeout, creationflags=flags)
        return r.returncode, (r.stdout or "") + (r.stderr or "")

    def _tailscale(self, port, mode):
        """1) https://<pc>.<tailnet>.ts.net via 'tailscale serve' (works inside Telegram too);
           2) if HTTPS is not enabled on your tailnet: http://100.x.y.z:<port> (browser only) and the enable link."""
        try:
            code, out = self._ts("status", "--json", timeout=15)
            st = json.loads(out[out.index("{"):]) if "{" in out else {}
            if st.get("BackendState") != "Running":
                self.fail = ("Tailscale is installed but not signed in / not connected on this PC "
                             f"(state: {st.get('BackendState', 'unknown')}). Open Tailscale and sign in.")
                if mode == "auto" and self.cfg.get("web_tunnel", True):
                    self.fail += " Using the Cloudflare link meanwhile."
                    return self._tunnel(port)
                return
            me = st.get("Self") or {}
            dns = (me.get("DNSName") or "").rstrip(".")
            ips = [i for i in (me.get("TailscaleIPs") or []) if "." in i]
            self.diag = f"tailscale: {dns or '-'} {ips[0] if ips else '-'}"
            serve_out = ""
            if dns:
                try:
                    code, serve_out = self._ts("serve", "--bg", "--yes", str(port), timeout=25)
                    if code != 0 and "unknown flag" in serve_out:
                        code, serve_out = self._ts("serve", "--bg", str(port), timeout=25)
                except subprocess.TimeoutExpired:
                    code, serve_out = 1, "timed out (HTTPS / Serve may need to be enabled on your tailnet)"
                if code == 0:
                    self.url, self.fail = f"https://{dns}", ""
                    return
            # fallback: listen on the Tailscale address itself (Windows may ask to allow Python - choose Allow)
            if ips:
                srv = ThreadingHTTPServer((ips[0], port), self._H)
                srv.daemon_threads = True
                threading.Thread(target=srv.serve_forever, daemon=True).start()
                self.url = f"http://{ips[0]}:{port}"
                m = re.search(r"https://login\.tailscale\.com/\S+", serve_out)
                self.fail = ("Tailscale link works in the BROWSER (Open in browser). For the in-Telegram button, turn on "
                             "HTTPS for your tailnet" + (f": {m.group(0)}" if m else " (admin console > DNS > HTTPS Certificates)") +
                             " and restart the bot.")
            else:
                self.fail = "Tailscale gave this PC no address yet."
        except Exception as e:
            self.fail = f"Tailscale setup failed: {type(e).__name__}: {e}"
            if mode == "auto" and self.cfg.get("web_tunnel", True):
                self._tunnel(port)

    # ---------- start + keep the stream fed ----------
    def start(self, cfg, kite, man=None, tg=None):
        self.cfg = cfg
        if man is not None:
            self.man, self.tg = man, tg
        if self.started:
            return
        self.started = True
        port = self._server(cfg, kite)
        self.local = f"http://127.0.0.1:{port}/?k={self.key}"
        mode = str(cfg.get("web_mode", "auto")).lower()
        if mode in ("auto", "tailscale") and self._ts_exe():
            threading.Thread(target=self._tailscale, args=(port, mode), daemon=True).start()
        elif mode == "tailscale":
            self.fail = "Tailscale is not installed on this PC (tailscale.com/download), so no away-from-home link."
        elif cfg.get("web_tunnel", True):
            threading.Thread(target=self._tunnel, args=(port,), daemon=True).start()

        def keep():
            while True:
                try:
                    if kite.logged_in():
                        self._trades(kite)   # finds the instrument tokens of open paper trades
                        syms = {}
                        for p in manual.load()["open"]:
                            tok = self.tokens.get(p["symbol"])
                            if tok:
                                syms[tok] = p["symbol"]
                        FEED.ensure(kite, syms.keys())
                        if FEED.listeners:
                            FEED.poll(kite, syms)
                except Exception as e:
                    print("web chart feed:", e)
                time.sleep(2)
        threading.Thread(target=keep, daemon=True).start()

    def link(self):
        if not self.url:
            return None
        lk = f"{self.url}/?k={self.key}"
        if getattr(self, "_saved", None) != lk:   # the pinned MODULES message opens the page from this
            try:
                os.makedirs(DATA, exist_ok=True)
                open(os.path.join(DATA, "web_link.txt"), "w").write(lk)
                self._saved = lk
            except OSError:
                pass
        return lk


WEB = Web()


def buttons(link):
    """Telegram inline buttons: open inside Telegram (Mini App) + open in the browser."""
    rows = [[{"text": "\U0001f310 Open in browser", "url": link}, {"text": "\U0001f5a5 Open on my PC", "callback_data": "tb:pc:chart"}]]
    if link.startswith("https://"):   # Telegram opens only https pages inside the app
        rows.insert(0, [{"text": "\U0001f4ca Open live chart in Telegram", "web_app": {"url": link}}])
    return rows


def open_on_pc(page="chart"):
    """Open the chart / Modules page in the PC's default browser (the bot runs on the PC). Returns an error text or None."""
    if not getattr(WEB, "local", None):
        return "Web chart is not running yet - tap \U0001f4ca Web chart first."
    url = (WEB.local.replace("/?k=", "/m?k=") + ("#" + page if page.startswith("s/") else "")
           if page == "modules" or page.startswith("s/") else WEB.local)
    try:
        if os.name == "nt":
            os.startfile(url)
        else:
            import webbrowser
            webbrowser.open(url)
    except Exception as e:
        return f"Could not open the browser on the PC: {e}"
    return None
