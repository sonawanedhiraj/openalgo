# ruff: noqa  -- one-off research script, kept as run
"""R103 step 2: price the R101 Red Bar ITM-put book on REAL Dhan 1m option bars (issue #800).

Book = exit_variants_priced.csv, variant be_1R_eod, NIFTY-oversold days skipped (1,227 candidates); the Rs50k
monthly stop is applied afterwards, once on the BS P&L (= R101's own 1,138-trade book) and once on the REAL P&L.
Same stock-level signal, contract (ITM1 put, nearest monthly expiry >= D+4), lot and exit time as R101.

Fill rules (docs/research/data/2026-12-18_dhan_vs_kite_option_bars.md):
  * CLOSES only. Entry = close of the first TRADED minute starting >= t_in + 1 min (the signal is known at the
    end of the t_in minute). Exit = close of the first TRADED minute starting >= t_out (stock exit minute).
  * Never fill on traded=false. Entry waits at most ENTRY_WAIT minutes, else the trade is UNFILLABLE (a fill
    30 min late is a different trade). Exit takes the next traded minute up to 15:29, else UNPRICEABLE.
  * No bar at all for the strike at the entry minute = the strike was outside Dhan's ATM+-3 band (or no Dhan id)
    -> UNPRICEABLE, never Rs0.
Costs = R101's exact formula (slippage s per leg on the premium + brokerage/STT/exchange/GST/stamp).

    uv run python backtest/redbar_fno/dhan_r103/price_r103.py <exit_variants_priced.csv> <out_dir> <range_check_trades.csv>
"""

import sys
from datetime import timedelta

import numpy as np
import pandas as pd
from dotenv import load_dotenv

load_dotenv()
from database import options_history_db as ohdb

ENTRY_WAIT = 5  # minutes
CAPITAL = 500_000  # notional base for CAGR only (book is 1 lot/trade; monthly stop is Rs50k)


def costs(pe, px, lot, d, s):
    stt = np.where(pd.Series(d).values < "2024-10-01", 0.000625, 0.001)
    buy, sell = pe * (1 + s), px * (1 - s)
    fees = buy * 0.0005 + sell * 0.0005 + sell * stt + buy * 0.00003 + 0.18 * (buy + sell) * 0.0005
    return (sell - buy - fees) * lot - 40 * 1.18


def code_for(X):
    exps = sorted(pd.to_datetime(X.expiry.unique()).date)
    d = pd.to_datetime(X.date).dt.date
    near = [min(e for e in exps if e >= x) for x in d]
    return [1 if pd.Timestamp(e).date() == n else 2 for e, n in zip(X.expiry, near)]


def first_traded(s, t0, t1):
    w = s[(s.ts >= t0) & (s.ts <= t1)]
    w = w[w.traded]
    return (None, None) if w.empty else (w.close.iloc[0], w.ts.iloc[0])


def day_bars(r):
    day = pd.Timestamp(r.date)
    with ohdb.get_connection() as c:
        d = c.execute(
            """SELECT ts, strike_offset, strike, close, volume, spot FROM options_ohlcv
               WHERE underlying=? AND expiry_flag='MONTH' AND expiry_code=? AND option_type='PE'
                 AND interval='1' AND ts >= ? AND ts < ?""",
            [
                r.symbol,
                int(r.code),
                day + timedelta(hours=9, minutes=15),
                day + timedelta(hours=15, minutes=31),
            ],
        ).df()
    d["ts"] = pd.to_datetime(d.ts)
    return d


def price(r, repick):
    """repick=False: R101's own strike. repick=True: Dhan's ATM+1 put at the entry minute (real spot)."""
    t_in, t_out = pd.Timestamp(r.t_in), pd.Timestamp(r.t_out)
    day = pd.Timestamp(r.date)
    t0 = t_in + timedelta(minutes=1)
    out = dict(
        status="ok",
        K=np.nan,
        pe_real=np.nan,
        px_real=np.nan,
        in_ts=None,
        out_ts=None,
        in_wait=np.nan,
        out_wait=np.nan,
        spot_in=np.nan,
        spot_out=np.nan,
        exit_est=False,
    )
    D = day_bars(r)
    if D.empty:
        out["status"] = "no_bars"
        return out
    sp = D.groupby("ts").spot.median()
    w = sp[(sp.index >= t0) & (sp.index <= t0 + timedelta(minutes=ENTRY_WAIT))]
    out["spot_in"] = w.iloc[0] if len(w) else np.nan
    if repick:
        a = D[
            (D.strike_offset == 1) & (D.ts >= t0) & (D.ts <= t0 + timedelta(minutes=ENTRY_WAIT))
        ].sort_values("ts")
        if a.empty:
            out["status"] = "out_of_band_entry"
            return out
        K = float(a.strike.iloc[0])
    else:
        K = float(r.strike)
    out["K"] = K
    s = D[D.strike == K].sort_values(
        ["ts", "strike_offset"], key=lambda c: c.abs() if c.name == "strike_offset" else c
    )
    s = s.drop_duplicates("ts").assign(traded=lambda x: x.volume.fillna(0) > 0)
    if not ((s.ts >= t0) & (s.ts <= t0 + timedelta(minutes=ENTRY_WAIT))).any():
        out["status"] = "out_of_band_entry"
        return out
    pe, ti = first_traded(s, t0, t0 + timedelta(minutes=ENTRY_WAIT))
    if pe is None:
        out["status"] = "unfillable_entry"
        return out
    out.update(pe_real=pe, in_ts=ti, in_wait=(ti - t0).total_seconds() / 60)
    px, to = first_traded(
        s, max(t_out, ti + timedelta(minutes=1)), day + timedelta(hours=15, minutes=29)
    )
    so = sp[sp.index >= t_out]
    out["spot_out"] = so.iloc[0] if len(so) else np.nan
    if px is None:
        if len(s[s.ts >= t_out]) == 0:
            # strike left the ATM+-3 band (a big move into the money): lower bound = intrinsic on the REAL spot
            # real spot at entry x the stock's own move (Dhan's spot field has rare bad prints, e.g. RECLTD 1151)
            spot_out = out["spot_in"] * r.exit / r.entry
            out.update(
                status="exit_intrinsic", px_real=max(K - spot_out, 0.0), exit_est=True, out_ts=t_out
            )
        else:
            out["status"] = "no_trade_after_exit"
        return out
    out.update(px_real=px, out_ts=to, out_wait=(to - t_out).total_seconds() / 60)
    return out


def mstop(x, col, lim=50000):
    keep = []
    for _, y in x.sort_values("t_in").groupby(x.date.str[:7]):
        cum = 0.0
        for r in y.itertuples():
            keep.append(r.Index)
            cum += getattr(r, col)
            if cum <= -lim:
                break
    return x.loc[keep]


def stats(x, col, all_days):
    daily = x.groupby("date")[col].sum().reindex(all_days, fill_value=0.0)
    eq = daily.cumsum()
    dd = (eq - eq.cummax()).min()
    yrs = len(all_days) / 252
    cagr = ((CAPITAL + daily.sum()) / CAPITAL) ** (1 / yrs) - 1
    sh = daily.mean() / daily.std() * np.sqrt(252) if daily.std() > 0 else np.nan
    m = x.groupby(x.date.str[:7])[col].sum()
    return dict(
        trades=len(x),
        win=(x[col] > 0).mean() * 100,
        net=x[col].sum(),
        mean=x[col].mean(),
        median=x[col].median(),
        maxdd=dd,
        cagr=cagr * 100,
        sharpe=sh,
        green_months=f"{(m > 0).sum()}/{len(m)}",
    )


def run(X, repick, tag):
    rows = [price(r, repick) for r in X.itertuples()]
    P = pd.concat([X.reset_index(drop=True), pd.DataFrame(rows)], axis=1)
    P.index = X.index
    for sl, t in ((0.005, "5"), (0.01, "10"), (0.02, "20")):
        P[f"real{t}"] = costs(P.pe_real.values, P.px_real.values, P.lot.values, P.date, sl)
        P[f"bs{t}"] = costs(P.pe.values, P.px.values, P.lot.values, P.date, sl)
    P["real0"] = (P.px_real - P.pe_real) * P.lot
    P["in_err_pct"] = (P.pe / P.pe_real - 1) * 100  # + = BS dearer than real
    P["out_err_pct"] = (P.px / P.px_real - 1) * 100
    P["spot_dev_pct"] = (P.entry / P.spot_in - 1) * 100  # historify (back-adjusted) vs real spot
    P["variant"] = tag
    # out-of-band 15:20 time exits: the contract's own NSE bhavcopy close is a better proxy than intrinsic
    # (same contract only, i.e. K == R101 strike; target exits stay at intrinsic = a lower bound)
    if BHAV is not None:
        P = P.merge(BHAV, on=["symbol", "date", "strike"], how="left")
        P.index = X.index
        use = (
            (P.status == "exit_intrinsic")
            & (P.reason == "time")
            & (P.K == P.strike)
            & P.bhav_close.notna()
        )
        P["px_proxy"] = np.where(use, np.maximum(P.bhav_close, P.px_real), P.px_real)
        P["real10p"] = costs(P.pe_real.values, P.px_proxy.values, P.lot.values, P.date, 0.01)
    return P


def report(P, sess, out):
    tag = P.variant.iloc[0]
    print(f"\n===== {tag} =====")
    print("status (all 1,227 candidates):", P.status.value_counts().to_dict())
    A = mstop(P, "bs10")  # R101's own 1,138-trade book
    print("status (R101 book):", A.status.value_counts().to_dict())
    strict = A[A.status == "ok"]
    wide = A[A.status.isin(["ok", "exit_intrinsic"])]
    res = {
        "R101 book, all (BS)": stats(A, "bs10", sess),
        "priced strict (BS)": stats(strict, "bs10", sess),
        "priced strict (REAL)": stats(strict, "real10", sess),
        "priced + intrinsic exits (BS)": stats(wide, "bs10", sess),
        "priced + intrinsic exits (REAL)": stats(wide, "real10", sess),
        "priced + intrinsic/bhav-close exits (REAL)": stats(wide, "real10p", sess),
        "monthly stop on REAL (REAL)": stats(
            mstop(P[P.status.isin(["ok", "exit_intrinsic"])], "real10"), "real10", sess
        ),
    }
    S = pd.DataFrame(res).T
    S.insert(0, "variant", tag)
    print(S.drop(columns="variant").round(1).to_string())
    gap = wide.bs10 - wide.real10
    print(
        f"BS - REAL per trade @1% (priced+intrinsic): mean {gap.mean():.0f} median {gap.median():.0f} n={len(gap)}; "
        f"strict mean {(strict.bs10 - strict.real10).mean():.0f}"
    )
    print(f"sign agreement {(np.sign(wide.real10) == np.sign(wide.bs10)).mean() * 100:.0f}%")
    print(
        "entry BS/real-1 % p25/50/75",
        strict.in_err_pct.quantile([0.25, 0.5, 0.75]).round(1).tolist(),
        "| exit",
        strict.out_err_pct.quantile([0.25, 0.5, 0.75]).round(1).tolist(),
    )
    for col in ("real0", "real5", "real10", "real20"):
        print(f"  {col}: net {wide[col].sum():,.0f} mean {wide[col].mean():,.0f}")
    yr = wide.groupby(wide.date.str[:4]).agg(
        n=("bs10", "size"),
        bs=("bs10", "sum"),
        real=("real10", "sum"),
        bs_win=("bs10", lambda v: (v > 0).mean() * 100),
        real_win=("real10", lambda v: (v > 0).mean() * 100),
    )
    print(yr.round(0).to_string())
    rs = wide.groupby("reason").agg(
        n=("bs10", "size"), bs_mean=("bs10", "mean"), real_mean=("real10", "mean")
    )
    print(rs.round(0).to_string())
    bad = A[~A.status.isin(["ok", "exit_intrinsic"])]
    print(
        f"UNPRICED in R101 book: {len(bad)} trades, BS net {bad.bs10.sum():,.0f} (mean {bad.bs10.mean():,.0f}); "
        f"mix {bad.status.value_counts().to_dict()}; reasons {bad.reason.value_counts().to_dict()}"
    )
    prem = strict.pe_real * strict.lot
    print(
        f"noise: median premium Rs{prem.median():,.0f}; per-fill median 0.26% / p95 2.5% (#798) -> per trade "
        f"~Rs{(prem * 0.0026 * 1.41).median():.0f} typical, ~Rs{(prem * 0.025 * 1.41).median():.0f} p95; "
        f"aggregate 1-sd ~Rs{np.sqrt(((prem * 0.025 / 1.96 * 1.41) ** 2).sum()):,.0f}"
    )
    print(
        f"entry wait (min) mean {strict.in_wait.mean():.2f}, exit wait mean {strict.out_wait.mean():.2f} max {strict.out_wait.max():.0f}"
    )
    S.to_csv(f"{out}/r103_summary_{tag}.csv")
    yr.to_csv(f"{out}/r103_by_year_{tag}.csv")
    return S


BHAV = None


def main():
    global BHAV
    src, outdir = sys.argv[1], sys.argv[2]
    B = pd.read_csv(
        sys.argv[3]
    )  # range_check_trades.csv: bhavcopy close of the R101 contract per trade
    BHAV = (
        B[["symbol", "date", "strike", "close"]]
        .rename(columns={"close": "bhav_close"})
        .drop_duplicates(["symbol", "date", "strike"])
    )
    X = pd.read_csv(src)
    X = X[(X.variant == "be_1R_eod") & (~X.oversold)].copy()
    X["code"] = code_for(X)
    sess = pd.bdate_range(X.date.min(), X.date.max()).strftime("%Y-%m-%d").tolist()
    allp = []
    for repick, tag in ((False, "book_strike"), (True, "dhan_atm1")):
        P = run(X, repick, tag)
        report(P, sess, outdir)
        allp.append(P)
    T = pd.concat(allp)
    T.to_csv(f"{outdir}/r103_trades.csv", index=False)
    print(
        "\nspot dev (historify entry vs Dhan spot) %:",
        T[T.variant == "dhan_atm1"]
        .spot_dev_pct.describe(percentiles=[0.05, 0.5, 0.95])
        .round(2)
        .to_dict(),
    )


if __name__ == "__main__":
    main()
