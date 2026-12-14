# ruff: noqa  -- one-off research script, kept as run
"""R92 stage 2 - resample the 1m stores to 15m and 60m (NSE buckets anchored at 09:15) for all symbols, year by year,
plus the full 1m path of every candidate day. threads=1: the mounted store reads are flaky under parallel IO."""

import os
import sys

import duckdb

os.makedirs("/tmp/duck_tmp", exist_ok=True)  # nosec B108 - local scratch
os.makedirs("data/b15", exist_ok=True)
os.makedirs("data/b60", exist_ok=True)
con = duckdb.connect()
con.execute(
    "SET temp_directory='/tmp/duck_tmp'; SET memory_limit='1500MB'; SET threads=1; SET enable_progress_bar=false"
)
con.execute("ATTACH '../r81_entry/data/bars_r81.duckdb' AS a (READ_ONLY)")
con.execute("ATTACH '../r82_sizing/data/bars_fwd.duckdb' AS b (READ_ONLY)")


def src(y):
    if y < 2025:
        return f"SELECT * FROM a.m1 WHERE ts >= '{y}-01-01' AND ts < '{y + 1}-01-01' AND ts < '2025-04-01' AND symbol NOT LIKE 'IDX:%'"
    return (
        f"SELECT * FROM b.m1 WHERE ts >= '{y}-01-01' AND ts < '{y + 1}-01-01' AND ts >= '2025-04-01' AND symbol NOT LIKE 'IDX:%'"
        + (
            " UNION ALL SELECT * FROM a.m1 WHERE ts >= '2025-01-01' AND ts < '2025-04-01' AND symbol NOT LIKE 'IDX:%'"
            if y == 2025
            else ""
        )
    )


for y in range(2018, 2027):
    for mins, od in ((15, "b15"), (60, "b60")):
        f = f"data/{od}/{y}.parquet"
        if os.path.exists(f):
            continue
        con.execute(f"""COPY (SELECT symbol, ts::DATE d,
              (ts::DATE + TIME '09:15') + INTERVAL ({mins} * floor(datediff('minute', ts::DATE + TIME '09:15', ts) / {mins})) MINUTE bts,
              arg_min(open, ts) o, max(high) h, min(low) l, arg_max(close, ts) c, sum(volume) v
            FROM ({src(y)}) WHERE ts::TIME >= '09:15' GROUP BY 1,2,3) TO '{f}.tmp' (FORMAT parquet)""")
        os.replace(f + ".tmp", f)
        print(y, od, flush=True)
if not os.path.exists("data/m1_day.parquet"):
    con.execute(
        "CREATE TEMP TABLE cand AS SELECT DISTINCT symbol, d FROM read_parquet('data/candidates.parquet')"
    )
    con.execute("""COPY (SELECT m.* FROM (SELECT * FROM a.m1 WHERE ts < '2025-04-01' UNION ALL SELECT * FROM b.m1 WHERE ts >= '2025-04-01') m
        JOIN cand c ON m.symbol = c.symbol AND m.ts::DATE = c.d) TO 'data/m1_day.parquet.tmp' (FORMAT parquet)""")
    os.replace("data/m1_day.parquet.tmp", "data/m1_day.parquet")
print("DONE", flush=True)
