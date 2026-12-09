#!/usr/bin/env python3
"""Auto-read Telegram channels you have joined and pass every new post to the tips checker (tips.py).

Bots can't read other people's channels, so this logs in as YOUR Telegram account (read only: it never posts).
Setup once on the PC (about 5 minutes):
  1. pip install telethon
  2. Open https://my.telegram.org -> API development tools -> create an app -> note api_id and api_hash.
  3. In config.json (Notepad) set:
        "tg_api_id": 1234567,
        "tg_api_hash": "the hash",                 <- a SECRET: never paste it anywhere else
        "tip_channels": ["@channelname", "Exact Channel Title"],
        "tip_reader": true
  4. Double-click tg_login.bat in the tradebot folder (or in Command Prompt there: python channel_reader.py login).
     Enter your phone number (+91...) and the code Telegram sends you (and your 2-step password if you have one).
  5. Restart the bot. It starts this reader automatically; send /tipchannels to check it.
WARNING: the login is saved in data/tg_user.session. That file = access to your Telegram account.
Never share it, never upload it. Delete it (and log out the session in Telegram > Settings > Devices) to stop.
"""
import datetime as dt
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
DATA = os.path.join(HERE, "data")
SESSION = os.path.join(DATA, "tg_user")


def cfg_load():
    from backtest import load_cfg
    return load_cfg()


def client(cfg):
    from telethon import TelegramClient
    return TelegramClient(SESSION, int(cfg["tg_api_id"]), cfg["tg_api_hash"])


def login():
    cfg = cfg_load()
    if not cfg.get("tg_api_id") or not cfg.get("tg_api_hash"):
        sys.exit("Put tg_api_id and tg_api_hash in config.json first (see the top of this file).")
    c = client(cfg)
    c.start()  # asks for phone, code, 2FA password in this window
    me = c.loop.run_until_complete(c.get_me())
    print(f"Logged in as {me.first_name}. Channels you can read:")
    for d in c.loop.run_until_complete(c.get_dialogs()):
        if d.is_channel:
            print("  ", d.name, ("@" + d.entity.username) if getattr(d.entity, "username", None) else f"(id {d.id})")
    c.disconnect()


def run():
    import tips
    from telethon import events
    cfg = cfg_load()
    chans = [str(x).strip() for x in cfg.get("tip_channels", []) if str(x).strip()]
    if not chans:
        sys.exit("tip_channels is empty in config.json")
    c = client(cfg)

    async def main():
        await c.connect()
        if not await c.is_user_authorized():
            sys.exit("Not logged in - run:  python channel_reader.py login")
        want, names = [], {}
        async for d in c.iter_dialogs():
            if not d.is_channel and not d.is_group:
                continue
            uname = ("@" + d.entity.username).lower() if getattr(d.entity, "username", None) else ""
            clean = lambda x: re.sub(r"[^a-z0-9@]+", " ", x.lower()).strip()
            for ch in chans:
                if ch.lower() in (uname, d.name.lower(), str(d.id)) or (len(clean(ch)) >= 4 and clean(ch) in clean(d.name)):
                    want.append(d.id)
                    names[d.id] = d.name
        missing = len(chans) - len(want)
        print(f"Channel reader: watching {', '.join(names.values()) or 'nothing'}" + (f" ({missing} not found - join them first)" if missing else ""))
        if not want:
            return
        days = int(cfg.get("tip_backfill_days", 0) or 0)
        if days > 0:  # load past posts once per channel (marker file), so /tips can judge the channel at once
            mpath = os.path.join(DATA, "tips_backfilled.json")
            try:
                done = json.load(open(mpath))
            except (OSError, ValueError):
                done = {}
            since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=days)
            for cid in want:
                key = f"{cid}:{days}"
                if done.get(key):
                    continue
                n = 0
                async for m in c.iter_messages(cid, offset_date=None, reverse=False):
                    if m.date < since:
                        break
                    text = m.raw_text or ""
                    if text.strip():
                        tips.add_inbox(text, names[cid], "", backfill=True, t=m.date.timestamp())
                        n += 1
                done[key] = dt.date.today().isoformat()
                json.dump(done, open(mpath, "w"))
                print(f"backfill {names[cid]}: {n} posts from the last {days} days")

        @c.on(events.NewMessage(chats=want))
        async def on_post(ev):
            text = ev.raw_text or ""
            if text.strip():
                chat = await ev.get_chat()
                uname = getattr(chat, "username", None)
                link = f"https://t.me/{uname}/{ev.id}" if uname else ""
                tips.add_inbox(text, names.get(ev.chat_id, str(ev.chat_id)), link)
                print("tip from", names.get(ev.chat_id), text[:60].replace("\n", " "))

        await c.run_until_disconnected()

    c.loop.run_until_complete(main())


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    login() if (sys.argv[1:] or [""])[0] == "login" else run()
