@echo off
rem Dip-buy test on NIFTY 200 stocks, 10 years daily. Needs Kite login today. Reads data only.
cd /d %~dp0
python dip_buy_test.py
pause
