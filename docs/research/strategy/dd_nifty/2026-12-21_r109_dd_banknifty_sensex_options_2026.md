# R109: DD rules on BANKNIFTY and SENSEX options, real Dhan bars, 2026

Issue #817. Script: `backtest/r107_r108_dhan_index/r109_dd_bnf_sensex.py` (PR #816). This round runs the R107 rules **unchanged**: the same four filters, entries 09:20-14:30, and an exit on a Supertrend flip or at 15:15.

| | BANKNIFTY | SENSEX |
|---|---|---|
| Signal data | Dhan index 1m (id 25) to 5m | Dhan index 1m (id 51) to 5m |
| Option traded | nearest **monthly** (no weeklies since Nov 2024) | nearest **weekly** |
| Lot (2026) / strike step | 30 / 100 | 20 / 100 |
| Trades / priced | 158 / 157 (all exits at traded closes) | 155 / 152 (2 exits at the intrinsic floor) |

- The index bars (2025-12-01 to 2026-12-18) were fetched in 26 calls; December 2025 is indicator warm-up only.
- The one unpriced BANKNIFTY trade is 2026-02-01, a Sunday session with no option data.
- SENSEX had two big winners whose strike ran past the stored +-10 band. Their exits are priced at intrinsic value, a lower bound for a bought option. One SENSEX trade (2026-09-15, +44 points) stays unpriced, as do the two Sunday-session trades.
- Fills are traded-minute closes only, with Zerodha charges.

## Results (ATM, 1 lot)

| | Net, 0% slip | Net, 1% slip | Net, 2% slip | t @1% | Win % | Max DD @1% |
|---|---:|---:|---:|---:|---:|---:|
| BANKNIFTY | +1,00,163 | **+30,920** | -38,323 | 0.47 | 42.7 | -59,339 |
| SENSEX | +96,232 | **+70,466** | +44,700 | 1.25 | 37.5 | -30,415 |
| NIFTY (R107, weekly) | +84,446 | +56,648 | +28,856 | 1.04 | 39.6 | -23,815 |

Splits at 1% slippage:

| | BANKNIFTY | SENSEX | NIFTY (R107) |
|---|---:|---:|---:|
| Long / CE | **+50,029** | +3,069 | -15,646 |
| Short / PE | -19,108 | **+67,397** | **+72,295** |
| Expiry-day trades | +20,010 (7) | +52,059 (30) | +38,710 (28) |
| Best month | Nov **+79,491** | Nov +30,515 | Mar +33,710 |
| Total without the best month | **-48,571** | +39,951 | +22,938 |
| Positive months | 6 / 12 | 6 / 12 | 5 / 12 |

ITM1 and OTM1 strikes are worse on both: BANKNIFTY +Rs14.3k / +Rs26.4k, SENSEX +Rs11.4k / +Rs29.1k at 1% slippage.

The exit split is not a usable rule. For BANKNIFTY at 1%, trades held to 15:15 made +Rs2.35L and Supertrend-flip exits lost Rs2.04L, but which exit a trade gets is only known afterwards: a trade that never flips is by definition one that kept going.

## Verdict: **REJECT for deployment, all three indices**

- Net profit is positive at 1% slippage on each index, but no t-statistic reaches 2.
- **The side that makes money flips between indices.** BANKNIFTY makes it on calls; SENSEX and NIFTY on puts. R107's "shorts only" idea does not carry over to BANKNIFTY (puts -Rs19k), so it was a NIFTY-2026 feature, not a property of the rules.
- **BANKNIFTY is one month.** November made +Rs79k; the rest of the year lost Rs48.6k, and at 2% slippage the year is negative. Monthly options cost more to buy than weeklies.
- SENSEX is the strongest of the three (+Rs70k, t 1.25), but 30 expiry-day trades made Rs52k of that.

The honest test that is still possible: fix one rule set before looking (for example, all three indices, both sides) and run 2025, where the Dhan store has the same bars. No 2026 result should choose the rule.
