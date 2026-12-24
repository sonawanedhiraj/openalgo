"""One schema for engine defaults, validation and controls. Fractions use decimal units."""

import math
from types import SimpleNamespace

MODES = ["Partial monthly", "Adaptive monthly", "Fixed", "Daily", "Monthly", "Quarterly", "Annual"]
GROUPS = {
    "Capital and reinvestment": {
        "capital": 500000,
        "capital_ceiling": 0,
        "retain": 0.50,
        "risk": 0.04,
        "margin": 0.26,
    },
    "Adaptive drawdown bands": {
        "reduce_at": 0.05,
        "defensive_at": 0.10,
        "pause_at": 0.15,
        "normal_risk": 0.035,
        "reduced_risk": 0.025,
        "defensive_risk": 0.015,
        "normal_retain": 1.0,
        "reduced_retain": 0.5,
        "defensive_retain": 0.0,
    },
    "Universe and liquidity": {
        "minimum_symbols": 150,
        "lookback": 10,
        "trend_sessions": 6,
        "index_sessions": 20,
        "minimum_price": 100.0,
        "daily_turnover": 1e9,
        "opening_turnover": 2e8,
        "gap_limit": 0.06,
        "change_limit": 0.075,
    },
    "Signal selection": {
        "short_gap": 0.015,
        "short_drop": 0.009,
        "bounce": 0.03,
        "recovery_gap": 0.01,
        "recovery_gain": 0.01,
        "confirmation": 0.003,
        "tier_turnover": 5e8,
        "tier_span": 0.025,
        "volume_ratio": 5.0,
        "low_tier": 1,
        "middle_tier": 2,
        "bull_tier": 3,
        "high_tier": 5,
        "tier_fraction": 0.5,
    },
    "Recovery shortlist": {
        "thresholds": "0.005,0.01,0.015,0.02,0.025,0.03",
        "rank_count": 2,
        "leaders": 4,
        "gap_move": 0.005,
        "relative_move": 0.004,
        "dip_trend": 0.02,
        "activity_ratio": 3.0,
    },
    "Execution · minutes from NSE open": {
        "opening_minutes": 5,
        "recovery_minutes": 15,
        "reference_minute": 355,
        "entry_delay": 1,
        "entry_window": 5,
        "exit_minute": 315,
        "cutoff": 360,
        "participation": 0.025,
        "slippage_bp": 10.0,
        "stop": 0.015,
        "trailing_stop": 0.03,
        "early_guard": 0.01,
        "short_target": 0.08,
        "long_target": 0.06,
    },
    "Charges per fill": {
        "brokerage_cap": 20.0,
        "brokerage": 0.0003,
        "turnover_fee": 0.000031701,
        "gst": 0.18,
        "sell_tax": 0.00025,
        "buy_tax": 0.00003,
    },
}
DEFAULTS = {"mode": MODES[0], **{k: v for group in GROUPS.values() for k, v in group.items()}}


def config(values):
    if set(values) != set(DEFAULTS) or values["mode"] not in MODES:
        raise ValueError("Unknown or missing setting")
    for name, default in DEFAULTS.items():
        if isinstance(default, str):
            continue
        x = values[name]
        if (
            type(x) not in (float, int)
            or not math.isfinite(x)
            or x < 0
            or x > 1e15
            or (isinstance(default, int) and int(x) != x)
        ):
            raise ValueError(name)
        if (
            isinstance(default, int)
            and name != "capital_ceiling"
            or name
            in [
                "stop",
                "trailing_stop",
                "participation",
                "margin",
                "tier_fraction",
                "risk",
                "normal_risk",
                "reduced_risk",
                "defensive_risk",
            ]
        ) and not x:
            raise ValueError(name)
        if isinstance(default, float) and default <= 1 and x > 1:
            raise ValueError(name)
    c = SimpleNamespace(
        **{k: int(v) if isinstance(DEFAULTS[k], int) else v for k, v in values.items()}
    )
    if (
        not isinstance(c.thresholds, str)
        or len(c.thresholds) > 256
        or not all(0 < float(x) < 1 for x in c.thresholds.split(","))
    ):
        raise ValueError("thresholds")
    if not (
        0 < c.reduce_at < c.defensive_at < c.pause_at < 1
        and c.defensive_risk <= c.reduced_risk <= c.normal_risk
        and c.defensive_retain <= c.reduced_retain <= c.normal_retain
    ):
        raise ValueError("Check adaptive band order")
    if not (
        c.opening_minutes < c.recovery_minutes
        and c.recovery_minutes + c.entry_delay + c.entry_window < c.exit_minute < c.cutoff <= 375
        and c.reference_minute < 375
    ):
        raise ValueError("Check session timing")
    if (
        c.slippage_bp >= 10000
        or max(c.lookback, c.index_sessions, c.trend_sessions) > 250
        or not c.low_tier <= c.middle_tier <= c.bull_tier <= c.high_tier
    ):
        raise ValueError("Check lookbacks, tiers or slippage")
    if c.capital_ceiling and c.capital_ceiling < c.capital:
        raise ValueError("Ceiling below initial capital")
    return c
