@echo off
title R95 small-cap HOLDOUT fetch 2022-2024
cd /d C:\workspace\ai-trade-agent\openalgo
set PYTHONPATH=.
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe -u backtest\r93_kazi_smallcap\fetch_hist.py > backtest\r93_kazi_smallcap\data\fetch_hist.log 2>&1
type backtest\r93_kazi_smallcap\data\fetch_hist.log | findstr /C:"DONE" /C:"FAIL"
pause
