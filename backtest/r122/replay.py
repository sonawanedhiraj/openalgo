"""R122. Run with a private DuckDB cache and a separate output directory."""

import csv
import sys
from collections import defaultdict
from pathlib import Path

import duckdb
import numpy as np

db = duckdb.connect(sys.argv[1], read_only=True)
out = Path(sys.argv[2])
out.mkdir(exist_ok=True, parents=True)
slips = (0, 1, 2, 5, 10, 15)
rules = defaultdict(list)
days = defaultdict(set)


def record(group, entry, exit_name, start, end, a, b):
    if not (end >= start and a > 0 and b > 0 and qty > 0):
        raise ValueError("Failed check for order values")
    rules[group, entry, exit_name].append((day, start, end, a, b, sign, qty))


def filters(h):
    yield "all"
    yield side
    if h != 11:
        yield "skip11"
    if h < 11 or h >= 13:
        yield "skip11-13"
        yield "skip11-13_" + side
    if h < 11:
        yield "before11"
    if h >= 13:
        yield "after13"


paths = db.execute(
    """select id,epoch(ts),min(p) as price from ticks group by id,ts having min(p)=max(p) order by id,ts"""
).fetchnumpy()
journal = db.execute("""select id,ent::date,side,qty,epoch(ent),price,epoch(ex),px,pnl,
epoch(ent::date+time '15:20:00'),hour(ent),fees from journal order by ent,id""").fetchall()
bars = defaultdict(dict)
for i, stamp, opening, high, low in db.execute(
    "select id,epoch(ts),p,high,low from minute_data order by ts"
).fetchall():
    bars[i][stamp] = (opening, high, low)
audit = []
for key, day, side, qty, t, a, x, b, pnl, eod, h, _fees in journal:
    if side not in ("LONG", "SHORT"):
        raise ValueError("Failed check for position direction")
    sign = 1 if side == "LONG" else -1
    if pnl is not None:
        if not (abs(sign * qty * (b - a) - pnl) < 0.01):
            raise ValueError("Failed check for gross P&L")
        days["journal"].add(day)
        for f in filters(h):
            record("journal", f, "recorded", t, x, a, b)
    if key in bars:
        # The R79 archive ends at 15:14 on several months. Use one common cutoff.
        cutoff = eod - 360
        if not (cutoff in bars[key] and t < cutoff):
            raise ValueError("Failed check for minute cutoff")
        days["bars"].add(day)
        for f in filters(h):
            record("bars", f, "recorded", t, x, a, b)
            for m in (5, 15, 30, 60, 120, 375):
                stamp = min(np.ceil((t + m * 60) / 60) * 60, cutoff)
                if stamp in bars[key]:
                    label = f"{m}m" if m < 375 else "1514"
                    record("bars", f, label, t, stamp, a, bars[key][stamp][0])
        # Sensitivity only. Detect threshold on completed minutes, execute next open.
        for wait in (60, 300):
            fill = np.ceil((t + wait) / 60) * 60
            if fill >= eod - 600 or fill not in bars[key]:
                continue
            opening = bars[key][fill][0]
            for target in (100, 150):
                leave = cutoff
                for stamp in range(int(fill), int(cutoff), 60):
                    if stamp not in bars[key] or stamp + 60 not in bars[key]:
                        leave = None
                        break
                    _, high, low = bars[key][stamp]
                    hi_move = (high / opening - 1) * sign * 10000
                    lo_move = (low / opening - 1) * sign * 10000
                    if min(hi_move, lo_move) <= -50 or max(hi_move, lo_move) >= target:
                        leave = stamp + 60
                        break
                if leave is not None:
                    record(
                        "bars",
                        f"delay{wait}",
                        f"SL50_TP{target}",
                        fill,
                        leave,
                        opening,
                        bars[key][leave][0],
                    )
    lo, hi = np.searchsorted(paths["id"], [key, key + 1])
    if hi <= lo:
        continue
    ts = paths["epoch(ts)"][lo:hi]
    ps = paths["price"][lo:hi]
    gaps = np.diff(ts, prepend=t)

    def covered(until, ts=ts, gaps=gaps):
        k = ts.searchsorted(until)
        return k < len(ts) and gaps[: k + 1].max() <= 60

    full = covered(eod)
    audit.append({"date": day, "seconds_to_first": ts[0] - t, "max_gap": max(gaps), "full": full})
    for m in (5, 15, 30, 60):
        goal = min(t + 60 * m, eod)
        if covered(goal):
            group = f"available{m}"
            days[group].add(day)
            for f in filters(h):
                record(group, f, str(m), t, ts[ts.searchsorted(goal)], a, ps[ts.searchsorted(goal)])
    if not full:
        continue
    days["paired"].add(day)
    if not (pnl is not None):
        raise ValueError("Failed check for missing paired exit")
    for f in filters(h):
        record("paired", f, "recorded", t, x, a, b)
    close = ts.searchsorted(eod)
    entries = [(f, t, a) for f in filters(h)]
    for wait in (60, 300):
        j = ts.searchsorted(t + wait)
        # Observe the move, then submit on the next distinct tick.
        if j + 1 >= close or ts[j + 1] >= eod - 600:
            continue
        entries.append((f"delay{wait}", ts[j + 1], ps[j + 1]))
        move = (ps[j] / a - 1) * sign
        if abs(move) >= 0.001:
            name = "confirm" if move > 0 else "pullback"
            entries.append((f"{name}{wait}", ts[j + 1], ps[j + 1]))
    for entry, start, price in entries:

        def take(label, k, entry=entry, start=start, ts=ts, price=price, ps=ps):
            record("paired", entry, label, start, ts[k], price, ps[k])

        take("EOD", close)
        take("1514", ts.searchsorted(eod - 360))
        for m in (5, 15, 30, 60, 120):
            take(f"{m}m", min(ts.searchsorted(start + m * 60), close))
        first = ts.searchsorted(start, side="right")
        gain = sign * (ps[first:close] / price - 1) * 10000

        def trigger(label, mask, first=first, close=close, take=take):
            hits = np.flatnonzero(mask)
            take(label, first + int(hits[0]) + 1 if len(hits) else close)

        for stop in (25, 50, 100):
            trigger(f"SL{stop}", gain <= -stop)
            for rr in (1, 2, 3):
                trigger(f"SL{stop}_TP{stop * rr}", (gain <= -stop) | (gain >= stop * rr))
            peak = np.maximum.accumulate(np.maximum(0, gain))
            trigger(f"trail{stop}", gain <= peak - stop)
            trigger(f"BE{stop}", (gain <= -stop) | ((peak >= stop) & (gain <= 0)))


def save(name, rows):
    with (out / name).open("w", newline="") as stream:
        w = csv.DictWriter(stream, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)


save("coverage.csv", audit)
results = []
daily = []
months = []
rng = np.random.default_rng(847)
flips = {g: rng.choice([-1, 1], (2000, len(v))) for g, v in days.items()}
for (group, entry, exit_name), batch in sorted(rules.items()):
    dates = sorted(days[group])
    for cap in (False, True):
        held = []
        chosen = []
        for date, start, end, a, b, s, n in sorted(batch):
            held = [(z, v) for z, v in held if z >= start]
            if cap:
                remaining = 100000 - sum(v for z, v in held)
                n = min(n, int(remaining / (a * 1.0015)))
                if n < 1 or len(held) >= 1:
                    continue
                held.append((end, n * a * 1.0015))
            chosen.append((dates.index(date), a * n, b * n, s))
        if not chosen:
            continue
        idx, en, ex, direction = np.array(chosen).T
        buy = np.where(direction == 1, en, ex)
        sell = np.where(direction == 1, ex, en)
        gross = sell - buy
        row = {
            "sample": group,
            "entry": entry,
            "exit": exit_name,
            "one_slot": int(cap),
            "n": len(idx),
            "gross": sum(gross),
        }
        for bp in slips:
            u = buy * (1 + bp / 10000)
            v = sell * (1 - bp / 10000)
            fee = np.minimum(20, u * 0.0003) + np.minimum(20, v * 0.0003)
            fee = (fee + (u + v) * 0.000031701) * 1.18 + v * 0.00025 + u * 0.00003
            net = v - u - fee
            row[f"net{bp}"] = sum(net)
            if bp == 10:
                ds = np.bincount(idx.astype(int), weights=net, minlength=len(dates))
                split = len(ds) // 2
                curve = np.cumsum(np.r_[0, ds])
                cuts = range(max(1, int(len(ds) * 0.3)), min(len(ds), int(len(ds) * 0.7) + 1))
                row.update(
                    charges10=sum(fee),
                    slippage10=sum(buy + sell) * 0.001,
                    win10=np.mean(net > 0),
                    first10=sum(ds[:split]),
                    last10=sum(ds[split:]),
                    no_best_day10=sum(ds) - max(ds),
                    no_best_trade10=sum(net) - max(net),
                    drawdown10=max(np.maximum.accumulate(curve) - curve),
                    active_days=len(set(idx)),
                    positive_days=sum(ds > 0),
                    both_splits10=sum(sum(ds[:k]) > 0 and sum(ds[k:]) > 0 for k in cuts),
                    split_count=len(cuts),
                    placebo10=(1 + np.sum(np.sum(flips[group] * ds, axis=1) >= sum(ds) - 1e-7))
                    / 2001,
                )
                for month in sorted({date.month for date in dates}):
                    months.append(
                        {
                            "sample": group,
                            "entry": entry,
                            "exit": exit_name,
                            "one_slot": int(cap),
                            "month": month,
                            "net10": round(
                                sum(
                                    v
                                    for v, date in zip(ds, dates, strict=True)
                                    if date.month == month
                                ),
                                4,
                            ),
                        }
                    )
                if group == "paired":
                    daily.extend(
                        {
                            "entry": entry,
                            "exit": exit_name,
                            "one_slot": int(cap),
                            "day": i + 1,
                            "net10": round(value, 4),
                        }
                        for i, value in enumerate(ds)
                    )
        row["break_even_bp"] = row["net0"] / (row["net0"] - row["net1"])
        results.append(
            {
                k: round(float(v), 5) if isinstance(v, (float, np.floating)) else v
                for k, v in row.items()
            }
        )
save("grid.csv", results)
save("daily.csv", daily)
save("months.csv", months)
print(len(results), "rows")
