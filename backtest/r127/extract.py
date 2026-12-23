import sys
from pathlib import Path

import duckdb

root = Path(sys.argv[1])
out = Path(sys.argv[2])
out.mkdir(exist_ok=True, parents=True)
for db, start in [
    ("backtest/redbar_fno_2021/bars.duckdb", 2020),
    ("db/historify_pre_restore_20261212.duckdb", 2024),
]:
    d = duckdb.connect(str(root / db), read_only=True)
    d.execute("set threads=4")
    for y in range(start, 2024 if start == 2020 else 2027):
        q = d.sql(
            """
  with b as (select symbol,to_timestamp(timestamp) at time zone 'UTC' as ts,
  (timestamp%86400-13500)//60 as m,open o,high h,low l,close c,volume v
  from market_data where exchange='NSE' and interval='1m'
  and timestamp>=epoch(make_date(?,1,1)) and timestamp<epoch(make_date(?,1,1))
  and timestamp%86400 between 13500 and 35940 and timestamp%60=0)
  select symbol,ts::date as dt,count(*) n,count(distinct m) nm,
  max(o) filter(m=0) op,max(c) filter(m=355) lastpx,sum(c*v) money,
  max(o) filter(m=355) ex,
  """
            + ",".join(
                f"""max(c) filter(m={k - 1}) c{k},max(h) filter(m<{k}) h{k},
  min(l) filter(m<{k}) l{k},sum(c*v) filter(m<{k}) v{k},
  max(o) filter(m={k + 1}) e{k},count(*) filter(m<{k}) n{k}"""
                for k in [5, 15, 45]
            )
            + " from b group by symbol,dt",
            params=[y, y + 1],
        ).df()
        print(y, len(q), q.dt.nunique(), q.dt.max(), (q.n != q.nm).sum(), q.money.median())
        q.to_parquet(out / f"{y}.parquet")
    d.close()
