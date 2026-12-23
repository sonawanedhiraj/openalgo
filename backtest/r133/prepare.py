import sys
from pathlib import Path

import duckdb
import pandas as pd

root, ledger, out = map(Path, sys.argv[1:])
out.mkdir(exist_ok=True, parents=True)
t = pd.read_csv(ledger, parse_dates=["date"])
if len(t) != 706 or t.date.nunique() != 706:
    raise ValueError("unexpected ledger")
t.to_csv(out / "original.csv", index=False)
for db, lo, hi in [
    ("backtest/redbar_fno_2021/bars.duckdb", 2021, 2023),
    ("db/historify_pre_restore_20261212.duckdb", 2024, 2026),
]:
    with duckdb.connect(str(root / db), read_only=True) as d:
        d.execute("set threads=4")
        d.register("chosen", t[t.date.dt.year.between(lo, hi)][["symbol", "date"]])
        d.sql("""select symbol,date,cast((timestamp-epoch(date)-13500)/60 as int) as m,open,high,low,close,volume from market_data join chosen using(symbol)
  where interval='1m' and exchange='NSE' and timestamp between epoch(date)+13500 and epoch(date)+35040 order by date,m""").write_parquet(
            str(out / f"bars{lo}.parquet")
        )
