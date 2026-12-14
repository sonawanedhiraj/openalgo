# Round 94 — Rashed Kazi momentum, PULLBACK-to-9-EMA entry (as in his video examples), small/micro caps

**Verdict: REJECT.** Rules re-read from the transcript after R93 (operator correction): the "average" he buys at is the 15m 9 EMA
(20:00–21:02, 26:31–27:59), stop just below it (20:53, 30:23), target = daily resistance, exit on a 15m close below the 9 EMA,
upper circuit (actual NSE band) must be >= resistance (5:30–6:04); gap-up exception enters at once with the 50% stop (32:43–33:51).

## Setup (pre-registered, all variants reported)
- Data: R93 store (448 Smallcap250+Microcap250 names, 1m, 2024-12-12 → 2026-12-11; survivorship-biased current lists).
- **NSE daily price bands**: sec_list_DDMMYYYY.csv for all 523 trading days (1.6M rows; 99.1% candidate coverage) → circuit = prev close × (1+band).
- Filters: first 15m close +7–10% vs prev close, price >= 100, ADV20 >= 1L sh, first-candle close > hourly EMA200, daily pivot resistance above, circuit >= resistance.
- Entry: limit at the 9 EMA of the last closed 15m bar, 09:30–11:15. Stop 1% below that EMA. Reward to resistance >= 2× risk. Exits: resistance / 15m close < 9 EMA / 15:15.
- Costs/sizing as R92/R93 (0.10%/side; Rs10k risk, notional capped Rs10L).
- Hand-validated KITEX 2026-12-01 (band 20%, circuit 184.30 >= resistance 168.68): EMA dip fill 157.9133 at 10:16, stop 156.3342, 6,332 sh, 9-EMA exit 158.41 at the 11:00 bar close → gross Rs3,144.80 − charges Rs2,405.84 = **Rs738.96** (harness 738.96).

## Results (net, 2 years)
| Variant | Trades | Win % | Net %/tr | t | Avg R | PF | Rs total |
|---|---:|---:|---:|---:|---:|---:|---:|
| P0 pullback (base) | 74 | 17.6 | −0.32 | −1.65 | −0.32 | 0.43 | −2,37,262 |
| P1 RR >= 3 | 72 | 18.1 | −0.31 | −1.53 | −0.30 | 0.45 | −2,19,587 |
| P2 window to 13:00 | 171 | 12.9 | −0.38 | −3.94 | −0.38 | 0.31 | −6,43,143 |
| P3 stop = first-candle 50% | 11 | 0.0 | −0.76 | −5.74 | −0.63 | 0.00 | −69,493 |
| P4 no circuit check | 79 | 20.3 | −0.27 | −1.46 | −0.27 | 0.50 | −2,13,903 |
| P5 50/50 split (breakout leg never passes RR) | 74 | 17.6 | −0.33 | −1.67 | −0.33 | 0.43 | −1,20,366 |
| P6 + gap-up rule (gap >= 5%) | 87 | 18.4 | −0.32 | −1.56 | −0.29 | 0.56 | −2,49,857 |
| P7 = P6 with first candle >= 7% (no cap) | 110 | 22.7 | −0.07 | −0.32 | −0.13 | 0.79 | −1,44,492 |

- Mechanism: buying AT the 9 EMA and exiting on the first 15m close BELOW it whipsaws — 54 of 74 P0 trades exit on the 9 EMA (avg −0.24%), 19 stop out (−1.24%), 1 reaches resistance. The 1% stop also pushes size to the Rs10L cap, so 0.2% round-trip slippage ≈ 0.25R per trade.
- Circuit check matters little (P4 vs P0); RR 3 vs 2 changes nothing.
- Only faint positive: P7 gap-up legs (first candle >= 7% with gap >= 5%, enter 09:30, 50% stop) +0.27%/trade on 48 trades — not significant, found after the fact; would need its own pre-registered test.

## Files
`backtest/r93_kazi_smallcap/` — `fetch_bands.py`/`run_bands.bat` (NSE bands → data/bands.csv), `s3_pullback.py`/`run_pullback.bat`; trades `data/trades_pullback.parquet`; log `data/s3.log`.
