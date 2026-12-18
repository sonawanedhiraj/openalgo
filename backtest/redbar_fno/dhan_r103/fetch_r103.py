# ruff: noqa  -- one-off research script, kept as run
"""R103 step 1: targeted Dhan backfill for the R101 Red Bar ITM-put book (issue #800).

Fetches ONLY what the book needs: for every candidate trade (symbol, date) one 1-day window,
MONTH series, PE, ATM-3..ATM+3. The expiry code is chosen per trade so Dhan's "near/next"
matches the book's contract (nearest monthly expiry >= D+4): code 1 when the book used the
current month, code 2 when it had already rolled to next month.

Resumable: windows already logged ok/empty are skipped (options_fetch_log).

    uv run python backtest/redbar_fno/dhan_r103/fetch_r103.py <exit_variants_priced.csv> [--dry-run]
"""

import sys
from collections import defaultdict
from datetime import date, datetime

import pandas as pd
from dotenv import load_dotenv

load_dotenv()

from database import options_history_db as ohdb
from services import options_history_backfill as bf


def book(path):
    X = pd.read_csv(path)
    X = X[(X.variant == "be_1R_eod") & (~X.oversold)].copy()
    exps = sorted(pd.to_datetime(X.expiry.unique()).date)
    d = pd.to_datetime(X.date).dt.date
    near = [min(e for e in exps if e >= x) for x in d]  # Dhan "near" on date D
    X["code"] = [1 if pd.Timestamp(e).date() == n else 2 for e, n in zip(X.expiry, near)]
    return X


def main():
    path = sys.argv[1]
    dry = "--dry-run" in sys.argv
    X = book(path)
    print("candidates", len(X), "code counts", X.code.value_counts().to_dict())
    ohdb.init_database()
    unders = bf.ensure_underlyings(sorted(X.symbol.unique()))
    missing = sorted(set(X.symbol) - set(unders))
    print("no Dhan id:", missing)
    groups = defaultdict(list)
    for r in X.itertuples():
        if r.symbol in unders:
            dd = date.fromisoformat(r.date)
            groups[(r.symbol, r.code)].append((dd, dd))
    work = []
    for (sym, code), wins in groups.items():
        work += bf.plan(
            underlyings={sym: unders[sym]},
            expiry_flag_for=lambda u: "MONTH",
            codes=[code],
            strikes=3,
            sides=["PE"],
            interval="1",
            windows=sorted(set(wins)),
        )
    work.sort(key=lambda w: (w["from_date"], w["underlying"], abs(w["strike_offset"])))
    print(f"db={ohdb.get_db_path()} calls_to_make={len(work)} ~{len(work) / 4 / 60:.0f} min")
    if dry or not work:
        return 0
    from services.dhan_options_client import DhanOptionsClient

    client = DhanOptionsClient(
        rate_per_sec=4.0, daily_cap=90_000, calls_already_today=bf.calls_logged_today()
    )
    client.check_token()
    print(f"token valid until {client.expires_at:%Y-%m-%d %H:%M}; start {datetime.now():%H:%M:%S}")
    s = bf.execute(work, client, "1")
    print(s.line())
    print(ohdb.get_stats())
    return 2 if s.stopped else 0


if __name__ == "__main__":
    sys.exit(main())
