# R135 | Post-cutoff Historify replay of frozen R133
Issue #872, 23 December 2026. Research only. Keep R133 frozen. Six trades cannot establish annual profitability or drawdown safety.

The lock in backtest/r135/FREEZE.md predates the outcome replay. Signals, tiers, order priority, rejection rules and risk settings were fixed at R133 (#870). Date and coverage metadata were known. The original screen ended December 11. The following eight NSE sessions were excluded from that screen. This is a retrospective holdout, with no orders or broker fill evidence.

## Results on INR 500,000

| December | Short | Shares | Average sale | Net INR |
|---|---|---:|---:|---:|
|14|POWERINDIA|8|30651.82|-1709.73|
|15|BHARATFORG|129|1936.14|-3851.40|
|16|No signal||||
|17|PATANJALI|3866|321.40|28468.96|
|18|POWERINDIA|7|31905.56|-284.58|
|21|WAAREEENER|596|2087.37|45873.41|
|22|ADANIPORTS|137|1810.48|-1484.24|
|23|No signal||||

Net INR 67,012.42 (+13.40%), ending INR 567,012.42. Two wins, four losses, no longs and no residual shares. Worst closed-equity drawdown INR 5,561.13 (1.11%). Removing both winners leaves a loss of INR 7,329.95. The two wins came from the largest notional tier (INR 1.25 million each). No annualization. The long leg has no holdout evidence.

| Adverse bp per side | Modeled charges INR | Embedded slippage INR | Net INR |
|---:|---:|---:|---:|
|10|1625.49|6837.37|67012.42|
|15|1625.09|10255.60|63900.96|
|20|1624.72|13674.13|60482.80|

## Verification and limits

Reconstructed 138 of 138 January through December 11 decisions (date, symbol, side, stage and tier) before scoring the holdout. Used archived features through December 11 and current Historify NSE minutes from December 14, with prior NIFTY daily trend. Prior session roster was 315. All eight new sessions had 210 continuous symbols and complete opening 15 minutes. Eligible daily counts were 49, 49, 39, 38, 39, 47, 27 and 30. December 23 had only 346-362 minutes per symbol at extraction. Only the opening window matters that day. A narrower universe can change both ranking and sector peers. No assumption that missing stocks would have generated the same picks.

Verified all selected execution tapes through 15:14 IST, no duplicate minutes. Independently replayed sequential fills against the frozen vector engine at each cost level, comparing net, quantity, fees, exit trigger and residual. Trades use minute OHLC mean with adverse fills, 2.5% participation, non-flat minutes, five-minute entry window and next-minute protective exits. No quotes, queue simulation or actual short availability. The 26% margin proxy may differ from broker requirements. Keep collecting prospective evidence with unchanged rules.

## Reproduce

Use the R133 commit and exact ledger hash in FREEZE.md. Pass local private artifacts and an empty output directory to Python 3.12 with pandas, numpy, duckdb and pyarrow.

    python backtest/r135/replay.py R133_DATA R133_SOURCE OUTPUT OPENALGO_ROOT R127_FEATURES

R133_SOURCE is the pinned backtest/r133 directory. R133_DATA contains risk4.csv and original.csv. R127_FEATURES contains 2025 and 2026 parquet files from the original extract. OPENALGO_ROOT provides both Historify databases and the archived daily index. The current DB can backfill, so later runs may differ. Use sessions.csv to check coverage and ledger10.csv for the baseline. Exit minute is the start of liquidation measured from IST midnight. No market data is committed.
