"""Shared pure helpers for the R113 event-driven backtest (issue #825).

Timestamps are naive IST. A 1m bar is labelled by its START minute, so the bar
stamped 15:29 is only known at 15:30.
"""

from __future__ import annotations

import bisect
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

import numpy as np

SESSION_OPEN = time(9, 15)
INTRADAY_CUTOFF = time(15, 0)
POST_CLOSE_ENTRY = time(9, 30)
EXIT_TIME = time(15, 15)
# From this day NSE ends continuous trading in F&O stocks at 15:15 and runs a
# closing auction, so 15:14 is the last minute with a normal trade.
CLOSING_AUCTION_FROM = date(2026, 8, 3)
AUCTION_EXIT_TIME = time(15, 14)
INTRADAY_DELAY = timedelta(minutes=5)
ONE_MIN = timedelta(minutes=1)
RUNUP_SESSIONS = 20


@dataclass
class Bars:
    """1m bars of one symbol, sorted by time."""

    ts: list[datetime]
    open: np.ndarray
    close: np.ndarray

    def last_close_before(self, t: datetime) -> tuple[datetime, float] | None:
        """Close of the last bar COMPLETED at or before ``t``."""
        i = bisect.bisect_right(self.ts, t - ONE_MIN) - 1
        return None if i < 0 else (self.ts[i], float(self.close[i]))

    def first_open_from(self, t: datetime, max_wait_min: int = 15) -> tuple[datetime, float] | None:
        """Open of the first bar starting at or after ``t``, same session only."""
        i = bisect.bisect_left(self.ts, t)
        if i >= len(self.ts) or self.ts[i] - t > timedelta(minutes=max_wait_min):
            return None
        return self.ts[i], float(self.open[i])


def entry_target(announced_at: datetime, sessions: list[date]) -> tuple[datetime, str] | None:
    """When the plan enters. ``sessions`` is the sorted list of trading days.

    In session 09:15-15:00: five minutes after disclosure, on a whole minute.
    Everything else: 09:30 of the next session. 15:00-15:30 is not covered by
    the plan; it is treated as post-close because a fill would not be possible
    before the 15:15 time stop.
    """
    day, clock = announced_at.date(), announced_at.time()
    i = bisect.bisect_left(sessions, day)
    is_session = i < len(sessions) and sessions[i] == day
    if is_session and SESSION_OPEN <= clock < INTRADAY_CUTOFF:
        t = announced_at + INTRADAY_DELAY
        if t.second or t.microsecond:
            t = t.replace(second=0, microsecond=0) + ONE_MIN
        return t, "intraday"
    if is_session and clock >= SESSION_OPEN:
        i += 1
    if i >= len(sessions):
        return None
    return datetime.combine(sessions[i], POST_CLOSE_ENTRY), "next_open"


def exit_time(day: date) -> time:
    return AUCTION_EXIT_TIME if day >= CLOSING_AUCTION_FROM else EXIT_TIME


def exit_target(entry_ts: datetime, hold_days: int, sessions: list[date]) -> datetime | None:
    """15:15 (15:14 under the closing auction) on day N, where the entry session is day 1."""
    i = bisect.bisect_left(sessions, entry_ts.date()) + hold_days - 1
    return None if i >= len(sessions) else datetime.combine(sessions[i], exit_time(sessions[i]))


def runup_pct(
    closes: list[tuple[date, float]], price_now: float, announced_at: datetime
) -> float | None:
    """Return from the close 20 sessions back to the last price before the event.

    Only sessions that ENDED before the disclosure count as history.
    """
    cut = announced_at.date()
    if announced_at.time() >= time(15, 30):
        cut += timedelta(days=1)
    past = [c for d, c in closes if d < cut]
    # After the close, price_now IS the last completed close.
    back = RUNUP_SESSIONS + (1 if announced_at.time() >= time(15, 30) else 0)
    if len(past) < back:
        return None
    return (price_now / past[-back] - 1) * 100
