"""Scalar replay of selected policies. Run after exits.py."""

import sys
from pathlib import Path

import pandas as pd

out = Path(sys.argv[1])


def fill(bar, remaining, sell, rate):
    if bar.high <= bar.low:
        return 0, 0, 0
    q = min(remaining, int(bar.volume * rate))
    value = (bar.open + bar.high + bar.low + bar.close) * q / 4 * (0.999 if sell else 1.001)
    fee = 1.18 * (min(20, value * 0.0003) + value * 0.000031701) + value * (
        0.00025 if sell else 0.00003
    )
    return q, value, fee


def replay(prefix, capital, lev, sl, tp, end, rate=0.05):
    raw = pd.read_parquet(out / (prefix + "raw.parquet"))
    orders = pd.read_csv(
        out / f"{prefix}ledger_{capital}_{lev}_10_{rate}_{sl}_{tp}_{end}.csv", parse_dates=["dt"]
    ).set_index("dt")
    if raw.dt.nunique() != len(orders):
        raise ValueError("count mismatch")
    for day, bars in raw.groupby("dt"):
        order = orders.loc[day]
        size = int(
            min(capital * lev, 0.01 * (bars.iloc[:5].close * bars.iloc[:5].volume).sum())
            / bars.iloc[4].close
        )
        total = sold = bought = fees = closed = 0
        when = end
        for bar in bars.itertuples():
            if 6 <= bar.m <= 10:
                q, value, charge = fill(bar, size - total, True, rate)
                sold += value
                total += q
                fees += charge
            elif 11 <= bar.m < when and total:
                if (sl and bar.high >= sold / total * (1 + sl / 100)) or (
                    tp and bar.low <= sold / total * (1 - tp / 100)
                ):
                    when = bar.m + 1
            elif bar.m >= when:
                q, value, charge = fill(bar, total - closed, False, rate)
                closed += q
                bought += value
                fees += charge
                if closed == total:
                    break
        if (
            total != closed
            or order.qty != total
            or order.exit_min != when
            or abs(order.pnl - (sold - bought - fees)) > 0.01
        ):
            raise ValueError(str(day))
    print(
        prefix,
        capital,
        lev,
        len(orders),
        orders.pnl.sum(),
        (orders.pnl > 0).mean(),
        orders.pnl.min(),
    )


replay("", 1000000, 2, 1.5, 8, 315)
replay("fo_", 1000000, 2, 3, 0, 340)
replay("", 500000, 2.5, 3, 4, 340)
replay("fo_", 500000, 2.5, 2.5, 10, 350)
replay("", 500000, 2.5, 1.5, 8, 315, 0.025)
