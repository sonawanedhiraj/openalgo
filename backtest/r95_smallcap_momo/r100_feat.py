# ruff: noqa  -- one-off research script, kept as run
"""R100 step 1 - trend features for every candidate event (both stores combined so warm-up is long enough).
hema200 = EMA200 of HOURLY closes (60m bars from 09:15) up to the D-1 close; sma200 = 200-day SMA of daily closes up to D-1.
Writes data/trend_hourly.parquet (symbol, d, hema200) and data/trend_daily.parquet (symbol, d, sma200, pclose) for every symbol-day."""

import os

import duckdb
import numpy as np
import pandas as pd

R93 = "../r93_kazi_smallcap/data"
os.makedirs("data/duck_tmp", exist_ok=True)
con = duckdb.connect()
con.execute(
    "SET temp_directory='data/duck_tmp'; SET memory_limit='3GB'; SET threads=4; SET enable_progress_bar=false"
)
con.execute(f"ATTACH '{R93}/bars_smallcap.duckdb' AS a (READ_ONLY)")
con.execute(f"ATTACH '{R93}/bars_smallcap_hist.duckdb' AS h (READ_ONLY)")
q = """SELECT symbol, ts::DATE d, CAST(floor((hour(ts)*60 + minute(ts) - 555) / 60) AS INTEGER) hb, arg_max(close, ts) c
       FROM {t} WHERE ts::TIME >= '09:15' AND ts::TIME < '15:30' GROUP BY 1, 2, 3"""
hb = con.sql(
    f"SELECT * FROM ({q.format(t='h.m1')}) UNION ALL SELECT * FROM ({q.format(t='a.m1')})"
).df()
hb = hb.drop_duplicates(["symbol", "d", "hb"]).sort_values(["symbol", "d", "hb"])
hb["ema"] = hb.groupby("symbol").c.transform(lambda s: s.ewm(span=200, adjust=False).mean())
hb["n"] = hb.groupby("symbol").cumcount() + 1
last = hb.groupby(["symbol", "d"]).agg(ema=("ema", "last"), n=("n", "last")).reset_index()
last["hema200"] = np.where(last.n >= 200, last.ema, np.nan)
last["d_next"] = last.groupby("symbol").d.shift(
    -1
)  # value at D-1 close applies to next trading day
out = last.dropna(subset=["d_next"])[["symbol", "d_next", "hema200"]].rename(
    columns={"d_next": "d"}
)
duckdb.register("o", out)
duckdb.sql("COPY o TO 'data/trend_hourly.parquet' (FORMAT parquet)")
print("hourly bars", len(hb), "symbol-days", len(out), flush=True)
dd = con.sql(
    f"""SELECT symbol, bar_date d, close FROM h.d1 UNION ALL SELECT symbol, bar_date d, close FROM read_parquet('{R93}/d1.parquet')"""
).df()
dd = dd.drop_duplicates(["symbol", "d"], keep="last").sort_values(["symbol", "d"])
dd["sma"] = dd.groupby("symbol").close.transform(lambda s: s.rolling(200).mean())
dd["sma200"] = dd.groupby("symbol").sma.shift(1)
dd["pclose"] = dd.groupby("symbol").close.shift(1)
duckdb.register("p", dd[["symbol", "d", "sma200", "pclose"]])
duckdb.sql("COPY p TO 'data/trend_daily.parquet' (FORMAT parquet)")
print(
    "daily rows",
    len(dd),
    "sma200 known",
    round(dd.sma200.notna().mean(), 3),
    "first date",
    dd.d.min(),
    "DONE",
    flush=True,
)
