# R123 exploratory extension

The original test has been viewed. Treat every period below as exploratory. No independent holdout remains.

Use 09:30, 09:45, 10:00 and 10:30. Same price, liquidity, delay, portfolio, exit and cost constraints. Use at least ten of the previous twenty session observations to estimate median same-time volume. Require a valid preceding session close and exclude apparent opening gaps over 15%. Seed ATR using the last 70 minutes of the previous session before processing the new day.

Rank by absolute market-relative open-to-now return above 1%. Follow that direction. Test both sides together. Compare plain momentum with 3x relative volume, 3x plus prior-day range breakout, 3x plus aligned 1% gap, 3x plus a move against a 1% gap, and the 3x candidate with the largest volume multiple. Include a separate event rule using absolute return since previous close of at least 3% with 3x volume and aligned intraday direction. Use the same rejection criteria. No further parameter sweeps.
