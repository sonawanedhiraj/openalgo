"""Dhan rolling put replay. Freeze numeric strike before order submission."""

import sys
from itertools import product
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

EXITS = ["stock", "30m", "60m", "120m", "1430"] + [
    f"S{s}T{t}" for s, t in product([10, 15, 20, 25, 30], [20, 30, 40, 50, 75, 100])
]
STRIKES = ["ATM", "ITM1", "ITM2"]
PRIMARY = ("ITM1", "one", "30m", 8, 10)
CAPITAL = 500000


def load(folder, out):
    t = pd.read_parquet(folder / "signals.parquet").sort_values("date").reset_index(drop=True)
    if len(t) != 537 or t.date.duplicated().any():
        raise ValueError("signal mismatch")
    db = duckdb.connect()
    db.execute("set threads=3")
    z = db.execute(
        """select underlying,ts::date as day,hour(ts)*60+minute(ts)-555 as m,
 strike,open,high,low,close,volume from read_parquet(?,union_by_name=true)
 where volume>0 and open>0 and low>0 and low<=least(open,close) and high>=greatest(open,close)
 and ts::time between '09:15' and '15:14'""",
        [str(folder / "*_*_*.parquet")],
    ).df()
    z = z.drop_duplicates().drop_duplicates(["day", "underlying", "strike", "m"], keep=False)
    slices = {(day, sym): g for (day, sym), g in z.groupby(["day", "underlying"])}
    paths = {}
    audit = []
    for i, r in enumerate(t.itertuples()):
        data = slices.get((r.date, r.symbol))
        flag = "usable"
        if pd.isna(r.expiry):
            flag = "cash_only"
        elif r.expiry >= pd.Timestamp("2026-12-23"):
            flag = "unexpired"
        elif r.date >= r.expiry:
            flag = "expiry_day"
        elif abs(r.s0 / r.signal - 1) > 0.03:
            flag = "reference_mismatch"
        elif data is None:
            flag = "no_prints"
        elif r.lot <= 0 or (data.volume % r.lot != 0).any():
            flag = "lot_mismatch"
        offsets = sum(
            (folder / f"{r.symbol}_{r.date.date()}_{k}.parquet").exists() for k in range(-3, 4)
        )
        audit.append((r.date, r.symbol, flag, offsets, r.lot, r.legacy, r.expiry))
        if flag != "usable":
            continue
        for j, name in enumerate(STRIKES):
            strike = getattr(r, f"s{j}")
            if j and strike <= r.signal:
                continue
            g = data[data.strike.eq(strike)].sort_values("m")
            before = g[g.m < 5]
            if len(before) < 2:
                continue
            paths[i, name] = (
                r,
                strike,
                before.volume.sum() / r.lot,
                before.close.iloc[-1],
                g.m.to_numpy(),
                g.volume.to_numpy() / r.lot,
                g.high.to_numpy(),
                g.low.to_numpy(),
                g[["open", "high", "low", "close"]].mean(axis=1).to_numpy(),
            )
    a = pd.DataFrame(
        audit, columns=["date", "symbol", "status", "files", "lot", "inferred", "expiry"]
    )
    a.to_csv(out / "coverage.csv", index=False)
    print(pd.crosstab(a.date.dt.year, a.status).to_string(), flush=True)
    return t, paths


def costs(u, v):
    return (40 + (u + v) * 0.000356301) * 1.18 + v * 0.0015 + u * 0.00003


def trades(paths, bps, rate):
    rows = []
    for (i, name), path in paths.items():
        r, strike, pre, last, m, volume, high, low, px = path
        for mode in ["one", "scaled"]:
            # Premium budget of 5/10/25k per R129 tier. Set a limit before entry.
            limit = last * 1.1
            budget = CAPITAL * 0.95 if mode == "one" else r.level * 5000
            size = min(1 if mode == "one" else 3, int((budget - 25) // (limit * r.lot * 1.001)))
            if size < 1:
                continue
            good = (high > low) & (volume * rate >= size)
            offer = px * (1 + bps / 10000)
            ok = np.flatnonzero(good & (m >= 6) & (m <= 10) & (offer <= limit))
            if not len(ok):
                continue
            k = ok[0]
            buy = offer[k]
            when = int(m[k])
            valid = m > when
            for label in EXITS:
                if label == "stock":
                    start = int(r.cover_min)
                elif label == "1430":
                    start = 315
                elif label.endswith("m"):
                    start = when + int(label[:-1])
                else:
                    s, target = map(int, label[1:].split("T"))
                    touch = np.flatnonzero(
                        valid & ((low <= buy * (1 - s / 100)) | (high >= buy * (1 + target / 100)))
                    )
                    start = min(int(m[touch[0]]) + 1, 315) if len(touch) else 315
                exits = np.flatnonzero(good & (m >= start))
                u = buy * r.lot * size
                if len(exits):
                    sale = int(exits[0])
                    v = px[sale] * (1 - bps / 10000) * r.lot * size
                    delay = int(m[sale]) - start
                else:
                    v = 0
                    delay = -1
                fee = costs(u, v)
                rows.append(
                    (
                        i,
                        name,
                        mode,
                        label,
                        (r.expiry - r.date).days,
                        pre,
                        strike,
                        size,
                        when,
                        start,
                        delay,
                        u,
                        v,
                        fee,
                        v - u - fee,
                    )
                )
    return pd.DataFrame(
        rows,
        columns=[
            "i",
            "strike_type",
            "mode",
            "exit_rule",
            "dte",
            "prelots",
            "strike",
            "lots",
            "minute",
            "start",
            "delay",
            "paid",
            "sold",
            "fees",
            "net",
        ],
    )


def metrics(t, pnl):
    result = {}
    for yr in range(2021, 2027):
        hits = t.date.dt.year.to_numpy() == yr
        x = pnl[hits]
        eq = CAPITAL + x.cumsum()
        result[f"r{yr}"] = x.sum() / 5000
        result[f"d{yr}"] = 100 * (1 - eq / np.maximum.accumulate(np.maximum(eq, CAPITAL))).max()
        result[f"n{yr}"] = np.count_nonzero(x)
    result["net"] = pnl.sum()
    result["floor"] = min(result[f"r{y}"] for y in range(2021, 2026))
    result["dd"] = max(result[f"d{y}"] for y in range(2021, 2027))
    result["train"] = min(result[f"r{y}"] for y in range(2021, 2024))
    return result


def compare(t, events, bps, rate, out):
    rows = []
    cash = t.net.to_numpy()
    fallback = np.where(t.expiry.isna(), cash, 0)
    for (name, mode, label), block in events.groupby(["strike_type", "mode", "exit_rule"]):
        for dte, liq in product([1, 8, 15], [10, 50]):
            g = block[(block.dte >= dte) & (block.prelots >= liq)]
            key = (name, mode, label, dte, liq)
            p = np.zeros(len(t))
            p[g.i.to_numpy(dtype=int)] = g.net
            if key == PRIMARY:
                detail = (
                    t[["date", "symbol", "signal", "expiry", "lot", "net"]]
                    .rename(columns={"net": "cash"})
                    .join(g.set_index("i"))
                )
                detail["puts"] = p
                detail["hybrid"] = p + fallback
                detail.to_csv(out / f"primary_{bps}_{rate}.csv", index=False)
            for strategy, net in [("puts", p), ("hybrid", p + fallback)]:
                rows.append(
                    dict(
                        strategy=strategy,
                        bps=bps,
                        rate=rate,
                        strike=name,
                        mode=mode,
                        exit=label,
                        dte=dte,
                        liq=liq,
                        puts=len(g),
                        missing=(g.delay < 0).sum(),
                        late=(g.delay > 2).sum(),
                        **metrics(t, net),
                    )
                )
    return pd.DataFrame(rows)


def main():
    folder, out = map(Path, sys.argv[1:3])
    out.mkdir(exist_ok=True, parents=True)
    t, paths = load(folder, out)
    pd.DataFrame([metrics(t, t.net.to_numpy())]).to_csv(out / "cash.csv", index=False)
    for bps, rate in [(75, 0.05), (110, 0.05), (75, 0.025), (50, 0.10)]:
        events = trades(paths, bps, rate)
        grid = compare(t, events, bps, rate, out)
        grid.to_csv(out / f"grid_{bps}_{rate}.csv", index=False)
        print(
            bps,
            rate,
            len(events),
            len(grid),
            len(grid[(grid.floor > 30) & (grid.missing == 0) & (grid.dd <= 21.43)]),
            flush=True,
        )
        if bps == 75 and rate == 0.05:
            events.to_csv(out / "events.csv", index=False)
            if "quick" in sys.argv:
                break


if __name__ == "__main__":
    main()
