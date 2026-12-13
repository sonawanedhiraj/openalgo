# Round 91 — NIFTY monthly-long / weekly-short calendar ("Maths Professor" video) — 2026-12-08

**Verdict: REJECT.** Wins often but loses on average, the in-sample best decays out of sample, and the best
config turns negative under pessimistic slippage. Fails V_BLD_B (Sharpe 1.41) and the monthly-income goal.

Source: TradeWise YouTube interview (Akshay Gulati with Chirag Jain), "This Maths Professor Cracked Options Trading" —
https://youtu.be/tn-73I63yBw. Rules taken from a third-party transcript summary; the guest's claims are not verified.
Claimed: 2–3%/month, 80–85% of trades exit with no adjustment, target hit in 38 of 40 months.

## Data
- NSE F&O bhavcopy, 2019-01-01 → 2026-11-13 (1,941 days): the full raw zips kept by R85 (`backtest/r85_options/data/raw`).
  NIFTY OPTIDX/IDO extracted by `backtest/r91_nifty_calendar/extract.py`.
- Spot comes from put-call parity on the nearest expiry. Median error against the exchange's underlying price is 25 pts.
- **Mark price = close if the contract traded, else NSE settle (theoretical).** In 2019–20 about 20% of next-month ATM
  strikes did not trade, and the legacy CLOSE field carries the stale last trade. Using raw closes produced fake +80% trades
  and turned structure A's annual result from −8.6% into +147%. Any calendar backtest on raw bhavcopy closes is suspect.
- Entries and rolls happen only on strikes that traded that day.

## Rules (`engine.py` docstring has full detail)
- **A (classic calendar):** buy 1 monthly with ≥20 days to expiry, sell 1 weekly at the same strike. Strike = ATM moved `off` pts
  away from spot in the chosen direction (CE strikes above spot, PE strikes below). Roll the short at the close of the
  trading day before its expiry.
- **B (video ratio):** buy 3 monthly at ~₹200 premium; sell 1 weekly at ~₹150 and 1 at ~₹450. Premium targets are scaled by
  spot/25,000 and re-struck at every roll. This is a low-confidence reconstruction from the summary.
- **Zone (video):** FV = 24,200 × 1.117^((t − Mar-2026)/365). Spot > FV × 1.07 → PE, else CE. This anchor is fitted in
  hindsight, so fixed-CE and fixed-PE are run as controls.
- **Exit:** at the profit target, at the stop, or on the day before the long leg expires. Then re-enter on the next day.
- **Returns on margin:** A = 4% of spot per unit (≈ ₹65k per lot at 25k); B = 9% (≈ the ₹1.5L/set the video quotes).
- **Costs per leg per side:** slippage 0.5 pt + ₹20 brokerage (≈ 0.3 pt) + 0.035% exchange fee + 0.1% STT on sells.
  Sensitivity runs at 0 and 1.5 pt slippage.
- **Periods:** train 2019-03 → 2022-12, validate 2023-01 → 2026-11, with the same parameters (no refit).

## Results
**Grid:** 120 configs (A: zone 3 × offset 4 × target 3/5/10% × stop none/10/25%; B: 12).
Positive in train: 50. Positive in validation: 13. Positive in both: **5**.

**Default (A, video zone, ATM, 3% target, full period):** 208 trades, 70% win rate, median +3.2%, mean −0.3%,
worst −56%, −8.6%/yr, 48% green months.

**Best in-sample config (A, video zone, off = 200, 3% target, no stop):**

| Slippage | Train ann% / Sharpe | Validate ann% / Sharpe | Validate green months | Validate max DD (% margin) |
|---|---|---|---|---|
| 0 pt | +74 / 1.30 | +26 / 0.60 | 55% | −69% |
| 0.5 pt (base) | +79 / 1.28 | +12 / 0.29 | 55% | −74% |
| 1.5 pt | +31 / 0.53 | −20 / −0.51 | 49% | −100% |

Validation by year (sum of trade returns on margin): 2023 +13%, 2024 +46%, 2025 +30%, **2026 −43%**.

**Ablations** (structure A, median across the other parameters, validation period):
- Zone filter vs fixed CE vs fixed PE: −17% / −18% / −22% a year. The filter adds roughly nothing.
- Wider targets lower the win rate (67% → 49%) without improving the result.
- Stops (10%, 25%) do not fix it.

**Structure B:** the best validation row (fixed CE, +25–29%/yr) was −15 to −18%/yr in train. That is a sign flip, i.e. noise.

## Why it fails
A calendar spread earns a small amount from time decay most weeks and gives back a large amount when Nifty trends
through the strike or IV drops. The "80% of trades work" claim is consistent with what the backtest shows. The average
trade is still negative or close to zero after costs. The in-sample winner ("video" zone, 200 pts OTM) is mostly a
directional bet on the sign of the trend. It lost 43% of margin in 2026, when its PE side was wrong.

## Hand reconciliation (protocol)
Trade 2023-01-02 → 2023-01-04: PE 18000, long 25-Jan, short 05-Jan.
- Long 147.80 → 199.40 = +51.60. Short 27.60 → 35.70 = −8.10. Gross +43.50.
- Costs 3.57 (4 leg-sides) → net +39.93 pts. Engine: 39.929 ✓. On 728 pts margin (4% × 18,206) = +5.48% ✓.

## Caveats
- Uses EOD closes and settles only: no intraday fills, no bid-ask spread beyond the slippage parameter.
- No discretionary adjustments are modelled. The video says 80–85% of trades need none.
- Margin is approximated as a fixed % of spot. Lot-size history (75 → 50 → 25 → 75 → 65) affects rupee P&L but not % returns.
- Structure B is reconstructed from a summary and may not match the guest's actual ratio.

## Files
`backtest/r91_nifty_calendar/`: `extract.py`, `build_panel.py`, `engine.py`, `sweep.py`, `data/sweep_all.csv`,
`data/trades_best_valid.csv`.
