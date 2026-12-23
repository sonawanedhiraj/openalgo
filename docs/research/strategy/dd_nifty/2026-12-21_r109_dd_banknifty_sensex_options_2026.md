# R109: DD rules on BANKNIFTY and SENSEX options, real Dhan bars, 2026

Issue #817. Script: `backtest/r107_r108_dhan_index/r109_dd_bnf_sensex.py` (PR #818). This round runs the R107 rules **unchanged**: the same four filters, entries 09:20-14:30, and an exit on a Supertrend flip or at 15:15.

> **Revised 2026-12-21 (official-close pivots).** The pivots now come from the official daily close, not yesterday's 15:25 5m close; see the note in the R107 report. No verdict changes.

| | BANKNIFTY | SENSEX |
|---|---|---|
| Signal data | Dhan index 1m (id 25) to 5m | Dhan index 1m (id 51) to 5m |
| Pivots | Dhan official daily bars | Dhan official daily bars |
| Option traded | nearest **monthly** (no weeklies since Nov 2024) | nearest **weekly** |
| Lot (2026) / strike step | 30 / 100 | 20 / 100 |
| Trades / priced | 159 / 158 (all exits at traded closes) | 155 / 152 (2 exits at the intrinsic floor) |

- The index bars (2025-12-01 to 2026-12-18) were fetched in 26 calls; December 2025 is indicator warm-up only.
- The one unpriced BANKNIFTY trade is 2026-02-01, a Sunday session with no option data.
- SENSEX had two big winners whose strike ran past the stored +-10 band. Their exits are priced at intrinsic value, a lower bound for a bought option. One SENSEX trade (2026-09-15, +44 points) stays unpriced, as do the two Sunday-session trades.
- Fills are traded-minute closes only, with Zerodha charges.

## Results (ATM, 1 lot)

| | Net, 0% slip | Net, 1% slip | Net, 2% slip | t @1% | Win % | Max DD @1% |
|---|---:|---:|---:|---:|---:|---:|
| BANKNIFTY | +1,04,418 | **+35,855** | -32,707 | 0.55 | 42.4 | -59,235 |
| SENSEX | +89,103 | **+63,555** | +38,006 | 1.12 | 36.8 | -31,912 |
| NIFTY (R107, weekly) | +76,997 | +49,109 | +21,227 | 0.89 | 39.2 | -27,281 |

Splits at 1% slippage:

| | BANKNIFTY | SENSEX | NIFTY (R107) |
|---|---:|---:|---:|
| Long / CE | **+42,822** | -6,415 | -19,799 |
| Short / PE | -6,966 | **+69,970** | **+68,908** |
| Expiry-day trades | +20,010 (7) | +45,396 (32) | +36,481 (27) |
| Best month | Nov **+76,160** | Nov +30,515 | Mar +33,710 |
| Total without the best month | **-40,305** | +33,040 | +15,399 |
| Positive months | 4 / 12 | 7 / 12 | 5 / 12 |

ITM1 and OTM1 strikes at 1% slippage: BANKNIFTY +Rs39.9k / +Rs30.7k, SENSEX +Rs60.4k / +Rs55.3k. Neither beats ATM by enough to matter.

The exit split is not a usable rule. For BANKNIFTY at 1%, trades held to 15:15 made +Rs2.33L and Supertrend-flip exits lost Rs1.97L, but which exit a trade gets is only known afterwards: a trade that never flips is by definition one that kept going.

## Verdict: **REJECT for deployment, all three indices**

- Net profit is positive at 1% slippage on each index, but no t-statistic reaches 2.
- **The side that makes money flips between indices.** BANKNIFTY makes it on calls; SENSEX and NIFTY on puts. R107's "shorts only" idea does not carry over to BANKNIFTY (puts -Rs7k), so it was a NIFTY-2026 feature, not a property of the rules.
- **BANKNIFTY is one month.** November made +Rs76k; the rest of the year lost Rs40k, and at 2% slippage the year is negative. Monthly options cost more to buy than weeklies.
- SENSEX is the strongest of the three (+Rs64k, t 1.12), but 32 expiry-day trades made Rs45k of that.

The honest test that is still possible: fix one rule set before looking (for example, all three indices, both sides) and run 2025, where the Dhan store has the same bars. No 2026 result should choose the rule. (Done as R110: it fails.)
