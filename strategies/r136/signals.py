"""R135 universe and ranking using closed NSE minutes only."""

import json
from pathlib import Path

import pandas as pd


def scan(db, day, minutes, c):
    start = day.value // 10**9 + 13500
    n, late = c.opening_minutes, c.recovery_minutes
    prior = max(c.lookback, c.trend_sessions, c.index_sessions)
    a = db.execute(
        """with data as (
 select symbol,to_timestamp(timestamp) at time zone 'UTC' as ts,
 (timestamp%86400-13500)//60 as m,open o,close p,volume v,low lo,high hi
 from r136_market where exchange='NSE' and interval='1m'
 and timestamp>=? and timestamp<? and timestamp%86400 between 13500 and 35940 and timestamp%60=0)
 select symbol,ts::date as dt,max(o) filter(m=0) op,max(p) filter(m=?) lastpx,
 sum(p*v) money,sum(p*v) filter(m<?) v5,max(p) filter(m=?) c5,
 max(hi) filter(m<?) h5,min(lo) filter(m<?) l5,count(distinct m) filter(m<?) n5,
 max(p) filter(m=?) c15,count(distinct m) filter(m<?) n15
 from data group by symbol,dt order by dt,symbol""",
        [
            start - (prior * 2 + 10) * 86400,
            start + minutes * 60,
            c.reference_minute,
            n,
            n - 1,
            n,
            n,
            n,
            late - 1,
            late,
        ],
    ).df()
    if a.empty or a.dt.max() != day:
        raise ValueError("Waiting for current NSE minute data")
    if len(a.dt.unique()) <= prior or (day - sorted(a.dt.unique())[-2]).days > 7:
        raise ValueError("Incomplete warmup history")
    if (a[a.dt == day].n5 == n).sum() < c.minimum_symbols:
        raise ValueError("Incomplete opening universe")
    if minutes >= late and (a[a.dt == day].n15 == late).sum() < c.minimum_symbols:
        raise ValueError("Incomplete recovery universe")
    index = (
        db.execute(
            """select close from market_data where exchange='NSE_INDEX' and symbol='NIFTY' and interval='D' and timestamp<? order by timestamp desc limit ?""",
            [start - 13500 - 19800, c.index_sessions],
        )
        .df()
        .close
    )
    g = a.groupby("symbol")
    a["prev"] = g.lastpx.shift()
    a["trend"] = a.prev / g.lastpx.shift(c.trend_sessions) - 1
    a["liq"] = g.money.transform(lambda s: s.shift().rolling(c.lookback).median())
    a["rv"] = a.v5 / g.v5.transform(lambda s: s.shift().rolling(c.lookback).median())
    a["gap"] = a.op / a.prev - 1
    a["move"] = a.c5 / a.op - 1
    a["change"] = a.c5 / a.prev - 1
    a["bounce"] = a.c5 / a.l5 - 1
    a["fresh"] = g.dt.shift().eq(a.dt.map(pd.Series(a.dt.unique(), index=a.dt.unique()).shift()))
    b = a[
        (a.dt == day)
        & (a.dt.dt.weekday < 5)
        & a.fresh
        & (a.c5 >= c.minimum_price)
        & (a.liq >= c.daily_turnover)
        & (a.v5 >= c.opening_turnover)
        & (a.n5 == n)
        & (a.gap.abs() < c.gap_limit)
        & (a.change.abs() < c.change_limit)
    ]

    b = b.copy()
    sectors = json.loads(
        (
            Path(__file__).resolve().parents[2]
            / "strategies/intraday_pullback_top2/sector_map.json"
        ).read_text()
    )["mapping"]
    a["sector"] = a.symbol.map(sectors)
    a["peer"] = a.groupby(["dt", "sector"]).change.transform("median")
    b["rel"] = b.change - a.peer

    b["bull"] = len(index) == c.index_sessions and index.iloc[0] > index.mean()
    b["span"] = b.h5 / b.l5 - 1

    def choose(frame, score, side, stage):
        if frame.empty:
            return None
        r = frame.sort_values([score, "symbol"], ascending=[False, True]).iloc[0]
        if stage == late:
            if len(index) != c.index_sessions:
                raise ValueError("Missing NIFTY history")
            tier = (
                (c.high_tier if r.rv >= c.volume_ratio else c.bull_tier) if r.bull else c.low_tier
            )
        else:
            tier = (
                c.low_tier
                if r.v5 < c.tier_turnover
                else c.middle_tier
                if r.span < c.tier_span
                else c.high_tier
            )
        return {"symbol": r.symbol, "side": side, "stage": stage, "level": tier}

    early = choose(b[(b.gap > c.short_gap) & (b.move < -c.short_drop)], "v5", "short", n) or choose(
        b[(b.bounce > c.bounce) & (b.change < 0)], "rv", "long", n
    )
    if early or minutes < late:
        return early
    pool = set(b.sort_values(["v5", "symbol"], ascending=[False, True]).head(c.leaders).index)
    for k in map(float, c.thresholds.split(",")):
        for mask in [
            (b.gap < -k) & (b.move > c.gap_move),
            (b.bounce > k) & (b.change < 0),
            (b.move > k) & (b.trend > 0) & (b.rv > c.activity_ratio),
            (b.rel > k) & (b.move > c.relative_move),
            (b.change < -k) & (b.trend > c.dip_trend),
            (b.move < -k) & (b.rv > c.activity_ratio),
        ]:
            for score in ["rv", "v5"]:
                pool.update(
                    b[mask]
                    .sort_values([score, "symbol"], ascending=[False, True])
                    .head(c.rank_count)
                    .index
                )
    u = b.loc[sorted(pool)]
    return choose(
        u[(u.n15 == late) & (u.c15 > u.c5 * (1 + c.recovery_gain)) & (u.gap < -c.recovery_gap)],
        "rv",
        "long",
        late,
    )
