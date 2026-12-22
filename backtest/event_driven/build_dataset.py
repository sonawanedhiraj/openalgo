"""Build the point-in-time results-event dataset (R113 step 1, issue #825).

Two stages, both resumable:

    events   select results filings on F&O names, attach pre-event context, and
             cut the 1m bars each event needs
    filings  fetch the filing PDFs for a seeded sample and store their TEXT
             (PDF bytes are parsed in memory and never written to disk)

Nothing here reads a price at or after the disclosure time into the context.
The bars file does hold later prices; only simulate.py reads it.
"""

from __future__ import annotations

import argparse
import io
import json
import random
import re
import sys
import threading
import time as time_mod
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

import duckdb
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backtest.event_driven.common import Bars, runup_pct  # noqa: E402

SEED = 825
MIN_TEXT_CHARS = 3000
MAX_TEXT_CHARS = 60_000
# Some PDFs pair a typed cover letter with scanned tables. In the first 71 filings
# the one such case held 4 table numbers and the next lowest held 155.
MIN_TABLE_NUMBERS = 100
TABLE_NUMBER = re.compile(r"(?<![\w.])\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+\.\d{2}\b")
MAX_PDF_BYTES = 40_000_000
MAX_PAGES = 60
ALLOWED_PREFIX = "https://nsearchives.nseindia.com/"

EVENT_SQL = """
SELECT a.seq_id, a.symbol, a.company_name, a.industry, a.announced_at,
       a.summary_text, a.attachment_url
FROM announcements a
WHERE a.symbol IN (SELECT symbol FROM opt.dhan_underlyings)
  AND a.category = 'Outcome of Board Meeting'
  AND a.summary_text ILIKE '%financial results%period ended%'
ORDER BY a.announced_at, a.seq_id
"""


def period_end(summary: str) -> str | None:
    m = re.search(r"period ended\s+([A-Za-z]{3})[a-z]*\s+(\d{1,2}),\s*(\d{4})", summary or "")
    if not m:
        return None
    return datetime.strptime(" ".join(m.groups()), "%b %d %Y").date().isoformat()


def first_filings(df: pd.DataFrame) -> pd.DataFrame:
    """One event per (symbol, quarter): the earliest filing. Later ones are re-files."""
    df = df.assign(period_end=df["summary_text"].map(period_end)).dropna(subset=["period_end"])
    return df.sort_values("announced_at").drop_duplicates(["symbol", "period_end"], keep="first")


def to_bars(g: pd.DataFrame) -> Bars:
    g = g.sort_values("ts")
    return Bars([t.to_pydatetime() for t in g["ts"]], g["open"].to_numpy(), g["close"].to_numpy())


def build_events(root: Path, history: Path, out: Path, tapes: list[Path]) -> None:
    con = duckdb.connect()
    con.execute("SET memory_limit='1GB'; SET threads=2")
    for name, path in (
        ("opt", root / "db/options_history.duckdb"),
        ("hist", history),
        *((f"ann{i}", tape) for i, tape in enumerate(tapes)),
    ):
        con.execute(f"ATTACH '{path.as_posix()}' AS {name} (READ_ONLY)")
    union = " UNION ALL ".join(f"SELECT * FROM ann{i}.announcements" for i in range(len(tapes)))  # nosec B608
    con.execute(f"CREATE TEMP VIEW announcements AS {union}")
    raw = con.execute(EVENT_SQL).df()
    ev = first_filings(raw).reset_index(drop=True)
    con.register("ev", ev)
    # 19800 s = 5:30 h: epoch seconds to naive IST.
    con.execute(
        """CREATE TEMP TABLE m1 AS
        SELECT symbol, make_timestamp((timestamp + 19800) * 1000000) AS ts, open, close FROM hist.market_data
        WHERE interval = '1m'
          AND ((exchange = 'NSE' AND symbol IN (SELECT DISTINCT symbol FROM ev))
               OR (exchange = 'NSE_INDEX' AND symbol = 'NIFTY'))
          AND timestamp BETWEEN (SELECT epoch(min(announced_at) - INTERVAL 70 DAY) FROM ev)
                            AND (SELECT epoch(max(announced_at) + INTERVAL 21 DAY) FROM ev)"""
    )
    daily = con.execute(
        """SELECT symbol, ts::DATE AS d, arg_max(close, ts) AS close FROM m1
        WHERE ts::TIME BETWEEN TIME '09:15' AND TIME '15:29' GROUP BY 1, 2 ORDER BY 1, 2"""
    ).df()
    bars = con.execute(
        """SELECT DISTINCT m1.* FROM m1 JOIN ev ON m1.symbol = ev.symbol
        AND m1.ts BETWEEN ev.announced_at - INTERVAL 6 DAY AND ev.announced_at + INTERVAL 14 DAY
        UNION ALL SELECT * FROM m1 WHERE symbol = 'NIFTY' ORDER BY symbol, ts"""
    ).df()
    con.close()

    closes = {
        s: list(zip(pd.to_datetime(g["d"]).dt.date, g["close"], strict=True))
        for s, g in daily.groupby("symbol")
    }
    by_symbol = {s: to_bars(g) for s, g in bars.groupby("symbol")}
    nifty = by_symbol["NIFTY"]

    rows = []
    for e in ev.itertuples():
        t = e.announced_at.to_pydatetime()
        b = by_symbol.get(e.symbol)
        ref = b.last_close_before(t) if b else None
        nref = nifty.last_close_before(t)
        # A reference older than a long weekend means missing data, not a holiday.
        if not ref or not nref or t - ref[0] > timedelta(days=6):
            rows.append({"seq_id": e.seq_id, "skip_reason": "no_price_before_event"})
            continue
        rows.append(
            {
                "seq_id": e.seq_id,
                "skip_reason": None,
                "ref_ts": ref[0],
                "ref_price": ref[1],
                "runup_stock_pct": runup_pct(closes[e.symbol], ref[1], t),
                "runup_nifty_pct": runup_pct(closes["NIFTY"], nref[1], t),
                # options_history holds stock PUTS only, so an ATM straddle cannot
                # be priced. The cash-equity 4.5% gap rule is used instead.
                "implied_move_pct": None,
            }
        )
    ev = ev.merge(pd.DataFrame(rows), on="seq_id")
    out.mkdir(parents=True, exist_ok=True)
    ev.to_parquet(out / "events.parquet")
    bars.to_parquet(out / "bars.parquet")
    print(
        f"raw filings {len(raw)}, first filing per quarter {len(ev)}, symbols {ev.symbol.nunique()}"
    )
    print(f"skipped (no 1m history) {ev.skip_reason.notna().sum()}")
    print(ev.groupby("period_end").size().to_string())


def sample_order(ev: pd.DataFrame, seed: int = SEED) -> list[str]:
    """Seeded order that takes quarters in turn, so any prefix is balanced."""
    rng = random.Random(seed)  # nosec B311 - reproducible research sample
    queues = []
    for _, g in ev.sort_values("seq_id").groupby("period_end"):
        ids = list(g["seq_id"])
        rng.shuffle(ids)
        queues.append(ids)
    order: list[str] = []
    while any(queues):
        order += [q.pop() for q in queues if q]
    return order


def filing_url(url: str) -> str | None:
    """The filing on NSE's known archive host, or None if it is anything else.

    From mid-2026 the feed names a .in host. The same files are on the .com host,
    so links are mapped there instead of trusting a second domain.
    """
    url = str(url).replace("https://nsearchives.nseindia.in/", ALLOWED_PREFIX, 1)
    return url if url.startswith(ALLOWED_PREFIX) and url.lower().endswith(".pdf") else None


def text_status(text: str) -> str:
    if len(text) < MIN_TEXT_CHARS:
        return "scanned_or_empty"
    if len(TABLE_NUMBER.findall(text[:MAX_TEXT_CHARS])) < MIN_TABLE_NUMBERS:
        return "tables_unreadable"
    return "ok"


def pdf_text(content: bytes) -> str:
    import logging

    import pypdf

    logging.getLogger("pypdf").setLevel(logging.CRITICAL)

    reader = pypdf.PdfReader(io.BytesIO(content))
    parts, size = [], 0
    for page in reader.pages[:MAX_PAGES]:
        parts.append(page.extract_text() or "")
        size += len(parts[-1])
        if size > MAX_TEXT_CHARS:
            break
    return re.sub(r"[ \t]+", " ", "\n".join(parts))


def fetch_filings(out: Path, n: int, workers: int, budget_s: int) -> None:
    import requests

    ev = pd.read_parquet(out / "events.parquet")
    ev = ev[ev["skip_reason"].isna() & ev["runup_stock_pct"].notna()]
    path = out / "filings.jsonl"
    done = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            done[r["seq_id"]] = r["status"]
    info = ev.set_index("seq_id")
    order = sample_order(ev)
    lock, deadline = threading.Lock(), time_mod.monotonic() + budget_s
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
        "Referer": "https://www.nseindia.com/",
    }

    def one(seq_id: str) -> None:
        with lock:
            enough = sum(s == "ok" for s in done.values()) >= n
        if enough or time_mod.monotonic() > deadline:
            return
        url, text, status = filing_url(info.loc[seq_id, "attachment_url"]), "", "ok"
        try:
            if url is None:
                status = "not_a_pdf"
            else:
                r = requests.get(url, headers=headers, timeout=30, allow_redirects=False)
                r.raise_for_status()
                if len(r.content) > MAX_PDF_BYTES:
                    status = "too_large"
                else:
                    text = parsers.submit(pdf_text, r.content).result()
                    status = text_status(text)
        except requests.RequestException as exc:
            # Transient: not recorded, so the next run retries it.
            print(f"retry later {seq_id}: {type(exc).__name__}")
            return
        except Exception as exc:  # a malformed PDF must not stop the batch
            status = f"parse_error:{type(exc).__name__}"
        row = {
            "seq_id": seq_id,
            "status": status,
            "truncated": len(text) > MAX_TEXT_CHARS,
            "text": text[:MAX_TEXT_CHARS] if status == "ok" else "",
        }
        with lock:
            done[seq_id] = status
            with path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        time_mod.sleep(1)

    # Parsing is CPU-bound, so it runs in processes; the threads only download.
    with ProcessPoolExecutor(workers) as parsers, ThreadPoolExecutor(workers) as pool:
        list(pool.map(one, [s for s in order if s not in done]))
    print(pd.Series(done).value_counts().to_string())


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("stage", choices=["events", "filings"])
    p.add_argument(
        "--root", type=Path, default=Path("."), help="checkout that holds outputs/ and db/"
    )
    p.add_argument("--history", type=Path, help="historify DuckDB file not held open by the app")
    p.add_argument("--data", default="outputs/event_driven", help="dataset folder under root")
    p.add_argument("--announcements", type=Path, nargs="+", help="announcement DuckDB files")
    p.add_argument("--sample", type=int, default=150)
    p.add_argument("--workers", type=int, default=2)
    p.add_argument("--budget-s", type=int, default=600)
    a = p.parse_args()
    out = a.root / a.data
    if a.stage == "events":
        tapes = a.announcements or [a.root / "outputs/news_event_study/announcements.duckdb"]
        build_events(a.root, a.history or a.root / "db/historify.duckdb", out, tapes)
    else:
        fetch_filings(out, a.sample, a.workers, a.budget_s)


if __name__ == "__main__":
    main()
