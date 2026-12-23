# R125 | Buying options on the original Simplified Engine trades

[Issue #853](https://github.com/sonawanedhiraj/openalgo/issues/853) · 23 December 2026

**The stock win rate did not carry over to option profits.** In the fully paid ₹20,000 simulation, buying one near-month call for a long or put for a short lost ₹14,387 across 53 trades at a modeled 1.47% round-trip premium spread. Ending cash was ₹5,613. The no-spread simulation also lost money. These are separate runs on the original journal, independent of the later R123 gap-reversal experiment.

## Cash available at entry

No borrowing or deposits. Start with ₹20,000. Accept only a full historical lot if available cash covers the adverse entry premium, entry fees and an additional ₹100 buffer. Release proceeds after the exit minute. Exclude expiration-day entries. Use the recorded stock exit signal or 15:20 IST, whichever is earlier, and wait for the first qualifying same-contract minute through 15:29. An affordable entry with no subsequent price would halt the run. None halted. Changing the spread changes which entries are affordable.

| Total modeled spread | Filled | Net | Final cash |
|---|---:|---:|---:|
| 0% | 73 | −₹13,611 | ₹6,389 |
| 0.50% | 80 | −₹12,970 | ₹7,030 |
| 1.00% | 73 | −₹13,283 | ₹6,717 |
| 1.47% | 53 | −₹14,387 | ₹5,613 |
| 2.18% | 52 | −₹15,133 | ₹4,867 |

## Matched comparison without capital limits

The dashboard's 56.9% was 351 gross winners across 617 closed rows, including 32 test-cleanup records. Removing them leaves 585 closed trades and 60% gross winners. Fourteen unresolved journal entries lack a realized result. Of the 585, December accounted for 51 trades and the December monthly contract had not expired by the snapshot. Four additional dates had no matched contract. The 530 June–November eligible rows covered 104 sessions. Of these 470 had a timely buy and 442 had both qualifying prices. The omitted 88 can bias results.

On those 442 trades the stocks won 60.63% gross and lost ₹31,657 after recorded fees. The option legs won 54.98% gross and 49.55% net at the 1.47% spread. The median opening premium for one lot was ₹15,513. Taking every trade requires more capital than the funded account. These totals are diagnostic and must not be interpreted as losses on a ₹20,000 portfolio.

| One lot per matched signal | Trades | Gross | Fees | Spread cost | Net |
|---|---:|---:|---:|---:|---:|
| Calls | 223 | ₹10,846 | ₹20,889 | ₹64,498 | −₹74,541 |
| Puts | 219 | ₹15,232 | ₹17,278 | ₹43,163 | −₹45,209 |
| Combined | 442 | ₹26,078 | ₹38,166 | ₹107,661 | −₹119,749 |

The average net winner earned ₹1,263 and the average loser lost ₹1,777. With these payoffs, break-even requires about 58.5% net winners. The combined result was negative in five of six months. Without spread, fees of ₹38,246 still exceeded gross profit, leaving −₹12,167. At a 0.50% total spread the loss was ₹48,760. The primary analysis uses three minutes per execution. Requiring the immediate next bar gave 342 pairs and −₹132,949 at 1.47%. Allowing up to ten exit minutes gave 461 pairs and −₹108,795. The latter made ₹2,644 only if spread was zero.

## Evidence and limitations

- Historical prices came from the configured [Dhan expired-options data service](https://dhanhq.co/docs/v2/expired-options-data/). The local Dhan stock cache initially matched 20 journal trades at ATM on the same date and side. The Historify pre-restore snapshot's stock derivatives EOD table stopped in May 2026. The study used Dhan for minute prices and the project's NSE derivatives bhavcopy archive for listed expiries, strikes and historical lot sizes. The private cache contains 323,976 Dhan records across 891 rolling series files.
- Select the nearest listed strike to the actual stock entry fill, with ties to the lower strike. Use nearest monthly expiry, Dhan MONTH code 1 and the original stock direction. Dhan's rolling file has no explicit expiration date, so the near-month identity is inferred. Search ATM and targeted offsets through ±3. Require the exact numeric strike at both ends and a minute with at least one lot of volume. Avoid stitching different rolling ATM strikes. The primary comparison includes 13 expiry-day rows. Excluding these leaves 429 matched trades and a ₹127,611 loss at 1.47%.
- Use first qualifying minute open at or after the recorded signal, before the stock exit for buys. No pre-signal minute highs or lows. A minute's volume and opening print do not prove the price was executable for an order. No quotes, depth, market impact, partial fills or physical settlement are simulated. Underlying exit timing is preserved in the paired comparison. One after-hours journal exit cannot be matched on time. The separate entry-first simulation caps exit signals at 15:20, including this case.
- Spread values are scenarios applied half adversely to each leg as a fraction of premium. The 1.47% and 2.18% scenarios follow the repository's [R66 study](docs/research/strategy/simplified_engine/2026-09-18_r66_september_options_counterfactual.md). These are not measured quotes for this sample. The [Zerodha options schedule](https://zerodha.com/charges/) is applied uniformly for comparison with the equity strategy. Use ₹20 per executed order, 0.15% sell STT, 0.03553% NSE, 0.0001% SEBI, 0.0000001% IPFT, 18% GST on brokerage and transaction levies and 0.003% buy stamp duty. No contract-note rounding or broker square-off charges.
- Hand check at zero spread. Buying 175 units at ₹68.35 and selling at ₹63.15 loses ₹910 gross. Option buying changes premium exposure, volatility sensitivity and time decay. An equity win does not imply an option win. This study tests the existing exits, not new option-specific stop or profit targets.

## Reproduction

Use the project environment from the configured root with PYTHONPATH set to that root. Keep all input and result folders private and outside Git. JOURNAL is the R122 DuckDB journal export. BHAV is opt_bhav_2026.parquet. OPTIONS and ALT are options_history.duckdb and the R104 catalogue. The fetch step uses the configured Dhan data account and API quota. It requests historical prices only. Run a second fetch and replay after the first match to check missing or late exits.

```text
python backtest/r125/prepare.py CACHE JOURNAL BHAV OPTIONS ALT
python backtest/r125/fetch.py CACHE 2200
python backtest/r125/replay.py CACHE RESULTS
python backtest/r125/fetch.py CACHE 300
python backtest/r125/replay.py CACHE RESULTS
python backtest/r125/cash.py CACHE RESULTS
python backtest/r125/test_options.py
```

Use entry_first.csv for the cash result. In grid.csv, all, call and put are paired one-lot diagnostics. The funded rows in that file prefilter both entry and exit prices, so they can exclude an affordable trade using future information. They are sensitivity checks only. monthly.csv uses three minutes and 1.47%. coverage.csv reports full and paired stock outcomes. No live trading changes.
