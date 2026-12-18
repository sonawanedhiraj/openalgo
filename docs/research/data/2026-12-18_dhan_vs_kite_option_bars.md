# Dhan vs Kite 1m option bars: cross-check (issue #798)

**Date:** 2026-12-18. **Verdict:** Dhan's expired-option bars are **the same market data** as Kite's. Volume and OI agree, and the timestamps line up. Minute closes differ only by small, **unbiased** vendor-aggregation noise. The data is **usable for backtests**, subject to three rules (see the end).

## Setup

Kite drops expired contracts, so the only overlap is contracts that are still listed:

| Underlying | Dhan series | Days | Kite contracts compared |
| --- | --- | --- | --- |
| NIFTY | WEEK, near (22-Dec-2026 expiry), ATM±3 CE/PE | 17–18 Dec | 46 contract-days |
| RELIANCE, HDFCBANK, SBIN | MONTH, near (29-Dec-2026), ATM±3 CE/PE | 14–18 Dec | 89 / 84 / 93 contract-days |

- **Dhan side:** `services/options_history_backfill.py` (140 calls, 0 errors, 92,647 bars), stored in a research DuckDB.
- **Kite side:** `history_service.get_history`, using the primary Zerodha session, for every (strike, type, day) Dhan returned. That came to 312 contract-days and **92,164 matched minutes**.
- **Script:** `backtest/options_history_validation/compare_kite.py`. The summary is in `2026-12-18_dhan_vs_kite_summary.json`.

## Results

### 1. Timestamps align

Shifting Kite by ±1 or ±2 minutes collapses agreement. For example, NIFTY close exact drops from 39.1% to under 1%. Both vendors label a bar by its **start** minute, in IST.

### 2. The same trades and the same OI

| | HDFCBANK | NIFTY | RELIANCE | SBIN |
| --- | ---: | ---: | ---: | ---: |
| Volume, total Dhan / Kite | 1.0020 | 1.0001 | 1.0012 | 1.0030 |
| OI equal (per minute) | 99.70% | 99.68% | 99.72% | 99.77% |
| Volume equal (per minute, all) | 83.0% | 44.3% | 76.9% | 84.4% |

Total volume agrees to within 0.3%. Per-minute volume differs only because trades near a minute boundary land in different minutes at each vendor: 84.6% of traded minutes are within 1%.

### 3. Prices: small and unbiased (traded minutes, both vendors volume > 0)

| | HDFCBANK | NIFTY | RELIANCE | SBIN |
| --- | ---: | ---: | ---: | ---: |
| Traded minutes | 22,767 | 10,920 | 13,524 | 21,788 |
| Close exact | 74.2% | 39.1% | 44.7% | 53.6% |
| Close relative error, median | 0.000% | 0.075% | 0.258% | 0.000% |
| Close relative error, p95 | 1.69% | 0.54% | 2.48% | 2.34% |
| Close relative error, p99 | 3.23% | 0.92% | 4.35% | 4.31% |
| Signed bias, mean (Dhan − Kite) | +0.011% | +0.001% | +0.016% | +0.005% |
| Share where Dhan > Kite / Dhan < Kite | 13.3 / 12.5 | 30.4 / 30.5 | 28.4 / 27.0 | 23.8 / 22.6 |

The differences go both ways equally often, so they average out over many trades. They are vendor tick-sampling at the minute boundary, not a pricing offset.

### 4. Opens are not comparable

**Kite's minute open equals Kite's previous close in 69% of traded minutes.** Kite seeds each candle from the last trade, while Dhan uses the first trade inside the minute. Open-price exact agreement is therefore low (17–47%) by construction.

### 5. Zero-volume (padded) Dhan minutes are the weak spot

- Dhan has 22,701 zero-volume minutes in the matched set. On **22.7% of them Kite recorded trades**, so Dhan's bar is a padded copy where trades did happen.
- A padded close is usually close to Kite's (median 0.61%, p95 3.8%). However, **15 minutes were off by more than 20%**. 14 of them are the RELIANCE 1210 CE (ATM−2, deep ITM) on 17 Dec: Dhan held a stale 153.0 while Kite traded at about 35.
- NIFTY had zero padded minutes.

### 6. Coverage

Inside the span Dhan covered for a contract, Kite had 1,100–2,600 extra minutes per underlying. Those are minutes when the strike had moved out of the fetched ATM±3 band. This is the expected consequence of rolling-ATM data, not a gap in Dhan.

## Rules for backtests using `options_history.duckdb`

1. **Price fills at closes, never opens.** The open convention differs by vendor, and Kite's is the previous close anyway.
2. **Never fill on a `traded = false` (zero-volume) bar.** About a quarter of those minutes had real trades elsewhere, and a padded price can be badly stale (≥20% off, seen on a deep-ITM stock strike). Use the next traded minute, or skip the trade.
3. **Budget roughly ±0.1–0.3% median and ±1–2.5% p95 per-fill noise** on stock options (NIFTY: 0.08% / 0.5%). It is unbiased, so aggregate P&L over many trades is reliable. A single-trade P&L should not be trusted below that resolution.

## Follow-up

Reprice R101 (Red Bar ITM puts, previously Black-Scholes) on Dhan data under the rules above. That is a separate backtest round.
