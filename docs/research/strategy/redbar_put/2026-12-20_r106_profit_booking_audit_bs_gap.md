# R106: redbar_put profit booking, backtest audit, Black-Scholes vs Dhan gap (issue #812)

**Verdict: REJECT.** None of the 31 exit variants is net positive in either period at 1% slippage per leg.
The audit found real bugs. Fixing them makes the 2026 result worse: **-Rs55k becomes -Rs1.42L**.
These numbers supersede the 2026 figures in R104 and the R105 "no filter" row.

## 1. Bugs found

Net P&L at 1% slippage per leg, live rules, 2026-01-01 to 2026-12-18.

| Book | Trades | Net |
| --- | --- | --- |
| R104 as published | 443 | -Rs55,102 |
| R105 base (same code, spot factor from signal/flatten minutes) | 453 | -Rs64,267 |
| only the wrong-strike fix | 452 | -Rs71,949 |
| only the monthly-stop fix | 456 | -Rs76,887 |
| **all fixes** | **443** | **-Rs1,41,561** |

The fixes interact (which signals get the 5 daily slots changes), so the single-fix rows do not add up to the total.

1. **Wrong strike when Dhan data was not fetched.** The fallback used the day's closing price over the signal
   price as a split/dividend factor, so a normal intraday move shifted the strike. Signals were then OI-checked
   on the wrong contract and skipped. 82 symbol-days fetched and re-priced (553 calls, 547 with data, 6 empty). No signal is left unfetched.
2. **Monthly stop read the future.** It counted same-day trades that had not closed yet. Live counts closed trades only.
3. **Out-of-band winners were overpriced on time exits.** They took the higher of intrinsic and the official close.
   They now take fair value at the exit spot using the trade's own entry IV. This one is small in 2026.
   The 2024-25 book had the opposite error (intrinsic only, too low): fixing it moves 2024-25 from -Rs3.62L to -Rs1.53L.
4. **Out-of-date charges** (STT 0.15% from 2026-04-01, exchange 0.03553%): about -Rs0.8k, the two errors cancel.

Checked and clean: the stop is tested before the target, and breakeven arms only after its bar. On 3 live sessions 69
signals are common to both and 94% fire on the same bar. On 12 matched sandbox trades live made -Rs21,141 against a replay of
-Rs7,556 at 0% slippage and -Rs12,201 at 1%. Live entries cost a median 2.15% above the replay price, exits about 0.
Twelve trades is a small sample.

Still estimated: 21 winners leave the ATM+-3 strikes and have no traded exit price in 2026.

Corrected book by slippage per leg (2026): 0% +Rs52k, 0.5% -Rs45k, 1% -Rs1.42L, 2% -Rs3.35L.

## 2. Profit booking

Entries fixed; each rule can only exit earlier than the live rules. Fill = first traded minute close that meets the rule,
1% slippage per leg. Rules were written on the issue before any was run.

| Exit | 2024-25 net (523) | 2026 net (443) | Win 2024-25 / 2026 |
| --- | --- | --- | --- |
| **Live rules** | -Rs1.53L | **-Rs1.42L** | 41% / 40% |
| premium +10% | -Rs1.66L | -Rs2.52L | 68% / 63% |
| premium +15% | -Rs1.28L | -Rs2.49L | 58% / 55% |
| premium +20% | -Rs1.43L | -Rs3.09L | 52% / 48% |
| **premium +30% (best on 2024-25)** | **-Rs0.74L** | **-Rs3.20L** | 46% / 42% |
| premium +50% | -Rs1.24L | -Rs2.62L | 42% / 40% |
| premium +100% | -Rs1.22L | -Rs1.86L | 41% / 40% |
| stock 1R | -Rs2.80L | -Rs2.01L | 43% / 43% |
| stock move 1% | -Rs2.60L | -Rs3.87L | 54% / 47% |
| trail, arm +20%, give back 1/3 | -Rs3.26L | -Rs3.74L | 51% / 48% |
| everything out at 10:00 | -Rs3.55L | -Rs0.90L | 37% / 45% |
| everything out at 14:00 | -Rs2.26L | -Rs1.99L | 43% / 40% |

- Selected on 2024-25 the winner is +30%; on 2026 it loses Rs1.8L more than the live rules (t -2.4).
- Limit orders filled at the touch with no exit slippage (a best case) are also negative for every level, both periods.
- Booking raises the win rate but removes the few large winners that pay for the losers. In 2026, 37 of 443 trades gained
  more than 50% and brought in Rs5.36L gross. Average winner +33% of premium, average loser -20%.
- 10:00 is the least bad in 2026 and among the worst in 2024-25, so it is not a finding.

## 3. Black-Scholes vs Dhan

Same trades, same strikes, 1% slippage. The parts add up to the gap. 2026 uses the R104 book, which has the BS columns;
2024-25 uses corrected exits.

| | BS | Entry paid more | Exit received less | Real |
| --- | --- | --- | --- | --- |
| 2026 (442) | +Rs2.65L | **-Rs2.59L** | -Rs0.60L | -Rs0.55L |
| 2024-25 (523) | +Rs2.47L | **-Rs2.58L** | -Rs1.45L | -Rs1.56L |

- **The entry is the main cause: 81% of the gap in 2026, 64% in 2024-25.** The real put cost a median 3.3% / 2.5% more than BS.
- BS here had no intraday volatility. It drew a straight line between two daily closing IVs. In 2024-25 the median IV was
  30.4% at the previous close, **32.2% at the real entry** and 29.9% at the day's close. The strategy buys at 09:25 on a
  falling morning, when puts are dearest, and the closing prices never show it.
- IV then falls a median 1.2 to 1.5 points by 15:14, so the buyer also loses on the way out.
- On a spread-thin edge this is decisive: about Rs720 a trade against a BS profit of about Rs600 a trade in 2026.
- 41 of the 523 trades in 2024-25 sit on back-adjusted stock prices (spot differs by more than 1.5%); they move the gap by only Rs15k.

The Dhan bars are traded prices, so they are the ones to trust. Do not use daily-IV BS for intraday option buying.

## Limits

2026 had already been used by R104 and R105, so it is not a clean holdout. That favours the rules, and they still fail.
R105's filter results were not recomputed with the fixes; its rule C put result (+Rs6k, t 0.08) should be read as zero or worse.
The stock-short lead from R105 does not use option prices and is unaffected by the option-pricing fixes.

Scripts: `backtest/redbar_fno/dhan_r106/`.

## Addendum: does entering mid-minute explain the result?

Live buys 20-26 seconds into the 09:25 minute; the replay fills at that minute's last traded price.

**Live sandbox vs replay, 2026-12-14 and 12-17** (8 of 10 trades have the same strike in both; after charges):
live -Rs22,698, replay -Rs20,715 at 0% slippage and -Rs23,698 at 1%. The gross difference is -Rs1,975: entries -Rs4,227
(timing and spread together), exit prices +Rs495, different exit minute (MCX, INDIGO) +Rs1,757. Per trade the gap is
-Rs907 to +Rs1,287. Excluded: IRFC (no Dhan bars for its strike) and TMPV (not in the replay book).
2026-12-18 is left out: four of its five exits carry the 15:14:00 stamp and were filled in afterwards, not traded live. The fifth,
PREMIERENE, is the largest single gap: live +Rs14,885, replay +Rs25,188 gross (target hit two minutes earlier live).

**Across the full book** the median 09:25-type entry minute has a range of 2.6% (2024-25) and 3.3% (2026) of premium, but its
close minus open averages +0.24% and 0.00%, so the error is large per trade and has no direction.

| Net at 1% slippage | 2024-25 (523) | 2026 (443) |
| --- | --- | --- |
| entry at minute close (replay) | -Rs1.53L | -Rs1.42L |
| entry at minute open | -Rs1.29L | -Rs1.38L |
| entry ~22 s in (interpolated) | -Rs1.38L | -Rs1.39L |
| random point in the minute, 90% of 300 runs | -1.61L to -1.34L | -1.59L to -1.33L |
| always the minute's lowest price (impossible) | +Rs0.58L | +Rs0.51L |
| stop/target exits at the minute's best price (impossible) | -Rs0.47L | -Rs0.30L |

Conclusion: minute bars do not cause the loss. Limits: 8 matched trades; sandbox fills are simulated at the quoted bid/ask; the
22-second price is interpolated because Dhan has no second-level history.
