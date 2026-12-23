# R130 | Dhan stock puts versus R129 (#863)

**Keep R129 as the research benchmark. Zero option or hybrid scenarios earned above 30% in every completed year with fully priced exits and drawdown at or below R129.** Even ignoring the drawdown screen, the highest five-year minimum among all simulated hybrid rows was 8.55%. No live change.

## Base execution, fully priced example

Compare the same INR 500,000 with a retrospective ATM configuration selected for best hybrid annual minimum among base rows with all exits and drawdown within R129. It used tiered premium limits, 10% stop, 20% target, minimum one day left and ten opening lots. Just 45 put purchases qualified, three exited over two minutes late. Hybrid adds 114 cash shorts. No missing sales. Insufficient coverage for robust selection, with only 2, 3 and 1 puts in the first three years respectively.

|Year|R129|Puts|Hybrid|
|---|---:|---:|---:|
|2021|39.21%|0.17%|7.11%|
|2022|35.59%|-0.31%|7.70%|
|2023|44.24%|-0.55%|35.43%|
|2024|62.33%|-0.68%|31.66%|
|2025|46.78%|-5.16%|45.55%|
|2026 through Dec 11|51.69%|-2.58%|18.57%|
|Worst within-year drawdown|21.43%|5.16%|17.82%|
|Cumulative net INR|1,399,203|-45,513|730,063|

The 114 cash shorts alone made INR 775,576. Adding puts reduced that gain. No base rule with complete exits inside the drawdown bound had ten or more option trades in each of 2021-23. Reduced activity contributes to lower drawdown. R129 is sensitive to stock availability, as documented in #862. Its historical hurdle is not a guarantee.

## Preselected ITM1 test and adverse exit scenario

116 entries, 101 completed, 49 sales over two minutes late, 15 unresolved. On the 101 paired dates puts lost INR 95,739 versus INR 26,875 lost on the corresponding cash shorts. This excludes unresolved purchases and is selection biased. Full-premium stress adds INR 442,597 of losses, not observed fills. Median premium INR 24,613, peak INR 117,171.

|Year|Puts ROI under stress|Hybrid ROI under stress|Unresolved|
|---|---:|---:|---:|
|2021|-9.47%|-2.54%|1|
|2022|-8.22%|-0.21%|2|
|2023|-13.29%|22.69%|2|
|2024|-26.75%|5.60%|3|
|2025|-8.25%|42.46%|1|
|2026 partial|-41.70%|-20.55%|6|
|Worst drawdown|43.62%|29.52%|15 total|

Increasing both cash and put friction produced 26.56%, 44.64% and 33.37% worst drawdown for cash, puts and hybrid respectively. The stressed cash-only annual minimum was 30.89%.

## Data checks

423 listed dates after ticker and archive reconciliation. Seven unexpired, 19 expiry-day and 13 without valid positive-volume prints leave 384 dates with usable minute data before strike and liquidity filters. Independent scalar replay of 2,148 primary date/scenario rows checked routing and net within INR 0.01. A second check reconciled the 45 ATM purchases and aggregate hybrid net. These reuse the same exchange metadata, Dhan history and R129 cash ledger and cannot verify live execution.

## Comparison protocol

Keep all 537 R129 dates and original stock picks, including cases with no option order. Capital INR 500,000 reset each January, idle funds earn zero. No capital scaling to force a return. Cash uses the existing R129 execution ledger (10 bp each side, 2.5% minute participation, costs included). The hybrid uses those cash shorts only when no put chain was listed for the stock. Both options strategies skip missing data, unexpired contracts, expiry day and failed option entries. No alternate stock. Same capital does not imply equal delta or notional risk.

The primary rule was recorded before options replay. Use one near-month ITM1 lot, at least eight calendar days remaining and ten lots traded across at least two of the first five minutes. Freeze the strike above the nearest listed ATM strike at 09:19 IST, lower ATM wins ties. Buy during 09:21-09:25, premium limit 110% of the last opening-window print. Start selling 30 minutes after actual entry. For all models submit after the trigger minute and take the first qualifying whole order through 15:14. No flat bars. Require enough volume for the whole order. A late sale is retained. An unresolved exit is a full premium loss plus modeled costs in the downside scenario. This is not a realized sale. Reject configurations with unresolved exits.

The [Dhan rolling feed](https://dhanhq.co/docs/v2/expired-options-data/) is stitched by numeric strike across ATM offsets -3 through +3. The strike can leave the window, so absence of a qualifying print does not establish illiquidity. Expiry is inferred from monthly code 1 and NSE archives. Legacy lot sizes use GCD of near-expiry put open interest, checked for compatibility with volume. Listing and lot metadata assume the exchange files describe contracts available that morning. Map seven ticker changes using the contemporaneous equity file. Restore the 09:19 stock reference to the historical price scale using the exchange open times the five-minute close/open ratio. The missing 30 March 2021 chain uses the preceding 26 March ADANIENT list. Signal ranks and R129 cash fills are unchanged.

Mean minute OHLC plus or minus 0.75% per side is the base fill proxy, at most 5% of printed volume. Compare 1.10% at 5%, 0.75% at 2.5% and an optimistic 0.50% at 10%. These are assumed combined spread and slippage costs, not measured bid/ask quotes. Use [Zerodha-style option costs](https://zerodha.com/charges/) of INR 20 per order, 0.0356301% combined exchange/regulatory allowance, 18% GST on these, 0.15% sell STT and 0.003% buy stamp. Apply the same schedule throughout. Excludes income tax, physical settlement, forced liquidation and broker-specific permissions. Joint stress also increases cash slippage to 15 bp.

Test ATM, ITM1 and ITM2 with one lot or up to three lots capped by INR 5k/10k/25k according to the R129 exposure tier. Minimum days to expiry 1/8/15, opening lots 10/50. Exit on R129 cover timing, after 30/60/120 minutes, at 14:30 or on a premium stop (10/15/20/25/30%) or target (20/30/40/50/75/100%) with 14:30 cutoff. Either touch leads to the same next-minute instruction. 1,260 contract and exit rules times two routes times four fill settings. Many share trades. No untouched validation period. Do not interpret grid ranking as a forecast.

## Reproduction

Python 3.12, NumPy, pandas, DuckDB, PyArrow and configured OpenAlgo client. Use R129 base and 15 bp selected ledgers, the R127 gap0.015_red0.009_v5.csv signal file and R126 cache if available. ROOT is the local OpenAlgo checkout with adjacent research_db. Set PYTHONPATH to ROOT and run the fetch from ROOT with configured Dhan data credentials. Only missing offsets are requested. Keep cache and results private.

    python backtest/r130/prepare.py ROOT CASH SIGNALS R126_CACHE CACHE
    python backtest/r130/fetch.py CACHE
    python backtest/r130/test_replay.py
    python backtest/r130/replay.py CACHE OUT
    python backtest/r130/diagnostics.py OUT CASH_STRESS
    python backtest/r130/verify.py CACHE OUT
    python backtest/r130/check_example.py CACHE OUT

Grid rYYYY, dYYYY and nYYYY are annual ROI percent, worst within-year closed drawdown percent and count of nonzero outcomes. Floor excludes partial 2026. Ledger minute and start are offsets from 09:15. Delay -1 means unresolved. Cash, puts and hybrid columns are net INR on the original signal dates. The independent implementation rereads individual Dhan files and checks primary entries, sales and routing against the same contract metadata and cash ledger.
