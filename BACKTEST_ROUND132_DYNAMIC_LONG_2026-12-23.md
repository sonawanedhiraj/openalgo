# R132 | Dynamic long sizing with R129 (#867)

**No rule passed all objectives.** A retrospective combination passed the combined objectives at base costs but failed under higher slippage. The long model is unsuitable on its own. Keep production unchanged.

## Selection and validation

The plan committed before scoring selected the 09:30 recovery ranked by opening turnover, using NIFTY sizing, a 2% stop and 4% target, sharing capacity with shorts. On 2021-23 the smallest target cushion was already negative. Through 2025 its standalone annual minimum was 4.31%, combined minimum 46.50% and worst combined closed drawdown 25.15%. In 2024 and 2025 combined returns were 64.77% and 62.18%. Partial 2026 was 58.88%. Annual results are in selected_* files. The sample had been studied in earlier rounds.

22,464 configurations combined 78 ranked signals, six sizing schemes, one or two slots, idle-only or simultaneous trading and 12 exit settings. Long families included gap reversal, bounce, momentum, sector strength, dips, declines, close-volume VWAP reclaim, opening breakout and recovery. The latter three used the union of early candidates and four turnover leaders. Sector membership was static and may introduce bias. No standalone model with valid full-year fills and reserve achieved a 30% minimum. The highest was 19.15%.

After reviewing the screen, 4,608 further configurations paired an early bounce with a later recovery. Four eligible pairs passed the combined hurdles at baseline. None met the standalone return hurdle. The example below maximized the combined minimum among those four, breaking the tie in favor of relative turnover. These are in-sample findings without a new holdout. The alternative CSVs use the explore prefix.

## Retrospective pair on one INR 500,000 account

|Year|Long alone|R129 alone|Combined|Net INR|Combined DD|Positive months|
|---|---:|---:|---:|---:|---:|---:|
|2021|26.29%|39.21%|77.81%|389,071|11.29%|10|
|2022|21.24%|35.59%|57.99%|289,957|19.89%|9|
|2023|11.09%|44.24%|69.68%|348,378|15.06%|8|
|2024|1.58%|62.33%|82.67%|413,352|18.11%|6|
|2025|41.14%|46.78%|80.63%|403,126|15.74%|10|
|2026 through Dec 11|38.07%|51.69%|79.14%|395,718|13.89%|9|

Capital resets annually, no compounding of order targets. Worst drawdown uses within-year peaks of closed equity, including opening cash. Positive percentage uses all 60 completed-year months, including inactive months. 43/60 combined, 40/60 short and 28/60 long. Including partial 2026 those counts are 52, 47 and 35 of 72. Worst drawdowns were 19.89%, 21.43% and 31.81% respectively. Short alone generated INR 1,399,203 across 537 trades, long alone INR 697,111 across 264 trades. Combined net INR 2,239,602 after INR 230,276 charges and modeled slippage. R129 took precedence on 95 overlapping dates. The remaining 169 long trades contributed INR 840,398. There were 706 distinct dates, no residual shares and no double allocation. The worst single loss remained INR 65,276. Worst monthly loss was INR 54,732. Dropping the largest winner of 2022 reduces its combined return to 38.19%.

## Execution

Retain R129 (#862) on every short day. Otherwise use one long at most. R127 opening filters use five complete minutes, weekday, price >= INR 100, previous session reference at 15:10, absolute gap <6%, absolute change <7.5%, median turnover of prior ten observations >= INR 100 crore and opening turnover >= INR 20 crore. Turnover uses minute close times volume. Rank each stage by first five-minute turnover relative to its prior ten-session median. Times are IST.

1. At the close of 09:19 require a rebound of more than 3% from the first five-minute low with the price still below the previous reference. Target INR 250k below INR 50 crore turnover, otherwise INR 500k if opening high/low minus one is below 2.5%, else INR 1,250k. Work 09:21-09:25. Stop 1.5%, target 6%.
2. Only when there is no early signal, test a gap below -1% with 09:29 close more than 1% above 09:19 close. Work 09:31-09:35. Target INR 250k unless the most recent prior NIFTY close exceeded its 20-session average. In that regime use INR 750k or INR 1,250k for relative turnover >=5. Use a 3% trailing stop from the higher of average fill and prior post-entry highs. No fixed target.

Size by integer shares at the signal close. Begin monitoring after the five-minute entry window. Sell from the minute after a trigger or 14:30, whichever comes first, through 15:14. Cap fills by realized non-flat minute volume, price at OHLC mean with adverse slippage. These are proxies without quote or queue information. Use [Zerodha-style charges](https://zerodha.com/charges/) on each slice, brokerage min(INR 20, 0.03%), 0.0031701% exchange and regulatory allowance, 18% GST on those, 0.025% sell tax, 0.003% buy stamp, no income tax. Require complete exits and estimated equity at adverse prices to cover 26% of target exposure. The standalone model had only INR 198 minimum excess reserve at baseline and failed that screen at higher costs. Actual stock shortability and margin may differ. Historical coverage changes and survivor bias remain.

## Combined stress, 2021-25

|Slippage per side|Minute cap|Minimum annual ROI|Worst DD|Positive months|
|---|---:|---:|---:|---:|
|10 bp|2%|59.61%|18.84%|43|
|10 bp|2.5%|57.99%|19.89%|43|
|10 bp|5%|55.89%|21.19%|44|
|12 bp|2.5%|46.56%|28.31%|42|
|15 bp|2.5%|40.37%|29.57%|41|
|15 bp|5%|40.39%|29.51%|40|

## Reproduction

Use NumPy, pandas, DuckDB and PyArrow with private R127 features, R129 selected cash ledgers, ROOT pointing to the data checkout and fresh OUT outside Git. Independent scalar replay reads Kite and Historify minute archives again for the two reported long models, checks opening prices and applies fills and fees separately. Annual ROI and drawdown reconcile against both grids. Ranked picks and short ledgers are shared. The replay does not independently validate market data.

    python backtest/r132/prepare.py ROOT R127 OUT
    python backtest/r132/study.py OUT R129
    python backtest/r132/pairs.py OUT R129
    python backtest/r132/verify.py OUT R129 ROOT

Grid prefixes L and C mean long and combined. fit is 2021-23, full 2021-25 and all includes partial 2026. ok checks reserve and closure. Exclude failed rows. Zero target means trailing. Ledger level is in INR 250,000 units and start counts minutes since 09:15. Annual room is estimated excess reserve.
