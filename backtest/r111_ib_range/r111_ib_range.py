# ruff: noqa: B905, E741
"""R111: initial-balance range reversal on wide first-hour days (issue #821).

Rules: PREREGISTRATION.md. Run: uv run python backtest/r111_ib_range/r111_ib_range.py
"""

from __future__ import annotations

import itertools
import os
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
OUT = HERE / "out"
OUT.mkdir(exist_ok=True)
HIST = Path(
    os.environ.get(
        "HISTORIFY_DATABASE_PATH", r"C:\workspace\ai-trade-agent\openalgo\db\historify.duckdb"
    )
)
CACHE = HERE / "index_1m.parquet"
COST_BPS = 6.0
STOP_SLIP_BPS = 2.0
LOT = {"NIFTY": 65, "BANKNIFTY": 30}


def load() -> pd.DataFrame:
    if CACHE.exists():
        return pd.read_parquet(CACHE)
    con = duckdb.connect(str(HIST), read_only=True)
    df = con.sql(
        """select symbol, timestamp, open, high, low, close from market_data
           where exchange='NSE_INDEX' and interval='1m' and symbol in ('NIFTY','BANKNIFTY')"""
    ).df()
    con.close()
    df["ts"] = pd.to_datetime(df.timestamp, unit="s", utc=True).dt.tz_convert("Asia/Kolkata")
    df["ts"] = df.ts.dt.tz_localize(None)
    df = df.drop(columns="timestamp").sort_values(["symbol", "ts"]).reset_index(drop=True)
    df.to_parquet(CACHE)
    return df


def day_frames(df: pd.DataFrame, sym: str) -> list[tuple]:
    d = df[df.symbol == sym].copy()
    d["date"] = d.ts.dt.date
    d["hm"] = d.ts.dt.hour * 100 + d.ts.dt.minute
    out = []
    for date, g in d.groupby("date"):
        ib = g[(g.hm >= 915) & (g.hm < 1015)]
        rest = g[(g.hm >= 1015) & (g.hm <= 1515)]
        if len(ib) < 50 or len(rest) < 200:
            continue
        out.append(
            (
                date,
                ib.high.max(),
                ib.low.min(),
                rest[["hm", "open", "high", "low", "close"]].to_numpy(),
            )
        )
    return out


def sim_day(hi, lo, bars, zone, target):
    """Return list of (side, entry, exit, reason) for one day."""
    rng = hi - lo
    trades = []
    used = set()
    pos = None
    for hm, o, h, l, c in bars:
        if pos is not None:
            side, ent, stop, tgt = pos
            if side == 1:
                if l <= stop:
                    trades.append((1, ent, min(stop, o), "stop"))
                    pos = None
                elif h >= tgt:
                    trades.append((1, ent, max(tgt, o), "target"))
                    pos = None
            else:
                if h >= stop:
                    trades.append((-1, ent, max(stop, o), "stop"))
                    pos = None
                elif l <= tgt:
                    trades.append((-1, ent, min(tgt, o), "target"))
                    pos = None
            if pos is not None and hm >= 1515:
                trades.append((pos[0], pos[1], c, "time"))
                pos = None
            continue
        if hm > 1430:
            continue
        long_px = lo + zone * rng
        short_px = hi - zone * rng
        for side, px in ((1, long_px), (-1, short_px)):
            if side in used:
                continue
            touched = l <= px if side == 1 else h >= px
            if not touched:
                continue
            ent = min(px, o) if side == 1 else max(px, o)
            stop = lo - 0.10 * rng if side == 1 else hi + 0.10 * rng
            risk = abs(ent - stop)
            if target == "2R":
                tgt = ent + side * 2 * risk
            else:
                tgt = hi if side == 1 else lo
            used.add(side)
            # entry bar: stop touched in the same bar counts as a stop
            if (side == 1 and l <= stop) or (side == -1 and h >= stop):
                trades.append((side, ent, stop, "stop"))
            else:
                pos = (side, ent, stop, tgt)
            break
    return trades


def run(days, sym, k, zone, target, wide=True):
    ibr = np.array([hi - lo for _, hi, lo, _ in days])
    avg20 = pd.Series(ibr).shift(1).rolling(20).mean().to_numpy()
    rows = []
    for i, (date, hi, lo, bars) in enumerate(days):
        if np.isnan(avg20[i]):
            continue
        ratio = ibr[i] / avg20[i]
        if wide and ratio < k:
            continue
        if not wide and ratio >= k:
            continue
        for side, ent, ex, why in sim_day(hi, lo, bars, zone, target):
            gross = side * (ex - ent) / ent * 1e4
            net = gross - COST_BPS - (STOP_SLIP_BPS if why == "stop" else 0)
            rows.append(
                dict(sym=sym, date=date, side=side, entry=ent, exit=ex, why=why,
                     ratio=ratio, gross_bps=gross, net_bps=net,
                     net_inr_lot=net / 1e4 * ent * LOT[sym])
            )
    return pd.DataFrame(rows)


def tstat(t: pd.DataFrame) -> float:
    d = t.groupby("date").net_bps.sum()
    return d.mean() / d.std(ddof=1) * np.sqrt(len(d)) if len(d) > 2 else np.nan


def split(y):
    return "train" if y <= 2020 else ("validate" if y <= 2023 else "holdout")


def summary(t: pd.DataFrame) -> dict:
    if t.empty:
        return dict(n=0)
    return dict(
        n=len(t), days=t.date.nunique(), win=(t.net_bps > 0).mean() * 100,
        gross=t.gross_bps.mean(), net=t.net_bps.mean(), t=tstat(t),
        inr_lot=t.net_inr_lot.sum(),
        stop=(t.why == "stop").mean() * 100, tgt=(t.why == "target").mean() * 100,
    )


def main():
    df = load()
    res = {}
    for sym in ("NIFTY", "BANKNIFTY"):
        days = day_frames(df, sym)
        print(f"{sym}: {len(days)} days {days[0][0]} .. {days[-1][0]}")
        grid = []
        for k, zone, target in itertools.product((1.0, 1.25, 1.5, 2.0), (0.05, 0.10, 0.15),
                                                 ("2R", "EDGE")):
            t = run(days, sym, k, zone, target)
            grid.append(dict(k=k, zone=zone, target=target, **summary(t)))
            if (k, zone) == (1.25, 0.10):
                res[(sym, target)] = t
        nonwide = run(days, sym, 1.25, 0.10, "2R", wide=False)
        res[(sym, "nonwide")] = nonwide
        g = pd.DataFrame(grid)
        g.to_csv(OUT / f"grid_{sym}.csv", index=False)
        print(g.round(2).to_string(index=False))
        print("non-wide days (ratio < 1.25), 2R:", {k: round(v, 2) for k, v in summary(nonwide).items()})
    for (sym, tag), t in res.items():
        if t.empty:
            continue
        t.to_csv(OUT / f"trades_{sym}_{tag}.csv", index=False)
        t["year"] = pd.to_datetime(t.date).dt.year
        print(f"\n== {sym} {tag} (K=1.25, zone 0.10) ==")
        print(pd.DataFrame({s: summary(g) for s, g in t.groupby(t.year.map(split))}).T.round(2))
        by_year = t.groupby("year").agg(n=("net_bps", "size"), gross=("gross_bps", "mean"),
                                        net=("net_bps", "mean"), inr_lot=("net_inr_lot", "sum"))
        print(by_year.round(1).to_string())
        print("by side:", t.groupby("side").net_bps.agg(["size", "mean"]).round(2).to_dict())


if __name__ == "__main__":
    main()
