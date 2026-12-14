# R100 - Rashed Kazi full rule set, small caps, both trend and both move-anchor versions (2026-12-13)

**Verdict: WATCH.** Kazi's own entry (break of the first 15m candle's high) with all his filters is positive in both periods, but on ~15 trades a year and not statistically significant. The 9-EMA pullback entry loses everywhere.

## Rules always on (transcript, see R92 table)
Price >= 100; ADV20 >= 1 lakh shares; first-candle close in its upper half; daily pivot resistance above the first-candle high;
reward to resistance >= 2x risk; NSE upper circuit >= resistance; exit first of stop / resistance / 15m close below 9 EMA / 15:15;
max 5 new positions a day; Rs10k risk; full costs + 0.10%/side slippage (0.20% shown). Stock stays on the radar all day: entries 09:30-14:30.

## Varied (all 90 reported in data/r100_grid.csv)
- Move: first-15m close vs prev close 7-10% (transcript), >=7%, >=5%; vs 09:15 open >=7%, >=5%.
- Trend: hourly EMA200 (transcript), 200 DMA, none.
- Entry: break of first-candle high (stop max(candle mid, entry-3%)); pullback to 15m 9 EMA (stop 1% below EMA, first touch where 2R fits); gap >= 5% buy 09:30 (stop candle mid).
- Volume: any / first-15m volume >= 2x 20-day average.

## Results
- 11/90 configs positive in both periods (5 at 0.2% slippage) - all use the breakout entry.
- By entry, summed over configs: breakout +Rs8.9L main / -Rs0.5L holdout; gap +Rs1.7L / -Rs11.7L; 9-EMA pullback -Rs2.10Cr / -Rs1.26Cr.
- Trend filters cut trades without improving results; hourly EMA200 was the weakest.

Best: prev close >= 7%, no trend filter, breakout, any volume

| Period | Trades | Net Rs (0.1%) | Net Rs (0.2%) | Win % | Day t |
|---|---|---|---|---|---|
| 2022-03 -> 2024-10 | 18 | 49,540 | 33,601 | 50 | 0.81 |
| 2024-12 -> 2026-12 | 53 | 1,60,620 | 1,14,444 | 49 | 1.63 |

By year: 2022 +75,426; 2023 -10,739; 2024 -15,147; 2025 +1,85,052; 2026 -24,431. 17 of 32 traded months green.

Files: backtest/r95_smallcap_momo/r100_feat.py, r100_sim.py, r100_eval.py, run_r100.bat; r93_kazi_smallcap/fetch_bands_hold.py (bands_hold.csv).
