# R123 | Entry signals for the Simplified Engine

23 December 2026 · [Issue #849](https://github.com/sonawanedhiraj/openalgo/issues/849) · Research only

**Decision — keep the engine unchanged.** The strongest lead is a high-volume gap-up that reverses relative to peers by 09:30. The short side made money in each calendar sample at 5 basis points (bp) of adverse slippage per side. At the project's 10 bp assumption it lost money in 2025. This candidate emerged after inspecting results and has no untouched validation period.

## Short candidate and its limits

| Period | Trades | Net at 2 bp | Net at 5 bp | Net at 10 bp | Net at 15 bp |
|---|---:|---:|---:|---:|---:|
| 2024 | 103 | ₹10,601 | ₹7,810 | ₹3,159 | −₹1,492 |
| 2025 | 122 | ₹7,147 | ₹3,425 | −₹2,779 | −₹8,982 |
| 2026 through Dec 11, incomplete | 74 | ₹9,976 | ₹7,805 | ₹4,187 | ₹569 |
| **Total** | **299** | **₹27,725** | **₹19,041** | **₹4,568** | **−₹9,905** |

Aggregates are rounded independently. At 5 bp the short side won 142 of 299 trades (47.5%), averaged ₹64 net per trade and made money in 23 of 33 active months. Maximum closed-trade drawdown was ₹7,644, about 38% of the configured ₹20,000 equity. Removing the best trade or the best symbol in each year left each year positive at 5 bp. The available second half of 2026 lost ₹4,232. The approximate break-even cost was 11.58 bp per side overall but only 7.76 bp in 2025.

The 10,000-resample active-month bootstrap interval for cumulative 5 bp net was −₹7,743 to +₹44,746. At 10 bp it was −₹22,385 to +₹30,166. Both include losses. These are descriptive intervals conditional on observed months, without correction for selection or regime dependence. A one-minute extra delay reduced the 5 bp total to ₹12,434 and the 10 bp total to −₹2,041. The direction filter explains the apparent improvement. The 166 long selections lost ₹13,998 at 5 bp. Taking both sides earned ₹5,042 at 5 bp but lost ₹16,903 at 10 bp.

### Exact rule for a prospective paper test

1. At 09:30 IST, use only completed 09:15–09:29 bars. Require a complete prior session, price ≥₹100, at least ₹10 crore of traded value so far (close × volume proxy), an opening gap no larger than 15% in magnitude, and at least ten valid first-15-minute volume readings from the preceding twenty sessions. Require at least 50 eligible stocks.
2. Subtract the eligible universe's median open-to-now return from each stock's return. Require a relative move of at least one percentage point in magnitude, first-15-minute volume ≥3 times its same-window median, and an opening gap of at least 1% in the opposite direction to the relative move.
3. Rank both directions together by absolute relative move, ties alphabetically. **Only take the winner if it is a short.** Skip a long winner. Selecting the next-best short changes the experiment. The short condition is a gap up and relative weakness. Absolute price need not have fallen.
4. Enter at the 09:31 open. Risk per share is the greater of ₹1 and 1.5 times five-minute Wilder ATR14, seeded from the last 70 minutes of the prior session. Use the engine's ₹500 risk limit and ₹100,000 notional ceiling with a 15 bp allowance. One position per day, fixed stop one risk unit above entry, target two units below, liquidate at 15:10.
5. Freeze the rule before collecting new observations. Measure actual spreads, execution delay, rejected shorts and fill rates. Retain a complete session archive and evaluate on fresh data before any deployment decision.

## What was tested

The initial [plan](backtest/r123/PLAN.md) was committed as 35a7b8a91 before simulation. The 189 combinations cross seven entries (relative momentum and contrarian controls, volume drive, pullback, VWAP reclaim, exhaustion fade and failed breakout), three decision times, three directions and three exits. No rule passed. Six were positive in 2024 at 10 bp, one in 2025, none in 2026. The 2024 winner, 10:30 long momentum with fixed stop, earned ₹11,313 then lost ₹34,752 and ₹14,879. The strongest pooled control, 10:30 two-sided momentum with fixed stop, netted +₹11,106 at 5 bp and −₹10,560 at 10 bp.

The [exploratory extension](backtest/r123/EXTENSION.md) tested 84 combinations of earlier entries, same-time volume, prior range breaks and gap direction. The 09:30 against-gap rule with a 2R target was positive each year at 2 bp before separating directions. The short subset was discovered in attribution after the grid. It is outside the 273 combinations. No grid row was profitable in aggregate at 10 bp. None passed the predeclared stability checks. Do not treat repeated observations across rules as independent trades.

## Historify coverage

The running application locked the active database. The study read the local Historify pre-restore snapshot dated December 12 in read-only mode. NSE equities supplied 66,937,092 regular-session minute bars over 731 dates, January 1, 2024 through December 11, 2026. The yearly symbol counts were 252, 314 and 317. Earlier years had at most four NSE names per year. Data availability determines membership and can introduce survivorship bias. No external price feeds were substituted. The Historify NIFTY daily close moved from 21,741.9 to 25,921.8 (+19.2%) over the window. This price-only benchmark has different exposure from a leveraged intraday short.

No duplicate regular-session symbol-minutes were found. Each decision uses complete bars only through its cutoff. Dropped after ranking were 99 of 37,641 primary selections and 38 of 16,541 exploratory selections with incomplete execution paths, plus 22 primary selections sized to zero. No replacements. Missing outcomes can bias results. The 09:30 exploratory screen had 233, 246 and 148 eligible days respectively after warm-up. During September–November 2026 around 315 stocks typically had a 15:14 bar but only 106–108 had 15:29. The prior-session completeness requirement therefore excluded those months at 09:30.

A separate sensitivity run consistently used the 15:14 close as a proxy for the prior close and ended the ATR warm-up there. It restores 84 usable days in 2026. On 354 filled shorts, 5 bp net was +₹11,224, +₹3,007 and +₹8,850 by year, while 10 bp net was +₹6,111, −₹3,405 and +₹2,720. The proxy changes gap measurement and selection. The 2025 failure persists.

## Costs and execution

The strategy uses the existing engine's quantity calculation and, for the engine exit variant, its RR trail and global profit lock at minute closes. The other exits use initial stop only or initial stop plus 2R. The initial ATR uses completed five-minute ranges with a 14-bar mean seed. Entry signals see completed bars only. Fills use the open one minute after decision. Future coverage is checked separately. The simulator checks adverse extremes first, fills a stop gap at the worse open, caps favorable fills at the target and prices exits by 15:10. It does not reproduce three-second stop confirmation, market depth, price-band queues, tick rounding, short availability, broker-specific margin, rejection rates or order latency beyond the explicit delay. Slippage is a cash adjustment on each leg. It does not shift the trigger path. Capital is fixed without compounding or capital depletion stops. Risk limits constrain intended size, not gap losses.

Using the [Zerodha intraday fee schedule](https://zerodha.com/charges/), brokerage per leg is the lesser of ₹20 or 0.03%. The model applies NSE 0.00307%, SEBI 0.0001%, IPFT 0.0000001%, GST 18% on brokerage and those levies, sell STT 0.025% and buy stamp duty 0.003%. Recompute on adverse prices for 0, 2, 5, 10 and 15 bp per leg. This is a uniform schedule without historical tariff changes or contract-note rounding. The registry's stock assumption is 10 bp per leg. Lower slippage is hypothetical. A hand check of a 47-share short at ₹1,138.95 covered at ₹1,137.20 gives ₹82.25 gross less ₹106.98 slippage at 10 bp and ₹56.85 fees, or −₹81.58. All 299 short fills were independently reconstructed from bars.

## Reproduction and result files

Use Python 3.12 with the project environment, DuckDB 1.5.2, PyArrow 23.0.1, pandas and NumPy. Set PYTHONPATH to the repository root and LOG_FORMAT to %(message)s. Run from the repository root. DB is the read-only snapshot. Keep BASE, EARLY, MAIN_RESULTS and EARLY_RESULTS in separate private directories outside Git.

```text
python backtest/r123/prepare.py DB BASE
python backtest/r123/simulate.py BASE 2024 2025 2026
python backtest/r123/early.py BASE EARLY
python backtest/r123/score.py BASE MAIN_RESULTS
python backtest/r123/score.py EARLY EARLY_RESULTS
python backtest/r123/diagnostics.py BASE EARLY EARLY_RESULTS
python backtest/r123/sensitivity.py BASE EARLY_RESULTS
python backtest/r123/test_replay.py
```

Each grid has one row per specification. Net columns identify adverse bp per side. Year, half-year, drawdown, monthly, concentration and win metrics default to 10 bp. Lower26 and upper26 use 10,000 resamples of calendar-month totals including zero-activity months. The active-month analysis above separately evaluates the short attribution. Rank2024 uses development data alone. In directions.csv, −1 is short and +1 long. In latency.csv, minutes 16 and 17 mean 09:31 and 09:32 IST. No raw market database or live credentials are committed.
