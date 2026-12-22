"""R112: NSE corporate actions -> per-(symbol, ex-date) price multipliers (issue #823).

NSE's bhavcopy PREVCLOSE is the RAW prior close (it is NOT adjusted on ex-dates: RELIANCE 1645.40 ->
818.10 on its 2017-09-07 1:1 bonus), so adjustment comes from NSE's corporate-actions feed
(nseindia.com/api/corporates-corporateActions, fetched into ca/corp_actions.json).

  bonus a:b          history x b/(a+b)
  FV split old->new  history x new/old
  consolidation      history x new/old (>1)
  demerger / scheme of arrangement / capital reduction: history x open_t/close_t-1 when < 0.9
    (the spun-off value leaves the price at the special pre-open)
Rights issues are NOT adjusted (a small drop on the ex-date; noted in the report).
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pandas as pd

NUM = r"([0-9]+(?:\.[0-9]+)?)"


def parse_subject(s: str) -> tuple[float, bool]:
    """(multiplier, empirical) for one subject line; multiplier 1.0 = nothing to adjust."""
    s = s.lower()
    m = 1.0
    for part in re.split(r"\s/\s|/(?=[a-z])|;| and ", s):
        part = part.strip()
        if "bon" in part and not any(w in part for w in ("deb", "ncrps", "preference", "pref ")):
            for a, b in re.findall(r"bon(?:us)?[^0-9]{0,6}" + NUM + r"\s*:\s*" + NUM, part):
                a, b = float(a), float(b)
                if a > 0 and b > 0:
                    m *= b / (a + b)
        k = max(part.find(w) for w in ("split", "sub-division", "subdivision", "consolidat", "spl-", "spl "))
        if k >= 0:
            vals = [float(v) for v in re.findall(r"(?:r[se]\.?\s*|\b)" + NUM + r"\s*/?-?", part[k:])]
            vals = [v for v in vals if v > 0]
            if len(vals) >= 2:
                m *= vals[1] / vals[0]
    emp = any(w in s for w in ("demerger", "scheme of arrangement", "sch of agmt", "capital reduction", "spin"))
    return m, emp and m == 1.0


# standard multipliers for inferring a corporate action the feed missed (bonus a:b, FV splits)
STANDARD = sorted({round(b / (a + b), 4) for a in range(1, 6) for b in range(1, 6)}
                  | {0.5, 0.2, 0.1, 0.4, 0.25, 0.05, 0.01})


def nearest_standard(r: float) -> float | None:
    best = min(STANDARD, key=lambda x: abs(r / x - 1))
    if abs(r / best - 1) < 0.06 and best <= 0.67:
        return best
    # an unexplained opening gap-down beyond 45% is taken as a corporate action at the open ratio;
    # a crash AFTER the open stays in the data as a real loss
    return r if r < 0.55 else None


def load(path: Path) -> pd.DataFrame:
    rows = []
    for r in json.load(open(path)):
        if r.get("series") not in ("EQ", "BE", "BZ", None, "-"):
            continue
        mult, emp = parse_subject(r["subject"])
        if mult == 1.0 and not emp:
            continue
        rows.append((r["symbol"].strip(), pd.to_datetime(r["exDate"], format="%d-%b-%Y", errors="coerce"),
                     mult, emp, r["subject"].strip()))
    df = pd.DataFrame(rows, columns=["symbol", "exdate", "mult", "empirical", "subject"]).dropna(subset=["exdate"])
    return df.drop_duplicates(["symbol", "exdate", "subject"])
