# redbar_put — learnings

## 2026-12-13 — research basis

- **Stock edge.** On the stock, only the red-day breakdown short (S1a) works:
  +0.085% gross per trade, 2024–26 on 210 F&O stocks. The edge shrank in 2026
  (+0.03%).
- **Shorting instead of buying a put.** Small caps cannot be shorted, but F&O
  stocks can (MIS). The put was chosen because costs at ~0.1% round trip eat
  the stock edge.
- **Simulated put prices are optimistic.**
  - Daily-range capping: −₹1.4L.
  - First real 1m fills: about −₹1,180 per trade.
  - Measure this before trusting any backtest number in `config_snapshot.json`.
- **Thin contracts cause the impossible prices.** When fewer than 20 contracts
  traded that day, 79% of simulated prices fell outside the real range; above
  500 contracts, 4% did.
