@echo off
rem Swing test on NIFTY 200 stocks (+2% target / -5% stop / 10 days). Needs Kite login today.
cd /d %~dp0
python swing_test.py
pause
