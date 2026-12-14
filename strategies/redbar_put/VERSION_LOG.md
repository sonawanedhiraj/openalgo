# redbar_put — Version Log

## v0.1.0 — 2026-12-13

Initial ship, sandbox measurement deployment (`deployable: true`, default
sandbox through `resolve_order_mode`).

- **Arm 09:20:20:** first 5m candles from the scanner aggregator, with a history
  API fallback below 50% coverage.
  - Day filters: red share ≥ 0.5, NIFTY not oversold (−3%), monthly stop ₹50k.
  - Qualifier: body ≤ −0.9%.
- **Scan every 5 min (09:25:20–14:30:20):** a closed 5m bar below
  `c1_low + 0.44 × range` signals.
  - The earliest 5 per day are traded; the rest are journalled `skipped`.
  - Each trade buys 1 lot of the ITM1 put (expiry ≥ D+4), MIS MARKET.
  - Puts with OI below 500 lots are skipped.
- **Monitor (every 5 s):** stock stop at the first-candle high, 2R target,
  breakeven after 1R.
- **Flatten 15:14**, retry 15:16. **EOD summary 15:35.**
- Every trade also records the stock-short counterfactual (numbers only).
