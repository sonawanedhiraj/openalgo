# R111 — Initial-balance range reversal on wide first-hour days (issue #821)

**Verdict: REJECT.** It loses on NIFTY and BANKNIFTY, in every split and in 23 of 24 index-years.
It loses before costs as well as after.

## Rules tested

The rules and pass checks were committed before any result was run
(`backtest/r111_ib_range/PREREGISTRATION.md`):

- **Initial balance (IB):** the 09:15–10:15 high and low.
- **Wide day:** the IB range is at least 1.25× its 20-day average.
- **Entry:** long at IB low + 10% of the range, short at IB high − 10%. Entries are taken 10:15–14:30.
- **Stop:** 10% of the range beyond the IB edge.
- **Target:** 2R, or the opposite edge of the range. Exit at 15:15 if neither is hit.
- **Costs:** 6 bps per round trip for futures, plus 2 bps on stop exits.
- **Data:** index 1-minute bars, 2015-01 → 2026-12.

## Primary result (K = 1.25, zone 10%)

| Index | Target | Trades | Win % | Gross bps/trade | Net bps/trade | t (day-clustered) | Net per lot, 12 yrs |
|---|---|---|---|---|---|---|---|
| NIFTY | 2R | 726 | 29 | −2.8 | −10.2 | −11.0 | −₹7.3L |
| NIFTY | Opposite edge | 716 | 19 | −1.7 | −9.3 | −6.9 | −₹6.6L |
| BANKNIFTY | 2R | 714 | 33 | −1.3 | −8.6 | −6.3 | −₹6.2L |
| BANKNIFTY | Opposite edge | 703 | 23 | +1.0 | −6.5 | −3.2 | −₹4.9L |

- **Every split is negative:** train, validate and holdout, for both indices and both targets.
- **Net-positive years:** 0 of 12 on NIFTY, 1 of 12 on BANKNIFTY (opposite-edge target 2017, +₹378).
- **Parameter grid:** of 48 combinations of K, zone and target, the only net-positive one is
  BANKNIFTY K = 2.0, zone 15%, opposite-edge target: +1.1 bps, t 0.13, on 128 trades. That is noise.

## Why it fails

1. **The premise is mostly false.** On wide days, price stays inside the IB for the rest of the
   day only **8%** of the time on NIFTY and **11%** on BANKNIFTY. One side breaks **80%** of the
   time. Each break is a stopped-out fade.
2. **The wide-day filter does help, but only a little.** Wide days break both sides less often
   (11% vs 28%) and stay inside more often (8% vs 2%), so gross is slightly better than on normal
   days. It is still not positive.
3. **The cost is about a third of the risk.** On wide days the median IB range is 80 bps on NIFTY,
   so the risk per trade is 16 bps. A 6 bps round-trip cost is 0.37R. At 2R, breaking even needs
   a win rate of about 46%; the strategy wins 29–33%.

## Caveats

- **Spot is used as the futures proxy.** This ignores intraday basis drift, which is small.
- **When one bar hits both the stop and the target, the stop is assumed.** That needs a 1-minute
  bar wider than about 48 bps (3R), which is rare. The gross edge is already negative or zero, so
  the assumption cannot be what makes the strategy lose.
- **Options cannot rescue it.** A vehicle can only change cost and convexity. With the underlying
  move worth zero or less, an ATM option buyer also pays theta and spread.
