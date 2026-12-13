# ruff: noqa  -- one-off research script, kept as run
"""R98 step 1 - any-15m-candle momentum events. usage: r98_events.py <main|hold>
Event = FIRST 15m candle of the day (aligned 09:15, 09:30, ... ; signal candle must close by 14:30) whose own gain
close/open - 1 >= 5%. Prev close >= 100, ADV20 >= 1 lakh shares, candle has >= 8 traded minutes. Nothing after the candle close is used."""

import os
import sys

import duckdb

P = sys.argv[1]
R93 = "../r93_kazi_smallcap/data"
cfg = {
    "main": dict(
        m1=f"{R93}/bars_smallcap.duckdb",
        daily=f"SELECT symbol, bar_date, open, high, low, close, volume FROM read_parquet('{R93}/d1.parquet')",
        lo="2024-12-12",
        hi="2026-12-11",
    ),
    "hold": dict(
        m1=f"{R93}/bars_smallcap_hist.duckdb",
        daily="SELECT symbol, bar_date, open, high, low, close, volume FROM sc.d1",
        lo="2022-03-01",
        hi="2024-10-24",
    ),
}[P]
os.makedirs("data/duck_tmp", exist_ok=True)
con = duckdb.connect()
con.execute(
    "SET temp_directory='data/duck_tmp'; SET memory_limit='3GB'; SET threads=4; SET enable_progress_bar=false"
)
con.execute(f"ATTACH '{cfg['m1']}' AS sc (READ_ONLY)")
con.execute(f"CREATE TEMP TABLE d1 AS {cfg['daily']}")
con.execute("""CREATE TEMP TABLE dd AS SELECT symbol, bar_date d, open d_open, high, close,
   lag(close) OVER w pc, avg(volume) OVER (PARTITION BY symbol ORDER BY bar_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) adv20
   FROM d1 WINDOW w AS (PARTITION BY symbol ORDER BY bar_date)""")
con.execute(f"""CREATE TEMP TABLE b AS SELECT symbol, ts::DATE d,
   CAST(floor((hour(ts)*60 + minute(ts) - 555) / 15) AS INTEGER) sb,
   arg_min(open, ts) o, max(high) h, min(low) l, arg_max(close, ts) c, sum(volume) v, count(*) n
   FROM sc.m1 WHERE ts::DATE BETWEEN '{cfg["lo"]}' AND '{cfg["hi"]}' AND ts::TIME >= '09:15' AND ts::TIME < '14:30'
   GROUP BY 1, 2, 3""")
con.execute("""CREATE TEMP TABLE ev AS SELECT * FROM (
   SELECT b.symbol, b.d, b.sb, b.o so, b.h sh, b.l sl, b.c sc, b.v sv, b.c/b.o-1 sgain, dd.pc, dd.d_open, dd.adv20, dd.d_open/dd.pc-1 gap, b.c/dd.pc-1 dayret,
     row_number() OVER (PARTITION BY b.symbol, b.d ORDER BY b.sb) rn
   FROM b JOIN dd ON b.symbol=dd.symbol AND b.d=dd.d
   WHERE b.sb BETWEEN 0 AND 20 AND b.n >= 8 AND b.c/b.o-1 >= 0.05 AND dd.pc >= 100 AND dd.adv20 >= 1e5) WHERE rn = 1""")
con.execute("COPY ev TO 'data/events_%sa.parquet' (FORMAT parquet)" % P)
con.execute(
    """COPY (SELECT m.symbol, m.ts, m.open, m.high, m.low, m.close, m.volume FROM sc.m1 m
   JOIN (SELECT DISTINCT symbol, d FROM ev) e ON m.symbol=e.symbol AND m.ts::DATE=e.d) TO 'data/m1_%sa.parquet' (FORMAT parquet)"""
    % P
)
con.execute(
    """COPY (WITH w AS (SELECT DISTINCT symbol, d FROM ev)
   SELECT m.symbol, w.d cd, (m.ts::DATE + TIME '09:15') + INTERVAL (15 * floor(datediff('minute', m.ts::DATE + TIME '09:15', m.ts) / 15)) MINUTE bts,
     arg_max(m.close, m.ts) c FROM sc.m1 m JOIN w ON m.symbol=w.symbol AND m.ts::DATE BETWEEN w.d - 7 AND w.d
   WHERE m.ts::TIME >= '09:15' GROUP BY 1, 2, 3) TO 'data/b15_%sa.parquet' (FORMAT parquet)"""
    % P
)
print(
    con.sql(f"""SELECT year(d) y, count(*) events, count(*) FILTER (sgain>=.07) g7, count(*) FILTER (sb=0) first15,
   count(*) FILTER (sb BETWEEN 1 AND 10) to1145, count(*) FILTER (sb>10) after1145 FROM read_parquet('data/events_{P}a.parquet') GROUP BY 1 ORDER BY 1""")
)
print("DONE")
