# R126 | R123 gap reversals with uncapped put purchases

23 December 2026 · [Issue #855](https://github.com/sonawanedhiraj/openalgo/issues/855) · [Original signal study](https://github.com/sonawanedhiraj/openalgo/pull/850)

**No strategy cleared the predeclared checks.** The strongest result with complete exits and at least 15 trades per year was buying one strike ITM and selling after 30 minutes. It earned ₹20,943 after fees and a modeled 1.47% round-trip spread. The three largest winners contributed ₹29,376. Without them the result was −₹8,433. A comparison restricted to the 60 dates with all three strike choices priced was negative for every strike.

## What the test bought

Retain the R123 opening gap reversal exactly. At 09:30 IST the highest-ranked reversal across both directions must be a short. It requires an opening gap up of at least 1%, peer-relative weakness of at least one percentage point and first-15-minute volume at least three times the same-window historical median. Use its existing price, turnover, universe and history checks. No alternate symbol is substituted.

For each strategy independently buy one historical near-month put lot at the first qualifying minute open from 09:31 through 09:33. **There is no capital ceiling.** ATM is the listed strike nearest the completed 09:29 stock close with ties to the lower strike. ITM1 and ITM2 are one and two listed strikes above that ATM strike and must exceed the reference stock price. Freeze numeric strike and use positive-volume bars of at least one lot throughout. Intraday moves can change actual moneyness by the time of fill.

## Candidate with complete exits

Require at least eight calendar days to expiry and 10 lots traded in at least three distinct minutes before 09:30. Buy ITM1 and submit a time exit 30 minutes after the actual entry. This variant has no premium stop or target. The first qualifying sale can occur later than scheduled.

| Year | Trades | Net ₹ | Net excluding best trade ₹ |
|---|---:|---:|---:|
| 2024 | 24 | 171 | −7,833 |
| 2025 | 33 | 15,933 | 4,859 |
| 2026 through Dec 11, partial | 17 | 4,839 | −605 |
| **Total** | **74** | **20,943** | |

One lot required a median ₹24,624 and maximum ₹58,874 including adverse entry price and buy fees. Of 74 purchases, 52 cost over ₹20,000 and all were retained. Gross ₹55,962 less ₹7,889 fees and ₹27,130 execution friction left ₹20,943. Net win rate was 40/74 (54.1%), with ₹2,904 average win and ₹2,800 average loss. Closed-trade peak-to-trough drawdown was ₹23,649. The original R123 stock trades on those dates earned ₹9,963 at 5 bp per side or ₹5,596 at 10 bp. Stock sizing, risk and exit rules differ, so these are absolute P&Ls, not equivalent exposures.

| Total spread and slippage on premium | Net after charges ₹ |
|---|---:|
| 0% | 48,052 |
| 0.50% | 38,831 |
| 1.00% | 29,610 |
| 1.47% | 20,943 |
| 2.18% | 7,849 |

Six exits waited more than two minutes beyond the scheduled sale. The longest wait was 24 minutes. Those six earned ₹8,368. On the other 68 trades, net was ₹12,574 and 2024 lost ₹5,780. Of 28 active months, 18 were profitable. A seeded 10,000-draw active-month resample gave a descriptive 95% interval of −₹46,394 to +₹81,898. It omits inactive months and does not correct for searching 585 rules. The 11 legacy-lot trades lost ₹11,319. A hand check of one historical lot gives ₹29,520 sale value minus ₹26,415 purchase value, ₹115.46 fees and ₹411.12 spread, or ₹2,578.42 net.

## Strike, liquidity and expiry comparisons

For 30 minutes, eight or more days and the 10-lot screen at 1.47%:

| Strike | Priced / entered | Net on priced exits ₹ | Net on 60 shared dates ₹ |
|---|---:|---:|---:|
| ATM | 74 / 74 | 4,284 | −2,716 |
| ITM1 | 74 / 74 | 20,943 | −4,556 |
| ITM2 | 66 / 67 | −18,107 | −8,069 |

The available dates explain why ranking strikes by total P&L is unreliable. On ITM1 with the same 30-minute and expiry rules, removing the pre-entry volume requirement earned ₹12,154 over 77 trades. Requiring at least 50 lots in five minutes earned ₹13,644 over 69 trades. With the 10-lot rule, 1–7 days to expiry lost ₹10,898 over 24 priced exits with one missing. The 8–14 day group lost ₹1,221 on 20 trades. The 15+ group earned ₹22,164 on 54 trades but lost ₹1,241 in 2024.

## Exits and selection

The frozen [plan](backtest/r126/PLAN.md) is commit c43fe7fb3. Cross three strike choices, three liquidity levels, five expiry windows and 13 exits for 585 rules or 2,925 spread scenarios. Expiry windows are all non-expiry days, 1–7, 8–14, 15+ and 8+. The exits are the original stock trigger, 30/60 minutes, 15:10, and every pair of 10/20/30% stop and 20/40/60% target. A premium touch triggers a sale at the next traded minute open, not at the threshold. Either touch gives the same next-open instruction on an ambiguous bar. Time exits use the first qualifying open at or after the deadline. A stock intrabar trigger is known at minute close. No trigger is scheduled later than 15:10. Quotes can arrive through 15:29. Unresolved orders are explicitly counted.

- The 2024 selection at 1.47% was ATM, 50 lots, all non-expiry days, 30% stop and 40% target. It earned ₹33,258 in 2024, lost ₹35,402 in 2025 and earned ₹19,985 in partial 2026 on priced trades. One exit was missing.
- The highest observed net was ₹37,667 for ITM1 using the original stock exit, 10 lots and 8+ days. It had one missing exit, 11 exits delayed over two minutes and maximum delay of 103 minutes. The 2025 result was only ₹239. It is not a complete performance estimate.
- The highest complete premium stop/target result with at least 15 trades per year used ITM1, 10 lots, 8+ days, 10% stop and 20% target. It earned ₹7,097 on 74 trades but lost in both 2025 and 2026. The comparable 20/40 and 30/60 pairs lost ₹17,507 and ₹39,616 on priced trades with two and three missing exits respectively.

At 1.47%, 137 rows had positive priced totals. Of the 193 rules with at least 15 priced trades per year, only 18 had complete exits. Four were positive in every year and three of those had complete exits. None remained positive after excluding each year's best trade while also satisfying the other gates. This is research on a previously examined sample with no untouched holdout. No order changes are warranted.

## Coverage and costs

R123 used the Historify December 12 snapshot covering January 2024 through December 11, 2026. Its prior-session completeness requirement severely limited August–December 2026. Of 299 original signals, 158 had no matched listed put chain, one contract was still active, seven dates were expiry days, ten had a nearest strike over 3% from the stock reference (potential adjustment mismatch) and five had no usable Dhan prints. This left 118 candidate dates before entry conditions. The archive includes 317,823 Dhan rows from local caches and additional historical downloads. Use the NSE bhavcopy chain and its lot field. For pre-July 8, 2024 legacy files infer lot size as the greatest common divisor of near-month put open interest, checked against Dhan volume multiples. This is an estimate.

[Dhan expired options](https://dhanhq.co/docs/v2/expired-options-data/) use rolling ATM coordinates. Combine offsets −3 through +3 by actual strike. Near-month expiry is inferred from the archive and monthly code 1. The feed does not identify expiry independently. A strike can move outside the feed's range, so an apparent missing or delayed print is not necessarily illiquidity. Minute OHLC does not establish executable quotes, queue position, intrabar ordering or actual slippage. No synthetic prices were used.

Use the [Zerodha schedule](https://zerodha.com/charges/) uniformly for comparison with R125. Brokerage ₹20 per leg, NSE 0.03553%, SEBI 0.0001%, IPFT 0.0000001%, GST 18% on brokerage and levies, 0.15% STT on sales and 0.003% stamp on buys. Apply half the spread adversely to each leg before calculating fees. The 1.47% assumption is a scenario from the project's R66 work. Tariff history, rounding, settlement and forced liquidation costs are not modeled.

## Reproduce

Use Python 3.12 with the project environment, PYTHONPATH set to the repository root and private directories outside Git. SIGNALS contains the R123 exploratory trade CSVs, BARS its Historify parquet files, BHAV the R85 yearly archives, LATEST the R104 options bhavcopy parquet, OPTIONS and ALT the two local Dhan catalogue databases. Historical downloads use the configured Dhan account and quota.

```text
python backtest/r126/prepare.py SIGNALS BARS BHAV LATEST OPTIONS ALT CACHE
python backtest/r126/fetch.py CACHE
python backtest/r126/replay.py CACHE RESULTS
python backtest/r126/checks.py CACHE RESULTS
python backtest/r126/test_puts.py
```

In grid.csv, DTE is calendar days, S and T are percent stop and target, n counts priced exits, and slow counts sales more than two minutes late. Net columns identify round-trip spread percentages. Other metrics use 1.47%. Median and maximum are raw premiums before costs. loss_stress debits missing exits at 101% of premium plus ₹25. annual.csv and monthly.csv cover the complete 30-minute ITM1 candidate. common.csv uses only dates shared by all three strikes.
