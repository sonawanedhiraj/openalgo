"""Build a private input file from R122 journal, NSE contract list and Dhan catalogue."""

import sys
from pathlib import Path

import duckdb

root = Path(sys.argv[1])
root.mkdir(exist_ok=True, parents=True)
d = duckdb.connect(sys.argv[2], read_only=True)
d.sql(
    "create temp view contracts as from read_parquet('"
    + Path(sys.argv[3]).resolve().as_posix().replace("'", "''")
    + "')"
)
d.execute(
    "attach '" + Path(sys.argv[4]).resolve().as_posix().replace("'", "''") + "' as opt (read_only)"
)
d.execute(
    "attach '" + Path(sys.argv[5]).resolve().as_posix().replace("'", "''") + "' as alt (read_only)"
)
d.sql("""with listed as (select date::date as day,symbol,min(expiry::date) expiry from contracts
where expiry>=date group by all),
chain as (select day,b.symbol,l.expiry,b.opt as cp,b.strike,b.lot from contracts b join listed l
on b.date=l.day and b.symbol=l.symbol and b.expiry=l.expiry where b.lot>0)
select j.id, j.sym,j.ent,j.ex,j.pnl-j.fees as equity,j.pnl as gross,j.price,if(j.side='LONG','CE','PE') as typ,
coalesce(u.security_id,v.security_id) as security_id,c.expiry,c.strike,c.lot from journal j left join chain c on
c.symbol=j.sym and c.day=j.ent::date and c.cp=if(j.side='LONG','CE','PE')
left join opt.dhan_underlyings u on j.sym=u.symbol and u.instrument='OPTSTK'
left join alt.dhan_underlyings v on j.sym=v.symbol and v.instrument='OPTSTK'
where j.pnl is not null qualify row_number() over(partition by j.id order by abs(c.strike-j.price),c.strike)=1
order by j.ent""").df().to_parquet(root / "inputs.parquet")
