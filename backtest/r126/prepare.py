"""R123 signal keys, actual NSE near-month chain and available Dhan coordinates."""

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

signals, bars, bhav, latest, options, alt, folder = map(Path, sys.argv[1:])
folder.mkdir(parents=True, exist_ok=True)
d = duckdb.connect()
d.execute("set threads=3")
d.execute("set memory_limit='1500MB'")
d.read_csv(str(signals / "trades*.csv")).create_view("trades")
d.read_parquet(str(bars / "bars*.parquet")).create_view("bars")
d.read_parquet(str(bhav / "fo_202[456].parquet")).create_view("fo")
d.read_parquet(str(latest)).create_view("recent")
d.execute("""create temp table picks as select date,symbol,entry,minute,net5,net10,c as spot
from trades join bars using(symbol) where session_date=date and m=14 and rule='against'
and cast("time" as int)=930 and side=-1 and exit='target'""")
chain = d.sql("""with f as (
select date,symbol,expiry,strike,lot,oi from fo where opt='PE' and date<='2026-11-13'
union all select date,symbol,expiry,strike,lot,oi from recent where opt='PE' and date>'2026-11-13')
select picks.*,expiry,strike,lot,oi from picks left join f using(date,symbol)
qualify expiry=min(expiry) over(partition by date) or expiry is null order by date,strike""").df()
if chain.date.nunique() != 299:
    raise ValueError("Expected 299 distinct R123 days")
chain.to_parquet(folder / "chain.parquet")
rows = []
for date, group in chain.groupby("date"):
    g = group.drop_duplicates("strike").reset_index(drop=True)
    r = g.iloc[0]
    if pd.isna(r.expiry):
        rows.append({"date": date, "symbol": r.symbol})
        continue
    lot = r.lot if pd.notna(r.lot) else np.gcd.reduce(g.oi.fillna(0).astype("int64"))
    i = (g.strike - r.spot).abs().idxmin()
    rows.append(
        {
            "date": date,
            "symbol": r.symbol,
            "spot": r.spot,
            "expiry": r.expiry,
            "lot": lot,
            "legacy": pd.isna(r.lot),
            "minute": r.minute,
            "net5": r.net5,
            "net10": r.net10,
            **{f"s{j}": g.strike.iloc[i + j] if i + j < len(g) else np.nan for j in range(3)},
        }
    )
f = pd.DataFrame(rows)
mapping = {}
for path in [alt, options]:
    db = duckdb.connect(str(path), read_only=True)
    mapping.update(
        db.sql(
            "select symbol,security_id from dhan_underlyings where instrument='OPTSTK'"
        ).fetchall()
    )
    db.register("picks_local", f)
    cached = db.sql("""select underlying,ts,strike,open,high,low,close,volume,options_ohlcv.spot as ref,strike_offset
    from options_ohlcv join picks_local on underlying=symbol and ts::date=date
    where option_type='PE' and expiry_code=1 and expiry_flag='MONTH' and interval='1'
    and instrument='OPTSTK' and expiry<'2026-12-23'""").df()
    for (symbol, day, k), part in cached.groupby(
        ["underlying", cached.ts.dt.date, "strike_offset"]
    ):
        part.to_parquet(folder / f"{symbol}_{day}_{k}.parquet")
    db.close()
f["security_id"] = f.symbol.map(mapping)
f.to_parquet(folder / "signals.parquet")
print(f.count())
print(f.loc[f.security_id.isna() & f.expiry.notna(), "symbol"].unique())
print(f.loc[f.legacy.eq(True), ["symbol", "lot"]].to_string(index=False))
