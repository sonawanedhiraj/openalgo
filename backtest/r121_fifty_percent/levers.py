"""R121: one lever at a time on version 3. Writes the chosen search row for r121.py check. Set R112_DATA for 1998-2007."""

import json
from concurrent.futures import ProcessPoolExecutor

import pandas as pd
import r121 as r

A = {
    "version 3": {},
    "stop 4%": {"s0": 0.04},
    "stop 6%": {"s0": 0.06},
    "stop 8%": {"s0": 0.08},
    "stop 15%": {"s0": 0.15},
    "cut if losing after 10d": {"cut": (10, 0.0)},
    "cut if losing after 20d": {"cut": (20, 0.0)},
    "cut if not +5% after 20d": {"cut": (20, 0.05)},
    "break-even at +10%": {"be": 0.1},
    "break-even at +20%": {"be": 0.2},
    "add 50% at +10,+20": {"adds": r.A[1]},
    "add 100% at +10,+20": {"adds": r.A[2]},
    "add 100% at +25,+50": {"adds": r.A[3]},
    "20 stocks": {"f": 0.05},
    "10 stocks": {"f": 0.1},
    "5 stocks": {"f": 0.2},
}

if __name__ == "__main__":
    if not r.OLD:
        w = r.winner(r.OUT / "search.csv")
        (r.ROOT / "r121.json").write_text(json.dumps(w, allow_nan=False))
        print(w)
    base = r.V3 | ({"start": "1998-01-01", "end": "2007-12-31", "slip": 0.005} if r.OLD else {})
    with ProcessPoolExecutor(4, initializer=r.init, initargs=("small",)) as ex:
        q = pd.DataFrame(ex.map(r.st_job, [base | v for v in A.values()]), index=list(A))
    pd.set_option("display.width", 200)
    print(q.drop(columns="inv").round(3).to_string())
