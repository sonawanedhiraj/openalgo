@echo off
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r95_smallcap_momo
set PYTHONIOENCODING=utf-8
..\..\.venv\Scripts\python.exe -u r99b_vwap.py > data\r99b_vwap.log 2>&1
echo finished
pause
