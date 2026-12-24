"""R119 version 2 checks. uv run python checks2.py main | placebo"""

import sys
from concurrent.futures import ProcessPoolExecutor

import pandas as pd
import r119 as r

W = {"entry": "ath", "s0": 0.10, "tr": 0.30, "size": "flat33", "filt": True, "rank": "lowvol"}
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


def after_tax(t: pd.DataFrame) -> pd.Series:
    """Rs tax per financial year: 20% short term, 12.5% long term, losses netted within the year."""
    t = t.assign(
        fy=(t.d_out - pd.DateOffset(months=3)).dt.year, lt=(t.d_out - t.d_in).dt.days > 365
    )
    q = t.pivot_table(index="fy", columns="lt", values="pnl", aggfunc="sum").fillna(0)
    return q[False].clip(lower=0) * 0.20 + (q[True] + q[False].clip(upper=0)).clip(lower=0) * 0.125


def main() -> None:
    pd.set_option("display.width", 260)
    if sys.argv[1] == "placebo":
        with ProcessPoolExecutor(4, initializer=r.init, initargs=("small",)) as ex:
            p = pd.DataFrame(ex.map(r.one, [W | {"seed": s} for s in range(200)], chunksize=10))
        p.to_csv(r.OUT / "placebo2.csv", index=False)
        r.init("small")
        v = r.one(W)
        for k in ("is_cagr", "oos_cagr", "all_cagr", "all_sh", "all_dd"):
            print(
                k,
                "chosen",
                round(v[k], 3),
                "median",
                round(p[k].median(), 3),
                "p95",
                round(p[k].quantile(0.95), 3),
                "beats",
                (p[k] < v[k]).mean(),
            )
        return
    jobs = {
        "chosen": W,
        "cash 0%": W | {"cash_y": 0.0},
        "slip 0.5%": W | {"slip": 0.005},
        "no filter": W | {"filt": False},
    }
    sib = [
        W | {"rank": k, "size": z, "filt": f}
        for k in ("mom", "lowvol", "riskadj")
        for z in ("flat5", "flat33", "flat25")
        for f in (True, False)
    ]
    luck = [W | {"rank": "rand", "oseed": o} for o in range(40)]
    with ProcessPoolExecutor(4, initializer=r.init, initargs=("small",)) as ex:
        a = list(ex.map(r.one, jobs.values()))
        s = pd.DataFrame(ex.map(r.one, sib))
        lk = pd.DataFrame(ex.map(r.one, luck, chunksize=5))
    df = pd.DataFrame(a, index=list(jobs))
    for b in ("large", "micro"):
        r.init(b)
        df.loc[b] = pd.Series(r.one(W))
    print(df[C].astype(float).round(3).T.to_string())
    print(
        "siblings 2021-26\n",
        s[["rank", "size", "filt", "oos_cagr", "oos_sh", "all_cagr", "all_sh", "all_dd"]]
        .round(3)
        .to_string(),
    )
    print(
        "random buying order, 40 seeds, 2021-26 CAGR quantiles",
        lk.oos_cagr.quantile([0.05, 0.5, 0.95]).round(3).tolist(),
        "full",
        lk.all_cagr.quantile([0.05, 0.5, 0.95]).round(3).tolist(),
        "share beating bench oos",
        (lk.oos_cagr > lk.oos_b).mean(),
    )
    r.init("small")
    d = r._D["d"]
    x = r.run(d, **W)
    y = pd.DataFrame(
        {
            "s": x["eq"].resample("YE").last().pct_change(),
            "b": pd.Series(d["bench"], d["dates"]).resample("YE").last().pct_change(),
        }
    )["2008":]
    y.iloc[0, 0] = x["eq"][:"2008-12-31"].iloc[-1] / 2e6 - 1
    y.index = y.index.year
    print((y * 100).round(1).T.to_string(), "\nyears beat", (y.s > y.b).sum())
    t = x["tr"]
    t.to_csv(r.OUT / "trades2.csv", index=False)
    x["eq"].to_csv(r.OUT / "equity2.csv")
    tax = after_tax(t)
    ye = x["eq"].groupby((x["eq"].index - pd.DateOffset(months=3)).year).last()
    f = 1.0
    for fy, v in ye.items():
        f *= 1 - tax.get(fy, 0) / v
    print(
        "after-tax CAGR",
        round((x["eq"].iloc[-1] * f / 2e6) ** (1 / 19) - 1, 4),
        "final",
        round(x["eq"].iloc[-1]),
    )
    print(
        "top10 share",
        round(t.pnl.nlargest(10).sum() / t.pnl.sum(), 2),
        "median winner/loser",
        t.ret[t.pnl > 0].median(),
        t.ret[t.pnl < 0].median(),
    )
    print(
        t.sort_values("ret", ascending=False)
        .head(12)[["sym", "d_in", "d_out", "entry", "exit", "ret", "days"]]
        .to_string(index=False)
    )


if __name__ == "__main__":
    main()
