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

## The same trades with real option prices

Bought at-the-money monthly options at 09:30 (calls for gap ups, puts for gap downs), day-3 exit, 1% slippage per leg, Dhan 1-minute bars. 121 of 136 trades have an option price and a lot size; the 15 left out lost Rs 33,500 in stock, so every row below looks a little better than the full set. Today's lot sizes, rescaled for ANGELONE, CAMS, LICI and VEDL (split, bonus or demerger). Rs, after costs.

| 121 trades | Net | Profit factor | Without best 3 | Unseen (53) | Found on (68) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Stock, Rs 1 lakh each | +1,03,691 | 1.90 | +76,282 | +72,568 | +31,123 |
| Options, 1 lot, day 3 | +88,799 | 1.16 | -61,463 | +50,888 | +37,911 |
| Options, 1 lot, same day | +38,466 | 1.12 | -43,310 | +48,131 | -9,665 |
| Options, Rs 1 lakh of premium, day 3 | +9,59,654 | 1.40 | +3,59,087 | +6,42,138 | +3,17,516 |
| Options controlling Rs 1 lakh of stock | +8,035 | 1.09 | -9,501 | +11,818 | -3,783 |
| Cash buys + 1-lot puts | +1,02,945 | 1.34 | +9,956 | +1,59,791 | -56,846 |

Size for size, options keep 8% of the stock profit: the premium paid just after results (3.1% of the stock price) decays before most moves cover it, and 42% of option trades win against 64% in stock. At 3% slippage per leg the one-lot version loses Rs 11,800. 36 of the 121 day-3 exits are estimates, mostly winners that moved beyond the +/-3 strikes Dhan serves; those use intrinsic value, which if anything understates them.

## Next

Paper trade the January 2027 results season with the rule unchanged and record the real 09:30 spread.

```bash
uv run python backtest/event_driven/gap_follow.py --root <main checkout> --trades
```
