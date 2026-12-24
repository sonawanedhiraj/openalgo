# ruff: noqa: C901, PLR0912, PLR0915
"""R121: levers toward 50% a year on the R120 engine (rules: PREREGISTRATION.md).

uv run python r121.py search | check
"""

from __future__ import annotations

import ast
import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(os.environ.get("R112_DATA", r"C:\workspace\ai-trade-agent\research_db\eq_bhav"))
MAT, SUB = ROOT / "mat", ROOT / "r119"
OLD = "old" in ROOT.name
OUT = Path(__file__).resolve().parent / "out"
OUT.mkdir(exist_ok=True)
STAT = 0.0012
BAD = {"DVL", "SUNDARMFIN", "KWALITY"}
BANDS = {"small": (150, 750), "large": (0, 150), "micro": (750, 1500)}


def prep() -> None:
    SUB.mkdir(exist_ok=True)
    idx = json.load(open(MAT / "index.json"))
    dates, syms = pd.to_datetime(idx["dates"]), np.array(idx["syms"])
    fund = (
        pd.read_parquet(ROOT / "panel.parquet", columns=["symbol", "fund"])
        .groupby("symbol")
        .fund.any()
    )
    fund = fund.reindex(syms).to_numpy(bool) | np.isin(syms, list(BAD))
    g = {
        k: np.load(MAT / f"{k}.npy", mmap_mode="r")
        for k in ("value", "eq", "bebz", "close", "locked")
    }
    month = pd.Series(dates).dt.to_period("M")
    ends = np.where(month.ne(month.shift(-1)).to_numpy())[0]
    mem = {b: np.zeros(g["eq"].shape, bool) for b in BANDS}
    for k, e in enumerate(ends[:-1]):
        lo = max(0, e - 59)
        v = np.asarray(g["value"][lo : e + 1])
        ntr = (~np.isnan(v)).sum(0)
        medv = np.full(v.shape[1], np.nan)
        has = ntr >= 54
        medv[has] = np.nanmedian(v[:, has], axis=0)
        eq = g["eq"][e] & ~fund & has
        rank = np.full(len(syms), 10**6)
        o = np.where(eq)[0][np.argsort(-medv[eq])]
        rank[o] = np.arange(1, len(o) + 1)
        ok = (
            eq
            & ~g["bebz"][lo : e + 1].any(0)
            & (g["close"][e] >= (20 if OLD else 50))
            & (g["locked"][lo : e + 1].sum(0) < 3)
        )
        for b, (a, z) in BANDS.items():
            floor = 1e6 if OLD or b == "micro" else 5e6
            mem[b][e + 1 : ends[k + 1] + 1] = ok & (rank > a) & (rank <= z) & (medv >= floor)
    for b, mm in mem.items():
        cols = np.where(mm.any(0))[0]
        d = {
            k: np.asarray(np.load(MAT / f"{k}.npy", mmap_mode="r")[:, cols])
            for k in (
                "aopen",
                "ahigh",
                "alow",
                "aclose",
                "fclose",
                "ret63",
                "ret126",
                "ath",
                "locked",
            )
        }
        hi = pd.DataFrame(d["ahigh"]).ffill()
        prior = hi.shift(1).rolling(250, min_periods=250).max().to_numpy()
        d["hh"] = d["aclose"] > prior
        d["member"] = mm[:, cols]
        ac = d["fclose"]
        d["last"] = np.array(
            [np.where(~np.isnan(d["aclose"][:, j]))[0][-1] for j in range(len(cols))]
        )
        del ac
        d.pop("ahigh")
        np.savez(SUB / f"{b}.npz", dates=dates.to_numpy(), syms=syms[cols].astype(str), **d)
        print(
            b,
            len(cols),
            "symbols; median members",
            int(np.median(d["member"].sum(1)[1000:])),
            flush=True,
        )


def load(band: str) -> dict:
    z = np.load(SUB / f"{band}.npz")
    d = {k: z[k] for k in z.files}
    d["dates"] = pd.to_datetime(d["dates"])
    d["bench"] = bench(d)
    ma, x, on = pd.Series(d["bench"]).rolling(200).mean().to_numpy(), d["bench"], False
    d["park"] = np.zeros(len(x), bool)
    for t in range(len(x)):
        on = x[t] > ma[t] * (0.98 if on else 1.02)
        d["park"][t] = on
    d["vol"] = (
        pd.DataFrame(d["fclose"])
        .pct_change(fill_method=None)
        .rolling(126)
        .std()
        .to_numpy(np.float32)
    )
    b = pd.Series(d["bench"])
    d["up"] = (b > b.rolling(200).mean()).to_numpy()
    return d


def bench(d: dict, slip: float = 0.0025) -> np.ndarray:
    fc, mem, mon = d["fclose"], d["member"], d["dates"].to_period("M")
    n = len(mon)
    st = [t for t in range(1, n) if mon[t] != mon[t - 1]]
    eq, v, prev = np.ones(n), 1.0, np.zeros(fc.shape[1])
    for k, s in enumerate(st):
        e = st[k + 1] if k + 1 < len(st) else n
        js = np.where(mem[s] & np.isfinite(fc[s - 1]))[0]
        w = np.zeros(fc.shape[1])
        if len(js) == 0:
            eq[s:e] = v
            continue
        w[js] = 1 / len(js)
        rel = fc[s:e][:, js] / fc[s - 1, js]
        eq[s:e] = v * (1 - np.abs(w - prev).sum() * (STAT + slip)) * rel.mean(1)
        v = eq[e - 1]
        prev = np.zeros(fc.shape[1])
        prev[js] = rel[-1] / rel[-1].sum()
    return eq


def run(
    d: dict,
    entry="ath",
    s0=0.10,
    tr=0.15,
    size="pyr",
    filt=False,
    slip=0.0025,
    cash_y=0.05,
    start="2008-01-01",
    end="2026-12-31",
    seed=None,
    cap0=2e6,
    rank="mom",
    oseed=0,
    f=0.025,
    adds=(),
    cut=None,
    be=None,
    lev=1.0,
) -> dict:
    rng = np.random.default_rng(seed) if seed is not None else None
    org = np.random.default_rng(oseed)
    dates = d["dates"]
    t0, t1 = (
        int(dates.searchsorted(pd.Timestamp(start))),
        int(dates.searchsorted(pd.Timestamp(end), "right")),
    )
    ao, al, ac, fc, lock = d["aopen"], d["alow"], d["aclose"], d["fclose"], d["locked"]
    bc, sc = 1 + STAT + slip, 1 - STAT - slip
    sig = d["ath" if entry == "ath" else "hh"] & d["member"] & ~(d["ret63"] > 1.0)
    cash, pos, queue, trades = cap0, {}, [], []
    eq, inv = np.full(t1 - t0, np.nan), np.zeros(t1 - t0)
    equity = cap0
    for t in range(t0, t1):
        gap = (dates[t] - dates[t - 1]).days / 365
        cash *= 1 + (cash_y if cash >= 0 else 0.13) * gap
        room = (lev - 1) * equity  # rupees that may be borrowed
        o, low, c = ao[t], al[t], ac[t]
        for j, p in list(pos.items()):  # opens: exits held over from a locked day, then adds
            if np.isnan(o[j]) or lock[t, j]:
                continue
            if p["out"]:
                sell(pos, trades, d, j, o[j], t, "late", sc)
                cash += trades[-1]["proceeds"]
            elif p["add"]:
                amt = p["add"] * equity
                if cash + room >= amt:
                    cash -= amt
                    p["sh"] += amt / (o[j] * bc)
                    p["cost"] += amt
                    p["n"] += 1
                    p["lv"] += 1
                p["add"] = 0
        for j in queue:
            amt = f * equity
            if j in pos or np.isnan(o[j]) or lock[t, j] or cash + room < amt:
                continue
            cash -= amt
            pos[j] = {
                "px": o[j],
                "sh": amt / (o[j] * bc),
                "cost": amt,
                "hi": o[j],
                "n": 1,
                "add": 0,
                "lv": 0,
                "out": False,
                "t": t,
            }
        for j, p in list(pos.items()):
            if np.isnan(c[j]):
                if t >= d["last"][j]:
                    sell(pos, trades, d, j, fc[t, j], t, "gone", sc)
                    cash += trades[-1]["proceeds"]
                continue
            stop = max(p["px"] * (1 - s0), p["hi"] * (1 - tr))
            if be and p["hi"] >= p["px"] * (1 + be):
                stop = max(stop, p["px"])
            if low[j] <= stop:
                if lock[t, j]:
                    p["out"] = True
                else:
                    sell(pos, trades, d, j, min(stop, o[j]), t, "stop", sc)
                    cash += trades[-1]["proceeds"]
                    continue
            p["hi"] = max(p["hi"], c[j])
            if cut and t - p["t"] == cut[0] and c[j] < p["px"] * (1 + cut[1]):
                p["out"] = True
            if p["lv"] < len(adds) and not p["out"] and c[j] >= p["px"] * (1 + adds[p["lv"]][0]):
                p["add"] = adds[p["lv"]][1] * f
        queue = []
        if not filt or d["up"][t]:
            q = np.where(sig[t])[0]
            if rng is not None and len(q):
                pool = np.where(d["member"][t] & ~np.isnan(c))[0]
                q = rng.choice(pool, min(len(q), len(pool)), replace=False)
            elif len(q):
                mo, vo = (
                    np.nan_to_num(d["ret126"][t, q], nan=-9),
                    np.nan_to_num(d["vol"][t, q], nan=9),
                )
                key = {"mom": -mo, "lowvol": vo, "riskadj": -mo / vo, "rand": org.random(len(q))}[
                    rank
                ]
                q = q[np.argsort(key)]
            queue = [j for j in q if j not in pos]
        mv = sum(p["sh"] * fc[t, j] for j, p in pos.items())
        equity = cash + mv
        eq[t - t0], inv[t - t0] = max(equity, 1), mv / max(equity, 1)
        if equity <= 0:
            eq[t - t0 :] = 1
            break
    for j in list(pos):
        sell(pos, trades, d, j, fc[t1 - 1, j], t1 - 1, "end", sc)
    ix = dates[t0:t1]
    return {"eq": pd.Series(eq, ix), "inv": pd.Series(inv, ix), "tr": pd.DataFrame(trades)}


def sell(pos, trades, d, j, px, t, why, sc) -> None:
    p = pos.pop(j)
    pr = p["sh"] * px * sc
    trades.append(
        {
            "sym": d["syms"][j],
            "d_in": d["dates"][p["t"]],
            "d_out": d["dates"][t],
            "entry": float(p["px"]),
            "exit": float(px),
            "n": p["n"],
            "cost": p["cost"],
            "proceeds": pr,
            "pnl": pr - p["cost"],
            "ret": pr / p["cost"] - 1,
            "days": t - p["t"],
            "why": why,
        }
    )


def st(e: pd.Series, a="2008", z="2026") -> dict:
    e = e[a:z].dropna()
    r = e.pct_change().dropna()
    y = (e.index[-1] - e.index[0]).days / 365.25
    return {
        "cagr": (e.iloc[-1] / e.iloc[0]) ** (1 / y) - 1,
        "sharpe": r.mean() / r.std() * 252**0.5,
        "dd": (e / e.cummax() - 1).min(),
    }


_D: dict = {}


def init(band: str) -> None:
    _D["d"] = load(band)


def one(kw: dict) -> dict:
    d = _D["d"]
    r = run(d, **kw)
    b = pd.Series(d["bench"], d["dates"])
    row = dict(kw)
    if OLD:
        per = {"old": ("1998", "2007"), "o1": ("1998", "2002"), "o2": ("2003", "2007")}
    else:
        per = {"tr": ("2008", "2016"), "va": ("2017", "2020"), "is": ("2008", "2020")}
    if not OLD and kw.get("end", "2026") > "2021":
        per |= {"oos": ("2021", "2026"), "all": ("2008", "2026")}
    for k, (a, z) in per.items():
        s, bb = st(r["eq"], a, z), st(b, a, z)
        row |= {
            f"{k}_cagr": s["cagr"],
            f"{k}_b": bb["cagr"],
            f"{k}_sh": s["sharpe"],
            f"{k}_bsh": bb["sharpe"],
            f"{k}_dd": s["dd"],
            f"{k}_bdd": bb["dd"],
        }
    tr = r["tr"]
    return row | {
        "inv": r["inv"].mean(),
        "n": len(tr),
        "win": (tr.pnl > 0).mean(),
        "hold": tr.days.median(),
    }


V3 = {
    "entry": "hh",
    "s0": 0.10,
    "tr": 0.25,
    "f": 0.025,
    "adds": (),
    "cut": None,
    "be": None,
    "filt": True,
    "rank": "lowvol",
}
A = [(), ((0.1, 0.5), (0.2, 0.5)), ((0.1, 1), (0.2, 1)), ((0.25, 1), (0.5, 1))]
C = [
    "entry",
    "s0",
    "tr",
    "f",
    "adds",
    "cut",
    "be",
    "rank",
    "is_cagr",
    "is_dd",
    "oos_cagr",
    "oos_dd",
    "all_cagr",
    "all_dd",
    "inv",
    "n",
    "win",
]


def search() -> None:
    g = np.random.default_rng(1)
    pick = lambda x: x[int(g.integers(len(x)))]  # noqa: E731
    cfg = [V3] + [
        {
            "entry": pick(["ath", "hh"]),
            "s0": pick([0.04, 0.06, 0.08, 0.10, 0.15]),
            "tr": pick([0.15, 0.2, 0.25, 0.3, 0.4]),
            "f": pick([0.025, 0.05, 0.1, 0.2]),
            "adds": pick(A),
            "cut": pick([None, (10, 0.0), (10, 0.05), (20, 0.0), (20, 0.05)]),
            "be": pick([None, 0.1, 0.2]),
            "filt": True,
            "rank": pick(["lowvol", "mom"]),
        }
        for _ in range(320)
    ]
    with ProcessPoolExecutor(4, initializer=init, initargs=("small",)) as ex:
        r = pd.DataFrame(ex.map(one, cfg, chunksize=8))
    r.drop(columns=["filt"]).to_csv(OUT / "search.csv", index=False)
    pd.set_option("display.width", 260, "display.max_columns", 40)
    print("base v3\n", r[C].iloc[:1].round(3).to_string(index=False))
    print(
        r[r.is_dd >= -0.5]
        .sort_values("is_cagr", ascending=False)[C]
        .head(12)
        .round(3)
        .to_string(index=False)
    )
    for k in ("is_cagr", "oos_cagr", "all_cagr"):
        print(
            k,
            "median",
            round(r[k].median(), 3),
            "best with hindsight",
            round(r[k].max(), 3),
            ">=50%:",
            int((r[k] >= 0.5).sum()),
        )
    for k in ("s0", "tr", "f", "adds", "cut", "be", "entry", "rank"):
        q = (
            r.iloc[1:]
            .assign(**{k: r[k].astype(str)})
            .groupby(k)[["is_cagr", "is_dd", "oos_cagr", "oos_dd", "all_cagr", "all_dd"]]
        )
        print(q.mean().round(3).to_string())


def st_job(kw: dict) -> dict:
    x = run(_D["d"], **kw)
    per = [("1998", "2007")] if OLD else [("2008", "2020"), ("2021", "2026"), ("2008", "2026")]
    return {
        f"{a}-{z[2:]} {k}": v for a, z in per for k, v in st(x["eq"], a, z).items() if k != "sharpe"
    } | {"inv": x["inv"].max()}


def winner(path: Path) -> dict:
    """Read existing search CSVs without unpickling executable data."""
    rows = pd.read_csv(path, float_precision="round_trip")
    best = rows[rows.is_dd >= -0.5].sort_values("is_cagr", ascending=False).iloc[0]
    return {
        "entry": best.entry,
        "rank": best["rank"],
        "filt": True,
        "adds": ast.literal_eval(best["adds"]),
        "cut": None if pd.isna(best.cut) else ast.literal_eval(best.cut),
        "be": None if pd.isna(best.be) else float(best.be),
        **{key: float(best[key]) for key in ("s0", "tr", "f")},
    }


def check() -> None:
    path = ROOT.parent / "eq_bhav" / "r121.json"
    r = json.loads(path.read_text()) if path.exists() else winner(OUT / "search.csv")
    base = {"start": "1998-01-01", "end": "2007-12-31", "slip": 0.005} if OLD else {}
    jobs = {
        f"{n} {lv}x": v | base | {"lev": lv}
        for n, v in (("v3", V3), ("best", r))
        for lv in (1.0, 1.5, 2.0)
    }
    jobs |= {f"rand{i}": r | base | {"rank": "rand", "oseed": i} for i in range(40)}
    with ProcessPoolExecutor(4, initializer=init, initargs=("small",)) as ex:
        q = pd.DataFrame(ex.map(st_job, jobs.values(), chunksize=4), index=list(jobs))
    pd.set_option("display.width", 250)
    print(q.iloc[:6].round(3).to_string())
    print(
        "best version, random buying order (5/50/95%)\n",
        q.iloc[6:].quantile([0.05, 0.5, 0.95]).round(3).to_string(),
    )


if __name__ == "__main__":
    {"prep": prep, "search": search, "check": check}[sys.argv[1]]()
