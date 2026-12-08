"""WhatsApp alerts through CallMeBot (free for personal use).

Setup (once, about 2 minutes):
  1. Save the number +34 644 71 81 99 in your phone contacts (name it CallMeBot).
  2. From WhatsApp send it:  I allow callmebot to send me messages
  3. It replies with your apikey.
  4. In config.json set  "whatsapp_alerts": true,  "whatsapp_phone": "+91XXXXXXXXXX",  "whatsapp_apikey": "<the key>"
     (keep config.json private - never paste the key anywhere), then restart the bot and send /whatsapptest.
(Check callmebot.com for the current number if it does not reply.)
"""
import requests

API = "https://api.callmebot.com/whatsapp.php"


def enabled(cfg):
    return bool(cfg.get("whatsapp_alerts") and cfg.get("whatsapp_phone") and cfg.get("whatsapp_apikey"))


def whatsapp(cfg, text, force=False):
    """Send a short WhatsApp message. Returns '' on success, else the reason."""
    if not (force or cfg.get("whatsapp_alerts")):
        return "WhatsApp alerts are off (setting whatsapp_alerts)"
    if not (cfg.get("whatsapp_phone") and cfg.get("whatsapp_apikey")):
        return "whatsapp_phone / whatsapp_apikey missing in config.json"
    text = text.split("\n---")[0][:900]  # alerts: only the plain headline part
    try:
        r = requests.get(API, params={"phone": str(cfg["whatsapp_phone"]).replace(" ", ""), "text": text,
                                      "apikey": cfg["whatsapp_apikey"]}, timeout=20)
        if r.status_code != 200 or "ERROR" in r.text.upper()[:500]:
            return f"CallMeBot answered {r.status_code}: {r.text[:120].strip()}"
        return ""
    except Exception as e:
        return f"WhatsApp send failed: {type(e).__name__}"
