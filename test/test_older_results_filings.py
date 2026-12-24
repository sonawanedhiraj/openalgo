"""R117 event selection (issue #832): pure helpers, no files or network."""

from datetime import date

import pandas as pd

from backtest.event_driven import older_filings as of


def test_quarter_before():
    assert of.quarter_before(date(2024, 1, 20)) == date(2023, 12, 31)
    assert of.quarter_before(date(2025, 5, 30)) == date(2025, 3, 31)


def test_only_results_meetings_are_kept():
    raw = {
        "a": [
            {"bm_symbol": "X", "bm_date": "24-Apr-2025", "bm_purpose": "Financial Results"},
            {"bm_symbol": "Y", "bm_date": "24-Apr-2025", "bm_purpose": "Fund Raising"},
        ]
    }
    m = of.results_meetings(raw)
    assert m.symbol.tolist() == ["X"] and m.period_end.tolist() == ["2025-03-31"]


def test_first_filing_after_the_meeting_day_starts():
    meet = pd.DataFrame(
        {"symbol": ["X"], "meeting": [date(2025, 4, 24)], "period_end": ["2025-03-31"]}
    )
    times = ["2025-04-23 18:00", "2025-04-25 05:08", "2025-04-24 17:00", "2025-04-27 09:00"]
    ann = pd.DataFrame(
        {
            "seq_id": list("abcd"),
            "symbol": "X",
            "category": "Outcome of Board Meeting",
            "announced_at": pd.to_datetime(times),
        }
    )
    assert of.match_filings(meet, ann).seq_id.tolist() == ["c"]


def test_fo_membership_uses_only_earlier_days():
    days = {"X": {date(2025, 4, 25)}}
    assert not of.was_in_fo(days, "X", date(2025, 4, 25))
    assert of.was_in_fo(days, "X", date(2025, 4, 28))


def test_older_closes_are_scaled_to_the_main_source():
    d1, d2 = date(2023, 12, 15), date(2023, 12, 18)
    daily = pd.DataFrame(
        {
            "symbol": "X",
            "d": [d1, d2, d2],
            "close": [200.0, 220.0, 110.0],
            "src": ["r81", "r81", "r80"],
        }
    )
    assert of.spliced_closes(daily, "X", "r80") == [(d1, 100.0), (d2, 110.0)]
