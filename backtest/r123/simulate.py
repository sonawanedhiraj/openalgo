"""Offline only. Run from the repository root with PYTHONPATH set to it."""

import datetime as dt
import logging
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

from services.simplified_stock_engine_core import (
    Position,
    SimplifiedEngineConfig,
    SimplifiedStockEngine,
)

logging.disable(logging.INFO)
CFG = SimplifiedEngineConfig(mode="disabled", max_trades_per_day=6)
ENGINE = SimplifiedStockEngine(config=CFG)
CUTOFF = 355
TIMES = {75: "1030", 135: "1130", 255: "1330"}
SLIPS = (0, 2, 5, 10, 15)


def stream(file):
    pending = pd.DataFrame()
    for batch in pq.ParquetFile(file).iter_batches(batch_size=250000):
        frame = pd.concat([pending, batch.to_pandas()], ignore_index=True)
        mask = frame.session_date == frame.session_date.iloc[-1]
        pending = frame[mask]
        yield from frame[~mask].groupby("session_date", sort=True)
    yield from pending.groupby("session_date")


def panel(frame):
    # Never require future coverage for selection.
    symbols, idx = np.unique(frame.symbol.to_numpy(), return_inverse=True)
    m = frame.m.to_numpy(int)
    matrix = np.full((len(symbols), 375, 5), np.nan)
    matrix[idx, m] = frame[["o", "h", "l", "c", "v"]].to_numpy(float)
    counts = np.bincount(idx * 375 + m, minlength=len(symbols) * 375).reshape(len(symbols), 375)
    o, h, low, c, v = matrix.transpose(2, 0, 1)
    bad = (counts != 1) | (low <= 0) | (h < np.maximum(o, c)) | (low > np.minimum(o, c)) | (v < 0)
    matrix[bad] = np.nan
    return symbols, matrix, int((counts > 1).sum())


def signals(history):
    o, h, low, c, v = history.transpose(2, 0, 1)
    flow = c * v
    eligible = np.isfinite(history).all(axis=(1, 2)) & (c[:, -1] >= 100) & (flow.sum(axis=1) >= 1e8)
    ids = np.flatnonzero(eligible)
    if len(ids) < 50:
        return len(ids), []
    o, h, low, c, v, flow = (z[ids] for z in (o, h, low, c, v, flow))
    now = c[:, -1]
    ret = now / o[:, 0] - 1
    residual = ret - np.median(ret)
    strength = np.abs(residual)
    direction = np.sign(residual)
    vw = flow.sum(axis=1) / v.sum(axis=1)
    old = flow[:, :-15].sum(axis=1) / np.maximum(1, v[:, :-15].sum(axis=1))
    stretch = direction * (now / vw - 1)
    move = direction * (now / c[:, -16] - 1)
    hi = h.max(axis=1)
    lo = low.min(axis=1)
    edge = direction * ((now - lo) / np.maximum(hi - lo, 1e-9) - 0.5)
    spike = v[:, -5:].sum(axis=1) * 6 >= 1.5 * np.maximum(1, v[:, -35:-5].sum(axis=1))
    upper = h[:, :-15].max(axis=1)
    lower = low[:, :-15].min(axis=1)
    failed = np.where(direction > 0, (hi > upper) & (now < upper), (lo < lower) & (now > lower))
    setups = {
        "momentum": (1, strength >= 0.01),
        "contrarian": (-1, strength >= 0.01),
        "drive": (1, (edge >= 0.30) & (stretch > 0) & spike),
        "pullback": (1, (stretch > 0) & (move <= -0.0015) & (move >= -0.0075)),
        "reclaim": (1, (stretch > 0) & (direction * (c[:, -16] - old) <= 0) & (old > 0)),
        "exhaustion": (-1, (stretch >= 0.01) & (move <= -0.002)),
        "failed": (-1, failed & (move <= -0.0015)),
    }
    picks = []
    for name, (mult, mask) in setups.items():
        side = direction * mult
        for label, allowed in (("both", True), ("long", side > 0), ("short", side < 0)):
            valid = np.flatnonzero(mask & allowed & (strength >= 0.01))
            if valid.size:
                j = valid[np.argmax(strength[valid])]
                picks.append((name, label, int(ids[j]), int(side[j])))
    return len(ids), picks


def atr_path(bars, warm=None):
    # Seed Wilder ATR from the first 14 completed five-minute ranges.
    data = bars[:355] if warm is None else np.vstack([warm, bars[:355]])
    five = data.reshape(-1, 5, 5)
    hi = five[:, :, 1].max(axis=1)
    lo = five[:, :, 2].min(axis=1)
    prev = np.r_[data[0, 0], five[:-1, -1, 3]]
    tr = np.maximum(hi, prev) - np.minimum(lo, prev)
    atr = np.zeros_like(tr)
    atr[13] = tr[:14].mean()
    for i in range(14, len(tr)):
        atr[i] = (13 * atr[i - 1] + tr[i]) / 14
    return atr if warm is None else atr[14:]


def settle(a, b, q, s, bp):
    buy, sell = (a, b) if s == 1 else (b, a)
    u = buy * q * (1 + bp / 10000)
    v = sell * q * (1 - bp / 10000)
    fee = (
        (min(20, u * 0.0003) + min(20, v * 0.0003) + (u + v) * 0.000031701) * 1.18
        + v * 0.00025
        + u * 0.00003
    )
    return v - u - fee, fee


def simulate(bars, k, s, warm=None):
    atr = atr_path(bars, warm)
    risk = max(1, 1.5 * atr[k // 5 - 1])
    start = k + 1
    a = bars[start, 0]
    q = ENGINE.calculate_qty(a * 1.0015, risk)[0]
    if q == 0:
        return []
    stop = round(a - s * risk, 2)
    target = a + s * 2 * risk
    eng = SimplifiedStockEngine(config=CFG)
    pos = Position("EQ", a, s * q, stop, dt.datetime(2000, 1, 1), risk)
    eng.positions["EQ"] = pos
    exits = {}
    for m in range(start, CUTOFF):
        o, h, low, c, _ = bars[m]
        adverse, fav = (low, h) if s == 1 else (h, low)

        def stop_fill(level, opening=o):
            return min(level, opening) if s == 1 else max(level, opening)

        if "engine" not in exits:
            if s * (adverse - pos.stop_loss) <= 0:
                exits["engine"] = (m, stop_fill(pos.stop_loss))
            else:
                eng._atr_map["EQ"] = atr[(m + 1) // 5 - 1]
                eng.last_prices["EQ"] = c
                eng.apply_simple_rr_trailing("EQ", c)
                eng._check_global_profit_lock()
        if "fixed" not in exits and s * (adverse - stop) <= 0:
            exits["fixed"] = (m, stop_fill(stop))
            exits.setdefault("target", exits["fixed"])
        if "target" not in exits and s * (fav - target) >= 0:
            exits["target"] = (m, target)
        if len(exits) == 3:
            break
    results = []
    for label in ("engine", "fixed", "target"):
        end, b = exits.get(label, (CUTOFF, bars[CUTOFF, 0]))
        row = {
            "exit": label,
            "minute": end,
            "entry": a,
            "fill": b,
            "qty": q,
            "side": s,
            "gross": s * (b - a) * q,
        }
        for bp in SLIPS:
            row[f"net{bp}"], fee = settle(a, b, q, s, bp)
            if bp == 10:
                row["fees"] = fee
                row["slip"] = (a + b) * q * 0.001
        results.append(row)
    return results


def run(folder, year):
    rows = []
    audit = []
    for date, frame in stream(folder / f"bars{year}.parquet"):
        symbols, matrix, dup = panel(frame)
        for k, time in TIMES.items():
            n, picks = signals(matrix[:, :k])
            cache = {}
            missing = 0
            zero = 0
            for rule, slot, i, s in picks:
                path = matrix[i]
                if not np.isfinite(path[k : CUTOFF + 1]).all():
                    missing += 1
                    continue
                if (i, s) not in cache:
                    cache[i, s] = simulate(path, k, s)
                if not cache[i, s]:
                    zero += 1
                for result in cache[i, s]:
                    rows.append(
                        {
                            "date": date,
                            "time": time,
                            "rule": rule,
                            "slot": slot,
                            "symbol": symbols[i],
                            **result,
                        }
                    )
            audit.append((date, time, dup, n, len(picks), missing, zero))
    pd.DataFrame(rows).to_csv(folder / f"trades{year}.csv", index=False)
    pd.DataFrame(
        audit,
        columns=["date", "time", "duplicate_minutes", "eligible", "selected", "missing", "zero"],
    ).to_csv(folder / f"audit{year}.csv", index=False)
    print(year, len(rows), flush=True)


if __name__ == "__main__":
    for year in sys.argv[2:]:
        run(Path(sys.argv[1]), year)
