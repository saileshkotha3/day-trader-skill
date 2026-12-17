#!/usr/bin/env python3
"""TradeBot health check for the E:\\tradebot folder.

    cd /d E:\\tradebot
    python check_e.py

Read-only: it changes nothing, places no orders and never prints your secrets.
Each line is OK / WARN / FIX. Send a screenshot of the output if anything is not OK.
"""
import datetime as dt
import glob
import hashlib
import importlib
import json
import os
import py_compile
import socket
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)

# fingerprints of the latest files (07 Dec 2026), line endings ignored
LATEST = {
    "backtest.py": "b1041c8bca02c434",
    "bot.py": "19a23335658f520c",
    "config.example.json": "db0e1425efe73393",
    "diag.py": "1f7b913c3800fcdf",
    "install_autostart.bat": "d98028ffad3d5ff8",
    "kite_io.py": "a25bca3fc8bbaf80",
    "remove_autostart.bat": "cbbaa36fb22ddd77",
    "requirements.txt": "0c54d85964f7f3e4",
    "restart_bot.bat": "7101937436056ffe",
    "favtrade.py": "8cd8c7d543450c97",
    "greeks.py": "85aff48297a508c1",
    "review.py": "0078ac73bf08b283",
    "start_bot.bat": "f8bd9c885b3ee391",
    "stop_bot.bat": "e465eb6d9eb23617",
    "strategy.py": "f13bcd4d5a8b49f6",
    "regime.py": "2eb7c67e285b729b",
    "swing_news.py": "677c382b94854690",
    "swing_deals.py": "f74a7a7a28dcacb3",
    "deal_study.py": "f5b9f05130d4610d",
    "long_term.py": "54b84e785c11fe9e",
    "entry_style.py": "cf8ea01b90bcb319",
    "entry_card.py": "0872103d1bb1e98f",
    "self_update.bat": "570f641c124a1dd6",
    "tg_login.bat": "ce8552332d0e6e14",
    "quick.py": "b6f33331bbbbf84d",
    "pressure.py": "c74175577298366b",
    "intraday.py": "8615736da7132f8f",
    "sectors.py": "18236c624707bfc4",
    "block_study.py": "c5802e22802179d9",
    "stochrsi.py": "3f644752994629ae",
    "bigmove.py": "a86c9600d0fa0d5a",
    "tips.py": "d197edde2a021130",
    "channel_reader.py": "48bd0a952e73f8b6",
    "ipo_test.py": "e4f23a9dfd6b1afc",
    "fund.py": "ee2c64f38fab57d2",
    "stock_swing.py": "0a6aaa0490b6ffd8",
    "notify.py": "5dd14fca843c5f9b",
    "m17paper.py": "115befffe176c053",
    "itm_compare.py": "97bafb41d97a3e6b",
    "t88paper.py": "1f2bcf78f98a3cd9",
    "m17_backtest.py": "322d0f23adf6b337",
}
SECRETS = ("telegram_bot_token", "kite_api_key", "kite_api_secret")
counts = {"OK": 0, "WARN": 0, "FIX": 0}


def say(level, msg):
    counts[level] += 1
    print(f"[{level:4}] {msg}")


def fp(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read().replace(b"\r\n", b"\n")).hexdigest()[:16]


print(f"TradeBot check  |  folder: {HERE}  |  Python {sys.version.split()[0]}  |  {dt.datetime.now():%d-%b %H:%M}")
print("-" * 78)

# 1. folder
if HERE[:2].upper() != "E:":
    say("WARN", f"This is not on E: ({HERE}). Run it from E:\\tradebot.")
else:
    say("OK", "Running from E: drive")

# 2. files present and up to date
print("\n-- Files")
for name, want in LATEST.items():
    if not os.path.exists(name):
        say("FIX", f"{name} is missing - copy it from C:\\tradebot_old or the latest zip")
    elif fp(name) != want:
        say("WARN", f"{name} differs from the 07-Dec version (older copy, or edited on purpose?)")
    else:
        say("OK", f"{name} is the latest version")
for name in LATEST:
    if name.endswith(".py") and os.path.exists(name):
        try:
            py_compile.compile(name, doraise=True)
        except py_compile.PyCompileError as e:
            say("FIX", f"{name} has a syntax error: {e.msg.strip().splitlines()[-1]}")

# 3. packages
print("\n-- Python packages")
for mod, pipname in (("requests", "requests"), ("kiteconnect", "kiteconnect"), ("pandas", "pandas"),
                     ("numpy", "numpy"), ("openpyxl", "openpyxl")):
    try:
        m = importlib.import_module(mod)
        v = getattr(m, "__version__", "")
        say("OK", f"{mod} {v if isinstance(v, str) else ''}".strip())
    except Exception:
        say("FIX", f"{mod} not installed -> pip install {pipname}")
try:
    importlib.import_module("yfinance")
    say("OK", "yfinance (company fundamentals in alerts)")
except Exception:
    say("WARN", "yfinance not installed -> pip install yfinance  (needed for the company fundamentals in alerts/plan)")
if os.name == "nt":
    try:
        importlib.import_module("tzdata")
        say("OK", "tzdata")
    except Exception:
        say("FIX", "tzdata not installed -> pip install tzdata")

# 4. config.json
print("\n-- config.json")
cfg = None
if not os.path.exists("config.json"):
    say("FIX", "config.json missing -> copy config.example.json config.json, then fill the secrets in Notepad")
else:
    try:
        with open("config.json", encoding="utf-8") as f:
            cfg = json.load(f)
        say("OK", "config.json is valid JSON")
    except Exception as e:
        say("FIX", f"config.json is broken (check commas/quotes): {e}")
if cfg is not None:
    with open("config.example.json", encoding="utf-8") as f:
        example = json.load(f)
    missing = [k for k in example if not k.startswith("_") and k not in cfg]
    if missing:
        say("WARN", f"config.json lacks newer settings (defaults used): {', '.join(missing)}")
    else:
        say("OK", "all settings present")
    for k in SECRETS:  # never printed
        v = str(cfg.get(k, ""))
        if not v or v.startswith("PASTE"):
            say("FIX", f"{k} is empty - fill it in config.json (never paste it in chat)")
        else:
            say("OK", f"{k} is filled ({len(v)} characters)")
    if cfg.get("tip_reader"):
        try:
            importlib.import_module("telethon")
            say("OK" if os.path.exists(os.path.join(HERE, "data", "tg_user.session")) else "WARN",
                "channel reader: telethon OK, " + ("logged in" if os.path.exists(os.path.join(HERE, "data", "tg_user.session"))
                                                  else "not logged in -> python channel_reader.py login"))
        except Exception:
            say("WARN", "tip_reader is on but telethon is not installed -> pip install telethon")
    if cfg.get("whatsapp_alerts") and not (cfg.get("whatsapp_phone") and cfg.get("whatsapp_apikey")):
        say("WARN", "whatsapp_alerts is on but whatsapp_phone / whatsapp_apikey is empty (setup: top of notify.py)")
    ids = [i for i in cfg.get("telegram_chat_ids", []) if i]
    say("OK" if ids else "FIX", f"telegram_chat_ids: {len(ids)} chat id(s)" if ids else "telegram_chat_ids is empty/0")

    def t(s):
        try:
            h, m = str(s).split(":")
            return dt.time(int(h), int(m))
        except Exception:
            return None
    fe, le, fb = t(cfg.get("first_entry")), t(cfg.get("last_entry")), t(cfg.get("flat_by"))
    if None in (fe, le, fb):
        say("FIX", f"bad time format: first_entry={cfg.get('first_entry')} last_entry={cfg.get('last_entry')} flat_by={cfg.get('flat_by')} (use HH:MM, 24-hour)")
    elif not (dt.time(9, 15) <= fe < le < fb <= dt.time(15, 30)):
        say("FIX", f"times out of order: {cfg['first_entry']} / {cfg['last_entry']} / {cfg['flat_by']} must be 09:15 <= first < last < flat <= 15:30")
    else:
        say("OK", f"trading window {cfg['first_entry']} - {cfg['last_entry']}, flat by {cfg['flat_by']}")
    if cfg.get("lot_size") != 65:
        say("WARN", f"lot_size is {cfg.get('lot_size')} (NIFTY lot is 65)")
    say("OK", f"strategy: entry_mode={cfg.get('entry_mode')} pullback={cfg.get('pullback_pts')} stop={cfg.get('stop_pts')} "
              f"BE={cfg.get('be_trigger_pts')} target={cfg.get('target_pts')} runner={cfg.get('runner')} "
              f"max_lots={cfg.get('max_lots')} adx_strong={cfg.get('adx_strong')}")

# 5. data folder / Kite login
print("\n-- Data & Kite login")
os.makedirs("data", exist_ok=True)
tok = os.path.join("data", "kite_token.json")
if os.path.exists(tok):
    day = dt.date.fromtimestamp(os.path.getmtime(tok))
    if day == dt.date.today():
        say("OK", "Kite logged in today")
    else:
        say("WARN", f"Kite token is from {day:%d-%b} - tap Login in Telegram before 09:15")
else:
    say("WARN", "No Kite token yet - tap Login in Telegram")
logf = os.path.join("data", "bot.log")
if os.path.exists(logf):
    with open(logf, encoding="utf-8", errors="replace") as f:
        tail = f.readlines()[-200:]
    errs = [l.strip() for l in tail if "Traceback" in l or "Error" in l]
    if errs:
        say("WARN", f"bot.log has {len(errs)} recent error line(s); last: {errs[-1][:120]}")
    else:
        say("OK", "bot.log: no recent errors")

# 6. is the bot running?
print("\n-- Bot process")
s = socket.socket()
try:
    s.bind(("127.0.0.1", 47653))
    say("WARN", "TradeBot is NOT running - double-click restart_bot.bat")
except OSError:
    say("OK", "TradeBot is running")
finally:
    s.close()

# 7. Windows autostart points to E:
if os.name == "nt":
    try:
        out = subprocess.run(["schtasks", "/Query", "/TN", "TradeBot", "/V", "/FO", "LIST"],
                             capture_output=True, text=True, timeout=20).stdout
        run = next((l.split(":", 1)[1].strip() for l in out.splitlines() if l.strip().lower().startswith("task to run")), "")
        if not run:
            say("FIX", "Autostart task not found -> right-click install_autostart.bat > Run as administrator")
        elif HERE.lower() in run.lower():
            say("OK", "Autostart task starts bot.py from this folder")
        else:
            say("FIX", f"Autostart task points elsewhere ({run}) -> run remove_autostart.bat, then install_autostart.bat from E:\\tradebot")
    except Exception as e:
        say("WARN", f"Could not read the scheduled task: {e}")
    if os.path.isdir(r"C:\tradebot"):
        say("WARN", r"C:\tradebot still exists - rename it to C:\tradebot_old so the two copies are not mixed up")

# 8. Telegram token works (shows only the bot's username)
if cfg and str(cfg.get("telegram_bot_token", "")).count(":") == 1:
    print("\n-- Telegram")
    try:
        import requests
        r = requests.get(f"https://api.telegram.org/bot{cfg['telegram_bot_token']}/getMe", timeout=10).json()
        if r.get("ok"):
            say("OK", f"Telegram bot reachable: @{r['result']['username']}")
        else:
            say("FIX", "Telegram rejected the bot token - get a new one from BotFather and put it in config.json")
    except Exception as e:
        say("WARN", f"Could not reach Telegram: {type(e).__name__}")

# 9. strategy self-test on synthetic data (no Kite needed)
print("\n-- Strategy self-test")
try:
    import numpy as np
    import pandas as pd
    sys.path.insert(0, HERE)
    import strategy as S
    idx = pd.date_range("2026-11-20 09:15", periods=375 * 5, freq="1min")
    idx = idx[(idx.time >= dt.time(9, 15)) & (idx.time < dt.time(15, 30))]
    p = 26000 + np.cumsum(np.random.default_rng(1).normal(0, 3, len(idx)))
    df = pd.DataFrame({"open": p, "high": p + 2, "low": p - 2, "close": p}, index=idx)
    base = cfg or json.load(open("config.example.json"))
    ev = S.evaluate(df, idx[-60] + pd.Timedelta(minutes=1), {**json.load(open("config.example.json")), **base})
    if "error" in ev:
        say("FIX", f"evaluate() returned {ev['error']}")
    else:
        say("OK", f"signal engine works (test: CE {ev['CE']['align']}/6, PE {ev['PE']['align']}/6, stoch {ev['stoch5']:.0f})")
    ch = S.charges(65 * 100, 65 * 109)
    say("OK" if 60 < ch < 90 else "WARN", f"charges calc: 1 lot 100->109 = Rs {ch:.0f}")
except Exception as e:
    say("FIX", f"strategy self-test failed: {type(e).__name__}: {e}")

print("-" * 78)
print(f"RESULT: {counts['OK']} OK, {counts['WARN']} WARN, {counts['FIX']} FIX")
print("All good." if not counts["FIX"] else "Fix the FIX lines first (top to bottom).")
if sys.stdin and sys.stdin.isatty() and os.name == "nt":
    input("\nPress Enter to close...")
