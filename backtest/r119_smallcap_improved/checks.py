"""R119 checks on the one chosen version. uv run python checks.py"""

from concurrent.futures import ProcessPoolExecutor

import pandas as pd
import r119 as r

WIN = {"entry": "ath", "s0": 0.10, "tr": 0.30, "size": "flat5", "filt": False}
C = [
    "is_cagr",
    "is_b",
    "oos_cagr",
    "oos_b",
    "oos_sh",
    "oos_bsh",
    "oos_dd",
    "oos_bdd",
    "all_cagr",
    "all_b",
    "all_sh",
    "all_bsh",
    "all_dd",
    "all_bdd",
    "inv",
    "n",
    "win",
    "hold",
]


def main() -> None:
    pd.set_option("display.width", 260)
    jobs = {
        "chosen": WIN,
        "cash 0%": WIN | {"cash_y": 0.0},
        "slip 0.5%": WIN | {"slip": 0.005},
        "R112 exits, % size": WIN | {"tr": 0.15},
        "R112 exits+pyramid": WIN | {"tr": 0.15, "size": "pyr"},
        "with filter": WIN | {"filt": True},
        "start 2008-07": WIN | {"start": "2008-07-01"},
    }
    grid = pd.read_csv(r.OUT / "search.csv")[["entry", "s0", "tr", "size", "filt"]].to_dict(
        "records"
    )
    with ProcessPoolExecutor(4, initializer=r.init, initargs=("small",)) as ex:
        a = list(ex.map(r.one, jobs.values()))
        g = pd.DataFrame(ex.map(r.one, grid, chunksize=6))
        p = pd.DataFrame(ex.map(r.one, [WIN | {"seed": s} for s in range(200)], chunksize=10))
    df = pd.DataFrame(a, index=list(jobs))
    for b in ("large", "micro"):
        r.init(b)
        df.loc[b] = pd.Series(r.one(WIN))
    print(df[C].astype(float).round(3).T.to_string())
    df.to_csv(r.OUT / "checks.csv")
    g.to_csv(r.OUT / "grid_all.csv", index=False)
    p.to_csv(r.OUT / "placebo.csv", index=False)
    print(
        "grid: beat bench 2021-26:",
        int((g.oos_cagr > g.oos_b).sum()),
        "of",
        len(g),
        "median",
        round(g.oos_cagr.median(), 3),
        "higher sharpe",
        int((g.oos_sh > g.oos_bsh).sum()),
    )
    for k in ("is_cagr", "oos_cagr", "all_cagr", "all_sh", "all_dd"):
        v = df.loc["chosen", k]
        print(
            k,
            "chosen",
            round(v, 3),
            "placebo med/p95",
            p[k].median().round(3),
            p[k].quantile(0.95).round(3),
            "beats",
            (p[k] < v).mean(),
        )
    r.init("small")
    d = r._D["d"]
    x = r.run(d, **WIN)
    y = pd.DataFrame(
        {
            "strat": x["eq"].resample("YE").last().pct_change(),
            "bench": pd.Series(d["bench"], d["dates"]).resample("YE").last().pct_change(),
        }
    )["2008":]
    y.loc["2008-12-31", "strat"] = x["eq"][:"2008-12-31"].iloc[-1] / 2e6 - 1
    print((y * 100).round(1).T.to_string())
    t = x["tr"]
    t.to_csv(r.OUT / "trades.csv", index=False)
    print(
        t.sort_values("pnl", ascending=False)
        .head(12)
        .drop(columns=["cost", "proceeds"])
        .to_string(index=False)
    )
    print("final", round(x["eq"].iloc[-1]), "top10 share", t.pnl.nlargest(10).sum() / t.pnl.sum())
    print(t.groupby("why").agg(n=("ret", "size"), ret=("ret", "mean")))


if __name__ == "__main__":
    main()
