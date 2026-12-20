@echo off
rem Run by the bot's /update command (the bot copies this file to %TEMP% first and then exits).
rem Downloads the latest code from GitHub, keeps config.json and data\, runs the self-check, restarts the bot.
set "DST=%~1"
set "PY=%~2"
if "%PY%"=="" set "PY=python"
set "SRC=%TEMP%\tradebot_src"
set "LOG=%DST%\data\update.log"
timeout /t 5 /nobreak >nul
if exist "%SRC%" rmdir /s /q "%SRC%"
git clone --depth 1 --branch ccr-afbbd616-ajxxns https://github.com/saileshkotha3/day-trader-skill.git "%SRC%" > "%LOG%" 2>&1
if errorlevel 1 (
  echo FAILED: download from GitHub failed - see data\update.log > "%DST%\data\update_info.txt"
  goto start
)
git -C "%SRC%" log -1 --format="%%h %%s" > "%DST%\data\update_info.txt"
robocopy "%SRC%\tradebot" "%DST%" /E /XF config.json /XD data __pycache__ /NFL /NDL /NJH /NJS >> "%LOG%" 2>&1
rmdir /s /q "%SRC%"
"%PY%" -m pip install -q -r "%DST%\requirements.txt" >> "%LOG%" 2>&1
"%PY%" "%DST%\check_e.py" > "%DST%\data\update_check.txt" 2>&1
:start
schtasks /Run /TN "TradeBot" >nul 2>&1
if errorlevel 1 start "TradeBot" /min /D "%DST%" "%PY%" bot.py
