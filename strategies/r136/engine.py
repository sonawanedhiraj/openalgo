"""Forward-only adaptation of R136 study.fill and monthly settlement."""

from .settings import MODES


def account(c):
    return {
        "cash": c.capital,
        "bank": 0,
        "peak": c.capital,
        "size": c.capital,
        "opening": c.capital,
        "period": None,
    }


def rebalance(a, date, c):
    mode = MODES.index(c.mode)
    period = date.to_period({3: "D", 5: "Q", 6: "Y"}.get(mode, "M")).start_time.isoformat()
    cash = a["cash"]
    dd = 1 - (cash + a["bank"]) / a["peak"]
    risk = c.risk
    retain = c.retain if mode == 0 else 1
    if mode == 1:
        risk, retain = (
            (c.normal_risk, c.normal_retain)
            if dd < c.reduce_at
            else (c.reduced_risk, c.reduced_retain)
            if dd < c.defensive_at
            else (c.defensive_risk, c.defensive_retain)
        )
        if dd >= c.pause_at:
            risk = 0
    if period != a["period"]:
        if mode != 2:
            payout = max(0, cash - a["opening"]) * (1 - retain)
            if c.capital_ceiling:
                payout = max(payout, cash - c.capital_ceiling)
            a["bank"] += payout
            a["cash"] = a["size"] = a["opening"] = cash - payout
        else:
            a["size"] = c.capital
        a["period"] = period
    return risk


def settle(a, z):
    if z["left"] or z["room"] + a["cash"] < 0:
        raise ValueError("Account review required")
    a["cash"] += z["net"]
    a["peak"] = max(a["peak"], a["cash"] + a["bank"])


def fill(r, tape, equity, risk, c):
    bp, rate, delay = c.slippage_bp, c.participation, c.entry_delay - 1
    buy = r.side == "long"
    sign = 1 if buy else -1
    marks = {b.m: b.close for b in tape}
    k = r.stage
    stop = c.trailing_stop if k == c.recovery_minutes else c.stop
    target = c.long_target if buy else c.short_target
    budget = budget_for(r, equity, risk, c, marks)
    desired = int(budget / marks[k - 1])
    start = c.exit_minute
    filled = closed = gross = fees = received = peak = slip = adverse = 0
    for b in tape:
        if b.m <= k + delay:
            continue
        adding = b.m <= k + delay + c.entry_window and b.m < start
        if adding or b.m >= start:
            qty = (
                min(int(b.volume * rate), desired - filled if adding else filled - closed)
                if b.high > b.low
                else 0
            )
            sale = buy != adding
            raw = qty * (b.open + b.close + b.high + b.low) / 4
            slip += raw * bp / 10000
            value = raw * (1 + (-bp if sale else bp) / 10000)
            fees += fees_for(c, value, sale)
            if adding:
                filled += qty
                gross += value
            else:
                received += value
                closed += qty
        if not filled:
            if b.m >= k + delay + c.entry_window:
                break
            continue
        avg = gross / filled
        adverse = min(
            adverse,
            sign * (received + (filled - closed) * (b.low if buy else b.high) - gross) - fees,
        )
        if b.m >= start:
            if filled == closed:
                break
            continue
        if adding:
            if sign * (b.close - avg) <= -c.early_guard * avg:
                start = b.m + 1
        elif k == c.recovery_minutes:
            if b.low <= max(avg, peak) * (1 - stop):
                start = b.m + 1
            peak = max(peak, b.high)
        elif buy:
            if b.low <= avg * (1 - stop) or b.high >= avg * (1 + target):
                start = b.m + 1
        elif b.high >= avg * (1 + stop) or b.low <= avg * (1 - target):
            start = b.m + 1
    return {
        "closed": closed,
        "net": sign * (received - gross) - fees if filled == closed else None,
        "qty": filled,
        "desired": desired,
        "entry": gross / max(1, filled),
        "fee": fees,
        "slip": slip,
        "start": start,
        "left": filled - closed,
        "budget": budget,
        "room": adverse - c.margin * max(budget, gross),
    }


def budget_for(r, equity, risk, c, marks):
    buy = r.side == "long"
    k = r.stage
    stop = c.trailing_stop if k == c.recovery_minutes else c.stop
    budget = min(c.tier_fraction * r.level, risk / stop) * equity
    if not buy and r.level == c.high_tier and marks[k] > marks[k - 1] * (1 + c.confirmation):
        budget = 0
    return budget


def fees_for(c, value, sale):
    return (1 + c.gst) * (
        min(c.brokerage_cap, c.brokerage * value) + c.turnover_fee * value
    ) + value * (c.sell_tax if sale else c.buy_tax)
