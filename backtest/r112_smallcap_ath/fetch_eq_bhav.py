"""R112 step 1: NSE daily CASH-market bhavcopies, 2004-01-01 -> today (issue #823).

Legacy cm<DD><MON><YYYY>bhav.csv.zip before 2024-07-08, UDiFF BhavCopy_NSE_CM_0_0_0_<YYYYMMDD>_F_0000
after (each falls back to the other). Raw zips are kept in RAW (resumable); a 404 day (holiday) is
logged to missing.txt and skipped on resume. Weekends are
fetched too (NSE held Saturday sessions). Public NSE archive, browser UA, 2 workers.

  uv run python backtest/r112_smallcap_ath/fetch_eq_bhav.py [start] [end]
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

ROOT = Path(os.environ.get("R112_DATA", r"C:\workspace\ai-trade-agent\research_db\eq_bhav"))
RAW = ROOT / "raw"
RAW.mkdir(parents=True, exist_ok=True)
MISSING = ROOT / "missing.txt"
H = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/120 Safari/537.36",
    "Accept": "*/*",
    "Referer": "https://www.nseindia.com/",
}
MON = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
UDIFF_FROM = dt.date(2024, 7, 8)
lock = threading.Lock()


def urls(d: dt.date) -> list[str]:
    m = MON[d.month - 1]
    leg = (
        f"https://nsearchives.nseindia.com/content/historical/EQUITIES/{d.year}/{m}/"
        f"cm{d:%d}{m}{d.year}bhav.csv.zip"
    )
    udf = f"https://nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_{d:%Y%m%d}_F_0000.csv.zip"
    return [leg, udf] if d < UDIFF_FROM else [udf, leg]


def fetch(client: httpx.Client, d: dt.date) -> str:
    out = RAW / f"{d:%Y%m%d}.zip"
    if out.exists():
        return "have"
    for attempt in range(3):
        try:
            for u in urls(d):
                r = client.get(u, timeout=30)
                if r.status_code == 200 and r.content[:2] == b"PK":
                    out.write_bytes(r.content)
                    return "ok"
            with lock, MISSING.open("a") as f:
                f.write(f"{d:%Y%m%d}\n")
            return "missing"
        except httpx.HTTPError:
            time.sleep(3 * (attempt + 1))
        finally:
            time.sleep(0.35)
    return "error"


def main() -> None:
    start = dt.date.fromisoformat(sys.argv[1]) if len(sys.argv) > 1 else dt.date(2004, 1, 1)
    end = dt.date.fromisoformat(sys.argv[2]) if len(sys.argv) > 2 else dt.date.today()
    skip = set(MISSING.read_text().split()) if MISSING.exists() else set()
    # weekends included: NSE held Saturday sessions (e.g. 2004-04-17); a 404 is logged as missing
    days = [start + dt.timedelta(i) for i in range((end - start).days + 1)]
    days = [d for d in days if f"{d:%Y%m%d}" not in skip and not (RAW / f"{d:%Y%m%d}.zip").exists()]
    print(f"{len(days)} days to fetch", flush=True)
    counts: dict[str, int] = {}
    t0 = time.time()
    with httpx.Client(headers=H, http2=False) as client, ThreadPoolExecutor(2) as ex:
        for i, res in enumerate(ex.map(lambda d: fetch(client, d), days), 1):
            counts[res] = counts.get(res, 0) + 1
            if i % 200 == 0:
                print(f"{i}/{len(days)} {counts} {time.time() - t0:.0f}s", flush=True)
    print("done", counts, flush=True)


if __name__ == "__main__":
    main()
