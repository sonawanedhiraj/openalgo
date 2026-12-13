@echo off
title R93 small-cap 1m fetch (separate DuckDB)
cd /d C:\workspace\ai-trade-agent\openalgo
set PYTHONPATH=.
echo Fetching 1m bars for 448 small caps into backtest\r93_kazi_smallcap\data\bars_smallcap.duckdb ... progress: backtest\r93_kazi_smallcap\data\fetch.log
.venv\Scripts\python.exe -u backtest\r93_kazi_smallcap\fetch_m1.py > backtest\r93_kazi_smallcap\data\fetch.log 2>&1
type backtest\r93_kazi_smallcap\data\fetch.log | findstr /C:"DONE" /C:"FAIL" /C:"Error"
pause
