@echo off
rem Stops TradeBot and removes the automatic start.
schtasks /End /TN "TradeBot" >nul 2>&1
schtasks /Delete /TN "TradeBot" /F
echo TradeBot stopped and will no longer start automatically.
pause
