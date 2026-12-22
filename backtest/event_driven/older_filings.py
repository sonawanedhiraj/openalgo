"""R117: the R116 dataset for filings from before July 2025 (issue #832).

NSE's announcement text did not name results filings in the same way then, so a
results day comes from NSE's board-meeting calendar (purpose "Financial
Results") and the event time is the first board-outcome or results filing from
that day. Stocks count only if they had a future trading on the entry day.

    uv run python backtest/event_driven/older_filings.py --root <main checkout>

Writes events.parquet, bars.parquet and priced.parquet. ``--check`` instead
compares the method with the R113/R114 events, where both exist.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backtest.event_driven.build_dataset import to_bars  # noqa: E402
from backtest.event_driven.common import runup_pct  # noqa: E402
from backtest.event_driven.simulate import price_events  # noqa: E402

DATA = "outputs/event_driven_2024"
FIRST, LAST = date(2024, 1, 1), date(2025, 6, 30)
WINDOWS = {
    "2024": (DATA, FIRST, LAST),
    "2022": ("outputs/event_driven_2022", date(2022, 1, 1), date(2023, 11, 30)),
}
CATEGORIES = ("Outcome of Board Meeting", "Financial Result Updates")
FO = "backtest/r85_options/data/fo.duckdb"
R80 = "backtest/r80_scanner/data/bars_r80.duckdb"
R81 = "backtest/r81_entry/data/bars_r81.duckdb"
HIST = "db/historify.duckdb"
# NSE's filings carry today's symbol; the F&O list and the R80 bars the old one.
RENAMED = {
    "TATAMOTORS": "TMPV",
    "LTIM": "LTM",
    "ZOMATO": "ETERNAL",
    "L&TFH": "LTF",
    "MCDOWELL-N": "UNITDSPR",
    "GMRINFRA": "GMRAIRPORT",
    "IBULHSGFIN": "SAMMAANCAP",
}


def quarter_before(d: date) -> date:
    """The last quarter end before ``d``."""
    first = date(d.year, 3 * ((d.month - 1) // 3) + 1, 1)
    return first - timedelta(days=1)


def results_meetings(raw: dict) -> pd.DataFrame:
    rows = [q for part in raw.values() for q in part]
    keep = []
    for q in rows:
        text = f"{q.get('bm_purpose') or ''} {q.get('bm_desc') or ''}".lower()
        if "financial result" in text:
            d = datetime.strptime(q["bm_date"], "%d-%b-%Y").date()
            keep.append((q["bm_symbol"], d, quarter_before(d).isoformat()))
    return pd.DataFrame(keep, columns=["symbol", "meeting", "period_end"]).drop_duplicates()


def match_filings(meetings: pd.DataFrame, ann: pd.DataFrame) -> pd.DataFrame:
    """First outcome or results filing from the meeting day to the end of the next day."""
    a = ann[ann["category"].isin(CATEGORIES)].dropna(subset=["announced_at"])
    m = meetings.merge(a, on="symbol")
    start = pd.to_datetime(m["meeting"])
    m = m[(m["announced_at"] >= start) & (m["announced_at"] < start + pd.Timedelta(days=2))]
    m = m.sort_values(["announced_at", "seq_id"]).drop_duplicates(["symbol", "period_end"])
    return m.reset_index(drop=True)


def read_ann(paths: list[Path]) -> pd.DataFrame:
    out = []
    for p in paths:
        con = duckdb.connect(str(p), read_only=True)
        out.append(
            con.execute(
                "SELECT seq_id, symbol, category, summary_text, announced_at FROM announcements "
                "WHERE category IN ('Outcome of Board Meeting', 'Financial Result Updates')"
            ).df()
        )
        con.close()
    return pd.concat(out).drop_duplicates("seq_id")


def fo_days(root: Path) -> dict[str, set]:
    con = duckdb.connect(str(root / FO), read_only=True)
    con.execute("SET memory_limit='2GB'")
    df = con.execute(
        "SELECT DISTINCT symbol, date FROM fo WHERE kind='FUT' AND date BETWEEN ? AND ?",
        [FIRST - timedelta(days=10), LAST + timedelta(days=60)],
    ).df()
    con.close()
    df["symbol"] = df["symbol"].replace(RENAMED)
    return {s: set(pd.to_datetime(g["date"]).dt.date) for s, g in df.groupby("symbol")}


def was_in_fo(days: dict[str, set], symbol: str, d: date) -> bool:
    have = days.get(symbol, set())
    return any(d - timedelta(days=i) in have for i in range(1, 6))


def load_bars(root: Path, ev: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    """1m bars around each event and daily closes, one source per symbol.

    Sources can differ in split adjustment, so they are never mixed within a
    symbol. R81's older closes are scaled to R80 on the days they share.
    """
    con = duckdb.connect()
    con.execute("SET memory_limit='3GB'; SET threads=4")
    for name, path in (("r80", R80), ("r81", R81), ("hist", HIST)):
        con.execute(f"ATTACH '{(root / path).as_posix()}' AS {name} (READ_ONLY)")
    old = {new: was for was, new in RENAMED.items()}
    con.register(
        "ev",
        pd.concat([ev, ev.assign(symbol=ev["symbol"].map(old)).dropna(subset=["symbol"])])[
            ["symbol", "announced_at"]
        ],
    )
    near = "b.ts BETWEEN ev.announced_at - INTERVAL 6 DAY AND ev.announced_at + INTERVAL 14 DAY"
    lo, hi = FIRST - timedelta(days=70), LAST + timedelta(days=21)
    span = f"ts BETWEEN DATE '{lo}' AND DATE '{hi}'"
    con.execute(
        f"""CREATE TEMP TABLE h AS SELECT symbol, make_timestamp((timestamp + 19800) * 1000000) AS ts,
        open, close FROM hist.market_data WHERE interval='1m'
        AND ((exchange='NSE' AND symbol IN (SELECT symbol FROM ev)) OR (exchange='NSE_INDEX' AND symbol='NIFTY'))
        AND timestamp BETWEEN epoch(DATE '{lo}') AND epoch(DATE '{hi}')"""
    )
    bars, daily = [], []
    for name, table in (("r80", "r80.prices_1m"), ("hist", "h"), ("r81", "r81.m1")):
        bars.append(
            con.execute(
                f"SELECT DISTINCT b.symbol, b.ts, b.open, b.close FROM {table} b JOIN ev "
                f"ON b.symbol = ev.symbol AND {near}"
            )
            .df()
            .assign(src=name)
        )
        daily.append(
            con.execute(
                f"SELECT symbol, ts::DATE AS d, arg_max(close, ts) AS close FROM {table} "
                f"WHERE {span} AND symbol IN (SELECT symbol FROM ev UNION SELECT 'NIFTY') "
                "AND ts::TIME BETWEEN TIME '09:15' AND TIME '15:29' GROUP BY 1, 2 ORDER BY 1, 2"
            )
            .df()
            .assign(src=name)
        )
    nifty = con.execute("SELECT * FROM h WHERE symbol='NIFTY'").df().assign(src="hist")
    con.close()
    out = [pd.concat([*bars, nifty]), pd.concat(daily)]
    for df in out:
        df["symbol"] = df["symbol"].replace(RENAMED)
    return out[0], out[1]


def spliced_closes(daily: pd.DataFrame, symbol: str, src: str) -> list[tuple[date, float]]:
    d = daily[daily["symbol"] == symbol]
    main = d[d["src"] == src].set_index("d")["close"]
    if src != "r81":
        old = d[d["src"] == "r81"].set_index("d")["close"]
        both = main.index.intersection(old.index)[:5]
        early = old[old.index < main.index.min()] if len(main) else old[:0]
        if len(both) and len(early):
            main = pd.concat([early * (main[both] / old[both]).median(), main])
    return [(pd.Timestamp(i).date(), float(c)) for i, c in main.items()]


def build(root: Path, ev: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    bars, daily = load_bars(root, ev)
    ev = ev.assign(seq_id=ev["seq_id"].astype(str))
    nifty = to_bars(bars[bars["symbol"] == "NIFTY"])
    nclose = spliced_closes(daily, "NIFTY", "hist")
    groups = dict(list(bars.groupby(["symbol", "src"])))
    rows, used, closes = [], [], {}
    for e in ev.itertuples():
        t = e.announced_at.to_pydatetime()
        row = {"seq_id": e.seq_id, "src": None, "skip_reason": "no_price_around_event"}
        for src in ("r80", "hist", "r81"):
            g = groups.get((e.symbol, src))
            if g is None:
                continue
            w = g[(g.ts >= t - timedelta(days=6)) & (g.ts <= t + timedelta(days=14))]
            if (
                w.empty
                or w.ts.min() > t
                or w.ts.dt.date.nunique() < 5
                or w.ts.max() < t + timedelta(days=5)
            ):
                continue
            ref, nref = to_bars(w).last_close_before(t), nifty.last_close_before(t)
            if not ref or t - ref[0] > timedelta(days=6):
                continue
            c = closes.setdefault((e.symbol, src), spliced_closes(daily, e.symbol, src))
            row |= {
                "src": src,
                "skip_reason": None,
                "ref_price": ref[1],
                "runup_stock_pct": runup_pct(c, ref[1], t),
                "runup_nifty_pct": runup_pct(nclose, nref[1], t),
            }
            used.append(w.assign(symbol=e.seq_id))
            break
        rows.append(row)
    ev = ev.merge(pd.DataFrame(rows), on="seq_id")
    live = ev[ev["skip_reason"].isna()]
    # Each event carries its own bars, so a re-used symbol never mixes sources.
    cut = pd.concat([*used, bars[bars["symbol"] == "NIFTY"]])[["symbol", "ts", "open", "close"]]
    priced = price_events(live.assign(symbol=live["seq_id"]), cut)
    priced["symbol"] = priced["seq_id"].map(live.set_index("seq_id")["symbol"])
    return ev, cut, priced


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--check", action="store_true", help="compare with the July 2025 events")
    p.add_argument("--window", choices=list(WINDOWS), default="2024")
    a = p.parse_args()
    global DATA, FIRST, LAST
    DATA, FIRST, LAST = WINDOWS[a.window]
    out = a.root / DATA
    meet = results_meetings(json.loads((out / "meetings.json").read_text(encoding="utf-8")))
    if a.check:
        old = pd.read_parquet(a.root / "outputs/event_driven/events.parquet")
        old = old[old["announced_at"].between("2025-07-01", "2025-08-31")]
        tape = read_ann([a.root / "outputs/news_event_study/announcements.duckdb"])
        got = match_filings(meet[meet["meeting"] >= date(2025, 7, 1)], tape)
        m = old.merge(got, on="symbol", how="left", suffixes=("", "_new"))
        gap = (m["announced_at_new"] - m["announced_at"]).dt.total_seconds() / 60
        print(
            f"events {len(m)}, found {gap.notna().sum()}, same minute {(gap.abs() < 1).sum()}, within 30 min {(gap.abs() <= 30).sum()}"
        )
        print(m.loc[~(gap.abs() <= 30), ["symbol", "announced_at", "announced_at_new"]].to_string())
        return
    ann = read_ann([out / "ann_a.duckdb", out / "ann_b.duckdb"])
    days = fo_days(a.root)
    ev = match_filings(meet, ann)
    ev = ev[ev["announced_at"].between(str(FIRST), f"{LAST} 23:59:59")]
    ev = ev[[was_in_fo(days, s, t.date()) for s, t in zip(ev.symbol, ev.announced_at, strict=True)]]
    ev, bars, priced = build(a.root, ev.reset_index(drop=True))
    ev.to_parquet(out / "events.parquet")
    bars.to_parquet(out / "bars.parquet")
    priced.to_parquet(out / "priced.parquet")
    print(ev.groupby("period_end").agg(events=("seq_id", "size"), priced=("src", "count")))
    print("no price:", sorted(ev[ev.skip_reason.notna()].symbol.unique()))
    print("F&O names without any event:", sorted(set(days) - set(ev.symbol)))
    print(priced["problem"].value_counts(dropna=False).to_string())


if __name__ == "__main__":
    main()
