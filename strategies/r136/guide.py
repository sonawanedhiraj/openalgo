"""Shared, read-only explanation for R136 dashboard and controls."""

from datetime import datetime, timedelta
from types import SimpleNamespace

from .settings import MODES


def pct(rate):
    return f"{rate * 100:g}%"


def clock(minutes):
    return (datetime(2000, 1, 1, 9, 15) + timedelta(minutes=minutes)).strftime("%H:%M")


def rupees(value):
    return f"₹{value / 1e7:g} crore" if value >= 1e7 else f"₹{value:,}".removesuffix(".0")


def capital(c):
    if c.mode == MODES[1]:
        return (
            f"At monthly rebalancing, retain {pct(c.normal_retain)}, {pct(c.reduced_retain)} or {pct(c.defensive_retain)} of positive net profit. "
            f"The corresponding trade risk budgets are {pct(c.normal_risk)}, {pct(c.reduced_risk)} and {pct(c.defensive_risk)}. "
            f"Move to the second band at {pct(c.reduce_at)} drawdown and the third at {pct(c.defensive_at)}. "
            f"Pause entries at {pct(c.pause_at)}. Drawdown uses total wealth including withdrawals."
        )
    if c.mode == MODES[2]:
        return f"Keep sizing capital at {rupees(c.capital)} regardless of profit. Planned risk per trade is {pct(c.risk)}."
    rule = (
        f"Retain {pct(c.retain)} of positive monthly net profit and set the rest aside."
        if c.mode == MODES[0]
        else "Reinvest positive net profit at each reset."
    )
    return f"{rule} Losses reduce trading cash in full. Planned risk per trade is {pct(c.risk)}."


def describe(settings, route):
    c = SimpleNamespace(**settings)
    early = clock(c.opening_minutes)
    late = clock(c.recovery_minutes)
    execution = (
        "Live entries use the last completed minute’s volume. Exits request the confirmed remaining quantity. Stops depend on the running application and feed."
        if route == "live"
        else f"Sandbox fills use the minute’s average of open, high, low and close with {c.slippage_bp:g} basis points of adverse slippage per side."
    )
    cap = (
        f" Sizing capital is capped at {rupees(c.capital_ceiling)} at each reset."
        if c.capital_ceiling and c.mode != MODES[2]
        else ""
    )
    return {
        "title": "R136 · Opening reversals",
        "summary": "R136 trades intraday reversals in liquid NSE stocks. It checks these setups in order and selects at most one stock per session. If confirmation fails, it skips the day. Your reinvestment choice determines how profits affect future trade sizes.",
        "context": f"{route.title()} · Saved settings for new signals · Times in IST",
        "entries": [
            {
                "title": f"{early} · Short a fading gap up",
                "text": f"The stock opens more than {pct(c.short_gap)} above the prior reference and falls more than {pct(c.short_drop)} from the open. Pick the highest opening turnover.",
            },
            {
                "title": f"{early} · Buy an early rebound",
                "text": f"The stock rebounds more than {pct(c.bounce)} from its opening low but still closes the first {c.opening_minutes} minutes below the prior reference. Pick the highest relative turnover.",
            },
            {
                "title": f"{late} · Buy a later recovery",
                "text": f"From the shortlist, look for a gap down greater than {pct(c.recovery_gap)} and a price more than {pct(c.recovery_gain)} above the {early} signal price. Pick the highest relative turnover.",
            },
        ],
        "details": [
            {
                "title": "Stock selection",
                "text": f"The opening window lasts {c.opening_minutes} minutes. The reference is the previous session’s {clock(c.reference_minute)} bar close. Require a price of at least {rupees(c.minimum_price)}, median daily turnover of {rupees(c.daily_turnover)} or more over {c.lookback} sessions and opening turnover of at least {rupees(c.opening_turnover)}. Skip stocks that open {pct(c.gap_limit)} or more from the reference or finish the opening window {pct(c.change_limit)} or more away in either direction. Relative turnover compares the opening window with its {c.lookback}-session median.",
            },
            {
                "title": "Recovery shortlist",
                "text": f"Start with the top {c.leaders} stocks by opening turnover. Add up to {c.rank_count} leaders by relative turnover and by opening turnover for each gap, rebound, momentum, sector strength, dip or sell-off screen.",
            },
            {
                "title": "Sizing and confirmation",
                "text": f"Early trades use tier {c.low_tier} below {rupees(c.tier_turnover)} opening turnover. Otherwise use tier {c.middle_tier} for a range below {pct(c.tier_span)} or tier {c.high_tier} for a wider range. Later trades use tier {c.low_tier} unless NIFTY closed above its {c.index_sessions}-session average. Then use tier {c.high_tier} at {c.volume_ratio:g}× relative turnover or higher, otherwise tier {c.bull_tier}. Each tier unit represents {pct(c.tier_fraction)} of sizing capital. The position cannot exceed the risk budget divided by the stop percentage. Skip a top-tier short if the next minute closes more than {pct(c.confirmation)} above the signal price.",
            },
            {
                "title": "Entry and execution",
                "text": f"Wait {c.entry_delay} min after the signal, then allow {c.entry_window} min to enter. Limit entry slices to {pct(c.participation)} of minute volume. {execution}",
            },
            {
                "title": "Stops and exits",
                "text": f"During entry, a close at least {pct(c.early_guard)} against the average fill triggers an exit. After entry, early trades use a {pct(c.stop)} stop and targets of {pct(c.short_target)} for shorts or {pct(c.long_target)} for longs. Later recoveries use a {pct(c.trailing_stop)} trailing stop without a fixed target. Start closing remaining positions at {clock(c.exit_minute)}. Actual losses can exceed planned risk.",
            },
            {
                "title": f"Capital · {c.mode}",
                "text": capital(c) + cap + " Withdrawals are bookkeeping entries only.",
            },
        ],
    }
