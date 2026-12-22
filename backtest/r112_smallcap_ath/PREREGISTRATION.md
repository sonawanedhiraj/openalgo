# R112: small-cap all-time-high breakout swing with pyramiding (issue #823)

Written before any result was computed.

## Source

The operator's video summary:
- Go long small caps on all-time-high breakouts, or on a retest of the breakout level or the 20 EMA.
- Start about Rs75k per stock and pyramid toward Rs2L as the price rises.
- Cut losers with a 10% stop loss; never average down.
- Avoid SME, circuit-prone, illiquid, pump-and-dump and penny stocks.
- He sees a March–April small-cap seasonal rally.

The chart judgement and the Screener/ChatGPT step cannot be tested.

## Data

- **Source:** every NSE cash-market daily bhavcopy, 2004-01 → 2026-12, series EQ, BE and BZ. SME
  series (SM, ST) never enter. Delisted stocks are included, so there is no survivorship bias.
- **Adjustment:** splits, bonuses and rights are back-adjusted with NSE's own PREVCLOSE. On an
  ex-date it is the adjusted previous close, so factor = PREVCLOSE / prior CLOSE when it is more
  than 2% from 1. Dividends are not adjusted.
- **Known gap:** a symbol rename starts a new history. That stock needs 3 years before it can
  signal again.

## Point-in-time small-cap universe (re-formed every month-end, used next month)

- **Series:** EQ on the formation day, and no BE/BZ day in the last 60 sessions.
- **Price:** raw close >= Rs50 (no penny stocks).
- **Trading:** traded on >= 90% of the last 60 sessions.
- **Liquidity:** rank 151–750 by 60-day median traded value among EQ stocks (the top 150 are the
  large/mid proxy), and median traded value >= Rs50 lakh.
- **No circuits:** fewer than 3 days with high = low (locked) in the last 60 sessions.
- **No pump-and-dump:** 63-day return <= 100% on the signal day. Variant: filter off.

## Signal and entry

- **All-time high (ATH):** adjusted close above the highest adjusted high of all prior history.
  At least 750 prior sessions are required, so the first entries are in 2007.
- **E1 (primary):** buy at the next open after the breakout close.
- **E2 (variant), retest:** within 30 sessions of the breakout, buy at limit
  `max(prior ATH level, EMA20 of the prior day)` when the low touches it. Fill at the limit, or
  at the open if the bar opens below it. Cancelled if a close lands more than 10% below the
  breakout level first.
- **Ranking:** when signals exceed available cash, take the highest 126-day return first.

## Sizing and pyramiding

- **Capital:** Rs20L, no leverage. Cash earns nothing.
- **P1 (primary):** first tranche Rs75k. Add Rs62.5k when the close is >= entry × 1.10, and
  another Rs62.5k at >= entry × 1.20, up to Rs2L. Adds fill at the next open.
- **P0 (variant):** a single Rs75k tranche, no pyramid.
- **Cash limit:** a new entry or add happens only if cash covers it.

## Exits (whole position)

- **Initial stop:** 10% below the first entry, intraday. Fills at the stop, or at the open on a
  gap through it.
- **X1 (primary):** trailing stop at 15% below the highest close since entry, never below the
  initial stop.
- **X2:** close below the 50-day SMA, exit next open (initial stop still applies).
- **X3:** close below EMA20, exit next open (initial stop still applies).

## Gates (variants)

- **S:** entries only in March–June.
- **R:** entries only when the equal-weight universe index is above its 200-day average.

## Costs

- **Per side:** 0.12% statutory (STT 0.1%, exchange charges, stamp duty, DP charges) plus 0.25%
  slippage. Round trip about 0.75%.
- **Variant:** 0.5% slippage per side.

## Benchmarks

- **B1:** an equal-weight portfolio of the same monthly universe, rebalanced monthly, 0.37% per
  side on turnover.
- **B2, random-entry placebo:** the same sizing, pyramid and exits, but entries are random
  universe stocks on the same days with the same count. 200 draws.

## Splits

Train 2008–2016, validate 2017–2020, holdout 2021-01 → 2026-12.

## Pass (primary E1 / P1 / X1, all must hold)

1. Full-sample CAGR beats B1 by >= 3 pp, with a Sharpe ratio above B1's.
2. It beats B1 in train, validate AND holdout.
3. Its CAGR is above the 95th percentile of the B2 placebo, so the ATH signal adds something
   beyond the exits.
4. Max drawdown is no worse than B1 + 10 pp.
5. It beats B1 in >= 60% of calendar years.

Anything less is REJECT. Variants are reported, never promoted on this data.

## Amendment 1 (data handling only, before any result was computed)

- **PREVCLOSE is not adjusted.** NSE's bhavcopy PREVCLOSE is the raw prior close. For example,
  RELIANCE went 1645.40 → 818.10 on its 2017-09-07 1:1 bonus. The PREVCLOSE adjustment described
  under Data therefore finds nothing, so this amendment replaces it.
- **Multipliers come from NSE's corporate-actions feed** (`corp_actions.py`), 42,547 records for
  2003–2026:
  - bonus a:b → b/(a+b)
  - face-value split or consolidation → new FV / old FV
  - demerger or scheme of arrangement → open / prior close on the ex-date
- **Some actions are missing from the feed** (e.g. CIPLA 2004, BHARTIARTL 2009). Those are
  inferred from an opening gap at a standard ratio (within 6%), or from any opening gap-down
  beyond 45%. A crash after the open stays in the data as a real loss. 12 one-day drops of more
  than 45% remain unexplained and are kept raw; all are real events (Satyam 2009-01-07, Yes Bank
  2020-03-06, Infibeam 2018-09-28, …).
- **Rights issues** are not adjusted.
- **Funds and ETFs trade in series EQ.** They are excluded from the universe and its ranking,
  identified by an ISIN starting with INF or a fund-like symbol.
- **Saturday and Sunday special sessions** are included (30 in 2004–2026).
