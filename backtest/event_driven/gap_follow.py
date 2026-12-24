"""R116: follow large opening gaps after results filings, no AI (issue #830).

Results filed outside market hours; the 09:30 price is at least --gap % away
from the last price before the filing. Trade in the gap's direction, exit day 3.
Found on the filings a model had scored, checked on the ones no model had.

    uv run python backtest/event_driven/gap_follow.py --root <main checkout>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backtest.event_driven import simulate as sim

FOLDERS = ("event_driven", "event_driven_2026h2", "event_driven_2026h2_rest")


def follow_gaps(priced: pd.DataFrame, gap: float, slip: float = 0.25) -> pd.DataFrame:
    """One trade per overnight filing that gapped at least ``gap`` percent."""
    move = priced["move_to_entry_pct"]
    t = priced[priced["problem"].isna() & (priced["mode"] == "next_open") & (move.abs() >= gap)]
    t = t.assign(side=np.sign(t["move_to_entry_pct"]).astype(int), exit_ts=t["exit_ts_3"])
    cost = t["side"].map(sim.charges_pct) + 2 * slip
    t["net"] = t["side"] * t["ret_3"] - cost
    t["net_vs_nifty"] = t["side"] * (t["ret_3"] - t["nifty_3"]) - cost
    return t.sort_values("entry_ts").reset_index(drop=True)


def cap_open(t: pd.DataFrame, most: int) -> pd.DataFrame:
    """Take trades in time order, biggest gap first, never more than ``most`` at once."""
    order = t.assign(size=t["move_to_entry_pct"].abs()).sort_values(
        ["entry_ts", "size"], ascending=[True, False]
    )
    held: list = []
    keep: list = []
    for r in order.itertuples():
        held = [x for x in held if x > r.entry_ts]
        if len(held) < most:
            held.append(r.exit_ts)
            keep.append(r.Index)
    return t.loc[sorted(keep)]


def load(root: Path) -> pd.DataFrame:
    """Every priced filing once, with ``unseen`` = no model ever scored it."""
    frames, scored = [], set()
    for name in FOLDERS:
        folder = root / "outputs" / name
        frames.append(pd.read_parquet(folder / "priced.parquet"))
        for path in folder.glob("scores_*.jsonl"):
            lines = path.read_text(encoding="utf-8").splitlines()
            scored |= {json.loads(x)["event_id"] for x in lines}
    d = pd.concat(frames).drop_duplicates("seq_id")
    return d.assign(unseen=~d["seq_id"].astype(str).isin(scored))


def line(label: str, t: pd.DataFrame, col: str = "net") -> str:
    v = np.sort(t[col].to_numpy())
    if len(v) < 5:
        return f"{label:32s} n={len(v)}"
    day = t.groupby(t["entry_ts"].dt.date)[col].agg(["sum", "size"])
    # t-statistic by entry day: same-morning trades move together
    se = np.sqrt(((day["sum"] - day["size"] * v.mean()) ** 2).sum()) / len(v)
    total = np.r_[0, np.cumsum(t[col].to_numpy())]
    drop = (np.maximum.accumulate(total) - total).max()
    return (
        f"{label:32s} n={len(v)} win {(v > 0).mean():.0%} net {v.mean():+.2f}% sum {v.sum():+.1f} "
        f"PF {sim.profit_factor(v):.2f} t {v.mean() / se:+.1f} "
        f"without best 3 {v[:-3].mean():+.2f}% worst {v[0]:+.1f} drop {drop:.1f}"
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--gap", type=float, default=4.0)
    p.add_argument("--trades", action="store_true", help="list every trade")
    a = p.parse_args()
    data = load(a.root)
    for label, d in (
        ("found on", data[~data.unseen]),
        ("unseen", data[data.unseen]),
        ("all", data),
    ):
        t = follow_gaps(d, a.gap)
        print(line(f"{label}: both ways", t))
        print(line("  against NIFTY", t, "net_vs_nifty"))
        print(line("  gap up", t[t.side > 0]))
        print(line("  gap down", t[t.side < 0]))
        for n in (3, 5):
            print(line(f"  at most {n} open", cap_open(t, n)))
    t = follow_gaps(data, a.gap)
    print(
        t.groupby(t["entry_ts"].dt.to_period("Q").astype(str))["net"]
        .agg(["size", "mean", "sum"])
        .round(2)
    )
    for g in (2, 3, 4, 5, 6, 8):
        print(line(f"all, gap {g}%+", follow_gaps(data, g)))
    print(line("all, slippage 0.05%", follow_gaps(data, a.gap, 0.05)))
    print(line("all, slippage 0.50%", follow_gaps(data, a.gap, 0.5)))
    if a.trades:
        for r in cap_open(t, 3).itertuples():
            print(
                f"{r.entry_ts:%d %b %y}|{r.exit_ts:%d %b}|{r.symbol}|{r.side:+d}|{r.move_to_entry_pct:+.1f}|{r.net:+.2f}|{'new' if r.unseen else 'used'}"
            )


if __name__ == "__main__":
    main()
