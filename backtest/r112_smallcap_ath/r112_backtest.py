# ruff: noqa: E741, C901, PLR0912, PLR0915
"""R112 step 3: small-cap ATH breakout portfolio backtest (rules: PREREGISTRATION.md, issue #823).

uv run python backtest/r112_smallcap_ath/r112_backtest.py prep      # matrices + universe
uv run python backtest/r112_smallcap_ath/r112_backtest.py run       # primary + variants
uv run python backtest/r112_smallcap_ath/r112_backtest.py placebo N # random-entry placebo
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(os.environ.get("R112_DATA", r"C:\workspace\ai-trade-agent\research_db\eq_bhav"))
MAT = ROOT / "mat"
OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)
STAT = 0.0012
CAPITAL = 2_000_000.0
T1, TADD, CAP = 75_000.0, 62_500.0, 200_000.0


# ---------------------------------------------------------------- prep
def prep() -> None:
    p = pd.read_parquet(ROOT / "panel.parquet")
    dates = np.sort(p.date.unique())
    syms = np.sort(p.symbol.unique())
    di = pd.Index(dates).get_indexer(p.date)
    si = pd.Index(syms).get_indexer(p.symbol)
    shape = (len(dates), len(syms))

    def mat(p, di, si, col, dtype=np.float32, fill=np.nan):
        m = np.full(shape, fill, dtype=dtype)
        m[di, si] = p[col].to_numpy().astype(dtype)
        return m

    MAT.mkdir(exist_ok=True)

    def save(k, a):
        np.save(MAT / f"{k}.npy", a)

    for c in ("aopen", "ahigh", "alow", "aclose", "close", "value"):
        save(c, mat(p, di, si, c))
    b = np.zeros(shape, bool)
    b[di, si] = ((p.high == p.low) & (p.qty > 0)).to_numpy()
    save("locked", b)
    b = np.zeros(shape, bool)
    b[di, si] = (p.series == "EQ").to_numpy()
    save("eq", b)
    b = np.zeros(shape, bool)
    b[di, si] = p.series.isin(["BE", "BZ"]).to_numpy()
    save("bebz", b)
    fundv = p.groupby("symbol").fund.any().reindex(syms).fillna(False).to_numpy()
    del p, b, di, si
    ld = lambda k: np.load(MAT / f"{k}.npy")  # noqa: E731
    aclose = ld("aclose")
    traded = ~np.isnan(aclose)
    ac = pd.DataFrame(aclose).ffill().astype(np.float32)
    save("fclose", ac.to_numpy())
    save("ema20", ac.ewm(span=20, adjust=False).mean().to_numpy(np.float32))
    save("sma50", ac.rolling(50, min_periods=50).mean().to_numpy(np.float32))
    save("ret63", (ac / ac.shift(63) - 1).to_numpy(np.float32))
    save("ret126", (ac / ac.shift(126) - 1).to_numpy(np.float32))
    del ac
    hi = np.where(traded, ld("ahigh"), -np.inf).astype(np.float32)
    prior_max = np.maximum.accumulate(hi, axis=0)
    del hi
    prior_max = np.vstack([np.full((1, shape[1]), -np.inf, np.float32), prior_max[:-1]])
    nprior = np.vstack(
        [np.zeros((1, shape[1]), np.int32), np.cumsum(traded, axis=0, dtype=np.int32)[:-1]]
    )
    save("prior_ath", np.where(np.isfinite(prior_max), prior_max, np.nan).astype(np.float32))
    save("ath", traded & (nprior >= 750) & (aclose > prior_max))
    del prior_max, nprior, aclose
    mats = {k: ld(k) for k in ("value", "eq", "bebz", "close", "locked")}

    # month-end universe -> member mask for the following month
    member = np.zeros(shape, bool)
    dser = pd.Series(pd.to_datetime(dates))
    month = dser.dt.to_period("M")
    ends = np.where(month.ne(month.shift(-1)).to_numpy())[0]
    uni_log = []
    for k, e in enumerate(ends[:-1]):
        lo = max(0, e - 59)
        v = mats["value"][lo : e + 1]
        ntr = (~np.isnan(v)).sum(0)
        medv = np.nanmedian(np.where(np.isnan(v), np.nan, v), axis=0)
        eqok = mats["eq"][e] & ~fundv
        rank_base = np.where(eqok & (ntr >= 54), medv, np.nan)
        order = np.argsort(-np.nan_to_num(rank_base, nan=-1))
        rank = np.empty(shape[1], int)
        rank[order] = np.arange(1, shape[1] + 1)
        ok = (
            eqok
            & (ntr >= 54)
            & ~mats["bebz"][lo : e + 1].any(0)
            & (mats["close"][e] >= 50)
            & (rank > 150)
            & (rank <= 750)
            & (medv >= 5e6)
            & (mats["locked"][lo : e + 1].sum(0) < 3)
        )
        nxt = ends[k + 1]
        member[e + 1 : nxt + 1] = ok
        uni_log.append((str(dser[e].date()), int(ok.sum())))
    save("member", member)
    json.dump(
        {"dates": [str(pd.Timestamp(d).date()) for d in dates], "syms": list(syms)},
        open(MAT / "index.json", "w"),
    )
    pd.DataFrame(uni_log, columns=["month_end", "n"]).to_csv(OUT / "universe_size.csv", index=False)
    print("prep done", shape, "universe size median", int(np.median([n for _, n in uni_log])))


class M:
    """Lazy matrix loader (memory-mapped)."""

    def __init__(self):
        idx = json.load(open(MAT / "index.json"))
        self.dates = pd.to_datetime(idx["dates"])
        self.syms = idx["syms"]
        self._c: dict = {}

    def __getattr__(self, k):
        if k.startswith("_") or k in ("dates", "syms"):
            raise AttributeError(k)
        if k not in self._c:
            self._c[k] = np.load(MAT / f"{k}.npy", mmap_mode="r")
        return self._c[k]


# ---------------------------------------------------------------- engine
@dataclass
class Cfg:
    name: str = "E1_P1_X1"
    entry: str = "E1"  # E1 next open | E2 retest
    pyramid: bool = True
    exit: str = "X1"  # X1 trail15 | X2 sma50 | X3 ema20
    pump_filter: bool = True
    gate: str = ""  # "" | S | R
    slip: float = 0.0025
    random_seed: int | None = None  # placebo
    start: str = "2007-01-01"


@dataclass
class Pos:
    j: int
    entry: float
    stop0: float
    shares: float = 0.0
    cost: float = 0.0
    hi_close: float = 0.0
    tranches: int = 0
    d0: int = 0
    adds_pending: int = 0
    log: list = field(default_factory=list)


def ew_index(m: M) -> np.ndarray:
    c = np.asarray(m.fclose)
    r = c[1:] / c[:-1] - 1
    mem = np.asarray(m.member)[1:]
    traded = ~np.isnan(np.asarray(m.aclose))[1:]
    rr = np.where(mem & traded & np.isfinite(r), r, np.nan)
    daily = np.nan_to_num(np.nanmean(rr, axis=1))
    # rebalance turnover cost at month change
    chg = np.zeros(len(daily))
    mm = np.asarray(m.member)
    month = m.dates.to_period("M")
    for t in range(1, len(mm)):
        if month[t] != month[t - 1]:
            a, b = mm[t - 1], mm[t]
            if b.sum():
                chg[t - 1] = ((a ^ b).sum() / max(b.sum(), 1)) * (STAT + 0.0025)
    return np.concatenate([[1.0], np.cumprod(1 + daily - chg)])


def run(cfg: Cfg, m: M, ew: np.ndarray | None = None) -> dict:
    rng = np.random.default_rng(cfg.random_seed) if cfg.random_seed is not None else None
    D = len(m.dates)
    t0 = int(np.searchsorted(m.dates, pd.Timestamp(cfg.start)))
    aopen, ahigh, alow, aclose = m.aopen, m.ahigh, m.alow, m.aclose
    fclose, ema20, sma50, ret63, ret126 = m.fclose, m.ema20, m.sma50, m.ret63, m.ret126
    ath, member, prior_ath = m.ath, m.member, m.prior_ath
    if cfg.gate == "R" and ew is not None:
        ewser = pd.Series(ew)
        gate_ok = (ewser > ewser.rolling(200).mean()).to_numpy()
    cash = CAPITAL
    pos: dict[int, Pos] = {}
    pending_entry: list[int] = []
    watch: dict[int, tuple] = {}  # E2: j -> (level_break, expire_t)
    trades, equity = [], np.full(D, np.nan)
    cash_arr = np.full(D, np.nan)
    buy_c = 1 + STAT + cfg.slip
    sell_c = 1 - STAT - cfg.slip

    def close_pos(j, px, t, why):
        nonlocal cash
        p = pos.pop(j)
        proceeds = p.shares * px * sell_c
        cash += proceeds
        trades.append(
            {
                "sym": m.syms[j],
                "d_in": str(m.dates[p.d0].date()),
                "d_out": str(m.dates[t].date()),
                "entry": p.entry,
                "exit": px,
                "tranches": p.tranches,
                "cost": p.cost,
                "pnl": proceeds - p.cost,
                "ret": proceeds / p.cost - 1,
                "why": why,
                "days": t - p.d0,
            }
        )

    def buy(j, px, amt, t, first):
        nonlocal cash
        if cash < amt:
            return False
        sh = amt / (px * buy_c)
        cash -= amt
        if first:
            pos[j] = Pos(j=j, entry=px, stop0=px * 0.90, d0=t, hi_close=px)
        p = pos[j]
        p.shares += sh
        p.cost += amt
        p.tranches += 1
        return True

    for t in range(t0, D):
        o_row, _h_row, l_row, c_row = aopen[t], ahigh[t], alow[t], aclose[t]
        # 1) opens: queued entries and adds
        for j in pending_entry:
            if j in pos or np.isnan(o_row[j]):
                continue
            buy(j, float(o_row[j]), T1, t, True)
        pending_entry = []
        for j, p in list(pos.items()):
            if p.adds_pending and not np.isnan(o_row[j]):
                for _ in range(p.adds_pending):
                    if p.cost + TADD <= CAP + 1:
                        buy(j, float(o_row[j]), TADD, t, False)
                p.adds_pending = 0
            if getattr(p, "exit_next", False) and not np.isnan(o_row[j]):
                close_pos(j, float(o_row[j]), t, cfg.exit)
        # E2 retest fills (intraday limit)
        if cfg.entry == "E2":
            for j, (lvl, exp) in list(watch.items()):
                if t > exp or j in pos:
                    watch.pop(j, None)
                    continue
                if np.isnan(l_row[j]):
                    continue
                limit = max(lvl, float(ema20[t - 1, j]))
                if l_row[j] <= limit:
                    px = min(limit, float(o_row[j]))
                    if buy(j, px, T1, t, True):
                        watch.pop(j)
        # 2) intraday stops
        for j, p in list(pos.items()):
            if np.isnan(l_row[j]):
                continue
            stop = p.stop0
            if cfg.exit == "X1":
                stop = max(stop, p.hi_close * 0.85)
            if l_row[j] <= stop:
                close_pos(j, min(stop, float(o_row[j])), t, "stop" if stop == p.stop0 else "trail")
        # 3) close: update, adds, close-based exits
        for j, p in list(pos.items()):
            c = c_row[j]
            if np.isnan(c):
                # delisted? no later bar at all -> exit at last close
                if t == D - 1 or np.isnan(aclose[t:, j]).all():
                    close_pos(j, float(fclose[t, j]), t, "delisted")
                continue
            p.hi_close = max(p.hi_close, float(c))
            if cfg.pyramid:
                want = (1 if c >= p.entry * 1.10 else 0) + (1 if c >= p.entry * 1.20 else 0)
                p.adds_pending = max(0, want - (p.tranches - 1))
            if cfg.exit == "X2" and c < sma50[t, j]:
                p.exit_next = True
            if cfg.exit == "X3" and c < ema20[t, j]:
                p.exit_next = True
        # 4) new signals
        mon = m.dates[t].month
        allow = True
        if cfg.gate == "S":
            allow = 3 <= mon <= 6
        if cfg.gate == "R":
            allow = bool(gate_ok[t])
        if allow and t < D - 1:
            sig = ath[t] & member[t]
            if cfg.pump_filter:
                sig = sig & ~(ret63[t] > 1.0)
            idx = np.where(sig)[0]
            if rng is not None:
                pool = np.where(member[t] & ~np.isnan(c_row))[0]
                idx = (
                    rng.choice(pool, size=min(len(idx), len(pool)), replace=False)
                    if len(idx)
                    else idx
                )
            idx = [j for j in idx if j not in pos]
            idx.sort(key=lambda j: -np.nan_to_num(ret126[t, j], nan=-9))
            if cfg.entry == "E1":
                pending_entry = idx
            else:
                for j in idx:
                    if j not in watch:
                        watch[j] = (float(prior_ath[t, j]), t + 30)
                for j, (lvl, _exp) in list(watch.items()):
                    if not np.isnan(c_row[j]) and c_row[j] < lvl * 0.90:
                        watch.pop(j)
        # mark to market
        mv = sum(p.shares * float(fclose[t, j]) for j, p in pos.items())
        equity[t] = cash + mv
        cash_arr[t] = cash
    for j in list(pos):
        close_pos(j, float(fclose[D - 1, j]), D - 1, "end")
    eq = pd.Series(equity[t0:], index=m.dates[t0:])
    exposure = 1 - cash_arr[t0:] / equity[t0:]
    return {
        "cfg": cfg,
        "equity": eq,
        "trades": pd.DataFrame(trades),
        "exposure": pd.Series(exposure, index=m.dates[t0:]),
    }


def stats(eq: pd.Series) -> dict:
    eq = eq.dropna()
    yrs = (eq.index[-1] - eq.index[0]).days / 365.25
    r = eq.pct_change().dropna()
    dd = (eq / eq.cummax() - 1).min()
    return {
        "cagr": (eq.iloc[-1] / eq.iloc[0]) ** (1 / yrs) - 1,
        "sharpe": r.mean() / r.std() * np.sqrt(252) if r.std() > 0 else np.nan,
        "maxdd": dd,
    }


SPLITS = {
    "train": ("2008-01-01", "2016-12-31"),
    "validate": ("2017-01-01", "2020-12-31"),
    "holdout": ("2021-01-01", "2026-12-31"),
    "full": ("2008-01-01", "2026-12-31"),
}


def report(name: str, eq: pd.Series, bench: pd.Series) -> dict:
    row = {"name": name}
    for s, (a, b) in SPLITS.items():
        e, bb = eq[a:b], bench[a:b]
        st, sb = stats(e), stats(bb)
        row[f"{s}_cagr"] = st["cagr"]
        row[f"{s}_xs"] = st["cagr"] - sb["cagr"]
        if s == "full":
            row.update(
                sharpe=st["sharpe"], b_sharpe=sb["sharpe"], maxdd=st["maxdd"], b_maxdd=sb["maxdd"]
            )
    ye = eq.resample("YE").last().pct_change()
    yb = bench.resample("YE").last().pct_change()
    yy = pd.DataFrame({"s": ye, "b": yb}).dropna()
    yy = yy[yy.index >= "2008-01-01"]
    row["years_beat"] = f"{int((yy.s > yy.b).sum())}/{len(yy)}"
    return row


def main() -> None:
    if sys.argv[1] == "prep":
        prep()
        return
    m = M()
    ew = ew_index(m)
    bench = pd.Series(ew, index=m.dates)
    if sys.argv[1] == "run":
        cfgs = [Cfg()]
        cfgs += [
            Cfg(name="E2_P1_X1", entry="E2"),
            Cfg(name="E1_P0_X1", pyramid=False),
            Cfg(name="E1_P1_X2", exit="X2"),
            Cfg(name="E1_P1_X3", exit="X3"),
            Cfg(name="E1_P1_X1_nopump", pump_filter=False),
            Cfg(name="E1_P1_X1_S", gate="S"),
            Cfg(name="E1_P1_X1_R", gate="R"),
            Cfg(name="E1_P1_X1_slip50", slip=0.005),
        ]
        if len(sys.argv) > 2:
            cfgs = [c for c in cfgs if c.name in sys.argv[2].split(",")]
        rows = []
        for c in cfgs:
            res = run(c, m, ew)
            res["equity"].to_csv(OUT / f"equity_{c.name}.csv")
            res["trades"].to_csv(OUT / f"trades_{c.name}.csv", index=False)
            r = report(c.name, res["equity"], bench)
            tr = res["trades"]
            r.update(
                exposure=float(res["exposure"].mean()),
                trades=len(tr),
                win=(tr.pnl > 0).mean(),
                avg_ret=tr.ret.mean(),
                med_days=tr.days.median(),
            )
            rows.append(r)
            print(pd.Series(r).to_string(), flush=True)
        bench.to_csv(OUT / "bench_ew.csv")
        pd.DataFrame(rows).to_csv(OUT / "summary.csv", index=False)
        bstats = {s: stats(bench[a:b]) for s, (a, b) in SPLITS.items()}
        print("BENCH", {s: {k: round(v, 3) for k, v in d.items()} for s, d in bstats.items()})
    elif sys.argv[1] == "placebo":
        n = int(sys.argv[2])
        rows = []
        for s in range(n):
            res = run(Cfg(name=f"placebo{s}", random_seed=s), m, ew)
            r = report(f"placebo{s}", res["equity"], bench)
            rows.append(r)
            if s % 10 == 0:
                print(s, round(r["full_cagr"], 4), flush=True)
                pd.DataFrame(rows).to_csv(OUT / "placebo.csv", index=False)
        pd.DataFrame(rows).to_csv(OUT / "placebo.csv", index=False)


if __name__ == "__main__":
    main()
