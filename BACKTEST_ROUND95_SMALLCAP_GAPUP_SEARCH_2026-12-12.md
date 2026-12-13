# Round 95 — open search for entry/exit rules on small-cap gap-up / first-candle momentum days

**Verdict: REJECT (no tradeable edge).** Operator asked to drop the 09:30-only entry and find better entry/exit conditions.

## Design (fixed before results)
- Events: R93 small/micro-cap store, 2024-12-12 → 2026-12-11; gap >= 3% OR first-15m close >= +5%; price >= 100; ADV20 >= 1L. 4,034 events.
- 7 entries (09:30 open, first-15m-high break, first-30m-high break, pullback to 15m 9 EMA, pullback to VWAP, VWAP reclaim, new day-high after 10:00; window to 13:00) × 5 stops (first-15m low/mid, 1.5%, 3%, VWAP−0.5%) × 6 exits (15:15, 2R, 3R, 15m close < 9 EMA, 2% trail, daily resistance) × 432 filter sets known at 09:30 (gap, first-candle size, volume ratio, small-cap tape, candle close position, NSE-band circuit room) ≈ 181k configs.
- Split: search on Dec-24→Dec-25, must also be positive on Dec-25→Dec-26; a frozen winner would then get one run on a 2022–24 holdout.

## What happened
- Trade-level search: 6,659 configs positive in both halves; best ≈ gap >= 3%, tape up, circuit room >= 5%, buy the VWAP dip, 3% stop, 2R — +0.12R/trade (774 trades) and +0.11R (1,219), t ≈ 4 in both.
- **It is not real**: the profit sits in ~5 market-wide small-cap gap-up days (e.g. 2025-04-11, 2025-05-12, 2026-03-24, 2026-04-08) with 100–250 simultaneous trades each. Top-5 days = +241R of the +217R total; all other days together lose. Day-clustered t = 1.5.
- With a tradeable book (max 3–5 new positions/day, ranked by entry time, gap, volume ratio, first-candle size or close position): **2,940 portfolio rules tested, 0 positive in both halves.** Restricting to broad-rally days (tape >= 1–2%) with a 10-position cap: ≈ 0R/trade, negative at 0.2% slippage, 2 of 7 strongest days green.
- Holdout not run — nothing survived to freeze. (2022–24 holdout data is being fetched into `backtest/r93_kazi_smallcap/data/bars_smallcap_hist.duckdb` for future rounds.)

## Files
`backtest/r95_smallcap_momo/` — `r95_events.py`, `r95_sim.py`, `r95_search.py`, `r95_portfolio.py`, `run_main.bat`; `data/search_main.csv` (6,659 trade-level passes), logs.
