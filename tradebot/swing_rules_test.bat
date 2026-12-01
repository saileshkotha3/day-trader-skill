@echo off
rem Our CALL-day rules as daily swing trades, tested on NIFTY 500. Needs Kite login today.
cd /d %~dp0
python swing_rules_test.py
pause
