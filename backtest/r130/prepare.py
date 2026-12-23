import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

root, ledger, signals, old, folder = map(Path, sys.argv[1:])
folder.mkdir(exist_ok=True, parents=True)
research = root.parent / "research_db"
d = duckdb.connect()
d.execute("set threads=4")
d.read_parquet(
    str(root / "backtest/r85_options/data/fo_202[123456].parquet"), union_by_name=True
).create_view("fo")
d.read_parquet(str(research / "bhav/opt_bhav_2026.parquet")).create_view("recent")
t = (
    pd.read_csv(ledger, parse_dates=["dt"])
    .merge(
        pd.read_csv(signals, parse_dates=["dt"])[["dt", "symbol", "signal", "op"]],
        on=["dt", "symbol"],
        validate="1:1",
    )
    .rename(columns={"dt": "date"})
)
if len(t) != 537:
    raise ValueError("picks")
aliases = {
    "ADANIENSOL": ["ADANITRANS"],
    "LTM": ["LTI", "LTIM"],
    "LTF": ["L&TFH"],
    "ETERNAL": ["ZOMATO"],
    "TMPV": ["TATAMOTORS"],
    "SAMMAANCAP": ["IBULHSGFIN"],
    "PATANJALI": ["RUCHI"],
}
d.read_parquet(str(research / "eq_bhav/panel.parquet")).create_view("eq")
eq = (
    d.sql("select date,symbol,open from eq where series='EQ' and date>='2021-01-01'")
    .df()
    .set_index(["date", "symbol"])
    .open.to_dict()
)
t["ticker"] = [
    next(s for s in [r.symbol, *aliases.get(r.symbol, [])] if (r.date, s) in eq)
    for r in t.itertuples()
]
t["exchange_open"] = [eq[r.date, r.ticker] for r in t.itertuples()]
t["raw_signal"] = t.signal
t["signal"] = t.signal * t.exchange_open / t.op
d.register("picks", t)
chain = d.sql("""with f as (
select date,symbol,expiry,strike,lot,oi from fo where opt='PE' and date<='2026-11-13'
union all select date '2021-03-30',symbol,expiry,strike,lot,oi from fo where date='2021-03-26' and symbol='ADANIENT' and opt='PE' and not exists (select 1 from fo where date='2021-03-30')
union all select date,symbol,expiry,strike,lot,oi from recent where opt='PE' and date>'2026-11-13')
select picks.date,picks.symbol,picks.signal,expiry,strike,lot,oi from picks left join f on f.date=picks.date and f.symbol=picks.ticker
qualify expiry=min(expiry) over(partition by picks.date) or expiry is null order by picks.date,strike""").df()
rows = []
for date, g in chain.groupby("date"):
    r = g.iloc[0]
    if pd.isna(r.expiry):
        continue
    lot = r.lot if pd.notna(r.lot) else np.gcd.reduce(g.oi.fillna(0).astype("int64"))
    strikes = g.strike.unique()
    i = np.argmin(abs(strikes - r.signal))
    rows.append(
        dict(
            date=date,
            expiry=r.expiry,
            lot=lot,
            legacy=pd.isna(r.lot),
            **{f"s{j}": strikes[i + j] if i + j < len(strikes) else np.nan for j in range(3)},
        )
    )
f = t.merge(pd.DataFrame(rows), how="left", on="date")
mapping = {}
for path in [research / "r104_options.duckdb", root / "db/options_history.duckdb"]:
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
 and instrument='OPTSTK' and picks_local.expiry<'2026-12-23'""").df()
    for (symbol, day, k), part in cached.groupby(
        ["underlying", cached.ts.dt.date, "strike_offset"]
    ):
        if not (folder / f"{symbol}_{day}_{k}.parquet").exists():
            part.to_parquet(folder / f"{symbol}_{day}_{k}.parquet")
    db.close()
f["security_id"] = f.symbol.map(mapping)
f.to_parquet(folder / "signals.parquet")
for r in f.itertuples():
    for k in range(-3, 4):
        name = f"{r.symbol}_{r.date.date()}_{k}.parquet"
        if (old / name).exists() and not (folder / name).exists():
            pd.read_parquet(old / name).to_parquet(folder / name)
print(
    f.groupby(f.date.dt.year)[["date", "lot", "security_id"]].count(),
    len(list(folder.glob("*_*parquet"))),
)
