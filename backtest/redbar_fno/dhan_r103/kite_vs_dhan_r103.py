# ruff: noqa  -- one-off research script, kept as run
"""R103 side check: the 24 Red Bar trades already priced on REAL Kite 1m bars (dec2026/, 2026-11-20 -> 12-11),
re-priced on Dhan bars with the R103 fill rules. Agreement here says the R103 numbers are the same market data
the live check used. Fetches what is missing (MONTH, PE, ATM+-3; code 2 before the Nov expiry, else 1).

    uv run python backtest/redbar_fno/dhan_r103/kite_vs_dhan_r103.py <dec2026_dir> [--fetch]
"""

import sys
from datetime import date, datetime, timedelta

import numpy as np
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
from database import options_history_db as ohdb
from services import options_history_backfill as bf

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
from price_r103 import costs, first_traded, ENTRY_WAIT

NOV_EXPIRY = date(2026, 11, 24)


def main():
    d = sys.argv[1]
    T = pd.concat([pd.read_csv(f"{d}/nov2026_trades.csv"), pd.read_csv(f"{d}/dec2026_trades.csv")])
    T = T[T.taken] if "taken" in T else T
    T["code"] = [2 if date.fromisoformat(x) <= NOV_EXPIRY else 1 for x in T.date]
    ohdb.init_database()
    if "--fetch" in sys.argv:
        unders = bf.ensure_underlyings(sorted(T.symbol.unique()))
        work = []
        for (sym, code), g in T.groupby(["symbol", "code"]):
            wins = sorted({(date.fromisoformat(x),) * 2 for x in g.date})
            work += bf.plan(
                underlyings={sym: unders[sym]},
                expiry_flag_for=lambda u: "MONTH",
                codes=[int(code)],
                strikes=3,
                sides=["PE"],
                interval="1",
                windows=wins,
            )
        print("calls", len(work))
        if work:
            from services.dhan_options_client import DhanOptionsClient

            c = DhanOptionsClient(
                rate_per_sec=4.0, daily_cap=90_000, calls_already_today=bf.calls_logged_today()
            )
            c.check_token()
            print(bf.execute(work, c, "1").line())
    rows = []
    for r in T.itertuples():
        day = pd.Timestamp(r.date)
        s = ohdb.get_contract_series(
            underlying=r.symbol,
            expiry_flag="MONTH",
            expiry_code=int(r.code),
            strike=float(r.strike),
            option_type="PE",
            start=day + timedelta(hours=9, minutes=15),
            end=day + timedelta(hours=15, minutes=30),
        )
        s["ts"] = pd.to_datetime(s.ts) if len(s) else s.get("ts")
        t0 = pd.Timestamp(r.t_in) + timedelta(minutes=1)
        pe, ti = first_traded(s, t0, t0 + timedelta(minutes=ENTRY_WAIT)) if len(s) else (None, None)
        px, to = (
            first_traded(
                s,
                max(pd.Timestamp(r.t_out), ti + timedelta(minutes=1)),
                day + timedelta(hours=15, minutes=29),
            )
            if pe is not None
            else (None, None)
        )
        exp = None
        rows.append(
            dict(
                symbol=r.symbol,
                date=r.date,
                reason=r.reason,
                kite_in=r.opt_in,
                kite_out=r.opt_out,
                dhan_in=pe,
                dhan_out=px,
                kite_net10=r.net_1pct,
                dhan_net10=float(
                    costs(
                        np.array([pe or np.nan]),
                        np.array([px or np.nan]),
                        np.array([r.lot]),
                        [r.date],
                        0.01,
                    )[0]
                ),
            )
        )
    R = pd.DataFrame(rows)
    R.to_csv(f"{__file__.rsplit(chr(92), 1)[0]}/r103_kite_vs_dhan.csv", index=False)
    print(R.round(2).to_string())
    ok = R.dropna(subset=["dhan_net10"])
    print(
        f"priced {len(ok)}/{len(R)}; Kite net {ok.kite_net10.sum():.0f} vs Dhan net {ok.dhan_net10.sum():.0f}"
    )
    print(
        "entry rel diff % median",
        ((ok.dhan_in / ok.kite_in - 1) * 100).median().round(2),
        "exit",
        ((ok.dhan_out / ok.kite_out - 1) * 100).median().round(2),
    )


if __name__ == "__main__":
    main()
