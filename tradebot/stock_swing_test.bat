@echo off
rem Stock swing backtest: NIFTY 200, 8 years, Monthly/Weekly/Daily + VCP layers. Needs Kite login today.
cd /d %~dp0
python stock_swing.py test
pause
