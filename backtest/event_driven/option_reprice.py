"""Reprice the scored trades as at-the-money monthly stock options (R114 follow-up).

    uv run python backtest/event_driven/option_reprice.py --data <folder> --scores <file> --fetch

For information only: the go/no-go rules use the stock trade. ``--fetch`` reads
1-minute bars from Dhan (read-only, about 7 calls per trade, resumable). Without
it only the bars already saved are used.

The strike is at the money at entry and the contract has at least 2 days left
after the exit. Dhan serves strikes within 3 steps of the money. When the entry
strike has left that band, the exit is estimated: intrinsic value in the money,
the nearest served strike out of the money. Estimates are counted in the output.
"""

from __future__ import annotations

import argparse
import calendar
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from backtest.event_driven import simulate as sim  # noqa: E402

WINDOW = timedelta(minutes=20)
MIN_DAYS_LEFT = 2
BAND = 3
SLIPPAGES = (0.005, 0.01, 0.02)
FIELDS = ("timestamp", "strike", "open", "close", "volume", "spot")
FLAT_PCT = 0.007  # brokerage, % of a typical contract's stock value


def monthly_expiry(year: int, month: int) -> date:
    """Last Tuesday (last Thursday before September 2025). Ignores holidays."""
    weekday = calendar.THURSDAY if (year, month) < (2025, 9) else calendar.TUESDAY
    d = date(year, month, calendar.monthrange(year, month)[1])
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def next_month(d: date) -> tuple[int, int]:
    return d.year + d.month // 12, d.month % 12 + 1


def pick_expiry(entry: date, exit_: date) -> tuple[int, date]:
    """(Dhan expiry code on the entry day, expiry). 1 = near month, 2 = next."""
    near = monthly_expiry(entry.year, entry.month)
    if entry > near:
        near = monthly_expiry(*next_month(near))
    if near >= exit_ + timedelta(days=MIN_DAYS_LEFT):
        return 1, near
    return 2, monthly_expiry(*next_month(near))


def exit_code(entry: date, exit_: date) -> int:
    """The same contract's code on the exit day: 2 becomes 1 once the near month expires."""
    code, _ = pick_expiry(entry, exit_)
    near = monthly_expiry(entry.year, entry.month)
    return 1 if code == 2 and entry <= near < exit_ else code


def ist(epoch: float) -> datetime:
    return datetime.fromtimestamp(epoch + 19800, UTC).replace(tzinfo=None)


def entry_bar(bars: dict | None, at: datetime) -> dict | None:
    """First traded minute within 20 minutes of the entry."""
    for i, t in enumerate((bars or {}).get("timestamp", [])):
        if at <= ist(t) <= at + WINDOW and bars["volume"][i] > 0:
            return {k: bars[k][i] for k in FIELDS}
    return None


def exit_price(bars: dict, typ: str, strike: float, step: float | None, at: datetime):
    """(price, estimated) at the exit, or None when it cannot be valued."""
    exact, spot, far = None, None, None
    for name, b in bars.items():
        if not name.startswith(f"{typ}_exit"):
            continue
        for t, k, close, vol, s in zip(
            b["timestamp"], b["strike"], b["close"], b["volume"], b["spot"], strict=True
        ):
            if not at - WINDOW <= ist(t) <= at:
                continue
            spot = max(spot or (t, s), (t, s))
            if not name.endswith("_0"):
                far = max(far or (t, close), (t, close))
            if k == strike and vol > 0 and (exact is None or t > exact[0]):
                exact = (t, close)
    if exact:
        return exact[1], False
    if not spot or not step:
        return None
    intrinsic = max(0.0, (spot[1] - strike) if typ == "CE" else (strike - spot[1]))
    if intrinsic >= 2 * step:
        return intrinsic, True
    return (far[1], True) if far and intrinsic == 0 else None


def costs(buy, sell, slip: float):
    """Rupees per share: slippage, STT on the sale, exchange fees with GST, stamp duty."""
    return slip * (buy + sell) + 0.0015 * sell + 0.00042 * (buy + sell) + 0.00003 * buy


def reprice(trades: pd.DataFrame, saved: dict[str, dict]) -> pd.DataFrame:
    rows = []
    for r in trades.itertuples():
        rec, row = saved.get(r.seq_id), {"seq_id": r.seq_id, "side": r.side, "prob": r.prob}
        row |= {"status": "ok", "estimated": False}
        for typ in ("CE", "PE"):
            a = entry_bar(rec["bars"].get(f"{typ}_entry"), r.entry_ts) if rec else None
            if not a:
                row["status"] = "no entry price" if rec else "not fetched"
                break
            x = exit_price(rec["bars"], typ, a["strike"], rec.get("step"), r.exit_ts)
            if x is None:
                row["status"] = "no exit price"
                break
            row |= {f"{typ}0": a["open"], f"{typ}1": x[0], "spot": a["spot"]}
            row["estimated"] = row["estimated"] or x[1]
        rows.append(row)
    return pd.DataFrame(rows)


def report(k: pd.DataFrame) -> pd.DataFrame:
    """Net result of buying the model's side and of selling the other, % of stock value."""
    long = k["side"] == 1
    mine0, mine1 = np.where(long, k["CE0"], k["PE0"]), np.where(long, k["CE1"], k["PE1"])
    other0, other1 = np.where(long, k["PE0"], k["CE0"]), np.where(long, k["PE1"], k["CE1"])
    rows = []
    for slip in SLIPPAGES:
        for name, gain in (
            ("buy", mine1 - mine0 - costs(mine0, mine1, slip)),
            ("sell opposite", other0 - other1 - costs(other1, other0, slip)),
        ):
            net = (gain / k["spot"] * 100 - FLAT_PCT).to_numpy()
            rows.append(
                {
                    "trade": name,
                    "slip": slip,
                    "n": len(net),
                    "win_pct": (net > 0).mean() * 100,
                    "net_avg_pct": net.mean(),
                    "profit_factor": sim.profit_factor(net),
                    "worst_pct": net.min(),
                }
            )
    return pd.DataFrame(rows)


def fetch(trades: pd.DataFrame, root: Path, path: Path) -> None:
    import os

    import duckdb
    from dotenv import load_dotenv

    # The saved Dhan login is encrypted with root's .env. Import services from root
    # too: they load the .env beside their own code, which in a worktree is a sample.
    os.chdir(root)
    sys.path.insert(0, str(root))
    load_dotenv(root / ".env")
    from services import dhan_token_service as tokens
    from services.dhan_options_client import (
        DhanOptionsClient,
        DhanRequestError,
        DhanTransientError,
    )

    con = duckdb.connect(str(root / "db/options_history.duckdb"), read_only=True)
    ids = dict(con.execute("SELECT symbol, security_id FROM dhan_underlyings").fetchall())
    con.close()
    provider = tokens.get_access_token if tokens.is_configured() else None
    client = DhanOptionsClient(tokens.get_access_token(), token_provider=provider)
    client.check_token()
    done, lock = set(load_saved(path)), threading.Lock()

    def get(symbol: str, code: int, offset: int, typ: str, day: date) -> dict:
        body = client.fetch_rolling(
            security_id=ids[symbol],
            exchange_segment="NSE_FNO",
            instrument="OPTSTK",
            expiry_flag="MONTH",
            expiry_code=code,
            strike=f"ATM{offset:+d}" if offset else "ATM",
            option_type=typ,
            interval="1",
            from_date=day,
            to_date=day,
        )
        side = body["data"].get(typ.lower()) or {}
        return {k: side.get(k) or [] for k in FIELDS}

    def one(r) -> None:
        if r.seq_id in done or r.symbol not in ids:
            return
        en, ex = r.entry_ts.to_pydatetime(), r.exit_ts.to_pydatetime()
        code, expiry = pick_expiry(en.date(), ex.date())
        code_x = exit_code(en.date(), ex.date())
        rec: dict = {"seq_id": r.seq_id, "expiry": str(expiry), "bars": {}}
        try:
            for typ in ("CE", "PE"):
                rec["bars"][f"{typ}_entry"] = get(r.symbol, code, 0, typ, en.date())
                atm = rec["bars"][f"{typ}_exit_0"] = get(r.symbol, code_x, 0, typ, ex.date())
                a = entry_bar(rec["bars"][f"{typ}_entry"], en)
                last = [
                    k for t, k in zip(atm["timestamp"], atm["strike"], strict=True) if ist(t) <= ex
                ]
                if not a or not last:
                    continue
                if "step" not in rec:
                    up = get(r.symbol, code_x, 1, typ, ex.date())
                    at = dict(zip(atm["timestamp"], atm["strike"], strict=True))
                    gaps = [
                        abs(k - at[t])
                        for t, k in zip(up["timestamp"], up["strike"], strict=True)
                        if t in at and k != at[t]
                    ]
                    if not gaps:
                        continue
                    rec["step"] = float(pd.Series(gaps).mode()[0])
                off = max(-BAND, min(BAND, round((a["strike"] - last[-1]) / rec["step"])))
                if off:
                    rec["bars"][f"{typ}_exit_{off}"] = get(r.symbol, code_x, off, typ, ex.date())
        except (DhanRequestError, DhanTransientError) as exc:
            print(f"retry later {r.symbol}: {type(exc).__name__}")
            return
        with lock, path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")

    with ThreadPoolExecutor(4) as pool:
        list(pool.map(one, list(trades.itertuples())))
    print(f"Dhan calls: {client.calls_made}")


def load_saved(path: Path) -> dict[str, dict]:
    if not path.exists():
        return {}
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]
    return {r["seq_id"]: r for r in rows}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path("."))
    p.add_argument("--data", default="outputs/event_driven", help="dataset folder under root")
    p.add_argument("--scores", type=Path, required=True)
    p.add_argument("--fetch", action="store_true", help="download missing bars from Dhan")
    a = p.parse_args()
    root = a.root.resolve()
    out, path = root / a.data, root / a.data / "option_bars.jsonl"
    trades = sim.make_trades(pd.read_parquet(out / "priced.parquet"), sim.load_scores(a.scores))
    if a.fetch:
        fetch(trades, root, path)
    k = reprice(trades, load_saved(path))
    print(k["status"].value_counts().to_string())
    k = k[k["status"] == "ok"]
    pd.set_option("display.width", 200)
    for label, g in (("all", k), ("confidence 65%+", k[k["prob"] >= 0.65])):
        if len(g):
            print(f"\n{label}, {int(g['estimated'].sum())} estimated exits")
            print(report(g).round(3).to_string(index=False))


if __name__ == "__main__":
    main()
