# ruff: noqa  -- one-off research script, kept as run
"""Re-simulate exits of the S1 quality trades (2024-2026) on the stock's 1-minute bars.
Same entry, same stop (first-candle high), same 2R target; varies the time exit and adds a breakeven-stop variant.
Writes exit_variants.csv: one row per trade x variant with exit time and price.  Usage: python3 exit_variants.py <historify.duckdb>
"""

import sys

import duckdb
import pandas as pd

DB = sys.argv[1]
O = pd.read_csv("opt_tune_trades.csv", parse_dates=["t_in"])
T = O[
    (O.setup == "S1a_break_red_k2") & (O.expiry_kind == "near") & (O.strike_kind == "ITM1")
].copy()
T["sl"] = T.entry + T.risk  # short: stop above entry
VARIANTS = {
    "eod1520": ("15:20", False),
    "t1400": ("14:00", False),
    "t1245": ("12:45", False),
    "t1130": ("11:30", False),
    "be_1R_eod": ("15:20", True),
    "be_1R_1245": ("12:45", True),
}
import time


def fetch(sql, tries=6):
    for k in range(tries):  # the mounted DB file gives occasional transient read errors
        try:
            con = duckdb.connect(DB, read_only=True)
            try:
                return con.sql(sql).df()
            finally:
                con.close()
        except duckdb.IOException:
            time.sleep(2 * (k + 1))
    raise RuntimeError("DB read kept failing")


import os

os.makedirs("exits", exist_ok=True)
for sym, g in T.groupby("symbol"):
    if os.path.exists(f"exits/{sym}.csv"):
        continue
    rows = []
    lo = int(pd.Timestamp(g.date.min()).timestamp()) - 19800 + 9 * 3600
    hi = int(pd.Timestamp(g.date.max()).timestamp()) - 19800 + 16 * 3600
    b = fetch(f"""select timestamp, high, low, close from market_data where symbol='{sym}' and exchange='NSE'
                 and interval='1m' and timestamp between {lo} and {hi} order by timestamp""")
    b.index = pd.to_datetime(b.pop("timestamp"), unit="s") + pd.Timedelta("5h30min")
    for r in g.itertuples():
        day = b[
            (b.index >= pd.Timestamp(r.date))
            & (b.index < pd.Timestamp(r.date) + pd.Timedelta(days=1))
        ]
        after = day[day.index > r.t_in]  # entry at the signal bar's close
        tgt = r.entry - 2 * r.risk
        for name, (tstr, be) in VARIANTS.items():
            tcut = pd.Timestamp(f"{r.date} {tstr}")
            sl, px, why, tx = r.sl, None, None, None
            for ts, x in after.iterrows():
                if ts >= tcut:
                    px, why, tx = x.close, "time", ts
                    break
                if x.high >= sl:
                    px, why, tx = sl, "sl" if sl > r.entry else "be", ts
                    break
                if x.low <= tgt:
                    px, why, tx = tgt, "tgt", ts
                    break
                if be and x.low <= r.entry - r.risk:
                    sl = r.entry  # move stop to breakeven once 1R in favour
            if px is None and len(after):
                px, why, tx = after.close.iloc[-1], "time", after.index[-1]
            rows.append(dict(symbol=sym, date=r.date, variant=name, exit=px, t_out=tx, reason=why))
    pd.DataFrame(rows).to_csv(f"exits/{sym}.csv", index=False)
import glob

done = [f for f in glob.glob("exits/*.csv")]
if len(done) == T.symbol.nunique():
    pd.concat(pd.read_csv(f) for f in done).to_csv("exit_variants.csv", index=False)
print(len(done), "of", T.symbol.nunique(), "symbols done")
