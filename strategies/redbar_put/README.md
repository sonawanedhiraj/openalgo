# redbar_put — Red Bar setup 1 via ITM puts (sandbox)

Shorts F&O stocks on red opening days by **buying 1 lot of the ITM put**.

- **09:20:20 day verdict:** at least 50% of the F&O universe printed a red first
  5-minute candle, NIFTY not oversold, month not stopped.
- **Qualifier:** first candle red with body ≤ −0.9%.
- **Signal (every 5 min, 09:25–14:30):** a closed 5m bar below
  `c1_low + 0.44 × c1_range`. The earliest 5 per day are traded.
- **Exits on the stock:** stop at the first-candle high, 2R target, stop to
  breakeven after 1R, flatten 15:14.
- **Monthly stop:** no new entries once the month's real net ≤ −₹50,000.

Code: `services/redbar_put_service.py`, `database/redbar_put_db.py`,
`blueprints/redbar_put.py` (`/redbar_put/api/{status,config,trades,days,pause,resume}`),
card on `/strategies/redbar_put`. Plan and evidence: [PLAN.md](PLAN.md).
