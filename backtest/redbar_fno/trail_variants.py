# ruff: noqa  -- one-off research script, kept as run
"""For S1 quality trades that reach the 2R target, test trailing instead of booking at 2R.
Until 2R is touched everything is unchanged (stop = first-candle high). Once 2R is touched:
  lock1R   : stop moves to entry - 1R (locks 1R), no target, exit by 15:20
  trail1R  : stop = lowest low since entry + 1R (ratchets down), exit by 15:20
  trail05R : same with 0.5R
  trail5m  : stop = high of the last completed 5-minute candle, exit by 15:20
  fixed2R  : book at 2R (current rule)
Usage: python3 trail_variants.py <historify.duckdb>  -> trail_variants.csv"""

import sys
import time

import duckdb
import pandas as pd

DB = sys.argv[1]


def fetch(sql, tries=6):
    for k in range(tries):
        try:
            con = duckdb.connect(DB, read_only=True)
            try:
                return con.sql(sql).df()
            finally:
                con.close()
        except duckdb.IOException:
            time.sleep(2 * (k + 1))
    raise RuntimeError("DB read kept failing")


E = pd.read_csv("exit_variants.csv", parse_dates=["t_out"])
O = pd.read_csv("opt_tune_trades.csv", parse_dates=["t_in"])
T = O[(O.setup == "S1a_break_red_k2") & (O.expiry_kind == "near") & (O.strike_kind == "ITM1")]
hit = E[(E.variant == "eod1520") & (E.reason == "tgt")][["symbol", "date"]]
T = T.merge(hit, on=["symbol", "date"])
import glob
import os

os.makedirs("trails", exist_ok=True)
for sym, g in T.groupby("symbol"):
    if os.path.exists(f"trails/{sym}.csv"):
        continue
    rows = []
    lo = int(pd.Timestamp(g.date.min()).timestamp()) - 19800 + 9 * 3600
    hi = int(pd.Timestamp(g.date.max()).timestamp()) - 19800 + 16 * 3600
    b = fetch(f"""select timestamp, high, low, close from market_data where symbol='{sym}' and exchange='NSE'
                 and interval='1m' and timestamp between {lo} and {hi} order by timestamp""")
    b.index = pd.to_datetime(b.pop("timestamp"), unit="s") + pd.Timedelta("5h30min")
    for r in g.itertuples():
        d0 = pd.Timestamp(r.date)
        day = b[(b.index >= d0) & (b.index < d0 + pd.Timedelta(days=1))]
        after = day[day.index > r.t_in]
        h5 = day.high.resample("5min", origin="start_day", offset="9h15min").max()
        tgt, cut = r.entry - 2 * r.risk, d0 + pd.Timedelta("15:20:00")
        for v in ("fixed2R", "lock1R", "trail1R", "trail05R", "trail5m"):
            sl, low, armed, px, why, tx = r.entry + r.risk, r.entry, False, None, None, None
            for ts, x in after.iterrows():
                if ts >= cut:
                    px, why, tx = x.close, "time", ts
                    break
                if x.high >= sl:
                    px, why, tx = sl, "trail" if armed else "sl", ts
                    break
                low = min(low, x.low)
                if not armed and x.low <= tgt:
                    if v == "fixed2R":
                        px, why, tx = tgt, "tgt", ts
                        break
                    armed = True
                if armed:
                    if v == "lock1R":
                        sl = min(sl, r.entry - r.risk)
                    elif v == "trail1R":
                        sl = min(sl, low + r.risk)
                    elif v == "trail05R":
                        sl = min(sl, low + 0.5 * r.risk)
                    elif v == "trail5m":
                        last = h5[h5.index + pd.Timedelta("5min") <= ts + pd.Timedelta("1min")]
                        if len(last):
                            sl = min(sl, last.iloc[-1])
            if px is None:
                px, why, tx = after.close.iloc[-1], "time", after.index[-1]
            rows.append(dict(symbol=sym, date=r.date, variant=v, exit=px, t_out=tx, reason=why))
    pd.DataFrame(rows).to_csv(f"trails/{sym}.csv", index=False)
done = glob.glob("trails/*.csv")
if len(done) == T.symbol.nunique():
    pd.concat(pd.read_csv(f) for f in done).to_csv("trail_variants.csv", index=False)
print(len(T), "target trades;", len(done), "of", T.symbol.nunique(), "symbols done")
