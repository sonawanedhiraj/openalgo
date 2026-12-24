# ruff: noqa: B905, C408, E741, F403
"""Fetch index 1m OHLC from Dhan /v2/charts/intraday in 30-day windows.

Run from the main repo with PYTHONPATH=. :
    uv run python <this> <out.parquet> <from YYYY-MM-DD> <to YYYY-MM-DD> NAME=securityId ...
Token via services.dhan_token_service (one Dhan client at a time).
"""

import sys
import time
from datetime import date, timedelta

import httpx
import pandas as pd

from services.dhan_token_service import get_access_token
from utils.config import *  # noqa: F403  load .env

out, d0, d1 = sys.argv[1], date.fromisoformat(sys.argv[2]), date.fromisoformat(sys.argv[3])
idx = dict(a.split("=") for a in sys.argv[4:])
tok = get_access_token()
frames = []
with httpx.Client(timeout=30) as h:
    for name, sid in idx.items():
        d = d0
        while d <= d1:
            e = min(d + timedelta(days=29), d1)
            body = {
                "securityId": sid,
                "exchangeSegment": "IDX_I",
                "instrument": "INDEX",
                "interval": "1",
                "oi": False,
                "fromDate": f"{d} 09:15:00",
                "toDate": f"{e} 15:40:00",
            }
            r = h.post(
                "https://api.dhan.co/v2/charts/intraday",
                json=body,
                headers={"access-token": tok, "Content-Type": "application/json"},
            )
            if r.status_code != 200:
                print(name, d, r.status_code, r.text[:200])
                sys.exit(1)
            j = r.json()
            df = pd.DataFrame({k: j[k] for k in ("open", "high", "low", "close", "timestamp")})
            df["ts"] = (
                pd.to_datetime(df.timestamp, unit="s", utc=True)
                .dt.tz_convert("Asia/Kolkata")
                .dt.tz_localize(None)
            )
            df["symbol"] = name
            frames.append(df.drop(columns="timestamp"))
            print(name, d, e, len(df))
            d = e + timedelta(days=1)
            time.sleep(0.5)
pd.concat(frames).to_parquet(out)
