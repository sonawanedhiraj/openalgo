@echo off
title R100 Kazi full spec
set PYTHONIOENCODING=utf-8
set PY=C:\workspace\ai-trade-agent\openalgo\.venv\Scripts\python.exe
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r93_kazi_smallcap
%PY% -u fetch_bands_hold.py > data\bands_hold.log 2>&1
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r95_smallcap_momo
%PY% -u r100_feat.py > data\r100_feat.log 2>&1
%PY% -u r100_sim.py main pc > data\r100_sim_main_pc.log 2>&1
%PY% -u r100_sim.py main open > data\r100_sim_main_open.log 2>&1
%PY% -u r100_sim.py hold pc > data\r100_sim_hold_pc.log 2>&1
%PY% -u r100_sim.py hold open > data\r100_sim_hold_open.log 2>&1
%PY% -u r100_eval.py > data\r100_eval.log 2>&1
echo finished
pause
