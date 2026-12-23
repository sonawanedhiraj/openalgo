# R119: improved small-cap breakout (issue #835, follow-up to R112 #823)

Written before any R119 result.

## What was wrong in R112
- Positions stayed at Rs75k-Rs2L while capital grew from Rs20L to Rs1.4cr, so cash piled up.
- The 15% trail closed trades in a median of 23 days; all profit came from the few long runners.
- Adds were large next to the first buy, so a reversal turned a winning entry into a loss.
- Idle cash (43%) earned nothing.

## Fixed parts
Universe, data, signal timing (close signal, next-open fill) and 0.37% per side cost: as R112.
Benchmark: equal weight, rebalanced monthly with drifting weights (R112 coded daily rebalancing;
the difference is 0.1 pp a year). New realism: no buy on a day locked at one price, no sell on a
day locked at one price. Idle cash earns 5% a year (liquid fund); 0% is also reported.
DVL, SUNDARMFIN and KWALITY are excluded (the corporate-action feed disagrees with their prices).

## Search: 144 versions, 2008-2020 data only
- Entry: all-time high, or 250-session high.
- Initial stop: 10 / 15 / 20%. Trail from highest close: 15 / 20 / 25 / 30%.
- Size as % of current equity: flat 5%, flat 10%, or 5% + 2.5% at +10% + 2.5% at +20%.
- Market filter (new entries only when the small-cap index is above its 200-day average): off / on.

Score = 2008-2020 CAGR averaged over the version and its one-step stop/trail neighbours.
Eligible: beats the benchmark CAGR in 2008-16 AND 2017-20, max drawdown no worse than -40%.
Highest score wins. One version goes forward.

## Checks on the chosen version
1. 2021-2026: CAGR above the benchmark, with higher Sharpe. R112 already looked at this period
   with other rules, so it is not a clean holdout.
2. Clean check, stocks never used in any search: ranks 1-150 and 751-1500, each against its own
   equal-weight benchmark, 2008-2026: higher CAGR and higher Sharpe in both.
3. Random-entry placebo (same sizing and exits): CAGR above the 95th percentile.
4. Slippage doubled to 0.5% per side: still above the benchmark over 2008-2026.

All four: PASS, go to paper trading. Check 1 plus some of the rest: PROMISING. Else REJECT.

## Result of version 1 (ATH, 10% stop, 30% trail, flat 5%, no filter)
Check 1 failed (2021-26: 15.9% vs 19.5%); checks 2, 3 and 4 passed. By the rule above: REJECT.

## Version 2, written after seeing version 1, before any version 2 result
Cause suspected: 20 slots filled with the highest 126-day return first, so a few names (and the most
stretched ones) decide the result. Exits stay fixed at version 1's (10% stop, 30% trail, ATH entry).
24 versions on 2008-2020 only: order of buying {126-day return, lowest 126-day volatility, random
(mean of 8 seeds)} x size {5%, 3.33%, 2.5% of equity} x market filter {off, on}, plus {highest
126-day return / volatility} x the same. Pick the highest 2008-2020 Sharpe.
The same four checks apply. All data has now been seen at least once, so the best possible outcome
is PROMISING (paper trading); only new data can confirm it.
