"""One-lot near-month stock option pricing from frozen input and Dhan files."""

import sys
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd


def match(folder):
    f = pd.read_parquet(folder / "inputs.parquet")
    f = f[f.expiry < pd.Timestamp("2026-12-23")].copy()
    if f.id.duplicated().any():
        raise ValueError("Duplicate journal keys")
    d = duckdb.connect()
    d.register("journal", f)
    path = str(folder / "*_*.parquet")
    data = d.execute(
        """with bars as (
    select underlying,option_type,ts,strike,open as p,volume,spot from read_parquet(?,union_by_name=true)
    where interval='1' and expiry_code=1 and expiry_flag='MONTH' and instrument='OPTSTK'
    and ts::time between '09:15' and '15:29' and open>0 and volume>0
    ), hits as (
    select id,ts,p,spot,ent,ex from journal join bars
    on sym=underlying and typ=option_type and ent::date=ts::date
    and abs(journal.strike-bars.strike)<0.00001 and volume>=lot
    and ((ts>=ent and ts<ex and ts<date_trunc('minute',ent)+interval 4 minute)
    or (ts>=ex and ts<date_trunc('minute',ex)+interval 11 minute))
    )
    select id,min(ts) filter(where ts<ex) as buy_time, arg_min(p,ts) filter(where ts<ex) as a,
    min(ts) filter(where ts>=ex) as sell_time,arg_min(p,ts) filter(where ts>=ex) as b
    from hits group by id""",
        [path],
    ).df()
    x = f.merge(data, on="id", how="left")
    x["delay_in"] = (x.buy_time - x.ent.dt.ceil("min")).dt.total_seconds() / 60
    x["delay_out"] = (x.sell_time - x.ex.dt.ceil("min")).dt.total_seconds() / 60
    x["expiry_day"] = x.ent.dt.normalize() == x.expiry
    x["month"] = x.ent.dt.month
    x["premium"] = x.a * x.lot
    return x


def price(x, spread):
    y = x.sort_values(["buy_time", "id"]).copy()
    entry = y.a * y.lot
    exit_value = y.b * y.lot
    u = entry * (1 + spread / 2)
    v = exit_value * (1 - spread / 2)
    y["option_gross"] = exit_value - entry
    y["friction"] = spread / 2 * (entry + exit_value)
    y["charges"] = (40 + (u + v) * 0.000356301) * 1.18 + v * 0.0015 + u * 0.00003
    y["net"] = v - u - y.charges
    y["cost"] = u + 23.6 + u * (0.000356301 * 1.18 + 0.00003)
    if not np.allclose(y.net, y.option_gross - y.friction - y.charges):
        raise ValueError("Charges do not reconcile")
    return y


def fund(y):
    # Fully paid premiums, no cash top-ups. Reserve round-trip costs at entry
    # using a fixed cash buffer. Release premium and realized net after exit.
    holdings = []
    cash = 20000
    taken = []
    for r in y.itertuples():
        for pos in sorted(holdings):
            if pos[0] >= r.buy_time:
                break
            cash += pos[1]
            holdings.remove(pos)
        if r.cost + 100 > cash:
            continue
        cash -= r.cost + 100
        holdings.append((r.sell_time, r.cost + 100 + r.net))
        taken.append(r.id)
    result = y[y.id.isin(taken)]
    if abs(cash + sum(p[1] for p in holdings) - 20000 - result.net.sum()) > 0.01:
        raise ValueError("Cash mismatch")
    return result


def summarize(y):
    return {
        "trades": len(y),
        "stock_win_pct": 100 * (y.gross > 0).mean(),
        "equity_net": y.equity.sum(),
        "option_win_pct": 100 * (y.option_gross > 0).mean(),
        "net_win_pct": 100 * (y.net > 0).mean(),
        "option_gross": y.option_gross.sum(),
        "charges": y.charges.sum(),
        "spread_cost": y.friction.sum(),
        "option_net": y.net.sum(),
        "median_outlay": y.premium.median(),
        "avg_win": y.loc[y.net > 0, "net"].mean(),
        "avg_loss": y.loc[y.net < 0, "net"].mean(),
    }


def run(folder, dest):
    dest.mkdir(exist_ok=True, parents=True)
    x = match(folder)
    x.to_parquet(folder / "matched.parquet")
    # Verify coverage independently from P&L and flag two-sided missingness.
    x["entry_ok"] = x.delay_in < 3
    x["exit_ok"] = x.delay_out < 3
    x["paired"] = x.entry_ok & x.exit_ok
    x["priced_equity"] = x.equity.where(x.paired, 0.0)
    x.groupby("month").agg(
        eligible=("id", "size"),
        entry_ok=("entry_ok", "sum"),
        exit_ok=("exit_ok", "sum"),
        paired=("paired", "sum"),
        all_equity=("equity", "sum"),
        priced_equity=("priced_equity", "sum"),
    ).to_csv(dest / "coverage.csv", float_format="%.2f")
    results = []
    monthly = []
    for minutes in (1, 3, 10):
        base = x[(x.delay_in < min(minutes, 3)) & (x.delay_out < minutes)]
        for spread in (0, 0.005, 0.01, 0.0147, 0.0218):
            y = price(base, spread)
            normal = y[~y.expiry_day]
            for name, book in [
                ("all", y),
                ("call", y[y.typ == "CE"]),
                ("put", y[y.typ == "PE"]),
                ("non_expiry", normal),
                ("funded", fund(normal)),
                ("funded_calls", fund(normal[normal.typ == "CE"])),
                ("funded_puts", fund(normal[normal.typ == "PE"])),
            ]:
                results.append(
                    {
                        "minutes": minutes,
                        "spread_pct": spread * 100,
                        "book": name,
                        **summarize(book),
                    }
                )
                if minutes == 3 and spread == 0.0147:
                    for m, sub in book.groupby("month"):
                        monthly.append({"month": m, "book": name, **summarize(sub)})
    pd.DataFrame(results).to_csv(dest / "grid.csv", index=False, float_format="%.4f")
    pd.DataFrame(monthly).to_csv(dest / "monthly.csv", index=False, float_format="%.4f")
    # Does the matched cash ledger encounter an unresolved exit if we do not
    # screen for an exit upfront? Stop at first unknown rather than invent a fill.
    pending = x[x.entry_ok & ~x.expiry_day].copy()
    pending.loc[~pending.exit_ok, "b"] = np.nan
    cash = 20000
    holds = []
    for row in price(pending[pending.exit_ok], 0.0147).itertuples():
        if row.sell_time <= row.buy_time:
            raise ValueError("Nonpositive holding time")
    for row in pending.sort_values(["buy_time", "id"]).itertuples():
        for item in sorted(holds):
            if item[0] >= row.buy_time:
                break
            cash += item[1]
            holds.remove(item)
        debit = row.premium * 1.00735
        reserve = debit * (1 + 0.000356301 * 1.18 + 0.00003) + 123.6
        if reserve > cash:
            continue
        if not row.exit_ok:
            print("First unresolved affordable exit", row.buy_time.date(), "free cash", round(cash))
            break
        cash -= reserve
        credit = row.b * row.lot * 0.99265
        holds.append((row.sell_time, credit * (1 - 0.000356301 * 1.18 - 0.0015) - 23.6 + 100))
    else:
        print("All affordable exits resolved")
    print(len(x), x.buy_time.count(), x.sell_time.count(), len(base))
    print(
        pd.DataFrame(results)
        .query("minutes==3 and spread_pct==1.47")
        .round(2)
        .to_string(index=False)
    )


if __name__ == "__main__":
    run(Path(sys.argv[1]), Path(sys.argv[2]))
