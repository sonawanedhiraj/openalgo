#!/bin/bash
# R105: fetch -> price loop until none of the filtered books needs another Dhan window
cd /c/workspace/ai-trade-agent/wt-802
export OPTIONS_HISTORY_DATABASE_PATH=C:/workspace/ai-trade-agent/research_db/r104_options.duckdb PYTHONPATH=.
R=C:/workspace/ai-trade-agent/research_db; Q=$R/r105
for it in 1 2 3 4 5 6; do
  uv run python $Q/union.py; n=$(($(wc -l < $Q/need_union.csv) - 1))
  echo "== iteration $it need=$n $(date +%H:%M)"
  [ "$n" -le 0 ] && break
  (cd /c/workspace/ai-trade-agent/openalgo && uv run python $Q/fetch_r105.py $Q/need_union.csv --rate 2) > $Q/fetch_last.log 2>&1
  grep -v "min left" $Q/fetch_last.log | tail -4 | cut -c1-300
  grep -qi "STOPPED\|Traceback" $Q/fetch_last.log && { echo FETCH_STOPPED; break; }
  for r in ALL A B C D E; do uv run python $Q/price_r105.py $Q/sig_$r.csv $R/bhav/opt_bhav_2026.parquet none $Q/out_$r 2>&1 | grep "signals evaluated\|taken status\|Error" | sed "s/^/$r /"; done
done
echo LOOP_DONE
