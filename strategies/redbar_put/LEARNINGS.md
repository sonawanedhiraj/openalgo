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

## 2026-12-19: R104, live rules on 2026 with the data gaps closed (issue #802)

- The operator called R103 inconclusive because 213 trades had no price, so 2026
  was replayed with the CURRENT live rules and real Dhan bars. 443 of 449 taken
  trades are priced (98.7%). On the same trades BS says +₹2.65L and real prices
  say **−₹55k** at 1% slip/leg. The book breaks even near 0.72% slip/leg.
- The **OI ≥ 500-lot rule decides the trade set**: 1,187 signals were skipped
  because the ITM1 put was too thin. R101 never applied it.
- Dhan serves next-month (code 2) stock options. R103's roll gaps were a fetch
  problem, not a Dhan limit.
- The P&L hinges on a few deep-ITM winners (23 trades, +₹3.34L, priced at an
  intrinsic/bhav floor). The other 417 trades lose ₹4.1L.
- What the live sandbox must show before going live: measured entry slippage per
  leg below ~0.7% of premium. Report:
  `docs/research/strategy/redbar_put/2026-12-19_r104_redbar_live_rules_2026_dhan.md`.

## 2026-12-20: R105, filtering the false signals does not save the put (issue #808)

- The put needs the stock to fall about **0.51%** to break even; the average
  real-priced trade fell 0.20%. None of 575 filter combinations reached 0.51% in
  both 2024 and 2025.
- Five rules were frozen, then scored on 2026 real put prices. Best: turnover
  ≥ ₹500 cr and 5-day return ≥ 0, **+₹6k on 132 trades**, −₹50k without its best
  three. The other four lose money. No filter was added.
- **Lead, not a result:** the same rule as a stock short is positive after 0.10%
  cost in every year 2021–26 (holdout +0.28% per trade, t 2.5; 2026 with live
  exits +0.14%, t 1.0). Report:
  `docs/research/strategy/redbar_put/2026-12-20_r105_redbar_signal_filters.md`.

## 2026-12-20: R106, profit booking, audit and the BS gap (issue #812)

- **Booking profit early does not help.** 31 exit variants, all negative in 2024-25 and 2026. The best on 2024-25
  (+30% premium) loses ₹1.8L more than the live rules on 2026. It cuts the 37 big winners that pay for the rest.
- **Corrected 2026 result: −₹1.42L at 1% slippage** (R104 said −₹55k). Bugs: wrong strike on unfetched rows, and a
  monthly stop that counted trades not yet closed. The book is −₹45k at 0.5% and +₹52k at 0%.
- **Why BS looked good:** 64–81% of the gap is the entry. IV is 1.5 points above the previous close at 09:25 and
  falls back by the close; daily closing IV never shows it.
- Live entries cost a median 2.15% above the replay price (12 trades). That is worse than the 1% assumed.
- Report: `docs/research/strategy/redbar_put/2026-12-20_r106_profit_booking_audit_bs_gap.md`.
- **Mid-minute entry is noise, not bias.** 8 matched live trades (12-14, 12-17): live −₹22.7k vs replay −₹23.7k at 1%
  slippage. Moving every entry inside its minute changes the 2026 result by only ₹2–4k (R106 addendum).
