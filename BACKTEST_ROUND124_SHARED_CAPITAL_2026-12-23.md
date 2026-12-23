# R124 | Can multiple entries earn more on ₹20,000?

[Issue #851](https://github.com/sonawanedhiraj/openalgo/issues/851) · 23 December 2026 · Historical research only

**Keep the one-trade limit for the R123 paper experiment.** The best full-sample alternative earned ₹212 more over nearly three years at 5 basis points (bp) per side. Its closed-trade drawdown increased by ₹197. In 2025 the extra positions reduced net profit by ₹72. None of the 119 policies was profitable in every year at 10 bp under either coverage assumption. No trading changes are proposed.

## Results on the original prior-close definition

All amounts below are net rupees after modeled fees and adverse execution. Trades and maximum drawdown are for 5 bp per leg. Counts change when costs deplete available capital. Annual samples run from January 2024 through December 11, 2026 with incomplete 2026 data.

| Policy | Trades | 2024 | 2025 | 2026* | Total at 5 bp | Drawdown | Total at 10 bp |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original morning winner, shared-equity sizing | 299 | 7,761 | 3,454 | 7,798 | 19,013 | 7,616 | 4,603 |
| Up to three morning shorts, ₹500 pooled risk | 377 | 7,812 | 3,382 | 8,031 | 19,225 | 7,813 | 4,695 |
| Two equal allocations, ₹250 risk each | 463 | 3,115 | 2,618 | 2,085 | 7,818 | 7,060 | −3,578 |
| Use spare capital, up to ₹500 risk each, two positions | 465 | 6,961 | 5,493 | 6,144 | 18,598 | 11,712 | −2,419 |
| Wait for first exit then allow one later winner | 402 | 5,242 | −942 | 481 | 4,780 | 13,788 | −14,918 |

*The primary 09:30 filter had 148 usable sessions in 2026. September–November had too few complete prior sessions. Totals use unrounded inputs.*

### What the extra trades contributed

The three-position variant first requires the top-ranked reversal to be a short. It gives that entry priority and allocates only the remaining margin and planned stop budget to the next two shorts. In practice it opened a second trade on 74 days and a third on four days. Median additional quantity was two shares. Peak aggregate entry exposure was ₹95,449 and peak planned stop risk was ₹500. Additional gross ₹532.95 less ₹165.46 charges and ₹155.64 slippage produced ₹211.84, about ₹2.72 per added trade. The third positions contributed ₹3.77 in total. At 5 bp, allowing two, three, four or six slots earned ₹19,193, ₹19,225, ₹19,211 and ₹19,199 respectively.

The extra positions improved nine months, reduced twenty and left seven unchanged, including inactive months. A paired 10,000-draw resample of 36 calendar-month differences gave a descriptive 95% interval of −₹675 to +₹1,260. Selection among many policies and dependence across months limit inference. This is weak evidence for an improvement. At 10 bp the gain shrank to ₹92 and 2025 lost ₹2,773. At 15 bp the three-position policy lost ₹9,949. Filling spare capital with up to ₹500 of risk per position increased drawdown and underperformed at 5 bp.

For the sequential two-entry test the second legs lost ₹1,354 gross plus ₹6,320 in fees and ₹6,558 in slippage. Their net was −₹14,231. The policy also resized later first trades as equity changed. Sequencing does free margin, but those later signals had negative gross results over the sample.

### Selection, coverage and limitations

The design was recorded at bea4d80a9 before replay. The initial 91 policies include the baseline. Another 28 exploratory policies test spare cash at higher risk and rescanning only after an opening fill. The 2024 leader among the original multi-trade policies at 5 bp selected up to three shorts even if a long ranked first. It earned ₹7,883 in development, lost ₹1,449 in 2025 and earned ₹10,554 in partial 2026. Its pooled result of ₹16,988 trailed the matched baseline. The stronger ₹19,225 result was identified after inspecting all years. R123 had already examined this window. There is no fresh holdout.

The source is the same 66,937,092 regular-session NSE minute bars extracted read-only from the December 12 Historify pre-restore snapshot for R123. Data span 731 dates. The stock universe reflects data availability. Sparse final minutes materially affect prior-day qualification. Using the 15:14 prior close and ending prior ATR history there instead of 15:29 restored coverage. The three-position policy then earned ₹23,440 versus ₹23,099 for one entry at 5 bp, a ₹341 improvement, but again reduced 2025 profit. Of 4,672 ranked short paths in the original run and 5,539 in the alternate run, seven in each lacked complete execution data. No next-ranked substitution for those paths. These counts overlap across scans. The same-window NIFTY price-only move was +19.2% in Historify. Buy-and-hold exposure differs from this intraday short book.

## Execution and risk model

- At 09:30 IST, and optionally 09:45, 10:00, 10:30, 11:30 and 13:30, require 50 eligible peers, complete bars so far, a complete prior session, ₹100 minimum price, ₹10 crore turnover proxy and opening gap magnitude at most 15%. Require 10 valid same-time volume readings out of the previous 20 sessions. Rank absolute session return relative to the median. Require at least one percentage point relative movement, an opposite opening gap of at least 1% and at least 3× median same-time cumulative volume. Both sides are ranked. Only shorts are executed.
- Fill at the open one minute after decision. Use a stop distance of max(₹1, 1.5 × five-minute Wilder ATR14) seeded from the preceding 70 minutes of the prior session. Cover at 2R profit, the gap-aware stop, or the 15:10 open. A stop takes precedence on an ambiguous minute. Timed variants exit after 30 or 60 minutes if earlier. No same-symbol reuse. An exit frees its slot only before a later entry minute.
- Start each run with ₹20,000, no deposits, no reinvestment above ₹20,000. At every entry use the lesser of ₹20,000 and realized equity, subtract locked margin and reserves. Margin uses 5× leverage and a 15 bp entry allowance. Reserve planned stop risk plus 0.5% of price plus risk, per share, for costs. Reserves are released on exit. Actual losses and costs are booked once. Integer sizing can leave tiny allocations. The baseline without these reserves exactly reproduced R123's 299 trades and ₹19,040.75 at 5 bp. The matched cash baseline earned ₹19,012.83.
- The 5× constraint is a modeled initial margin rule. Intraday margin changes, delivery obligations, stock-specific restrictions, spread, market depth, fees for forced exits, rejected shorts and margin calls are not simulated. Drawdown uses realized fills in exit order, excluding open losses. Stops cannot guarantee a loss ceiling. The adverse price allowance is charged on both legs and does not alter the stop path.
- Apply the [Zerodha equity intraday schedule](https://zerodha.com/charges/) uniformly. Brokerage is the lesser of ₹20 or 0.03% per leg, exchange 0.00307%, SEBI 0.0001%, IPFT 0.0000001%, GST 18% on those fees, STT 0.025% on sells, stamp duty 0.003% on buys. A 47-share short at ₹1,138.95 covered at ₹1,137.20 earned ₹82.25 gross. At 10 bp, ₹106.98 slippage and ₹56.85 fees left −₹81.58.

## Reproduction

Use Python 3.12, DuckDB 1.5.2, NumPy, pandas and PyArrow. Use separate private directories outside Git. BASE can reuse the R123 Historify bars. DB denotes the snapshot file. No broker connection is used.

```text
python backtest/r124/prepare.py DB BASE
python backtest/r124/build.py BASE CACHE
python backtest/r124/portfolio.py CACHE RESULTS
python backtest/r124/review.py CACHE RESULTS
python backtest/r124/test_portfolio.py
```

In grid.csv, cut 375 uses the 15:29 close and 360 uses the 15:14 proxy. cap is the daily maximum, slots the concurrent limit and limit 355 means hold up to 15:10. winner with cap 1 is the morning baseline. Otherwise winner requires the top reversal to be short at each scan, while short selects the strongest unused short. open and repeat indicate one or six scans. gate requires a short winner, short ignores the long ranks. after_open requires a filled opening winner before rescanning. equal divides margin and risk, pool gives priority to higher ranks, higher divides margin with ₹500 per position, spare gives priority with ₹500 per position. The last two can exceed ₹500 concurrent risk. extra is net on all trades after the first per day. Incremental profit relative to baseline can differ due to resizing and different traded days. The monthly and incremental files compare baseline, 2024 selection (train), full-sample selection (pooled), one sequential follow-up and spare capital with two slots.
