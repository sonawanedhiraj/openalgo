@echo off
title R96 holdout
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r95_smallcap_momo
set PYTHONIOENCODING=utf-8
..\..\.venv\Scripts\python.exe -u r95_events.py hold > data\hold_events.log 2>&1
..\..\.venv\Scripts\python.exe -u r95_sim.py hold > data\hold_sim.log 2>&1
..\..\.venv\Scripts\python.exe -u r96_regime.py hold data\frozen_r96.json > data\regime_hold.log 2>&1
..\..\.venv\Scripts\python.exe -u r96_regime.py main data\frozen_r96.json > data\regime_main_frozen.log 2>&1
echo finished
pause
