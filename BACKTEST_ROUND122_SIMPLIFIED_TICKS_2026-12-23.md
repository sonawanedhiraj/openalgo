# R122 | Simplified Engine after charges and slippage

23 December 2026 · [Issue #847](https://github.com/sonawanedhiraj/openalgo/issues/847) · Follow-up to [#578](https://github.com/sonawanedhiraj/openalgo/issues/578) and [#845](https://github.com/sonawanedhiraj/openalgo/issues/845)

**Verdict — insufficient evidence for deployment.** Of 768 full-session tick scenarios, 157 had at least 30 trades. None of those 157 made money at either 5 or 10 basis points (bp) per side. At 2 bp only three did. Every positive 10 bp result had fewer than 30 trades. No scenario made money in both chronological halves at 10 bp. Keep the 11 a.m. filter off. No engine or order settings were changed.

## What drove the result

The original signal earned about ₹22 gross per closed trade across 585 sandbox trades. Recorded charges averaged ₹77. At the original quantities the strategy needed about ₹55 more gross per trade just to cover the journal's charges. At 10 bp per side, the independent model needs about ₹226 more per trade to break even. Eliminating some losing hours reduced the amount lost but left negative expectancy.

The best-looking capital-constrained rule took only the first available short, held it until 15:14 IST and skipped overlapping trades. On eight recent trades it earned ₹4,952 gross. Charges of ₹542 and slippage of ₹1,200 left ₹3,210. The first four sessions contributed ₹3,226 and the last five lost ₹16. Removing the best day left ₹1,410. A day sign-flip comparison matched or beat it about 15% of the time before accounting for the large search. On the older 83-trade sample the same rule lost ₹13,772. Its older break-even slippage was only 0.18 bp per leg. The recent gain depended on which shorts were selected.

## Like-for-like tick replay

Net rupees after modeled charges. Column headings give adverse slippage per leg. One bp is 0.01%. Rows use original quantities and permit overlap unless marked one slot. Different counts imply different exposure. Comparing total losses alone can reward trading less.

| Entry and exit | Trades | 0 bp | 2 bp | 5 bp | 10 bp |
|---|---:|---:|---:|---:|---:|
| Recorded fills and exits | 47 | −4,342 | −5,929 | −8,310 | −12,277 |
| Skip 11:00–12:00, recorded exits | 38 | −3,532 | −4,852 | −6,832 | −10,131 |
| Hold to 15:20 | 47 | −2,119 | −3,705 | −6,084 | −10,049 |
| Skip 11:00–13:00, hold to 15:20 (#578) | 30 | −4,646 | −5,653 | −7,163 | −9,681 |
| Trail 0.5% from peak | 47 | −6,083 | −7,670 | −10,050 | −14,018 |
| Stop 0.5%, target 1% | 47 | −755 | −2,342 | −4,721 | −8,687 |
| Wait 5 min, stop 0.5%, target 1.5% | 46 | +3,359 | +1,808 | −518 | −4,395 |
| Same delayed rule, one slot | 18 | −763 | −1,349 | −2,228 | −3,693 |
| Shorts to 15:14 | 21 | +1,488 | +771 | −305 | −2,098 |
| Shorts to 15:14, one slot | 8 | +4,410 | +4,170 | +3,810 | +3,210 |
| Shorts to 15:20, one slot | 8 | +3,877 | +3,637 | +3,277 | +2,677 |

The 46-trade delayed rule had the highest 10 bp net among tick scenarios with at least 30 trades. It broke even near 4.33 bp per side and lost ₹4,691 in the later half alone at 10 bp. The one-slot variant lost even at zero slippage. #578's skip-midday plus hold result failed to repeat even with zero slippage. At 10 bp skipping midday reduced the loss versus holding all entries by ₹368 but worsened the loss per trade from ₹214 to ₹323.

## Independent checks on the conclusion

- **Journal, June 1–December 22.** 585 completed trades across 114 sessions, excluding 32 test-cleanup rows and 14 unresolved entries. Gross ₹12,900.22 less ₹44,804.75 in stored charges gives −₹31,904.53. Repricing the same trades using the fee model below gives −₹31,455 before slippage and −₹132,135 at 10 bp. The 11 a.m. exclusion leaves 434 trades and −₹88,209 at 10 bp. None of 18 journal scenarios passed at 10 bp. The previous 57% headline included cleanup rows.
- **Older minute bars, June 1–November 13.** R79 has 511 matched closed entries across 100 sessions. Use the 15:14 open because only 202 trades have a 15:20 bar. All 134 scenarios lost at 10 bp. Shorts to 15:14 with one slot earned ₹252 before slippage, then lost ₹2,553 at 2 bp and ₹6,760 at 5 bp. The five-minute delay with a 0.5% stop and 1.5% target lost ₹104,665 over 499 entries at 10 bp. Bar execution differs from tick execution. The best older 5 bp result (before 11, hold 120 minutes) earned ₹2,801 across 110 trades but lost ₹5,920 on 14 recent tick trades.
- **Partial sessions.** For each time horizon include every path complete to that deadline. Across all original entries, 5, 15, 30 and 60 minutes gave 59, 58, 54 and 52 trades with 10 bp losses of ₹15,428, ₹11,764, ₹9,885 and ₹10,246. None of the 72 sensitivity rows with at least 30 trades was positive at 10 bp.
- **Manual check.** A short in the tick cohort earned ₹88.50 gross. Adverse fills on both legs reduced this to ₹35.07. Brokerage, levies and taxes of ₹28.40 left ₹6.67. The independent verification script checks every closed journal gross and recomputes aggregate leg costs to ₹0.01.

## Data and execution assumptions

The extractor matched 694,752 post-fill tick records through 15:21 to 60 entries on 11 dates from November 23 through December 22. It ignores malformed JSON records, combines identical timestamps and discards 27 conflicting timestamp groups. Tick times and journal wall-clock times are IST. Full paths require a tick at or after 15:20 and no gap over 60 seconds including the first wait. December 18 had a gap of about one hour affecting six trades, including ₹3,130 of recorded net gains. December 22 ended early with seven entries including four unresolved exits. This leaves 47 paired trades on nine days. Exclusions can materially affect the results. The 30-day retention setting limits the available history.

The universe is recorded sandbox fills. These experiments cannot reconstruct rejected signals, replacement orders, scanner changes or feedback from earlier exits. Timed exits use the first tick at or after the deadline capped at 15:20. Stops and targets trigger on observed last prices and execute at the next distinct tick, including gaps. Price thresholds use the unadjusted reference fill. Delays of 60 and 300 seconds observe the first eligible tick then enter on the next tick before 15:10. Confirmation and pullback require at least 10 bp movement with or against the original direction. No price path is interpolated. A 15:20 exit is a research comparison subject to operational constraints such as #517.

The entry families include all, long, short, before 11, after or at 13, skipping 11–12 or 11–13, side-specific 11–13 exclusions, and six delayed rules. Exits include 5/15/30/60/120 minutes, 15:14, 15:20, stops at 25/50/100 bp, targets at one to three times each stop, trails of the same width and breakeven after one risk unit. Recorded exits apply only to unchanged fill times. Older bars use the next eligible minute open, cap at 15:14 and execute threshold exits at the next open after a completed bar touches either threshold. The 992 rows overlap and do not represent independent trials.

The one-slot model accepts the earliest eligible trade while flat, rejects simultaneous reuse and caps original quantity at ₹100,000 notional with a 15 bp price allowance. This uses the configured ₹20,000 × 5 buying power in place of the registry's generic capital. It does not compound, model broker liquidations or reserve fees as margin. Unrestricted rows are signal diagnostics. The comparator is the same recorded entries and exits. No index-relative return is inferred from varying intraday exposure.

The [Zerodha intraday schedule](https://zerodha.com/charges/) is applied consistently across dates. Each leg uses the lesser of ₹20 and 0.03%, NSE 0.00307%, SEBI ₹10 per crore, IPFT ₹0.01 per crore, GST 18% on brokerage and these fees, STT 0.025% on sells and stamp duty 0.003% on buys. No contract-note rounding or forced square-off fees. The journal uses different estimates (see #783). Slippage worsens both legs by 0/1/2/5/10/15 bp, then fees are recomputed. The 10 bp assumption follows the registry stock protocol. It is a stress scenario, not a measured spread. Last trades do not establish executable depth.

## Reading the files

Run the following in a research checkout with Python 3.12, DuckDB 1.5.2 and NumPy 2.4.4. Use a new private cache outside Git. ROOT points to the local OpenAlgo data directory containing db and tick_logs. The frozen run needs the December 23 snapshot and R79 archive.

```text
python backtest/r122/extract.py ROOT CACHE
python backtest/r122/bars.py CACHE ROOT/backtest/r79_signal_outcome/data/bars
python backtest/r122/replay.py CACHE RESULTS
python backtest/r122/verify.py CACHE RESULTS
```

In grid.csv, paired means full tick paths, available means horizon-specific coverage, bars is the earlier minute sample and journal keeps reported exits. one_slot=1 limits concurrency. Net columns are rupees. Threshold labels are bp, delay labels are seconds. Negative break_even_bp means a loss before slippage. The estimate uses the first bp of cost. win10 is a fraction. Other diagnostics use 10 bp, including chronological half totals, best-day and best-trade removal, end-of-day peak-to-trough drawdown, monthly totals and a 30–70% split sweep. placebo10 is the one-sided fraction of 2,000 seeded daily net sign flips matching or beating the observed total with a plus-one correction. It is descriptive, assumes day symmetry and does not adjust for searching many rules. Daily rows number the nine paired sessions in chronological order. Coverage lists one row per matched entry.

The study is exploratory. The historical cross-check is disjoint from the tick window but earlier studies already examined it. A credible new candidate would need frozen rules, measured execution costs and at least six months of fresh tick coverage under the registry protocol. No rule here qualifies for promotion.
