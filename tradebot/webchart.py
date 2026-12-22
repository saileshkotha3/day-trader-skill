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
Settings: web_chart (true), web_port (8050), web_tunnel (true), web_alerts_only (true).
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
        self.key = secrets.token_urlsafe(16)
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
        """Give the link out once the tunnel is really up. Three checks, every 3 sec for up to 90 sec:
          1) cloudflared's own /ready page (its metrics server on this PC) = connected to Cloudflare
          2) Google public DNS (dns.google over HTTPS) knows the address
          3) the address itself answers (our page says 403 without the key)
        The link is sent when 2) or 3) passes, or after 90 sec if 1) passes. The tunnel is never restarted here.
        What each check saw is kept in self.diag (shown by /weblog)."""
        import urllib.parse
        host = urllib.parse.urlparse(url).hostname
        seen = {"ready": "-", "dns": "-", "url": "-"}
        t0 = time.time()
        while time.time() - t0 < 90:
            if self.metrics:
                try:
                    with urllib.request.urlopen(f"http://{self.metrics}/ready", timeout=4) as r:
                        seen["ready"] = f"{r.status} {r.read(120).decode(errors='replace')}"
                except urllib.error.HTTPError as e:
                    seen["ready"] = f"HTTP {e.code}"
                except Exception as e:
                    seen["ready"] = type(e).__name__
            try:
                with urllib.request.urlopen(f"https://dns.google/resolve?name={host}&type=A", timeout=8) as r:
                    ans = json.loads(r.read().decode()).get("Answer")
                    seen["dns"] = "found" if ans else "not found yet"
            except Exception as e:
                seen["dns"] = f"{type(e).__name__}: {str(e)[:80]}"
            try:
                with urllib.request.urlopen(f"{url}/data?k=nokey", timeout=8) as r:
                    seen["url"] = f"answers {r.status}"
            except urllib.error.HTTPError as e:
                seen["url"] = f"answers {e.code}"
            except Exception as e:
                seen["url"] = f"{type(e).__name__}: {str(e)[:80]}"
            self.diag = f"tunnel ready: {seen['ready']} | Google DNS: {seen['dns']} | link from this PC: {seen['url']}"
            if seen["dns"] == "found" or seen["url"].startswith("answers"):
                break
            time.sleep(3)
        self.url, self._pending = url, None
        self.fail = "" if (seen["dns"] == "found" or seen["url"].startswith("answers")) else "checks: " + self.diag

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
                        FEED.ensure(kite, syms.keys())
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
