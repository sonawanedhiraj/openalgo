@echo off
title R98 any-15m candle
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r95_smallcap_momo
set PYTHONIOENCODING=utf-8
set PY=..\..\.venv\Scripts\python.exe
%PY% -u r98_events.py main > data\r98_ev_main.log 2>&1
%PY% -u r98_sim.py main > data\r98_sim_main.log 2>&1
%PY% -u r98_events.py hold > data\r98_ev_hold.log 2>&1
%PY% -u r98_sim.py hold > data\r98_sim_hold.log 2>&1
%PY% -u r98_eval.py > data\r98_eval.log 2>&1
echo finished
pause
