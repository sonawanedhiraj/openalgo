# R96 - Small-cap momentum with a market-regime gate (2026-12-12)

**Verdict: REJECT.** The "trade only on favourable mornings" rule found on 2024-26 did not hold on unseen 2022-24 data.

## Question
Can a market condition known by 09:30 pick the days when small-cap first-candle momentum (Kazi / R93-R95 family) works, and skip the rest?

## Method
- Day features at 09:30: n_gap3 (# universe stocks gapping >=3%), med_gap, tape15 (median first-15m return), prev1, r5, above20.
- Strategies: 4 stock filters x 7 entries x 5 stops x 6 exits from R95 = 840 day-P&L series, max 5 new positions/day, Rs10k risk, full intraday costs + 0.10%/side slippage (0.20% shown).
- Rules: single-feature thresholds at IS quantiles and 2-feature ANDs = 1,560. Keep if >=15 trade days and positive mean day-R in both IS (Dec24-Dec25) and VAL (Dec25-Dec26).
- Freeze the most robust single-feature rule, run it once on 2022-03 -> 2024-10 (fresh Kite 1m fetch, 448 symbols, 0 fails).

## Frozen rule (data/frozen_r96.json)
Trade day if tape15 >= 0.49% (top ~30% of mornings). Stock up >=5% in first 15m; buy on break of the day high after 09:30; stop VWAP - 0.5%; exit on 5m close below 9 EMA or 15:15.

## Results
| Period | Trade days | Trades | Net Rs (0.1% slip) | Net Rs (0.2% slip) | Day t |
|---|---|---|---|---|---|
| 2024-12 -> 2026-12 (search, in-sample) | 95 | 266 | 6,14,232 | 3,80,182 | 2.64 |
| 2022-03 -> 2024-10 (holdout) | 128 | 230 | -14,500 | -2,07,182 | -0.09 |

Holdout family check (same filter + entry, all 30 stop/exit combos): 15 positive, median R/day 0.00. Coin flip.

## Notes
- Search-period edge came from choosing the best of 1.3M tests; top min-t ~2.1 is what noise produces at that scale.
- Holdout uses today's small-cap list (survivorship bias favours the strategy) - it still failed.
- Logs: backtest/r95_smallcap_momo/data/regime_main.log, regime_hold.log; candidates data/regime_main.csv.
