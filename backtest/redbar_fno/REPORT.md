# Red Bar setups 1–3 (Dr. Devendra Pratap Singh, Upsurge Club) — F&O stocks backtest

Run: 2026-12-06 · Data: `db/historify.duckdb`, NSE 1-minute bars, 210 F&O stocks, 2024-01-01 → 2026-12-01
(IDEA and YESBANK failed on tick-sized ranges and are excluded). ~1.13M trades across all variants.
Code: `redbar_bt.py` (rules), `run_fno.py` (runner, resumable), `summarize_fno.py` (scoring) → `summary_fno.csv`.

## Rules tested
- **S1** first 5-min candle POB band (0.44–0.56). Red first candle → short after a 5-min close below the band;
  `S1a` enters at that close (SL = first-candle high), `S1b` enters on a retest of the band.
- **S2** next red 5-min bar closing below the POB. `S2a` = break of its low within 30 min, `S2b` = retest of its POB.
  SL = red-bar high.
- **S3** counter-trend break of a 30-min "barricade" back toward the 30-min 5 EMA.
- `green` = mirror image on a green first candle. `k1`/`k2` = 1R/2R target. Flat 15:20, entries to 14:30, SL first if
  SL and target sit in the same 1-min bar.
- Returns are % of the stock price; costs are round-trip % of the underlying.

## What works
Only the **red-day breakdown shorts**: S1a and S2a on red first-candle days.

| Variant | Trades | Avg %/trade gross | Net @0.05% | Net @0.10% | Daily Sharpe gross | Stocks positive (gross) | 2024 / 2025 / 2026 gross |
|---|---|---|---|---|---|---|---|
| S1a_break_red_k2 | 59,272 | +0.085% | +0.035% | −0.015% | 1.56 | 76% | 0.12 / 0.12 / 0.03 |
| S2a_break_red_k2 | 48,460 | +0.063% | +0.013% | −0.037% | 1.51 | 84% | 0.08 / 0.06 / 0.05 |

- Edge is broad (most stocks) and present every year, but it is **0.1R per trade** and shrinks in 2026.
- It survives only at ≤0.05% round-trip cost → stock **futures** at best; stock **options** spreads will eat it.
- Net Sharpe at 0.05% cost: 0.22 (S1a k2). Well below the V_BLD_B bar (~1.41).
- Green/long mirrors, retest entries, and S3 do not work on stocks (S3 was the only NIFTY candidate; it fails here).

## Caveats
- Universe is today's F&O list → survivorship bias. Some names have only ~1 year of 1-min history.
- Our reading of a loosely-specified, video-only method; the remaining 4 setups are paid content.

## Improved book on ITM puts (2026-12-13 follow-up)
Signal `S1a_break_red_k2`, traded as **1 lot of the ITM1 put** (one strike above ATM, nearest expiry >= D+4).
Day filters: first-candle body <= -0.9%, >= 50% of the universe opened red, skip the day if NIFTY prev close
<= -3% vs its 20-day SMA or the 5-day return <= -3% ("oversold"), max 5 signals/day, monthly stop at -Rs50k.
Exit: stop at the first-candle high, moved to breakeven once 1R in favour, target 2R, flat 15:20 (judged on the stock).
Option prices are **Black-Scholes** with IV from the NSE bhavcopy closes (D-1 / D); 1% slippage per leg + full charges.

| Period | Trades | Win % | Net @1% slip | Net @2% slip | Max DD | Green months |
|---|---|---|---|---|---|---|
| 2024-01 -> 2026-11-13 | 1,138 | 45.4% | +Rs11.51L | +Rs6.06L | -Rs1.21L | 23/35 |
| 2026 only | - | - | +Rs4.56L | - | - | 8/11 |

Code: `options_tune.py`, `options_final.py`, `exit_variants.py`, `exit_variants_price.py`, `trail_variants.py`,
`trail_price.py` -> `exit_variants_priced.csv`, `trail_monthly_2026.csv`.

### Check 1 - simulated prices inside the bhavcopy day range (`range_check.py`)
8.6% of trades priced an entry or exit outside that contract's own daily high-low. Clamping to the range cuts
the net from **Rs10.84L to Rs9.42L** (2024 3.29L -> 2.12L, 2025 3.59L -> 3.37L, 2026 3.95L -> 3.94L).
Thin contracts are the problem: < 20 contracts traded the day before -> 79% of prices impossible; > 500 -> 4%.

### Check 2 - REAL Kite 1m option prices (`dec2026/run_dec.py`, `dec2026/run_nov.py`)
Same frozen rules, entry = open of the minute after the signal, exit = close of the exit minute.
Kite serves 1m history only for unexpired contracts, so this is possible only from 2026-11-20 (the 29-Dec series).
OpenAlgo's historify holds no NFO bars at all (checked all 1,123 backtest contracts + 27 open15 contracts).

| Period | Trades | Win % | Net @0.5% | Net @1% | Net @2% |
|---|---|---|---|---|---|
| 2026-11-20 -> 11-30 | 9 | 44% | +Rs46,434 | +Rs43,196 | +Rs36,721 |
| 2026-12-01 -> 12-11 | 15 | 40% | -Rs7,284 | -Rs11,155 | -Rs18,900 |
| **Combined** | **24** | **42%** | **+Rs39,150** | **+Rs32,041** | **+Rs17,821** |

23 Nov (+Rs54.8k, of which APLAPOLLO target +Rs37.5k) carries the result - one trade decides the sign.

### Check 3 - simulation vs real on the same December trades (`dec2026/sim_compare.py`)
BS-from-bhavcopy sim -Rs22,227 vs real -Rs11,155; excluding APLAPOLLO (its put first traded at 12:17)
sim +Rs5,897 vs real -Rs10,641 -> the sim is **~Rs1,180/trade optimistic**. Median entry error -1.5%, exit +2.4%;
trade sign agrees 87% of the time.

### Verdict
**WATCH -> sandbox measurement.** The stock-level edge is real and broad; the option P&L rests on simulated prices
that are optimistic, and only 24 real-price trades exist. Deployed as `strategies/redbar_put` (issue #791, PR #792)
to collect real quotes and fills; live gate in its PLAN.md (>= 60 real fills, net > 0, slippage < Rs1,000/trade).
