"""Trade simulator and go/no-go gates (R113 steps 3-4, issue #825).

Conventions fixed before any model score existed:
* Entry session is day 1. Exit is the 15:15 bar open on day 1, 2 or 3. The
  headline is day 3, the plan's hard time stop.
* Gap filter: skip when the stock has already moved more than 4.5% in the trade
  direction between the last price before the disclosure and the entry.
* LONG = CNC delivery. SHORT cannot be held overnight in cash, so it is costed
  as a stock future on the cash price (no basis, no lot rounding).
* A win is a trade with net P&L above zero. The Brier score uses the same event.
* Gates are judged at 0.25% slippage per leg, the plan's conservative end.
* Equity curve: Rs10L, Rs1L per trade. A 10% adverse gap then costs 1% of
  capital, the plan's upper risk limit. P&L is booked at exit.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backtest.event_driven.build_dataset import to_bars  # noqa: E402
from backtest.event_driven.common import (  # noqa: E402
    POST_CLOSE_ENTRY,
    Bars,
    entry_target,
    exit_target,
    exit_time,
)

CAPITAL = 1_000_000.0
NOTIONAL = 100_000.0
GAP_LIMIT_PCT = 4.5
SLIPPAGES = (0.15, 0.25)
GATE_SLIPPAGE = 0.25
MIN_BUCKET = 10
CORPORATE_ACTION_GAP_PCT = 20.0

# Fractions of turnover. CNC: STT 0.1% both sides, NSE 0.00297%, SEBI 0.0001%,
# stamp 0.015% buy, DP Rs15.34 per sell. Futures: STT 0.05% sell (from April
# 2026, applied throughout), NSE 0.00183%, stamp 0.002% buy, Rs20 per order.
GST = 0.18
SEBI = 0.000001


def charges_pct(side: int) -> float:
    """Round-trip charges as % of a NOTIONAL-sized position."""
    if side > 0:
        exch = 2 * 0.0000297
        fixed = 15.34 / NOTIONAL
        total = 2 * 0.001 + exch + 2 * SEBI + 0.00015 + GST * (exch + 2 * SEBI) + fixed
    else:
        exch = 2 * 0.0000183
        broker = 40 / NOTIONAL
        total = 0.0005 + exch + 2 * SEBI + 0.00002 + broker + GST * (exch + 2 * SEBI + broker)
    return total * 100


def full_sessions(nifty: Bars) -> list:
    """Trading days that have both the entry and the exit minute.

    Drops the one-hour Muhurat session, which has no 15:15 bar.
    """
    minutes: dict = {}
    for t in nifty.ts:
        minutes.setdefault(t.date(), set()).add(t.time())
    return sorted(d for d, m in minutes.items() if {POST_CLOSE_ENTRY, exit_time(d)} <= m)


def has_corporate_action(b: Bars, start, end) -> bool:
    """True when an overnight gap inside the hold is too big to be a price move.

    The bars are not adjusted for demergers: VEDL opened 33% lower on
    2026-04-30 when it split into separate listed companies.
    """
    for i in range(1, len(b.ts)):
        if start < b.ts[i] <= end and b.ts[i].date() != b.ts[i - 1].date():
            if abs(b.open[i] / b.close[i - 1] - 1) * 100 > CORPORATE_ACTION_GAP_PCT:
                return True
    return False


def price_events(ev: pd.DataFrame, bars: pd.DataFrame) -> pd.DataFrame:
    """Entry and day 1/2/3 exit prices for each event, stock and NIFTY."""
    by = {s: to_bars(g) for s, g in bars.groupby("symbol")}
    nifty = by["NIFTY"]
    sessions = full_sessions(nifty)
    rows = []
    for e in ev.itertuples():
        row = {"seq_id": e.seq_id, "symbol": e.symbol, "period_end": e.period_end}
        target = entry_target(e.announced_at.to_pydatetime(), sessions)
        got = by[e.symbol].first_open_from(target[0]) if target else None
        ngot = nifty.first_open_from(target[0]) if target else None
        if not got or not ngot:
            rows.append({**row, "problem": "no_entry_bar"})
            continue
        row |= {
            "mode": target[1],
            "entry_ts": got[0],
            "move_to_entry_pct": (got[1] / e.ref_price - 1) * 100,
            "problem": None,
        }
        for d in (1, 2, 3):
            x = exit_target(got[0], d, sessions)
            sx = by[e.symbol].first_open_from(x) if x else None
            nx = nifty.first_open_from(x) if x else None
            if not sx or not nx:
                row["problem"] = "no_exit_bar"
                break
            row[f"exit_ts_{d}"] = sx[0]
            row[f"ret_{d}"] = (sx[1] / got[1] - 1) * 100
            row[f"nifty_{d}"] = (nx[1] / ngot[1] - 1) * 100
        if not row["problem"] and has_corporate_action(by[e.symbol], got[0], row["exit_ts_3"]):
            row["problem"] = "corporate_action"
        rows.append(row)
    return pd.DataFrame(rows)


def make_trades(priced: pd.DataFrame, signals: pd.DataFrame, day: int = 3) -> pd.DataFrame:
    """signals: seq_id, side (+1/-1/0), prob (0-1 or NaN)."""
    t = priced[priced["problem"].isna()].merge(signals, on="seq_id")
    t = t[t["side"] != 0]
    t = t[t["move_to_entry_pct"] * t["side"] <= GAP_LIMIT_PCT].copy()
    t["gross_pct"] = t["side"] * t[f"ret_{day}"]
    t["abnormal_pct"] = t["side"] * (t[f"ret_{day}"] - t[f"nifty_{day}"])
    t["charges_pct"] = t["side"].map(charges_pct)
    t["exit_ts"] = t[f"exit_ts_{day}"]
    return t


def profit_factor(net: np.ndarray) -> float:
    loss = -net[net < 0].sum()
    return float("inf") if loss == 0 else float(net[net > 0].sum() / loss)


def max_drawdown_pct(t: pd.DataFrame, net: np.ndarray) -> float:
    pnl = pd.Series(net / 100 * NOTIONAL, index=t["exit_ts"]).groupby(level=0).sum().sort_index()
    equity = np.concatenate([[CAPITAL], CAPITAL + pnl.cumsum().to_numpy()])
    peak = np.maximum.accumulate(equity)
    return float(((peak - equity) / peak).max() * 100)


def summarise(t: pd.DataFrame, slip: float) -> dict:
    if t.empty:
        return {"n": 0}
    net = (t["gross_pct"] - t["charges_pct"] - 2 * slip).to_numpy()
    sd = net.std(ddof=1) if len(net) > 1 else np.nan
    return {
        "n": len(t),
        "win_pct": (net > 0).mean() * 100,
        "gross_avg_pct": t["gross_pct"].mean(),
        "abnormal_avg_pct": t["abnormal_pct"].mean(),
        "net_avg_pct": net.mean(),
        "t_stat": net.mean() / (sd / len(net) ** 0.5) if sd else np.nan,
        "profit_factor": profit_factor(net),
        "max_dd_pct": max_drawdown_pct(t, net),
    }


def gates(t: pd.DataFrame, slip: float = GATE_SLIPPAGE) -> dict[str, tuple[bool, str]]:
    """The plan's go/no-go table. A gate that cannot be measured does not pass."""
    s = summarise(t, slip)
    if not s["n"]:
        return {"sample": (False, "0 trades")}
    net = t["gross_pct"] - t["charges_pct"] - 2 * slip
    win = (net > 0).astype(float)
    prob = t["prob"].astype(float)
    brier = float(((prob - win) ** 2).mean()) if prob.notna().all() else float("nan")
    high = win[prob >= 0.70]
    enough = len(high) >= MIN_BUCKET
    high_text = f"{high.mean() * 100:.1f}% of {len(high)}" if len(high) else "0 trades"
    return {
        "sample >= 80": (s["n"] >= 80, str(s["n"])),
        "brier < 0.23": (brier < 0.23, f"{brier:.3f}"),
        f"70%+ bucket wins >= 65% (n >= {MIN_BUCKET})": (
            bool(enough and high.mean() >= 0.65),
            high_text,
        ),
        "net profit factor >= 1.45": (s["profit_factor"] >= 1.45, f"{s['profit_factor']:.2f}"),
        "max drawdown < 12%": (s["max_dd_pct"] < 12, f"{s['max_dd_pct']:.1f}%"),
    }


def required_accuracy(
    priced: pd.DataFrame, slip: float, target_pf: float, runs: int = 400, seed: int = 825
) -> float:
    """Direction accuracy a scorer needs for ``target_pf``, trading every event.

    A synthetic scorer is right with probability p, independent of move size.
    This says how hard the task is. It is not evidence that a model can do it.
    """
    ok = priced[priced["problem"].isna()]
    r, m = ok["ret_3"].to_numpy(), ok["move_to_entry_pct"].to_numpy()
    truth = np.where(r >= 0, 1, -1)
    u = np.random.default_rng(seed).random((runs, len(ok)))
    cost = np.array([charges_pct(-1), 0.0, charges_pct(1)]) + 2 * slip
    for p in np.arange(0.50, 0.90, 0.005):
        side = np.where(u < p, truth, -truth)
        net = np.where(side * m <= GAP_LIMIT_PCT, side * r - cost[side + 1], 0.0)
        pf = np.where(net > 0, net, 0).sum(1) / -np.where(net < 0, net, 0).sum(1)
        if np.median(pf) >= target_pf:
            return float(p)
    return float("nan")


def load_scores(path: Path) -> pd.DataFrame:
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    side = {"LONG": 1, "SHORT": -1, "NO_TRADE": 0}
    return pd.DataFrame(
        {
            "seq_id": [r["event_id"] for r in rows],
            "side": [side[r["direction"]] for r in rows],
            "prob": [r["confidence_pct"] / 100 for r in rows],
        }
    ).drop_duplicates("seq_id", keep="last")


def baselines(priced: pd.DataFrame) -> dict[str, pd.DataFrame]:
    move = np.sign(priced["move_to_entry_pct"].fillna(0)).astype(int)

    def sig(side) -> pd.DataFrame:
        return pd.DataFrame({"seq_id": priced["seq_id"], "side": side, "prob": np.nan})

    return {
        "always long": sig(1),
        "always short": sig(-1),
        "follow the first reaction": sig(move),
        "fade the first reaction": sig(-move),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--data", default="outputs/event_driven", help="dataset folder under root")
    p.add_argument("--scores", type=Path, help="scores_*.jsonl from score_events.py")
    a = p.parse_args()
    pd.set_option("display.width", 200)
    out = a.root / a.data
    ev = pd.read_parquet(out / "events.parquet")
    ev = ev[ev["skip_reason"].isna()]
    priced = price_events(ev, pd.read_parquet(out / "bars.parquet"))
    priced.to_parquet(out / "priced.parquet")
    print("events priced:", priced["problem"].isna().sum(), "of", len(priced))
    for r in priced[priced["problem"].notna()].itertuples():
        print("  excluded", r.symbol, r.period_end, r.problem)

    if a.scores:
        sig = load_scores(a.scores)
        for label, s in (("all", sig), ("long only", sig[sig["side"] >= 0])):
            for day in (1, 2, 3):
                t = make_trades(priced, s, day)
                for slip in SLIPPAGES:
                    print(label, f"day {day} slip {slip}", summarise(t, slip))
        t = make_trades(priced, sig, 3)
        t.to_csv(out / "trades.csv", index=False)
        result = gates(t)
        print("\nGO / NO-GO")
        for name, (ok, value) in result.items():
            print(f"  {'PASS' if ok else 'FAIL'}  {name}: {value}")
        print("VERDICT:", "GO" if all(ok for ok, _ in result.values()) else "NO-GO")
        return

    rows = []
    for name, sig in baselines(priced).items():
        for day in (1, 2, 3):
            t = make_trades(priced, sig, day)
            rows += [{"rule": name, "day": day, "slip": s, **summarise(t, s)} for s in SLIPPAGES]
    table = pd.DataFrame(rows).round(3)
    table.to_csv(out / "baselines.csv", index=False)
    print(table.to_string(index=False))
    ok = priced[priced["problem"].isna()]
    print("mean absolute day-3 move %:", round(ok["ret_3"].abs().mean(), 2))
    print("largest day-3 moves %:", ok["ret_3"].abs().nlargest(5).round(1).tolist())
    for slip in SLIPPAGES:
        be, gate = (required_accuracy(priced, slip, x) for x in (1.0, 1.45))
        print(f"slip {slip}: direction accuracy to break even {be:.3f}, for PF 1.45 {gate:.3f}")


if __name__ == "__main__":
    main()
