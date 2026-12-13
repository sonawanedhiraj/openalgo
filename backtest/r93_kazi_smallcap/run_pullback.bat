@echo off
title R94 pullback backtest
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r93_kazi_smallcap
set PYTHONIOENCODING=utf-8
..\..\.venv\Scripts\python.exe -u s3_pullback.py > data\s3.log 2>&1
echo done - see data\s3.log
pause
