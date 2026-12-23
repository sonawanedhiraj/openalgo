"""Fetch only missing rolling coordinates. Run from configured OpenAlgo root."""

import sys
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

load_dotenv(".env")
from database.options_history_db import rolling_payload_to_frame, strike_offset_label
from services import dhan_token_service
from services.dhan_options_client import DhanOptionsClient

root = Path(sys.argv[1])
f = pd.read_parquet(root / "inputs.parquet")
if (root / "matched.parquet").exists():
    paired = pd.read_parquet(root / "matched.parquet")
    f = f[
        f.id.isin(
            paired.loc[
                ~((paired.delay_in < 3) & (paired.delay_out < 3)) | (paired.ex.dt.hour >= 15), "id"
            ]
        )
    ]
if len(sys.argv) > 3:
    f = f[f.sym.isin(sys.argv[3].split(","))]
client = DhanOptionsClient(
    dhan_token_service.get_access_token(),
    rate_per_sec=1 if len(sys.argv) > 3 else 4,
    daily_cap=5000,
)
client.check_token()
print("client ready", flush=True)
counter = 0
for delta in [0, 1, -1, 2, -2, 3, -3]:
    for r in f.dropna(subset=["security_id", "expiry"]).itertuples():
        if r.expiry >= pd.Timestamp("2026-12-23"):
            continue
        date = r.ent.date()
        prefix = f"{r.sym}_{date}_{r.typ}_"
        dest = root / f"{prefix}{delta}.parquet"
        if dest.exists():
            continue
        if delta:
            first = r.ent.ceil("min")
            last = min(r.ex.ceil("min"), r.ent.normalize() + pd.Timedelta(hours=15, minutes=20))
            files = list(root.glob(prefix + "*.parquet"))
            if not files:
                continue
            data = pd.concat([pd.read_parquet(x) for x in files])
            if data.empty:
                continue
            need = False
            for ts in (first, last):
                subset = data[(data.ts >= ts) & (data.ts < ts + pd.Timedelta(minutes=3))]
                if subset.empty or ((subset.strike == r.strike) & (subset.volume >= r.lot)).any():
                    continue
                if (delta > 0 and r.strike > subset.strike.min()) or (
                    delta < 0 and r.strike < subset.strike.max()
                ):
                    need = True
            if not need:
                continue
        body = client.fetch_rolling(
            security_id=str(r.security_id),
            exchange_segment="NSE_FNO",
            instrument="OPTSTK",
            expiry_flag="MONTH",
            expiry_code=1,
            strike=strike_offset_label(delta),
            option_type=r.typ,
            interval="1",
            from_date=date,
            to_date=date,
        )
        frame = rolling_payload_to_frame(
            body,
            underlying=r.sym,
            exchange_segment="NSE_FNO",
            instrument="OPTSTK",
            expiry_flag="MONTH",
            expiry_code=1,
            strike_offset=delta,
            option_type=r.typ,
            interval="1",
        )
        frame.to_parquet(dest)
        counter += 1
        if counter == 1 or counter % 50 == 0:
            print(counter, delta, len(frame), flush=True)
        if counter >= int(sys.argv[2]):
            sys.exit(0)
print("done", counter)
