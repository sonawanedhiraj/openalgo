# ruff: noqa  -- one-off research script, kept as run
import sqlite3, pandas as pd, numpy as np

pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_rows", 100)
c = sqlite3.connect("file:C:/workspace/ai-trade-agent/openalgo/db/openalgo.db?mode=ro", uri=True)
L = pd.read_sql("select * from redbar_trades", c)
D = pd.read_sql(
    "select trade_date,universe,candles,red_share,qualifiers,oversold,tradeable,skip_reason,month_net_before from redbar_days",
    c,
)
print(D.to_string())
print(L.groupby(["trade_date", "status", "fill", "reason"], dropna=False).size())
E = pd.read_csv("../out/r104_all_signals_eval.csv.gz", low_memory=False)
E["date"] = E.date.astype(str)
m = L.merge(
    E,
    left_on=["trade_date", "symbol"],
    right_on=["date", "symbol"],
    how="outer",
    suffixes=("_l", ""),
    indicator=True,
)
m = m[m.trade_date.notna() | m.date.isin(L.trade_date)]
print(m.groupby([m.trade_date.fillna(m.date), "_merge"], observed=True).size())
b = m[m._merge == "both"]
print("bar_end agree", (pd.to_datetime(b.signal_at)).head(3).tolist(), b.bar_end.head(3).tolist())
print(
    b[
        [
            "trade_date",
            "symbol",
            "signal_at",
            "bar_end",
            "c1_body_pct_l",
            "c1_body_pct",
            "stock_entry",
            "spot_in",
            "status_l",
            "skip",
            "reason_l",
        ]
    ]
    .head(40)
    .to_string()
)
t = L[L.entry_price.notna() | L.entry_quote.notna()]
print(
    t[
        [
            "trade_date",
            "symbol",
            "signal_at",
            "strike",
            "expiry",
            "lot_size",
            "entry_quote",
            "entry_bid",
            "entry_ask",
            "entry_oi_lots",
            "entry_price",
            "entry_at",
            "exit_quote",
            "exit_price",
            "exit_at",
            "exit_reason",
            "net_pnl",
            "charges_inr",
            "status",
            "fill",
            "reason",
        ]
    ].to_string()
)
x = t.merge(E, left_on=["trade_date", "symbol"], right_on=["date", "symbol"])
print(
    x[
        [
            "trade_date",
            "symbol",
            "strike",
            "K",
            "entry_price",
            "pe_real",
            "pe_bs",
            "exit_price",
            "px_real",
            "px_bs",
            "exit_reason",
            "reason_y",
            "net_pnl",
            "real0",
            "real10",
            "bs0",
            "taken",
            "oi_lots",
            "entry_oi_lots",
            "in_ts",
            "out_ts",
            "exit_at",
        ]
    ].to_string()
)
