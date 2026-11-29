@echo off
rem Pull the latest TradeBot code from GitHub into this folder. Keeps config.json and data\.
cd /d %~dp0
set SRC=%TEMP%\tradebot_src
if exist "%SRC%" rmdir /s /q "%SRC%"
git clone --depth 1 --branch ccr-afbbd616-ajxxns https://github.com/saileshkotha3/day-trader-skill.git "%SRC%"
if errorlevel 1 (echo Download failed. Is Git installed and are you signed in to GitHub? & pause & exit /b 1)
robocopy "%SRC%\tradebot" "%~dp0." /E /XF config.json /XD data __pycache__ /NFL /NDL /NJH /NJS
rmdir /s /q "%SRC%"
call "%~dp0restart_bot.bat"
echo.
echo Updated. Check Telegram for "TradeBot started... Strategy: Put/Call day".
python "%~dp0check_e.py"
