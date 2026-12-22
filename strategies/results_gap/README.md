# results_gap: trade the gap after quarterly results

Buys or sells F&O stocks that open far from their last price after a results
filing made outside market hours, and holds up to three sessions.

| Step | Rule |
|---|---|
| 09:20 | Read NSE results filings. Only the first filing for a quarter counts. |
| 09:30, rule A | Stock down 5% or more from the last price before the filing: **short**. |
| 10:30, rule B | Gap of 3% or more either way, NIFTY up over 20 sessions, and the stock moved further the same way since 09:30: **trade with the gap**. |
| Limit | 4 open trades, biggest gap first. |
| Exits | 7% against at any time; 2% against at 15:10 on day 1; otherwise 15:14 on day 3. All judged on the stock price. |

**What is traded** is a setting on `/strategies/results_gap`:

| Choice | Buy signal | Sell signal |
|---|---|---|
| Cash | buys shares for the set amount | skipped: delivery shares cannot be shorted |
| Futures (default) | buys the stock future | sells the stock future |
| Options | buys an in-the-money call | buys an in-the-money put |

Orders go to the sandbox until the page's own toggle says live.

Code: `services/results_gap_service.py` (rules and jobs),
`services/nse_results_feed.py` (filings), `database/results_gap_db.py`,
`blueprints/results_gap.py`. Evidence and live gate: [PLAN.md](PLAN.md).
