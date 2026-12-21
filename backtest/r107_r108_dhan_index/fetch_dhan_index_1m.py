# ruff: noqa: B905, C408, E741
"""Fetch NIFTY 50 and SENSEX index 1m OHLC from Dhan /v2/charts/intraday (read-only on the live DB: token only)."""

import json
import sys
import time
from datetime import date, datetime, timedelta, timezone

import httpx
import pandas as pd

from services.dhan_token_service import get_access_token
from utils.config import *  # noqa  load .env

tok = get_access_token()
out = sys.argv[1]
idx = {"NIFTY": "13", "SENSEX": "51"}
frames = []
with httpx.Client(timeout=30) as h:
    for name, sid in idx.items():
        d = date(2026, 10, 1)
        while d <= date(2026, 12, 19):
            e = min(d + timedelta(days=29), date(2026, 12, 19))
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
                break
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
