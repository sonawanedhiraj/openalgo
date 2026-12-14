# R97 - Kazi first-15-minute movers, measured from the 09:15 open (2026-12-13)

**Verdict: REJECT.** Ignoring the pre-market gap and selecting on the 09:15 -> 09:30 move does not create a reliable edge.

## Setup
- Universe: 448 small caps, every day. Event: close at 09:30 >= open at 09:15 x (1 + 3%); prev close >= 100; ADV20 >= 1 lakh shares. Gap not used for selection.
- Day gate option: median universe 09:15 -> 09:30 move >= IS 70th percentile (0.11%).
- Pre-registered grid, 288 configs: threshold 3/5/7% x gap any or |gap| < 2% x entry (ORB15, new day-high after 10:00, VWAP dip, 15m 9-EMA dip) x stop (09:15-09:30 low, VWAP - 0.5%) x exit (2R, 15m close below 9 EMA, 15:15) x gate on/off.
- Max 5 new positions/day, Rs10k risk, full costs + 0.10%/side slippage (0.20% shown).
- Choose on 2024-12 -> 2026-12 (IS before 2025-12-12, VAL after). Every config also run once on 2022-03 -> 2024-10 (holdout, today's small-cap list).

## Results
- Main period: 2 of 288 configs positive in both halves, with day t of only 0.18-0.24.
- Holdout: 50 of 288 configs positive (17%) - buying open-anchored first-15m movers loses on average.
- Pre-chosen config (5%, any gap, tape gate, new-high entry, VWAP - 0.5% stop, 15:15 exit):

| Period | Days | Trades | Net Rs (0.1%) | Net Rs (0.2%) | Green days |
|---|---|---|---|---|---|
| 2024-12 -> 2026-12 | 92 | 174 | 92,394 | -53,256 | 43% |
| 2022-03 -> 2024-10 (holdout) | 69 | 99 | 1,62,501 | 84,216 | 45% |

Holdout day t 1.28 (not significant); about Rs4.5k/month over 4.7 years at 0.1% slippage, near zero at 0.2%.

Files: backtest/r95_smallcap_momo/r97_events.py, r97_eval.py, run_r97.bat; data/r97_grid.csv, data/r97_eval.log.
