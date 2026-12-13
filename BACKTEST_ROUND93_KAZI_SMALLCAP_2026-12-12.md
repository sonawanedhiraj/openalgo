# Round 93 — Rashed Kazi "first 15-minute momentum" on SMALL/MICRO caps (his actual universe)

**Verdict: REJECT.** Same pre-registered rules and variants as R92 (see `BACKTEST_ROUND92_KAZI_OPEN15_MOMENTUM_2026-12-12.md`), now on the universe the trader uses.

## Data
- Universe: current Nifty Smallcap 250 + Nifty Microcap 250 EQ constituents (495; 448 had >=1 day with high >= +7% vs prev close). **Survivorship bias: today's lists, no delisted names — results are, if anything, flattering.**
- 1m bars 2024-10-25 → 2026-12-11 from Kite into a SEPARATE store `backtest/r93_kazi_smallcap/data/bars_smallcap.duckdb` (83.7M rows, 448 symbols, 0 fetch failures). Daily bars from historify (exported). Test window 2024-12-12 → 2026-12-11.
- historify was NOT used for the 1m data: on this 8 GB laptop the historify PK index exceeded DuckDB's 6.2 GB cap after ~22M added rows (OOM on every upsert); those rows were removed and historify restored to 51.04M rows (see tmp/historify_repair/restore_windows.log).
- Costs/sizing: protocol intraday (0.10%/side slippage, 0.20% shown), Rs10k risk on Rs10L.
- Hand-validated: SAMMAANCAP 2026-12-09 — first candle H 129.24 / L 119.0 / C 128.66 vs prev close 119.11 (+8.02%); buy-stop fill 129.24 at 09:30; stop max(mid 124.12, −3% 125.36) = 125.36; 2,579 sh; EMA9 exit 130.20 at the 13:00 bar close; gross Rs2,475.84 − charges Rs835.28 = **Rs1,640.56** (harness 1,640.57).

## Results (net of costs, 2 years)
754 candidate days with a first 15m candle >= +7% (vs ~60/yr in the F&O universe).

| Variant | Trades | Win % | Net %/tr | t | @0.2% slip | PF | Rs total |
|---|---:|---:|---:|---:|---:|---:|---:|
| K0 faithful (resistance target, RR>=2) | 20 | 40.0 | +0.20 | 0.32 | 0.00 | 1.01 | +1,279 |
| K1 no resistance target | 200 | 32.5 | −0.47 | −2.14 | −0.67 | 0.69 | −3,48,849 |
| K2 >=7%, no 10% cap | 284 | 36.3 | −0.37 | −2.01 | −0.57 | 0.75 | −3,68,909 |
| K3 entry to 10:14 | 235 | 33.2 | −0.41 | −2.03 | −0.61 | 0.76 | −3,01,096 |
| K4 minimal | 244 | 33.2 | −0.40 | −1.92 | −0.60 | 0.74 | −3,21,687 |
| K5 5–7% band (control) | 375 | 34.9 | −0.17 | −1.07 | −0.37 | 0.88 | −2,33,455 |
| K6 no breakout trigger (control) | 371 | 27.2 | −0.54 | −3.63 | −0.74 | 0.68 | −7,85,334 |

- Non-F&O names only (his real universe), K1: 184 trades, −0.49%/trade, t −2.1. Not an F&O-dilution effect.
- By half (K1): Dec-24→Dec-25 +0.07%/tr; Dec-25→Dec-26 −0.77%/tr (t −3.1).
- Exit mix (K1): stop 76 trades −2.9%, EMA9 103 trades +0.18%, 15:15 time exit 21 trades +5.25%.
- Entries within 0.5% of a 10% circuit are not the cause (near-circuit −0.24% vs others −0.56%, K1).

## Why REJECT
Relaxed versions lose significantly (t ≈ −2) on the trader's own universe; the faithful version fires 10×/yr and is flat. The claimed 50–60% win / 1:3 does not reproduce (32–40% win, payoff ~1.5).

## Files
`backtest/r93_kazi_smallcap/` — `fetch_m1.py`/`run_fetch.bat` (separate store), `s1_prep.py`, `s2_sim.py`, `run_backtest.bat`; trades `data/trades_tagged.parquet`; logs `data/s1.log`, `data/s2.log`.
