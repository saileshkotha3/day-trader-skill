@echo off
rem Restart the background TradeBot, e.g. after replacing bot.py or editing config.json.
schtasks /End /TN "TradeBot" >nul 2>&1
timeout /t 3 /nobreak >nul
schtasks /Run /TN "TradeBot"
echo TradeBot restarted. Check Telegram for "TradeBot started".
pause
