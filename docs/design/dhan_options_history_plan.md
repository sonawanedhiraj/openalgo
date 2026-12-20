# Plan: historical (expired) options data from Dhan into a separate DuckDB

Status: phase 0 (probe) done; phase 1 DB module = #794 / PR #795; phase 2 client + backfill CLI = #796. Date: 2026-12-18.

**Phase 3 (#798) verdict: same data as Kite** ([cross-check](../research/data/2026-12-18_dhan_vs_kite_option_bars.md); 92,164 matched minutes). Volume totals agree within 0.3%, OI is equal 99.7% of the time, and closes show unbiased noise (median 0–0.26%, p95 0.5–2.5%). Backtests must follow three rules: (1) fill at **closes**, never opens; (2) never fill on a `traded=false` bar, because about a quarter of them had real trades and some padded prices were more than 20% stale; (3) budget that per-fill noise.

**Run it:** `uv run python -m services.options_history_backfill --underlyings NIFTY,BANKNIFTY --from 2021-12-20 --to 2026-12-17 --strikes 10 --dry-run` (drop `--dry-run` to fetch). It defaults to WEEK for NIFTY/SENSEX and MONTH otherwise (`--flag` overrides), and offsets are fetched nearest-ATM first. Smoke 2026-12-18: NIFTY + RELIANCE, ATM±1 CE/PE, 10–11 Dec, came to 12 calls and 9,357 bars. The NIFTY ATM CE matched the probe bar for bar, and a re-run planned 0 calls. Even RELIANCE's ATM CE had 168 of 780 minutes with zero volume, so the `traded` flag matters for stock options.

## Why

Kite does not serve expired contracts, so every options backtest so far has used
Black-Scholes. Real fills showed BS to be optimistic by roughly ₹1,180 per trade
on redbar_put, and the same held in R101 and the open15 options overlay. The
CAS straddle has had to record its own data going forward because no history
existed. Dhan's **expired options API** covers this gap. It returns strike-wise
1m/5m/15m/25m/60m OHLC plus IV, OI, volume and spot for the **last 5 years**.

## Facts checked (2026-12-18)

| Item | Finding | Source |
| --- | --- | --- |
| Endpoint | `POST https://api.dhan.co/v2/charts/rollingoption` | Dhan docs export, verbatim |
| Strikes | Relative to ATM (`"ATM"`, `"ATM+1"`, …). Up to ATM±10 for index options near expiry, ATM±3 for everything else. | Docs, summarized: **verify** |
| Expiry | `expiryFlag` WEEK/MONTH + `expiryCode` 1 near / 2 next / 3 far. **The expiry DATE is not returned.** | Docs |
| Request | `exchangeSegment` NSE_FNO/BSE_FNO, `interval` 1/5/15/25/60, `securityId` = underlying, `instrument` OPTIDX/OPTSTK, `drvOptionType` CALL/PUT, `requiredData` [open,high,low,close,iv,volume,strike,oi,spot], `fromDate`/`toDate` YYYY-MM-DD | Docs, summarized: **verify** |
| Span | About 1 day per call (summary). This drives the volume math below. | **verify** |
| Response | `data.ce` / `data.pe`, each holding parallel arrays (`open`…`spot`, `strike`, `timestamp`). The timestamp format is not documented. | **verify** |
| Limits | Data APIs: 5 req/s, **100,000 per day** | Docs, verbatim |
| Cost | Requires the **Data API subscription (₹499/month)**. Error `806` / `DH-902` means it is not subscribed. | Docs, verbatim |
| Token | `DHAN_BROKER_API_KEY` in `.env` is a Dhan JWT access token. It carries `dhanClientId` and **expired 2026-12-17 20:06**. Dhan tokens last **24 h**. `GET /RenewToken` extends a token only while it is still alive. | Decoded from `.env` locally; the value was never printed |

**Consequence:** a fresh token is the first step.

## Phase-0 probe results (2026-12-18, live)

Twelve calls were made with the new token, which is valid until 2026-12-19 22:28. The raw responses are saved in
[`docs/research/data/2026-12-18_dhan_rollingoption_probe.json`](../research/data/2026-12-18_dhan_rollingoption_probe.json).

| Question | Answer (observed) |
| --- | --- |
| Subscription | **Active**: every well-formed call returned HTTP 200 with data |
| `client-id` header | **Not needed**: `access-token` alone returns the same data |
| NIFTY `securityId` | `13` with `instrument=OPTIDX`, `expiryFlag=WEEK`, `expiryCode=1` |
| Span per call | **At most 2 calendar days.** `from=to` returns 1 day and `from..from+1` returns 2. Any wider span returns HTTP 400 `DH-905`. `toDate` is **inclusive**. |
| Weekend / holiday | HTTP 200 with **empty arrays**, not an error |
| History depth | 2022-01-10 returned a full day, so the ~5-year claim holds |
| Timestamps | **Epoch seconds (UTC)** → convert to IST. Bar 09:15 = `1796874300` on 2026-12-10 |
| Session length | 2022: bars run 09:15–15:30. **2026: bars run to 15:44**, with real volume after 15:30 (post-CAS index-option session) |
| Strike range | NIFTY `ATM+10` works. Stock `ATM+3` works. **Stock `ATM+4` returns HTTP 200 with zero bars**, a silent empty result rather than an error |
| Response shape | `data.ce` / `data.pe` (the other side is `null`), with parallel arrays `open, high, low, close, volume, oi, iv, spot, strike, timestamp` |
| Untraded minutes | **Padded like Kite.** The RELIANCE ATM+3 CE had 235 of 780 bars with zero volume, and 219 of those were flat at the prior close. NIFTY ATM had none |
| ATM is re-evaluated **every minute** | One "ATM+3" series is a **mixture of contracts**. RELIANCE's flipped 1350↔1340↔1330… about 50 times in two days, with the `oi` column jumping each time (16.6M ↔ 8.8M). |

Design consequences:

1. **The absolute `strike` column is the contract key**, and the offset is only the fetch coordinate. A fixed-contract series (for example "the 1340 CE held from 09:20 to 09:30") is assembled by pivoting every fetched offset on `strike`. It exists only while the contract stays inside the fetched ±N band, so for stocks (±3 max) a contract drops out once spot moves about 3 strikes. Backtests must treat a gap as **missing, not zero**.
2. **Store `volume=0` bars, but flag them** (`traded = volume > 0`). A padded bar is not a price anyone could trade at. This is the same rule as the Kite option bars memory.
3. **An empty 200 is its own fetch-log status** (`empty`), kept separate from `ok` and `error`. That way a bad offset or a holiday is never mistaken for "fetched, no data", and a weekend never counts as a gap.
4. **Fetch in 2-day windows.** Mon–Tue, Wed–Thu and Fri pairs need ≈3 calls per week instead of 5, which brings the volume figures below down by about 40%.

## Decision: a separate DuckDB is the right call

Proposed file: `db/options_history.duckdb`, env `OPTIONS_HISTORY_DATABASE_PATH`.

1. **Blast radius.** `historify.duckdb` was corrupted on 2026-12-12
   (`db/historify_corrupt_20261212.duckdb`). Historify feeds the live scanner, the
   strategies' daily-D gates and sector_follow. A multi-GB, multi-week backfill
   should not share that file.
2. **DuckDB allows one read-write process per file.** The running app holds
   historify open read-write. A separate file lets the backfill run as a
   standalone CLI process for days without contending with the app. The app does
   not need to open this file at all until a UI or reader is wanted.
3. **The shape differs.** Historify is keyed by `(symbol, exchange, interval, ts)`
   on a real tradable symbol. These rows are keyed **ATM-relative**: (underlying,
   expiry series, ATM±n, CE/PE, ts). Each row carries the absolute strike, so it
   maps to a different real contract from minute to minute. Forcing that into
   `market_data` would fake symbols.
4. **Size and backup.** The file can be backed up, vacuumed or rebuilt on its own
   schedule. Losing it costs a re-fetch, never live trading.

Rejected alternatives: a new table inside historify (fails reasons 1 and 2) and
Parquet files (no upsert or resume log, and the repo already has DuckDB patterns).

## Design

### `database/options_history_db.py` (new)
Copies historify's proven patterns: one shared connection per process plus the
`_synchronized_write` lock, and a path resolved at import from the env var.

```sql
options_ohlcv(
  underlying VARCHAR, segment VARCHAR, instrument VARCHAR,     -- NIFTY, NSE_FNO, OPTIDX
  expiry_flag VARCHAR, expiry_code TINYINT,                    -- WEEK/MONTH, 1/2/3
  expiry_date DATE,             -- derived (see below), NULL until resolved
  strike_offset SMALLINT,       -- -10..+10 (ATM = 0)
  option_type VARCHAR,          -- CE/PE
  interval VARCHAR, ts TIMESTAMP,   -- IST, naive, same convention as historify
  strike DOUBLE, open DOUBLE, high DOUBLE, low DOUBLE, close DOUBLE,
  volume BIGINT, oi BIGINT, iv DOUBLE, spot DOUBLE,
  fetched_at TIMESTAMP,
  PRIMARY KEY (underlying, expiry_flag, expiry_code, strike_offset, option_type, interval, ts))

options_fetch_log(              -- one row per API call; drives resume and idempotency
  underlying, expiry_flag, expiry_code, strike_offset, option_type, interval,
  trade_date DATE, status VARCHAR, rows INT, error VARCHAR, fetched_at,
  PRIMARY KEY (underlying, expiry_flag, expiry_code, strike_offset, option_type, interval, trade_date))

dhan_underlyings(symbol, segment, instrument, security_id, refreshed_at)
```

- **Use the absolute strike, never the offset, to identify a contract.**
  Backtests join on `(underlying, expiry_date, strike, option_type)`. The offset
  is only how the data was fetched.
- **`expiry_date` is derived** from the trade date + `expiry_flag/code`, using the
  NSE expiry calendar. Weekly expiry moved from Thursday to Tuesday, and holidays
  shift dates. Check it against the trade-date-vs-expiry pattern that
  `cas_straddle` already decides from the master contract. If a date can't be
  resolved, leave it NULL rather than guess.
- Upsert is `ON CONFLICT DO UPDATE`, so a re-fetch is idempotent.

### `services/dhan_options_client.py` (new)
- **Does not reuse `broker/dhan/api/data.get_api_response`.** That function takes
  `client-id` from `BROKER_API_KEY`, which on this install is the **Zerodha**
  key. The new client reads `DHAN_BROKER_API_KEY` and takes `dhanClientId` from
  the JWT payload. It is a read, not a signature check, and it never logs the
  token.
- Uses its own token bucket at about 4 req/s, below the 5/s limit, so it does
  not share or starve the broker module's limiter.
- Checks the token's `exp` **before** a run. Since #804 a
  missing or expiring token is generated via TOTP (`services/dhan_token_service.py`).
  `/RenewToken` is not used: Dhan documents it only for tokens made on Dhan Web. On `807`/`809`
  (expired or invalid) or `806`/`DH-902` (no subscription), it stops the run
  loudly: these are not per-call retries.
- Stops for the day at a configurable cap, default 90,000 calls, under the
  100k daily limit.

### Underlying security IDs
Read from Dhan's public scrip master
(`https://images.dhan.co/api-data/api-scrip-master.csv`, the same URL
`broker/dhan/database/master_contract_db.py` uses) into `dhan_underlyings`.
**This must not write to `SymToken`.** That table is the Zerodha primary's master
contract, and a non-primary write corrupts it.

### `services/options_history_backfill.py` (CLI, not wired into the app)
```
uv run python -m services.options_history_backfill \
  --underlyings NIFTY,BANKNIFTY --flag WEEK --codes 1 --strikes 10 \
  --interval 1 --from 2021-12-01 --to 2026-12-17 [--dry-run]
```
- Builds the plan as (day × underlying × offset × CE/PE). It skips anything
  `options_fetch_log` marks `ok`, and trading days come from
  `data_freshness_service.is_trading_day`.
- `--dry-run` prints the call count and ETA against the daily cap.
- Can be restarted at any point and resumes from the log.

## Volume (why scope matters)

> The table below assumes 1 day per call. With the probed 2-day windows, multiply
> every row by about 0.6. For example, NIFTY weekly ±10 over 5 years comes to
> about 31k calls, roughly 2 h at 4 req/s, and the full stock universe drops to
> about 23 days at the cap.

At about 1 call per (day, underlying, strike, side), 5 years is about 1,240 trading days:

| Scope | Calls | At 4/s | Days at the 90k cap |
| --- | --- | --- | --- |
| NIFTY weekly, ATM±10, CE+PE | ~52k | ~3.6 h | 1 |
| + BANKNIFTY monthly ±10 / SENSEX weekly ±10 | ~+100k | ~7 h | 2 |
| 1 stock, monthly near, ATM±3 | ~17k | ~1.2 h | — |
| ~200 F&O stocks, ATM±3, 5 y | ~3.5M | ~10 days of runtime | **~39 days** |

Recommendation: **indices first, then the stock names the strategies actually
trade** (the open15 and redbar_put universe) over the window that backtests
need, which is usually 2 years and not 5. All 200 stocks over 5 years is about a
month of daily runs and should only happen on demand.

## Phases

0. **Probe — DONE 2026-12-18 (see Phase-0 probe results).** Make one call
   (NIFTY, a past day, ATM CE) and save the raw response to
   `docs/research/data/`. Settle the four "verify" rows above: the span per
   call, whether `toDate` is inclusive, the timestamp format, the strike range,
   and whether `client-id` is needed. Also check whether untraded minutes are
   padded with zero-volume bars, as Kite's option bars are.
1. DB module + tests. `test/conftest.py` layer 1 must redirect
   `OPTIONS_HISTORY_DATABASE_PATH` to the temp dir, or pytest will write to the
   real file.
2. Client + underlying mapping + backfill CLI, with tests against a fake HTTP
   layer that uses the probed response shape.
3. **Validation:** for a current-month window, compare Dhan bars against the
   Kite 1m bars already fetched for live open15 and redbar contracts. Compare
   OHLC and volume per minute. Reprice R101 (Red Bar ITM puts) on real data as
   the first consumer.
4. Optional: a reader helper (`get_contract_bars(underlying, expiry, strike,
   type, interval, from, to)`) for backtests, and a `/historify`-style catalog
   page later.

Same-commit docs: `docs/SYSTEM_MAP.md` databases section, the CLAUDE.md database
list (6 → 7), and `docs/PARAMETER_LOG.md` for `OPTIONS_HISTORY_DATABASE_PATH`
and the rate/cap settings. One GitHub issue (`type:enhancement`, `area:data`)
with a `## Validation` section covering phase 3.

## Open questions for you
1. ~~Is the Data API subscription active?~~ **Yes, confirmed by the probe.**
2. ~~Token refresh~~ **Done in #804:** generated from client ID + PIN + TOTP (`POST https://auth.dhan.co/app/generateAccessToken`), saved once on `/accounts`.
3. **First scope:** NIFTY/BANKNIFTY/SENSEX at 1m, ±10 strikes, and which stocks over what window?
