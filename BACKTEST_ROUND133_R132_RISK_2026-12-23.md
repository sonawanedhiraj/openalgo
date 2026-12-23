# R133 | Position risk and confirmation for R132 (#869)

**Research only.** Historical loss reduction with at least 50% every full year was possible at 10 bp per side. The rule selected on earlier years failed later. The retrospective candidate failed the hurdle at 12 bp. No live changes.

## Protocol

Freeze 706 stock/date/side/size decisions from the exploratory R132 pair (#868), including its priority for R129. INR 500,000 reset each January, no replacement trades. Require lower total losing-trade magnitude and largest loss than R132, annual net ROI at least 50%, worst within-year closed drawdown below 20%, complete exits and modeled 26% margin reserve. See PLAN.md committed before scoring.

The initial sweep contained 4,126 rows including baseline and equivalent settings. Cap INR 250k-1,250k or intended stop risk 1-6%, by side or size. Test 1/3/5/10 extra minutes before entry, requiring follow-through, volume-weighted price, breakout or no adverse move over 0.3%. Skip or halve on failure. Of 52 qualifying training rows, the lowest 2021-23 drawdown selected a 10-minute wait, below-VWAP close and INR 1m cap on largest shorts. It returned only 30.70% in 2024 and left 1,968 ITI shares unclosed on 7 Jan 2025. Reject. Invalid grid rows include diagnostic marks of 10% adverse for residual shares, not executable exits.

Further exploratory tests used the existing one-minute pause (68 settings) and monitored partial fills during entry (560 settings). The reference 4% candidate balances worst loss against the smallest return across 2%, 2.5% and 5% participation at base cost. Selection followed inspection of the full history including October 2026. None of these results are untouched validation.

## Reference rule

- For original INR 1,250,000 shorts only, skip if the completed 09:20 minute closes more than 0.30% above the 09:19 close. 33 skipped. No stock substitution.
- Keep R132 sizing up to INR 1,250,000, subject to INR 20,000 divided by stop distance. Thus 1.5% stops retain their original tiers and 3% trailing-stop longs are capped near INR 666,667. Size whole shares using the original signal close.
- Work entries from 09:21 or 09:31 for five minutes. At each completed minute during entry, if price has moved 1% or more against the average filled price, cancel the rest and start liquidating next minute. 46 early exits. Otherwise use R132 stops, targets and trailing exits, time exit starting 14:30, work through 15:14 IST. No remaining shares in the reference run.
- 4% is planned risk. 34 trades lost over INR 20,000. The worst loss, PERSISTENT on 27 Oct 2021, was INR 32,598 (6.52%). Liquidity, execution lag and gaps can exceed the intended risk.

## Net results

|Year|R132 ROI|R133 ROI|R133 net INR|Trades|R133 DD|
|---|---:|---:|---:|---:|---:|
|2021|77.81%|71.42%|357,096|90|11.14%|
|2022|57.99%|55.19%|275,965|89|17.46%|
|2023|69.68%|53.32%|266,599|88|19.06%|
|2024|82.67%|95.73%|478,670|143|11.09%|
|2025|80.63%|69.35%|346,768|134|16.37%|
|2026 through Dec 11|79.14%|76.23%|381,149|129|11.86%|

Cumulative net decreased from INR 2,239,602 to 2,106,248. Charges INR 205,522. Aggregate losses decreased from INR 3,343,969 to 2,766,848, positive months from 52 to 49 out of 72 including partial December. Worst month improved from -54,732 to -52,846. October 2026 went from -38,285 to +4,321 after skipping INFY and DRREDDY. TVSMOTOR still lost 18,800. Removing the biggest winner in 2023 reduces return to 30.33%.

|Setting|Minimum annual ROI|Worst DD|Worst loss INR|Total net INR|
|---|---:|---:|---:|---:|
|R132|57.99%|19.89%|65,276|2,239,602|
|Short cap 1m only|52.32%|17.52%|53,864|1,973,218|
|Short cap 1m and confirmation|53.02%|17.42%|53,864|1,949,341|
|Confirmation and entry protection, 3.5% risk|50.12%|18.18%|30,428|1,954,778|
|Same, 4%|53.32%|19.06%|32,598|2,106,248|
|Same, 5%|54.87%|19.06%|35,324|2,154,493|

## Execution stress for 4% risk

|Slippage per side|Minute participation|Minimum full-year ROI|Worst DD|
|---|---:|---:|---:|
|10 bp|2%|52.17%|19.15%|
|10 bp|2.5%|53.32%|19.06%|
|10 bp|5%|53.57%|19.00%|
|12 bp|2.5%|48.83%|20.61%|
|15 bp|2.5%|43.86%|21.85%|
|15 bp|5%|42.32%|22.93%|

Mean OHLC plus adverse slippage, no flat-bar fills, per-minute quantity capped by realized volume. Apply uniform [Zerodha-style costs](https://zerodha.com/charges/) on every slice, min(INR 20, 0.03%) brokerage, 0.0031701% exchange/regulatory allowance, 18% GST on both, 0.025% sell tax, 0.003% buy stamp. No income tax. Minute bars cannot validate quotes or actual margin. R132 history and short availability limitations remain. No shortlisted configuration met all hurdles at 12 or 15 bp.

## Reproduction

Python with pandas, NumPy, DuckDB and PyArrow. ROOT is the local data checkout. Use R132 explore_combined.csv and fresh private OUT. Independent scalar fill replay shares the same Kite and Historify archive extracts and frozen picks. It checks all six reference ledgers at base settings plus both 3.5% and 4% across all stresses for quantity, exit timing, fees, residual and net within one paisa. Baseline P&L matched R132.

    python backtest/r133/prepare.py ROOT R132_LEDGER OUT
    python backtest/r133/study.py OUT
    python backtest/r133/buffer.py OUT
    python backtest/r133/guard.py OUT
    python backtest/r133/verify.py OUT
    python backtest/r133/stress.py OUT

risk4.csv includes skipped rows with zero quantity. Start is minutes from 09:15. Room in trade files is the signed adjustment to pre-trade equity for adverse movement and margin. Grid full excludes partial 2026, all includes it. Sensitivity includes base-qualified initial and guard rows plus all buffer settings. Multiple parameter rows can produce identical trades.
