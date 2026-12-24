# ruff: noqa  -- one-off research script, kept as run
"""R104 step 2: Dhan backfill for every 2026 redbar_put signal on a tradeable day (issue #802).

For every (symbol, date) signal -- uncapped, because an OI skip frees a slot for a later
signal -- one FULL-DAY window, MONTH series, ATM-3..ATM+3, sides as given. The expiry code is
the live contract's: nearest monthly expiry >= D + min_days_to_expiry (4); Dhan code 1 = the
nearest expiry on D, code 2 = next month (the #669 / D+4 roll).
Writes to the DB named by OPTIONS_HISTORY_DATABASE_PATH (a separate research DuckDB, so this
never collides with a writer on db/options_history.duckdb). Resumable via options_fetch_log.

    OPTIONS_HISTORY_DATABASE_PATH=<research.duckdb> uv run python fetch_r104.py <signals.csv>
        [--sides PE] [--rate 1] [--dry-run]
"""

import sys
from collections import defaultdict
from datetime import date, datetime, timedelta

import pandas as pd
from dotenv import load_dotenv

load_dotenv()

from database import options_history_db as ohdb
from services import options_history_backfill as bf

# NSE monthly stock-option expiries (from the F&O bhavcopy; last Tuesday, holiday-shifted)
EXPIRIES = [
    date.fromisoformat(x)
    for x in (
        "2025-12-30 2026-01-27 2026-02-24 2026-03-30 2026-04-28 2026-05-26 2026-06-30 "
        "2026-07-28 2026-08-25 2026-09-29 2026-10-27 2026-11-23 2026-12-29 2027-01-25"
    ).split()
]
MIN_DTE = 4


def code_for(d: date) -> tuple[int, date]:
    near = min(e for e in EXPIRIES if e >= d)
    if (near - d).days >= MIN_DTE:
        return 1, near
    return 2, min(e for e in EXPIRIES if e > near)


def arg(name, default):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def main():
    S = pd.read_csv(sys.argv[1])
    S = S[S.tradeable_day].copy()
    S["d"] = pd.to_datetime(S.date).dt.date
    S["code"] = [code_for(d)[0] for d in S.d]
    sides = arg("--sides", "PE").split(",")
    rate = float(arg("--rate", "1"))
    print("signals", len(S), "code counts", S.code.value_counts().to_dict())
    ohdb.init_database()
    unders = bf.ensure_underlyings(sorted(S.symbol.unique()))
    print("no Dhan id:", sorted(set(S.symbol) - set(unders)))
    groups = defaultdict(set)
    for r in S.itertuples():
        if r.symbol in unders:
            groups[(r.symbol, r.code)].add((r.d, r.d))
    work = []
    for (sym, code), wins in groups.items():
        work += bf.plan(
            underlyings={sym: unders[sym]},
            expiry_flag_for=lambda u: "MONTH",
            codes=[code],
            strikes=3,
            sides=sides,
            interval="1",
            windows=sorted(wins),
        )
    work.sort(key=lambda w: (w["from_date"], w["underlying"], abs(w["strike_offset"])))
    print(f"db={ohdb.get_db_path()} calls_to_make={len(work)} ~{len(work) / rate / 60:.0f} min")
    if "--dry-run" in sys.argv or not work:
        return 0
    from services.dhan_options_client import DhanOptionsClient

    from services import dhan_token_service as dts

    client = DhanOptionsClient(
        dts.get_access_token(), rate_per_sec=rate, daily_cap=45_000, calls_already_today=0
    )
    client.check_token()
    print(f"token valid until {client.expires_at:%Y-%m-%d %H:%M}; start {datetime.now():%H:%M:%S}")
    s = bf.execute(work, client, "1")
    print(s.line())
    print(ohdb.get_stats())
    return 2 if s.stopped else 0


if __name__ == "__main__":
    sys.exit(main())
