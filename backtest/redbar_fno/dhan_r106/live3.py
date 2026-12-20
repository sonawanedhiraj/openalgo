# ruff: noqa  -- one-off research script, kept as run
import sqlite3
from common import *

c = sqlite3.connect("file:C:/workspace/ai-trade-agent/openalgo/db/openalgo.db?mode=ro", uri=True)
L = pd.read_sql("select * from redbar_trades where fill='real'", c)
F = pd.read_csv("out2/r104_all_signals_eval.csv.gz", low_memory=False)
F["trade_date"] = F.date.astype(str)
F = F[F.status == "priced"]
m = L.merge(F, on=["trade_date", "symbol"])
m = m[m.strike == m.K]
m["r0"] = [net(r.pe_real, r.px_real, r.lot, r.trade_date, 0) for r in m.itertuples()]
print(
    "live trades",
    len(L),
    "net",
    round(L.net_pnl.sum()),
    "| matched",
    len(m),
    "live",
    round(m.net_pnl.sum()),
    "replay 0%",
    round(m.r0.sum()),
    "replay 1%",
    round(m.real10.sum()),
)
print(
    "entry fill vs replay %",
    ((m.entry_price / m.pe_real - 1) * 100).round(2).tolist(),
    "exit %",
    ((m.exit_price / m.px_real - 1) * 100).round(2).tolist(),
)
print(
    "median cost per leg: entry",
    ((m.entry_price / m.pe_real - 1) * 100).median().round(2),
    "exit",
    ((1 - m.exit_price / m.px_real) * 100).median().round(2),
)
