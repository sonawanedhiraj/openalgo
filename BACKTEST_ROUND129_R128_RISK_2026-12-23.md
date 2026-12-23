# R129 | R128 position sizing (#861)

Research only. The broader simulation improved both risk measures and exceeded 30% in each full year. Prior-session futures eligibility and single-winner sensitivity prevent a reliable live conclusion.

|Year|R128 ROI|R129 ROI|R129 net INR|R129 drawdown|Positive months before / after|
|---|---:|---:|---:|---:|---:|
|2021|92.57%|39.21%|196,049|16.59%|9 / 9|
|2022|57.14%|35.59%|177,927|17.72%|8 / 8|
|2023|60.02%|44.24%|221,221|15.36%|6 / 8|
|2024|70.39%|62.33%|311,643|17.04%|8 / 7|
|2025|30.31%|46.78%|233,891|21.43%|7 / 8|
|2026 through Dec 11|36.08%|51.69%|258,472|14.46%|6 / 7|

Each year starts with INR 500,000. Returns use all starting capital. Drawdown uses within-year closed equity peaks including starting cash. December 2026 is incomplete. Profitable months rose from 38 to 40 of 60 full-year months and 44 to 47 of 72 observed months. Worst month improved from -22.68% to -14.17%. Net fell from INR 1,732,567 to INR 1,399,203 including partial 2026. R129 costs INR 170,795. In 2026 October, November and partial December still lost INR 42,695, 27,909 and 30,400 respectively.

## Rule

Keep #860 candidate A signals, 1.5% stop, 8% target and 14:30 IST time exit. Change only short exposure. From 09:15-09:19 use the sum of minute close times volume and the five-minute high divided by low minus one.

1. Below INR 50 crore turnover use INR 250,000 (164 trades).
2. Otherwise below 2.5% range use INR 500,000 (202 trades).
3. Otherwise use INR 1,250,000 (171 trades).

Round shares down using 09:19 close, capped at 1% opening turnover. Work entries 09:21-09:25. Monitor after entry window, cover from next minute after either touch or from 14:30, whichever comes first. Work through 15:14. No remaining shares or partial entries in selected base ledger. IRFC on 24 Jan 2024 still lost INR 65,276. The stop does not cap gap or entry-window losses.

## Execution checks

Mean OHLC fills limited by realized minute volume with flat bars excluded. Baseline 10 bp adverse each side and 2.5% participation. Per slice [Zerodha-style fees](https://zerodha.com/charges/) use min(INR 20, 0.03%) brokerage, 0.025% sell tax, 0.003% buy stamp, 0.0031701% exchange/regulatory allowance and 18% GST on brokerage and allowance. Uniform schedule, excluding income tax. Require no residual position and nonnegative estimated adverse equity after reserving 26% of gross target. Margin and fills are estimates.

|Slippage bp per side|Participation|Lowest full year|Worst drawdown|Positive months incl partial|
|---:|---:|---:|---:|---:|
|10|2%|36.28%|21.31%|48|
|10|2.5%|35.59%|21.43%|47|
|10|5%|35.61%|21.51%|47|
|12|2.5%|34.01%|23.77%|46|
|15|2.5%|30.89%|26.56%|46|
|15|5%|30.74%|26.54%|46|

One additional minute before triggered covers, keeping the scheduled exit, gives a 34.34% minimum at baseline. Removing the largest winner per year drops 2022 to 15.78%. The restricted stock list reranked using prior futures activity produced only 6.82% in 2024 at baseline and 40 positive months including 2026 through Nov 13. Actual intraday short availability and precise order book fills remain unknown.

937 policy rows including baseline, overlapping rules and a retrospective second search combining turnover with opening range or decline. Selected span_2.5_2_thin_50_1 by strongest worst return across the six broader scenarios among candidates improving baseline drawdown and positive months with the annual hurdle. No untouched holdout. The best initial training score among single controls cleared only 5.47% in its weakest observed period. Overfitting and changing stock coverage are material risks.

## Reproduction

Use NumPy, pandas, DuckDB and PyArrow with private R127 picks, R128 raw panels and base trade ledger from #860. ROOT is the local OpenAlgo archive checkout. Keep all data directories outside Git.

    python backtest/r129/risk.py R127 R128 OUT
    python backtest/r129/verify.py ROOT OUT

The original baseline matches to INR 0.01. The separate sequential replay rereads Kite 2021-23 and Historify 2024-26 DuckDB bars using the same selected dates and symbols, checks all six scenarios on each list (537 plus 427 picks per scenario), recalculates size, cover start, closure, fees and net. This validates implementation, not exchange availability. Ledger level is in INR 250,000 increments. Cover minute counts from 09:15 IST.
