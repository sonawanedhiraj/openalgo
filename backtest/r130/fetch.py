"""Read-only market data calls via configured Dhan client. Private cache only."""

import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv(".env")
from database.options_history_db import rolling_payload_to_frame, strike_offset_label
from services import dhan_token_service
from services.dhan_options_client import DhanOptionsClient, DhanRequestError
from services.options_history_backfill import download_scrip_master, parse_scrip_master

folder = Path(sys.argv[1])
signals = pd.read_parquet(folder / "signals.parquet")
f = signals[signals.expiry < pd.Timestamp("2026-12-23")].copy()
client = DhanOptionsClient(dhan_token_service.get_access_token(), rate_per_sec=4, daily_cap=3500)
client.check_token()


def download(frame):
    calls = 0
    for r in frame.sort_values("date", ascending=False).dropna(subset=["security_id"]).itertuples():
        day = r.date.date()
        for k in (0, 1, 2, 3, -1, -2, -3):
            dest = folder / f"{r.symbol}_{day}_{k}.parquet"
            if dest.exists():
                continue
            try:
                body = client.fetch_rolling(
                    security_id=str(r.security_id),
                    exchange_segment="NSE_FNO",
                    instrument="OPTSTK",
                    expiry_flag="MONTH",
                    expiry_code=1,
                    strike=strike_offset_label(k),
                    option_type="PE",
                    interval="1",
                    from_date=day,
                    to_date=day,
                )
            except DhanRequestError as e:
                if type(e) is not DhanRequestError:
                    raise
                print("unavailable", day, k, flush=True)
                continue
            z = rolling_payload_to_frame(
                body,
                underlying=r.symbol,
                exchange_segment="NSE_FNO",
                instrument="OPTSTK",
                expiry_flag="MONTH",
                expiry_code=1,
                strike_offset=k,
                option_type="PE",
                interval="1",
            )
            z.rename(columns={"spot": "ref"})[
                [
                    "underlying",
                    "ts",
                    "strike",
                    "open",
                    "high",
                    "low",
                    "close",
                    "volume",
                    "ref",
                    "strike_offset",
                ]
            ].to_parquet(dest)
            calls += 1
            if calls % 50 == 0:
                print("downloaded", calls, flush=True)
    print("completed", calls, flush=True)


download(f)
missing = f[f.security_id.isna()].copy()
if len(missing):
    master = parse_scrip_master(download_scrip_master(), missing.symbol.unique())
    missing["security_id"] = missing.symbol.map({r["symbol"]: r["security_id"] for r in master})
    download(missing)
