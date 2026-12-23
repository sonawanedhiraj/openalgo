"""Quarterly-results filings from NSE's public corporate-announcements feed (#841).

``parse_results`` keeps only board-outcome filings that carry financial results
and name the quarter, the same selection the R113-R118 research used.
"""

from __future__ import annotations

import re
from datetime import date, datetime

import requests

URL = "https://www.nseindia.com/api/corporate-announcements"
REFERER = "https://www.nseindia.com/companies-listing/corporate-filings-announcements"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json",
    "Referer": REFERER,
}
FILE_HOSTS = ("https://nsearchives.nseindia.com/", "https://nsearchives.nseindia.in/")
_RESULTS = re.compile(r"financial results.*period ended", re.IGNORECASE | re.DOTALL)
_PERIOD = re.compile(r"period ended\s+([A-Za-z]{3})[a-z]*\s+(\d{1,2}),\s*(\d{4})")


def fetch_announcements(start: date, end: date) -> list[dict]:
    """NSE's raw rows for ``start``..``end``. Raises when NSE does not answer properly."""
    with requests.Session() as s:
        s.headers.update(HEADERS)
        s.get(REFERER, timeout=20)  # NSE sets the cookies its API checks for
        r = s.get(
            URL,
            params={
                "index": "equities",
                "from_date": start.strftime("%d-%m-%Y"),
                "to_date": end.strftime("%d-%m-%Y"),
            },
            timeout=40,
        )
        r.raise_for_status()
        rows = r.json()
    if not isinstance(rows, list):
        raise ValueError(f"unexpected NSE answer: {type(rows).__name__}")
    return rows


def _period_end(text: str) -> str | None:
    m = _PERIOD.search(text)
    try:
        return datetime.strptime(" ".join(m.groups()), "%b %d %Y").date().isoformat() if m else None
    except ValueError:
        return None


def parse_results(rows: list[dict]) -> list[dict]:
    """``{seq_id, symbol, period_end, announced_at, url}`` per results filing."""
    out = []
    for r in rows:
        text = r.get("attchmntText") or ""
        if r.get("desc") != "Outcome of Board Meeting" or not _RESULTS.search(text):
            continue
        period = _period_end(text)
        try:
            at = datetime.strptime(r.get("sort_date") or "", "%Y-%m-%d %H:%M:%S")
        except ValueError:
            continue
        if not (period and r.get("seq_id") and r.get("symbol")):
            continue
        url = str(r.get("attchmntFile") or "")
        out.append(
            {
                "seq_id": str(r["seq_id"]),
                "symbol": r["symbol"],
                "period_end": period,
                "announced_at": at,
                "url": url if url.startswith(FILE_HOSTS) else None,
            }
        )
    return out
