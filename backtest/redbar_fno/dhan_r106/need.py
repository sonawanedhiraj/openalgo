# ruff: noqa  -- one-off research script, kept as run
import io, contextlib

with contextlib.redirect_stdout(io.StringIO()):
    exec(open("adj.py").read())  # nosec B102 - our own local files
bd = sorted(B.date.unique())
out = []
for r in U.itertuples():
    if not (abs(r.rat - 1) > 0.008 or "f_bhav" in r.fallback):
        continue
    pv = GP.get((r.symbol, bd[bd.index(r.date) - 1])) if r.date in bd[1:] else None
    ch = GP.get((r.symbol, r.date))
    if pv is None or ch is None:
        continue
    pv = pv[pv.expiry == pd.Timestamp(r.expiry)]
    x = ch[ch.expiry == pd.Timestamp(r.expiry)]
    if pv.empty or x.empty:
        continue
    ks = np.sort(pv.strike.unique())
    for f in {r.rat, 1.0} if "f_bhav" in r.fallback else {r.rat}:
        if f != f:
            continue
        K = ks[min(int(np.argmin(abs(ks - r.entry * f))) + 1, len(ks) - 1)]
        if K != r.K and pv[pv.strike == K].oi.iloc[0] / x.lot.iloc[0] >= 300:
            out.append((r.date, r.symbol))
            break
N = pd.DataFrame(sorted(set(out)), columns=["date", "symbol"])
N["tradeable_day"] = True
N.to_csv("need.csv", index=False)
print("to fetch", len(N))
