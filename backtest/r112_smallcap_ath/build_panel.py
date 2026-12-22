# ruff: noqa: E741
"""R112 step 2: bhavcopy zips -> one adjusted daily panel (issue #823).

Keeps series EQ/BE/BZ (SME series SM/ST dropped). Back-adjusts splits/bonuses/consolidations/demergers from
NSE's corporate-actions feed (corp_actions.py; bhavcopy PREVCLOSE is NOT adjusted). Output: panel.parquet.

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
from corp_actions import load as load_ca
from corp_actions import nearest_standard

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
                "isin": df.ISIN if "ISIN" in df else "",
            }
        )
    else:
        out = pd.DataFrame(
            {
                "symbol": df.TckrSymb.astype(str).str.strip(),
                "series": df.SctySrs.astype(str).str.strip(),
                "open": df.OpnPric, "high": df.HghPric, "low": df.LwPric, "close": df.ClsPric,
                "prevclose": df.PrvsClsgPric, "qty": df.TtlTradgVol, "value": df.TtlTrfVal,
                "isin": df.ISIN,
            }
        )
    out = out[out.series.isin(KEEP)]
    out.insert(0, "date", d)
    return out


def adjust(g: pd.DataFrame) -> pd.DataFrame:
    """g carries 'mult' (corporate-action multiplier on the ex-date row, else 1)."""
    g = g.sort_values("date")
    f = g["mult"].to_numpy()
    # price at t is multiplied by the product of all multipliers AFTER t
    cum = np.cumprod(f[::-1])[::-1]
    after = np.append(cum[1:], 1.0)
    g = g.copy()
    g["adj"] = after
    g["ca"] = f != 1.0
    for c in ("open", "high", "low", "close"):
        g["a" + c] = g[c] * after
    return g


def attach_ca(p: pd.DataFrame) -> pd.DataFrame:
    """Map each corporate action to the symbol's first session on/after its ex-date."""
    ca = load_ca(ROOT / "ca" / "corp_actions.json")
    p = p.sort_values(["symbol", "date"]).reset_index(drop=True)
    p["pclose"] = p.groupby("symbol").close.shift(1)
    first = p[["symbol", "date"]].reset_index().rename(columns={"index": "row"})
    ca["exdate"] = ca.exdate.astype("datetime64[ns]")
    ca = ca.sort_values("exdate")
    first["date"] = first.date.astype("datetime64[ns]")
    first = first.sort_values("date")
    m = pd.merge_asof(ca, first, left_on="exdate", right_on="date", by="symbol", direction="forward",
                      tolerance=pd.Timedelta(days=10))
    m = m.dropna(subset=["row"])
    m["row"] = m.row.astype(int)
    gap = (p.open / p.pclose).to_numpy()
    m["gap"] = gap[m.row]
    m["cgap"] = (p.close / p.pclose).to_numpy()[m.row]
    # empirical (demerger etc.): the open/prev-close ratio when it is a real drop
    m.loc[m.empirical, "mult"] = np.where(m.loc[m.empirical, "gap"] < 0.9, m.loc[m.empirical, "gap"], 1.0)
    per_row = m.groupby("row").mult.prod()
    p["mult"] = 1.0
    p.loc[per_row.index, "mult"] = per_row.values
    m["check"] = np.log(m.cgap / m.mult).abs()
    m.to_csv(ROOT / "ca" / "ca_applied.csv", index=False)
    bad = m[(m["mult"] != 1) & (m.check > 0.25)]
    print(f"{len(m)} actions mapped, {int((m['mult'] != 1).sum())} with a multiplier; "
          f"{len(bad)} disagree with the close/prev-close move by >25% (see ca_applied.csv)", flush=True)
    # fallback: an open gap at a standard bonus/split ratio that the feed does not list
    og = p.open / p.pclose
    cand = (p.mult == 1) & (og < 0.69) & (p.pclose >= 5)
    inferred = og[cand].map(nearest_standard).dropna()
    p.loc[inferred.index, "mult"] = inferred.values
    p["inferred_ca"] = False
    p.loc[inferred.index, "inferred_ca"] = True
    print(f"{len(inferred)} corporate actions inferred from a standard-ratio open gap", flush=True)
    p.loc[inferred.index, ["date", "symbol", "pclose", "open", "close"]].assign(mult=inferred.values).to_csv(
        ROOT / "ca" / "inferred.csv", index=False)
    unexplained = p[(p.mult == 1) & ((p.close / p.pclose) < 0.55) & (p.pclose >= 5)]
    unexplained[["date", "symbol", "series", "pclose", "open", "close", "qty"]].to_csv(
        ROOT / "ca" / "unexplained_drops.csv", index=False)
    print(f"{len(unexplained)} unexplained one-day drops >45% (kept raw; see unexplained_drops.csv)", flush=True)
    return p.drop(columns=["pclose"])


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
    p = p[(p[["open", "high", "low", "close"]] > 0).all(axis=1)]  # 1996-2003 files carry no-trade rows with open 0
    p = attach_ca(p)
    p = p.groupby("symbol", group_keys=False)[p.columns.tolist()].apply(adjust)
    # funds/ETFs trade in series EQ: ISIN INF... (from ~2011) or a fund-like symbol
    fund_isin = p.groupby("symbol").isin.agg(lambda x: x.astype(str).str.startswith("INF").any())
    pat = r"(BEES|ETF|IETF|GOLD|LIQUID|NIFTY|SENSEX|NIF|BANKBEES|JUNIOR|CPSE|BHARAT22|MON100|MAFANG)"
    fund_sym = pd.Series(p.symbol.unique()).pipe(lambda x: x[x.str.contains(pat)])
    funds = set(fund_isin[fund_isin].index) | set(fund_sym)
    p["fund"] = p.symbol.isin(funds)
    print(len(funds), "fund/ETF symbols flagged", flush=True)
    p = p.drop(columns=["isin"])
    p["series"] = p.series.astype("category")
    p.to_parquet(ROOT / "panel.parquet", index=False)
    print(p.shape, p.date.min(), p.date.max(), p.symbol.nunique(), "symbols;",
          int(p.ca.sum()), "corporate-action days", flush=True)


if __name__ == "__main__":
    main()
