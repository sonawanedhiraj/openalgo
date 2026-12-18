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

## 2026-12-19: R103, the backtest on REAL option prices (issue #800)

- R101's 1,138 trades repriced on Dhan's real 1m expired-option bars: of the 925
  that can be priced, BS says +₹7.6L and real prices say **−₹3.9L** (1% slip +
  charges). Negative every year, and still negative at 0% slippage.
- BS is **₹1,187/trade optimistic** on average, the same as the live-fill finding.
  The error sits at the entry: real 09:25 put premiums run a median 4.1% above
  BS, because IV is bid up on red-breadth mornings.
- The edge was in the 15:20 time exits (+₹1,400/trade under BS, −₹72 real).
  Target hits keep 76% of their BS value but are too rare (48 of 925).
- historify's stock 1m is dividend back-adjusted, so pick strikes from a real
  quote (live already does), never from historify.
- Live gate unchanged (≥ 60 real fills, net > 0, slippage < ₹1,000/trade), but
  the backtest prior is now a loss. Report:
  `docs/research/strategy/redbar_put/2026-12-19_r103_redbar_real_dhan_option_prices.md`.
