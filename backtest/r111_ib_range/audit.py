# ruff: noqa: E741
"""R111 audit: premise check, risk size, same-bar bound, sample trades."""
import numpy as np
import pandas as pd
import r111_ib_range as m

df = m.load()
for sym in ("NIFTY", "BANKNIFTY"):
    days = m.day_frames(df, sym)
    ibr = np.array([h - l for _, h, l, _ in days])
    avg = pd.Series(ibr).shift(1).rolling(20).mean().to_numpy()
    rows = []
    for i, (d, h, l, b) in enumerate(days):
        if np.isnan(avg[i]):
            continue
        rh, rl = b[:, 2].max(), b[:, 3].min()
        rows.append(dict(wide=ibr[i] / avg[i] >= 1.25, inside=(rh <= h) and (rl >= l),
                         broke_one=(rh > h) != (rl < l), broke_both=(rh > h) and (rl < l),
                         ib_bps=(h - l) / l * 1e4))
    r = pd.DataFrame(rows)
    print(sym, "\n", r.groupby("wide")[["inside", "broke_one", "broke_both", "ib_bps"]].mean().round(3))
    t = pd.read_csv(f"out/trades_{sym}_2R.csv")
    risk_bps = (t.entry * 0 + 1)  # placeholder
    print("median IB range bps on wide days:", r[r.wide].ib_bps.median().round(1),
          "-> risk 0.2x =", (0.2 * r[r.wide].ib_bps.median()).round(1), "bps; cost 6 bps =",
          (6 / (0.2 * r[r.wide].ib_bps.median())).round(2), "R")
    print(t.groupby("why").gross_bps.agg(["size", "mean"]).round(1))
print(pd.read_csv("out/trades_NIFTY_2R.csv").tail(6).round(1).to_string())
