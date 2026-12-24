# ruff: noqa: B905, C408, E741
import sys

import httpx
import pandas as pd

from services.dhan_token_service import get_access_token
from utils.config import *  # noqa

tok = get_access_token()
fr = []
# usage: fetch_dhan_index_daily.py <out.csv> <from> <to> NAME=secId ...
for name, sid in (a.split("=") for a in sys.argv[4:]):
    r = httpx.post(
        "https://api.dhan.co/v2/charts/historical",
        json={
            "securityId": sid,
            "exchangeSegment": "IDX_I",
            "instrument": "INDEX",
            "expiryCode": 0,
            "oi": False,
            "fromDate": sys.argv[2],
            "toDate": sys.argv[3],
        },
        headers={"access-token": tok},
        timeout=30,
    )
    j = r.json()
    df = pd.DataFrame({k: j[k] for k in ("open", "high", "low", "close", "timestamp")})
    df["date"] = (
        pd.to_datetime(df.timestamp, unit="s", utc=True).dt.tz_convert("Asia/Kolkata").dt.date
    )
    df["symbol"] = name
    fr.append(df.drop(columns="timestamp"))
    print(name, len(df))
pd.concat(fr).to_csv(sys.argv[1], index=False)
