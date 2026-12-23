import sys
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd

out, shorts = map(Path, sys.argv[1:3])
u = pd.read_parquet(out / "keys.parquet").set_index("id")
p = pd.read_parquet(out / "rules.parquet")
bars = pd.concat(pd.read_parquet(f) for f in out.glob("bars*.parquet"))


def panel(col):
    return (
        bars.pivot(index="id", columns="m", values=col)
        .reindex(index=u.index, columns=range(360))
        .to_numpy(float)
    )


o, h, lo, c, v = map(panel, ["open", "high", "low", "close", "volume"])
if not (np.allclose(c[:, 4], u.c5) and np.allclose((v[:, :5] * c[:, :5]).sum(1), u.v5)):
    raise ValueError("opening data")
price = np.nan_to_num((o + h + lo + c) / 4)


def fees(value, sell):
    return 1.18 * (np.minimum(0.0003 * value, 20) + 0.000031701 * value) + value * (
        0.00025 if sell else 0.00003
    )


def execution(level, bp, rate, settings):
    cap = np.where((v > 0) & (h > lo), np.floor(v * rate), 0)
    target = np.floor(250000 * level / u.c5.to_numpy())
    parts = np.diff(np.minimum(cap[:, 6:11].cumsum(1), target[:, None]), axis=1, prepend=0)
    qty = parts.sum(1)
    paid = parts * price[:, 6:11] * (1 + bp / 10000)
    entry = paid.sum(1) / np.maximum(qty, 1)
    basefee = fees(paid, False).sum(1)
    for sl, tp, end in settings:
        hit = (lo[:, 11:end] <= entry[:, None] * (1 - sl / 100)) | (
            h[:, 11:end] >= entry[:, None] * (1 + tp / 100)
        )
        start = np.minimum(end, np.where(hit.any(1), hit.argmax(1) + 12, end))
        left = qty.copy()
        cost = basefee.copy()
        proceeds = np.zeros(len(qty))
        worst = np.where(qty > 0, np.inf, 0.0)
        for m in range(6, 360):
            worst = np.where(left > 0, np.fmin(worst, lo[:, m]), worst)
            q = np.where(start <= m, np.minimum(left, cap[:, m]), 0)
            value = q * price[:, m] * (1 - bp / 10000)
            cost += fees(value, True)
            proceeds += value
            left -= q
        net = proceeds - paid.sum(1) - cost
        adverse = np.where(qty > 0, (worst - entry) * qty - cost, 0)
        yield (
            (sl, tp, end),
            pd.DataFrame(
                {
                    "qty": qty,
                    "entry": entry,
                    "fee": cost,
                    "net": net,
                    "adverse": adverse,
                    "remaining": left,
                    "start": start,
                },
                index=u.index,
            ),
        )


def account(bp, rate):
    s = pd.read_csv(shorts / f"risk_{bp}_{rate}_selected.csv", parse_dates=["dt"]).set_index("dt")
    dates = s.index.union(pd.DatetimeIndex(u.dt.unique())).sort_values()
    s = s.reindex(dates).fillna(0)
    return s, dates


s, dates = account(10, 0.025)


def mapping(names, dates):
    return np.array(
        [
            u.index.get_indexer(
                pd.Series(q.id.to_numpy(), index=u.loc[q.id, "dt"]).reindex(dates).fillna(-1)
            )
            for name, q in names
        ]
    )


names = list(p.groupby("rule"))
ids = mapping(names, dates)


def stats(net, adverse, level, remaining, executed, dates):
    rows = {}
    for yr in range(2021, 2027):
        mask = dates.year == yr
        val = net[:, mask]
        eq = 500000 + val.cumsum(1)
        rows[f"r{yr}"] = val.sum(1) / 5000
        rows[f"d{yr}"] = 100 * (1 - eq / np.maximum.accumulate(np.maximum(eq, 500000), axis=1)).max(
            1
        )
        rows[f"n{yr}"] = executed[:, mask].sum(1)
        rows[f"ok{yr}"] = ((eq - val + adverse[:, mask] - 65000 * level[:, mask]).min(1) >= 0) & (
            remaining[:, mask].sum(1) == 0
        )
    return pd.DataFrame(rows)


def grid():
    rows = []
    for level in [1, 2, 3]:
        for (sl, tp, end), z in execution(
            level, 10, 0.025, product([1, 1.5, 2.5], [2, 4, 8], [75, 195, 315])
        ):
            long = z.net.to_numpy()[ids]
            risk = z.adverse.to_numpy()[ids]
            left = z.remaining.to_numpy()[ids]
            sym = u.symbol.to_numpy()[ids]
            valid = (ids >= 0) & (z.qty.to_numpy()[ids] > 0)
            for route in ["solo", "free", "shared"]:
                if route == "solo":
                    use = valid
                elif route == "free":
                    use = valid & (s.level.to_numpy() == 0)
                else:
                    use = valid & (s.level.to_numpy() + level <= 5) & (sym != s.symbol.to_numpy())
                short = route != "solo"
                frame = stats(
                    long * use + short * s.net.to_numpy(),
                    risk * use + short * s.adverse.to_numpy(),
                    level * use + short * s.level.to_numpy(),
                    left * use + short * s.residual.to_numpy(),
                    use,
                    dates,
                )
                frame["rule"] = [name for name, q in names]
                frame = frame.assign(route=route, level=level, sl=sl, tp=tp, end=end)
                rows.append(frame)
    a = pd.concat(rows, ignore_index=True)
    for n, label in [(3, "train"), (5, "full"), (6, "all")]:
        for k, agg in [("r", "min"), ("n", "min"), ("d", "max"), ("ok", "all")]:
            a[label + k] = getattr(a[[f"{k}{y}" for y in range(2021, 2021 + n)]], agg)(axis=1)
    keys = ["rule", "level", "sl", "tp", "end"]
    a = a.merge(
        a[a.route == "solo"][keys + ["trainr", "trainn", "trainok", "allok", "fullr"]],
        on=keys,
        suffixes=("", "_solo"),
    )
    a.to_csv(out / "grid.csv", index=False)
    b = a[
        (a.route != "solo")
        & a.trainok
        & a.trainok_solo
        & (a.trainn_solo >= 15)
        & (a.trainr_solo > 0)
        & (a.trainr > 30)
    ].sort_values(["traind", "trainr"], ascending=[True, False])
    cols = keys + [
        "route",
        "trainr_solo",
        "fullr_solo",
        "trainr",
        "traind",
        "fullr",
        "alld",
        "allok",
        "r2026",
    ]
    print(len(b), b[cols].head(3).to_string(index=False))
    print(
        a[(a.route != "solo") & a.allok & a.allok_solo & (a.fullr > 30) & (a.fullr_solo > 0)]
        .nsmallest(4, "alld")[cols]
        .to_string(index=False)
    )


if __name__ == "__main__":
    grid()
