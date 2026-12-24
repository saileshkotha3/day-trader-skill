"""Module inbox: messages from your modules wait here with an unread count (like WhatsApp) instead of ringing.

A pinned "MODULES" message at the top of the chat has one button per module, e.g. "News (3)". The counts are
updated by editing that message (edits are silent). Tap a module -> its new messages; with nothing new it shows
the latest one. Modules listed in push_modules (default "breakout") also send a normal alert at once.
Settings: modules_inbox (true), push_modules ("breakout"; "" = everything silent; "all" = everything rings too).
"""
import datetime as dt
import json
import os
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
FILE = os.path.join(DATA, "inbox.json")
MODS = [("indices", "\U0001f30d Indices"), ("deals", "\U0001f4bc Block deals"), ("news", "\U0001f4f0 News"), ("vcp", "\U0001f4d0 VCP"),
        ("breakout", "\U0001f680 Breakouts"), ("watch", "\U0001f440 Early watch"), ("lt", "\U0001f4c8 Long-term"), ("trap", "\U0001faa4 Failed breakouts")]
LABEL = dict(MODS)
KEEP = 30


def load():
    try:
        with open(FILE, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"items": {}, "dash": {}}


def save(B):
    os.makedirs(DATA, exist_ok=True)
    tmp = FILE + f".{os.getpid()}.tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(B, fh, indent=1)
    os.replace(tmp, FILE)


def on(cfg):
    return cfg.get("modules_inbox", True)


def pushes(cfg, module):
    p = str(cfg.get("push_modules", "breakout")).lower()
    return p == "all" or module in [x.strip() for x in p.split(",")]


def _api(cfg, method, **data):
    try:
        return requests.post(f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/{method}", data=data, timeout=15).json()
    except Exception as e:
        return {"ok": False, "description": str(e)}


def _send(cfg, chat, text, markup=None, silent=False):
    out = None
    for i in range(0, len(text), 4000):
        d = dict(chat_id=chat, text=text[i:i + 4000], disable_web_page_preview=True)
        if silent:
            d["disable_notification"] = True
        if markup and i + 4000 >= len(text):
            d["reply_markup"] = json.dumps(markup)
        out = _api(cfg, "sendMessage", **d)
    return out


def add(cfg, module, text):
    """Store one module message (unread) and update the pinned counts; push it too if the module rings."""
    B = load()
    L = B["items"].setdefault(module, [])
    L.append(dict(t=time.time(), text=text, read=False))
    B["items"][module] = L[-KEEP:]
    save(B)
    if pushes(cfg, module):
        for chat in cfg.get("telegram_chat_ids", []):
            if int(chat):
                _send(cfg, chat, text)
    refresh(cfg)


def counts(B=None):
    B = B or load()
    return {m: sum(not x["read"] for x in B["items"].get(m, [])) for m, _ in MODS}


def page_link():
    """https Modules page on the web chart link (Tailscale), if the bot has one."""
    try:
        lk = open(os.path.join(DATA, "web_link.txt")).read().strip()
        return lk.replace("/?k=", "/m?k=") if lk.startswith("https://") else None
    except OSError:
        return None


def markup(B=None, chat=0):
    c = counts(B)
    b = [{"text": f"{lab} ({c[m]})" if c[m] else lab, "callback_data": f"tb:mod:{m}"} for m, lab in MODS if m != "indices"]   # indices live on the page only
    rows = [b[i:i + 2] for i in range(0, len(b), 2)]
    lk = page_link()
    if lk and int(chat or 0) > 0:   # Telegram allows Mini App buttons in private chats only
        rows.insert(0, [{"text": "\U0001f4f1 Open Modules page", "web_app": {"url": lk}}, {"text": "\U0001f5a5 On my PC", "callback_data": "tb:pc:modules"}])
    return {"inline_keyboard": rows}


def head(B=None):
    n = sum(counts(B).values())
    return (f"\U0001f4cb MODULES - {n} new" if n else "\U0001f4cb MODULES - nothing new") + \
        f"\nTap a module to read it. Updated {dt.datetime.now():%H:%M}"


def refresh(cfg):
    """Silently edit the pinned MODULES message in every chat with the new counts."""
    B = load()
    for chat in cfg.get("telegram_chat_ids", []):
        if int(chat) and str(chat) not in B.get("dash", {}):   # first message: make the pinned MODULES message
            dashboard(cfg, chat)
    B = load()
    for chat, mid in B.get("dash", {}).items():
        _api(cfg, "editMessageText", chat_id=chat, message_id=mid, text=head(B), reply_markup=json.dumps(markup(B, chat)))


def dashboard(cfg, chat):
    """Send a fresh MODULES message, pin it silently, remember it for the count updates."""
    B = load()
    r = _send(cfg, chat, head(B), markup(B, chat), silent=True)
    if r and r.get("ok"):
        mid = r["result"]["message_id"]
        old = B.get("dash", {}).get(str(chat))
        if old:
            _api(cfg, "unpinChatMessage", chat_id=chat, message_id=old)
        _api(cfg, "pinChatMessage", chat_id=chat, message_id=mid, disable_notification=True)
        B = load()
        B.setdefault("dash", {})[str(chat)] = mid
        save(B)


def chart_url(sym):
    """Free TradingView chart (no login) - TradingView writes NSE symbols with _ for & and - (M&M -> M_M)."""
    return "https://www.tradingview.com/chart/?symbol=NSE:" + sym.replace("&", "_").replace("-", "_")


def _with_chart(line):
    """Share lines that start with ✅ / ⚠️ SYMBOL get that share's chart link on the next line."""
    p = line.split()
    if len(p) > 1 and p[0].replace("\ufe0f", "") in ("\u2705", "\u26a0", "\U0001f53b") and p[1].replace("&", "").replace("-", "").isalnum() and len(p) > 2 and p[2] == "\u2717":   # "🔻 SYM ✗ fake ..."
        return line + "\n   \U0001f4c8 " + chart_url(p[1])
    return line


def latest(module):
    """Latest message text of a module (for private sharing), with chart links added to share lines."""
    L = load()["items"].get(module, [])
    return "\n".join(_with_chart(x) for x in L[-1]["text"].split("\n")) if L else ""


def read(cfg, module):
    """Texts to show for a tap: the unread ones (oldest first), else the latest one. Marks them read."""
    B = load()
    L = B["items"].get(module, [])
    new = [x for x in L if not x["read"]]
    show = new or L[-1:]
    for x in L:
        x["read"] = True
    save(B)
    refresh(cfg)
    lab = LABEL.get(module, module)
    if not show:
        return [f"{lab}: nothing yet today."]
    out = []
    for x in show:
        when = dt.datetime.fromtimestamp(x["t"]).strftime("%d %b %H:%M")
        out.append(f"{lab} - {when}" + ("" if new else " (latest, already read)") + "\n\n" + x["text"])
    return out
