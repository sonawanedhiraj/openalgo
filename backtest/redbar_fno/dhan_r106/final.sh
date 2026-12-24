cd /c/workspace/ai-trade-agent/wt-802
export OPTIONS_HISTORY_DATABASE_PATH=C:/workspace/ai-trade-agent/research_db/r104_options.duckdb PYTHONPATH=.
R=C:/workspace/ai-trade-agent/research_db; Q=$R/r106
for p in "price_r106 out2" "v_strike o_strike" "v_mstop o_mstop"; do set -- $p; echo "== $1"; .venv/Scripts/python.exe $Q/$1.py $R/r105/sig_ALL.csv $R/bhav/opt_bhav_2026.parquet none $Q/$2 2>&1 | grep "evaluated\|status\|fallbacks\|Error"; done
cd $Q; sed -i 's#"out/r104#"out2/r104#' cmp.py; $OLDPWD/.venv/Scripts/python.exe cmp.py | grep -v "^[0-9]"
