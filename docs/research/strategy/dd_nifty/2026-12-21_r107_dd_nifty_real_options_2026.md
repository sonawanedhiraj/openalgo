# R107: DD Nifty 4-filter signal traded as NIFTY weekly options on real Dhan bars (2026)

Issue #814. Scripts: `backtest/r107_r108_dhan_index/r107_dd_nifty_options.py`.

> **Revised 2026-12-21 (official-close pivots).** The first version computed R1/S1 from yesterday's last 5m close (15:25) rather than the official exchange close. That close differs by about 10-35 points on a normal day. All three DD rounds (R107, R109, R110) were rerun with pivots from Dhan's official daily bars. About 10% of trades change, every result moves by a few thousand rupees, and no verdict changes. The first-version figures are kept in git history.

## What was tested

The DD Nifty rules from the spot pass (untracked report `BACKTEST_ROUND101_DD_NIFTY_SPOT_PASS_2026-12-14.md`; that file's "R101" collides with the registry's Red Bar R101):
- Indicators: Supertrend(10,3), RSI14 above 70 or below 30, Bollinger(20,2), classic R1/S1 pivots from the previous day's official daily high, low and close.
- Entry: 5m bars between 09:20 and 14:30.
- Exit: a Supertrend flip, or forced at 15:15.

The spot pass was positive in 11 of 12 years (PF 1.41) and said the next step was real option prices. This round does that for 2026.

- **Signals:** NIFTY 5m spot, using the Kite cache to 2026-11-12 and Dhan index 1m resampled to 5m after that. The two vendors overlap on 2,100 bars with a median close difference of 0.00 and a p99 of 0.70 points. Dhan data alone reproduces all 12 of the Kite cache's trades on the overlap window.
- **Option leg:** buy one lot (65) of the nearest weekly contract. That is a CE for a long and a PE for a short. The strike is Dhan's ATM at the minute before entry, and the same absolute strike is held to the exit.
- **Fills:** the close of the 1m bar that ends at the signal instant, on traded minutes only. If that minute did not trade, the next traded minute up to 2 minutes later is used. 153 of 154 trades were priced; the one gap is a 2026-02-01 Sunday budget-session trade. All exits were priced from traded bars, none from intrinsic.
- **Costs:** Zerodha NFO option charges plus slippage of 0, 0.5, 1 and 2% per leg.

## Results (2026-01-02 to 2026-12-17, 153 trades)

| Strike | Slip/leg | Net Rs | Per trade | Win % | t | Max DD Rs |
|---|---:|---:|---:|---:|---:|---:|
| ATM | 0% | +76,997 | +503 | 41.2 | 1.39 | -21,688 |
| ATM | 1% | +49,109 | +321 | 39.2 | 0.89 | -27,281 |
| ATM | 2% | +21,227 | +139 | 38.6 | 0.39 | -35,032 |
| ITM1 | 1% | +61,827 | +404 | 42.5 | 1.03 | -31,078 |
| OTM1 | 1% | +37,442 | +245 | 38.6 | 0.76 | -23,262 |

Splits for ATM at 1% slippage:

| Split | Trades | Net Rs | t |
|---|---:|---:|---:|
| Long (CE) | 67 | -19,799 | -0.64 |
| Short (PE) | 86 | +68,908 | 1.53 |
| Expiry day | 27 | +36,481 | 1.24 |
| Other days | 126 | +12,628 | 0.27 |

- **Spot to option capture:** 3,670 spot points became 1,348 option points (37%). ATM delta of about 0.5 loses the rest to theta.
- **By month:** March alone is +Rs33.7k; without it the year is +Rs15.4k. Five of 12 months are positive.
- **The year was favourable:** in the spot pass, 2026 is the strongest year (+3,430 pts, 25 pts/trade, matched only by 2024). The 2015-2025 average is about 7 pts/trade, roughly a third of that. Option buying at about 37% capture, minus ~Rs200-370 per trade in costs, would be near breakeven in an average year.

## Verdict: **REJECT for deployment (positive, not significant)**

- Net profit is positive in every strike at up to 2% slippage. But t is 0.89 at the realistic 1% slippage and stays below 2 everywhere.
- The profit comes from one side (PE shorts) and one month (March), in the signal's best year in 12.
- The long side loses money even in this year.

Re-test if a PE-only version is proposed. It would need its own pre-registration and a holdout, because it was chosen after looking at this split. (R110 has since run the 2025 holdout: shorts lost Rs1.0L there.)
