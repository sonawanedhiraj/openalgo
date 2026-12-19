# R104: redbar_put live rules, 2026, on real Dhan option bars with the data gaps closed

Issue #802 (follow-up to R103 / #800). Scripts: `backtest/redbar_fno/dhan_r104/`. Data: 2,512,186 Dhan
rollingoption 1m bars in a separate research DuckDB (7,066 Dhan calls), NSE F&O bhavcopies to 2026-12-18.

## Verdict

**REJECT unchanged.** The data gaps are now closed: **443 of 449 trades (98.7%)** are priced from real
bars. On the same 442 trades, Black-Scholes says **+Rs2,64,858** and the real prices say **−Rs55,102**
at R101's 1% slippage per leg.

Closing the gaps made the real result less bad than R103's 2026 slice (−Rs3.26L), but it did not make
it positive. The six trades that cannot be priced carry +Rs8,587 under BS. Crediting them all at BS
still leaves the real book at −Rs46,515.

The verdict is sensitive to slippage. The book breaks even at about **0.72% slippage per leg**: it is
+Rs1.42L at 0% and −Rs2.52L at 2%. BS is optimistic by **Rs723 per trade** (median Rs654). As in R103,
the error sits in the entry: the real put costs a median 3.2% more than BS at entry, while the exits
agree (median +0.1%).

## Rules replayed: the live `redbar_put_service` defaults, and how they differ from R101

| Rule | Live (R104) | R101 |
|---|---|---|
| Day gate, qualifier, POB, 2R / breakeven at 1R | same (0.5 red share, body ≤ −0.9%, pob 0.44, NIFTY oversold skip at 3%) | same |
| Slots | 5/day, scan order (bar end, stronger red first) | same |
| **OI ≥ 500 lots** (Zerodha MIS rule, #595) | **applied** at the signal minute (Dhan OI, matches the bhavcopy OI exactly). A skip spends no slot | **none** |
| Flatten | **15:14** (the 15:14:00 print; exit from the first traded minute ≥ 15:14) | 15:20 |
| Strike | ATM nearest the **real** spot, +1 strike (historify × the Dhan-spot ratio) | nearest the back-adjusted historify price |
| Expiry | nearest monthly ≥ D+4, which covers the #669 block: Dhan code 2 on roll days | same expiry rule |
| Monthly stop | on the **REAL** net | on the BS net |
| Universe | names with listed stock options on D (#647). 131 signals on names that were not in F&O yet were dropped | the same names, dropped implicitly (no chain) |
| Window | 2026-01-01 → 2026-12-18 | through 2026-11-13 |

Parity check: the signal generator (`gen_r104.py`) reproduces **all 536** of R101's 2026 trades with
identical entry minutes, and 535 of 536 exit reasons. The one difference is the 15:14 vs 15:20 flatten.

The OI rule decides which trades exist. **1,187 signals were skipped for OI below 500 lots**, because
the ITM1 put is often thin. Without the rule, the R101-style book takes different trades.

## How each R103 gap class was closed

| R103 gap | What R104 did | Result |
|---|---|---|
| `no_bars`: next-month (code 2) rolls | Probed Dhan MONTH code 2 on 6 stocks × 6 days. **Dhan does serve it**: thinner volume, but traded every day. Fetched it for every 2026 roll signal | **26 code-2 trades priced**, 0 unavailable |
| `out_of_band_entry` | Fetched the **full day**, offsets −3..+3, PE, for every signal the live loop reached (an iterative fetch→price loop, because an OI skip frees a slot for a later signal) | **5** left. The ITM1 strike was outside Dhan's ±3 band at entry. Listed below |
| `unfillable_entry` | MARKET order → the first traded minute at or after the signal-bar end, up to the exit time | mean wait 0.44 min, p95 3 min, max 14. **No trade needed the late-entry fallback** (cap 15 min) |
| `no_trade_after_exit` | Exit at the contract's NSE bhavcopy close for D, floored at intrinsic | **3** trades (`exit_bhav`) |
| Deep ITM beyond the band | Intrinsic on the real spot; on 15:14 exits, raised to the bhavcopy close | **23** trades (`exit_beyond_band`), flagged |

CE was not fetched: it does not price a put, and skipping it saved half the calls.

**Unavailable at Dhan (6 trades, BS +Rs8,587):**

| Trade | Reason |
|---|---|
| SWIGGY 2026-05-21 K260 | ITM1 strike outside Dhan's ATM±3 band at entry |
| KAYNES 2026-06-19 K3400 | ITM1 strike outside Dhan's ATM±3 band at entry |
| PIIND 2026-08-10 K2800 | ITM1 strike outside Dhan's ATM±3 band at entry |
| INFY 2026-08-21 K1135 | ITM1 strike outside Dhan's ATM±3 band at entry |
| APLAPOLLO 2026-12-03 K1640 | ITM1 strike outside Dhan's ATM±3 band at entry |
| ICICIPRULI 2026-07-16 | no Dhan security id |

## Totals, 2026 (Rs, 1 lot per trade, R101 cost formula, 1% slippage per leg)

| Book | Trades | Win % | Net | Mean | Median | Max DD | Sharpe | Green months |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| BS, same priced trades | 442 | 44.1 | +2,64,858 | +599 | −844 | −95,478 | 1.17 | 5/12 |
| **REAL** | 443 | 39.7 | **−55,102** | −124 | −1,423 | −2,37,615 | −0.26 | 5/12 |
| REAL @0% slip | 443 | 41.5 | +1,41,846 | +320 | −992 | −1,14,330 | 0.66 | 5/12 |
| REAL @0.5% | 443 | 40.2 | +43,372 | +98 | −1,194 | −1,74,299 | 0.20 | 5/12 |
| REAL @2% | 443 | 36.3 | −2,52,050 | −569 | −1,860 | −3,64,247 | −1.20 | 4/12 |
| REAL, no-fallback trades only | 417 | 36.0 | −4,11,851 | −988 | −1,922 | −4,22,788 | −2.56 | 3/12 |

- Max DD is in rupees, against a ₹5L base: −47.5% for REAL and −19.1% for BS.
- The slippage rows re-price the same trade set. They do not re-run the monthly stop.
- **The positive tail is the 23 deep-ITM exits.** They contribute +Rs3.34L of real P&L, priced at
  intrinsic or the bhavcopy close. That is a floor, not an upper estimate, so the true real book is
  slightly better than −Rs55k, not worse. Without them the book is −Rs4.1L.

## Exit reasons and the error by component

| Reason | n | BS mean | REAL mean |
|---|---:|---:|---:|
| time (15:14) | 294 | +1,445 | +713 |
| target | 27 | +16,974 | +14,297 |
| stop | 102 | −5,871 | −6,095 |
| breakeven | 19 | −1,021 | −1,512 |

The BS-vs-real sign agreement is 92%.

## BS vs real, month by month (2026)

| Month | Taken | Priced | BS net | REAL net | BS win % | REAL win % | BS mean | REAL mean | BS max DD | REAL max DD |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Jan | 34 | 34 | +1,37,637 | +1,15,714 | 56 | 53 | +4,048 | +3,403 | −35,867 | −36,510 |
| Feb | 24 | 24 | −40,822 | −56,797 | 33 | 21 | −1,701 | −2,367 | −39,586 | −53,782 |
| Mar | 10 | 10 | +27,794 | +26,158 | 80 | 70 | +2,779 | +2,616 | −3,545 | −2,660 |
| Apr | 29 | 29 | −4,779 | −33,648 | 38 | 38 | −165 | −1,160 | −19,746 | −41,166 |
| May | 54 | 53 | −6,013 | −32,801 | 43 | 36 | −113 | −619 | −39,360 | −52,152 |
| Jun | 45 | 44 | +66,441 | +16,582 | 50 | 45 | +1,510 | +377 | −28,224 | −42,795 |
| Jul | 30 | 29 | −54,032 | −57,809 | 38 | 34 | −1,863 | −1,993 | −63,322 | −70,189 |
| Aug | 61 | 59 | −14,996 | −50,084 | 38 | 37 | −259 | −849 | −63,208 | −91,830 |
| Sep | 58 | 58 | +1,21,670 | +43,403 | 45 | 41 | +2,098 | +748 | −56,561 | −74,836 |
| Oct | 57 | 57 | +89,426 | +58,090 | 46 | 44 | +1,569 | +1,019 | −35,466 | −37,328 |
| Nov | 13 | 13 | −45,484 | −54,858 | 38 | 31 | −3,499 | −4,220 | −47,802 | −58,989 |
| Dec (to 18th) | 34 | 33 | −11,984 | −29,054 | 42 | 33 | −363 | −880 | −33,597 | −47,428 |
| **2026** | **449** | **443** | **+2,64,858** | **−55,102** | 44 | 40 | +599 | −124 | −95,478 | −2,37,615 |

- The monthly max DD is the drawdown in trade order within that month. The 2026 row uses daily equity.
- Months that hit the REAL ₹50k monthly stop end early; 715 signals were skipped for it. BS is shown on
  the same trades.

## Notes and caveats

- **Fills are at closes only, never on a traded=false minute.** Dhan and Kite bars agree per
  `docs/research/data/2026-12-18_dhan_vs_kite_option_bars.md`.
- **Costs are R101's formula** (brokerage, STT 0.1%, exchange, GST, stamp), not
  `open15_option_shadow.option_round_trip_charges`, so the numbers stay comparable with R101 and R103.
- **The 2026 historify stock bars are almost unadjusted**: the median Dhan/historify ratio is 1.000.
  The exceptions are ITC (dividend) and VEDL (ratio 1.91, likely a demerger adjustment); both are
  corrected through the ratio.
- **Dhan rate limit.** A second process calling Dhan at the same time (the index backfill, about 4/s,
  plus this run at 1/s) brought **HTTP 429 DH-904** at 09:32–09:37, and both runs stopped. Keep the
  combined rate under 5/s.
- **The live red-share universe** is today's tradeable universe. This replay uses R101's 210 names.
