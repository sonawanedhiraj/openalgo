# ruff: noqa: E741
"""R112 step 2: bhavcopy zips -> one adjusted daily panel (issue #823).

Keeps series EQ/BE/BZ (SME series SM/ST dropped). Back-adjusts splits/bonuses/rights with NSE's own
PREVCLOSE: on an ex-date PREVCLOSE is the adjusted previous close, so factor = PREVCLOSE / prior CLOSE.
A factor more than 2% from 1 is treated as a corporate action. Output: panel.parquet.

  uv run python backtest/r112_smallcap_ath/build_panel.py
"""

from __future__ import annotations

import io
import os
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(os.environ.get("R112_DATA", r"C:\workspace\ai-trade-agent\research_db\eq_bhav"))
RAW = ROOT / "raw"
KEEP = {"EQ", "BE", "BZ"}


def parse(path: Path) -> pd.DataFrame:
    z = zipfile.ZipFile(path)
    df = pd.read_csv(io.BytesIO(z.read(z.namelist()[0])), low_memory=False)
    df.columns = [c.strip() for c in df.columns]
    d = pd.Timestamp(path.stem)
    if "SYMBOL" in df:
        out = pd.DataFrame(
            {
                "symbol": df.SYMBOL.astype(str).str.strip(),
                "series": df.SERIES.astype(str).str.strip(),
                "open": df.OPEN, "high": df.HIGH, "low": df.LOW, "close": df.CLOSE,
                "prevclose": df.PREVCLOSE, "qty": df.TOTTRDQTY, "value": df.TOTTRDVAL,
            }
        )
    else:
        out = pd.DataFrame(
            {
                "symbol": df.TckrSymb.astype(str).str.strip(),
                "series": df.SctySrs.astype(str).str.strip(),
                "open": df.OpnPric, "high": df.HghPric, "low": df.LwPric, "close": df.ClsPric,
                "prevclose": df.PrvsClsgPric, "qty": df.TtlTradgVol, "value": df.TtlTrfVal,
            }
        )
    out = out[out.series.isin(KEEP)]
    out.insert(0, "date", d)
    return out


def adjust(g: pd.DataFrame) -> pd.DataFrame:
    g = g.sort_values("date")
    prev_close = g.close.shift(1)
    f = (g.prevclose / prev_close).to_numpy()
    f = np.where(np.isfinite(f) & (np.abs(f - 1) > 0.02), f, 1.0)
    # price at t is multiplied by the product of all factors AFTER t
    cum = np.cumprod(f[::-1])[::-1]
    after = np.append(cum[1:], 1.0)
    g = g.copy()
    g["adj"] = after
    g["ca"] = f != 1.0
    for c in ("open", "high", "low", "close"):
        g["a" + c] = g[c] * after
    return g


def main() -> None:
    files = sorted(RAW.glob("*.zip"))
    print(len(files), "files", flush=True)
    with ProcessPoolExecutor(4) as ex:
        parts = list(ex.map(parse, files, chunksize=50))
    p = pd.concat(parts, ignore_index=True)
    p = p.drop_duplicates(["date", "symbol"], keep="first")
    for c in ("open", "high", "low", "close", "prevclose", "qty", "value"):
        p[c] = pd.to_numeric(p[c], errors="coerce")
    p = p.dropna(subset=["close"])
    p = p[p.close > 0]
    p = p.groupby("symbol", group_keys=False).apply(adjust)
    p["series"] = p.series.astype("category")
    p.to_parquet(ROOT / "panel.parquet", index=False)
    print(p.shape, p.date.min(), p.date.max(), p.symbol.nunique(), "symbols;",
          int(p.ca.sum()), "corporate-action days", flush=True)


if __name__ == "__main__":
    main()
