# R116: follow large opening gaps after results (issue #830)

**Verdict: PROMISING, paper trade next. Not ready for real money.** The main rule (gap ups only) failed on
unseen filings. The second rule written down beforehand (gaps of 4% or more, either way) passed.

## Why this was tried

GPT's direction call failed in R113, R114 and the #829 check. Splitting the 403 scored filings into about 45
groups showed where money was made: results filed outside market hours where the stock opened 4% or more away
from its last price. Following that gap for 3 days beat NIFTY by +1.09%, +1.04% and +1.31% before costs in the
three samples. The original plan's 4.5% anti-chasing limit threw many of these trades away.

## Rule

Results filed outside market hours; the 09:30 price is at least 4% from the last price before the filing.
Trade in the gap's direction at 09:30, exit day 3. No AI. Costs: charges plus 0.25% slippage per leg.

## Results (net % per trade)

| | Found on (73) | **Unseen (63)** | All (136) |
| --- | ---: | ---: | ---: |
| Average | +0.36% | **+0.70%** | +0.52% |
| Winners | 62% | 59% | 60% |
| Profit factor | 1.31 | **1.54** | 1.42 |
| Without the best 3 | +0.07% | +0.27% | +0.31% |
| Against NIFTY | +0.46% | +0.43% | +0.45% |
| Gap ups | +0.91% (36) | **-0.14% (29), the main rule** | +0.44% (65) |
| Gap downs | -0.18% (37) | +1.42% (34) | +0.59% (71) |
| At most 5 open | +0.23% | +0.70% | +0.46% (129) |
| At most 3 open | +0.09% | +0.54% | +0.42% (104) |

## Reading it honestly

* t is 1.5 on all 136 trades (counted by entry day), so chance is not ruled out. Two rules were tested on
  the unseen filings and one passed.
* The better side switched between samples, so neither direction should be dropped.
* 3 of 6 calendar quarters were positive, the others slightly negative (worst: 2025 Q3, -0.75% a trade).
* Neighbouring sizes agree: 5%+ gives +0.64% and 6%+ gives +0.63%. Below 4% the edge is gone (3%+: +0.15%).
* **Slippage decides it.** 0.05% per leg gives +0.92% (t 2.7), 0.25% gives +0.52%, 0.50% gives zero.
* R45 found that drift after news flips sign between halves on a small-cap universe. This is F&O stocks and
  results only, but the same warning applies.
* Shorts are costed as futures at any size; a real futures lot is several lakh.

## Next

Paper trade the January 2027 results season with the rule unchanged and record the real 09:30 spread.

```bash
uv run python backtest/event_driven/gap_follow.py --root <main checkout> --trades
```
