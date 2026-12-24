"""🌙 Night lock: from 23:00 to 06:00 the bot and the app are locked. Unlock = a one-time OTP sent ONLY to your guardian
(your wife) on Telegram; once unlocked it stays open for the rest of that night. Next night it locks again.

  /nightlock             status + buttons (➕ Add guardian, times)
  /nightlock times 23:00 06:00
  Guardian (from HER phone): /nightlock off | /nightlock on      (you can switch it ON, only she can switch it OFF)
OTP: 6 digits, works once, 10 minutes. 3 wrong tries -> unlock requests blocked for 1 hour. Alerts keep coming.
"""
import datetime as dt
import json
import os
import secrets
import time

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
FILE = os.path.join(HERE, "data", "nightlock.json")


def load():
    try:
        with open(FILE, encoding="utf-8") as f:
            S = json.load(f)
    except (OSError, ValueError):
        S = {}
    S.setdefault("on", False)
    S.setdefault("start", "23:00")
    S.setdefault("end", "06:00")
    S.setdefault("guardians", {})
    S.setdefault("codes", {})
    return S


def save(S):
    os.makedirs(os.path.dirname(FILE), exist_ok=True)
    tmp = FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(S, f, indent=1)
    os.replace(tmp, FILE)


def _t(s):
    return dt.datetime.strptime(s, "%H:%M").time()


def night_id(now, S=None):
    """The date the current lock window started on (23:00 today, or yesterday for 00:00-06:00); None outside it."""
    S = S or load()
    a, b, t = _t(S["start"]), _t(S["end"]), now.time()
    if a > b:   # crosses midnight
        if t >= a:
            return now.date().isoformat()
        if t < b:
            return (now.date() - dt.timedelta(days=1)).isoformat()
        return None
    return now.date().isoformat() if a <= t < b else None


def is_locked(now=None):
    S = load()
    if not S["on"] or not S["guardians"]:
        return False
    n = night_id(now or dt.datetime.now(), S)
    return bool(n) and S.get("unlocked") != n


def is_guardian(chat):
    return str(chat) in load()["guardians"]


def _api(cfg, method, **data):
    try:
        return requests.post(f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/{method}", data=data, timeout=15).json()
    except requests.RequestException as e:
        print("nightlock telegram:", e)
        return {}


def invite(cfg):
    import viewers
    S = load()
    code = secrets.token_urlsafe(8).replace("-", "x").replace("_", "y")
    S["codes"] = {c: t for c, t in S["codes"].items() if time.time() - t < 86400}
    S["codes"][code] = time.time()
    save(S)
    return f"https://t.me/{viewers._bot_name(cfg)}?start=g_{code}"


def join(chat, code, name):
    S = load()
    t = S["codes"].pop(code, None)
    ok = t is not None and time.time() - t < 86400
    if ok:
        S["guardians"][str(chat)] = dict(name=(name or str(chat))[:30], added=dt.date.today().isoformat())
    save(S)
    return ok


def request(cfg, now=None):
    """Send a fresh OTP to the guardian(s). Returns the text for the owner."""
    S = load()
    if time.time() < S.get("block_until", 0):
        return f"\U0001f512 Too many wrong OTPs - try again after {dt.datetime.fromtimestamp(S['block_until']):%H:%M}."
    otp = f"{secrets.randbelow(10 ** 6):06d}"
    S["otp"], S["otp_t"] = otp, time.time()
    save(S)
    names = []
    for c, g in S["guardians"].items():
        r = _api(cfg, "sendMessage", chat_id=c, text=f"\U0001f511 TradeBot night unlock OTP: {otp}\n"
                 f"Tell it only if you agree. Valid 10 minutes, works once.", protect_content="true")
        if r.get("ok"):
            names.append(g["name"])
    return (f"\U0001f511 OTP sent to {', '.join(names)}. Ask her for it and type the 6 digits here (valid 10 min)."
            if names else "Could not reach the guardian on Telegram.")


def check(cfg, code, now=None):
    """Owner typed 6 digits. Returns (unlocked, text)."""
    S, now = load(), now or dt.datetime.now()
    if time.time() < S.get("block_until", 0):
        return False, f"\U0001f512 Blocked after 3 wrong OTPs until {dt.datetime.fromtimestamp(S['block_until']):%H:%M}."
    if not S.get("otp") or time.time() - S.get("otp_t", 0) > 600:
        return False, "No valid OTP - tap Request unlock for a new one."
    if code.strip() != S["otp"]:
        S["fails"] = S.get("fails", 0) + 1
        if S["fails"] >= 3:
            S["block_until"], S["fails"], S["otp"] = time.time() + 3600, 0, None
            save(S)
            return False, "\u274c Wrong OTP 3 times - unlock requests blocked for 1 hour."
        save(S)
        return False, f"\u274c Wrong OTP ({3 - S['fails']} tries left)."
    S["unlocked"], S["otp"], S["fails"] = night_id(now, S), None, 0
    save(S)
    for c in S["guardians"]:
        _api(cfg, "sendMessage", chat_id=c, text=f"\u2705 TradeBot was unlocked with your OTP at {now:%H:%M} (until {S['end']}).")
    return True, f"\U0001f513 Unlocked for the rest of the night (locks again tomorrow at {S['start']})."


def locked_text():
    S = load()
    return (f"\U0001f319 TradeBot is locked for the night ({S['start']}-{S['end']}).\n"
            "Tap Request unlock - the OTP goes to your guardian. Alerts still come in.")


def locked_buttons():
    return [[{"text": "\U0001f511 Request unlock", "callback_data": "tb:nl:req"}]]


def status():
    S = load()
    g = ", ".join(v["name"] for v in S["guardians"].values()) or "none yet"
    st = "ON" if S["on"] else "OFF"
    if S["on"] and not S["guardians"]:
        st += " (waiting for a guardian - not locking yet)"
    return (f"\U0001f319 Night lock: {st}\nLocked {S['start']} - {S['end']} every night. Guardian (gets the OTP): {g}\n"
            "After her OTP it stays unlocked until morning. Only the guardian can switch it OFF (/nightlock off from her phone).")


def buttons():
    S = load()
    rows = [[{"text": "\u2795 Add guardian (wife)", "callback_data": "tb:nl:add"}]]
    if not S["on"]:
        rows.append([{"text": "\U0001f319 Switch ON", "callback_data": "tb:nl:on"}])
    return rows


LOCK_PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<script src="https://telegram.org/js/telegram-web-app.js"></script><title>Locked</title>
<style>body{margin:0;font-family:-apple-system,Segoe UI,Roboto,Arial;background:#101828;color:#fff;display:flex;align-items:center;justify-content:center;height:100vh;text-align:center}
.b{max-width:330px;padding:20px}h1{font-size:46px;margin:0}p{color:#c7cbd6;font-size:14px;line-height:1.5}
button{border:0;border-radius:12px;padding:13px 18px;font-size:16px;font-weight:700;background:#2962ff;color:#fff;width:100%;margin-top:8px}
input{width:100%;box-sizing:border-box;font-size:26px;letter-spacing:8px;text-align:center;padding:10px;border-radius:12px;border:0;margin-top:14px}
#m{min-height:20px;font-size:14px;color:#ffd54f;margin-top:10px}</style></head><body><div class="b"><h1>\U0001f319</h1>
<h2>Locked for the night</h2><p>__WIN__<br>The OTP goes to your guardian's Telegram. Once unlocked, it stays open until morning.</p>
<button onclick="req()">\U0001f511 Request unlock</button><input id="o" inputmode="numeric" maxlength="6" placeholder="------">
<button onclick="chk()">Unlock</button><div id="m"></div></div>
<script>try{Telegram.WebApp.ready();Telegram.WebApp.expand()}catch(e){}
const Q=location.search;async function P(u){const r=await fetch(u,{method:'POST'});return r.json()}
async function req(){document.getElementById('m').textContent=(await P('/nlreq'+Q)).msg}
async function chk(){const r=await P('/nlotp'+Q+'&code='+encodeURIComponent(document.getElementById('o').value));document.getElementById('m').textContent=r.msg;if(r.ok)setTimeout(()=>location.reload(),900)}
</script></body></html>"""


def page():
    S = load()
    return LOCK_PAGE.replace("__WIN__", f"{S['start']} - {S['end']}")
