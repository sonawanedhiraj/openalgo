# ruff: noqa  -- one-off research script, kept as run
"""R104 step 4: coverage, BS vs REAL totals and the 2026 month-by-month table from price_r104.py output.
uv run python analyze_r104.py <out_dir>"""

import sys

import numpy as np
import pandas as pd

OUT = sys.argv[1]
CAPITAL = 500_000
T = pd.read_csv(f"{OUT}/r104_all_signals_eval.csv.gz")
T["fallback"] = T.fallback.fillna("")
tk = T[T.taken].copy()
pr = tk[tk.status == "priced"].copy()
un = tk[tk.status != "priced"].copy()
sess = pd.bdate_range("2026-01-01", "2026-12-18").strftime("%Y-%m-%d").tolist()


def stats(x, col):
    x = x[x[col].notna()]
    daily = x.groupby("date")[col].sum().reindex(sess, fill_value=0.0)
    eq = daily.cumsum()
    dd = (eq - eq.cummax()).min()
    m = x.groupby("month")[col].sum()
    return dict(
        trades=len(x),
        win_pct=(x[col] > 0).mean() * 100,
        net=x[col].sum(),
        mean=x[col].mean(),
        median=x[col].median(),
        maxdd=dd,
        maxdd_pct=dd / CAPITAL * 100,
        ret_pct=x[col].sum() / CAPITAL * 100,
        sharpe=daily.mean() / daily.std() * np.sqrt(252) if daily.std() > 0 else np.nan,
        green_months=f"{(m > 0).sum()}/{len(m)}",
    )


def mdd(v):
    eq = v.cumsum()
    return (eq - eq.cummax()).min()


lines = []
P = lines.append
P(
    f"signals on tradeable days {len(T)}; reached by the live loop {int((T.skip != 'max_trades').sum())}"
)
P(f"skips: {T.skip.replace('', 'taken').value_counts().to_dict()}")
P(f"TAKEN {len(tk)} | priced {len(pr)} ({len(pr) / len(tk) * 100:.1f}%) | unavailable {len(un)}")
P(f"unavailable by reason: {un.status.value_counts().to_dict()}")
fb = pr.fallback.str.get_dummies(sep=";").sum().to_dict() if len(pr) else {}
P(f"priced with fallback labels: {fb}; clean (no fallback) {(pr.fallback == '').sum()}")
P(f"code mix (taken): {tk.code.value_counts().to_dict()}; priced code-2: {(pr.code == 2).sum()}")
P(f"OI source (taken): {tk.oi_src.value_counts().to_dict()}")
P(
    f"entry wait min: mean {pr.in_wait.mean():.2f}, p95 {pr.in_wait.quantile(0.95):.1f}, max {pr.in_wait.max():.0f}"
)
P(
    f"historify vs real spot (f-1)%: {((tk.f_adj - 1) * 100).describe(percentiles=[0.05, 0.5, 0.95]).round(2).to_dict()}"
)

both = pr[pr.bs10.notna()]
res = {
    "REAL, all priced (monthly stop on REAL)": stats(pr, "real10"),
    "BS, same priced trades": stats(both, "bs10"),
    "REAL, same trades as BS row": stats(both, "real10"),
    "BS, all taken (incl. unavailable)": stats(tk[tk.bs10.notna()], "bs10"),
    "REAL @0% slip": stats(pr, "real0"),
    "REAL @0.5% slip": stats(pr, "real5"),
    "REAL @2% slip": stats(pr, "real20"),
    "REAL, clean only (no fallback)": stats(pr[pr.fallback == ""], "real10"),
}
SM = pd.DataFrame(res).T
P("\n" + SM.round(1).to_string())
gap = both.bs10 - both.real10
P(
    f"\nBS - REAL per trade @1%: mean {gap.mean():,.0f} median {gap.median():,.0f} n={len(gap)}; "
    f"sign agreement {(np.sign(both.bs10) == np.sign(both.real10)).mean() * 100:.0f}%"
)
ok = both[both.fallback == ""]
P(
    f"entry BS/real-1 % p25/50/75 {((ok.pe_bs / ok.pe_real - 1) * 100).quantile([0.25, 0.5, 0.75]).round(1).tolist()} | "
    f"exit {((ok.px_bs / ok.px_real - 1) * 100).quantile([0.25, 0.5, 0.75]).round(1).tolist()}"
)
P(
    "\nby exit reason:\n"
    + both.groupby("reason")
    .agg(n=("bs10", "size"), bs_mean=("bs10", "mean"), real_mean=("real10", "mean"))
    .round(0)
    .to_string()
)
P(
    "\nby fallback:\n"
    + pr.groupby("fallback")
    .agg(
        n=("real10", "size"),
        real_net=("real10", "sum"),
        real_mean=("real10", "mean"),
        bs_mean=("bs10", "mean"),
    )
    .round(0)
    .to_string()
)

M = []
for m, g in tk.groupby("month"):
    p = g[g.status == "priced"]
    b = p[p.bs10.notna()]
    M.append(
        dict(
            month=m,
            taken=len(g),
            priced=len(p),
            unavail=len(g) - len(p),
            bs_net=b.bs10.sum(),
            real_net=p.real10.sum(),
            bs_win=(b.bs10 > 0).mean() * 100,
            real_win=(p.real10 > 0).mean() * 100,
            bs_mean=b.bs10.mean(),
            real_mean=p.real10.mean(),
            bs_maxdd=mdd(b.sort_values("bar_end").bs10),
            real_maxdd=mdd(p.sort_values("bar_end").real10),
            unavail_bs=g[g.status != "priced"].bs10.sum(),
        )
    )
MT = pd.DataFrame(M)
tot = dict(
    month="2026",
    taken=MT.taken.sum(),
    priced=MT.priced.sum(),
    unavail=MT.unavail.sum(),
    bs_net=both.bs10.sum(),
    real_net=pr.real10.sum(),
    bs_win=(both.bs10 > 0).mean() * 100,
    real_win=(pr.real10 > 0).mean() * 100,
    bs_mean=both.bs10.mean(),
    real_mean=pr.real10.mean(),
    bs_maxdd=stats(both, "bs10")["maxdd"],
    real_maxdd=stats(pr, "real10")["maxdd"],
    unavail_bs=un.bs10.sum(),
)
MT = pd.concat([MT, pd.DataFrame([tot])])
P(
    "\nmonth by month (Rs, @1% slip; maxdd = within-month trade-order drawdown, 2026 row = daily-equity):\n"
    + MT.round(0).to_string(index=False)
)
P(
    f"\nunavailable trades: BS net {un.bs10.sum():,.0f} on {un.bs10.notna().sum()} with a BS price; "
    f"bound if all were BS-priced: REAL {pr.real10.sum() + un.bs10.fillna(0).sum():,.0f}"
)
txt = "\n".join(lines)
print(txt)
open(f"{OUT}/r104_analysis.txt", "w").write(txt)
MT.to_csv(f"{OUT}/r104_by_month.csv", index=False)
SM.to_csv(f"{OUT}/r104_summary.csv")
un[["date", "symbol", "code", "expiry", "K", "status", "bs10", "reason"]].to_csv(
    f"{OUT}/r104_unavailable.csv", index=False
)
