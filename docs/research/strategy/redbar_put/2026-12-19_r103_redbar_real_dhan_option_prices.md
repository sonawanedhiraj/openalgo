# R103: Red Bar ITM-put book (R101) repriced on REAL Dhan option bars

**Date:** 2026-12-19. **Issue:** #800. **Verdict: REJECT the R101 option P&L.** On real 1-minute option prices, the same trades lose money. BS had them at +₹7.6L; real prices give **−₹3.9L** (central estimate) on the 925 trades that can be priced, at R101's own 1% slippage and charges. The result is still negative at 0% slippage (−₹56k). BS is **₹1,187/trade optimistic** on average, which matches the ₹1,180/trade the December live-price check found (R101 Check 3).

## What was repriced

- **Book:** R101 exactly as frozen (`backtest/redbar_fno/exit_variants_priced.csv`, variant `be_1R_eod`, NIFTY-oversold days skipped). That gives 1,227 candidates from 2024-01-02 to 2026-11-13. The ₹50k monthly stop applied on the BS P&L reproduces R101's **1,138-trade book (+₹11.51L)**.
- The stock-level signal, stop / breakeven / 2R target / 15:20 exit, lot size and charge formula are unchanged. The charges are brokerage ₹20×2 + GST, exchange 0.05%, STT 0.0625% (0.1% from Oct 2024) on sells, and stamp. Slippage is per leg.
- **Data:** Dhan `rollingoption`, MONTH series, PE, ATM−3..ATM+3. Only the trade days were fetched: 8,568 calls (7,838 ok, 730 empty, 0 errors), 2.80M bars, into `db/options_history.duckdb`. The expiry code was set per trade: 1 when R101's contract was the current month, 2 when it had rolled to next month (≥ D+4 rule).
- **Fill rules** (`docs/research/data/2026-12-18_dhan_vs_kite_option_bars.md`):
  - Closes only.
  - Entry is the close of the first traded minute starting at or after t_in + 1 min, waiting at most 5 min. Otherwise the trade is **unfillable**.
  - Exit is the close of the first traded minute at or after the stock exit minute.
  - Never fill on `traded = false`.
  - A missing minute means the strike was outside the ATM±3 band. Such trades are **unpriceable**, never ₹0.

### Two data problems found in R101 itself

1. **historify's stock 1m is dividend back-adjusted.** On 1,133 trades with a Dhan spot, the historify entry sits a median 0.0% away, but 5% of trades are ≥ 2.4% below the real spot (GAIL −9.6%, IOC −8.6%, COALINDIA −6%, BANKBARODA −9%). For those trades R101 chose its "ITM1" strike from a price nobody traded at, so it often bought an OTM put. The primary run below therefore picks the contract **as a live trader would**: Dhan's ATM+1 put strike at the entry minute (`dhan_atm1`). R101's own strike is reported alongside (`book_strike`); the conclusion does not change.
2. **Dhan's `spot` field has rare bad prints.** RECLTD on 2024-02-28 reads 1151 against a real ~426. Exits estimated from spot use the real spot at entry × the stock's own move.

## Coverage (R101's 1,138-trade book, `dhan_atm1`)

| Status | Trades | What it means |
|---|---:|---|
| ok | 870 | entry and exit both on traded Dhan minutes |
| exit out of band | 55 | big move took the put past ATM+3 → exit estimated (below) |
| no bars | 80 | Dhan returned nothing for that day/expiry. Mostly the rolled next month (code 2: 564 of 1,225 windows empty) and ICICIPRULI (no Dhan id) |
| strike out of band at entry | 60 | ATM+1 not served at the entry minute |
| unfillable entry | 49 | no traded minute within 5 min of the signal |
| no trade after exit | 24 | strike in band but never traded again that day |

Median entry wait 0 min (mean 0.29); median exit wait 0 min (mean 1.7, max 98).

**The 55 out-of-band exits are mostly R101's big winners**, because a 2R stock fall carries an ITM put several strikes deeper. They cannot be dropped, so they are priced two ways:
- **Lower bound:** intrinsic `K − real spot`.
- **Proxy:** for 15:20 time exits on the same contract, the NSE bhavcopy close of that contract, floored at intrinsic. Target exits stay at intrinsic.

The proxy row is the central estimate.

## BS vs real, same trades (₹, 1 lot/trade, 1% slip + charges)

| Book (`dhan_atm1`) | Trades | Win % | Net | Mean | Median | Max DD | Daily Sharpe | CAGR on ₹5L | Green months |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| R101 book, all, BS | 1,138 | 45.4 | +11,51,073 | +1,011 | −503 | −1,18,025 | 1.59 | +47.0% | 23/35 |
| Priced (ok + out-of-band exits), **BS** | 925 | 44.3 | **+7,58,148** | +820 | −673 | −1,03,595 | 1.16 | +34.0% | 22/35 |
| Same, **REAL**, exits at intrinsic (lower bound) | 925 | 39.0 | −5,90,419 | −638 | −1,450 | −7,29,362 | −1.13 | ruin* | 10/35 |
| Same, **REAL**, bhavcopy-close proxy (central) | 925 | 39.7 | **−3,91,249** | −423 | −1,400 | −5,43,124 | −0.77 | −47.2% | 11/35 |
| Strict ok-only, BS | 870 | 41.1 | −2,93,537 | −337 | −1,127 | −3,98,091 | −0.81 | — | 16/35 |
| Strict ok-only, REAL | 870 | 37.2 | −10,48,662 | −1,205 | −1,647 | −10,83,707 | −2.65 | ruin* | 6/35 |
| Monthly stop re-run on REAL P&L | 802 | 38.0 | −6,28,502 | −784 | −1,590 | −7,34,504 | −1.38 | ruin* | 9/35 |

\*The loss exceeds the ₹5L notional capital used for CAGR (the book is 1 lot/trade; ₹5L = 10× the monthly stop).

**R101's own strike (`book_strike`, 907 priced):** BS +₹6.70L → REAL −₹5.50L at the lower bound, **−₹1.79L at the central estimate**, Sharpe −0.40, 15/35 green months. The direction is the same.

### Slippage sensitivity (REAL, 925 trades, intrinsic exits)

| Slippage per leg | 0% | 0.5% | 1% | 2% |
|---|---:|---:|---:|---:|
| Net | −56,373 | −3,69,089 | −5,90,419 | −10,33,079 |

### By year (925 trades, 1% slip, intrinsic exits)

| Year | Trades | BS net | REAL net | BS win % | REAL win % |
|---|---:|---:|---:|---:|---:|
| 2024 | 165 | +2,06,930 | −1,14,351 | 40.6 | 36.4 |
| 2025 | 346 | +1,87,569 | −1,50,407 | 45.1 | 39.3 |
| 2026 | 414 | +3,63,649 | −3,25,662 | 45.2 | 39.9 |

Real is negative in every year.

### Where BS goes wrong

| Exit reason | Trades | BS mean | REAL mean |
|---|---:|---:|---:|
| target (2R) | 48 | +20,962 | +16,025 |
| 15:20 time | 665 | **+1,400** | **−72** |
| stop | 176 | −6,583 | −7,096 |
| breakeven | 36 | −560 | −1,745 |

- **BS − REAL per trade: mean ₹1,187, median ₹738** (central). Trade-sign agreement is 89%.
- **The edge lived in the 665 time exits.** Under BS they average +₹1,400; on real prices they are flat. These are the trades where the stock drifts and the put is held all day, so the result depends only on how the option is priced, not on the stock signal.
- **Entry is where BS is wrong.** BS prices the put a median **4.1% cheaper than the real entry** (p25 −9.6%). R101 interpolated IV linearly between the D−1 and D bhavcopy closes, but on a red-open, red-breadth morning the real put IV is bid up at 09:25. At the exit, BS and real agree (median −0.3%).
- Real winners still exist: target trades keep 76% of their BS value. There are too few of them (48 of 925) to pay for flat time exits, stop losses and charges.

## Robustness

- **Noise (#798 budget):** the median real premium is ₹21,990. Per-fill vendor noise (median 0.26%, p95 2.5%) is about ₹80 per trade typical and ₹775 at p95, about ₹13.5k at 1 sd over 925 trades, and unbiased. The BS gap of ₹1,187/trade (₹11L in aggregate) is about 80× that.
- **Unpriced trades:** the 213 unpriced book trades carry BS +₹3.93L. Even the most generous bound does not rescue the strategy. That bound credits every unpriced trade at its full BS P&L and the out-of-band exits at the bhavcopy proxy: −₹3.91L + ₹3.93L ≈ **₹0 over 3 years**, against R101's +₹11.5L. Correcting the unpriced trades by the measured ₹868/trade strict gap leaves about −₹2L.
- **Cross-check against real Kite fills** (`r103_kite_vs_dhan.csv`): R101 Check 2 has 24 trades from 2026-11-20 to 12-04. Of those, 20 price on Dhan and 4 do not; the 4 include APLAPOLLO's +₹37k target, KEI and GODFRYPHLP, which left the band, the same out-of-band pattern as above. Exits match Kite exactly (median diff 0.0%). Entries are +0.29% higher on Dhan, because R103 fills at the minute close while Check 2 used Kite's minute open, which equals the previous close in 69% of minutes. The 20 priced trades net −₹40k on Dhan vs −₹27k on Kite (SAIL alone accounts for ₹11k: Kite open 6.94 vs Dhan close 9.00).

## Verdict and consequence for `redbar_put`

**REJECT the option leg.** R101's +₹11.5L was a Black-Scholes artefact: an under-priced entry (IV) plus a dividend-adjusted underlying. On real prices the ITM-put book loses money in every year at every slippage level tested. The stock-level Red Bar signal (+0.085%/trade gross, R101 base table) is untouched by this round, but one option per signal on stocks does not carry it.

`redbar_put` stays in **sandbox**. Its live gate in PLAN.md (≥ 60 real fills, net > 0, slippage < ₹1,000/trade) now has a backtest prior of a loss. This round adds no case for going live. Deciding whether to keep the sandbox measurement running is the operator's call.

## Files

`backtest/redbar_fno/dhan_r103/`:
- `fetch_r103.py`: targeted backfill.
- `price_r103.py`: pricing, both strike variants.
- `kite_vs_dhan_r103.py`: 24-trade cross-check.
- `r103_trades.csv`: per trade, both variants.
- `r103_summary_*.csv`, `r103_by_year_*.csv`, `price.log`, `fetch.log`.

Reproduce from the worktree root:

```
OPTIONS_HISTORY_DATABASE_PATH=<db/options_history.duckdb> PYTHONPATH=. uv run python \
  backtest/redbar_fno/dhan_r103/price_r103.py backtest/redbar_fno/exit_variants_priced.csv \
  backtest/redbar_fno/dhan_r103 backtest/redbar_fno/range_check_trades.csv
```

Both input CSVs are R101 outputs from the main checkout (untracked there).
