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

The page only SHOWS data - it cannot buy or sell. Settings: web_chart (true), web_port (8050), web_tunnel (true).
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
        self.key = secrets.token_urlsafe(16)
        self.url = None         # public https address (tunnel)
        self.started = False
        self.seed = None        # dict(candles, cpr, day)
        self.seed_t = 0.0
        self.minutes = {}       # minute ts -> [o, h, l, c] built from ticks today
        self.tokens = {}        # paper symbol -> instrument token
        self.cf = None
        self.err = ""
        self.fut = None         # NIFTY future token (volume)

    # ---------- data ----------
    def _seed(self, kite, now):
        if self.seed and time.time() - self.seed_t < 60:
            return self.seed
        c = kite.candles(NIFTY, now - dt.timedelta(days=6), now)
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
        vol = []
        try:   # the index has no volume: NIFTY current-month future, as on the Telegram chart
            import chart
            self.fut = chart._future(kite, now.date())[0]
            if self.fut:
                v = kite.kc.historical_data(self.fut, now - dt.timedelta(days=6), now, "minute")
                vol = [[_ts(x["date"].replace(tzinfo=None) if hasattr(x["date"], "replace") else x["date"]), int(x.get("volume") or 0)]
                       for x in v]
        except Exception as e:
            print("web chart: volume failed:", e)
        self.seed, self.seed_t = dict(candles=rows, cpr=cpr, vol=vol), time.time()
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
        return s

    def tick(self, kite):
        n = FEED.fresh(NIFTY, 10)
        now = dt.datetime.now()
        f = FEED.px.get(self.fut) if self.fut else None
        return dict(spot=n["ltp"] if n else None, t=_ts(now), time=now.strftime("%H:%M:%S"), trades=self._trades(kite),
                    fvol=(f or {}).get("vol"))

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

            def do_GET(self):
                u = urlparse(self.path)
                if parse_qs(u.query).get("k", [""])[0] != web.key:
                    self.send_response(403)
                    self.end_headers()
                    return
                if u.path == "/":
                    with open(os.path.join(HERE, "webchart.html"), encoding="utf-8") as f:
                        self._ok(f.read(), "text/html; charset=utf-8")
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
                self.cf = subprocess.Popen([exe, "tunnel", "--no-autoupdate", "--url", f"http://127.0.0.1:{port}"],
                                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, creationflags=flags)
                for line in self.cf.stdout:
                    m = re.search(r"https://[a-z0-9-]+\.trycloudflare\.com", line)
                    if m and not self.url:
                        self.url = m.group(0)
                self.url = None
                self.err = "tunnel stopped - restarting"
            except Exception as e:
                self.url, self.err = None, f"tunnel failed: {type(e).__name__}: {e}"
                print("web chart:", self.err)
            time.sleep(10)

    # ---------- start + keep the stream fed ----------
    def start(self, cfg, kite):
        if self.started:
            return
        self.started = True
        port = self._server(cfg, kite)
        self.local = f"http://127.0.0.1:{port}/?k={self.key}"
        if cfg.get("web_tunnel", True):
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
                        FEED.ensure(kite, list(syms.keys()) + ([self.fut] if self.fut else []))
                        if FEED.listeners:
                            FEED.poll(kite, syms)
                except Exception as e:
                    print("web chart feed:", e)
                time.sleep(2)
        threading.Thread(target=keep, daemon=True).start()

    def link(self):
        return f"{self.url}/?k={self.key}" if self.url else None


WEB = Web()


def buttons(link):
    """Telegram inline buttons: open inside Telegram (Mini App) + open in the browser."""
    return [[{"text": "\U0001f4ca Open live chart in Telegram", "web_app": {"url": link}}],
            [{"text": "\U0001f310 Open in browser", "url": link}]]
