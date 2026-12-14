@echo off
title R93 small-cap backtest
cd /d C:\workspace\ai-trade-agent\openalgo\backtest\r93_kazi_smallcap
set PYTHONIOENCODING=utf-8
echo [%time%] stage 1 prep... & ..\..\.venv\Scripts\python.exe -u s1_prep.py > data\s1.log 2>&1
findstr /C:"DONE" data\s1.log >nul || (echo STAGE 1 FAILED - see data\s1.log & pause & exit /b 1)
echo [%time%] stage 2 sim... & ..\..\.venv\Scripts\python.exe -u s2_sim.py > data\s2.log 2>&1
echo [%time%] finished - see data\s2.log
echo BACKTEST_FINISHED >> data\s2.log
pause
