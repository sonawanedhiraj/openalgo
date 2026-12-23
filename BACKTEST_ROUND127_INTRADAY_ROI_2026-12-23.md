# R127 | Intraday gap reversal, issue #857

**Research only. No verified annual floor above 30%.** The full-year pass depends on the available symbol list and fills. Do not promote to live trading.

| Year | Trades | Base net INR | Base ROI | 15 bp per side | Volume stress | Prior futures activity + volume stress |
|---|---:|---:|---:|---:|---:|---:|
|2021|73|871,804|87.18%|72.66%|80.97%|72.23%|
|2022|61|508,940|50.89%|38.74%|42.62%|48.81%|
|2023|71|786,634|78.66%|64.53%|58.16%|42.47%|
|2024|127|1,129,733|112.97%|87.71%|72.54%|-6.74%|
|2025|106|320,559|32.06%|10.94%|37.00%|36.65%|
|2026 partial|99|247,359|24.74%|4.97%|8.67%|-16.31%|

Base through 11 Dec 2026, futures screen through 13 Nov 2026. No annualization. Net excludes income tax. Base win rate 57.73%, charges INR 405,328, cumulative net INR 3,865,030 including partial year. Worst within-year peak to trough on closed trades was 40.62% in 2025. Removing the largest 2025 winner reduces that year's return to 13.98%.

## Trading rule

Weekdays only. Require a previous session quote, prior ten observed sessions' median turnover at least INR 100 crore, first five minutes complete with at least INR 20 crore turnover (minute close times volume), and 09:19 close at least INR 100. Opening price more than 1.5% but less than 6% above previous session's 15:10 minute close. First five minutes close more than 0.9% below open and within 7.5% of that previous price. Select highest opening five-minute turnover, symbol breaks ties. Skip 09:20. Short one cash stock at 09:21 open and buy back 15:10 open IST. No stop. No overnight position intended.

INR 10 lakh working capital, withdraw annual gains, carry losses, no replenishment. Integer shares based on signal price, 2x annual opening equity capped at 1% of opening turnover. Annual profit divided by original INR 10 lakh. Assume 10 bp adverse each side except as labeled. Apply a uniform [Zerodha-style schedule](https://zerodha.com/charges/) to all years, brokerage min(0.03%, INR 20) per order, STT 0.025% sell, stamp 0.003% buy, exchange/regulatory allowance 0.0031701% both, GST 18% on brokerage and allowance. Historical contract notes, bid/ask and broker permissions unavailable.

## Verification

Rebuilt from local NSE minute bars, Kite archive 2020 warmup through 2023 and Historify pre-restore snapshot 2024 onwards. No duplicate minute keys observed. Changing coverage and survivor bias remain. The archive and snapshot cover different periods and do not independently corroborate prices. Audit rereads raw bars for 537 base and 427 futures-screen trades, checking opening signals, turnover, quantity, fills and net to INR 0.01. It shares the selected symbols and previous prices with discovery. Example DMART 11 Jan 2021, 654 shares short at 3055 and cover at 2996.20 before slippage, fees 753.07, net 33,744.64.

154 entries and 360 exits exceed 5% of minute volume. Volume stress uses up to 5% of each non-flat minute's volume at its open over 09:21-09:25 and 14:55-15:14 with per-slice fees and 10 bp each way. This is a capacity approximation using realized volume. Four base exits still incomplete, residual marked 10% above 15:10 price as a penalty, not a real fill. Last column reranks only symbols with prior-session futures contracts traded, a tradability proxy. Zero residual exits there. Stress tests use fixed annual INR 20 lakh exposure target against INR 10 lakh each year independently. In 2024 the last column's adverse intraday equity estimate fell below 52% of initial capital, making continued margin availability doubtful.

## Selection and reproduction

120 combinations across ten patterns, three opening windows, two directions and one or three slots. None cleared all five years. Only six completed the full screen under a conservative reserve test (prior closed equity must cover 26% of target gross exposure). Best surviving 2021-23 minimum was spike_5_3_-1, then +4.52%, +53.31%, -9.27% in 2024-26. Screening compounds annually. Missing entry means no fill, missing 24 Feb 2021 exit incurs a modeled 10% adverse move. Neither exception affects the audited base trades.

96 follow-up gap variants explored after seeing results. The highest complete-year minimum used a 0.3% red candle and lost 3.92% in partial 2026. The table investigates the 0.9% version with positive partial-year results. Selection is retrospective, with no untouched validation period. No benchmark-relative claim.

Run from repo root with local archives, DuckDB, pandas, NumPy and PyArrow. Use a fresh private output directory outside Git.

    python backtest/r127/extract.py . OUT
    python backtest/r127/study.py OUT .
    python backtest/r127/audit.py . OUT
    python backtest/r127/audit.py . OUT fo_

Grid and explore contain screen results, failed gives first reserve failure year. Fixed contains annual withdrawal tests. Capacity files show stress percent, residual count and lowest estimated intraday change from starting capital. Monthly files show base and a separate five-minute exit diagnostic with single-order fees. No raw feeds committed.
