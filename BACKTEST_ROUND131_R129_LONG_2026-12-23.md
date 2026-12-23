# R131 | Complementary long entries for R129 (#865)

**The preselected strategy failed the drawdown objective. A retrospective rebound rule passed in simulation but needs forward testing.** Keep production unchanged.

## Selection

PLAN.md was committed before scoring. 64 opening signals times 3 sizes, 3 stops, 3 targets and 3 exits gave 5,184 long models. Each was tested alone, on days without R129 and with concurrent positions subject to a 2.5x target gross limit and distinct symbols. Same INR 500,000 starting each January, no compounding of order size. Net returns include modeled fees and slippage.

24 combinations passed the 2021-23 selection criteria. The lowest training drawdown picked trend_0.02_rv on idle days, 0.5x, 2.5% stop, 4% target and 14:30 exit. It buys a first-five-minute rise over 2% with positive five-session trend and absolute opening gap under 1%, ranking by relative turnover. The combined minimum was 43.84% but worst drawdown rose to 22.34% versus 21.43% for R129. Standalone net was negative INR 13,991. No valid standalone long model achieved a 30% minimum.

## Exploratory rebound candidate

After seeing all years, the lowest combined drawdown among valid routes with positive full-year standalone returns and combined minimum above 30% was a tie between ranking by turnover and relative turnover. Use relative turnover here. The long had just 9 and 11 trades in 2021 and 2022, below the 15 required by the original selection. No untouched validation period remains.

| Year | R129 ROI | Long ROI | Combined ROI | Combined net INR | Combined DD | Added trades |
|---|---:|---:|---:|---:|---:|---:|
|2021|39.21%|4.44%|46.37%|231,849|16.14%|7|
|2022|35.59%|2.74%|36.83%|184,148|16.32%|9|
|2023|44.24%|2.44%|46.29%|231,441|12.74%|13|
|2024|62.33%|9.59%|70.74%|353,677|16.63%|12|
|2025|46.78%|5.08%|51.34%|256,704|17.13%|18|
|2026 through Dec 11|51.69%|0.61%|53.72%|268,591|13.05%|17|

Short alone 537 trades, INR 1,399,203 net. Long alone 115 trades, INR 124,530 net, 6.74% worst drawdown. Combined 613 trades, INR 1,526,409 net. R129 takes priority, excluding 39 conflicting long signals. The 76 added trades earned INR 127,206 after INR 11,545 charges and modeled slippage. Both short and combined show 47 positive months in 72 including incomplete December. Worst monthly loss dropped from INR 70,829 to INR 51,046. Peak-to-trough cumulative rupee loss fell from INR 134,618 to INR 108,422. Worst single loss stayed INR 65,276. Excluding the biggest winner in 2022 reduces that year's combined return to 17.03%.

### Rule and execution

On weekdays with no R129 signal, require five opening bars, price at least INR 100, median turnover of previous ten observed sessions at least INR 100 crore and opening turnover at least INR 20 crore. Require previous session's 15:10 minute close, absolute gap under 6% and absolute five-minute change from that reference under 7.5%. At 09:19 close the stock must still be below the reference and more than 3% above the opening five-minute low. Rank by five-minute turnover divided by its prior ten-session median, then symbol. Turnover uses minute close times volume.

Buy up to INR 250,000 sized at signal close. Work 09:21-09:25 IST. Monitor 2.5% stop and 8% target from 09:26 against average entry. Start selling next minute after either touch or 14:30 if earlier. Work through 15:14. Use OHLC mean with adverse slippage, cap by realized volume, exclude flat bars. Require zero residuals and sufficient adverse equity after reserving 26% of target gross. Reject grid rows with failed checks, including incomplete sales. Drawdown is within-year peak-to-trough on closed equity. Fills and margin are estimates.

Use [Zerodha-style charges](https://zerodha.com/charges/) per slice, lower of INR 20 and 0.03% brokerage, 0.0031701% exchange and regulatory allowance, 18% GST on those, 0.025% sell tax and 0.003% buy stamp. Uniform schedule without income tax. Archive coverage changes and survivor bias remain.

| Slippage bp per side | Participation | Combined annual minimum | Combined DD | R129 DD |
|---:|---:|---:|---:|---:|
|10|2.5%|36.83%|17.13%|21.43%|
|10|2%|37.54%|17.02%|21.31%|
|10|5%|36.80%|17.21%|21.51%|
|12|2.5%|35.07%|19.58%|23.77%|
|15|2.5%|31.72%|22.53%|26.56%|
|15|5%|31.48%|22.51%|26.54%|

## Reproduce

Use Python, DuckDB, pandas, PyArrow and NumPy. ROOT is the local archive checkout, R127 contains private annual feature files, R129 the six private short ledgers from #862. Use a fresh OUT directory. Independent scalar replay rereads Kite and Historify minute data and compares quantities, exit starts, residuals and P&L within one paisa for both long selections across six scenarios. It shares the ranked dates and R129 ledger. The annual comparison agrees with the grid.

    python backtest/r131/prepare.py ROOT R127 OUT
    python backtest/r131/study.py OUT R129
    python backtest/r131/verify.py OUT R129 ROOT

Annual CSV rate is a fraction and bp is per side. Grid level is in INR 250,000 units. In grid files n counts long fills only, ok is the annual reserve and closure check. In trade files used marks additions, start is minutes from 09:15.
