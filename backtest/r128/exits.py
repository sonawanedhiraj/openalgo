import sys
from itertools import product
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

root, source, out = map(Path, sys.argv[1:4])
out.mkdir(exist_ok=True, parents=True)


def prepare(prefix):
    trades = pd.read_csv(source / (prefix + "gap0.015_red0.009_v5.csv"), parse_dates=["dt"])
    if trades.dt.duplicated().any():
        raise ValueError("multiple picks")
    bars = []
    for db, lo, hi in [
        ("backtest/redbar_fno_2021/bars.duckdb", 2021, 2023),
        ("db/historify_pre_restore_20261212.duckdb", 2024, 2026),
    ]:
        d = duckdb.connect(str(root / db), read_only=True)
        d.execute("set threads=4")
        d.register("chosen", trades[trades.dt.dt.year.between(lo, hi)][["symbol", "dt"]])
        bars.append(
            d.sql("""select symbol,dt,cast((timestamp-epoch(dt)-13500)/60 as int) as m,open,high,low,close,volume from market_data join chosen using(symbol)
 where interval='1m' and exchange='NSE' and timestamp between epoch(dt)+13500 and epoch(dt)+35040
 order by dt,m""").df()
        )
        d.close()
    b = pd.concat(bars)
    if b.duplicated(["dt", "m"]).any():
        raise ValueError("duplicates")
    b.to_parquet(out / (prefix + "raw.parquet"))
    print(prefix, len(trades), len(b), flush=True)


if "prepare" in sys.argv:
    for prefix in ("", "fo_"):
        prepare(prefix)


def costs(value, sell):
    return (np.minimum(20, 0.0003 * value) + 0.000031701 * value) * 1.18 + value * (
        0.00025 if sell else 0.00003
    )


def run(prefix, bp, rate, capital, leverage):
    tag = f"{int(capital)}_{leverage}"
    t = pd.read_csv(source / (prefix + "gap0.015_red0.009_v5.csv"), parse_dates=["dt"])
    b = pd.read_parquet(out / (prefix + "raw.parquet"))

    def panel(col):
        return (
            b.pivot(index="dt", columns="m", values=col)
            .reindex(index=t.dt, columns=range(360))
            .to_numpy(float)
        )

    o, h, low_px, c, v = map(panel, ["open", "high", "low", "close", "volume"])
    if not (
        np.allclose(o[:, 0], t.op)
        and np.allclose(c[:, 4], t.signal)
        and np.allclose(o[:, 6], t.entry)
        and np.allclose(o[:, 355], t.ex)
        and np.allclose((c[:, :5] * v[:, :5]).sum(1), t.v5)
    ):
        raise ValueError("source mismatch")
    if not ((t.op / t.prev > 1.015) & (t.signal / t.op < 0.991)).all():
        raise ValueError("signal mismatch")
    cap = np.where((h > low_px) & (v > 0), np.floor(v * rate), 0)
    px = np.nan_to_num((o + h + low_px + c) / 4)
    want = np.floor(np.minimum(capital * leverage, t.v5.to_numpy() * 0.01) / t.signal.to_numpy())
    fills = np.diff(np.minimum(cap[:, 6:11].cumsum(1), want[:, None]), axis=1, prepend=0)
    qty = fills.sum(1)
    sales = fills * px[:, 6:11] * (1 - bp / 10000)
    proceeds = sales.sum(1)
    entry = proceeds / np.maximum(qty, 1)
    fees = costs(sales, True).sum(1)
    n = len(t)
    idx = np.arange(n)
    # Work a cover order until complete or 15:14. Mark any balance separately.
    cover = np.zeros((n, 356))
    charges = np.zeros_like(cover)
    residual = np.zeros_like(cover)
    adverse = np.zeros_like(cover)
    for start in range(12, 356):
        left = qty.copy()
        worst = np.nanmax(h[:, 6:start], axis=1)
        for m in range(start, 360):
            ids = np.flatnonzero(left)
            if not len(ids):
                break
            amount = np.minimum(left[ids], cap[ids, m])
            val = amount * px[ids, m] * (1 + bp / 10000)
            worst[ids] = np.fmax(worst[ids], h[ids, m])
            cover[ids, start] += val
            charges[ids, start] += costs(val, False)
            left[ids] -= amount
        adverse[:, start] = (entry - worst) * qty - fees
        residual[:, start] = left
        mark = left * o[:, 355] * 1.1
        cover[:, start] += mark
        charges[:, start] += costs(mark, False)

    def touch(mask):
        return np.where(mask.any(1), mask.argmax(1) + 12, 360)

    levels = [0, 0.5, 1, 1.5, 2, 2.5, 3, 4, 5, 6, 8]
    stops = {
        s: touch(h[:, 11:355] >= entry[:, None] * (1 + s / 100)) if s else np.full(n, 360)
        for s in levels
    }
    targets = {
        s: touch(low_px[:, 11:355] <= entry[:, None] * (1 - s / 100)) if s else np.full(n, 360)
        for s in levels + [10, 12]
    }
    rows = []
    years = t.dt.dt.year.to_numpy()
    combos = list(
        product(
            stops, targets, [45, 75, 105, 135, 165, 195, 225, 255, 285, 315, 330, 340, 350, 355]
        )
    )
    for sl, tp, end in [
        (s, tg, m)
        for s in [1.25, 1.5, 1.75, 2.75, 3, 3.25]
        for tg in [0, 7, 8, 9]
        for m in range(300, 346, 5)
    ]:
        if sl not in stops:
            stops[sl] = touch(h[:, 11:355] >= entry[:, None] * (1 + sl / 100))
        if tp not in targets:
            targets[tp] = touch(low_px[:, 11:355] <= entry[:, None] * (1 - tp / 100))
        if (sl, tp, end) not in combos:
            combos.append((sl, tp, end))
    for sl, tp, end in combos:
        when = np.minimum(np.minimum(stops[sl], targets[tp]), end)
        cost = fees + charges[idx, when]
        net = proceeds - cover[idx, when] - cost
        r = {
            "capital": capital,
            "leverage": leverage,
            "universe": prefix or "all",
            "bp": bp,
            "rate": rate,
            "sl": sl,
            "tp": tp,
            "end": end,
            "unclosed": int((residual[idx, when] > 0).sum()),
            "partial": int((qty < want).sum()),
            "net": net.sum(),
            "fees": cost.sum(),
            "dd": 0,
            "low": capital,
        }
        for year in range(2021, 2027):
            mask = years == year
            pnl = net[mask]
            equity = capital + pnl.cumsum()
            r[str(year)] = 100 * pnl.sum() / capital
            r["dd"] = min(
                r["dd"],
                100 * (equity / np.maximum.accumulate(np.maximum(capital, equity)) - 1).min(),
            )
            r["low"] = min(r["low"], (equity - pnl + adverse[idx, when][mask]).min())
        rows.append(r)
        if (sl, tp, end) in picks:
            pd.DataFrame(
                {
                    "dt": t.dt,
                    "symbol": t.symbol,
                    "qty": qty,
                    "entry": entry,
                    "exit_min": when,
                    "fees": cost,
                    "pnl": net,
                    "residual": residual[idx, when],
                }
            ).to_csv(out / f"{prefix}ledger_{tag}_{bp}_{rate}_{sl}_{tp}_{end}.csv", index=False)
    df = pd.DataFrame(rows)
    df["train"] = df[["2021", "2022", "2023"]].min(axis=1)
    df["floor"] = df[["2021", "2022", "2023", "2024", "2025"]].min(axis=1)
    df["ok"] = (df.unclosed == 0) & (df.low >= capital * leverage * 0.26)
    df.to_csv(out / f"{prefix}grid_{tag}_{bp}_{rate}.csv", index=False)
    print(
        prefix,
        bp,
        rate,
        "passes",
        sum(df.floor > 30),
        sum(df.ok & (df.floor > 30)),
        "eligible",
        df.ok.sum(),
        flush=True,
    )
    for col in ["train", "floor"]:
        print(df[df.ok].nlargest(1, col).round(2).to_string(index=False), flush=True)


picks = {
    (3, 4, 340),
    (2.5, 10, 350),
    (1.5, 8, 315),
    (3, 0, 340),
    (4, 0, 330),
    (0, 0, 355),
    (0, 0, 340),
}
if "finalists" in sys.argv:
    for universe in ["", "fo_"]:
        run(universe, 10, 0.05, 500000, 2.5)
elif "prepare" not in sys.argv:
    for prefix in ["fo_", ""]:
        for capital, leverage in [(1000000, 2), (500000, 2), (300000, 2), (500000, 2.5)]:
            for bp, rate in [(10, 0.05), (15, 0.05), (10, 0.025), (15, 0.025)]:
                run(prefix, bp, rate, capital, leverage)
