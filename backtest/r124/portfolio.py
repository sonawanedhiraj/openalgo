"""Cash ledger for R124. One independent account per specification and cost level."""

import sys
from collections import defaultdict
from itertools import product
from pathlib import Path

import numpy as np
import pandas as pd


def settle(a, b, q, s, bp):
    buy, sell = (a, b) if s == 1 else (b, a)
    u = buy * q * (1 + bp / 10000)
    v = sell * q * (1 - bp / 10000)
    fee = (
        (min(20, u * 0.0003) + min(20, v * 0.0003) + (u + v) * 0.000031701) * 1.18
        + v * 0.00025
        + u * 0.00003
    )
    return v - u - fee, fee


CASH = 20000
SLIPS = (0, 2, 5, 10, 15)


def specs():
    yield "winner", 1, 1, 355, "equal"
    for mode in ("winner", "short"):
        for cap, limit in product((2, 3, 4, 6), (30, 60, 355)):
            yield mode, cap, 1, limit, "equal"
    for mode in ("open_gate", "open_short", "repeat_gate", "repeat_short"):
        for slots in (2, 3, 4, 6):
            for budget in ("equal", "pool", "higher", "spare"):
                for cap in [slots] if mode.startswith("open") or slots == 6 else [slots, 6]:
                    yield mode, cap, slots, 355, budget

    for cap in (2, 3, 6):
        for limit in (60, 355):
            yield "after_open", cap, 1, limit, "equal"


def size(price, risk, slots, budget, equity, orders):
    # Entry notional only; hold back margin plus planned stop and a fee/slippage allowance.
    used = sum(o[1] for o in orders)
    held = sum(o[2] for o in orders)
    reserves = sum(o[3] for o in orders)
    capital = min(CASH, equity)
    free = max(0, capital - used / 5 - reserves)
    allowance = risk + 0.005 * (price + risk)
    per_stop = (
        500
        if budget in ("higher", "spare")
        else 500 / slots
        if budget == "equal"
        else max(0, 500 - held)
    )
    slot_cap = capital if budget in ("pool", "spare") else capital / slots
    q = max(
        0, min(int(per_stop // risk), int(min(slot_cap, free) // (price * 1.0015 / 5 + allowance)))
    )
    return q, q * price * 1.0015, q * risk, q * allowance


def run(scans, spec, bp, details=False):
    mode, cap, slots, limit, budget = spec
    gate = mode in ("winner", "open_gate", "repeat_gate", "after_open")
    opening = mode.startswith("open") or cap == 1
    equity = CASH
    peak = CASH
    dd = peak_notional = peak_stop = peak_slots = 0
    fills = []
    multi = 0
    for date, blocks in scans:
        used = set()
        orders = []
        count = 0

        def close(before, book=orders):
            nonlocal equity, peak, dd
            for order in sorted(book, key=lambda p: p[0]):
                if order[0] >= before:
                    break
                equity += order[4]
                peak = max(peak, equity)
                dd = max(dd, peak - equity)
                book.remove(order)

        for k, ranked in blocks:
            if mode == "after_open" and k != 15 and count == 0:
                break
            if opening and k != 15:
                break
            if count >= cap:
                break
            close(k + 1)
            if len(orders) >= slots or (gate and not ranked[0].gate):
                continue
            if mode in ("winner", "after_open"):
                eligible = ranked[:1]
            else:
                eligible = [r for r in ranked if r.symbol not in used][
                    : min(slots - len(orders), cap - count)
                ]
            for r in eligible:
                if not r.valid or r.symbol in used:
                    continue
                q, notional, risk, reserve = size(r.price, r.risk, slots, budget, equity, orders)
                if not q:
                    continue
                end = getattr(r, f"t{limit}")
                b = getattr(r, f"p{limit}")
                net, fee = settle(r.price, b, q, -1, bp)
                orders.append((end, notional, risk, reserve, net))
                exposure = sum(x[1] for x in orders)
                planned = sum(x[2] for x in orders)
                if (
                    exposure / 5 + sum(x[3] for x in orders) > min(CASH, equity) + 0.001
                    or len(orders) > slots
                    or planned > 500 * (slots if budget in ("higher", "spare") else 1) + 0.01
                ):
                    raise ValueError("Exposure, risk or slots exceeded")
                peak_slots = max(peak_slots, len(orders))
                peak_notional = max(peak_notional, exposure)
                peak_stop = max(peak_stop, planned)
                count += 1
                used.add(r.symbol)
                fills.append(
                    (
                        date,
                        count,
                        net,
                        fee,
                        (r.price + b) * q * bp / 10000,
                        (r.price - b) * q,
                        k,
                        r.symbol,
                        q,
                        end,
                    )
                )
        close(999)
        if orders or len(used) != count or count > cap:
            raise ValueError("Position audit")
        multi += int(count > 1)
    if details:
        return pd.DataFrame(
            fills,
            columns=[
                "date",
                "sequence",
                "net",
                "fee",
                "slip",
                "gross",
                "scan",
                "symbol",
                "qty",
                "exit",
            ],
        )
    pnls = np.array([x[2] for x in fills])
    if abs(CASH + sum(pnls) - equity) > 0.01:
        raise ValueError("Cash ledger mismatch")
    by_year = [sum(x[2] for x in fills if x[0].startswith(y)) for y in ("2024", "2025", "2026")]
    return [
        len(fills),
        multi,
        peak_slots,
        peak_notional,
        peak_stop,
        dd,
        equity - CASH,
        *by_year,
        sum(x[2] for x in fills if x[1] > 1),
        sum(x[3] for x in fills),
        sum(x[4] for x in fills),
        sum(x[5] for x in fills),
    ]


def load(folder):
    frame = pd.read_csv(folder / "paths.csv")
    groups = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    for r in frame.itertuples():
        groups[r.cut][r.date][r.k].append(r)
    return {
        cut: [(date, sorted(blocks.items())) for date, blocks in sorted(days.items())]
        for cut, days in groups.items()
    }


def main(root, dest):
    dest.mkdir(exist_ok=True, parents=True)
    datasets = load(root)
    ref = [
        r
        for _, blocks in datasets[375]
        for k, ranked in blocks
        if k == 15
        for r in ranked[:1]
        if r.gate and r.valid
    ]
    nets = [
        sum(
            settle(
                r.price, r.p355, min(int(500 // r.risk), int(100000 // (r.price * 1.0015))), -1, bp
            )[0]
            for r in ref
        )
        for bp in SLIPS
    ]
    print("Reference", len(ref), nets, flush=True)
    if len(ref) != 299 or abs(nets[2] - 19040.7459) > 0.01:
        raise ValueError("R123 reproduction failed")
    rows = []
    for cut, scans in datasets.items():
        for spec in specs():
            for bp in SLIPS:
                rows.append([cut, *spec, bp, *run(scans, spec, bp)])
        print("Completed", cut, flush=True)
    df = pd.DataFrame(
        rows,
        columns="cut mode cap slots limit budget bp n multi_days peak_slots peak_notional peak_stop drawdown net y2024 y2025 y2026 extra fees slippage gross".split(),
    )
    if not np.allclose(df.net, df.gross - df.slippage - df.fees):
        raise ValueError("Cost check")
    df.to_csv(dest / "grid.csv", index=False, float_format="%.5f")


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
