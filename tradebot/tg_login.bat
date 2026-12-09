@echo off
rem Double-click: one-time login of the channel reader (tips auto-read) to YOUR Telegram account.
cd /d %~dp0
echo Logging the channel reader in to your Telegram account.
echo Have your phone ready: a code will come in the Telegram app.
echo.
python channel_reader.py login
if errorlevel 1 py channel_reader.py login
echo.
echo Done. If it says "Logged in as ...", send /update and then /tipchannels to the bot.
pause
