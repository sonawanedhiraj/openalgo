# ruff: noqa  -- one-off research script, kept as run
"""R95 holdout data: Kite 1m bars 2022-01-01..2024-10-24 (+ daily 2020-06..2024-10) for the 448 small/micro caps into a SEPARATE store
(data/bars_smallcap.duckdb, table m1) - historify is not touched. Resumable (table `done`). Read-only on live services.
  run_fetch.bat  (or: set PYTHONPATH=. && .venv\\Scripts\\python.exe -u backtest\\r93_kazi_smallcap\\fetch_m1.py)"""

import datetime as dt
import json
import os
import sys
import time

import duckdb
import pandas as pd

sys.path.insert(0, os.getcwd())
from database.auth_db import get_auth_token_broker, get_first_available_api_key
from utils.httpx_client import get_httpx_client

D = "backtest/r93_kazi_smallcap/data"
T = json.load(open(f"{D}/tokens.json"))
LO, HI = dt.date(2022, 1, 1), dt.date(2024, 10, 24)
auth, _ = get_auth_token_broker(get_first_available_api_key())
cli = get_httpx_client()
H = {"X-Kite-Version": "3", "Authorization": f"token {auth}"}
last = [0.0]


def get(tok, a, b):
    for k in range(6):
        w = 0.36 - (time.time() - last[0])
        if w > 0:
            time.sleep(w)
        last[0] = time.time()
        r = cli.get(
            f"https://api.kite.trade/instruments/historical/{tok}/minute",
            params={"from": f"{a} 09:00:00", "to": f"{b} 15:35:00"},
            headers=H,
        )
        if r.status_code == 200:
            return r.json()["data"]["candles"]
        time.sleep(1.5 * (k + 1))
    print("FAIL", tok, a, b, r.status_code, r.text[:120], flush=True)
    return None


con = duckdb.connect(f"{D}/bars_smallcap_hist.duckdb", config={"memory_limit": "1GB", "threads": 2})
con.execute(
    "create table if not exists m1(symbol varchar, ts timestamp, open double, high double, low double, close double, volume bigint)"
)
con.execute("create table if not exists done(symbol varchar)")
con.execute(
    "create table if not exists d1(symbol varchar, bar_date date, open double, high double, low double, close double, volume bigint)"
)
con.execute("create table if not exists done_d(symbol varchar)")
done = {x[0] for x in con.execute("select symbol from done").fetchall()}
t0 = time.time()
fails = 0
for i, (s, tok) in enumerate(T.items(), 1):
    if s not in {x[0] for x in con.execute("select symbol from done_d").fetchall()}:
        r = None
        for k in range(6):
            w = 0.36 - (time.time() - last[0])
            if w > 0:
                time.sleep(w)
            last[0] = time.time()
            r = cli.get(
                f"https://api.kite.trade/instruments/historical/{tok}/day",
                params={"from": "2020-06-01 09:00:00", "to": "2024-10-24 15:35:00"},
                headers=H,
            )
            if r.status_code == 200:
                break
            time.sleep(1.5 * (k + 1))
        if r is not None and r.status_code == 200:
            dc = r.json()["data"]["candles"]
            if dc:
                dd = pd.DataFrame(
                    [x[:6] for x in dc], columns=["ts", "open", "high", "low", "close", "volume"]
                )
                dd["bar_date"] = pd.to_datetime(dd.ts.str[:10]).dt.date
                dd["symbol"] = s
                dd["volume"] = (
                    pd.to_numeric(dd.volume, errors="coerce")
                    .fillna(0)
                    .clip(lower=0, upper=2**62)
                    .astype("int64")
                )
                con.execute(
                    "insert into d1 select symbol,bar_date,open,high,low,close,volume from dd"
                )
            con.execute("insert into done_d values (?)", [s])
    if s in done:
        continue
    rows, ok, a = [], True, LO
    while a <= HI:
        e = min(a + dt.timedelta(days=59), HI)
        c = get(tok, a, e)
        if c is None:
            ok = False
            break
        rows += c
        a = e + dt.timedelta(days=1)
    if not ok:
        fails += 1
        continue  # not marked done -> retried on the next run
    if rows:
        df = pd.DataFrame(
            [x[:6] for x in rows], columns=["ts", "open", "high", "low", "close", "volume"]
        )
        df["ts"] = pd.to_datetime(df.ts.str[:19])
        df["symbol"] = s
        df = df.drop_duplicates("ts")
        df["volume"] = (
            pd.to_numeric(df.volume, errors="coerce")
            .fillna(0)
            .clip(lower=0, upper=2**62)
            .astype("int64")
        )
        con.execute("insert into m1 select symbol,ts,open,high,low,close,volume from df")
    con.execute("insert into done values (?)", [s])
    if i % 25 == 0:
        con.execute("CHECKPOINT")
    print(f"{i}/{len(T)} {s} rows={len(rows)} {time.time() - t0:.0f}s", flush=True)
con.execute("CHECKPOINT")
print(
    "DONE",
    "fails",
    fails,
    con.execute("select count(*), count(distinct symbol) from m1").fetchone(),
    flush=True,
)
