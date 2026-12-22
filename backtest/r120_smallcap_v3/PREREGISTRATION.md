# R120: small-cap breakout version 3 (issue #837, follow-up to R119 #835)

Written before any version 3 result and before any result on pre-2004 data.

## Weakness being fixed
Version 2 is on average 77% invested and lags in strong markets (2021-26: 18.2% vs 19.5% a year).

## The change
- **Park idle cash.** While the small-cap index is above its 200-day average, unused cash sits in a
  small-cap index fund instead of a liquid fund. Proxy: the equal-weight benchmark less 1% a year.
  To avoid flip-flopping it moves in at 2% above the average and out at 2% below. Every rupee moved
  in or out pays the normal per-side cost. Below the average, cash earns 5% as before.
- Also searched: entry at the all-time high or the 250-session high; trail 25 / 30 / 35%;
  size 1/30 or 1/40 of equity. All else as version 2.

## Selection: 24 versions, 2008-2020 only
Highest CAGR among versions with a worst fall no deeper than -30%. If none qualify, highest CAGR
divided by worst fall. One version goes forward.

## Clean test: 1998-2007, NSE bhavcopies from November 1994, never used
Same rules, run once for versions 2 and 3. Universe floors scaled to that era, fixed now: price at
least Rs20 (was Rs50), median traded value at least Rs10 lakh (was Rs50 lakh). Ranks 151-750 and all
other filters unchanged. Costs 0.62% per side (older markets were dearer); 0.37% also reported.

## Pass checks for version 3
1. 1998-2007: CAGR and Sharpe above the equal-weight benchmark.
2. 1998-2007: CAGR above version 2.
3. 2021-26 (already seen): CAGR and Sharpe above the benchmark.
4. Above the 95th percentile of 200 random-entry runs in 1998-2007.
All four: PASS, paper trade version 3. Check 1 for version 2 is reported as version 2's clean test.

## Before the clean test was run
- Chosen version 3 (by the rule above, 2008-2020): 250-session high, 25% trail, 1/40 of equity, idle
  cash NOT parked. Parking added no return and deepened the worst fall to about -37%.
- Data fix: about 1,100 rows in 1996-2003 have an opening price of 0 on days without trading. They
  are dropped. The 2004-2026 data has none. Splits before 2004 come almost entirely from price gaps,
  because NSE's corporate-action feed lists very few of them; bonuses smaller than 1:2 are missed.
