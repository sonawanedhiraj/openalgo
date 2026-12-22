# R119: improved small-cap breakout (issue #835, follow-up to R112)

**Verdict: formal REJECT, by a narrow miss on one of four checks; much better than R112.**
Version 2 made 16.9% a year against 9.0% for the benchmark over 2008-2026, with a worst fall of -25%
against -75%. In 2021-26 it made 18.2% against 19.5%, so check 1 (beat the benchmark CAGR) fails. Its
Sharpe there is higher (1.18 vs 1.06). Next step is a paper test, because no unseen history is left.

Rules and selection method: `backtest/r119_smallcap_improved/PREREGISTRATION.md` (d2877f428 before
version 1, 467bcb3c0 before version 2).

## What was wrong in R112, and the fix

| Problem | Fix |
|---|---|
| Positions fixed at Rs75k-2L while capital grew from Rs20L to Rs1.4cr | Size is 1/30 of current equity |
| 15% trail closed trades in a median 23 days | 30% trail from the highest close (10% initial stop kept) |
| Adds at +10% / +20% raised the average cost | No adds |
| Most-stretched stocks bought first | Lowest 126-day volatility first |
| Idle cash earned 0% | 5% a year (liquid fund) |
| Bought in falling markets | New buys only when the small-cap index is above its 200-day average |

R112 also coded its benchmark with daily instead of monthly rebalancing. Corrected here: 9.0% instead
of 9.1% a year, so R112's verdict does not change.

## Results (0.37% per side costs)

| | R112 | Version 1 | Version 2 | Benchmark |
|---|---|---|---|---|
| CAGR 2008-2026 | 9.95% | 17.1% | **16.9%** | 9.0% |
| Sharpe | 0.92 | 1.15 | **1.29** | 0.52 |
| Worst fall | -27% | -32% | **-25%** | -75% |
| CAGR 2008-2020 (selection data) | - | 17.6% | 16.3% | 4.4% |
| CAGR 2021-2026 | 13.3% | 15.9% | 18.2% | **19.5%** |
| Sharpe 2021-2026 | - | 0.98 | **1.18** | 1.06 |

Version 2: 480 trades, 32% winners, median winner +55%, median loser -11%, 77% invested. It beat the
benchmark in 11 of 19 years.

| Check (version 2) | Result | |
|---|---|---|
| 1. 2021-26 CAGR and Sharpe above benchmark | 18.2% vs 19.5%; 1.18 vs 1.06 | **FAIL** (CAGR) |
| 2. Other stock groups, full period | ranks 1-150: 9.9% vs 6.0%; ranks 751-1500: 8.3% vs 7.9%; Sharpe higher in both | pass |
| 3. Above 95th percentile of 200 random-entry runs | 16.9% vs 14.3%; above all 200 | pass |
| 4. Slippage doubled | 16.3% vs 9.0% | pass |

## How solid is it

- **Not one lucky setting.** 119 of 144 version 1 settings beat the benchmark in both 2008-16 and
  2017-20. All 24 version 2 settings made 14-18% a year on 2008-2020.
- **Not only 2008.** Started in 2009, 2010, 2012, 2014, 2016, 2018 or 2023 it still beat the benchmark
  (by 0.8 to 6.8 pp a year). Started in 2021 it did not.
- **Return from cash is small.** With cash at 0% the CAGR is 15.8%.
- **Luck in which stocks get bought.** Random buying order gave 17.7-22.5% in 2021-26 (5th-95th
  percentile of 40 runs), so a 1.3 pp gap in that period is within noise.
- **After tax** (20% short term, 12.5% long term, no loss carry-forward) about 15.3% a year. The
  benchmark is before tax.
- **Audit.** 40 trades, including the 15 largest winners, re-derived from raw prices: 0 mismatches.

## Weak points

- Most of the edge is avoiding crashes. In strong markets it lags (2009: 13% vs 132%; 2023: 40% vs 51%).
- In 2021-26 it lagged badly on the unseen groups too (11.8% vs 16.3%, 10.2% vs 22.9%), and its entries
  beat only 71% of random ones. The all-time-high signal itself has been weak since 2021.
- 10 trades are 48% of all profit. Cutting a winner early or skipping signals breaks it.
- "Small cap" means traded-value rank 151-750, not market value. In 2009-12 this let in large companies
  such as Asian Paints, Dabur and Lupin, which are among the largest winners. The same applies to R112.
- Data is used up: version 2 was designed after seeing version 1 on every period and group.
- Dividends are left out for both sides.

## Next

Paper-trade version 2 unchanged. Judge it on new data only, against the same benchmark.

Files: `r119.py` (engine, searches), `checks.py`, `checks2.py`, `audit.py`. Data from R112.
