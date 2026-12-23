"""Prepare ranked, size-independent R123 short paths using local Historify bars."""

import sys
from collections import deque
from pathlib import Path

import numpy as np
import pandas as pd
import pyarrow.parquet as pq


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


SCANS = (15, 30, 45, 75, 135, 255)


def rank(data, prior, typical):
    price = data[:, -1, 3]
    opening = data[:, 0, 0]
    gap = opening / prior - 1
    v = data[:, :, 4].sum(axis=1)
    cash = (data[:, :, 3] * data[:, :, 4]).sum(axis=1)
    ok = (
        np.isfinite(data).all(axis=(1, 2))
        & (typical > 0)
        & (np.abs(gap) <= 0.15)
        & (price >= 100)
        & (cash >= 1e8)
    )
    n = int(ok.sum())
    if n < 50:
        return n, False, []
    ret = price / opening - 1
    rel = ret - np.median(ret[ok])
    candidates = np.flatnonzero(
        ok & (np.abs(rel) >= 0.01) & (v >= typical * 3) & (gap * np.sign(rel) <= -0.01)
    )
    order = candidates[np.argsort(-np.abs(rel[candidates]), kind="stable")]
    return n, bool(len(order) and rel[order[0]] < 0), order[rel[order] < 0]


def path(z, k, warm):
    if not np.isfinite(z[k:356]).all():
        return None
    start = k + 1
    a = z[start, 0]
    risk = max(1, 1.5 * atr_path(z, warm)[k // 5 - 1])
    stop = round(a + risk, 2)
    target = a - 2 * risk
    end = 355
    fill = z[end, 0]
    for i in range(start, 355):
        if z[i, 1] >= stop:
            end, fill = i, max(stop, z[i, 0])
            break
        if z[i, 2] <= target:
            end, fill = i, target
            break
    out = {"price": a, "risk": risk}
    for limit in (30, 60, 355):
        cutoff = min(355, start + limit)
        out[f"t{limit}"] = min(end, cutoff)
        out[f"p{limit}"] = fill if end < cutoff else z[cutoff, 0]
    return out


def build(base, dest):
    dest.mkdir(exist_ok=True, parents=True)
    past = deque(maxlen=20)
    previous = {375: {}, 360: {}}
    rows = []
    audit = []
    for year in (2024, 2025, 2026):
        for date, frame in stream(base / f"bars{year}.parquet"):
            symbols, bars, dup = panel(frame)
            if dup:
                raise ValueError("Duplicate minute")
            today = pd.DataFrame({k: bars[:, :k, 4].sum(axis=1) for k in SCANS}, index=symbols)
            if len(past) >= 10:
                hist = pd.concat(past, keys=range(len(past))).groupby(level=1)
                med = hist.median().where(hist.count() >= 10).reindex(symbols)
                for cut, prev in previous.items():
                    prior = np.array([prev[x][-1, 3] if x in prev else np.nan for x in symbols])
                    for k in SCANS:
                        n, gate, picks = rank(bars[:, :k], prior, med[k].to_numpy())
                        audit.append((date, cut, k, n, gate, len(picks)))
                        for j, i in enumerate(picks):
                            sym = symbols[i]
                            result = path(bars[i], k, prev[sym])
                            rows.append(
                                {
                                    "date": date,
                                    "cut": cut,
                                    "k": k,
                                    "gate": gate,
                                    "rank": j + 1,
                                    "symbol": sym,
                                    "valid": result is not None,
                                    **(result or {}),
                                }
                            )
            past.append(today)
            valid = np.isfinite(bars).all(axis=2)
            for cut in previous:
                previous[cut] = {
                    symbols[i]: bars[i, cut - 70 : cut].copy()
                    for i in np.flatnonzero(valid[:, :cut].all(axis=1))
                }
        print(year, len(rows), flush=True)
    pd.DataFrame(rows).to_csv(dest / "paths.csv", index=False)
    pd.DataFrame(audit, columns=["date", "cut", "k", "eligible", "gate", "shorts"]).to_csv(
        dest / "scans.csv", index=False
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]), Path(sys.argv[2]))
