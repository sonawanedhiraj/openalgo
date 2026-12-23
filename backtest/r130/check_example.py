"""Recheck the complete-exit ATM example directly against cached strikes."""

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

folder, out = map(Path, sys.argv[1:3])
picks = pd.read_parquet(folder / "signals.parquet").sort_values("date").reset_index(drop=True)
db = duckdb.connect()
db.execute("set threads=3")
db.register("picks", picks)
df = db.execute(
    """select p.date,ts,strike,open,high,low,close,volume from read_parquet(?,union_by_name=true) q join picks p on q.underlying=p.symbol and p.date=ts::date and p.s0=q.strike
where volume>0 and low>0 and low<=least(open,close) and high>=greatest(open,close) and ts::time between '09:15' and '15:14' order by ts""",
    [str(folder / "*_*_*.parquet")],
).df()
df = df.drop_duplicates().drop_duplicates(["ts"], keep=False)
df["m"] = df.ts.dt.hour * 60 + df.ts.dt.minute - 555
bars = {day: list(g.itertuples()) for day, g in df.groupby("date")}
events = pd.read_csv(out / "events.csv")
events = events[
    (events.strike_type == "ATM")
    & (events["mode"] == "scaled")
    & (events.exit_rule == "S10T20")
    & (events.dte >= 1)
    & (events.prelots >= 10)
].set_index("i")
rows = []
for i, r in enumerate(picks.itertuples()):
    if pd.isna(r.expiry) or r.expiry >= pd.Timestamp("2026-12-23") or r.expiry <= r.date:
        continue
    tape = bars.get(r.date, [])
    before = [b for b in tape if b.m < 5]
    if len(before) < 2 or sum(b.volume for b in before) < 10 * r.lot:
        continue
    limit = before[-1].close * 1.1
    lots = min(3, int((5000 * r.level - 25) // (1.001 * limit * r.lot)))
    if lots < 1:
        continue
    size = lots * r.lot
    entry = None
    due = 315
    for b in tape:
        valid = b.high > b.low and b.volume >= 20 * size
        price = (b.open + b.close + b.high + b.low) * 0.25
        if entry is None:
            if b.m > 10:
                break
            if b.m >= 6 and valid and price * 1.0075 <= limit:
                entry = price * 1.0075
                start = b.m
        elif b.m >= due:
            if not valid:
                continue
            paid = entry * size
            sold = price * 0.9925 * size
            pnl = (
                sold
                - paid
                - 47.2
                - (paid + sold) * 0.000356301 * 1.18
                - sold * 0.0015
                - paid * 0.00003
            )
            if abs(events.loc[i, "net"] - pnl) > 0.01:
                raise ValueError(str(r.date))
            rows.append((i, start, b.m, pnl))
            break
        elif b.high >= entry * 1.20 or b.low <= entry * 0.90:
            due = b.m + 1
    if entry is not None and (not rows or rows[-1][0] != i):
        raise ValueError("unresolved sale")
if len(rows) != len(events):
    raise ValueError("count")
result = (
    picks[["date", "symbol", "expiry", "net"]]
    .rename(columns={"net": "cash"})
    .join(pd.DataFrame(rows, columns=["i", "entry_min", "sale_min", "put_net"]).set_index("i"))
)
result["hybrid"] = np.where(result.expiry.isna(), result.cash, result.put_net.fillna(0))
print(len(rows), result.put_net.sum(), result.hybrid.sum())
result.to_csv(out / "complete_example.csv", index=False)
