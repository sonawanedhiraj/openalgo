# ruff: noqa  -- one-off research script, kept as run
import sqlite3, pandas as pd, numpy as np

c = sqlite3.connect("file:C:/workspace/ai-trade-agent/openalgo/db/openalgo.db?mode=ro", uri=True)
L = pd.read_sql("select * from redbar_trades", c)
E = pd.read_csv("../out/r104_all_signals_eval.csv.gz", low_memory=False)
E["date"] = E.date.astype(str)
t = L[L.fill == "real"]
for r in t.itertuples():
    print(
        r.trade_date,
        r.symbol,
        r.opt_symbol,
        "lot",
        r.lot_size,
        "| q",
        r.entry_quote,
        r.entry_bid,
        r.entry_ask,
        "oi",
        round(r.entry_oi_lots or 0),
        "fill",
        r.entry_price,
        str(r.entry_at)[11:19],
        "| out",
        r.exit_reason,
        r.exit_quote,
        r.exit_price,
        str(r.exit_at)[11:19],
        "net",
        r.net_pnl,
    )
    e = E[(E.date == r.trade_date) & (E.symbol == r.symbol)]
    for x in e.itertuples():
        print(
            "     REPLAY taken",
            x.taken,
            x.skip,
            "K",
            x.K,
            "oi",
            x.oi_lots,
            x.oi_src,
            "pe",
            x.pe_real,
            "bs",
            x.pe_bs,
            str(x.in_ts)[11:16],
            "| out",
            x.reason,
            "px",
            x.px_real,
            "bs",
            x.px_bs,
            str(x.out_ts)[11:16],
            "real0",
            x.real0,
            "bs0",
            x.bs0,
        )
m = L.merge(E, left_on=["trade_date", "symbol"], right_on=["date", "symbol"], suffixes=("_l", ""))
m["sig"] = pd.to_datetime(m.signal_at) + pd.Timedelta("5h30min")
m["same"] = m.sig == pd.to_datetime(m.bar_end)
print("same signal bar", m.same.mean(), len(m))
print((m.c1_body_pct_l - m.c1_body_pct).describe().round(3).to_dict())
x = m[(m.stock_entry / m.entry - 1).abs() < 0.03]
print(
    "entry px diff % (same bar)",
    ((x.stock_entry / x.entry - 1) * 100)[x.same].describe().round(3).to_dict(),
)
for col in ("c1_open", "c1_high", "c1_low", "c1_close"):
    print(col, ((m[col + "_l"] / m[col] - 1) * 100).describe().round(3).to_dict())
o = m[m.entry_oi_lots.notna() & m.oi_lots.notna()]
print("OI live vs replay")
print(
    o[
        [
            "trade_date",
            "symbol",
            "strike",
            "K",
            "entry_oi_lots",
            "oi_lots",
            "oi_src",
            "reason_l",
            "skip",
        ]
    ]
    .round(0)
    .to_string(max_rows=50)
)
q = L[L.entry_bid.notna() & L.entry_ask.notna() & (L.entry_bid > 0)]
sp = (q.entry_ask - q.entry_bid) / ((q.entry_ask + q.entry_bid) / 2) * 100
print("full spread %", len(q), sp.describe().round(2).to_dict())
