# Round 92 — Rashed Kazi "first 15-minute momentum" (Upsurge Club video, 2026-11-25)

**Verdict: REJECT (F&O universe). Not tested on the universe the trader actually uses (non-F&O cash stocks with 20% circuits).**

Source: YouTube `Bc9g4FzVJoo`, "Find High Momentum Stocks In First 15 Minutes! | Ft. Rashed Kazi" (Hindi transcript).
Claimed: 50–60% win rate, ~1:3 risk-reward, "not for beginners". No trade log shown beyond hand-picked examples.

## Rules as stated → as coded (pre-registered before any P&L)

| Video rule | Coded as |
|---|---|
| Wait 15 min; first 15m candle +7–10% vs yesterday's close | 09:15–09:29 1m bars aggregated; close / prev daily close − 1 in [7%, 10%] |
| Skip candles with a big upper shadow | close in the upper half of the candle range |
| Price > ₹100, avg daily volume > 1 lakh | prev close ≥ 100; 20-day mean daily volume ≥ 100,000 shares |
| First 1h candle above hourly 200 EMA | first-candle close > EMA200 of hourly closes through D-1 (the 1h candle closes at 10:15, after entry — using it would be look-ahead) |
| Daily resistance above; upper circuit at/above it | nearest daily pivot high (5/5) in last 250 sessions above the first-candle high, ≤ prev close +20% (circuit proxy; F&O names have no circuit) |
| Buy when the next 15m candle breaks the first candle's high | buy-stop at first-candle high, 09:30–09:44 (gap-through fills at the 1m open) |
| Target = resistance; reward should be ~3× risk | limit at resistance; require reward ≥ 2× risk |
| Stop 2–3%; 50% of first candle is the last boundary | hard stop = max(first-candle midpoint, entry −3%) on 1m lows |
| Exit when a 15m candle closes below the 9 EMA | exit at the 15m close (EMA9 on 15m closes, warmed on prior days) |
| Intraday | time exit at the 15:15 1m open |

Variants (all reported, no search): K0 faithful; K1 no resistance/target; K2 = K1 with no 10% cap; K3 = K1 with entry window to 10:14; K4 minimal (band + breakout + EMA9 only, midpoint stop); K5 = K1 on the 5–7% band (control); K6 = K1 entering at 09:30 open without the breakout trigger (control).

## Data and costs
- 1m bars, PIT F&O membership: R81 store 2018-12 → 2025-03, R82 store 2025-04 → 2026-11-13 (≤271 symbols). **2024 is nearly missing in the 1m store (R88 note)** — 6 candidate days in 2024.
- Protocol intraday costs: ₹20/order cap, STT 0.025% sell, exchange 0.00307%, SEBI, stamp 0.003% buy, GST; **0.10%/side slippage** (also 0.20%/side shown).
- Sizing: ₹10,000 risk per trade on ₹10 lakh, notional capped at ₹10 lakh.
- Hand-validated: POWERINDIA 2026-08-10 (entry 35,450 at 09:30, stop 34,837.5, 16 sh, EMA9 exit 36,050 at the 14:15 bar close) → gross ₹9,600 − charges ₹1,395.2 = **₹8,204.8**, matches the harness to the rupee.

## Results (net of costs)

| Variant | Trades | Win % | Gross %/tr | Net %/tr | t | Net @0.2% slip | Payoff | PF | ₹ total | ₹/active yr | Max DD ₹ | Sharpe (mo) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| K0 faithful | 18 | 61.1 | 0.96 | 0.72 | 1.16 | 0.52 | 1.21 | 1.91 | 66,097 | 9,442 | −23,599 | 0.39 |
| K1 no res/target | 115 | 47.0 | 0.57 | 0.33 | 1.15 | 0.13 | 1.76 | 1.56 | 2,77,625 | 39,661 | −78,792 | 0.62 |
| K2 ≥7% no cap | 135 | 45.9 | 0.65 | 0.40 | 1.30 | 0.20 | 1.82 | 1.55 | 3,43,233 | 49,033 | −1,05,317 | 0.67 |
| K3 entry to 10:14 | 134 | 47.0 | 0.57 | 0.32 | 1.23 | 0.12 | 1.70 | 1.51 | 2,86,847 | 40,978 | −97,862 | 0.56 |
| K4 minimal | 161 | 44.7 | 0.54 | 0.29 | 0.98 | 0.09 | 1.71 | 1.38 | 2,85,821 | 35,728 | −1,40,826 | 0.48 |
| K5 5–7% (control) | 201 | 44.8 | 0.42 | 0.17 | 0.89 | −0.03 | 1.65 | 1.34 | 3,03,713 | 37,964 | −1,32,307 | 0.58 |
| K6 no trigger (control) | 186 | 39.8 | 0.45 | 0.20 | 1.00 | 0.00 | 1.95 | 1.29 | 2,79,924 | 39,989 | −1,37,325 | 0.44 |

Train 2019–23 vs holdout 2024–26 (net %/trade): K0 +0.33 (n 9) / +1.11 (n 9); K1 +0.19 / +0.58; K2 +0.32 / +0.56; K4 +0.12 / +0.62; K5 +0.32 / −0.11.
By year (K2): 2019 +0.59, 2020 −0.26, 2021 +1.06, 2022 −0.03, 2023 +0.25, 2025 −0.00, 2026 +0.81.
Exit mix (K1): EMA9 66 trades +1.08%, stop 35 −2.54%, time 14 +3.95%.

## Why REJECT
1. **The faithful rules almost never fire on F&O stocks: 18 trades in ~7 years.** The resistance + reward/risk gate removes ~85% of breakouts. Not a tradeable cadence.
2. **The relaxed versions have a small, insignificant edge:** +0.3–0.4%/trade net, t ≈ 1.2, halves at 0.2% slippage (realistic on a stock already up 7–10% at 09:30). ~₹40–50k a year on ₹10 lakh (~4–5%) — **below an FD** and Sharpe 0.6–0.7 vs the V_BLD_B bar of 1.41; max DD ≈ 2 years of profit.
3. **The claimed profile does not reproduce:** win rate 45–47% (not 50–60%) with payoff ~1.8 (not 1:3). The faithful K0 shows 61% but on n = 18.
4. Controls are only weakly worse: no breakout trigger (K6) gives +0.20%, the 5–7% band +0.17% — the 7% threshold and the breakout add ~0.1–0.2%/trade, inside the noise.

## What was not tested (the open question)
Kazi trades **cash-segment small/mid caps with 20% circuits**, where 7–10% first candles are common and the circuit-above-resistance logic is real. Our 1m stores hold only F&O names. Testing his actual universe needs 1m history for ~2,000 non-F&O NSE stocks (Kite historical API, ~60-day minute windows → ~24k requests, a few hours at the rate limit), plus survivorship handling for delisted names. Recommended only if this family is a priority; R70/R74/R88 already show opening momentum edges on F&O names are thin after costs.

## Files
Harness `backtest/r92_kazi_open15/` — `s1_candidates.py` (first-candle scan), `s2_bars.py` (15m/60m resample, candidate-day 1m), `s3_sim.py` (rules, variants, costs). Trades: `backtest/r92_kazi_open15/data/trades.parquet`.
Note: the mounted 1m stores threw transient checksum/short-read errors under parallel IO in the Cowork VM; all stages run with `threads=1` and write via `.tmp` + rename. A partial `data/m1_cand.parquet` from a failed run is orphaned (unused; delete it).
