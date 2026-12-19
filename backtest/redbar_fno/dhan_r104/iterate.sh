#!/bin/bash
# R104 fetch->price loop until the live replay needs no more Dhan windows
cd /c/workspace/ai-trade-agent/wt-802
export OPTIONS_HISTORY_DATABASE_PATH=${RESEARCH_DIR:-C:/workspace/ai-trade-agent/research_db}/r104_options.duckdb PYTHONPATH=.
R=${RESEARCH_DIR:-C:/workspace/ai-trade-agent/research_db}
for it in 1 2 3 4 5 6 7 8; do
  uv run python backtest/redbar_fno/dhan_r104/price_r104.py $R/r104_signals.csv $R/bhav/opt_bhav_2026.parquet C:/workspace/ai-trade-agent/openalgo/db/historify.duckdb $R/out 2>&1 | grep -v "WARNING\|INFO" | tail -5
  n=$(($(wc -l < $R/out/r104_need_fetch.csv) - 1))
  echo "== iteration $it need_fetch=$n $(date +%H:%M)"
  [ "$n" -le 0 ] && break
  uv run python backtest/redbar_fno/dhan_r104/fetch_r104.py $R/out/r104_need_fetch.csv --rate ${RATE:-1} > $R/fetch_last.log 2>&1; grep -v "WARNING\|INFO\|min left" $R/fetch_last.log | tail -3
  grep -q STOPPED <(tail -3 $R/fetch_last.log 2>/dev/null) && break
done
