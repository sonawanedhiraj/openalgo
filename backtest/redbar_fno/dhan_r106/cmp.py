# ruff: noqa  -- one-off research script, kept as run
from common import *

O = load(2026)
F = pd.read_csv("out2/r104_all_signals_eval.csv.gz", low_memory=False)
F["date"] = F.date.astype(str)
A = pd.read_csv("../r105/out_ALL/r104_all_signals_eval.csv.gz", low_memory=False)
for n, d in (
    ("R104", O),
    ("R105 ALL", A[A.taken & (A.status == "priced")]),
    ("R106 fixed", F[F.taken & (F.status == "priced")]),
):
    v = d.real10
    print(
        n,
        len(d),
        "net1%",
        round(v.sum()),
        "0%",
        round(d.real0.sum()),
        "0.5%",
        round(d.real5.sum()),
        "2%",
        round(d.real20.sum()),
        "win",
        round((v > 0).mean() * 100, 1),
        "ex3",
        round(v.sum() - v.nlargest(3).sum()),
    )
f = F[F.taken]
print("unpriced", f[f.status != "priced"].status.value_counts().to_dict())
k = ["date", "symbol"]
m = O.merge(f, on=k, how="outer", suffixes=("_o", ""), indicator=True)
print(m._merge.value_counts().to_dict())
print(
    "dropped",
    round(m[m._merge == "left_only"].real10_o.sum()),
    "added",
    round(m[m._merge == "right_only"].real10.sum()),
    "same-trade change",
    round((m.real10 - m.real10_o)[m._merge == "both"].sum()),
)
# beyond-band time exits: three estimates
z = F[F.taken & F.fallback.fillna("").str.contains("beyond") & (F.reason == "time")].copy()
z["intr"] = (z.K - z.spot_out).clip(lower=0)
ins = pd.to_datetime(z.in_ts)
z["bsv"] = [
    max(
        r.intr,
        bsput(
            r.spot_out,
            r.K,
            yrs(r.expiry, pd.Timestamp(r.date + " 15:14")),
            ivput(r.pe_real, r.spot_in, r.K, yrs(r.expiry, t)) or 0.3,
        ),
    )
    for r, t in zip(z.itertuples(), ins)
]
z["bmax"] = np.maximum(z.intr, z.bhav_close)
print(
    z[["date", "symbol", "lot", "K", "spot_in", "spot_out", "pe_real", "intr", "bsv", "bhav_close"]]
    .round(2)
    .to_string()
)
for c in ("bsv", "bmax"):
    print(c, "adds over intrinsic Rs", round(((z[c] - z.intr) * z.lot).sum()))
print(F[F.taken & (F.status == "priced")].groupby("month").real10.sum().round().to_dict())
