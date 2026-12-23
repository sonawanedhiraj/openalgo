"""Read the Historify snapshot without taking a writer connection."""

import sys
from pathlib import Path

import duckdb

folder = Path(sys.argv[2]).resolve()
folder.mkdir(parents=True, exist_ok=True)
db = duckdb.connect(sys.argv[1], read_only=True)
db.execute("set threads=3")
db.execute("set memory_limit='1600MB'")
db.execute("set temp_directory=?", [str(folder / "scratch")])
for year in (2024, 2025, 2026):
    dest = folder / f"bars{year}.parquet"
    print(year, flush=True)
    db.sql(
        """
    select symbol,cast(to_timestamp(timestamp+19800) at time zone 'UTC' as date) as session_date,
    ((timestamp%86400-13500)//60)::integer as m, open o,high h,low l,close c, volume v
    from market_data where exchange='NSE' and interval='1m'
    and timestamp>=epoch(make_date(?,1,1)) and timestamp<epoch(make_date(?,1,1))
    and timestamp%86400 between 13500 and 35940 and timestamp%60=0
    order by session_date,symbol,m
    """,
        params=[year, year + 1],
    ).write_parquet(str(dest), compression="snappy")
    print(
        db.execute(
            "select count(*),count(distinct session_date), count(distinct symbol),max(session_date) from read_parquet(?)",
            [str(dest)],
        ).fetchone()
    )
