"""🔒 Private sharing: send a module list only to people YOU add, with Telegram's forward protection.

How it works
  * ➕ Add person (/viewers, or the 📤 Share button): the bot makes a ONE-TIME invite link (valid 24 h). Send that link to
    the person yourself (WhatsApp/SMS). They open it and tap Start -> they are on your viewer list. A link works once.
  * 📤 Share under a module message / on the Modules page -> pick a person (or All) -> the bot sends the list to them with
    protect_content: Telegram blocks forwarding, copying and saving it (on Android also screenshots).
    Nothing can stop someone photographing their screen with another phone.
  * Viewers can't use any bot command or see anything else - they only receive what you send. /viewers lists them, ✖ removes.
"""
import datetime as dt
import json
import os
import secrets
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
FILE = os.path.join(DATA, "viewers.json")
_me = {}


def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            V = json.load(f)
    except (OSError, ValueError):
        V = {}
    V.setdefault("viewers", {})
    V.setdefault("codes", {})
    return V


def save(V):
    os.makedirs(DATA, exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(V, f, indent=1)
    os.replace(tmp, FILE)


def is_viewer(chat):
    return str(chat) in load()["viewers"]


def _bot_name(cfg):
    if "u" not in _me:
        r = requests.get(f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/getMe", timeout=10).json()
        _me["u"] = r["result"]["username"]
    return _me["u"]


def invite(cfg):
    V = load()
    now = time.time()
    V["codes"] = {c: t for c, t in V["codes"].items() if now - t < 86400}
    code = secrets.token_urlsafe(8).replace("-", "x").replace("_", "y")
    V["codes"][code] = now
    save(V)
    return f"https://t.me/{_bot_name(cfg)}?start=v_{code}"


def join(chat, code, name):
    """Returns True when the code was valid (it is then used up)."""
    V = load()
    t = V["codes"].pop(code, None)
    if t is None or time.time() - t > 86400:
        save(V)
        return False
    V["viewers"][str(chat)] = dict(name=(name or str(chat))[:30], added=dt.date.today().isoformat())
    save(V)
    return True


def remove(chat):
    V = load()
    v = V["viewers"].pop(str(chat), None)
    save(V)
    return v


MAX_CHARTS = 8
_lock = __import__("threading").Lock()


def share_syms(text):
    """(symbol, line) for list lines that start with ✅ / ⚠️ / 🔻 SYMBOL."""
    out = []
    for line in text.split("\n"):
        p = line.split()
        if len(p) > 1 and p[0].replace("\ufe0f", "") in ("\u2705", "\u26a0", "\U0001f53b") and p[1].replace("&", "").replace("-", "").isalnum() and len(p) > 2 and p[2] == "\u2717":   # "🔻 SYM ✗ fake ..."
            out.append((p[1], line.strip()))
    return out


def _charts(cfg, kite, ids, text):
    """Background: one chart picture per share (✓ ✗ fake ✗ failed markers, S/R, details), forward-protected."""
    import sharechart
    api = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/sendPhoto"
    with _lock:
        try:   # 1) the list itself as a picture, like the Modules screen
            card = sharechart.card_from_text(text)
            for c in ids if card else []:
                with open(card, "rb") as fh:
                    requests.post(api, timeout=60, files={"photo": fh}, data={"chat_id": c, "protect_content": "true",
                                                                               "caption": "\U0001f512 Shared privately - list"})
        except Exception as e:
            print("share list card:", e)
        if kite is None:
            return
        for sym, line in share_syms(text)[:MAX_CHARTS]:
            try:
                png, details = sharechart.for_symbol(kite, sym, line)
            except Exception as e:
                print("share chart", sym, e)
                continue
            for c in ids:
                try:
                    with open(png, "rb") as fh:
                        requests.post(api, timeout=60, files={"photo": fh}, data={"chat_id": c, "caption": details[:1000],
                                                                                   "protect_content": "true"})
                except requests.RequestException as e:
                    print("viewer photo failed:", e)


def send(cfg, text, to="all", kite=None):
    """Send `text` to one viewer id or all, forward-protected; with kite, also each share's chart picture.
    Returns the names it went to."""
    V = load()["viewers"]
    ids = list(V) if to == "all" else [str(to)] if str(to) in V else []
    api = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/sendMessage"
    sent = []
    for c in ids:
        try:
            r = requests.post(api, timeout=15, data={"chat_id": c, "text": ("\U0001f512 Shared privately\n\n" + text)[:4000],
                                                     "protect_content": "true", "disable_web_page_preview": "true"}).json()
            if r.get("ok"):
                sent.append(V[c]["name"])
        except requests.RequestException as e:
            print("viewer send failed:", e)
    if sent and share_syms(text):   # list picture always; chart pictures need the Kite login
        ok = [c for c in ids if V[c]["name"] in sent]
        __import__("threading").Thread(target=_charts, args=(cfg, kite, ok, text), daemon=True).start()
    return sent


def picker(module):
    """Inline buttons: one per viewer, All, Add person."""
    V = load()["viewers"]
    b = [{"text": f"\U0001f4e4 {v['name']}", "callback_data": f"tb:shr:{module}:{c}"} for c, v in V.items()]
    rows = [b[i:i + 2] for i in range(0, len(b), 2)]
    if len(V) > 1:
        rows.append([{"text": f"\U0001f4e4 All ({len(V)})", "callback_data": f"tb:shr:{module}:all"}])
    rows.append([{"text": "\u2795 Add person", "callback_data": "tb:vw:add"}])
    return rows


def manage():
    V = load()["viewers"]
    txt = ("\U0001f512 Your viewers (they only receive what you share, forward-protected):\n" +
           "\n".join(f"\u2022 {v['name']} (since {v['added']})" for v in V.values())) if V else \
        "\U0001f512 No viewers yet. Tap \u2795 Add person, send the link to them, they tap Start."
    rows = [[{"text": f"\u2716 Remove {v['name']}", "callback_data": f"tb:vw:del:{c}"}] for c, v in V.items()]
    rows.append([{"text": "\u2795 Add person", "callback_data": "tb:vw:add"}])
    return txt, rows


DAILY_LIMIT = 20   # chart requests per viewer per day (protects your Kite limits)


def find_symbol(text):
    """'chart RBL bank' / 'rblbank' / 'Tata Motors' -> NSE symbol, or None."""
    import re
    t = re.sub(r"^(chart|show|send)\s+", "", text.strip(), flags=re.I).strip()
    if not t or t.startswith("/"):
        return None
    try:
        import brief
        N = {k: v for k, v in brief.names().items() if not k.startswith("_")}
    except Exception:
        N = {}
    key = re.sub(r"[^A-Z0-9&-]", "", t.upper())
    if key in N:
        return key
    flat = re.sub(r"[^A-Z0-9]", "", t.upper())
    for s in N:   # RBL BANK -> RBLBANK, BAJAJ AUTO -> BAJAJ-AUTO
        if re.sub(r"[^A-Z0-9]", "", s) == flat:
            return s
    for s, name in N.items():   # company name starts with / contains the words
        n = re.sub(r"[^A-Z0-9]", "", name.upper())
        if n.startswith(flat) and len(flat) >= 3:
            return s
    for s, name in N.items():
        if len(flat) >= 4 and flat in re.sub(r"[^A-Z0-9]", "", name.upper()):
            return s
    return key if 2 <= len(key) <= 20 and not N else None


def _count(chat):
    V = load()
    v = V["viewers"].get(str(chat))
    if not v:
        return 99
    today = dt.date.today().isoformat()
    if v.get("day") != today:
        v["day"], v["asked"] = today, 0
    v["asked"] = v.get("asked", 0) + 1
    save(V)
    return v["asked"]


def chart_request(cfg, kite, chat, text):
    """A viewer typed a share name: send its chart picture (S/R, ✓ ✗ fake ✗ failed) forward-protected. In a thread."""
    api = f"https://api.telegram.org/bot{cfg['telegram_bot_token']}"
    say = lambda m: requests.post(api + "/sendMessage", timeout=15, data={"chat_id": chat, "text": m, "protect_content": "true"})
    sym = find_symbol(text)
    if not sym:
        return say("Send a share name for its chart, e.g. RBLBANK or RBL bank.")
    if _count(chat) > DAILY_LIMIT:
        return say(f"Daily limit of {DAILY_LIMIT} charts reached - try again tomorrow.")
    if kite is None or not kite.logged_in():
        return say("Charts are not available right now (the owner's market data is offline). Try later.")

    def run():
        import sharechart
        try:
            with _lock:
                png, details = sharechart.for_symbol(kite, sym)
            with open(png, "rb") as fh:
                requests.post(api + "/sendPhoto", timeout=60, files={"photo": fh},
                              data={"chat_id": chat, "caption": details[:1000], "protect_content": "true"})
        except Exception as e:
            say(f"No chart for {sym}: {type(e).__name__}")
    __import__("threading").Thread(target=run, daemon=True).start()
    say(f"\U0001f4c8 {sym}: chart coming (support/resistance, \u2713 \u2717 fake \u2717 failed marked)...")
