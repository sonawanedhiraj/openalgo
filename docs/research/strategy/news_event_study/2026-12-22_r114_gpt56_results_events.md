# R114: the R113 results-event test with GPT-5.6, out of sample (issue #827)

**Verdict: NO-GO.** GPT-5.6 Terra did better than GPT-5.1 but still fails two of the plan's five
gates. Phase B (listener, paper trading, live orders) must not start.

First round: [R113](2026-12-22_r113_llm_results_events_phase_a.md). The rules below were written on
issue #827 before any filing was scored.

## Setup

* Model `gpt-5.6-terra`, medium effort, trained to 16 February 2026. Cost about $5.10.
* 287 results filings on F&O stocks, disclosed 9 July to 14 November 2026. All are after the cutoff
  and no earlier round used them. 150 were scored, 75 per quarter.
* Same prompt, entries, 4.5% gap filter, costs and gates as R113.
* One forced change: since 3 August 2026 F&O stocks stop normal trading at 15:15, so the exit is the
  15:14 bar.

## Go/no-go table

116 trades (day-3 exit, 0.25% slippage per leg).

| Gate | Needed | R113, GPT-5.1 | R114, GPT-5.6 Terra | |
| --- | --- | --- | --- | --- |
| Trades | >= 80 | 105 | 116 | PASS |
| Brier score | < 0.23 | 0.284 | 0.270 | FAIL |
| Win rate at 70%+ confidence | >= 65% | none | 66.7% of 12 | PASS |
| Net profit factor | >= 1.45 | 0.66 | 0.86 | FAIL |
| Max drawdown | < 12% | 7.7% | 8.6% | PASS |

* Direction was right 54.3% of the time. This sample needs about 62% to break even.
* Net -0.25% per trade (t = -0.7). At 0.15% slippage: -0.05%, profit factor 0.97.
* The gross gain is the market, not the model: +0.44% per trade, but -0.03% after subtracting NIFTY.
* Quarters disagree: profit factor 0.55 for June results, 1.27 for September results.
* A simple rule did better on the same filings: following the first reaction had profit factor 1.07.
* The confidence gate passed on 12 trades (8 wins). One fewer win would have failed it.
* R113 and R114 used different filings, so the gap between the models is partly the period.

## A lead, not a result

The 35 trades with 65%+ confidence made +0.61% net each (profit factor 1.45, both quarters positive).
This cut was chosen after seeing the results, t is only 0.9, and without the best three trades the
average is -0.11%. In R113 the same cut lost money (7 trades). A fair test would fix the 65% rule
now and score filings that do not exist yet, such as the December 2026 quarter.

## Follow-up: the same trades in stock options

Asked after the result, so this is exploratory. Each R113 and R114 trade was repriced with Dhan 1-minute
bars: at-the-money monthly option, same entry and exit times, contract with at least 2 days left after
the exit. 195 of 221 trades could be priced. In 58 of them the strike had left Dhan's +/-3 strike band or
had not traded, so the exit is an estimate. Results are % of stock value, 1% slippage per side.

| | Trades | Net per trade | Profit factor |
| --- | ---: | ---: | ---: |
| Buy the option in the model's direction, both models | 195 | -0.10% | 0.88 |
| Sell the opposite option, both models | 195 | +0.12% (t 0.9) | 1.17 |
| Buy, GPT-5.6 only | 106 | -0.06% | 0.93 |
| Sell, GPT-5.6 only | 106 | +0.18% (t 1.0) | 1.27 |

* Options do cut the cost, to about 0.07% of stock value for a round trip against 0.6-0.7% in stock.
* Bought options still lose, even before costs (-0.02%): time decay uses up what the direction earns.
* Selling wins 63% of the time but the worst trade lost 8.3% of stock value, and it stays below the
  1.45 gate. Selling a straddle with no model at all has a similar profit factor (1.11).

## Forward test (R115)

The 65% rule is fixed on issue #829 and will be tested on results that did not exist when it was
written, starting with the December 2026 quarter. Under 80 trades it can only stop or continue.

```bash
uv run --with pypdf --with fonttools python backtest/event_driven/forward_test.py --quarter 2026-12-31 --run
```

It runs from 2027-02-26, needs OpenAlgo stopped (it reads the price database) and places no orders.

## Follow-up: better versions, then the unseen check

The R113 and R114 trades suggested tighter rules. They were found by looking at those trades, so they
were written down on issue #829 and then run on filings no model had scored: 115 results events from the
R114 period that had been left out of its sample. 104 had a readable filing, GPT-5.6 scored all of them
($3.27), and 74 gave a trade. Net % per trade, day-3 exit, 0.25% slippage per leg.

| Rule | R113 + R114 trades (used to find it) | Unseen filings |
| --- | ---: | ---: |
| Every AI trade | 221: -0.44% | 74: -0.58%, PF 0.66 |
| A: 65%+ confidence (GPT-5.6) | 35: +0.61%, PF 1.45 | 20: -0.62%, PF 0.69 |
| B: first move agrees with the AI | 127: +0.12% | 38: -0.77%, PF 0.60 |
| **C (main): B, market-hours filings only** | 54: +1.15%, PF 1.96 | **15: -2.69%, PF 0.16, 2 wins** |
| D: C, first move under 2% | 46: +1.67%, PF 2.73 | 13: -2.71%, PF 0.17, 2 wins |
| D, at most 3 open | 39: +1.63%, PF 2.71 | 13: -2.71% (the limit never applied) |

**Rejected.** Rule C lost 2.69% a trade on new filings (t -2.9). The gap between its two
samples is 3.85 points (t 3.3), so this is not a near miss. Entry-to-exit moves were checked against Dhan's
own stock prices and agree within 0.6 points on all 13 rule D trades.

GPT-5.6 picked the right direction in 52% of its 190 trades over both samples, before costs. Pooling every
trade of both models, rule C is +0.32% (n 69, PF 1.19, t 0.5) and rule D +0.70% (n 59, PF 1.48, t 1.0), and
both are below zero without their best three trades. The pool includes the trades the rules came from.

Buying one at-the-money option on the rule D trades, exit day 3, 1% slippage per leg:

| Trades | Priced | Net | Without PGEL |
| --- | ---: | ---: | ---: |
| R113 + R114 | 36 of 39 | +Rs 2,42,386 | +Rs 95,024 |
| Unseen | 13 of 13 | **-Rs 1,01,500** | - |

On the unseen trades the same-day exit lost Rs 71,400 and the day-2 exit Rs 99,600. Adding lots to
winners was tried on the first 36 only: without PGEL it earned Rs 18,000-22,000 more than one lot, with a
larger drawdown (Rs 57,000-72,000 against Rs 42,000).

## Limits

As R113: no analyst estimates, no option-implied move, shorts costed as futures, current F&O list.
Under the closing auction the price before an after-hours filing is the 15:14 trade, not the auction
close, which slightly shifts the gap filter.

## Rerun

```bash
uv run python backtest/event_driven/build_dataset.py events --data outputs/event_driven_2026h2 --history <historify file> --announcements <announcement files>
uv run --with pypdf --with fonttools python backtest/event_driven/build_dataset.py filings --data outputs/event_driven_2026h2
uv run python backtest/event_driven/score_events.py --data outputs/event_driven_2026h2 --model gpt-5.6-terra --run
uv run python backtest/event_driven/simulate.py --data outputs/event_driven_2026h2 --scores outputs/event_driven_2026h2/scores_gpt-5.6-terra_medium.jsonl
```
