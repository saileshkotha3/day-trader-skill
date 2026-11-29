@echo off
rem Makes TradeBot start hidden every time you log in to Windows, and starts it now.
cd /d %~dp0
for /f "delims=" %%p in ('where pythonw 2^>nul') do (set PYW=%%p& goto found)
echo Could not find pythonw.exe. Is Python installed and on PATH?
pause & exit /b 1
:found
schtasks /Create /TN "TradeBot" /TR "\"%PYW%\" \"%~dp0bot.py\" --background" /SC ONLOGON /DELAY 0001:00 /RL LIMITED /F
if errorlevel 1 (echo Could not create the task. Right-click this file and choose "Run as administrator". & pause & exit /b 1)
schtasks /Run /TN "TradeBot"
echo.
echo Done. TradeBot now runs in the background and starts 1 minute after every Windows login.
echo Check Telegram for "TradeBot started". Errors go to %~dp0data\bot.log
pause
