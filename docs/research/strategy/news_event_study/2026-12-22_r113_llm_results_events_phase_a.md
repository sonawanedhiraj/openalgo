# R113: LLM-scored results events, Phase A (issue #825)

**Verdict: NO-GO.** GPT-5.1 scored 150 filings blind. Three of the plan's five gates fail, so Phase B
(listener, paper trading, live orders) must not start.

Plan: [`docs/event_driven_trading_plan.md`](../../../event_driven_trading_plan.md).
Code: `backtest/event_driven/`. Tests: `test/test_event_driven_backtest.py`.

## Go/no-go table

105 trades from 150 scored filings (86 LONG, 35 SHORT, 29 NO_TRADE; the rest were stopped by the gap
filter or the VEDL exclusion). Day-3 exit, 0.25% slippage per leg.

| Gate | Needed | Result | |
| --- | --- | --- | --- |
| Trades | >= 80 | 105 | PASS |
| Brier score | < 0.23 | 0.284 | FAIL |
| Win rate at 70%+ confidence | >= 65% | no answer reached 70% (highest 68%) | FAIL |
| Net profit factor | >= 1.45 | 0.66 | FAIL |
| Max drawdown | < 12% | 7.7% | PASS |

* **The model did not predict direction.** It was right 50.5% of the time, against 62.5% needed to
  break even. Average net result -0.64% per trade (t = -1.5). At 0.15% slippage it still loses:
  -0.44%, profit factor 0.75.
* **Its confidence says nothing.** Guessing the average win rate every time scores a better Brier
  (0.242) than the model did (0.284).
* **Good results were not good trades.** The 73 longs lost 1.05% each. The 8 trades with the second
  highest surprise score, +4, lost 2.85% each and only one won.
* No holding period works: profit factor is 0.42, 0.58 and 0.66 for days 1, 2 and 3.
* It beats always-long on the same filings (0.40) and does no better than always-short (0.83).

Two slices came out positive: shorts (32 trades, +0.30%, PF 1.17) and filings released during market
hours (35 trades, +0.46%, PF 1.31). Both were found by slicing after the result, are small, and stay
below the 1.45 gate. They are not evidence of an edge.

## Simple rules on all events, without a model

533 results filings on F&O stocks, July 2025 to May 2026, entered and exited as the plan says.

| Rule (exit day 3, 0.25% slippage per leg) | Trades | Win % | Gross % | NIFTY-adjusted % | Net % | Profit factor |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Always long | 500 | 37.8 | -0.17 | -0.12 | -0.91 | 0.56 |
| Always short | 493 | 45.6 | -0.02 | -0.07 | -0.62 | 0.66 |
| Follow the first reaction | 459 | 45.3 | +0.40 | +0.49 | -0.27 | 0.84 |
| Fade the first reaction | 532 | 38.5 | -0.53 | -0.60 | -1.20 | 0.45 |

* No mechanical rule makes money after costs. Following the first reaction has a small gross drift,
  but costs take all of it. At 0.15% slippage it is still only about break-even (PF 0.96).
* **The bar for the model is high.** The average day-3 move is 3.1%. A scorer must call the
  direction right about **62.5%** of the time to break even and **71%** to reach the 1.45 profit
  factor (59.5% and 68% at 0.15% slippage). This assumes its accuracy does not depend on the size
  of the move. A scorer that is right more often on big moves needs less, and NO_TRADE answers help.
* Earlier rounds R43-R50 found no deployable edge in news or results events. This round tests
  something new: a model reading the filing, on liquid names only.

## Data

| Item | Source | Coverage |
| --- | --- | --- |
| Filings | NSE announcement tape from R43, "Outcome of Board Meeting" with results | 629 filings, 610 after keeping the first per stock and quarter |
| Prices | Historify backup of 2026-12-12, 1m bars | 534 events; 76 events in 44 stocks have no 1m history |
| Filing text | NSE PDFs, text only is stored | 150 readable filings, 37-38 per quarter, 105 stocks. 6 rejected (4 with scanned tables). 60 were cut at 60,000 characters |
| F&O list | Dhan underlyings, current | Not point-in-time: names dropped from F&O since are missing |

One event is excluded: VEDL (April 2026), whose demerger shows as a 33% price drop.

## Where this differs from the plan

* **No analyst consensus.** There is no source for it here. The model is told so, and must judge the
  surprise from the prior-quarter and year-ago columns in the filing.
* **No option-implied move.** The Dhan store holds stock puts only, so a straddle cannot be priced.
  The gap filter uses the plan's 4.5% cash rule for every trade.
* **Shorts are costed as stock futures** on the cash price, because cash shares cannot be held short
  overnight. Basis and lot size are ignored. Long-only results are printed separately.
* **Debit spreads are not tested**, for the same missing-data reason.

## Choices the plan left open (fixed before any model score)

* The entry session is day 1, so a day-3 exit holds two nights.
* Filings from 15:00 to 15:30 enter at 09:30 the next session.
* Every LONG or SHORT answer is a trade. No extra confidence cut-off is applied.
* A win means positive net P&L. The Brier score uses that same definition.
* The 70%+ confidence bucket needs at least 10 trades to count.
* Gates are judged at 0.25% slippage per leg, on day-3 exits, long and short together.
* Drawdown uses Rs10L capital and Rs1L per trade, so a 10% adverse gap costs 1%.

## Keeping the replay blind

* The prompt holds only the filing and facts known before the disclosure. Tests cover this.
* `score_events.py` refuses any model trained past the first event (10 July 2025 onward). OpenAI
  has retired `gpt-5`, so the scorer uses `gpt-5.1-2025-11-13`: GPT-5 family, 30 September 2024
  cutoff. It is marked deprecated too, so the replay should not wait long. Newer models may already know how these stocks reacted.
* For the same reason Claude was not used as a stand-in scorer.
* The sample is a seeded draw across the four quarters. Priced events outside it stay unscored and
  can serve as a holdout.

## Limits

* One model, one prompt, one run at medium reasoning effort. No prompt was tuned on the results.
* Without analyst estimates the model had to infer expectations. A test with real consensus data
  would be a different experiment.
* 105 trades over four earnings seasons. Trades in the same week move together, so the real
  uncertainty is wider than the t-statistic suggests.
* The other ~380 priced events are unscored and remain a clean holdout for one future idea.

## Rerunning the replay

The run cost about $6.90. It needs `OPEN_API_KEY` in `.env`, and `gpt-5.1` is marked deprecated.

```bash
uv run python backtest/event_driven/score_events.py --root . --run
uv run python backtest/event_driven/simulate.py --root . --scores outputs/event_driven/scores_gpt-5.1-2025-11-13_medium.jsonl
```

## Rebuilding the dataset

```bash
uv run python backtest/event_driven/build_dataset.py events --root . --history <historify file the app is not using>
uv run --with pypdf python backtest/event_driven/build_dataset.py filings --root . --sample 150
uv run python backtest/event_driven/simulate.py --root .              # baselines
```
