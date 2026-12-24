# ruff: noqa: B905, C408, E741
"""Shared helpers for R107/R108: Dhan index-option 1m bars + Zerodha option charges.

Fill rules (memory: dhan-options-history-vs-kite): price only on traded minutes
(volume > 0), use 1m CLOSES, the absolute strike is the contract key (the
rolling ATM offset is re-picked every minute).
"""

from __future__ import annotations

import os
from pathlib import Path

import duckdb
import pandas as pd

HERE = Path(__file__).resolve().parent
MAIN_REPO = Path(os.environ.get("OPENALGO_MAIN", r"C:\workspace\ai-trade-agent\openalgo"))
OPT_DB = Path(
    os.environ.get("OPTIONS_HISTORY_DATABASE_PATH", MAIN_REPO / "db" / "options_history.duckdb")
)
OUT = HERE / "out"

LOT = {"NIFTY": 65, "SENSEX": 20}  # 2026 lot sizes
STEP = {"NIFTY": 50, "SENSEX": 100}
EXCH = {"NIFTY": "NFO", "SENSEX": "BFO"}


def load_options(
    underlying: str, start: str, end: str, time_from: str | None = None
) -> pd.DataFrame:
    """Nearest-weekly (expiry_code 1) bars for one underlying, read-only."""
    con = duckdb.connect(str(OPT_DB), read_only=True)
    tf = f"and strftime(ts, '%H:%M') >= '{time_from}'" if time_from else ""
    df = con.sql(
        f"""select ts, option_type, strike, strike_offset, close, high, low, volume, oi, spot
            from options_ohlcv
            where underlying = '{underlying}' and expiry_code = 1 and interval = '1'
              and ts >= '{start}' and ts < '{end}' {tf}"""
    ).df()
    con.close()
    return df


def option_leg_charges(
    buy_value: float, sell_value: float, exchange: str = "NFO", orders: int = 2
) -> float:
    """Same model as services.cas_straddle_service.option_leg_charges (Zerodha 2026-09)."""
    brokerage = 20.0 * max(1, int(orders))
    txn_rate = 0.000325 if exchange == "BFO" else 0.0003553
    exch_txn = txn_rate * (buy_value + sell_value)
    stt = 0.0015 * sell_value
    sebi = 0.000001 * (buy_value + sell_value)
    stamp = 0.00003 * buy_value
    gst = 0.18 * (brokerage + exch_txn + sebi)
    return brokerage + exch_txn + stt + sebi + stamp + gst


def slip_buy(p: float, s: float) -> float:
    return p + max(p * s, 0.05) if s > 0 else p


def slip_sell(p: float, s: float) -> float:
    return max(0.0, p - max(p * s, 0.05)) if s > 0 else p


def official_daily(u: str) -> pd.DataFrame:
    """Official daily H/L/C for an index (Dhan daily bars; see fetch_dhan_index_daily.py)."""
    d = pd.read_csv(HERE / "dhan_index_daily.csv")
    d = d[d.symbol == u]
    return pd.DataFrame(
        {"H": d.high.values, "L": d.low.values, "C": d.close.values},
        index=pd.to_datetime(d.date).dt.date.values,
    )
