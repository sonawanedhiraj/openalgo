@echo off
title R96 regime search
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r95_smallcap_momo
set PYTHONIOENCODING=utf-8
..\..\.venv\Scripts\python.exe -u r96_regime.py main > data\regime_main.log 2>&1
echo finished
pause
