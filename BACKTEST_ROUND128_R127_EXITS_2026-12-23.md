# R128 | R127 intraday exit study (#859)

**One retrospective scenario exceeded 30% in 2021-25 and partial 2026. The result fails execution sensitivity checks. Keep in research.**

Both candidates use INR 5 lakh and target 2.5x gross exposure on the broader list. Slippage is 10 bp per side. A uses a 1.5% stop, 8% target, 14:30 cover and 2.5% minute participation. B uses 3%, 4%, 14:55 and 5% participation respectively. Times are IST.

| Year | Trades | A net INR | A ROI | B ROI |
|---|---:|---:|---:|---:|
|2021|73|462,833|92.57%|132.00%|
|2022|61|285,699|57.14%|48.15%|
|2023|71|300,114|60.02%|55.12%|
|2024|127|351,939|70.39%|98.10%|
|2025|106|151,572|30.31%|35.09%|
|2026 partial|99|180,411|36.08%|2.16%|

A had two partially filled entries, zero outstanding exits, 50.09% wins, INR 316,364 modeled charges and INR 1,732,567 net. Worst within-year closed drawdown was 38.59%. Largest loss INR 65,276 on IRFC, 24 Jan 2024. B had 42.08% drawdown. For comparison the original 15:10 timed exit at B's size and participation left 10 incomplete exits. Five 5% participation scenarios and one 2.5% scenario cleared the five completed years. Only A also cleared partial 2026.

## Why reject live deployment

- A exceeded the 2025 threshold by only INR 1,572. Removing its best 2025 trade lowers ROI to 11.37%. Changing participation to 5% drops the weakest year to 14.16%. HYUNDAI on 28 Feb 2025 alone swings by INR 74,182 as the modeled entry changes the stop trigger.
- At 15 bp each way A's weakest completed year falls to 3.34%, partial 2026 to 11.13%. No screened rule cleared the hurdle at 15 bp.
- On the prior futures activity list the best eligible minimum was 26.54% (2.5% stop, 10% target, 15:05 cover, 5% participation, INR 5 lakh at 2.5x). With 2x exposure the best broader minimum was 27.25%. Leverage materially contributes to the result.
- A separate sequential implementation checked quantity, cover start, full closure and net to one paisa for A, B and three comparisons. It shares the minute data and signals. It cannot confirm exchange fills. This is a historical simulation only.

## Method and limits

Use frozen R127 selections from #858 (fe99cdf24), short the highest opening turnover qualifying gap reversal. 537 broader picks through 11 Dec 2026 and 427 reranked with prior-session futures activity through 13 Nov 2026. The latter is a tradability proxy. Actual short permissions, order books and historical margin files unavailable. Kite 2021-23 and Historify 2024-26 minute archives have different coverage and survivor bias. Signal prices and opening turnover were checked against raw bars. The prior reference and ranking come from R127.

Each calendar year starts with the stated capital. Use integer shares sized at the 09:19 close, capped by 1% of opening five-minute turnover. Work the short 09:21-09:25, cancel remaining size. Stops and targets activate at 09:26 from the actual modeled average sale. After either touch, cover from the next minute, so simultaneous touches have identical treatment. A scheduled exit starts at the designated time if earlier. Continue through 15:14. Reject any leftover position even though grid P&L marks residuals at 110% of 15:10 open. Reject if estimated equity at the adverse high falls below 26% of target notional. This is a conservative screen, not a broker simulation. Stops can slip substantially.

Fill proxy is the mean of minute OHLC with adverse slippage on each side. Cap fills at 5% or 2.5% of reported minute volume, no fills on flat bars. This uses realized minute data to estimate fills, without assuming access to it when submitting. Per slice use [Zerodha-style charges](https://zerodha.com/charges/), brokerage lower of INR 20 and 0.03%, 0.025% sell tax, 0.003% buy stamp duty, 0.0031701% exchange and regulatory allowance, 18% GST on brokerage and allowance. One schedule applied across years. No income tax.

2,002 initial stop/target/time combinations and 228 additional afternoon variants. Disabled or 0.5-8% stops, disabled or 0.5-12% targets, 10:00 to 15:10 IST. Four capital/exposure settings (3, 5, 10 lakh at 2x and 5 lakh at 2.5x), two universes and four cost/liquidity settings. 71,360 scenario rows with repeated signals. Rankings are retrospective, including refinement after inspecting outcomes. No fresh holdout or assurance of future performance.

## Reproduction

Use Python with DuckDB, pandas, NumPy and PyArrow. ROOT points to the local OpenAlgo data checkout. SOURCE holds private R127 study outputs and OUT is a fresh private directory. Do not commit either data directory.

    python backtest/r128/exits.py ROOT SOURCE OUT prepare
    python backtest/r128/exits.py ROOT SOURCE OUT
    python backtest/r128/verify.py OUT

Grid end and ledger exit_min are minutes since 09:15, with exit_min indicating the start of covering. Zero disables a stop or target. Floor is minimum annual ROI through 2025, train covers 2021-23, dd is worst within-year closed-equity drawdown, low is the adverse equity estimate. Only ok rows pass both execution checks.
