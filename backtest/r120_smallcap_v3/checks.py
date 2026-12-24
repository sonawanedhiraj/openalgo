"""R120 checks. R112_DATA=<...eq_bhav_old> uv run python checks.py old | placebo ; default data: checks.py recent"""

import sys
from concurrent.futures import ProcessPoolExecutor

import pandas as pd
import r120 as r

V2 = {"entry": "ath", "s0": 0.10, "tr": 0.30, "size": "flat33", "filt": True, "rank": "lowvol"}
V3 = {"entry": "hh", "s0": 0.10, "tr": 0.25, "size": "flat25", "filt": True, "rank": "lowvol"}
OLDP = {"start": "1998-01-01", "end": "2007-12-31"}
PER = (
    [("1998", "2007"), ("1998", "2002"), ("2003", "2007")]
    if r.OLD
    else [("2008", "2026"), ("2008", "2020"), ("2021", "2026")]
)


def f(s: dict) -> str:
    return f"{s['cagr']:7.1%} sh {s['sharpe']:5.2f} dd {s['dd']:6.1%}"


def plc(kw: dict) -> dict:
    x = r.run(r._D["d"], **kw)["eq"]
    return r.st(x, "1998", "2007")


def main() -> None:
    pd.set_option("display.width", 250)
    ex_kw = OLDP if r.OLD else {}
    if sys.argv[1] == "placebo":
        for nm, v in (("v2", V2), ("v3", V3)):
            base = v | OLDP | {"slip": 0.005}
            with ProcessPoolExecutor(4, initializer=r.init, initargs=("small",)) as ex:
                p = pd.DataFrame(
                    ex.map(plc, [base] + [base | {"seed": s} for s in range(200)], chunksize=10)
                )
            c, q = p.iloc[0], p.iloc[1:]
            q.to_csv(r.OUT / f"placebo_{nm}.csv", index=False)
            for k in ("cagr", "sharpe", "dd"):
                print(
                    nm,
                    k,
                    round(c[k], 3),
                    "median",
                    round(q[k].median(), 3),
                    "p95",
                    round(q[k].quantile(0.95), 3),
                    "beats",
                    (q[k] < c[k]).mean(),
                )
        return
    r.init("small")
    d = r._D["d"]
    print(
        "members by year",
        pd.Series(d["member"].sum(1), d["dates"]).groupby(d["dates"].year).median().to_dict(),
    )
    slips = (0.005, 0.0025) if r.OLD else (0.0025,)
    for sl in slips:
        b = pd.Series(r.bench(d, sl), d["dates"])
        print(f"--- cost {0.12 + sl * 100:.2f}% per side")
        yr = {"bench": b.resample("YE").last().pct_change()}
        print("bench      ", [f(r.st(b, *q)) for q in PER])
        for nm, v in {
            "v2": V2,
            "v3": V3,
            "v3 parked": V3 | {"park": True},
            "v2 cash 0%": V2 | {"cash_y": 0.0},
            "v3 cash 0%": V3 | {"cash_y": 0.0},
            "v2 no filter": V2 | {"filt": False},
        }.items():
            x = r.run(d, **(v | ex_kw | {"slip": sl}))
            print(
                f"{nm:12s}",
                [f(r.st(x["eq"], *q)) for q in PER],
                "inv",
                round(x["inv"].mean(), 2),
                "n",
                len(x["tr"]),
            )
            if nm in ("v2", "v3"):
                y = x["eq"].resample("YE").last().pct_change()
                y.iloc[0] = x["eq"].resample("YE").last().iloc[0] / 2e6 - 1
                yr[nm] = y
                x["tr"].to_csv(
                    r.OUT / f"trades_{nm}_{'old' if r.OLD else 'recent'}_{sl}.csv", index=False
                )
        y = pd.DataFrame(yr).dropna()
        y.index = y.index.year
        print((y * 100).round(1).T.to_string())


if __name__ == "__main__":
    main()
