cd /c/workspace/ai-trade-agent/wt-802
export OPTIONS_HISTORY_DATABASE_PATH=C:/workspace/ai-trade-agent/research_db/r104_options.duckdb PYTHONPATH=.
R=C:/workspace/ai-trade-agent/research_db; Q=$R/r106; cp $Q/need.csv $Q/todo.csv
for it in 1 2 3 4 5 6; do
  (cd /c/workspace/ai-trade-agent/openalgo && uv run python $R/r105/fetch_r105.py $Q/todo.csv --rate 2) > $Q/fetch_last.log 2>&1
  grep -v "min left" $Q/fetch_last.log | tail -4 | cut -c1-300
  grep -qi "STOPPED\|Traceback" $Q/fetch_last.log && { echo FETCH_STOPPED; exit 1; }
  uv run python $Q/price_r106.py $R/r105/sig_ALL.csv $R/bhav/opt_bhav_2026.parquet none $Q/out 2>&1 | tail -6
  cp $Q/out/r104_need_fetch.csv $Q/todo.csv; n=$(($(wc -l < $Q/todo.csv)-1)); echo "iter $it need $n"; [ $n -le 0 ] && break
done
echo LOOP_DONE
