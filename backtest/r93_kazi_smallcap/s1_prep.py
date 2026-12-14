# ruff: noqa  -- one-off research script, kept as run
"""R93 stage 1 - from the separate Kite store data/bars_smallcap.duckdb (m1, IST timestamps) + the historify daily export data/daily.parquet:
candidate days (first 15m candle close >= +5% vs prev daily close) in the test window, 15m/60m bars around them,
and the candidate-day 1m paths. threads=1 (mounted-folder IO is flaky under parallel reads)."""

import os

import duckdb

os.makedirs("data/duck_tmp", exist_ok=True)
con = duckdb.connect()
con.execute(
    "SET temp_directory='data/duck_tmp'; SET memory_limit='1500MB'; SET threads=2; SET enable_progress_bar=false"
)
T0, T1 = "2024-12-12", "2026-12-11"
con.execute("ATTACH 'data/bars_smallcap.duckdb' AS sc (READ_ONLY)")
con.execute("CREATE TEMP VIEW m1 AS SELECT symbol, ts, open, high, low, close, volume FROM sc.m1")
con.execute("""CREATE TEMP TABLE d1 AS SELECT symbol, make_timestamp(("timestamp" + 19800) * 1000000)::DATE bar_date,
  open, high, low, close, volume FROM read_parquet('data/daily.parquet')""")
con.execute("COPY d1 TO 'data/d1.parquet' (FORMAT parquet)")
print(con.sql("SELECT min(ts), max(ts), count(*), count(DISTINCT symbol) FROM m1"))
con.execute("""CREATE TEMP TABLE f15 AS SELECT symbol, ts::DATE d, arg_min(open, ts) o, max(high) h, min(low) l, arg_max(close, ts) c, sum(volume) v, count(*) n
  FROM m1 WHERE ts::TIME >= '09:15' AND ts::TIME < '09:30' AND ts::DATE >= DATE '2024-12-01' GROUP BY 1, 2""")
con.execute("""CREATE TEMP TABLE pc AS SELECT symbol, bar_date d, open d_open, lag(close) OVER w prev_close, lag(bar_date) OVER w prev_date
  FROM d1 WINDOW w AS (PARTITION BY symbol ORDER BY bar_date)""")
con.execute(f"""COPY (SELECT f.*, p.prev_close, p.prev_date, p.d_open, f.c/p.prev_close-1 r15, f.o/p.d_open-1 basis_chk
  FROM f15 f JOIN pc p USING (symbol, d) WHERE f.c/p.prev_close-1 >= 0.05 AND f.n >= 10 AND f.d BETWEEN '{T0}' AND '{T1}')
  TO 'data/candidates.parquet' (FORMAT parquet)""")
print(
    con.sql("""SELECT year(d) y, count(*) n5, count(*) FILTER (r15>=.07) n7, count(*) FILTER (r15 BETWEEN .07 AND .10) n7_10,
  count(*) FILTER (abs(basis_chk) > .01) basis_bad FROM read_parquet('data/candidates.parquet') GROUP BY 1 ORDER BY 1""")
)
con.execute(
    "CREATE TEMP TABLE cand AS SELECT DISTINCT symbol, d FROM read_parquet('data/candidates.parquet')"
)
for mins, name, back in ((15, "b15", 7), (60, "b60", 160)):
    con.execute(f"""COPY (WITH w AS (SELECT symbol, min(d) - {back} lo, max(d) hi FROM cand GROUP BY 1)
      SELECT m.symbol, m.ts::DATE d, (m.ts::DATE + TIME '09:15') + INTERVAL ({mins} * floor(datediff('minute', m.ts::DATE + TIME '09:15', m.ts) / {mins})) MINUTE bts,
        arg_min(open, m.ts) o, max(high) h, min(low) l, arg_max(close, m.ts) c, sum(volume) v
      FROM m1 m JOIN w ON m.symbol = w.symbol AND m.ts::DATE BETWEEN w.lo AND w.hi
      WHERE m.ts::TIME >= '09:15' GROUP BY 1, 2, 3) TO 'data/{name}.parquet' (FORMAT parquet)""")
    print(name, "written", flush=True)
con.execute(
    """COPY (SELECT m.* FROM m1 m JOIN cand c ON m.symbol = c.symbol AND m.ts::DATE = c.d) TO 'data/m1_day.parquet' (FORMAT parquet)"""
)
print("DONE")
