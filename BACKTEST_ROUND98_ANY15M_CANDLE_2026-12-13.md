# R98 - Buy small caps after any 15-minute candle gains >= 5% / 7% (2026-12-13)

**Verdict: REJECT.** Not one of 144 pre-registered configurations made money, in either period.

## Setup
- Universe 448 small caps. Signal: first 15m candle of the day (aligned to 09:15; candle starting 09:15..14:15) whose close/open - 1 >= 5% (or 7%). Prev close >= 100, ADV20 >= 1 lakh shares.
- Entries after the candle closes: next minute open; break of the candle high within 60 min; dip to VWAP; dip to 15m 9 EMA (until 14:30).
- Stops: candle low, candle midpoint, VWAP - 0.5%. Exits: 2R, 15m close below 9 EMA, 15:15.
- Max 5 positions/day, Rs10k risk, full costs + 0.10%/side slippage (0.20% shown).
- Events: main 2024-12 -> 2026-12 = 1,324 (73% are the 09:15 candle); holdout 2022-03 -> 2024-10 = 1,205.

## Results
- Main period: 0 of 144 configs net positive. Best -Rs99k.
- Holdout: 0 of 144 configs net positive. Best -Rs22k.
- Many configs lose with day-level t of -2 to -4 (e.g. 7%, VWAP dip, candle-low stop, 9-EMA exit: -Rs2.2L holdout, t -4.2). After a 5%+ 15m candle, small caps tend to give back, not extend.

## Possible follow-up
The consistent losses suggest a fade (intraday short) signal. Not tested; shorting small caps intraday carries upper-circuit and borrow/auction risk.

Files: backtest/r95_smallcap_momo/r98_events.py, r98_sim.py, r98_eval.py, run_r98.bat; data/r98_grid.csv.
