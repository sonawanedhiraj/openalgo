# R105: can filtering the false signals make redbar_put profitable? (issue #808)

**Verdict: no. REJECT for the put. One lead survives, and it is a different trade:
shorting the stock itself on rule C.**

## Method

- Rules were searched on **2024-2025 only**: 26 features known at the signal
  minute, then 575 combinations of up to three conditions (15 conditions).
- Five rules (A-E) and one vehicle test (V) were posted on #808 before any
  holdout was scored.
- **Holdout 1:** 2026 under the live rules on real Dhan put bars. A filtered
  signal frees its slot, so 1,498 more calls were made to price the trades that
  took those slots. Every filtered book is >= 99% priced.
- **Holdout 2:** 2021-2023 stock bars (174 of today's F&O names), never used for
  a Red Bar result.

## What discovery showed

- On 523 real-priced puts the stock had to fall about **0.51%** per trade to
  break even. The average priced trade fell 0.20%.
- 0 of 575 combinations reached 0.51% in both years (best three days excluded).

## Holdout 1: 2026, real put prices, 1 lot, 1% slippage per leg plus charges

Every rule is added on top of the live rules.

| Rule | Trades priced | Net | Per trade | Win | Net without best 3 | Max DD |
|---|---|---|---|---|---|---|
| No filter | 453 | -64,267 | -142 | 39.7% | -1,85,743 | -2,39,837 |
| A: turnover >= Rs500 cr | 242 | -85,121 | -352 | 40.5% | -1,34,601 | -1,81,440 |
| B: A + body <= -1.5% | 78 | -60,139 | -771 | 42.3% | -1,04,134 | -1,36,357 |
| **C: A + 5-day return >= 0** | 132 | **+6,117** | +46 | 44.7% | **-50,418** | -95,996 |
| D: turnover >= Rs300 cr + gap > 0.5% | 133 | -21,596 | -162 | 41.4% | -77,515 | -90,613 |
| E: A + body <= -1.2% + DTE >= 10 | 101 | -31,821 | -315 | 41.6% | -80,378 | -1,02,630 |

C clears four of the five 2026 tests and fails "positive without its best three
trades". Its t is 0.08, it has 5 green months of 12, and it loses Rs56,504 at 2%
slippage. That is breakeven noise, not a profitable strategy.

The unfiltered net differs from R104 (-55,102 on 443 trades) because this
variant takes the stock-to-spot factor from the signal and flatten minutes
(historify was locked by the running app), which moves a few strikes.

## Holdout 2: stock move in our favour, gross, all signals

| Rule | 2021 | 2022 | 2023 | 2021-23 | 2026 |
|---|---|---|---|---|---|
| No filter | 0.277% | 0.255% | -0.023% | 0.170% | 0.160% |
| A | 0.461% | 0.187% | 0.238% | 0.341% | 0.150% |
| B | 0.427% | 0.479% | 0.850% | 0.581% | 0.156% |
| **C** | 0.652% | 0.269% | 0.424% | **0.499%** | 0.208% |
| D | 0.342% | 0.432% | 0.122% | 0.292% | 0.220% |
| E | 0.536% | 0.270% | 0.562% | 0.494% | 0.112% |

The filters do pick better stock moves. They are still too small to pay for a put.

## The lead: rule C, short the stock (V)

First five signals a day, plain 2R / 15:20 exit, 0.10% round-trip cost:

| | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---|---|---|---|---|---|
| Trades | 118 | 54 | 88 | 326 | 216 | 217 |
| Net per trade | 0.640% | 0.169% | 0.201% | 0.361% | 0.560% | 0.149% |

- Holdout years only (2021-23 + 2026): 477 trades, **+0.282% net**, day-level t
  2.48; +0.183% without the best three days; t 1.47 at 0.20% cost.
- On the same days C beat the other signals by 0.188% (t 2.01).
- 2026 with the **live** exits (breakeven, 15:14): +0.136%, t 1.00, and about zero
  without the best five days.

Why this is only a lead: C is the best of five rules, so its t is flattered;
2021-23 uses today's F&O list (survivorship); fills are at the signal-minute close; and
the most recent year is the second weakest.

## Decision

- No live config change. redbar_put stays in sandbox and no filter is added.
- If the lead is pursued, paper-trade rule C as an MIS stock short, with the rule
  fixed now. It is not deployable on this evidence.

Scripts: `backtest/redbar_fno/r105_filters/`.
