"""Extract only journal-linked stock ticks to a private, local cache."""

import sqlite3
import sys
from pathlib import Path

import duckdb

root, dest = map(Path, sys.argv[1:])
db = duckdb.connect(str(dest))
db.execute("SET threads=4")
db.execute("SET memory_limit='1GB'")
con = sqlite3.connect((root / "db/openalgo.db").resolve().as_uri() + "?mode=ro", uri=True)
rows = con.execute("""SELECT id,symbol,direction,quantity,entry_fill_at,entry_price,
exited_at,exit_price,pnl,charges_inr FROM trade_journal
WHERE strategy_name='trending_equity_intraday' AND mode='sandbox'
AND entry_fill_at < '2026-12-23' AND entry_price>0 AND entry_fill_at IS NOT NULL
AND coalesce(exit_reason,'') NOT LIKE 'phantom%' ORDER BY entry_fill_at""").fetchall()
db.execute("""create table journal(id int,sym varchar,side varchar,qty int,
ent timestamp,price double,ex timestamp,px double,pnl double,fees double)""")
db.executemany("insert into journal values (?,?,?,?,?,?,?,?,?,?)", rows)
db.execute(
    "create table ticks as select 0 as id, now()::timestamp as ts,0::double as p where false"
)
for f in sorted((root / "tick_logs").glob("ticks-*.jsonl")):
    if f.name[6:14] > "20261222" or not f.stat().st_size:
        continue
    print(f.name, flush=True)
    db.execute(
        """INSERT INTO ticks SELECT j.id,t.ts,t.ltp
    FROM read_json(?,ignore_errors=true,format='newline_delimited',columns={ts:'TIMESTAMP',symbol:'VARCHAR',ltp:'DOUBLE'}) t
    JOIN journal j ON t.symbol=j.sym AND t.ts::date=j.ent::date
    WHERE t.ts>=j.ent AND t.ltp>0 AND t.ts::time<='15:21:00'""",
        [str(f)],
    )
db.close()
