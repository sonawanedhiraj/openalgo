# ruff: noqa: B905, C408, E741
import sys

import httpx
import pandas as pd

from services.dhan_token_service import get_access_token
from utils.config import *  # noqa

tok = get_access_token()
fr = []
for name, sid in {"NIFTY": "13", "SENSEX": "51"}.items():
    r = httpx.post(
        "https://api.dhan.co/v2/charts/historical",
        json={
            "securityId": sid,
            "exchangeSegment": "IDX_I",
            "instrument": "INDEX",
            "expiryCode": 0,
            "oi": False,
            "fromDate": "2026-01-01",
            "toDate": "2026-12-19",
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
