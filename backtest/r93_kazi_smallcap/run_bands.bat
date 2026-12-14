@echo off
title R94 NSE price bands fetch
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r93_kazi_smallcap
set PYTHONIOENCODING=utf-8
..\..\.venv\Scripts\python.exe -u fetch_bands.py > data\bands.log 2>&1
type data\bands.log
pause
