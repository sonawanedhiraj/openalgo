# R112: small-cap all-time-high breakout swing with pyramiding (issue #823)

**Verdict: REJECT.** The strategy fails 3 of the 5 pre-registered checks, including the holdout.

The all-time-high signal is real: the strategy beats 97% of random-entry placebos that use the
same exits. Its trailing exit also cuts the small-cap crash risk sharply: max drawdown is −27%
against −76% for an equal-weight small-cap portfolio. But over 2008–2026 it makes only +0.85 pp
a year more than simply holding the same small caps. In the 2021–26 holdout it makes 6.7 pp a
year less.

Rules were pre-registered before any result:
[`backtest/r112_smallcap_ath/PREREGISTRATION.md`](../../../../backtest/r112_smallcap_ath/PREREGISTRATION.md)
(commit 79d3172e7). Amendment 1 changed only the data handling and was also committed before any
result (3be561ef9).

## What was tested

The idea comes from the operator's video summary:
- Buy small caps that close at an all-time high.
- Pyramid from Rs75k toward Rs2L per stock.
- Cut losers with a 10% stop and never average down.
- Avoid SME, circuit-prone, illiquid and penny stocks.

The parts that cannot be tested were left out: chart reading, and screening through Screener.in
and ChatGPT.

**Primary rule set (E1 / P1 / X1):**
- Entry: buy at the next open after a close above the highest high of all prior history
  (at least 750 prior sessions).
- Pyramid: Rs75k first tranche, plus Rs62.5k at +10% and again at +20%, capped at Rs2L.
- Exits: 10% initial stop, then a trailing stop 15% below the highest close.
- Capital: Rs20L, no leverage.
- Costs: 0.37% per side (0.12% charges + 0.25% slippage).

**Universe, re-formed every month with no survivorship bias:**
- NSE series EQ, price ≥ Rs50.
- Rank 151–750 by 60-day median traded value, with at least Rs50 lakh a day.
- Fewer than 3 locked-circuit days in the last 60 sessions; no BE/BZ series; no ETFs.
- On the signal day, the 63-day return must be ≤ 100% (pump filter).
- Median size: 410 stocks a month (41 in 2004, 566 in 2026).

## Data

Every NSE cash-market bhavcopy from 2004-01-01 to 2026-12-21: 5,705 sessions, 4,849 symbols and
8.96M rows. Delisted stocks are included and the 30 weekend special sessions are kept.

**PREVCLOSE trap.** NSE's bhavcopy PREVCLOSE is the raw prior close, not an adjusted one. For
example, RELIANCE closed at 1645.40 and then 818.10 on its 2017-09-07 bonus. Splits and bonuses
are therefore adjusted from NSE's corporate-actions feed, which has 42,547 records:
- 1,401 multipliers were mapped from the feed.
- 477 actions the feed misses were inferred from an opening gap. This catches splits such as
  CIPLA 2004 and BHARTIARTL 2009.
- 12 one-day drops of more than 45% remain unexplained, and all of them are real crashes: Satyam
  2009-01-07, Yes Bank 2020-03-06, Infibeam 2018-09-28 and GTL 2011-06-20. They stay in the data
  as losses.
- Rights issues and dividends are not adjusted.

## Result vs the pre-registered checks

The benchmark (B1) is an equal-weight portfolio of the same monthly universe, rebalanced every
month with the same costs.

| # | Check | Strategy | Benchmark / bar | Pass? |
|---|---|---|---|---|
| 1 | CAGR ≥ B1 + 3 pp, with a higher Sharpe | 9.95% CAGR, Sharpe 0.92 | 9.10% (+0.85 pp), Sharpe 0.52 | **FAIL** |
| 2 | Beats B1 in train, validate and holdout | +5.7 / +0.6 / **−6.7** pp | all > 0 | **FAIL** |
| 3 | CAGR above the 95th percentile of the random-entry placebo | 9.95% | 9.6% (median 7.0%) | pass |
| 4 | Max drawdown ≤ B1 + 10 pp | −27.1% | −76.0% | pass |
| 5 | Beats B1 in ≥ 60% of years | 10/19 (53%) | 60% | **FAIL** |

CAGR by period:

| Period | Strategy | Benchmark |
|---|---|---|
| Train (2008–16) | 8.7% | 3.0% |
| Validate (2017–20) | 7.6% | 7.1% |
| Holdout (2021–26) | 13.3% | 20.0% |

**Placebo.** The placebo keeps the same dates, signal counts, sizing, pyramid and exits, but the
entries are random universe stocks (200 draws). The strategy's Sharpe of 0.92 and drawdown of −27%
both beat every one of the 200 draws. Its full-period CAGR is at the 97th percentile, but in the
validate period it is at the 59th and in the holdout at the 89th.

## Variants (reported only, none promoted)

| Variant | CAGR | vs B1 | Holdout vs B1 | Sharpe | Max DD | Years beat |
|---|---|---|---|---|---|---|
| E1 P1 X1, primary | 10.0% | +0.8 | −6.7 | 0.92 | −27% | 10/19 |
| E2: buy the retest of the breakout level or EMA20 | 10.6% | +1.5 | −5.4 | 0.97 | −26% | 8/19 |
| P0: no pyramid, Rs75k flat | 8.3% | −0.8 | −11.2 | 0.91 | −22% | 8/19 |
| X2: exit on close below the 50-day SMA | 10.0% | +0.9 | −9.2 | 0.90 | −25% | 8/19 |
| X3: exit on close below EMA20 | 4.0% | −5.1 | −14.0 | 0.39 | −34% | 7/19 |
| No pump filter | 10.5% | +1.3 | −7.4 | 1.01 | −24% | 10/19 |
| S: enter only in March–June | 9.0% | −0.1 | −10.3 | 1.07 | −20% | 8/19 |
| R: enter only when the small-cap index is above its 200-day average | 9.9% | +0.8 | −7.1 | 0.98 | −23% | 9/19 |
| 0.5% slippage per side | 9.7% | +0.5 | −7.2 | 0.86 | −29% | 8/19 |

No variant beats the benchmark in the holdout. The March–June seasonal gate does not add return:
it gives up 0.9 pp of CAGR for a smoother curve.

## Why it fails

- **It sits half in cash.** Average exposure is 57%, because most breakouts are stopped out or
  trailed out within weeks: the median hold is 23 days. Small caps gained 20% a year in 2021–26,
  and a strategy that is half in cash cannot keep up. Against a benchmark scaled to the same 57%
  exposure, the strategy wins clearly: 10.0% vs 5.7% CAGR, Sharpe 0.92 vs 0.55.
- **Pyramiding is the profit engine, and it is fragile.**
  - The 754 trades that reached all three tranches made Rs2.70 cr.
  - The 2,115 trades with one or two tranches lost Rs1.47 cr.
  - Only 22% of trades win, and the 10 best trades are 38% of all profit.
  - A pyramided trade that reverses loses money even when it exits above the first entry, because
    the adds were bought higher. SKFINDIA in 2024 exited above its first entry and still lost 9.2%.
- **The momentum premium faded.** The excess return was +5.7 pp a year in 2008–16, +0.6 pp in
  2017–20 and −6.7 pp in 2021–26. This matches R83, where momentum died in the 2024–26 holdout.

## Audit

Six random trades were re-derived from the raw panel and all matched:
- The signal close was above the prior all-time high.
- Entry was at the next adjusted open.
- The stop or trail level and the fill (stop price, or the open on a gap) were correct.
- No earlier missed stop was found on the path.

The trades were BERGEPAINT 2013, DHAMPURSUG 2022, WABAG 2015, SKFINDIA 2024, FINPIPE 2013 and
GRINDWELL 2021.

## Caveats

- There is no market-cap data. "Small cap" is a traded-value rank (151–750), which mixes in some
  mid caps and leaves out the illiquid micro caps where the video's best gains probably came from.
- Index constituents before 2026 were not available, so the universe is a proxy.
- Cash earns nothing in the backtest. At a liquid-fund rate of about 6%, the 43% idle cash would
  add roughly 2.5 pp a year. That narrows the full-sample gap but does not close the holdout gap
  (−6.7 pp).
- The video's skills cannot be tested: chart reading, trimming on a pullback in gains, and stock
  selection with ChatGPT.

## Files

`backtest/r112_smallcap_ath/` contains `fetch_eq_bhav.py`, `corp_actions.py`, `build_panel.py`,
`r112_backtest.py` and `PREREGISTRATION.md`. The outputs are in `out/`, which is gitignored and
regenerable. The data (about 2 GB) lives outside the repo in `research_db/eq_bhav/`.
