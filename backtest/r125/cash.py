"""Entry-first sensitivity. No filtering for future exit availability."""

import sys
from pathlib import Path

import duckdb
import pandas as pd

root = Path(sys.argv[1])
out = Path(sys.argv[2])
x = pd.read_parquet(root / "matched.parquet")
x = x[(x.delay_in < 3) & ~x.expiry_day].copy()
d = duckdb.connect()
d.register("entries", x)
hits = d.execute(
    """select id, min(ts) as end_ts,arg_min(o.open,ts) as last_price
from entries e join read_parquet(?,union_by_name=true) o
on e.sym=o.underlying and typ=option_type and abs(e.strike-o.strike)<0.00001
and ts::date=ent::date and o.volume>=lot and o.open>0
and ts>=least(ex,ent::date+time '15:20:00') and ts>buy_time and ts::time<='15:29:00'
group by id""",
    [str(root / "*_*.parquet")],
).df()
x = x.merge(hits, how="left", on="id").sort_values(["buy_time", "id"])
result = []
for spread in [0, 0.005, 0.01, 0.0147, 0.0218]:
    cash = 20000
    holds = []
    completed = []
    unresolved = False
    for r in x.itertuples():
        for item in sorted(holds):
            if item[0] >= r.buy_time:
                break
            cash += item[1]
            holds.remove(item)
        buy = r.premium * (1 + spread / 2)
        reserve = buy * (1 + 0.000356301 * 1.18 + 0.00003) + 123.6
        if reserve > cash:
            continue
        if pd.isna(r.end_ts):
            unresolved = True
            break
        cash -= reserve
        sell = r.last_price * r.lot * (1 - spread / 2)
        returned = sell * (1 - 0.000356301 * 1.18 - 0.0015) - 23.6 + 100
        holds.append((r.end_ts, returned))
        completed.append(returned - reserve)
    result.append(
        {
            "spread_pct": spread * 100,
            "priced_trades": len(completed),
            "halted_missing_exit": unresolved,
            "net_before_halt": sum(completed),
        }
    )
df = pd.DataFrame(result)
print(df.to_string(index=False))
df.to_csv(out / "entry_first.csv", index=False, float_format="%.4f")
