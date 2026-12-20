# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np, duckdb
from combo import dte

R = "C:/workspace/ai-trade-agent/research_db/"
e = pd.read_csv(R + "out/r104_all_signals_eval.csv.gz", low_memory=False)
import glob

F = pd.concat(
    [
        pd.read_csv(
            f, usecols=["date", "symbol", "turnover_cr_prev20", "gap_pct", "ret5_prev"]
        ).query("date>='2025-12-20'")
        for f in glob.glob(
            "C:/workspace/ai-trade-agent/openalgo/backtest/redbar_fno/features/*.csv"
        )
    ]
)
e = e.merge(F, on=["date", "symbol"], how="left")
print("missing features by month", e[e.turnover_cr_prev20.isna()].groupby("month").size().to_dict())
last = F.sort_values("date").groupby("symbol").turnover_cr_prev20.last()
late = e.date > F.date.max()
e.loc[late, "turnover_cr_prev20"] = e[late].symbol.map(last)
b = (
    duckdb.connect()
    .execute(
        f"select symbol,strftime(date,'%Y-%m-%d') d,any_value(underlying) u from '{R}bhav/opt_bhav_2026.parquet' where date>='2026-11-15' and underlying is not null group by 1,2"
    )
    .df()
    .pivot(index="d", columns="symbol", values="u")
    .sort_index()
)
pc = b.shift(1)
r5 = (b.shift(1) / b.shift(6) - 1) * 100
for i in e[late].index:
    d, s = e.at[i, "date"], e.at[i, "symbol"]
    if s in b.columns and d in b.index:
        e.at[i, "ret5_prev"] = r5.at[d, s]
        e.at[i, "gap_pct"] = (e.at[i, "c1_open"] / pc.at[d, s] - 1) * 100
e["dte"] = e.date.map({x: dte(x) for x in e.date.unique()})
a = e.turnover_cr_prev20 >= 500
e["A"] = a
e["B"] = a & (e.c1_body_pct <= -1.5)
e["C"] = a & (e.ret5_prev >= 0)
e["D"] = (e.turnover_cr_prev20 >= 300) & (e.gap_pct > 0.5)
e["E"] = a & (e.c1_body_pct <= -1.2) & (e.dte >= 10)
e.to_csv("eval2026_flags.csv.gz", index=False)
# which signals each filtered book still needs (first 5 slots/day, not yet evaluated)
need = set()
for r in "ABCDE":
    x = e[e[r]]
    done = x.skip.isin(
        ["oi_below_broker_min", "not_in_fno", "no_option_contract"]
    ) | x.taken.astype(bool)
    print(
        r,
        "signals",
        len(x),
        "already evaluated",
        int(done.sum()),
        "not evaluated",
        int((~done).sum()),
    )
