# ruff: noqa  -- one-off research script, kept as run
"""R97 step 1 (open-anchored: first-15m move measured from the 09:15 open, gap ignored)
R95 step 1 - event table + minute paths for small-cap momentum days.
usage: r95_events.py <period>   period = main (2024-12-12..2026-12-11, R93 store) | hold (2022-01-01..2024-10-24, holdout store)
Event: gap >= 3% OR first-15m close >= +5% vs prev daily close; prev close >= 100; ADV20 >= 1 lakh shares.
All features are known by 09:30 (first 15m bar closed); nothing after 09:30 is used to select events."""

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
    "SET temp_directory='data/duck_tmp'; SET memory_limit='2GB'; SET threads=2; SET enable_progress_bar=false"
)
con.execute(f"ATTACH '{cfg['m1']}' AS sc (READ_ONLY)")
con.execute(f"CREATE TEMP TABLE d1 AS {cfg['daily']}")
# daily features: prev close, ADV20, 250d pivot-high resistance list computed later in python (store 260d highs)
con.execute("""CREATE TEMP TABLE dd AS SELECT symbol, bar_date d, open d_open, high, low, close, volume,
   lag(close) OVER w pc, avg(volume) OVER (PARTITION BY symbol ORDER BY bar_date ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) adv20
   FROM d1 WINDOW w AS (PARTITION BY symbol ORDER BY bar_date)""")
# first 15m / 30m bars and first-15m volume baseline
con.execute("""CREATE TEMP TABLE f AS SELECT symbol, ts::DATE d,
   arg_min(open, ts) FILTER (ts::TIME < '09:30') o15, max(high) FILTER (ts::TIME < '09:30') h15, min(low) FILTER (ts::TIME < '09:30') l15,
   arg_max(close, ts) FILTER (ts::TIME < '09:30') c15, sum(volume) FILTER (ts::TIME < '09:30') v15,
   max(high) FILTER (ts::TIME < '09:45') h30, min(low) FILTER (ts::TIME < '09:45') l30, count(*) FILTER (ts::TIME < '09:30') n15
   FROM sc.m1 WHERE ts::TIME < '09:45' GROUP BY 1, 2""")
con.execute(
    """CREATE TEMP TABLE f2 AS SELECT *, avg(v15) OVER (PARTITION BY symbol ORDER BY d ROWS BETWEEN 20 PRECEDING AND 1 PRECEDING) v15_avg FROM f"""
)
con.execute(f"""CREATE TEMP TABLE ev AS SELECT f.*, dd.pc, dd.d_open, dd.adv20, f.c15/dd.pc-1 r15, f.c15/f.o15-1 r15o, dd.d_open/dd.pc-1 gap,
   f.v15/nullif(f.v15_avg,0) vratio, (f.c15-f.l15)/nullif(f.h15-f.l15,0) cpos
   FROM f2 f JOIN dd ON f.symbol=dd.symbol AND f.d=dd.d
   WHERE f.d BETWEEN '{cfg["lo"]}' AND '{cfg["hi"]}' AND f.n15 >= 10 AND dd.pc >= 100 AND dd.adv20 >= 1e5
     AND f.c15/f.o15-1 >= 0.03""")
# tape: median first-15m return of the WHOLE universe that morning (known at 09:30)
con.execute("""CREATE TEMP TABLE tape AS SELECT f.d, median(f.c15/f.o15-1) tape15, median(f.c15/dd.pc-1) tape15pc, count(*) n_univ
   FROM f JOIN dd ON f.symbol=dd.symbol AND f.d=dd.d WHERE dd.pc > 0 GROUP BY 1""")
con.execute(
    "COPY (SELECT e.*, t.tape15, t.tape15pc FROM ev e LEFT JOIN tape t USING (d)) TO 'data/events_%so.parquet' (FORMAT parquet)"
    % P
)
con.execute(
    "COPY (SELECT symbol, d, high, close FROM dd) TO 'data/daily_%so.parquet' (FORMAT parquet)" % P
)
con.execute(
    """COPY (SELECT m.symbol, m.ts, m.open, m.high, m.low, m.close, m.volume FROM sc.m1 m
   JOIN (SELECT DISTINCT symbol, d FROM ev) e ON m.symbol=e.symbol AND m.ts::DATE=e.d) TO 'data/m1_%so.parquet' (FORMAT parquet)"""
    % P
)
# 15m bars for EMA9 (event day + 7 calendar days before)
con.execute(
    """COPY (WITH w AS (SELECT DISTINCT symbol, d FROM ev)
   SELECT m.symbol, w.d cd, (m.ts::DATE + TIME '09:15') + INTERVAL (15 * floor(datediff('minute', m.ts::DATE + TIME '09:15', m.ts) / 15)) MINUTE bts,
     arg_max(m.close, m.ts) c FROM sc.m1 m JOIN w ON m.symbol=w.symbol AND m.ts::DATE BETWEEN w.d - 7 AND w.d
   WHERE m.ts::TIME >= '09:15' GROUP BY 1, 2, 3) TO 'data/b15_%so.parquet' (FORMAT parquet)"""
    % P
)
print(
    con.sql(
        f"SELECT year(d) y, count(*) events, count(*) FILTER (r15o>=.05) r5o, count(*) FILTER (r15o>=.07) r7o, count(*) FILTER (abs(gap)<.02) smallgap FROM read_parquet('data/events_{P}o.parquet') GROUP BY 1 ORDER BY 1"
    )
)
print("DONE")
