# ruff: noqa  -- one-off research script, kept as run
"""R92 stage 1 - candidate days: first 15-min candle (09:15-09:29 1m bars) close >= +5% vs previous daily close.
Stores (R81 2018-12..2025-03, R82 2025-04..2026-11). Also checks d1 vs m1 price basis on the same day."""

import os

import duckdb

os.makedirs("/tmp/duck_tmp", exist_ok=True)  # nosec B108 - local scratch
con = duckdb.connect()
con.execute(
    "SET temp_directory='/tmp/duck_tmp'; SET memory_limit='1500MB'; SET threads=1; SET enable_progress_bar=false"
)
con.execute("ATTACH '../r81_entry/data/bars_r81.duckdb' AS a (READ_ONLY)")
con.execute("ATTACH '../r82_sizing/data/bars_fwd.duckdb' AS b (READ_ONLY)")
con.execute("""CREATE TEMP TABLE d1 AS
  SELECT * FROM a.d1 WHERE bar_date < '2025-04-01' UNION ALL SELECT * FROM b.d1 WHERE bar_date >= '2025-04-01'""")
con.execute("""CREATE TEMP TABLE f15 AS
  WITH m AS (SELECT symbol, ts, open, high, low, close, volume FROM a.m1 WHERE ts < '2025-04-01' AND ts::TIME < '09:30' AND symbol NOT LIKE 'IDX:%'
             UNION ALL SELECT symbol, ts, open, high, low, close, volume FROM b.m1 WHERE ts >= '2025-04-01' AND ts::TIME < '09:30' AND symbol NOT LIKE 'IDX:%')
  SELECT symbol, ts::DATE d, arg_min(open, ts) o, max(high) h, min(low) l, arg_max(close, ts) c, sum(volume) v, count(*) n
  FROM m GROUP BY 1,2""")
con.execute("""CREATE TEMP TABLE pc AS SELECT symbol, bar_date d, open d_open, close d_close, volume d_vol,
  lag(close) OVER w prev_close, lag(bar_date) OVER w prev_date FROM d1 WINDOW w AS (PARTITION BY symbol ORDER BY bar_date)""")
con.execute("""COPY (SELECT f.*, p.prev_close, p.prev_date, p.d_open, f.c/p.prev_close-1 r15, f.o/p.d_open-1 basis_chk
  FROM f15 f JOIN pc p USING (symbol, d) WHERE f.c/p.prev_close-1 >= 0.05 AND f.n >= 10) TO 'data/candidates.parquet' (FORMAT parquet)""")
con.execute("COPY d1 TO 'data/d1.parquet' (FORMAT parquet)")
print(
    con.sql("""SELECT year(d) y, count(*) n5, count(*) FILTER (r15>=0.07) n7, count(*) FILTER (r15>=0.07 AND r15<=0.10) n7_10,
  count(*) FILTER (abs(basis_chk)>0.01) basis_bad FROM read_parquet('data/candidates.parquet') GROUP BY 1 ORDER BY 1""")
)
print(
    con.sql(
        "SELECT year(d) y, count(distinct symbol) syms, count(distinct d) days FROM f15 GROUP BY 1 ORDER BY 1"
    )
)
