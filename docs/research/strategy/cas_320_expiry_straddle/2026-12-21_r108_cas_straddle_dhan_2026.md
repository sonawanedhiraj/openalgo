# R108: cas_320_expiry_straddle on real Dhan expiry-day option bars (2026)

Issue #815. Scripts: `backtest/r107_r108_dhan_index/r108_cas_straddle.py`.

## Why now

R69 was parked as "INSUFFICIENT until >= 30 expiry sessions", because Kite drops expired weeklies and no expiry-day history existed. Dhan's rolling-option API serves the expiring weekly (`expiry_code 1`) as 1m bars up to 15:39. That gives 101 expiry sessions in 2026, 40 of them after the closing auction (CAS) started on 2026-08-03.

## Method (the pre-registered primary from PLAN.md, video-faithful)

- **Expiry days:** NIFTY on Tuesday and SENSEX on Thursday, moved to the prior trading day on holidays (e.g. 2026-11-23). Each day was confirmed against the market: the 15:29 ATM time value must be below 25% of the next weekly's. NIFTY has 50 days and SENSEX 51.
- **Strike:** ATM from the spot at 15:15:00 (the 15:14 bar).
- **Entry:** CE + PE at 15:20:00, using the close of the 15:19 bar.
- **Exit:** a 2x target net of charges, checked on every minute close up to 15:28, otherwise a hard exit at 15:28:00.
- **Size and costs:** 1 lot (NIFTY 65, SENSEX 20), Zerodha charges, slippage 0, 1 and 3% per leg.
- **Settlement:** the hold variants settle on the OFFICIAL index close (Dhan daily bar). Before CAS that close was a 30-minute average and differs from the last spot print by up to ~300 points; an earlier pass that used the last print showed a false pre-CAS profit.

**Cross-check against the strategy's own recorded sessions** (`cas_straddle_sessions`, 19 days):
- The backtest picks the same strike on 18 of 19 days.
- Its 15:20 straddle price is within a median 0.73 points of the recorded ask (spread about 0.5%). The prices are real.

## Results (1% slippage per leg)

| Variant | CAS n | CAS net Rs | CAS t | pre-CAS n | pre-CAS net Rs | pre-CAS t |
|---|---:|---:|---:|---:|---:|---:|
| **Primary: 2x target / 15:28** | 40 | **-38,821** | -2.74 | 61 | -8,867 | -3.68 |
| 1.5x target / 15:28 | 40 | -30,597 | -2.25 | 61 | -8,846 | -3.66 |
| 3x target / 15:28 | 40 | -40,983 | -3.05 | 61 | -9,465 | -4.02 |
| No target, exit 15:25 | 40 | -25,454 | -2.73 | 61 | -7,921 | -3.80 |
| No target, exit 15:28 | 40 | -40,983 | -3.05 | 61 | -9,465 | -4.02 |
| Hold to settlement | 40 | -45,471 | -2.67 | 61 | -6,471 | -2.43 |
| 2x target, else settle | 40 | -44,015 | -2.54 | 61 | -5,887 | -2.17 |
| Entry 15:21 / 2x | 40 | -36,657 | -3.50 | 61 | -9,189 | -4.48 |
| Entry 15:22 / 2x | 40 | -30,705 | -2.60 | 61 | -9,098 | -4.93 |
| Entry 15:15 / 2x | 40 | -46,156 | -3.50 | 61 | -4,461 | -1.19 |

- **Primary under CAS:** 20% win, median -Rs1,323 on a median Rs3,377 cost. That is -26% of the premium paid per expiry, and 2x was hit 2 times in 40.
- **Both underlyings lose:** NIFTY -Rs23.4k and SENSEX -Rs15.4k.
- **The result holds at 0% slippage** (-Rs36.2k).
- **The live record agrees:** across 18 recorded days the combined bid at 15:28 was a median 0.62x the 15:20 ask, and the best bid of the session reached 2x on 2 days.

## Verdict: **REJECT**

- Every variant loses in both regimes, with |t| > 2 in 19 of 20 cells.
- Under CAS, the straddle bought at 15:20 is priced above what the auction delivers. The video's large wins are the 2-in-40 tail.
- Recommendation: keep the sandbox recorder (it costs nothing and tracks the SEBI IIV/VWAP change), and never flip it to live. The ">= 30 sessions" condition is met: 40 CAS sessions.
