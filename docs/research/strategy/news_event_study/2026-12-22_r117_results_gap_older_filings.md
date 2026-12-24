# R117: the results gap rule on older filings (2026-12-22)

Issue #832. The rules and marks were posted there before the filings were downloaded; the improved rule was posted before any 2022-2023 filing was matched or priced.

## Results

Net per trade after charges and 0.25% slippage per leg.

| Test | Window | Trades | Net | Profit factor | Without best 3 | Marks |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| R116 stock rule, unchanged | Jan 2024 - Jun 2025 | 195 | +0.08% | 1.06 | -0.13% | **missed** |
| Run-up filter | same | 87 kept / 106 dropped | +0.02% / +0.18% | | | **missed** (t -0.3) |
| Options version, Rs 3 lakh, max 3 open | same | 88 | +Rs 1,64,444, drop 30% | 1.60 | -Rs 81,903 | **missed** |
| **Improved: short only, gap down 5%+** | **2022-2023, unused** | **67** | **+0.78%** | **1.55** | **+0.30%** | **met** |

Rs 1 lakh of at-the-money options on the same 2024-25 trades: +Rs 3,77,293 with a Rs 4,18,013 drop.

### The improved rule over all three windows

| Window | Trades | Winners | Net | Profit factor | t by day |
| --- | ---: | ---: | ---: | ---: | ---: |
| 2022-2023 (check) | 67 | 49% | +0.78% | 1.55 | 1.2 |
| Jan 2024 - Jun 2025 (chosen on) | 71 | 59% | +0.87% | 1.63 | 1.4 |
| Jul 2025 - Nov 2026 (chosen on) | 46 | 72% | +1.08% | 2.12 | 1.9 |
| All | 184 | 59% | +0.89% | 1.69 | 2.5 |

- By entry year: 2022 +1.59%, 2023 -0.58%, 2024 +1.51%, 2025 +0.11%, 2026 +1.41%.
- At most 3 open: 160 trades, +1.00%, profit factor 1.81. In 2022-2023 alone: +0.45%, and -0.13% without the best 3.
- Slippage per leg: 0.05% +1.29%, 0.4% +0.59%, 0.5% +0.39%.
- The 5% cut is not smooth: in 2022-2023 all 4%+ shorts made only +0.05%.

### How to trade the short (2024-2026 only, at most 3 open)

| Vehicle | Trades | Net | Largest drop | Worst trade |
| --- | ---: | ---: | ---: | ---: |
| Rs 1 lakh of stock (reference) | 99 | +1,53,001 | 16,595 | -8,921 |
| Puts 3 strikes in the money, up to Rs 50,000 | 63 | +4,20,485 | 78,071 | -35,118 |
| 1 futures lot (cash price moves) | 99 | +10,64,964 | 1,11,155 | -50,607 |

These are the two windows the rule was chosen on, so they flatter it. 33 of 99 trades have no usable put price.

## Data
- 1,132 priced filings for 2024-25 and 1,417 for 2022-23. Results days come from NSE's board-meeting calendar; the method found all 161 known July-August 2025 events, 142 within 30 minutes.
- Stocks were in F&O on the day (NSE bhavcopy). ABBOTINDIA, GUJGASLTD, ICICIPRULI, MCX and, in 2022-23, a few merged or renamed names have no filings under their old symbol.
- Dhan has no option bars from before a stock's split or bonus. In-the-money puts could be priced on 49 of 94 gap-down trades in 2024-25, and 32 of those exits are estimates. Two contracts whose strike did not match the stock price were dropped (one showed a false Rs 46 lakh profit).

## Decision
Replace the R116 rule with: **short only, results filed outside market hours, 09:30 price 5%+ below the last price before the filing, exit day 3 at 15:15 (15:14 since August 2026).** Paper trade from the January 2027 results, recording the real 09:30 spread. Evidence is still thin: t 1.2 on the unseen window and one losing year.

```
uv run python backtest/event_driven/older_filings.py --root <main checkout> --window 2024
uv run python backtest/event_driven/older_filings.py --root <main checkout> --window 2022
```
