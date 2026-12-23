"""Independent sequential fill check and execution stress."""

import numpy as np
import pandas as pd
from guard import run
from study import bars, fields, out, t

cfg = [
    (1250000, 7.5, "none", 0),
    (1000000, 7.5, "none", 0),
    (1000000, 7.5, "stable", 0),
    (1250000, 3.5, "stable", 0.01),
    (1250000, 4, "stable", 0.01),
    (1250000, 5, "stable", 0.01),
]
names = ["baseline", "short_cap", "buffer", "risk35", "risk4", "risk5"]
tapes = {d: list(g.sort_values("m").itertuples()) for d, g in bars.groupby("date")}


def replay(r, case, bp, rate):
    cap, risk, confirm, guard = case
    buy = r.side == "long"
    sign = 1 if buy else -1
    tape = tapes[r.date]
    k = 15 if r.stage == 15 else 5
    stop = 0.03 if k == 15 else 0.015
    target = 0.06 if buy else 0.08
    budget = min(250000 * r.level, 5000 * risk / stop, 1250000 if buy else cap)
    if not buy and r.level == 5 and confirm == "stable" and tape[5].close > tape[4].close * 1.003:
        budget = 0
    desired = int(budget / tape[k - 1].close)
    start = 315
    filled = closed = gross = fees = received = peak = 0
    for b in tape:
        if b.m <= k:
            continue
        adding = b.m <= k + 5 and b.m < start
        if adding or b.m >= start:
            qty = (
                min(int(b.volume * rate), desired - filled if adding else filled - closed)
                if b.high > b.low
                else 0
            )
            sale = buy != adding
            value = (
                qty * (b.open + b.close + b.high + b.low) / 4 * (1 + (-bp if sale else bp) / 10000)
            )
            fees += 1.18 * (min(20, 0.0003 * value) + 0.000031701 * value) + value * (
                0.00025 if sale else 0.00003
            )
            if adding:
                filled += qty
                gross += value
            else:
                received += value
                closed += qty
                if filled == closed:
                    break
                continue
        if not filled:
            continue
        avg = gross / filled
        if adding:
            if guard and sign * (b.close - avg) <= -guard * avg:
                start = b.m + 1
        elif k == 15:
            if b.low <= max(avg, peak) * (1 - stop):
                start = b.m + 1
            peak = max(peak, b.high)
        elif buy:
            if b.low <= avg * (1 - stop) or b.high >= avg * (1 + target):
                start = b.m + 1
        elif b.high >= avg * (1 + stop) or b.low <= avg * (1 - target):
            start = b.m + 1
    mark = (filled - closed) * gross / max(1, filled) * (1 - sign * 0.10)
    return sign * (received + mark - gross) - fees, filled, fees, start, filled - closed


results = []
monthly = {}
for bp, rate in [(10, 0.025), (10, 0.02), (10, 0.05), (12, 0.025), (15, 0.025), (15, 0.05)]:
    a, z = run(bp, rate, cfg)
    a["label"] = names
    results.append(a)
    for name, case, x in zip(names, cfg, z, strict=True):
        if bp == 10 and rate == 0.025 or name in ["risk35", "risk4"]:
            q = np.array([replay(r, case, bp, rate) for r in t.itertuples()])
            if not np.allclose(q, x[:, [0, 3, 5, 6, 2]], rtol=0, atol=0.01):
                raise ValueError((name, bp, rate))
        if bp == 10 and rate == 0.025:
            if name == "baseline" and not np.allclose(x[:, 0], t.net, rtol=0, atol=0.01):
                raise ValueError("R132")
            led = pd.concat(
                [t[["date", "symbol", "side"]], pd.DataFrame(x, columns=fields)], axis=1
            )
            led["nominal_risk"] = led.budget * np.where(t.stage == 15, 0.03, 0.015)
            led["early_exit"] = led.start <= t.stage.fillna(5) + 6
            led.to_csv(out / f"{name}.csv", index=False)
            monthly[name] = led.groupby(led.date.dt.to_period("M")).net.sum()
pd.DataFrame(monthly).to_csv(out / "monthly.csv")
pd.concat(results).to_csv(out / "stress.csv", index=False)
print("Verified")
