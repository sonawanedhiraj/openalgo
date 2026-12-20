# ruff: noqa  -- one-off research script, kept as run
import pandas as pd, numpy as np, duckdb, math


class norm:
    cdf = staticmethod(lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2))))


pd.set_option("display.width", 250)
pd.set_option("display.max_columns", 40)
R = 0.065


def bsput(S, K, t, v):
    t = max(t, 1e-6)
    sv = v * math.sqrt(t)
    d1 = (math.log(S / K) + (R + 0.5 * v * v) * t) / sv
    return K * math.exp(-R * t) * norm.cdf(sv - d1) - S * norm.cdf(-d1)


def ivput(P, S, K, t):
    lo, hi = 0.01, 5.0
    for _ in range(45):
        m = (lo + hi) / 2
        if bsput(S, K, t, m) > P:
            hi = m
        else:
            lo = m
    v = (lo + hi) / 2
    return np.nan if v < 0.02 or v > 4.9 else v


def yrs(e, ts):
    return max((pd.Timestamp(e) + pd.Timedelta("15h30min") - ts).total_seconds(), 60) / (
        365 * 86400
    )


def frac(ts):
    return min(max((ts.hour + ts.minute / 60 - 9.25) / 6.25, 0), 1)


def old_cost(pe, px, lot, d, s):
    stt = 0.000625 if str(d) < "2024-10-01" else 0.001
    b, q = pe * (1 + s), px * (1 - s)
    return (
        q - b - (b * 0.0005 + q * 0.0005 + q * stt + b * 0.00003 + 0.18 * (b + q) * 0.0005)
    ) * lot - 47.2


def net(pe, px, lot, d, s, s_out=None):
    """corrected charges: STT .0625% -> .1% (2024-10-01) -> .15% (2026-04-01); NSE txn .05% -> .03503% (2024-10) -> .03553% (2026-04)"""
    d = str(d)
    s_out = s if s_out is None else s_out
    stt = 0.000625 if d < "2024-10-01" else 0.001 if d < "2026-04-01" else 0.0015
    tx = 0.0005 if d < "2024-10-01" else 0.0003503 if d < "2026-04-01" else 0.0003553
    b, q = pe * (1 + s), px * (1 - s_out)
    return (q - b - ((b + q) * (tx + 1e-6) * 1.18 + q * stt + b * 0.00003)) * lot - 47.2


def load(which):
    if which == 2026:
        T = pd.read_csv("../out/r104_all_signals_eval.csv.gz", low_memory=False)
        T = T[T.taken & (T.status == "priced")].copy()
        T["fallback"] = T.fallback.fillna("")
    else:
        T = pd.read_csv("../r105/opt2425.csv")
        T["fallback"] = np.where(T.status == "exit_intrinsic", "exit_beyond_band;", "")
        T["bar_end"] = pd.to_datetime(T.t_in) + pd.Timedelta("1min")
        T["f_adj"] = 1.0
    for k in ("bar_end", "in_ts", "out_ts", "t_out"):
        T[k] = pd.to_datetime(T[k])
    T["date"] = T.date.astype(str)
    return T.reset_index(drop=True)


import os

_load = load


def load(w):
    if not os.environ.get("FIXED"):
        return _load(w)
    if w == 2026:
        T = pd.read_csv("out2/r104_all_signals_eval.csv.gz", low_memory=False)
        T = T[T.taken & (T.status == "priced")].copy()
        T["fallback"] = T.fallback.fillna("")
        for k in ("bar_end", "in_ts", "out_ts", "t_out"):
            T[k] = pd.to_datetime(T[k])
        T["date"] = T.date.astype(str)
        return T.reset_index(drop=True)
    T = _load(w)
    m = T.fallback.str.contains("beyond")

    def fv(r):
        v = ivput(r.pe_real, r.spot_in, r.K, yrs(r.expiry, r.in_ts))
        i = max(r.K - r.spot_out, 0)
        return i if v != v else max(i, bsput(r.spot_out, r.K, yrs(r.expiry, r.t_out), v))

    T.loc[m, "px_real"] = [fv(r) for r in T[m].itertuples()]
    return T
