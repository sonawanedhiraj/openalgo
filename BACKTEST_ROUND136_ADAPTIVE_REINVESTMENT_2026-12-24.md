# R136 | Adaptive reinvestment versus frozen R133

Issue #875. Research only. No deployment. Starting INR 500,000, 2021 through December 23, 2026. A capital ceiling improved exit feasibility in this replay. The highest returning completed adaptive case failed lower participation tests and stopped under modest execution stress. No robust 30% annual floor.

## Results

Wealth includes idle withdrawals at zero interest. All figures below use the same uninterrupted path. Total ROI and annualized growth use the original INR 500,000. Annual returns use opening total wealth including previous withdrawals. The fixed benchmark keeps earlier profits idle in the account. Its return on growing wealth differs from profit divided by a fresh INR 500,000 each January. Wealth DD uses closed equity from running peak including initial cash. Active DD compounds each decision's net return on trading cash before the decision, adjusting for payouts. Neither captures all intraday risk.

|Model|End lakh|Total ROI %|CAGR %|Wealth DD %|Active DD %|Fees lakh|Slippage lakh|
|---|---:|---:|---:|---:|---:|---:|---:|
|Fixed R133|26.73|434.65|32.40|11.14|11.14|2.07|8.49|
|Half monthly|54.26|985.12|49.05|13.96|22.33|4.67|20.59|
|Adaptive 10 lakh|36.79|635.79|39.67|12.96|21.52|3.29|14.12|
|Adaptive 20 lakh|55.43|1008.61|49.59|14.17|20.98|5.34|23.71|
|Adaptive 25 lakh|58.91|1078.17|51.12|14.17|20.99|5.88|26.27|
|Monthly 20 lakh|75.64|1412.71|57.57|21.18|22.99|6.28|28.20|

The last model has the largest terminal wealth among completed baseline paths. Its wealth fell 21.18% from peak and it failed the 2% participation test. The half model finished with 25.73 lakh cash plus 28.53 lakh paid out. Adaptive 25 finished with 26.90 lakh cash plus 32.01 lakh paid out. Unsettled December profits remain in cash until month end. Adaptive 25 had 26 partial entries, all positions closed and a maximum absolute wealth decline of INR 586,732. Different peaks can produce the largest percentage and rupee declines.

|Year|Fixed end lakh|Half end lakh|Monthly 20 end lakh|Adaptive 25 end lakh|Adaptive ROI %|Adaptive annual DD %|
|---|---:|---:|---:|---:|---:|---:|
|2021|8.57|8.95|9.63|9.23|84.60|11.34|
|2022|11.33|12.94|16.33|13.85|50.08|13.87|
|2023|14.00|16.67|24.24|17.65|27.38|14.17|
|2024|18.78|26.34|43.70|31.77|80.03|9.70|
|2025|22.25|35.89|56.34|40.17|26.44|13.78|
|2026 partial|26.73|54.26|75.64|58.91|46.67|7.76|

## Failures and stress

Daily and monthly full compounding first left 15,010 and 15,493 PAYTM shares respectively on February 8, 2024. Quarterly and uncapped adaptive left 375 and 137 AFCONS shares on December 12, 2024. Annual left 481 BLS shares on May 16, 2025. These paths stop at failure without invented liquidation profits. A residual means the model could not exit by 15:14 IST. It does not establish what a broker would have executed later.

The additional sizing ceilings of 6, 8, 10, 12, 15, 20, 25 and 30 lakh are exploratory after seeing the failures. They cap next month's sizing capital, with excess withdrawn. Positions can use leverage. The 25 lakh adaptive ceiling was the highest-return completed adaptive case. At 2% participation it left 91 AFCONS shares and at 1% it left 6,217 PAYTM shares. At 15 and 20 bp it paused from May 19, 2022, ending at 8.57 and 7.86 lakh. An extra minute of entry delay caused a pause from May 27, 2022. Paused accounts never resume without review. Half monthly reached 33.07 and 16.24 lakh at 15 and 20 bp, but failed at 1% participation. No model maintained over 30% every year with uninterrupted trading across stresses.

## Rules and evidence

* Fixed R133 signals and tier priority. No re-ranking or replacements. Sizing capital resets daily, monthly, quarterly or annually from available cash. Half monthly withdraws 50% of positive monthly net. Losses reduce available cash in full. No top-ups or interest. The incomplete final month has no artificial withdrawal.
* Adaptive risk budget is 3.5%, 2.5%, 1.5% of monthly sizing capital at prior total wealth drawdowns below 5%, 5 to below 10%, and 10 to below 15%. Pause at 15% or more until review. At completed month ends retain 100%, 50%, 0% of positive monthly net using the same first two thresholds. The adaptive_floor control continues at 1.5%. Non-adaptive risk is 4%. Tier notional is 0.5 times level times sizing capital, constrained by budget divided by stop distance. Actual losses can exceed planned risk.
* Original R133 adverse close guard and exit logic. Five entry minutes, whole shares limited to 2.5% of minute volume per non-flat minute. Executions use OHLC mean plus 10 bp adverse each way. Fees per slice use min(INR 20, 0.03% of turnover) plus 0.0031701% of turnover, both multiplied by 1.18, plus 0.025% sell or 0.003% buy. Slippage is embedded once. Frozen fee proxy, before income taxes. No order book, short availability or actual broker invoices. The margin check reserves 26% of the larger of budget and filled notional plus estimated adverse excursion. It cannot guarantee broker acceptance.
* 24 models times seven execution cases. Combined stress uses 20 bp, 1.5% participation and one extra minute entry delay. Historical tapes have 17 missing minutes across GODREJPROP, NATIONALUM and IOC. Missing minutes cannot fill or generate triggers. All 712 fixed decisions matched R133 plus R135 on quantity, entry, fee, net, liquidation start and residual. A separate vector replay checked 11,392 baseline decisions using recorded sizes and risk, plus wealth conservation. The six added R135 shorts come from a smaller 210-symbol universe. December 23 had a complete opening and incomplete afternoon with no signal. This previously examined period is not an unseen R136 test.
* Expanding selection diagnostic among capped adaptive shadow accounts started in 2021. Pick greatest prior wealth with prior DD below 15%, breaking ties toward lower ceilings. Test years 2022-26 selected 8/15/15/25/25 lakh, earning 36.71/29.59/63.52/26.44/46.67%. Separate test years inherit each account's history. Do not compound these across switches. The cap grid itself benefited from hindsight.
* Monte Carlo seed 136, 10,000 paths per model. Each path samples 72 circular blocks of ten consecutive signal decisions with replacement, one block per synthetic month. Approximate execution grid rounds sizing to nearest INR 50,000 with minimum INR 50,000. At baseline costs the 25 lakh adaptive case paused in 74.23% and failed execution or margin in 9.44% of paths. Median terminal wealth among nonfailed paths including pauses was 9.35 lakh. The 20 lakh adaptive case paused in 70.81%. Monthly 20 had 35.15% 95th percentile DD. Conditional diagnostics only. Reordering can place hard-to-exit trades after capital grows. A permanent pause mechanically limits drawdown and ends compounding.

## Reproduction

Use Python 3.12 with numpy, pandas and pyarrow. Private directories A and B contain frozen R133 (#870) and R135 (#874) original.csv and bars parquet files plus risk4.csv in A and ledger10.csv in B. Use an empty OUT directory.

    python backtest/r136/study.py A B OUT
    python backtest/r136/simulation.py A B OUT

The second command runs verify.py before the simulation. The results.csv file covers every scenario. Failed paths have no terminal return. Check pause_date even where fulfillment status is ok. Annual and ledger detail cover completed baseline paths only. Keep raw data local.
