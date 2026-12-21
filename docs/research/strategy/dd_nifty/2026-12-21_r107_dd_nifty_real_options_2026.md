# R107: DD Nifty 4-filter signal traded as NIFTY weekly options on real Dhan bars (2026)

Issue #814. Scripts: `backtest/r107_r108_dhan_index/r107_dd_nifty_options.py`.

## What was tested

The DD Nifty rules from the spot pass (untracked report `BACKTEST_ROUND101_DD_NIFTY_SPOT_PASS_2026-12-14.md`; that file's "R101" collides with the registry's Red Bar R101):
- Indicators: Supertrend(10,3), RSI14 above 70 or below 30, Bollinger(20,2), classic R1/S1 pivots.
- Entry: 5m bars between 09:20 and 14:30.
- Exit: a Supertrend flip, or forced at 15:15.

The spot pass was positive in 11 of 12 years (PF 1.41) and said the next step was real option prices. This round does that for 2026.

- **Signals:** NIFTY 5m spot, using the Kite cache to 2026-11-12 and Dhan index 1m resampled to 5m after that. The two vendors overlap on 2,100 bars with a median close difference of 0.00 and a p99 of 0.70 points. Dhan data alone reproduces all 12 of the Kite cache's trades on the overlap window.
- **Option leg:** buy one lot (65) of the nearest weekly contract. That is a CE for a long and a PE for a short. The strike is Dhan's ATM at the minute before entry, and the same absolute strike is held to the exit.
- **Fills:** the close of the 1m bar that ends at the signal instant, on traded minutes only. If that minute did not trade, the next traded minute up to 2 minutes later is used. 154 of 155 trades were priced; the one gap is a 2026-02-01 Sunday budget-session trade. All exits were priced from traded bars, none from intrinsic.
- **Costs:** Zerodha NFO option charges plus slippage of 0, 0.5, 1 and 2% per leg.

## Results (2026-01-02 to 2026-12-17, 154 trades)

| Strike | Slip/leg | Net Rs | Per trade | Win % | t | Max DD Rs |
|---|---:|---:|---:|---:|---:|---:|
| ATM | 0% | +84,446 | +548 | 41.6 | 1.54 | -20,598 |
| ATM | 1% | +56,648 | +368 | 39.6 | 1.04 | -23,815 |
| ATM | 2% | +28,856 | +187 | 39.0 | 0.53 | -30,991 |
| ITM1 | 1% | +70,874 | +460 | 42.9 | 1.19 | -26,344 |
| OTM1 | 1% | +43,193 | +280 | 39.0 | 0.89 | -21,263 |

Splits for ATM at 1% slippage:

| Split | Trades | Net Rs | t |
|---|---:|---:|---:|
| Long (CE) | 68 | -15,646 | -0.50 |
| Short (PE) | 86 | +72,295 | 1.64 |
| Expiry day | 28 | +38,710 | 1.35 |
| Other days | 126 | +17,938 | 0.39 |

- **Spot to option capture:** 3,910 spot points became 1,463 option points (37%). ATM delta of about 0.5 loses the rest to theta.
- **By month:** March alone is +Rs33.7k; without it the year is +Rs22.9k. Six of 12 months are positive.
- **The year was favourable:** in the spot pass, 2026 is the strongest year (+3,430 pts, 25 pts/trade, matched only by 2024). The 2015-2025 average is about 7 pts/trade, roughly a third of that. Option buying at about 37% capture, minus ~Rs200-370 per trade in costs, would be near breakeven in an average year.

## Verdict: **REJECT for deployment (positive, not significant)**

- Net profit is positive in every strike at up to 2% slippage. But t is 1.04 at the realistic 1% slippage and stays below 2 everywhere.
- The profit comes from one side (PE shorts) and one month (March), in the signal's best year in 12.
- The long side loses money even in this year.

Re-test if a PE-only version is proposed. It would need its own pre-registration and a holdout, because it was chosen after looking at this split.
