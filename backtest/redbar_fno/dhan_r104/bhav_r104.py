# ruff: noqa  -- one-off research script, kept as run
"""R104: NSE F&O bhavcopies for 2026-11-16 -> 2026-12-18 (the R85 store ends 2026-11-13), public
NSE archive, parsed with backtest/r85_options/fetch_bhav.py's parser, merged with the 2026 rows of
r85_options/data/fo.duckdb into one stock-option parquet (close, OI, lot, underlying per contract).
    uv run python bhav_r104.py <fo.duckdb> <out_dir>"""

import datetime as dt
import os
import sys
import time

import duckdb
import httpx
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "r85_options"))
from fetch_bhav import H, parse, urls  # noqa: E402

FO, OUT = sys.argv[1:3]
raw = os.path.join(OUT, "raw")
os.makedirs(raw, exist_ok=True)
frames = []
d = dt.date(2026, 11, 14)
cli = httpx.Client(headers=H, timeout=30, follow_redirects=True)
while d <= dt.date(2026, 12, 18):
    if d.weekday() < 5:
        p = os.path.join(raw, f"{d:%Y%m%d}.zip")
        if not os.path.exists(p):
            for u in urls(d):
                r = cli.get(u)
                if r.status_code == 200 and r.content[:2] == b"PK":
                    open(p, "wb").write(r.content)
                    break
            time.sleep(0.5)
        if os.path.exists(p):
            frames.append(parse(open(p, "rb").read(), d))
        else:
            print("no bhavcopy", d)
    d += dt.timedelta(days=1)
new = pd.concat(frames)
new = new[new.kind == "OPT"]
c = duckdb.connect(FO, read_only=True)
old = c.sql("select * from fo where kind='OPT' and date>='2025-12-01'").df()
cols = [
    x
    for x in [
        "date",
        "symbol",
        "expiry",
        "strike",
        "opt",
        "close",
        "settle",
        "contracts",
        "oi",
        "lot",
        "underlying",
    ]
    if x in new.columns
]
allo = pd.concat([old[[x for x in cols if x in old.columns]], new[cols]], ignore_index=True)
allo["date"] = pd.to_datetime(allo.date)
allo["expiry"] = pd.to_datetime(allo.expiry)
allo.to_parquet(os.path.join(OUT, "opt_bhav_2026.parquet"), index=False)
print("new days", new.date.nunique(), "rows", len(allo), "max", allo.date.max())
