# ruff: noqa  -- one-off research script, kept as run
"""Red Bar setups 1-3 on F&O stocks, using 1-minute bars from openalgo's historify.duckdb (read-only).

Usage:  python3 run_fno.py <historify.duckdb> <outdir> [workers]
Writes one CSV of trades per symbol to <outdir>/trades/ and skips symbols already done (resumable).
"""

import multiprocessing as mp
import os
import sys

import duckdb
import pandas as pd
import redbar_bt as rb

DB, OUT = sys.argv[1], sys.argv[2]
WORKERS = int(sys.argv[3]) if len(sys.argv) > 3 else 3
TDIR = os.path.join(OUT, "trades_fast")


def symbols():
    c = duckdb.connect(DB, read_only=True)
    s = [
        r[0]
        for r in c.sql(
            "select symbol from data_catalog where interval='1m' and exchange='NSE' order by symbol"
        ).fetchall()
    ]
    c.close()
    return s


def prep(sym):
    c = duckdb.connect(DB, read_only=True)
    d = c.sql(
        f"select timestamp, open, high, low, close from market_data "
        f"where symbol='{sym}' and exchange='NSE' and interval='1m' order by timestamp"
    ).df()
    c.close()
    d.index = pd.to_datetime(d.pop("timestamp"), unit="s") + pd.Timedelta(
        "5h30min"
    )  # UTC epoch -> IST
    d = d[~d.index.duplicated()]
    tod = d.index - d.index.normalize()
    d = d[(tod >= pd.Timedelta("09:15:00")) & (tod < pd.Timedelta("15:30:00"))]
    n = d.groupby(d.index.date).size()
    good = set(n[n >= 350].index)
    return d[[x in good for x in d.index.date]]


def work(sym):
    path = os.path.join(TDIR, f"{sym}.csv")
    if os.path.exists(path):
        return sym, "skip"
    try:
        d = prep(sym)
        if len(d) == 0:
            pd.DataFrame().to_csv(path, index=False)
            return sym, "nodata"
        b30 = (
            d.resample("30min", origin="start_day", offset="9h15min")
            .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
            .dropna()
        )
        e30 = b30.close.ewm(span=5, adjust=False).mean()
        rec = []
        ft = pd.read_csv(f"features/{sym}.csv", usecols=["date", "c1_body_pct"])
        ok = set(ft[ft.c1_body_pct <= -0.9].date)
        for dd, m in d.groupby(d.index.date):
            if str(dd) not in ok:
                continue
            rec += rb.day_trades(m, e30)
        t = pd.DataFrame(rec)
        t.insert(0, "symbol", sym)
        t.to_csv(path + ".tmp", index=False)
        os.replace(path + ".tmp", path)
        return sym, f"{len(t)} trades, {d.index[0].date()}..{d.index[-1].date()}"
    except Exception as e:  # keep going; report at the end
        return sym, f"ERROR {e!r}"


if __name__ == "__main__":
    os.makedirs(TDIR, exist_ok=True)
    syms = symbols()
    todo = [s for s in syms if not os.path.exists(os.path.join(TDIR, f"{s}.csv"))]
    print(f"{len(syms)} symbols, {len(todo)} to do", flush=True)
    with mp.Pool(WORKERS) as p:
        for sym, msg in p.imap_unordered(work, todo):
            print(sym, msg, flush=True)
    print("DONE", flush=True)
