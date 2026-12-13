@echo off
title Red Bar Dec 2026 real options
cd /d C:\workspace\ai-trade-agent\openalgo
set PYTHONIOENCODING=utf-8
set PYTHONPATH=.
.venv\Scripts\python.exe -u backtest\redbar_fno\dec2026\run_dec.py > backtest\redbar_fno\dec2026\run_dec.log 2>&1
type backtest\redbar_fno\dec2026\run_dec.log
pause
