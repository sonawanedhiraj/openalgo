"""Run the pre-registered forward test of the 65%+ confidence rule (R115).

    uv run --with pypdf --with fonttools python backtest/event_driven/forward_test.py \
        --quarter 2026-12-31 --run

One command: download the announcements, build the events, fetch the filings,
score them, price the trades and print STOP, CONTINUE or PASS over every
quarter tested so far. Safe to repeat: each step resumes. Without --run it only
prints the plan and any existing result.

The rule and the decision are fixed on the R115 GitHub issue. Do not change the
constants below while the test is open. Nothing here places an order.
"""

from __future__ import annotations

import argparse
import subprocess  # nosec B404
import sys
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backtest.event_driven import simulate as sim  # noqa: E402

MODEL, EFFORT = "gpt-5.6-terra", "medium"
MIN_CONFIDENCE = 0.65
FIRST_QUARTER = date(2026, 12, 31)
FILING_WINDOW_DAYS = 50  # SEBI's deadline is 45 days after quarter end
SETTLE_DAYS = 7  # leaves room for three sessions after the last filing
MIN_TRADES, MIN_PF, MAX_DD_PCT = 80, 1.45, 12.0
BASE = "outputs/event_driven_forward"
HERE = Path(__file__).resolve().parent


def net_pct(t: pd.DataFrame) -> pd.Series:
    return t["gross_pct"] - t["charges_pct"] - 2 * sim.GATE_SLIPPAGE


def decide(t: pd.DataFrame) -> tuple[str, str]:
    """STOP, CONTINUE or PASS, with the reason, on all forward trades so far."""
    if t.empty:
        return "CONTINUE", "no trades yet"
    net = net_pct(t).to_numpy()
    if len(net) < MIN_TRADES:
        if net.mean() <= 0:
            return "STOP", f"average {net.mean():+.2f}% after {len(net)} trades"
        return "CONTINUE", f"average {net.mean():+.2f}%, {len(net)} of {MIN_TRADES} trades"
    pf, dd = sim.profit_factor(net), sim.max_drawdown_pct(t, net)
    trimmed = float(np.sort(net)[:-3].mean())
    ok = pf >= MIN_PF and dd < MAX_DD_PCT and trimmed > 0
    detail = f"profit factor {pf:.2f}, drawdown {dd:.1f}%, average without best 3 {trimmed:+.2f}%"
    return ("PASS (paper trading only)" if ok else "STOP"), detail


def quarter_trades(folder: Path, quarter: str) -> pd.DataFrame:
    """The rule's trades for one quarter. Late filings for other quarters are dropped."""
    priced = pd.read_parquet(folder / "priced.parquet")
    priced = priced[priced["period_end"] == quarter]
    t = sim.make_trades(priced, sim.load_scores(folder / f"scores_{MODEL}_{EFFORT}.jsonl"))
    return t[t["prob"] >= MIN_CONFIDENCE]


def is_quarter_end(d: date) -> bool:
    return d.month in (3, 6, 9, 12) and (d + timedelta(days=1)).day == 1


def check_history(path: Path) -> None:
    import duckdb

    try:
        duckdb.connect(str(path), read_only=True).close()
    except duckdb.IOException:
        raise SystemExit(
            f"{path} is in use. Stop OpenAlgo outside market hours and run this again; "
            "finished steps are kept."
        ) from None


def steps(root: Path, data: str, start: date, end: date, history: Path, max_usd: float) -> list:
    py, tape = sys.executable, root / data / "announcements.duckdb"
    common = ["--root", str(root), "--data", data]
    harvest = HERE.parent / "news_event_study/harvest_announcements.py"
    build, score = HERE / "build_dataset.py", HERE / "score_events.py"
    scores = root / data / f"scores_{MODEL}_{EFFORT}.jsonl"
    score_args = ["--model", MODEL, "--effort", EFFORT, "--limit", "9999", "--workers", "12"]
    return [
        [py, harvest, "--from", start, "--to", end, "--db", tape],
        [py, build, "events", *common, "--history", history, "--announcements", tape],
        [py, build, "filings", *common, "--sample", "9999", "--budget-s", "2400"],
        [py, score, *common, *score_args, "--max-usd", max_usd, "--run"],
        [py, HERE / "simulate.py", *common, "--scores", scores],
        [py, HERE / "option_reprice.py", *common, "--scores", scores, "--fetch"],
    ]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."), help="checkout holding outputs/ and db/")
    p.add_argument("--quarter", type=date.fromisoformat, required=True, help="e.g. 2026-12-31")
    p.add_argument("--history", type=Path, help="default: db/historify.duckdb under root")
    p.add_argument("--max-usd", type=float, default=10.0)
    p.add_argument("--run", action="store_true", help="download, make the paid calls and price")
    a = p.parse_args()
    if not is_quarter_end(a.quarter) or a.quarter < FIRST_QUARTER:
        raise SystemExit(f"--quarter must be a quarter end from {FIRST_QUARTER} on")
    root = a.root.resolve()
    start = a.quarter + timedelta(days=1)
    end = a.quarter + timedelta(days=FILING_WINDOW_DAYS)
    ready = end + timedelta(days=SETTLE_DAYS)
    print(f"quarter {a.quarter}: filings {start} to {end}, ready to run from {ready}")
    if a.run:
        if date.today() < ready:
            raise SystemExit(f"Too early: the last trades are not finished until {ready}")
        history = a.history or root / "db/historify.duckdb"
        check_history(history)
        data = f"{BASE}/{a.quarter}"
        (root / data).mkdir(parents=True, exist_ok=True)
        for cmd in steps(root, data, start, end, history, a.max_usd):
            print(f"\n== {Path(cmd[1]).name}", flush=True)
            if subprocess.run([str(x) for x in cmd], cwd=root).returncode:  # nosec B603
                if Path(cmd[1]).name == "option_reprice.py":
                    print("Option prices failed. They are for information only.")
                    continue
                raise SystemExit("Step failed. Fix the cause and run the same command again.")

    done = [d for d in sorted((root / BASE).glob("20*")) if (d / "priced.parquet").exists()]
    frames = []
    for d in done:
        t = quarter_trades(d, d.name)
        frames.append(t)
        print(f"\n{d.name}: {sim.summarise(t, sim.GATE_SLIPPAGE)}")
    status, why = decide(pd.concat(frames) if frames else pd.DataFrame())
    print(f"\nDECISION over {len(done)} quarter(s): {status} - {why}")


if __name__ == "__main__":
    main()
