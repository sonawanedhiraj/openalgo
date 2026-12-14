@echo off
title R97 open-anchored 15m
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r95_smallcap_momo
set PYTHONIOENCODING=utf-8
set PY=..\..\.venv\Scripts\python.exe
%PY% -u r97_events.py main > data\r97_ev_main.log 2>&1
%PY% -u r95_sim.py maino > data\r97_sim_main.log 2>&1
%PY% -u r97_events.py hold > data\r97_ev_hold.log 2>&1
%PY% -u r95_sim.py holdo > data\r97_sim_hold.log 2>&1
%PY% -u r97_eval.py > data\r97_eval.log 2>&1
echo finished
pause
