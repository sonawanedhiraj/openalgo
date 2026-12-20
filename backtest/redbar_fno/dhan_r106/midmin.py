# ruff: noqa  -- one-off research script, kept as run
import sys

sys.stdout.reconfigure(encoding="utf8")
from common import *
import pickle  # nosec B403 - our own local files

pd.set_option("display.width", 260)
L = pd.read_pickle("live.pkl")  # nosec B301 - our own local files
for k in ("signal_at", "entry_at", "exit_at"):
    L[k] = pd.to_datetime(L[k]) + pd.Timedelta("5h30min")
F = pd.read_csv("out2/r104_all_signals_eval.csv.gz", low_memory=False)
F["date"] = F.date.astype(str)
c = duckdb.connect("../r104_options.duckdb", read_only=True)
R = []
for r in L.itertuples():
    x = (
        c.execute(
            "select distinct on (ts) ts,open,high,low,close,volume from options_ohlcv where underlying=? and option_type='PE' and interval='1' and expiry_flag='MONTH' and expiry_code=1 and strike=? and ts>=? and ts<? order by ts,volume desc",
            [
                r.symbol,
                r.strike,
                pd.Timestamp(r.trade_date),
                pd.Timestamp(r.trade_date) + pd.Timedelta("1D"),
            ],
        )
        .df()
        .set_index("ts")
    )
    t = x[x.volume > 0]
    a = t[t.index >= r.entry_at.floor("min")].head(1)
    b = t[t.index >= r.exit_at.floor("min")].head(1)
    f = F[(F.date == r.trade_date) & (F.symbol == r.symbol)]
    f = f.iloc[0] if len(f) else None
    q = r.quantity
    d = dict(
        date=r.trade_date[5:],
        sym=r.symbol,
        K=r.strike,
        q=q,
        reason=r.exit_reason,
        live_gross=r.gross_pnl,
        ent_t=str(r.entry_at)[11:19],
        quote=r.entry_quote,
        fill=r.entry_price,
        x_quote=r.exit_quote,
        x_fill=r.exit_price,
    )
    if len(a):
        d.update(
            a_t=str(a.index[0])[11:16],
            aO=a.open.iloc[0],
            aH=a.high.iloc[0],
            aL=a.low.iloc[0],
            aC=a.close.iloc[0],
        )
    if len(b):
        d.update(
            b_t=str(b.index[0])[11:16],
            bO=b.open.iloc[0],
            bH=b.high.iloc[0],
            bL=b.low.iloc[0],
            bC=b.close.iloc[0],
        )
    if f is not None:
        d.update(
            bt_K=f.K,
            bt_pe=f.pe_real,
            bt_px=f.px_real,
            bt_why=f.reason,
            bt_out=str(f.out_ts)[11:16],
            taken=f.taken,
        )
    R.append(d)
D = pd.DataFrame(R)
print(D.to_string())
D["en_tim"] = (D.aC - D.quote) * D.q
D["en_spr"] = (D.quote - D.fill) * D.q
D["ex_tim"] = (D.x_quote - D.bC) * D.q
D["ex_spr"] = (D.x_fill - D.x_quote) * D.q
D["bt_same_exit"] = (D.bC - D.aC) * D.q
ok = D.bt_K == D.K
D["bt_gross"] = np.where(ok, (D.bt_px - D.bt_pe) * D.q, np.nan)
D["rule"] = D.bt_same_exit - D.bt_gross
D["inrange"] = (D.fill <= D.aH * 1.0001) & (D.fill >= D.aL * 0.9999)
print(
    D[
        [
            "date",
            "sym",
            "reason",
            "live_gross",
            "bt_gross",
            "rule",
            "bt_same_exit",
            "en_tim",
            "en_spr",
            "ex_tim",
            "ex_spr",
            "inrange",
        ]
    ]
    .round(0)
    .to_string()
)
k = ["live_gross", "bt_gross", "rule", "bt_same_exit", "en_tim", "en_spr", "ex_tim", "ex_spr"]
print(D.groupby("date")[k].sum().round().to_string())
print(
    "check", (D.bt_same_exit + D.en_tim + D.en_spr + D.ex_tim + D.ex_spr - D.live_gross).abs().max()
)
for n, v in (
    ("quote vs open", D.quote / D.aO - 1),
    ("quote vs close", D.quote / D.aC - 1),
    ("fill vs close", D.fill / D.aC - 1),
    ("fill vs open", D.fill / D.aO - 1),
    ("fill vs quote", D.fill / D.quote - 1),
    ("minute range", (D.aH - D.aL) / D.aC),
):
    print(
        n,
        "% median",
        round(v.median() * 100, 2),
        "mean",
        round(v.mean() * 100, 2),
        "mean abs",
        round(v.abs().mean() * 100, 2),
    )
print("== full book, entry/exit point inside the minute")
P = pickle.load(open("paths_f.pkl", "rb"))  # nosec B301 - our own local files
for w in (2425, 2026):
    T = _load(w) if 0 else load(w)
    rows = []
    for i, r in T.iterrows():
        s = P[(w, i)][1]
        e = s.loc[r.in_ts] if r.in_ts in s.index else None
        traded = r.out_ts in s.index and not r.fallback and s.loc[r.out_ts].volume > 0
        z = (
            s.loc[r.out_ts]
            if traded
            else dict(open=r.px_real, high=r.px_real, low=r.px_real, close=r.px_real)
        )
        if e is None:
            e = dict(open=r.pe_real, high=r.pe_real, low=r.pe_real, close=r.pe_real)
        rows.append(
            (
                r.date,
                r.lot,
                e["open"],
                e["high"],
                e["low"],
                e["close"],
                z["open"],
                z["close"],
                r.pe_real,
                r.px_real,
                r.reason,
                r.in_wait if "in_wait" in T else np.nan,
            )
        )
    B = pd.DataFrame(rows, columns="d lot o h l c xo xc pe px why wait".split())
    print(
        w,
        len(B),
        "stored pe==close",
        np.isclose(B.pe, B.c).mean().round(3),
        "| close/open-1 % median",
        ((B.c / B.o - 1) * 100).median().round(2),
        "mean",
        ((B.c / B.o - 1) * 100).mean().round(2),
        "sd",
        ((B.c / B.o - 1) * 100).std().round(2),
        "| range% median",
        ((B.h - B.l) / B.c * 100).median().round(2),
    )
    m22 = B.o + (B.c - B.o) * 22 / 60
    xe = np.where(B.why == "time", B.xo, B.xc)
    for n, a, b in (
        ("entry close (backtest)", B.c, B.px),
        ("entry open", B.o, B.px),
        ("entry ~22s interp", m22, B.px),
        ("entry mid of range", (B.h + B.l) / 2, B.px),
        ("entry HIGH worst", B.h, B.px),
        ("entry LOW best", B.l, B.px),
        ("~22s entry + 15:14 exit at open", m22, xe),
    ):
        print(
            "  ",
            n.ljust(34),
            *[
                f"{sl * 100:.1f}%: {sum(net(p, q, l, d, sl) for p, q, l, d in zip(a, b, B.lot, B.d)):>10.0f}"
                for sl in (0, 0.005, 0.01)
            ],
        )
    rng = np.random.default_rng(1)
    sims = []
    for _ in range(300):
        a = B.l + (B.h - B.l) * rng.random(len(B))
        sims.append(sum(net(p, q, l, d, 0.01) for p, q, l, d in zip(a, B.px, B.lot, B.d)))
    print(
        "   random point in entry minute range, 300 runs @1%: 5/50/95 pct",
        np.percentile(sims, [5, 50, 95]).round(),
    )
