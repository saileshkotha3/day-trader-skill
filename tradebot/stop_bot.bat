@echo off
rem Stops the background TradeBot (it starts again at next login if autostart is installed).
schtasks /End /TN "TradeBot"
echo TradeBot stopped.
pause
