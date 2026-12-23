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
| A or B, max 3 (corrected below) | 258 | 60% | +0.77% | 1.63 | | | | | | |

At Rs 1 lakh per trade on Rs 3 lakh: B +Rs 1,43,722 (9.8% a year, drop Rs 15,189); A +Rs 1,59,547 (10.9%, drop Rs 32,738); A or B +Rs 1,97,571 (13.5%, drop Rs 25,768). Sides of B: shorts +0.61% (118), buys +0.68% (85).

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

## Limit on open trades (added 2026-12-22)
Rs 1 lakh of stock per trade, and 1 futures lot. Money needed = 25% margin (assumed) on the largest open value plus the largest drop.

| Rules | Max open | Trades | Stock net | Net per trade | Futures net | Futures drop | Money needed |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| A | 3 / 4 / none | 160 / 175 / 184 | 1,59,547 / 1,72,189 / 1,63,708 | 1.00 / 0.98 / 0.89% | 10.7 / 11.3 / 11.0 lakh | 2.2 / 1.8 / 1.8 lakh | 9.6 / 11.9 / 13.3 lakh |
| B | 3 / 4 / none | 163 / 183 / 203 | 1,43,722 / 1,49,902 / 1,30,329 | 0.88 / 0.82 / 0.64% | 10.6 / 11.2 / 10.1 lakh | 1.2 / 1.0 / 1.3 lakh | 8.5 / 11.2 / 21.6 lakh |
| A and B | 3 | 258 | 1,97,571 | 0.77% | 12.8 lakh | 2.1 lakh | 9.5 lakh |
| **A and B** | **4** | **296** | **2,50,019** | **0.84%** | **17.4 lakh** | **1.9 lakh** | **12.1 lakh** |
| A and B | 5 | 318 | 2,38,616 | 0.75% | 16.9 lakh | 2.1 lakh | 14.4 lakh |
| A and B | none (11 at peak) | 335 | 2,33,724 | 0.70% | 16.5 lakh | 2.2 lakh | 22.6 lakh |

Trades added beyond 4 lost money on average. The limit of 4 was picked after seeing this table.

Correction: the A and B row at max 3 was first given as +Rs 2,00,359 (13.7% a year, drop 26,532). That run gave rule B its slot at 09:30, before its 10:30 check. With slots taken at 10:30 it is +Rs 1,97,571 (13.5% a year, drop 25,768).

## Stop losses (added 2026-12-22)
Rules A and B together, max 4 open, 43 exit variants on 1-minute closes, filled at the next bar's open. Stopped trades free their slot. Futures use the stock's move on trades that leave early.

| Exit | Trades stopped | Stock net | Profit factor | Largest drop | Worst trade | Futures net |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| None (day 3) | 0% | 2,50,019 | 1.71 | 33,141 | -14,435 | 17.4 lakh |
| Stop 2% | 38% | 1,84,240 | 1.50 | 30,745 | -3,677 | 13.0 lakh |
| Stop 3% | 25% | 2,43,983 | 1.69 | 30,017 | -4,604 | 17.3 lakh |
| Stop 5% | 12% | 2,42,025 | 1.66 | 29,277 | -7,798 | 17.0 lakh |
| Stop 7% | 4% | 2,56,959 | 1.74 | 27,694 | -8,322 | 17.6 lakh |
| Trail 3% | 63% | 1,58,583 | 1.45 | 28,959 | -3,989 | 11.2 lakh |
| Target 5% | 30% | 1,72,500 | 1.47 | 43,882 | -14,435 | 12.6 lakh |
| **Leave at 15:10 on day 1 if down 2%+** | 10% | **2,74,214** | **1.81** | **25,195** | **-8,921** | **18.7 lakh** |

- The day-1 cut beats no stop on stock profit at every cut-off from 1% to 4% (2.63 to 2.75 lakh), and at limits of 3, 4, 5 and no limit.
- It is not proven: over all signals it touched 34 trades, saved 0.46% on average (t 0.7) and helped 47% of them; the 90% range of the total gain is -19% to +52% of one position. It cost money in 2024 and 2026.
- Adding a 7% emergency stop leaves 2,71,683 and a worst trade of -7,933.

Scripts and features: `outputs/r118_results_search/` in the main checkout (not tracked).
