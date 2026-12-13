# ruff: noqa  -- one-off research script, kept as run
"""Backtest of Dr. Devendra Pratap Singh's 'Advanced Red Bar' setups 1-3 (as shown in the
Upsurge Club video ppWw5Zo-zvk) on NIFTY 1-minute data, measured in index points.

Rules are our reading of the transcript; every ambiguity is a parameter / variant.
Fills: stop/limit fills on 1m bars; if SL and target are both inside one 1m bar, SL is assumed first.
"""

import sys

import numpy as np
import pandas as pd

LO_F, HI_F = 0.44, 0.56  # POB band from the video (0.5 +/- 0.06)
ENTRY_CUTOFF = pd.Timedelta("14:30:00")
EOD = pd.Timedelta("15:20:00")
ASIA_END = pd.Timedelta("12:45:00")


def eps(px):
    """Minimum meaningful risk: ~0.5 pt on NIFTY, one tick on a low-priced stock."""
    return max(0.05, abs(px) * 2e-5)


def load(path):
    d = pd.read_pickle(path)  # nosec B301 - our own cache file
    n = d.groupby(d.index.date).size()
    good = set(n[n >= 350].index)
    d = d[[x in good for x in d.index.date]]
    tod = d.index - d.index.normalize()
    return d[
        (tod >= pd.Timedelta("09:15:00")) & (tod < pd.Timedelta("15:30:00"))
    ]  # drop pre-open prints


def manage(m, i0, side, entry, sl, tgt):
    """Walk 1m bars from index i0 (inclusive) after entry. side=+1 long, -1 short.
    Returns (exit_price, reason, exit_time)."""
    for i in range(i0, len(m)):
        t = m.index[i]
        if t - t.normalize() >= EOD:
            return m.close.iat[i], "eod", t
        h, l = m.high.iat[i], m.low.iat[i]
        if side < 0:
            if h >= sl:
                return sl, "sl", t
            if tgt is not None and l <= tgt:
                return tgt, "tgt", t
        else:
            if l <= sl:
                return sl, "sl", t
            if tgt is not None and h >= tgt:
                return tgt, "tgt", t
    return m.close.iat[-1], "eod", m.index[-1]


def trade(rec, setup, m, i_entry_bar, side, entry, sl, k, tgt=None, same_bar_check=True):
    risk = abs(entry - sl)
    if risk <= eps(entry):  # degenerate
        return
    if tgt is None:
        tgt = entry + side * k * risk
    # bar of entry: only check SL/target for the remainder of the bar conservatively (SL only)
    start = i_entry_bar
    if same_bar_check:
        h, l = m.high.iat[i_entry_bar], m.low.iat[i_entry_bar]
        if (side < 0 and h >= sl) or (side > 0 and l <= sl):
            # can't know order inside the bar; assume worst case only if bar also traded through entry beyond
            pass
        start = i_entry_bar + 1
    px, why, tx = manage(m, start, side, entry, sl, tgt)
    pts = side * (px - entry)
    rec.append(
        dict(
            setup=setup,
            date=m.index[0].date(),
            side=side,
            t_in=m.index[i_entry_bar],
            entry=entry,
            sl=sl,
            tgt=tgt,
            exit=px,
            reason=why,
            t_out=tx,
            risk=risk,
            pts=pts,
            R=pts / risk,
        )
    )


def day_trades(m, ema30_prev, k_list=(1, 2), sym=True):
    """m: one day's 1m bars. ema30_prev: 30m EMA5 series with index = bar start (already includes prior days)."""
    rec = []
    tod = m.index - m.index.normalize()
    m5 = (
        m.resample("5min", origin="start_day", offset="9h15min")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        .dropna()
    )
    c1 = m5.iloc[0]
    R1 = c1.high - c1.low
    if R1 <= 0:
        return rec
    red = c1.close < c1.open
    if not red and not sym:
        return rec
    side = -1 if red else +1
    lo, hi = c1.low + LO_F * R1, c1.low + HI_F * R1
    # 'below the POB' for shorts = beyond the far edge of the band in trade direction
    edge_in = lo if side < 0 else hi  # level a close must be beyond to confirm
    edge_out = hi if side < 0 else lo  # invalidation edge (other side of band)
    tag = "red" if red else "green"

    def beyond(px, level):
        return px < level if side < 0 else px > level

    def i_at(ts):  # first 1m index with time >= ts
        return int(np.searchsorted(m.index.values, np.datetime64(ts)))

    # ---- Setup 1: first-candle POB
    conf = None
    for t5, b in m5.iloc[1:].iterrows():
        if t5 - t5.normalize() + pd.Timedelta("5min") > ENTRY_CUTOFF:
            break
        if beyond(b.close, edge_in):
            conf = t5
            break
    if conf is not None:
        ci = i_at(conf + pd.Timedelta("5min"))  # first 1m bar after confirming 5m close
        conf_close = m5.loc[conf].close
        if ci < len(m):
            for k in k_list:
                # S1a breakdown: enter at confirming 5m close, SL = first candle extreme
                sl = c1.high if side < 0 else c1.low
                trade(rec, f"S1a_break_{tag}_k{k}", m, ci - 1, side, conf_close, sl, k)
                # S1b retest of band, SL = other edge of band (tight) or first-candle extreme (wide)
                for sl_kind, sl in (
                    ("bandSL", edge_out),
                    ("c1SL", c1.high if side < 0 else c1.low),
                ):
                    for i in range(ci, len(m)):
                        if tod[i] >= ENTRY_CUTOFF:
                            break
                        touched = m.high.iat[i] >= edge_in if side < 0 else m.low.iat[i] <= edge_in
                        if touched:
                            # if bar gaps through invalidation too, conservative: count SL hit
                            trade(
                                rec,
                                f"S1b_retest_{sl_kind}_{tag}_k{k}",
                                m,
                                i,
                                side,
                                edge_in,
                                sl,
                                k,
                                same_bar_check=True,
                            )
                            hit_sl = m.high.iat[i] >= sl if side < 0 else m.low.iat[i] <= sl
                            if hit_sl:
                                r = rec[-1]
                                r.update(
                                    exit=sl, reason="sl_samebar", pts=-abs(edge_in - sl), R=-1.0
                                )
                            break

    # ---- Setup 2: follow-up red bar (green bar for mirror) closing beyond the first-candle POB
    rb = None
    for t5, b in m5.iloc[1:].iterrows():
        if t5 - t5.normalize() + pd.Timedelta("5min") > ENTRY_CUTOFF:
            break
        colour_ok = (b.close < b.open) if side < 0 else (b.close > b.open)
        if colour_ok and beyond(b.close, edge_in):
            rb = (t5, b)
            break
    if rb is not None:
        t5, b = rb
        rR = b.high - b.low
        rb_ext_far = b.low if side < 0 else b.high  # breakout level
        rb_sl = b.high if side < 0 else b.low
        rb_pob = (b.low + LO_F * rR) if side < 0 else (b.low + HI_F * rR)
        ci = i_at(t5 + pd.Timedelta("5min"))
        win_end = t5 + pd.Timedelta("35min")  # break must happen within 6 bars
        for k in k_list:
            # S2a: break of red-bar low
            for i in range(ci, len(m)):
                if m.index[i] >= win_end or tod[i] >= ENTRY_CUTOFF:
                    break
                if (side < 0 and m.low.iat[i] < rb_ext_far) or (
                    side > 0 and m.high.iat[i] > rb_ext_far
                ):
                    o = m.open.iat[i]
                    fill = min(o, rb_ext_far) if side < 0 else max(o, rb_ext_far)
                    trade(rec, f"S2a_break_{tag}_k{k}", m, i, side, fill, rb_sl, k)
                    if (side < 0 and m.high.iat[i] >= rb_sl) or (
                        side > 0 and m.low.iat[i] <= rb_sl
                    ):
                        rec[-1].update(
                            exit=rb_sl, reason="sl_samebar", pts=-abs(fill - rb_sl), R=-1.0
                        )
                    break
            # S2b: retest of red-bar POB
            for i in range(ci, len(m)):
                if tod[i] >= ENTRY_CUTOFF:
                    break
                if (side < 0 and m.high.iat[i] >= rb_pob) or (side > 0 and m.low.iat[i] <= rb_pob):
                    o = m.open.iat[i]
                    fill = max(o, rb_pob) if side < 0 else min(o, rb_pob)
                    if (side < 0 and fill >= rb_sl - eps(fill)) or (
                        side > 0 and fill <= rb_sl + eps(fill)
                    ):
                        break  # opened through the stop: no trade
                    trade(rec, f"S2b_retest_{tag}_k{k}", m, i, side, fill, rb_sl, k)
                    if (side < 0 and m.high.iat[i] >= rb_sl) or (
                        side > 0 and m.low.iat[i] <= rb_sl
                    ):
                        rec[-1].update(
                            exit=rb_sl, reason="sl_samebar", pts=-abs(fill - rb_sl), R=-1.0
                        )
                    break

    # ---- Setup 3: counter-trend 'barricade' break back to the 30m 5EMA
    day0 = m.index[0].normalize()
    bars30 = (
        m.resample("30min", origin="start_day", offset="9h15min")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        .dropna()
    )
    done = False
    for j in range(len(bars30)):
        t30 = bars30.index[j]
        tend = t30 + pd.Timedelta("30min")
        if tend - day0 >= ENTRY_CUTOFF or done:
            break
        e = ema30_prev.get(t30, np.nan)  # EMA including this bar's close
        if np.isnan(e):
            continue
        b = bars30.iloc[j]
        # deflected bar: fully on the trend side of the EMA (below for a red day)
        deflected = (b.high < e) if side < 0 else (b.low > e)
        if not deflected:
            continue
        barricade = b.high if side < 0 else b.low
        i0 = i_at(tend)
        i1 = i_at(tend + pd.Timedelta("30min"))
        for i in range(i0, min(i1, len(m))):
            if tod[i] >= ENTRY_CUTOFF:
                break
            c = m.close.iat[i]
            if (side < 0 and c > barricade) or (side > 0 and c < barricade):
                lw = max(0, i - 4)
                sl = m.low.iloc[lw : i + 1].min() if side < 0 else m.high.iloc[lw : i + 1].max()
                for k in k_list:
                    trade(rec, f"S3_rev2R_{tag}_k{k}", m, i, -side, c, sl, k)
                ema_t = e
                if (side < 0 and ema_t > c) or (side > 0 and ema_t < c):
                    trade(rec, f"S3_rev2EMA_{tag}", m, i, -side, c, sl, 0, tgt=ema_t)
                done = True
                break
    return rec


def asia_stats(d):
    rows = []
    for day, m in d.groupby(d.index.date):
        tod = m.index - m.index.normalize()
        a = m[tod < ASIA_END]
        p = m[tod >= ASIA_END]
        if len(a) == 0 or len(p) == 0:
            continue
        rows.append(
            dict(date=day, brk_hi=p.high.max() > a.high.max(), brk_lo=p.low.min() < a.low.min())
        )
    s = pd.DataFrame(rows)
    s["either"] = s.brk_hi | s.brk_lo
    return s


def ema_touch_stats(e30, b30):
    """Of 30m bars that do NOT touch the EMA5, how often is it touched within the next 5 / 6 bars (same day)."""
    out = []
    for day, g in b30.groupby(b30.index.date):
        ee = e30.loc[g.index]
        touch = (g.low <= ee) & (g.high >= ee)
        tl = touch.tolist()
        for j in range(len(g)):
            if not tl[j]:
                out.append(
                    dict(
                        within5=any(tl[j + 1 : j + 6]),
                        within6=any(tl[j + 1 : j + 7]),
                        left=len(g) - j - 1,
                    )
                )
    o = pd.DataFrame(out)
    o = o[o.left >= 6]
    return o.within5.mean(), o.within6.mean(), len(o)


if __name__ == "__main__":
    d = load(sys.argv[1])
    b30 = (
        d.resample("30min", origin="start_day", offset="9h15min")
        .agg({"open": "first", "high": "max", "low": "min", "close": "last"})
        .dropna()
    )
    b30 = b30[(b30.index - b30.index.normalize()) < pd.Timedelta("15:30:00")]
    e30 = b30.close.ewm(span=5, adjust=False).mean()
    allrec = []
    for day, m in d.groupby(d.index.date):
        allrec += day_trades(m, e30)
    t = pd.DataFrame(allrec)
    t.to_csv(sys.argv[2], index=False)
    a = asia_stats(d)
    a.to_csv(sys.argv[2].replace(".csv", "_asia.csv"), index=False)
    w5, w6, n = ema_touch_stats(e30, b30)
    print(
        f"trades={len(t)}  asia_either_broken={a.either.mean():.3f} (hi {a.brk_hi.mean():.3f}, lo {a.brk_lo.mean():.3f})"
    )
    print(f"EMA5(30m) touched within 5 bars={w5:.3f}, within 6={w6:.3f}  n={n}")
