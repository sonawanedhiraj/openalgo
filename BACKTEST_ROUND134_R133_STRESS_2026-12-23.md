# R134 | Frozen R133 robustness audit

Issue #871, 23 December 2026. Research only. **Do not promote.** R133 passes the original retrospective screen. The 50% annual floor and 20% drawdown ceiling are fragile to selection and execution. Even a 30% annual floor fails in the first walk-forward test. R135 reports the separate post-cutoff holdout.

## Locked baseline

See backtest/r134/FREEZE.md for the commit, ledger SHA256 and preregistration. Both the original vector engine and a separate stress implementation matched the locked ledger on all eight execution fields within INR 0.001 or equivalent quantity tolerance for 706 decisions, 673 trades, 33 skips. Fixed INR 500,000, no compounding. Historical screen from 2021 through 11 December 2026. Each January resets equity for annual risk comparisons. Drawdowns use closed equity from running peak including opening cash, excluding unrealized excursions. Worst trade lost INR 32,598 despite INR 20,000 planned risk.

Net INR 2,106,248 after INR 205,522 modeled charges and INR 841,886 embedded adverse slippage. Profit factor 1.76. Positive months 49/72 (68.1%, including incomplete December), only 6/12 in 2023. No open residual, minimum modeled headroom INR 136,231. The 26% margin allowance plus adverse excursion is a proxy. No order book, borrow availability, actual broker invoices or tick sequence. Minute OHLC mean, 10 bp each way, 2.5% participation per non-flat bar. Frozen per-slice charges use capped brokerage, turnover costs, tax and buy/sell levies as implemented in R133. These are model assumptions throughout.

## Walk-forward (%)

|Test year|Frozen ROI|Frozen DD|Grid ROI|Grid DD|Extended ROI|Extended DD|
|---|---:|---:|---:|---:|---:|---:|
|2021|71.42|11.14|Training only||||
|2022|55.19|17.46|25.86|9.64|25.86|9.64|
|2023|53.32|19.06|42.32|15.87|42.32|15.87|
|2024|95.73|11.09|30.70|17.46|30.70|17.46|
|2025|69.35|16.37|68.83|15.37|52.72|16.27|
|2026 partial|76.23|11.86|65.97|13.78|57.02|14.31|

Expanding training starts in 2021 and stops before each test year. Require all training years at least 50% ROI, DD below 20%, no residual or margin breach, lower aggregate losses and worst loss than R132. Minimize worst annual DD, then worst loss, then maximize minimum ROI. All folds found qualifying candidates and closed flat. Original 4,126 risk configurations versus those plus 560 guard variants. Only one of four complete test years exceeded 50% in either family. The previously selected signals and risk search space benefited from hindsight. This tests risk selection conditional on those signals. No clean historical out-of-sample claim.

## Stress highlights

73 cases including controls. Minimum annual ROI and maximum annual DD are separate extrema including partial 2026. Exclusions are per year with skipped trades replaced by cash.

|Change|Min ROI %|Max DD %|
|---|---:|---:|
|Baseline|53.32|19.06|
|12 bp each side|48.83|20.61|
|15 bp|43.86|21.85|
|20 bp|14.47|27.38|
|25 bp|-0.47|32.80|
|1% participation|47.07|19.51|
|Double charges|48.33|19.85|
|3.5% planned risk|50.12|18.18|
|0.2% confirmation tolerance|24.25|22.51|
|0.75% entry loss guard|22.21|21.78|
|Remove best trade|30.33|28.30|
|Remove five best|-25.02|28.84|
|Remove best month|27.59|23.10|
|Remove best quarter|21.23|19.06|

All five alternate fixed stops missed 50%. Removing five winners made 2022, 2023 and 2025 negative. Removing ten top symbols each year produced a modeled margin breach. Shorts alone reached 25.68% DD, longs alone had a 0.84% worst annual return. At a one-minute extra entry delay there were 4,869 residual shares summed across dates and minimum headroom of minus INR 26,717. Combined 20 bp, 1.5% participation, one extra minute on entries and triggered exits, and 25% higher charges also failed to flatten. Reject scenarios with residual shares or negative headroom. Their continued paths and inherited 10% adverse residual marks are diagnostics only.

Prior NIFTY 20-session annualized realized volatility up to 12%, 12-20% and above 20% gave average net INR 3,658 / 3,109 / 1,485 across 309 / 268 / 96 trades. Both sides of prior 20-session trend were profitable. These are descriptive regime slices. A 10,000-run random sign control on gross outcomes keeping costs fixed had a 95th percentile of minus INR 183,801. It tests direction symmetry, without re-simulating exits or stock selection.

## Monte Carlo

10,000 paths per case, seed 133135. Circular blocks of consecutive completed trades sampled with replacement from the frozen history including partial 2026. Annual proxy 109 trades from mean 2021-25 frequency. Loss severity multiplies net losses and reduces modeled headroom by the added loss. Missed trades earn zero. Percentages below are conditional simulation frequencies. Paths continue after hypothetical shortfalls to expose tail risk.

|Case|5th ROI|Median ROI|ROI >50|Loss|95th DD|DD >=30|Margin breach|
|---|---:|---:|---:|---:|---:|---:|---:|
|Independent|3.31|66.54|66.28|4.01|30.09|5.04|1.66|
|5-trade blocks|7.32|65.27|66.24|3.08|28.08|3.63|1.12|
|10-trade blocks|11.59|67.12|68.78|2.23|26.24|2.67|0.61|
|20-trade blocks|10.60|67.33|68.08|2.27|24.03|1.46|0.26|
|Miss 10% at random|7.53|59.73|61.53|2.78|26.26|2.70|0.70|
|Miss 10% of winners|-1.69|50.95|51.24|5.65|30.06|5.03|1.60|
|25% larger losses|-13.96|44.22|44.08|10.83|39.36|14.02|5.18|
|Both winner misses and larger losses|-29.23|28.33|28.08|20.89|46.85|23.41|10.43|

Base 10-trade blocks reached 20% DD in 13.70% and 50% DD in 0.09%. With the combined stress these rose to 54.30% and 3.53%. Forcing the first 10/15/20 trades to be sampled losses yielded 8.09/28.60/64.58% margin failures. Permuting all 673 trades preserves profit by construction and gave 30.00% 95th percentile DD. Full-length 10-trade blocks gave 27.51%. These paths cannot capture missing regimes or correct selection bias.

## Selection bias

1,138 distinct valid monthly paths rounded to cents across the two families, 2021-25. All 252 half-year combinations of five training and five test blocks gave a 42.86% rate of the training Sharpe winner ranking at or below the test median (PBO diagnostic). Monthly unannualized Sharpe 0.524 vs expected maximum 0.221 from trial dispersion gave approximate deflated Sharpe probability 99.85%. Correlated trials, serial dependence, full-period validity filtering and excluded upstream searches limit this calculation. It cannot establish forward profitability. No rule changes based on this audit.

## Reproduction

Use Python 3.12, numpy, pandas, pyarrow, scipy and duckdb. DATA is the private R133 directory containing original.csv, risk4.csv and its two bars parquet files. SOURCE is backtest/r133 at the locked #870 commit. ROOT contains the index archive and pre-restore Historify database. Use an empty OUT directory.

    python backtest/r134/walk.py DATA SOURCE OUT
    python backtest/r134/distribution.py DATA SOURCE OUT
    python backtest/r134/stress.py DATA SOURCE OUT
    python backtest/r134/regimes.py DATA SOURCE OUT ROOT

walk.py writes private.npz for distribution.py. Keep the intermediate matrix and input data private. See annual.csv and sensitivity.csv for all changes, walk.csv for selection, mc.csv for tail frequencies, splits.csv for ranks and regimes.csv for breakdowns.
