# R121: can the small-cap breakout reach 50% a year? (issue #839)

**Verdict: target NOT met.** None of 321 combinations of stops, early cuts, break-even stops, adds,
trails and position sizes made 50% a year in 2008-20, 2021-26 or 2008-26, even with hindsight. The best
over 2008-26 made 23.4%, with a -43% fall. Borrowing does not close the gap. Version 3 (R120) unchanged,
18.5% a year with a -21% worst fall, stays the paper-trading candidate.

Plan: `backtest/r121_fifty_percent/PREREGISTRATION.md` (fea864e6b, before results). All price history was
already used by earlier rounds, so nothing here is a clean confirmation.

## Each lever alone, on version 3

| Change | 2008-26 CAGR | Worst fall | 1998-2007 CAGR |
|---|---|---|---|
| Version 3 (10% stop, 40 stocks, no adds) | 18.5% | -21% | 24.4% |
| Stop 4% / 6% / 8% / 15% | 15.6 / 19.2 / 18.9 / 17.3% | -25 / -21 / -20 / -22% | 22.8 / 20.2 / 23.8 / 27.4% |
| Sell if losing after 10 / 20 sessions | 18.7 / 18.9% | -21 / -22% | 24.6 / 24.4% |
| Sell if not up 5% after 20 sessions | 18.3% | -22% | 23.4% |
| Stop to break-even at +10% / +20% | 17.6 / 17.6% | -26 / -25% | 22.0 / 24.1% |
| Add 50% at +10% and +20% | 17.5% | -24% | 31.6% |
| Add 100% at +10% and +20% | 17.9% | -25% | 33.8% |
| Add 100% at +25% and +50% | 17.8% | -24% | 30.2% |
| 20 / 10 / 5 stocks | 16.2 / 14.1 / 12.6% | -24 / -28 / -43% | 33.4 / 40.0 / 30.6% |

Adds and fewer stocks helped in 1998-2007, when few stocks qualified and version 3 was only 40%
invested, but hurt in 2008-26.

## Best combination (chosen on 2008-2020)
250-session high, 6% stop, 40% trail, 10 stocks, double adds at +10% and +20%, sell if losing after 10
sessions, break-even at +10%, strongest first: 21.6% in 2008-20, 27.1% in 2021-26, 28.1% in 1998-2007,
worst fall -43%. Much of it is luck: with random buying order the 2008-26 median is 16.4%, and 2021-26
runs from -3% to +40%.

## Borrowed money at 13% a year

| | 1x | 1.5x | 2x |
|---|---|---|---|
| Version 3, 2008-26 | 18.5% / -21% | 20.1% / -34% | 19.5% / -47% |
| Best combination, 2008-26 | 23.4% / -43% | 24.7% / -62% | 11.9% / -86% |
| Version 3, 1998-2007 | 24.4% / -27% | 32.7% / -35% | 34.1% / -49% |
| Best combination, 1998-2007 | 28.1% / -40% | 36.2% / -53% | 51.3% / -72% |

Forced selling on margin calls is not modelled and would make the leveraged rows worse. Only one cell
passes 50%, and the same settings lost 86% from peak in 2008-26.

## Limits
Random sample of settings, not every combination. Same data limits as R112, R119 and R120.
