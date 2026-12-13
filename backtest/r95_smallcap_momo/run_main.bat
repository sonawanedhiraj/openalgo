@echo off
title R95 research (main period)
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r95_smallcap_momo
set PYTHONIOENCODING=utf-8
..\..\.venv\Scripts\python.exe -u r95_events.py main > data\ev_main.log 2>&1
findstr /C:"DONE" data\ev_main.log >nul || (echo EVENTS FAILED & pause & exit /b 1)
..\..\.venv\Scripts\python.exe -u r95_sim.py main > data\sim_main.log 2>&1
findstr /C:"DONE" data\sim_main.log >nul || (echo SIM FAILED & pause & exit /b 1)
..\..\.venv\Scripts\python.exe -u r95_search.py > data\search_main.log 2>&1
echo finished
pause
