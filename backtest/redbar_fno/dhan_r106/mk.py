# ruff: noqa  -- one-off research script, kept as run
s = open("../r105/price_r105.py").read()


def rep(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a)  # nosec B101 - our own local files
    s = s.replace(a, b)


rep(
    """    stt = 0.000625 if str(d) < "2024-10-01" else 0.001
    buy, sell = pe * (1 + s), px * (1 - s)
    fees = buy * 0.0005 + sell * 0.0005 + sell * stt + buy * 0.00003 + 0.18 * (buy + sell) * 0.0005""",
    """    stt = 0.001 if str(d) < "2026-04-01" else 0.0015
    tx = 0.0003503 if str(d) < "2026-04-01" else 0.0003553
    buy, sell = pe * (1 + s), px * (1 - s)
    fees = (buy + sell) * (tx + 1e-6) * 1.18 + sell * stt + buy * 0.00003""",
)
rep(
    """        f = float(chx.underlying.dropna().iloc[0]) / float(H.iloc[-1])  # bhavcopy underlying close
""",
    """        f = 1.0  # R106: the closing-price / signal-price ratio is the day's MOVE, not an adjustment
""",
)
rep('px = max(intr, o["bhav_close"]) if r.reason == "time" else intr', "px = intr")
rep('px_real=max(o["bhav_close"], intr)', 'px_real=intr if intr > 0 else o["bhav_close"]')
rep(
    'if x["month"] == month and not np.isnan(x["real10"]) and x["taken"]',
    'if x["month"] == month and not np.isnan(x["real10"]) and x["taken"] and (str(x["date"]) < str(d) or pd.Timestamp(x["out_ts"]) <= r.bar_end)',
)
open("price_r106.py", "w").write(s)
# beyond-band exits: the strike's fair value at the exit spot, with the IV solved from its own real entry fill
a = """        px = intr
"""
assert s.count(a) == 1  # nosec B101 - our own local files
s = s.replace(
    a,
    """        iv = iv_put(o["pe_real"], o["spot_in"], K, yrs(exp, ti))
        px = intr if np.isnan(iv) else max(intr, float(bs_put(o["spot_out"], K, yrs(exp, t_exit), iv)))
""",
)
s = s.replace('px_real=intr if intr > 0 else o["bhav_close"]', 'px_real=max(o["bhav_close"], intr)')
open("price_r106.py", "w").write(s)
# single-fix variants, to price each change on its own
base = open("../r105/price_r105.py").read()


def one(name, pairs):
    t = base
    for x, y in pairs:
        assert t.count(x) == 1, x  # nosec B101 - our own local files
        t = t.replace(x, y)
    open(f"v_{name}.py", "w").write(t)


ms = 'if x["month"] == month and not np.isnan(x["real10"]) and x["taken"]'
one(
    "strike",
    [
        (
            "f = float(chx.underlying.dropna().iloc[0]) / float(H.iloc[-1])  # bhavcopy underlying close",
            "f = 1.0",
        )
    ],
)
one(
    "mstop", [(ms, ms + ' and (str(x["date"]) < str(d) or pd.Timestamp(x["out_ts"]) <= r.bar_end)')]
)
