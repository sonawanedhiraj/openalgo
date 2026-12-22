# R121: can the small-cap breakout reach 50% a year? (issue #839)

Written before any result. All price history has been used by earlier rounds, so nothing here can be a
clean confirmation. The aim is to see whether any mix of the requested levers gets near 50% a year.

## Levers (320 random combinations, seed 1, plus version 3 as the base)
- Initial stop 4 / 6 / 8 / 10 / 15%.
- Early cut: sell at next open if the trade is not up 0% or 5% after 10 or 20 sessions; or none.
- Break-even: raise the stop to the entry price once up 10% or 20%; or never.
- Trail from the highest close 15 / 20 / 25 / 30 / 40%.
- Adds on winners: none; +50% of first size at +10% and +20%; +100% at +10% and +20%; +100% at +25%
  and +50%.
- First size 2.5 / 5 / 10 / 20% of equity. Entry: all-time or 250-session high.
- Buying order: calmest first, or highest 126-day return first. Market filter on.
Costs 0.37% per side, idle cash 5%.

## Selection and checks
Highest 2008-2020 CAGR with a worst fall no deeper than -50%. That one version is run on 2021-26 and
1998-2007 (0.62% per side there), and with 40 random buying orders to show luck.
Leverage is then added to it and to version 3: 1.5x and 2x, borrowing at 13% a year. This assumes the
broker funds every stock, which is generous for small caps.

Target met only if CAGR is at least 50% in 2008-20, 2021-26 and 1998-2007. The best version with full
hindsight in each period is reported as the ceiling.
