"""R116 gap-following rule (issue #830)."""

import pandas as pd
import pytest

from backtest.event_driven import gap_follow as gf
from backtest.event_driven import simulate as sim


def priced(*moves, mode="next_open", problem=None):
    n = len(moves)
    return pd.DataFrame(
        {
            "seq_id": [str(i) for i in range(n)],
            "mode": mode,
            "problem": problem,
            "move_to_entry_pct": moves,
            "ret_3": 2.0,
            "nifty_3": 0.5,
            "entry_ts": pd.Timestamp("2026-01-05 09:30"),
            "exit_ts_3": pd.Timestamp("2026-01-07 15:15"),
        }
    )


def test_trades_both_ways_only_from_the_gap_size_up():
    t = gf.follow_gaps(priced(4.0, -4.0, 3.99, -3.99), 4).set_index("seq_id")
    assert dict(t["side"]) == {"0": 1, "1": -1}
    assert t.loc["0", "net"] == pytest.approx(2 - 0.5 - sim.charges_pct(1))
    assert t.loc["1", "net"] == pytest.approx(-2 - 0.5 - sim.charges_pct(-1))
    assert t.loc["1", "net_vs_nifty"] == pytest.approx(-1.5 - 0.5 - sim.charges_pct(-1))


def test_skips_market_hours_filings_and_unpriced_rows():
    assert gf.follow_gaps(priced(6.0, mode="intraday"), 4).empty
    assert gf.follow_gaps(priced(6.0, problem="corporate_action"), 4).empty


def test_cap_takes_the_biggest_gaps_and_frees_a_place_after_exit():
    first = gf.follow_gaps(priced(4.0, -9.0, 6.0), 4)
    later = first.iloc[[0]].assign(
        seq_id="later",
        entry_ts=pd.Timestamp("2026-01-08 09:30"),
        exit_ts=pd.Timestamp("2026-01-12 15:15"),
    )
    kept = gf.cap_open(pd.concat([first, later], ignore_index=True), 2)
    assert set(kept["seq_id"]) == {"1", "2", "later"}
