# ruff: noqa  -- one-off research script, kept as run
"""R94 data: NSE daily price bands (sec_list_DDMMYYYY.csv from nsearchives) for every trading day in the R93 window.
Output data/bands.csv (date, symbol, series, band). Resumable: raw files kept in data/bands_raw/."""

import csv
import datetime as dt
import io
import os
import time

import duckdb
import httpx

os.makedirs("data/bands_raw", exist_ok=True)
days = [
    r[0]
    for r in duckdb.sql(
        "SELECT DISTINCT bar_date FROM read_parquet('data/d1.parquet') WHERE bar_date >= '2024-11-01' ORDER BY 1"
    ).fetchall()
]
H = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.nseindia.com/",
}
cli = httpx.Client(headers=H, timeout=30, follow_redirects=True)
ok = miss = 0
for d in days:
    f = f"data/bands_raw/sec_list_{d:%d%m%Y}.csv"
    if os.path.exists(f) or os.path.exists(f + ".404"):
        ok += os.path.exists(f)
        continue
    url = f"https://nsearchives.nseindia.com/content/equities/sec_list_{d:%d%m%Y}.csv"
    for k in range(3):
        try:
            r = cli.get(url)
            if r.status_code == 200 and b"," in r.content[:200]:
                open(f, "wb").write(r.content)
                ok += 1
                break
            if r.status_code == 404:
                open(f + ".404", "w").write("")
                miss += 1
                break
        except Exception:
            r = None
        time.sleep(2 * (k + 1))
    else:
        print("FAIL", d, getattr(r, "status_code", None), flush=True)
    time.sleep(0.4)
print("downloaded/have", ok, "missing(404)", miss, flush=True)
rows = []
for fn in sorted(os.listdir("data/bands_raw")):
    if not fn.endswith(".csv"):
        continue
    d = dt.datetime.strptime(fn[9:17], "%d%m%Y").date()
    txt = open(f"data/bands_raw/{fn}", encoding="utf-8", errors="ignore").read()
    rd = csv.DictReader(io.StringIO(txt))
    keys = {k.strip().lower(): k for k in (rd.fieldnames or [])}
    sk, ek, bk = keys.get("symbol"), keys.get("series"), keys.get("band")
    if not (sk and bk):
        print("BAD HEADER", fn, rd.fieldnames, flush=True)
        continue
    for row in rd:
        rows.append(
            (
                d.isoformat(),
                row[sk].strip(),
                (row[ek] or "").strip() if ek else "",
                (row[bk] or "").strip(),
            )
        )
with open("data/bands.csv", "w", newline="") as fo:
    w = csv.writer(fo)
    w.writerow(["date", "symbol", "series", "band"])
    w.writerows(rows)
print("DONE rows", len(rows), "days", len({r[0] for r in rows}), flush=True)
