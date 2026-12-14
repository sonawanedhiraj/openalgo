# ruff: noqa  -- one-off research script, kept as run
"""Per stock-day context features for filtering Red Bar trades (all known by 09:20 except where noted).
Usage: python3 features_fno.py <historify.duckdb> <outdir> [workers]  -> <outdir>/features/<SYM>.csv (resumable)
"""

import multiprocessing as mp
import os
import sys

import duckdb
import numpy as np
import pandas as pd

DB, OUT = sys.argv[1], sys.argv[2]
WORKERS = int(sys.argv[3]) if len(sys.argv) > 3 else 4
FDIR = os.path.join(OUT, "features")


def work(sym):
    path = os.path.join(FDIR, f"{sym}.csv")
    if os.path.exists(path):
        return sym, "skip"
    try:
        c = duckdb.connect(DB, read_only=True)
        d = c.sql(
            f"select timestamp, open, high, low, close, volume from market_data "
            f"where symbol='{sym}' and exchange='NSE' and interval='1m' order by timestamp"
        ).df()
        c.close()
        d.index = pd.to_datetime(d.pop("timestamp"), unit="s") + pd.Timedelta("5h30min")
        d = d[~d.index.duplicated()]
        tod = d.index - d.index.normalize()
        d = d[(tod >= pd.Timedelta("09:15:00")) & (tod < pd.Timedelta("15:30:00"))]
        day = d.index.date
        first5 = d[(d.index - d.index.normalize()) < pd.Timedelta("09:20:00")]
        c1 = first5.groupby(first5.index.date).agg(
            c1_open=("open", "first"),
            c1_high=("high", "max"),
            c1_low=("low", "min"),
            c1_close=("close", "last"),
            c1_vol=("volume", "sum"),
        )
        dd = d.groupby(day).agg(
            d_open=("open", "first"),
            d_high=("high", "max"),
            d_low=("low", "min"),
            d_close=("close", "last"),
            d_vol=("volume", "sum"),
            bars=("close", "size"),
        )
        f = dd.join(c1)
        f = f[f.bars >= 350]
        pc = f.d_close.shift(1)
        f["gap_pct"] = (f.d_open / pc - 1) * 100
        f["c1_range_pct"] = (f.c1_high - f.c1_low) / f.c1_open * 100
        f["c1_body_pct"] = (f.c1_close - f.c1_open) / f.c1_open * 100
        f["c1_close_loc"] = (f.c1_close - f.c1_low) / (f.c1_high - f.c1_low).replace(
            0, np.nan
        )  # 0 = at low
        f["c1_rvol"] = f.c1_vol / f.c1_vol.shift(1).rolling(20, min_periods=10).mean()
        tr = pd.concat(
            [f.d_high - f.d_low, (f.d_high - pc).abs(), (f.d_low - pc).abs()], axis=1
        ).max(axis=1)
        f["atr_pct_prev"] = (tr.shift(1).rolling(14, min_periods=10).mean() / pc) * 100
        f["c1_range_atr"] = f.c1_range_pct / f.atr_pct_prev
        sma20 = f.d_close.shift(1).rolling(20, min_periods=15).mean()
        sma50 = f.d_close.shift(1).rolling(50, min_periods=40).mean()
        f["below_sma20"] = pc < sma20
        f["below_sma50"] = pc < sma50
        f["ret5_prev"] = (pc / f.d_close.shift(6) - 1) * 100
        f["turnover_cr_prev20"] = (f.d_close * f.d_vol).shift(1).rolling(
            20, min_periods=10
        ).mean() / 1e7
        f.index.name = "date"
        f.insert(0, "symbol", sym)
        f.drop(columns=["bars"]).to_csv(path + ".tmp")
        os.replace(path + ".tmp", path)
        return sym, f"{len(f)} days"
    except Exception as e:
        return sym, f"ERROR {e!r}"


if __name__ == "__main__":
    os.makedirs(FDIR, exist_ok=True)
    c = duckdb.connect(DB, read_only=True)
    syms = [
        r[0]
        for r in c.sql(
            "select symbol from data_catalog where interval='1m' and exchange='NSE' "
            "and symbol not in ('IDEA','YESBANK') order by symbol"
        ).fetchall()
    ]
    c.close()
    todo = [s for s in syms if not os.path.exists(os.path.join(FDIR, f"{s}.csv"))]
    print(f"{len(syms)} symbols, {len(todo)} to do", flush=True)
    with mp.Pool(WORKERS) as p:
        for s, msg in p.imap_unordered(work, todo):
            if msg.startswith("ERROR"):
                print(s, msg, flush=True)
    print("DONE", flush=True)
