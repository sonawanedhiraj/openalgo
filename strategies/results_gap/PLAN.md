# results_gap: plan and evidence (issue #841)

## Evidence

Research: R116 to R118,
[`2026-12-22_r118_results_gap_search.md`](../../docs/research/strategy/news_event_study/2026-12-22_r118_results_gap_search.md).
Backtest Jan 2022 to 18 Nov 2026 with these rules, stock futures, 1 lot, at most
4 open, after charges and 0.25% slippage per side:

| | Trades | Net |
|---|---|---|
| All | 302 | Rs 18.5 lakh on about Rs 11.8 lakh of capital |
| Shorts | 227 | Rs 13.4 lakh |
| Longs | 75 | Rs 5.1 lakh |
| 2026 to 18 Nov | 58 | Rs 2.75 lakh |
| Oct and Nov 2026 only | 15 | **-Rs 1.15 lakh** |

The rules were chosen on the same years, so this is not an unseen test. That is
what the sandbox run is for.

## Checks made when it was built

- The service's rule functions give the same 387 signals as the backtest, none
  extra and none missing.
- A minute-by-minute replay of 6 Jul to 19 Nov 2026 through the whole service
  (`backtest/results_gap/replay.py`) took the same 27 futures trades as the
  backtest, with the same exit day and reason for each.

## Limits to know

- Futures and sold positions can gap past the 7% stop overnight.
- Options with open interest below 500 lots are skipped, so options take fewer
  trades than futures.
- Cash takes only the buy signals, about a quarter of the total.
- OpenAlgo must be running, with the broker logged in, at 09:30, 10:30, 15:11
  and 15:14. A missed entry is not taken late. A missed exit is sent at the next
  opening.

## Suggested gate before going live

Sandbox through at least two results seasons and 40 closed trades, with:

1. net P&L above zero after charges, and
2. average slippage (order book price against the quote stored with the order)
   no worse than the 0.25% per side the backtest assumed.
