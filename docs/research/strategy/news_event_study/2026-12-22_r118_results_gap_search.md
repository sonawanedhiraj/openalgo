# R118: results-gap rules that held up 2022-2026 (2026-12-22)

Issue #834.

3,369 priced results filings, Jan 2022 - Nov 2026. Net of charges and 0.25% slippage per leg. All of this data had been used before, so nothing here is an unseen test.

## Rule B (new): wait for 10:30
1. Results filed outside market hours; the 09:30 price is 3%+ from the last price before the filing.
2. NIFTY is up over the previous 20 sessions.
3. At 10:30 the stock has moved further in the gap's direction since 09:30. Buy a gap up, short a gap down.
4. Exit day 3 at 15:15 (15:14 since August 2026).

| | Trades | Winners | Net | Profit factor | t by day | 2022 | 2023 | 2024 | 2025 | 2026 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| B, all signals | 203 | 58% | +0.64% | 1.58 | 2.4 | +1.01 | +0.27 | +1.00 | +0.17 | +0.45 |
| B, max 3 open | 163 | 62% | +0.88% | 1.90 | 3.1 | +1.71 | +0.62 | +1.08 | +0.31 | +0.53 |
| A (R117: short 5%+ at 09:30), max 3 | 160 | 59% | +1.00% | 1.81 | 2.7 | +1.26 | -0.87 | +1.96 | +0.52 | +1.49 |
| A or B, max 3 | 258 | 60% | +0.78% | 1.64 | 2.9 | +0.93 | -0.01 | +1.56 | +0.11 | +1.14 |

At Rs 1 lakh per trade on Rs 3 lakh: B +Rs 1,43,722 (9.8% a year, drop Rs 15,189); A +Rs 1,59,547 (10.9%, drop Rs 32,738); A or B +Rs 2,00,359 (13.7%, drop Rs 26,532). Sides of B: shorts +0.61% (118), buys +0.68% (85).

## How much is luck
- 12,600 rule combinations; 5,114 had enough trades; 18 were positive in every year. Shuffled outcomes gave a median of 1 such rule and 9 or more in 5% of runs; as many as the real data in 2%.
- Best t among them 2.82 (B's short side at 4%+, n=78); shuffled data beat that in under 1% of runs. B itself merges the two sides after seeing that list, so its own t is flattered.
- Sensitive to: entry time (10:00 -0.03%, 11:30 +0.38%), NIFTY look-back (10 sessions +0.81%, 40 +0.43%, 60 +0.30%, the last two losing in 2025 and 2026), slippage (0.1% +0.94%, 0.5% +0.14%).
- Re-measured from the previous close instead of the last price before the filing, B gives +0.67% (185), but 2023 and 2025 are flat (-0.02%, 0.00%).

## Does the results filing matter? Yes
Same F&O stocks and years, gap from the previous close, no results filing from 5 days before to 4 days after.

| Rule | After results | No results |
| --- | ---: | ---: |
| A: short 5%+ | +1.04% (170) | -1.03% (435), difference t 3.5 |
| B: 3%+ with 10:30 check | +0.67% (185) | -0.56% (1,037), difference t 2.2 |
| A, NIFTY within 0.5% at 09:30 | +0.47% (107) | -0.88% (180), difference t 1.6 |
| B, NIFTY within 0.5% at 09:30 | +0.57% (130) | -0.05% (533), difference t 1.7 |
| Buy 5%+ gap up at 09:30 | +0.01% (141) | -0.29% (407), difference t 0.4 |

Part of the gap is whole-market moves; on calm mornings the direction holds but is no longer conclusive.

## Decision
Paper trade A and B side by side from the January 2027 results, unchanged, with futures as the main vehicle.


## Futures and options (added 2026-12-22)
Shares cannot be shorted in cash and held overnight, so the short side is only tradable with futures or puts. Futures results use the real contract: lot size of the day, and the futures-against-stock change between the exchange closes before entry and on exit day (average gap 0.06%, standard deviation 0.93%, 372 of 387 signals). Entry-minute futures prices are not available. Options are 3 strikes in the money, whole lots up to Rs 50,000, 1% slippage per leg, Dhan 1-minute entry prices, exits from Dhan or the NSE close. Max 3 open.

| | Rule A | Rule B |
| --- | ---: | ---: |
| Stock, Rs 1 lakh: trades / net | 160 / +1,59,547 | 163 / +1,43,722 |
| Futures, 1 lot: trades / net | 159 / +10,65,742 | 163 / +10,60,425 |
| Futures: net per trade / profit factor | +0.98% / 1.90 | +0.93% / 1.93 |
| Futures: largest drop / worst trade | 2,22,841 / -83,493 | 1,20,064 / -69,260 |
| Futures by year 2022-26 (Rs thousand) | 230, -167, 584, 192, 226 | 432, 149, 311, 82, 86 |
| Options: trades / net | 91 / +6,12,541 | 79 / +1,48,631 |
| Options: profit factor / largest drop | 2.16 / 1,34,307 | 1.31 / 1,22,215 |
| Options: without best 3 | +3,55,529 | -1,713 |
| Options at 3% slippage | +4,61,886 | +30,026 |

- Coverage: options have no usable price on 62 (A) and 68 (B) signals; another 7 and 16 cost over Rs 50,000 a lot. For B the priced trades were the weak ones (stock +Rs 14,442 on those 79 against +1,43,722 on all), so the B options result says little. 10 exits over all 387 signals are estimates.
- At-the-money options, same Rs 50,000: A +7,75,182 with a 2,80,728 drop; B +3,35,908 with a 2,42,497 drop.
- Average futures contract Rs 6.3 lakh (A) and 6.9 lakh (B); up to Rs 29.6 lakh open at once.

Scripts and features: `outputs/r118_results_search/` in the main checkout (not tracked).
