# R111 — Initial-balance range reversal on wide first-hour days (issue #821)

Written before any result was computed.

## Strategy (operator's description, made exact)

- **Initial balance (IB):** high and low of 09:15–10:15 IST (1m bars 09:15..10:14).
- **Wide day:** IB range >= K x the mean IB range of the previous 20 trading days. Primary K = 1.25.
- **Entries (10:15–14:30):** long when price touches `IB_low + 0.10 x range`; short when it touches
  `IB_high - 0.10 x range`. A limit order: fills at the zone price, or at the bar open if the bar
  opens through it. One position at a time; at most one trade per side per day.
- **Stop:** 0.10 x range beyond the IB edge (long: `IB_low - 0.10 x range`). Risk = 0.20 x range.
- **Target:** primary 2R (0.40 x range from entry). Variant T_EDGE: the opposite IB edge.
- **Time exit:** 15:15 close (index 1m is padded flat after 15:15 since the 2026-08-03 auction).
- **Same-bar ambiguity:** if a bar touches both stop and target, the stop is assumed.
  If the entry bar also touches the stop, the trade is a stop.

## Data and costs

- historify `NSE_INDEX` 1m, NIFTY and BANKNIFTY, 2015-01 to 2026-12. Spot is used as the futures
  proxy (intraday basis drift is ignored).
- Cost: 6 bps of notional per round trip (R77 measured 5.95 bps for NIFTY futures, charges +
  spread), plus 2 bps extra slippage on stop exits (market order). Gross also reported.

## Splits

Train 2015–2020, validate 2021–2023, holdout 2024-01-01 → 2026-12.

## Pass checks (all must hold, per index, primary variant)

1. Net mean bps/trade > 0 with day-clustered t >= 2.0 on the full sample.
2. Net positive in train, validate AND holdout.
3. >= 8 of 12 calendar years net positive.
4. Plateau: net positive at K = 1.0, 1.25, 1.5 and zone 0.05 / 0.10 / 0.15.
5. The wide-day filter must matter: K = 1.25 net bps/trade > the same rules on non-wide days (K < 1.25).

Anything less is REJECT.
