# R123 | Frozen experiment before P&L

Issue #849. Use the read-only Historify 2026-12-12 snapshot. NSE 1m, regular hours IST. 2024 development, 2025 validation, 2026 through the last full date test. Record all scenarios. No retuning after evaluation. Historical coverage and earlier rounds make this a chronological test, not a genuinely unseen live sample.

At 10:30, 11:30 and 13:30 separately, rank symbols with complete minutes so far, price at least INR 100 and INR 100 million traded by the decision (sum of minute close times volume). Require 50 eligible peers and a move of at least 1% relative to the median open-to-now return. Compute VWAP proxy from close and volume, location in session range, last 15-minute return, last 5-minute volume relative to prior 30 minutes and ATR14 on completed five-minute candles. Side follows the relative move except for fades.

- Drive: trend in outer 20% of range with price beyond VWAP and relative volume at least 1.5.
- Pullback: trend still beyond VWAP, last 15 minutes retrace 0.15% to 0.75%.
- Reclaim: relative trend crosses VWAP in its direction over the last 15 minutes.
- Exhaustion: fade a move at least 1% beyond VWAP after a 0.2% reversal in the last 15 minutes.
- Failed breakout: fade a fresh 15-minute extreme beyond the previous range that closes back inside with a reversal of at least 0.15%.
- Relative momentum and its opposite as controls.

Test long, short and either side separately. Select one highest absolute relative move per day per scenario, ties alphabetical. No replacement or overlapping exposure. Enter one minute after decision at the open. Use engine sizing with INR 500 risk, INR 100k max notional and max(1.5 ATR, INR 1) initial risk. Compare engine RR trail with global profit lock, fixed stop, and fixed stop plus 2R target. Stops first on ambiguous bars, gap-aware. Time exit 15:10. Reject missing execution paths and quantify. No overnight exposure.

Include intraday charges, 0/2/5/10/15 bp adverse slippage per side. Rank by 2024 net at 10 bp among rules with 30+ trades. Require 30+ trades and positive at 10 bp in each year, positive after removing the best day per year, a positive 2026 lower 95% month-block bootstrap bound and positive overall at 15 bp. Inspect half-years, drawdown, and selection multiplicity. Reject weak evidence. No runtime changes.
