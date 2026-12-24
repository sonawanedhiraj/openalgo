# ruff: noqa  -- one-off research script, kept as run
from common import *
import pickle  # nosec B403 - our own local files

out = {}
for w, p in ((2026, "../r104_options.duckdb"), (2425, "../../openalgo/db/options_history.duckdb")):
    T = load(w)
    c = duckdb.connect(p, read_only=True)
    for i, r in T.iterrows():
        x = c.execute(
            """select ts,strike,open,high,low,close,volume,spot,iv from options_ohlcv where underlying=? and expiry_flag='MONTH' and expiry_code=? and option_type='PE' and interval='1' and ts>=? and ts<?""",
            [
                r.symbol,
                int(r.code),
                pd.Timestamp(r.date),
                pd.Timestamp(r.date) + pd.Timedelta("15h31min"),
            ],
        ).df()
        sp = x.groupby("ts").spot.median().sort_index()
        s = (
            x[x.strike == r.K]
            .sort_values("volume", ascending=False)
            .drop_duplicates("ts")
            .set_index("ts")
            .sort_index()
        )
        out[(w, i)] = (sp, s[["open", "high", "low", "close", "volume", "iv"]])
    print(w, len(T), min(T.date), max(T.date))
pickle.dump(out, open("paths_f.pkl", "wb"))
