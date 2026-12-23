"""Uncapped one-lot R123 replay. Inputs and outputs are private."""

import sys
from itertools import product
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

SPREADS = (0, 0.5, 1, 1.47, 2.18)
EXITS = ["stock", "30m", "60m", "1510"] + [
    f"S{s}T{t}" for s, t in product((10, 20, 30), (20, 40, 60))
]
LIQ = {"any": (0, 0), "10lots": (10, 3), "50lots": (50, 5)}
WINDOWS = {"all": (1, 99), "1-7": (1, 7), "8-14": (8, 14), "15+": (15, 99), "8+": (8, 99)}
STRIKES = ["ATM", "ITM1", "ITM2"]


def cash(a, b, spread):
    u = a * (1 + spread / 200)
    v = b * (1 - spread / 200)
    fee = (40 + (u + v) * 0.000356301) * 1.18 + v * 0.0015 + u * 0.00003
    return v - u - fee, fee


def sell_at(m, h, low, a, label, stock):
    if label == "stock":
        # Intrabar stock events are only known after the minute closes.
        return min(stock + 1, 355)
    if label.endswith("m"):
        return min(m[0] + int(label[:-1]), 355)
    if label == "1510":
        return 355
    stop, target = map(int, label[1:].split("T"))
    hits = np.flatnonzero((low <= a * (1 - stop / 100)) | (h >= a * (1 + target / 100)))
    return min(int(m[hits[0]]) + 1, 355) if len(hits) else 355


def paths(folder):
    signals = pd.read_parquet(folder / "signals.parquet").sort_values("date")
    db = duckdb.connect()
    z = db.execute(
        """select underlying,ts::date as day,hour(ts)*60+minute(ts)-555 as m,
    strike,open,high,low,volume from read_parquet(?,union_by_name=true)
    where volume>0 and open>0 and low>0 and low<=open and high>=open and ts::time between '09:15' and '15:29'
    order by day,underlying,strike,ts""",
        [str(folder / "*_*_*.parquet")],
    ).df()
    # Drop conflicting records rather than averaging strikes or fill prices.
    z = z.drop_duplicates().drop_duplicates(["day", "underlying", "strike", "m"], keep=False)
    grouped = {(day, sym): g for (day, sym), g in z.groupby(["day", "underlying"])}
    audit = []
    rows = []
    for r in signals.itertuples():
        flag = "eligible"
        data = grouped.get((r.date, r.symbol))
        if pd.isna(r.expiry):
            flag = "no listed chain"
        elif r.expiry >= pd.Timestamp("2026-12-23"):
            flag = "still active"
        elif r.expiry <= r.date:
            flag = "expiry day"
        elif abs(r.s0 / r.spot - 1) > 0.03:
            flag = "price mismatch"
        elif data is None:
            flag = "no Dhan prints"
        elif r.lot <= 0 or (data.volume % r.lot != 0).any():
            flag = "lot mismatch"
        audit.append((r.date.year, flag))
        if flag != "eligible":
            continue
        for j, name in enumerate(STRIKES):
            strike = getattr(r, f"s{j}")
            if j and strike <= r.spot:
                continue
            g = data[(data.strike == strike) & (data.volume >= r.lot)]
            before = g[g.m < 15]
            tape = g[g.m >= 16]
            if tape.empty or tape.m.iloc[0] > 18:
                continue
            m = tape.m.to_numpy()
            a = tape.open.iloc[0]
            for label in EXITS:
                if label == "stock" and r.minute < m[0]:
                    continue
                due = sell_at(m, tape.high.to_numpy(), tape.low.to_numpy(), a, label, r.minute)
                i = np.searchsorted(m, due)
                b = tape.open.iloc[i] if i < len(m) else np.nan
                delay = m[i] - due if i < len(m) else np.nan
                rows.append(
                    {
                        "day": r.date,
                        "symbol": r.symbol,
                        "year": r.date.year,
                        "name": name,
                        "expiry": (r.expiry - r.date).days,
                        "exit": label,
                        "prelots": before.volume.sum() / r.lot,
                        "prints": len(before),
                        "premium": a * r.lot,
                        "proceeds": b * r.lot,
                        "delay": delay,
                        "entry_delay": m[0] - 16,
                        "legacy": r.legacy,
                        "stock5": r.net5,
                        "stock10": r.net10,
                    }
                )
    return pd.DataFrame(rows), pd.DataFrame(audit, columns=["year", "status"])


def metrics(g):
    a = g.premium.to_numpy()
    b = g.proceeds.to_numpy()
    ok = np.isfinite(b)
    row = {
        "entries": len(a),
        "n": int(ok.sum()),
        "missing": int(sum(~ok)),
        "median": np.median(a),
        "maximum": max(a),
    }
    for spread in SPREADS:
        net, fee = cash(a, b, spread)
        row[f"net{spread}"] = np.nansum(net)
        if spread == 1.47:
            row["gross"] = np.nansum(b - a)
            row["fees"] = np.nansum(fee)
            row["friction"] = np.nansum((a + b) * spread / 200)
            row["loss_stress"] = np.nansum(net) - sum(a[~ok] * 1.01 + 25)
            row["slow"] = int((g.delay > 2).sum())
            row["wins"] = int(sum(net > 0))
            curve = np.r_[0, np.nancumsum(net)]
            row["drawdown"] = max(np.maximum.accumulate(curve) - curve)
            row["stock5"] = g.stock5[ok].sum()
            row["stock10"] = g.stock10[ok].sum()
            for y in (2024, 2025, 2026):
                v = net[(g.year == y).to_numpy() & ok]
                row[f"n{y}"] = len(v)
                row[f"y{y}"] = sum(v)
                row[f"ex{y}"] = sum(v) - max(v, default=0)
    row["passed"] = (
        row["missing"] == 0
        and row["net2.18"] > 0
        and all(
            row[f"n{y}"] >= 15 and row[f"y{y}"] > 0 and row[f"ex{y}"] > 0
            for y in (2024, 2025, 2026)
        )
    )
    return row


def main(folder, dest):
    dest.mkdir(exist_ok=True, parents=True)
    trades, audit = paths(folder)
    trades.to_parquet(folder / "trades.parquet")
    print(audit.value_counts().unstack(fill_value=0).to_string())
    audit.value_counts().rename("count").reset_index().to_csv(dest / "coverage.csv", index=False)
    results = []
    for (name, label), book in trades.groupby(["name", "exit"]):
        for liq, (qty, mins) in LIQ.items():
            liquid = book[(book.prelots >= qty) & (book.prints >= mins)]
            for window, (lower, upper) in WINDOWS.items():
                g = liquid[liquid.expiry.between(lower, upper)]
                if len(g):
                    results.append(
                        {"strike": name, "exit": label, "liq": liq, "DTE": window, **metrics(g)}
                    )
    table = pd.DataFrame(results)
    table["rank2024"] = table.y2024.where(table.n2024 >= 15).rank(ascending=False, method="first")
    if not np.allclose(table.gross - table.fees - table.friction, table["net1.47"]):
        raise ValueError("Costs do not reconcile")
    table.sort_values("rank2024").to_csv(dest / "grid.csv", index=False, float_format="%.4f")
    print(len(table), table.passed.sum())


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
