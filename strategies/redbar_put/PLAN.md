# redbar_put — plan

## Why this exists

Backtest `backtest/redbar_fno` (2026-12-06) of Dr. Devendra Pratap Singh's
"Advanced Red Bar" setups 1–3 on 210 F&O stocks, 2024-01 → 2026-12:

- Only the **red-day breakdown shorts** have an edge on the stock (S1a +0.085%
  gross per trade, 59,272 trades, 76% of stocks positive). It survives only at
  ≤ 0.05% round-trip cost, hence the put.
- The improved book, chosen on 2024–25 and checked on 2026:
  - quality filter (body ≤ −0.9%, ≥ 50% of the universe red, max 5/day);
  - ITM1 put, nearest expiry ≥ D+4;
  - NIFTY-oversold skip;
  - ₹50k monthly stop;
  - stop to breakeven after 1R.
- Result: **₹11.5L over 1,138 trades** (2024 ₹3.36L, 2025 ₹3.58L, 2026 ₹4.56L),
  45% win, 23 of 35 months green — all on **Black-Scholes-priced puts**.

## What is not known (the reason it is sandbox)

1. **The daily-range check** (`range_check.py`): 8.6% of simulated prices never
   traded that day; capping them removes ₹1.4L (mostly 2024 and thin contracts).
2. **The real-fill check** (`dec2026/`, 1–11 Dec 2026, Kite 1m option bars):
   - real −₹10.6k vs simulated +₹5.9k on 14 trades;
   - the simulation buys ~1.5% cheaper and sells ~2.4% higher than real,
     ≈ ₹1,180 per trade.
   - At ~400 trades a year that would erase the edge. One week is not enough to
     say so.

So the deployment journals, for every trade, the **option quote at the decision
and at the exit** next to the **broker's fill**. `fill − quote` is the number
the backtest could not see.

## Pre-registered decision

Stay in sandbox. Go live only if **both** hold after **≥ 60 real sandbox fills**:

- net P&L > 0;
- the measured average entry + exit slippage per trade < ₹1,000.

Otherwise delete the strategy rather than re-tune it on the same data.

## Departures from the backtest

- **Flatten 15:14, not 15:20.** Stocks stop continuous trading at 15:15 (NSE
  closing auction since 2026-08-03), so every stock rule ends there.
- **Stop / target / breakeven read from the stock LTP** every `poll_interval_s`
  (default 5 s), not 1m bar highs and lows.
- **Zerodha's 500-lot OI rule** (#595): a put with fewer than 500 lots of OI is
  skipped. The backtest had no such filter.
- **Sandbox fills at the quote**, so real-money slippage is measured only once
  live. The sandbox measures the strategy's own price path and the
  quote-at-decision vs quote-at-fill drift.
