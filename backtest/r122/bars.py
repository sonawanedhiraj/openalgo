"""Add a separate R79 minute-bar sensitivity sample to a private cache."""

import sys
from pathlib import Path

import duckdb

db = duckdb.connect(sys.argv[1])
db.execute("set timezone='Asia/Kolkata'")
db.execute(
    """create or replace table minute_data as
with bars as (
select parse_filename(filename,true) sym,
to_timestamp(timestamp)::timestamp ts,open as p,high,low from read_parquet(?,filename=true))
select j.id,ts,p,high,low from bars join journal j on replace(j.sym,'&','_')=bars.sym
and j.ent::date=ts::date where ts>j.ent and p>0 and ts::time<='15:20:00'
and j.ent<'2026-11-14' and j.pnl is not null""",
    [str(Path(sys.argv[2]) / "*.parquet")],
)
print(
    db.execute(
        "select count(distinct id),count(distinct id) filter(where ts::time='15:20:00'),count(*) from minute_data"
    ).fetchall()
)
