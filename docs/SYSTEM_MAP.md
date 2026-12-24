# OpenAlgo System Map

Single-source overview of all processes, scheduled tasks, logs, databases, and
inter-component side effects in this deployment. Read at the start of any
session that involves diagnostics, mid-market changes, or unexpected behavior.

> **Golden rule for diagnostics:** when something looks wrong mid-market, read
> the scheduled-task session transcripts **first**, `errors.jsonl` **last**.
> The `fno-scan-cycle` task can run pytest, mutate code, and restart OpenAlgo
> silently — those side effects masquerade as engine faults in `errors.jsonl`.

## Processes

### 1. OpenAlgo Flask app (port 5000)
- **Entry:** `app.py` (`uv run app.py` dev; `gunicorn --worker-class eventlet -w 1 app:app` prod)
- **DBs written:** `db/openalgo.db`, `db/logs.db`, `db/sandbox.db`,
  `db/historify.duckdb`, `db/latency.db`, `db/health.db`
- **Logs:** `log/openalgo_YYYY-MM-DD.log` (text, if `LOG_TO_FILE=True`),
  `log/errors.jsonl` (structured ERROR+, always on — **capped at 1000 lines and
  truncated on every app startup**, so it is a rolling window, not a history),
  `log/error_digest_YYYY-MM-DD.json` (issue #511 — the durable per-day error
  digest written by `services/postmarket_log_digest`; templates bucketed by
  `(logger, normalized_message)` with counts + exemplars, merged max-wise on each
  run so a restart-truncation can no longer erase the day's earlier errors)
- **Boot sequence:** imports ~22 `init_db()` functions (`app.py:90-114`) → multi-DB
  table init → master-contract load → scanner-history warm-up thread
  (`app.py:842-851`, gated by `SCANNER_HISTORY_WARMUP_ENABLED`) → WS subscribe →
  "Ready" banner. Boot logs a WARNING if `git status --porcelain` is non-empty
  (`OPENALGO_BOOT_DIRTY_CHECK_ENABLED`, default true).
- **Side effects on restart:** clears in-memory positions/stops/EOD timer; broker
  WS often does not resume cleanly; triggers a ~3-second SQLite "database locked"
  burst (~180 errors) during the multi-DB init.
- **Manage via:** `uv run app.py`, or bridge `POST /restart-app`.
- **Dashboard shutdown control (issue #694):** the React `/dashboard` renders a
  System card (`blueprints/system_control.py`) — `GET /system/api/status`
  (read-only: PID/uptime/branch@commit/live-job counts) and
  `POST /system/api/shutdown` (session + CSRF; body must carry
  `confirm:"SHUTDOWN"`; refused 09:00–15:35 IST on trading days unless
  `override_market_hours:true`, with best-effort open-position hints in the
  refusal). Confirmed shutdown responds 200, Telegram-alerts
  (`system_shutdown` event), stands the WS-proxy supervisor and reachable
  APScheduler instances down, then `os._exit(0)` from the catalogued
  `system_shutdown_exit` thread. **Shutdown only — restart stays manual**
  (`uv run app.py`); the process cannot resurrect itself.

### 2. Bridge FastAPI (port 5001)
- **Entry:** `bridge/server.py` (`uv run python bridge/server.py`)
- **Endpoints + side effects:**

| Endpoint | Method | Side effect |
|---|---|---|
| `/fix-bug` | POST | Spawns Claude Code subprocess → prompt runs `uv run pytest test/ -v` (FULL SUITE — `server.py:427`) → **may mutate any file** |
| `/run-tests` | POST | Spawns Claude Code subprocess → also runs `uv run pytest {test_target} -v` (`server.py:449,456`) |
| `/restart-app` | POST | Kills PID on port 5000 via PowerShell `Stop-Process -Force` → respawns `uv run app.py` (`server.py:494-516`) |
| `/run` | POST | Arbitrary Claude Code prompt — may mutate files |
| `/review-signal`, `/reflect` | POST | LLM calls; review/journal helpers. **`/review-signal` is no longer called by the LLM veto** — as of #266 Phase 1 (#267) the veto invokes `claude -p` in-process via `services/llm_review_client.py` (dedicated real OS thread), retiring the bridge dependency for the veto path. The endpoint still exists but is unused by the veto; `/reflect` still backs `journal_reflection_service` |
| `/status`, `/read-errors`, `/engine-status` | GET | Read-only |

- **Busy lock:** all task endpoints 409 if `state.status == BUSY`. A wedged task
  (e.g. a hung restart on Windows) leaves the bridge permanently busy — see
  memory `bridge-restart-app-hangs-windows`.
- **Logs:** `log/bridge_stderr.log` — **UNRELIABLE** (may show a stale mtime even
  after recent calls; not every invocation reaches it).
- **Pollution risk:** `/fix-bug` + `/run-tests` pytest runs write to the SHARED
  `log/errors.jsonl` and hit localhost (polluting `db/logs.db` traffic) unless
  conftest isolation kicks in. Has caused 300-400 error storms that lock preflight
  45+ min.

### 3. Cowork scheduled tasks (host-side, NOT in OpenAlgo)
- **Configured in:** Cowork app via SKILL.md files at
  `C:\Users\Dheeraj\OneDrive\Documents\Claude\Scheduled\<name>\SKILL.md`
  (tracked snapshots under `docs/skills/`).
- **Inspect via:** `mcp__scheduled-tasks__list_scheduled_tasks` and
  `mcp__session_info__list_sessions` / `read_transcript`.
- **These run read-only on repo code** by policy — they append to
  `audit/proposed_fixes.jsonl` instead of editing source (see `audit/README.md`).
  The exception is `fno-scan-cycle` step 6, which **calls the bridge** (which is
  not bound by that policy).
- **Active tasks** (verify current state — list may drift):

| Task | Cron | Side effects |
|---|---|---|
| `fno-scan-cycle` | `*/15 9-16 * * 1-5` (every 15 min, market hrs) | Scans Chartink → POSTs engine webhook → **step 6 calls bridge `/fix-bug` → can run full pytest + restart OpenAlgo mid-market** |
| `scanner-vs-chartink-daily-comparison` | `45 15 * * 1-5` (15:45 IST) | **RETIRED 2026-06-12** — moved in-process to the `scanner_comparison_eod` APScheduler job (§ In-process jobs). Operator should disable the Cowork task. It silently failed in the sandbox anyway (no repo/folder access) |
| `daily-trading-pipeline` | `30 9 * * 1-5` | DISABLED (deprecated) |

### 3.5. GitHub Actions CI/CD Pipeline (self-hosted runner, port-independent)
- **Status:** ✅ ACTIVE (PR #9 merged 2026-06-20)
- **Workflow file:** `.github/workflows/ci-cd.yml`
- **Trigger:** Every PR targeting `dev` or `main`; also on direct push to those branches
- **Runner:** Self-hosted on Windows/WSL at `C:\actions-runner\`
  - Runner auto-updates on each job; restarts may occur mid-job
  - Runner pool visible via `gh run list` and `gh run view`
- **Two-stage pipeline:**

  | Stage | Job ID | Duration | Purpose |
  |-------|--------|----------|---------|
  | 1: CI | `ci-unit-tests` | ~4 min | Run 120+ unit/integration tests in parallel with pytest-xdist (`-n auto`). All tests must pass to proceed to stage 2 |
  | 2: CD | `cd-docker-e2e` | ~3 min (build 1m21s, boot 2m5s, tests 20s) | Build Docker image, boot container via docker-compose, run E2E tests against running app, teardown. Depends on CI |

- **Branch protection:** Both `ci-unit-tests` and `cd-docker-e2e` are **required checks** for merge to `dev`. Only these two are blocking; `quality`, `backend-lint`, `security-scan`, `silent-drops`, `pipeline` are informational only.
- **CI environment:** Test-only secrets provided at runtime:
  - `API_KEY_PEPPER`, `APP_KEY`, `FERNET_SALT` (not stored in repo, only in GitHub Secrets)
  - Conftest redirects all `DATABASE_URL` env vars to throwaway temp dir (full isolation)
  - 3 tests marked `@pytest.mark.xfail` due to self-hosted timing/isolation sensitivity
- **CD environment:** `.env` generated with random secrets (`uv run python -c "import secrets; print(secrets.token_hex(32))"`)
  - Docker Compose loads via `env_file: [.env]` (not volume mount — that fails on GitHub Actions)
  - Health check curls `http://127.0.0.1:5000/auth/check-setup` (30s interval, 40s start period, 3 retries)
- **DB isolation:** No live DB pollution — conftest tripwire aborts immediately if any test imports `db/openalgo.db`
- **Known issues:**
  - GitHub API check-status sync can be slow (5-10 min); required checks may show "expected" despite completing successfully. Workaround: wait or temporarily disable branch protection to merge.
  - Runner auto-update exits gracefully after current job; next dispatch uses new binary
  - `docker-compose up` on self-hosted occasionally takes 2+ min to boot; health retries allow 120s max boot time
- **Links:** PR #9 (merged), workflow runs at https://github.com/sonawanedhiraj/openalgo/actions

### 4. SectorFollowService (in-process, OpenAlgo eventlet worker)
- **Entry:** `services/sector_follow_service.py` — built + wired at boot by
  `init_sector_follow_service(app, scheduler)` (called from `app.py`). Lives inside
  the single OpenAlgo worker; it is **not** a separate process or a Cowork host task.
- **Mode flag:** env `SECTOR_FOLLOW_CAP5_VOL_MODE` = `scaffold` (default) | `sandbox`
  | `live`. **`scaffold` places NO orders** — it computes signals, logs, and writes
  the trade journal only. `sandbox` routes to `db/sandbox.db`; `live` places real
  broker orders. An unknown value force-falls-back to `scaffold`.
- **Registers 4 APScheduler jobs** on the shared scheduler (all `mon-fri`
  `Asia/Kolkata`, `replace_existing`):

  | Job id | Cron (IST) | What it does |
  |---|---|---|
  | `sector_follow_entry` | 15:20 | Evaluate 30-name universe, select ≤5 gate-passers (vol-ratio tiebreaker), place/paper BUYs (mode-aware; honors kill switch + manual pause) |
  | `sector_follow_exit` | 15:25 | Square off every position opened on a prior trading day (T+1 exit). Exits are **never** blocked by the kill switch |
  | `sector_follow_daily_reset` | 09:00 | Clear kill switch + daily P&L + intraday journals (manual pause persists) |
  | `sector_follow_eod_summary` | 15:30 | Best-effort Telegram EOD summary (silent if TG off) **+** writes a Day-N markdown report to `strategies/sector_follow_cap5_vol/eod_reports/YYYY-MM-DD.md` (independent sinks — one failing never blocks the other) |
  | `sector_follow_data_health` | 16:30 | **Market-data freshness check** (after the 16:05 index backfill should have landed). Validates the 8 sector indices + 30 universe stocks via `data_freshness_service.check_strategy_data_ready`; writes a `data_health_check` row. On stale data: Telegram-alerts the operator **and** auto-pauses tomorrow's *entries* by writing a self-expiring `strategy_runtime_override` row (mode-only B6: `override_type='pause'`, `expires_at=`tomorrow 15:30 IST, `set_by='sector_follow'`) — the engine job-entry gate honors it; mode untouched, exits/EOD still run. Gated by `DATA_FRESHNESS_VALIDATION_ENABLED` (default `true`) |

- **Pre-entry freshness gate:** `run_entry` aborts (places no orders, alerts) when
  the index OR stock feed is stale beyond `MAX_STALENESS_BUSINESS_DAYS` (default 1).
  `run_exit` only *warns* on stale index data — exits are never blocked. Both gated
  by `DATA_FRESHNESS_VALIDATION_ENABLED`.
- **Kill switch:** trips when day P&L < −`daily_loss_kill_pct`% of capital (default 3%);
  blocks new entries for the session, open positions still run to their T+1 exit.
- **DBs written:** `db/openalgo.db` → `sector_follow_trades` (trade journal, all
  modes), `strategies` (one seeded row, natural key `name='sector_follow_cap5_vol'`),
  `data_health_check` (one row per 16:30 freshness check), and
  `strategy_daily_intent` (tomorrow's auto-pause row on stale data).
- **File output:** `strategies/sector_follow_cap5_vol/eod_reports/YYYY-MM-DD.md` —
  one markdown file per trading day, written by the 15:30 IST `sector_follow_eod_summary`
  APScheduler job. Mirrors the Telegram EOD summary content (date/mode, signals,
  capital deployed, P&L, sector breakdown, per-position table, kill-switch state).
  Git-ignored (observational, not source); path hardcoded (no env var).
- **Logs:** standard `log/openalgo_YYYY-MM-DD.log` + `log/errors.jsonl` (no
  dedicated log file).
- **Control API:** see "Strategy control endpoints" below.
- **Status:** scaffold-only, `deployable: false` — see
  `strategies/sector_follow_cap5_vol/PLAN.md`. Its sector-index + universe-stock
  1m feeds are kept fresh by a boot-time + periodic state-convergence check
  (`services/sector_follow_backfill_scheduler.py`), not a cron — see the note
  under the APScheduler jobs table below.

### 5. FuturesFollowService (in-process, OpenAlgo eventlet worker)
- **Entry:** `services/futures_follow_service.py` — built + wired at boot by
  `init_futures_follow_service(app, scheduler)` (called from `app.py`). Lives inside
  the single OpenAlgo worker; **not** a separate process or a Cowork host task. A
  **leveraged broad-market-beta** sleeve built on the sector_follow signal set.
- **Mode flag:** env `FUTURES_FOLLOW_MODE` = `sandbox` (default) | `live` — **no
  scaffold / observe-only state.** **`sandbox` ACTIVELY trades** — it places real
  orders into `db/sandbox.db` (virtual ₹1Cr) from boot; `live` places real broker
  orders. An unknown value force-falls-back to `sandbox`. Operator can pause active
  trading via `/api/pause` (durable `strategy_runtime_override`) without changing
  mode; only a `strategy_mode` row can escalate sandbox→live.
- **Signal reuse:** does NOT reimplement gates — `production_signal_evaluator`
  calls the live `services/sector_follow_service` evaluator (config, sector map,
  DuckDB metrics, `passes_gates`, `select_entries`) so it fires on exactly the
  equity book's ≤5 daily signals.
- **Sizing:** 1 NIFTY **near-month** index future lot per signal (NIFTY futures are
  MONTHLY — the resolver `production_contract_resolver` picks the front-month from
  the master contract via `fno_search_symbols_db`; there is no weekly NIFTY future),
  greedy in vol-ratio order, HARD-CAPPED at **50% of capital as overnight SPAN
  margin** (`compute_lots_to_buy`); signals beyond the cap are skipped. Product
  **NRML**, exchange **NFO**, MARKET orders. **No stop loss.**
- **Registers 5 APScheduler jobs** on the shared scheduler (all `mon-fri`
  `Asia/Kolkata`, `replace_existing`):

  | Job id | Cron (IST) | What it does |
  |---|---|---|
  | `futures_follow_daily_reset` | 09:00 | Clear kill switch + daily P&L + intraday journals (manual pause persists) |
  | `futures_follow_eod_watchdog` | 15:28 | Post-primary-exit retry backstop (#334): flatten any prior-day position still open after the 15:25 exit (rejected order / missed job) before the 15:30 NFO close. Exits are never gated |
  | `futures_follow_entry` | 15:20 | Reuse the sector_follow evaluator, resolve the NIFTY near-month future, **place** 1 lot/signal BUY up to the 50% margin cap (sandbox/live; honors override gate + kill switch + freshness). First sandbox cycle 2026-06-15 |
  | `futures_follow_exit` | 15:25 | Square off every position opened on a prior trading day (T+1). Never blocked by the kill switch / override |
  | `futures_follow_eod_summary` | 15:30 | Best-effort Telegram EOD summary **+** writes a Day-N markdown report to `strategies/futures_follow_cap50/eod_reports/YYYY-MM-DD.md` (independent sinks) |

- **Pre-entry freshness gate:** `run_entry` aborts (no orders, alerts) when the
  sector_follow feed is stale beyond `MAX_STALENESS_BUSINESS_DAYS` (default 1).
  `run_exit` only *warns*. Gated by `DATA_FRESHNESS_VALIDATION_ENABLED`.
- **Kill switch:** trips when day P&L < −`daily_loss_kill_pct`% of capital (default
  3%); blocks new entries, open positions still run to T+1 exit.
- **DBs written:** `db/openalgo.db` → `futures_follow_trades` (trade journal,
  sandbox/live), `strategies` (one seeded row, natural key
  `name='futures_follow_cap50'`), `strategy_runtime_override` (pause/kill_switch
  holds); plus order rows in `db/sandbox.db` via the sandbox order path.
- **File output:** `strategies/futures_follow_cap50/eod_reports/YYYY-MM-DD.md`
  (git-ignored, observational; path hardcoded).
- **Control API:** see "Strategy control endpoints" below
  (`/futures_follow_cap50/api/*`).
- **Status:** **ACTIVE in sandbox**, `deployable: true` (default
  `FUTURES_FOLLOW_MODE=sandbox`; first sandbox cycle 2026-06-15 15:20 IST).
  **Caveat:** leveraged beta, NOT alpha — the signal does not predict NIFTY
  (hit-rate 53.4%, corr 0.295); it will struggle in a sustained flat/bear NIFTY
  regime. Backtest (NIFTY-only CAP50): CAGR 14.44%, Sharpe 1.27, MaxDD −8.0% on ₹10L.
  See `strategies/futures_follow_cap50/PLAN.md`.

### 5b. CasStraddleService (in-process, OpenAlgo eventlet worker, issue #740)
- **Entry:** `services/cas_straddle_service.py` — built + wired at boot by
  `init_cas_straddle_service(app)` (called from `app.py`, **unconditional — no env
  flag**). Expiry-day ATM straddle across the closing auction: NIFTY (NSE_INDEX
  spot, NFO options, Tuesdays) and SENSEX (BSE_INDEX spot, BFO options,
  Thursdays); the expiry day comes from the master contract
  (`expiry_service.get_expiry_dates`), never from `weekday()`.
- **Mode:** exactly like open15 — `sandbox` or `live`, decided per order by
  `resolve_order_mode('cas_320_expiry_straddle')` (the `/strategies` toggle →
  `strategy_mode` row; default-deny sandbox; the navbar Analyze toggle forces
  sandbox). No observe/scaffold state.
- **Controls:** the `/strategies` toggle, the Settings card
  (`cas_straddle_config`: per-underlying trade toggles, lots, premium cap, target
  multiple, hard exit time, poll interval — see `docs/PARAMETER_LOG.md`), and
  `pause`/`resume` (`strategy_runtime_override`).
- **Jobs** (shared scheduler, `mon-fri` `Asia/Kolkata`, `replace_existing`):

  | Job id | Cron (IST) | What it does |
  |---|---|---|
  | `cas_straddle_daily_reset` | 09:00 | Clear the per-day state (legs, ladder, samples) |
  | `cas_straddle_arm` | 15:12 | Trading day + expiry day per underlying, config snapshot, ATM ±2 ladder from the spot, monitor thread start, hard-exit job re-schedule; idle on a non-expiry day |
  | `cas_straddle_entry` | 15:20:00 | BUY ATM CE + PE (`NRML`, `lots × lotsize`; sandbox MARKET, live marketable LIMIT at ask + 5 ticks) per underlying toggled on; premium above `max_premium_inr` is refused, never trimmed; every leg verified through the order book (an ACK is not a fill) — a rejected leg is `fill='paper'` |
  | `cas_straddle_hard_exit` | `hard_exit_time` (default 15:28:00) | SELL any leg with a bid; a leg with no bid is left to cash-settle (`expired_worthless`) |
  | `cas_straddle_fallback_flatten` | 15:38 | PROTECTED: SELL whatever the position book (`mode_key`-resolved, #497) still affirmatively holds; an unreadable book still sends for a confirmed fill, never for an unverified one |
  | `cas_straddle_eod_summary` | 15:45 | Session digest per underlying + settlement counterfactual per leg + Telegram |

- **Thread:** `cas-straddle-monitor` (daemon, 15:14–15:41 IST on an expiry day,
  cadence = `poll_interval_s`) — ONE `get_multiquotes` call per cycle for spot +
  the ATM ±2 ladder of both underlyings (whether or not they trade), journals
  every poll, fixes the ATM from the 15:15:00 spot print, tracks the indicative
  index path, and evaluates the combined-bid target on the same batch. Calls
  `thread_registry.done()` when the window closes.
- **DBs written:** `db/openalgo.db` → `cas_straddle_config`, `cas_straddle_trades`
  (one row per option LEG), `cas_straddle_polls` (~800 polls × 11 symbols per
  underlying-day), `cas_straddle_sessions` (one digest per date+underlying);
  `strategy_runtime_override` (pause); plus order rows in `db/sandbox.db` when
  sandbox.
- **Control API:** `/cas_320_expiry_straddle/api/*` (see "Strategy control
  endpoints" below). **UI:** `/strategies/cas_320_expiry_straddle` Settings /
  Today / Expiry sessions cards.
- **Status:** ACTIVE in sandbox from the first expiry day after merge
  (2026-09-22 NIFTY / 2026-09-24 SENSEX). A measurement deployment — no
  historical weekly index-option data exists; the polls/sessions tables are the
  R69 backtest input. Pre-registered kill: a SEBI/NSE change hiding the
  indicative index or moving expiry settlement to a VWAP. See
  `strategies/cas_320_expiry_straddle/PLAN.md`.

### 5c. CasAuctionReversalService (in-process, OpenAlgo eventlet worker, issue #752)
- **Entry:** `services/cas_auction_reversal_service.py` — built + wired at boot by
  `init_cas_auction_reversal_service(app)` (called from `app.py`).
  - **Unconditional:** no env flag. Sandbox is the default via
    `resolve_order_mode`, and the `/strategies` toggle is the only way live
    (`deployable: false` for now).
- **What it does:** buys, CNC, the F&O stocks whose closing-auction indicative
  close sits >= `CAS_AR_THRESHOLD_PCT` below the last continuous print, and
  sells them T+1 at 09:16.
- **Jobs (shared Historify scheduler, mon-fri):**

  | Job | Time (IST) | Action |
  |---|---|---|
  | `cas_ar_daily_reset` | 09:00 | Clear the day state |
  | `cas_ar_exit` | 09:16 | PROTECTED: CNC SELL MARKET for every earlier-day entry. Quantity from the strategy's own holdings + positions (`mode_key`, `max` not sum). A CNC sell cannot short, so an unreadable or flat book still sends the journalled qty. Fill verified |
  | `cas_ar_exit_retry` | 09:20 | PROTECTED: same pass for anything still open (idempotent) |
  | `cas_ar_arm` | 15:14:30 | Universe (`tradeable_universe()` ∩ `NSE`) + start the `cas-auction-reversal-monitor` thread |
  | `cas_ar_decide` | 15:23:30 | Candidates by `indicative_close_price` vs the frozen 15:15 print; top `CAS_AR_MAX_POSITIONS`; no entries when fewer than `CAS_AR_MIN_CANDIDATES` (10) names cross (breadth gate, #777). LIVE: CNC LIMIT at IEP × 1.002 into the auction. SANDBOX: queued |
  | `cas_ar_fill` | 15:32 | SANDBOX: CNC LIMIT at the post-auction LTP (= the auction close). Both modes: entry fill verification (#626); refused → `fill='paper'` |
  | `cas_ar_eod_summary` | 15:45 | Final auction close per candidate (the IEP-vs-close measurement) + Telegram |

- **Threads:**
  - `cas-auction-reversal-monitor` (loop, 15:14:30–15:33, one batched quote per
    `CAS_AR_POLL_INTERVAL_S`; marks itself `done`);
  - `cas-auction-reversal-boot` (one-shot): arms if booted inside
    15:14:30–15:23:30, or runs the T+1 exit if booted 09:16–15:10.
- **DBs written:** `db/openalgo.db` → `cas_ar_trades`, `cas_ar_polls`,
  `cas_ar_candidates`; `strategy_runtime_override` (pause); plus order rows in
  `db/sandbox.db` when sandbox.
- **Additive platform changes:**
  - the Zerodha quote mapper passes `indicative_close_price` /
    `total_imbalance_qty`;
  - `holdings_service.get_holdings(mode_key=)` resolves the book with
    `resolve_order_mode`.
- **Status:** sandbox from 2026-10-05. Pre-registered gate:
  `strategies/cas_auction_reversal/PLAN.md`.

### 5d. RedbarPutService (in-process, OpenAlgo eventlet worker)
- **Entry:** `services/redbar_put_service.py` — built + wired at boot by
  `init_redbar_put_service(app)` (called from `app.py`).
  - **Unconditional:** no env flag. Sandbox is the default via
    `resolve_order_mode`; the `/strategies` toggle is the only way live.
- **What it does:** Red Bar setup 1 on F&O stocks. On a red opening day it buys
  1 lot of the ITM put of a stock whose first 5m candle fell ≥ 0.9% and that
  then closes a 5m bar below the candle's POB level. Exits are judged on the
  stock: stop at the first-candle high, 2R target, breakeven after 1R, flat
  15:14.
- **Jobs (shared Historify scheduler, mon-fri):**

  | Job | Time (IST) | Action |
  |---|---|---|
  | `redbar_daily_reset` | 09:00 | Clear the day state; settle sandbox exits missed on an earlier day (#806) and store recent P&L curves |
  | `redbar_arm` | 09:20:20 | First 5m candles (scanner aggregator, history API below 50% coverage); red-share / NIFTY-oversold / monthly-stop day verdict → `redbar_days`; rehydrates today's held puts after a restart |
  | `redbar_scan` | every 5 min at :20s, 09:25–14:30 | Qualifier closes below the POB level → BUY the ITM put (MIS MARKET, earliest `REDBAR_MAX_TRADES`); skipped signals journalled with the reason; entry verified through the order book (#626), refused → `fill='paper'` |
  | `redbar_flatten` | 15:14 | PROTECTED: SELL every put still held (book-flat → no SELL, #497) |
  | `redbar_flatten_retry` | 15:16 | PROTECTED: same pass for anything still held |
  | `redbar_eod_summary` | 15:35 | Reconcile pending fills; settle sandbox exits a sleeping PC missed (`services/redbar_curve.py`, from broker 1m bars; live rows alert only, #806); day digest (net, quote-vs-fill slippage, stock-short shadow) + Telegram |

- **Threads:**
  - `redbar-put-monitor` (loop while a put is held, one batched quote per
    `REDBAR_POLL_INTERVAL_S` for each put + its stock; marks itself `done`);
  - `redbar-put-boot` (one-shot): arms/rehydrates if booted 09:20:20–15:14,
    flattens if booted 15:14–15:25.
- **DBs written:** `db/openalgo.db` → `redbar_config`, `redbar_days`, `redbar_curves`,
  `redbar_trades`; `strategy_runtime_override` (pause); plus order rows in
  `db/sandbox.db` when sandbox.
- **Status:** sandbox measurement deployment. Pre-registered gate:
  `strategies/redbar_put/PLAN.md`.

### 5e. ResultsGapService (in-process, OpenAlgo eventlet worker)
- **Entry:** `services/results_gap_service.py`, built at boot by
  `init_results_gap_service()` (called from `app.py`). No env flag. Sandbox by
  default through `resolve_order_mode`; the `/strategies` toggle is the only way live.
- **What it does:** trades F&O stocks that gap after quarterly results (issue
  #841), for up to three sessions, in cash (buys only), futures or options as set
  on the page.
- **Jobs (shared Historify scheduler, mon-fri):**

  | Job | Time (IST) | Action |
  |---|---|---|
  | `results_gap_arm` | 09:20 | Read NSE results filings and the price before each |
  | `results_gap_tick` | every minute 09:16–15:29 | PROTECTED: rule A entries 09:30, rule B 10:30, stop, day-1 cut 15:11, day-3 exit 15:14; retries a failed arm until 10:35 |
  | `results_gap_eod_summary` | 15:45 | Settle pending fills, store and send the day summary |

- **Threads:** none. All state is in the database, so a restart loses nothing.
- **Outside calls:** `www.nseindia.com` corporate announcements, once a day.
- **DBs written:** `db/openalgo.db` → `results_gap_filings`, `results_gap_trades`,
  `results_gap_days`, `results_gap_config`; `strategy_runtime_override` (pause);
  plus order rows in `db/sandbox.db` when sandbox.

### 6. Tick-liveness watchdog + WS-proxy supervisor (in-process daemon threads, issue #376)

Two resilience daemons wired at boot in `app.py`'s background init thread,
after `init_ws_recovery_service`. Both are the durable fix for the 2026-07-07
libzmq WSAENOBUFS (10055) incident: the WS/ZMQ side hard-aborted at 13:42 IST
while Flask kept serving port 5000, producing **42 minutes of silent tick
outage** that every existing guard missed (the completeness metric only fires
on a window roll, which needs a bar close, which needs ticks — a total outage
never rolls it).

- **WS-proxy supervisor** (`services/ws_proxy_supervisor.py`,
  `WSProxySupervisor`): a daemon thread polls the WS-proxy handle every **30s**
  via `websocket_proxy.app_integration.get_websocket_runtime_status()`
  (subprocess under gunicorn+eventlet / real OS thread under the dev server /
  `none` in Docker-standalone where the proxy runs externally). On an
  **unexpected exit** it `logger.error`s, alerts Telegram (`ws_proxy_died`
  event), waits `60s` backoff, then respawns the child via
  `restart_websocket_server()` — capped at `WS_PROXY_MAX_RESTARTS_PER_DAY`
  (default 3) per IST day. Beyond the cap it fires one CRITICAL alert and stops
  (operator territory). Auto-restart runs at any hour; Telegram alerts are
  suppressed outside 08:45-16:00 IST on trading days (no off-hours spam). Never
  touches the main Flask process. No-op in Docker/standalone.
- **Tick-liveness watchdog** (`services/tick_liveness_watchdog.py`,
  `TickLivenessWatchdog`): a daemon thread polls — on its **own clock**,
  independent of the tick stream — the wall-time of the last LIVE scanner bar
  close (`scanner_service.get_last_live_bar_close_wall`, stamped in
  `_on_bar_close` for non-replay bars only). On trading days between **09:25 and
  15:30 IST** (holiday-aware via `data_freshness_service.is_trading_day`),
  silence beyond `SCANNER_LIVENESS_MAX_SILENT_MIN` (default 10) minutes →
  `logger.error` + Telegram CRIT (`tick_liveness` event), re-alerted at most
  every `SCANNER_LIVENESS_REALERT_MIN` (default 30) min, with one INFO
  "recovered after X min" line + notice when bars resume. An **auto-heal ladder**
  (`TICK_LIVENESS_AUTOHEAL_ENABLED`, default true) then escalates one step per
  ~2 min while dark: (1) re-subscribe nudge (`scanner_pre_subscriber.ensure(...,
  reset=True)`), (2) broker-adapter reconnect (FEED cache-invalidate — the same
  ZMQ event the ~3AM re-login rides), (3) WS-proxy restart via
  `ws_proxy_supervisor.request_supervised_restart` (shares the supervisor's
  daily cap), (4) terminal CRITICAL ("manual OpenAlgo restart required");
  cooldown-throttled per `SCANNER_LIVENESS_LADDER_COOLDOWN_MIN` (default 30).
  The same thread emits an **hourly resource-trend INFO line** (process
  handle/TCP/thread counts via psutil, ctypes `GetProcessHandleCount` fallback;
  the 10055 lead). No-op when `SCANNER_ENABLED` != true (no bars to watch).
- **Master flags:** `TICK_LIVENESS_WATCHDOG_ENABLED` (default true),
  `TICK_LIVENESS_AUTOHEAL_ENABLED` (default true). Tests:
  `test/test_tick_liveness_watchdog.py`, `test/test_ws_proxy_supervisor.py`,
  `test/test_scanner_live_bar_heartbeat.py`.

### 7. Machine-wide system health (inside `HealthCollector`, issue #744)

Durable fix for the **2026-09-24 09:40:09 IST** libzmq WSAENOBUFS (10055) abort,
which this time took the **whole process** down (Flask, ZMQ :5555 and WS :8765
share one PID), so no in-process watchdog could alert. The existing Health
Monitor had recorded free system RAM falling 533 → 237 MB in the ten minutes
before it; nobody saw it. Socket buffers come from the Windows **non-paged pool**
(machine-wide, must stay in physical RAM — the page file does not help), so the
signals are machine-wide, not OpenAlgo's own process numbers.

- **Where it runs:** no new thread. The existing 10 s `HealthCollector`
  (`utils/health_monitor.py`) calls `utils/system_health.py` each tick:
  `read_system()` (Windows `GetPerformanceInfo`, no admin: free RAM, non-paged
  pool, commit/limit, system handles; plus system-wide and OpenAlgo TCP via
  psutil) and, once a minute, `collect_processes()` + `classify_apps()`.
- **Rules** (`SystemHealthMonitor`): free RAM (<400 WARN / <250 CRIT), non-paged
  pool (>1 GB or >+100 MB/h WARN / >1.5 GB CRIT), system TCP (>2000 WARN). A
  level must hold `SYSTEM_HEALTH_SUSTAIN_SAMPLES` (3 = 30 s). One Telegram per
  (rule, level) per IST day via `notify("system_health")`, WARN→CRIT escalation,
  a RECOVERED message after an alert; `health_alerts` rows are always written.
  **Telegram threshold alerts ship OFF** (`SYSTEM_HEALTH_ALERTS_ENABLED=false`)
  for 3–5 calibration days.
- **Free-up-memory advice:** processes grouped by app, ranked by **working set**
  (the RAM closing frees — committed memory overstates it: the Claude Cowork VM
  `vmmem` holds ~3 GB committed but ~200 MB resident). Never lists OpenAlgo, its
  children or ancestors (the terminal running it), Windows core or Defender.
  **Recommend only — nothing ever terminates a process.**
- **Unclean-exit detection** (`RunStateTracker`): `db/health_run_state.json` is
  marked `running` at boot (BEFORE the collector writes, so the newest samples
  still belong to the previous run) and `clean` by `atexit`. `abort()` skips
  `atexit`, so `running` at the next boot = the previous run died → report in
  `db/health_unclean_exit.json` (last sample, lowest free RAM in its final 5 min,
  top memory users) and, ~90 s after boot on the collector thread, the Windows
  Application-log Event 1000 for the old pid (`wevtutil`, e.g. `0x40000015` =
  abort) + a Telegram (gated only by `NOTIFY_SYSTEM_HEALTH`). A Ctrl+C / SIGINT
  shutdown is clean (atexit runs) and is not reported.
- **UI:** navbar dot (`SystemHealthDot`, every page → `/health`) polling
  `GET /health/api/system` every 30 s with a plain `fetch` (the shared webClient
  redirects on 401). The route is gated `"user" in session` + plain 401 — never
  `check_session_validity`, whose failure path revokes broker tokens. `/health`
  gains the unclean-exit banner (dismiss:
  `POST /health/api/system/unclean_exit/dismiss`), the **System** card with a 6 h
  free-RAM / non-paged chart, and **Free up memory**.
- **Storage:** new `health_metrics` columns (see Databases), added to existing
  installs by `ensure_health_metric_columns()` (create_all never alters a table).

## Live inventory — `/admin/schedulers` (issue #539)

**Start here, not with this document.** The tables below are hand-written prose
and drift; the page is generated from the running process. It merges a
declarative catalog with live introspection, so it shows what this file cannot:
which jobs are actually registered *right now*, when each next fires, how the
last fire went (from `job_run`), and whether each long-lived thread is alive
**and beating**.

- **Jobs:** `services/scheduler_registry.py`. Catalogs every job across the
  **seven** APScheduler instances (see the table below), then merges with live
  `get_jobs()` + `job_run`. Three states: `registered`, `not_registered` (in the
  catalog but absent from its scheduler — usually an env flag skipped
  registration; **introspection alone can never surface this row**), and
  `unregistered` (live but uncatalogued — where user-defined historify / python
  / flow / chartink schedules land).
- **Threads:** `services/thread_registry.py`. Catalogs ~32 long-lived threads by
  class (`loop` / `transport` / `poller` / `boot`) and adds an in-memory
  heartbeat, because `is_alive()` stays `True` for a thread wedged on a socket
  read. States: `running`, `stale`, `dead`, `not_started`, `completed` — the
  last also for a window-scoped loop that declares its normal exit via
  `done()` (issue #709); a loop gone without that mark is `dead` and alerts.
- **Read-only.** Neither module calls `add_job` / `pause_job` / `remove_job`, and
  scheduler resolution reads `sys.modules` rather than importing (importing
  `blueprints.python_strategy` runs a strategy cleanup). Controls — a durable
  `scheduler_job_control` table, fire-time guards, tiered toggles — are Phase 2.
- **Tiers** are recorded but not yet enforced: `protected` (exits, EOD flattens,
  square-offs, daily resets — never disableable, each carries a `safety_note`
  explaining why), `guarded`, `free`.
- **API:** `GET /admin/api/schedulers` (session auth). Each half degrades
  independently into `sources_failed`.
- **Alerting:** a thread that beat at least once and then went silent past
  `THREAD_HEARTBEAT_STALE_MULTIPLIER` x its cadence — or vanished — raises a
  dedup'd alert from the thread-watchdog loop. A thread that never beat is
  `not_started` and never alerts. This closes the gap that
  `thread_watchdog_service` structurally cannot cover: it counts threads and
  detects a *leak*, but has no expected-set and so cannot detect a **dead** one.
- **Adding a job or a long-lived thread? Add it to the matching catalog.**
  `test/test_scheduler_registry.py` parses every `add_job(..., id="X")` in
  `services/`, `blueprints/` and `sandbox/` and fails when one is uncatalogued;
  `test/test_thread_registry.py` does the same for `Thread(name="X")`.

## Daemon threads (OpenAlgo worker)

Not everything scheduled is an APScheduler job. Live state is on the page above;
this is the map. Full per-thread detail lives in `thread_registry.CATALOG`.

| Class | Members | Notes |
|---|---|---|
| **Recurring loops** | `ScannerBackfillPeriodic` (30 min, 15:30-17:00), `ScannerStragglerRecheck` (15 min, 09:20-15:30), `SectorFollowBackfillPeriodic` (30 min, 15:30-17:00), `OptionLiquidityConvergence` (20 min, after 15:55 on trading days — re-runs the option-liquidity sweep if today has no score rows, issue #589), `BrokerAutoLoginWatcher` (5 min, 06:15-23:30 IST — headless re-login on a confirmed dead broker session, primary + children; issue #654, `BROKER_AUTO_LOGIN_ENABLED` default OFF; never initiates a login before `AUTO_LOGIN_EARLIEST_TIME` 07:30 IST because Kite flushes tokens 06:45–07:30, and confirms a pre-flush token's death on the first dead probe — issue #719), `TickLivenessWatchdog` (30 s), `WSProxySupervisor` (30 s), `ScannerWsWatchdog` (60 s), `ThreadWatchdog` (30 s), `HealthCollector` (10 s), `MarketDataHealthCheck` (5 s), `MarketDataCleanup` (300 s), `FlowPriceMonitor` (5 s), `cas-straddle-monitor` (2–60 s UI-set, 15:12–15:41 IST on expiry days only — issue #740) | Cron jobs in all but name. Each stamps `thread_registry.beat()` at the top of its tick — that heartbeat, not `is_alive()`, is what proves the loop is working. |
| **Feed / transport** | `ZerodhaWS`, `ZerodhaWSSubscriptions`, `ZerodhaWSHealthCheck`, `WebSocketProxyServer`, `WebSocketClientLoop`, `ScannerZMQSubscriber`, `open15-zmq` (windowed 09:14:50 → exit+5 s), `SimplifiedTickLogWriter` | All `protected`. Everything downstream depends on them. |
| **Bot pollers** | `TelegramBotThread`, `TelegramInboundThread`, `WhatsAppBotThread` | One poller per token — the inbound poller refuses to start while the UI bot owns it (issue #238). `telegram_bot_service_v2.py` / `_fixed.py` are **not imported anywhere**; their pollers never start. |
| **Boot one-shots** | `ScannerBackfillBoot`, `SectorFollowBackfillBoot`, `ScannerAggregatorSeed`, `ScannerPreSubscribe`, `RegimeSectorPreSubscribe`, `ScannerHistoryWarmup`, `AbandonedExitRecovery`, `futures_follow_rehydrate`, `IntradayPullbackBootResume`, `WhatsAppAutoStart`, `BrokerAutoLoginBoot` (issue #654 — auto-login once if the broker session is dead at boot, then start `BrokerAutoLoginWatcher`; `BROKER_AUTO_LOGIN_ENABLED`; a boot before `AUTO_LOGIN_EARLIEST_TIME` only logs a deferral and leaves the login to the watcher's first tick past 07:30, issue #719) | Run once and exit; `completed` is the healthy state, not `dead`. |
| **Excluded** | Per-item ephemeral workers (chartink/strategy order processors, flow workflow runs, `execute_schedule`, `connect-cb-*`, open15 opt-shadow catch-up) | Thousands per session; they belong in logs, not an inventory. |

## In-process APScheduler jobs (OpenAlgo worker)

Most of these run **inside** the single eventlet worker on the shared
APScheduler instance (`services/historify_scheduler_service.py`), but that is
**not the only scheduler** — there are seven:

| Scheduler | Owner | Holds |
|---|---|---|
| shared "historify" | `services/historify_scheduler_service.py` | every strategy + report job |
| EOD watchdog | `services/eod_watchdog_service.py` | `eod_watchdog_<strategy>` (15:14) |
| sandbox square-off | `sandbox/squareoff_thread.py` | `squareoff_*`, `t1_settlement`, `auto_reset`, `daily_pnl_*` |
| Flow | `services/flow_scheduler_service.py` | user Flow triggers |
| Python strategies | `blueprints/python_strategy.py` | user strategies + `daily_trading_day_check`, `market_hours_enforcer`, `reap_dead_strategies` |
| Chartink | `blueprints/chartink.py` | webhook strategy schedules |
| Strategy | `blueprints/strategy.py` | webhook strategy schedules |

They are NOT Cowork host tasks (§3 above) — they live and die with the OpenAlgo
process and need no external scheduler.

| Job id | Cron (IST) | What it does | Gating / writes |
|---|---|---|---|
| `cas_straddle_daily_reset` / `cas_straddle_arm` / `cas_straddle_entry` / `cas_straddle_hard_exit` / `cas_straddle_fallback_flatten` / `cas_straddle_eod_summary` | `0 9`, `12 15`, `0 20 15`, `hard_exit_time` (UI), `38 15`, `45 15` `* * 1-5` | **cas_320_expiry_straddle** (issue #740) — expiry-day ATM straddle on NIFTY/SENSEX; see Processes §5b for the per-job detail | **No env gating** (unconditional at boot). Live vs sandbox = the `/strategies` toggle. Writes `cas_straddle_*` tables + `strategy_runtime_override` |
| `cas_ar_daily_reset` / `cas_ar_exit` / `cas_ar_exit_retry` / `cas_ar_arm` / `cas_ar_decide` / `cas_ar_fill` / `cas_ar_eod_summary` | `0 9`, `16 9`, `20 9`, `14:30 15`, `23:30 15`, `32 15`, `45 15` `* * 1-5` | **cas_auction_reversal** (issue #752) — CNC buy of the names the closing auction pushes down, T+1 09:16 sell; see Processes §5c | **No env gating** (unconditional at boot). Live vs sandbox = the `/strategies` toggle (`deployable: false`). Writes `cas_ar_*` tables + `strategy_runtime_override` |
| `redbar_daily_reset` / `redbar_arm` / `redbar_scan` / `redbar_flatten` / `redbar_flatten_retry` / `redbar_eod_summary` | `0 9`, `20:20 9`, `*/5 9-14` (at :20s, 09:25–14:30 in-service), `14 15`, `16 15`, `35 15` `* * 1-5` | **redbar_put** — Red Bar S1 via ITM puts; see Processes §5d | **No env gating** (unconditional at boot). Live vs sandbox = the `/strategies` toggle. Writes `redbar_*` tables + `strategy_runtime_override` |
| `results_gap_arm` / `results_gap_tick` / `results_gap_eod_summary` | `20 9`, `* 9-15` (09:16–15:29 in-service), `45 15` `* * 1-5` | **results_gap** — trade the gap after quarterly results; see Processes §5e | **No env gating**. Live vs sandbox = the `/strategies` toggle. Writes `results_gap_*` tables + `strategy_runtime_override` |
| `scanner_comparison_eod` | `45 15 * * 1-5` (15:45 IST) | **In-house-scanner-vs-Chartink EOD comparison** — the in-process replacement for the retired Cowork `scanner-vs-chartink-daily-comparison` task (§3). For today: unions the Chartink BUY/SELL webhook lists (`scan_cycle`, `cycle_kind='chartink'`) and the in-house scanner hits (`scan_results`, `source='inhouse'`, grouped by `scan_definition.screener_type`), computes per-side counts/intersection/Jaccard/recall + a tuning verdict, writes one `scanner_comparison` row per side (idempotent delete-then-insert per `(date, side)`), and Telegrams the summary via `notify()`. Read-only on every DB except its own table. | Per-fire gate env `SCANNER_COMPARISON_EOD_ENABLED` (default `true`); fire time env `SCANNER_COMPARISON_EOD_TIME` (default `15:45`); Telegram toggle `NOTIFY_SCANNER_COMPARISON` (default `true`). Body: `services/scanner_comparison_eod_service._eod_comparison_job` (registered by `init_scanner_comparison_eod_service`). |
| `option_liquidity_eod` | `45 15 * * 1-5` (15:45 IST) | **open15 option-liquidity sweep (issue #583, Phase 1 — MEASURES ONLY, nothing reads it yet).** For each `SCANNER_SYMBOLS` name resolving to `NSE`: one batched `get_multiquotes` pass for the equity spot, then a second batched pass over the **front-month nearest-6-strikes-per-side** option band (~2,500 contracts, ~5 calls, ~6 s). Derives per `(symbol, side)`: `atm_premium_turnover` (Σ `volume × ltp` — **no lot multiply**, the broker quote's volume is already in UNITS, unlike the NSE bhavcopy's LOTS), `atm_zero_vol_strikes` (≥ half the band forces the score to exactly 0.0), median `atm_spread_pct` of the MID, plus lots/OI diagnostics. Ranks by mid-rank percentile **within side, within the day's universe** (mid-rank so an exact 0.0 stays reserved for the dead-band floor), then stores the **20-day median** — NULL below `OPTION_LIQUIDITY_MIN_DAYS` sessions, which means *"cannot rank"*, never *"illiquid"*. **15:45 because the sweep needs a live broker session**; no session ⇒ **no row written** (the median tolerates a gap; a half-swept day would corrupt a percentile that is a rank within that day's universe). Also logs the `SCANNER_SYMBOLS`-vs-`SymToken` churn diff both ways and **never edits `SCANNER_SYMBOLS`** (the scanner, sector_follow and the aggregator all read it). Read-only on every DB except its own table. | Per-fire gate env `OPTION_LIQUIDITY_ENABLED` (default `true`); fire time `OPTION_LIQUIDITY_EOD_TIME` (default `15:45`); `OPTION_LIQUIDITY_BAND_PER_SIDE` (6), `OPTION_LIQUIDITY_MEDIAN_DAYS` (20), `OPTION_LIQUIDITY_MIN_DAYS` (10). Writes `option_liquidity_daily`. Body: `services/option_liquidity_service._eod_job` (registered by `init_option_liquidity_service`). **Issue #589 hardening:** (1) consumer staleness (`get_latest_scores(max_age_days)`) counts **trading sessions** via `data_freshness_service.is_trading_day`, not calendar days — weekends/NSE holidays never burn the budget (pre-#589 the gate went dark every long weekend, e.g. Tue after a Mon holiday); (2) the `OptionLiquidityConvergence` daemon loop (20 min, `OPTION_LIQUIDITY_CONVERGENCE_ENABLED` default `true`) re-runs the sweep after 15:55 IST on a trading day whose rows are missing — the quote sweep stays valid until the next session opens, so an evening boot after an outage recovers the day. A fully-missed day (down 15:45→next open) stays a hole; the session-based staleness absorbs it. |
| `postmarket_review` | `15 17 * * 1-5` (17:15 IST) | **Daily post-market review (issue #511, Phase 1).** Builds the day digest — per-job fire summary from `job_run`, per-strategy journal counts (`trade_journal` split by strategy/direction incl. open-at-EOD and #350-style unpriced exits, plus `futures_follow_trades` / `sector_follow_trades` / `open15_trades` / `intraday_pullback_trades`), `signal_decision` taken-vs-vetoed, scanner hits + `scan_cycle` post outcomes, futures **carry walk** (FIFO over BUY/SELL legs → `open_lots_carried`, `oldest_open_entry_date`, `carry_age_days`), latest `data_health_check` per universe, `scanner_comparison`, `account_orders` mirror outcomes, `sandbox_orders` cross-check, and the compacted log view — then writes one `postmarket_review` row and Telegrams the summary. Each section is independently wrapped: a dead source degrades to `null` and is named in `sources_failed` rather than killing the run. Also prunes `job_run` beyond `JOB_RUN_RETENTION_DAYS`. **17:15 because the scanner backfill convergence loop runs until 17:00** — reviewing earlier reads half-written data. Non-trading days return early and persist nothing. Read-only on every DB except its own table. **Phase 2 (#532)** adds deterministic **expectation contracts** (`services/strategy_expectations.py`): declarative per-strategy pass/fail predicates evaluated over the digest, whose violations lead the Telegram summary and persist to `postmarket_review.violations_json` / `n_violations` / `contracts_json` (columns migrated in by `_ensure_columns`). Contracts read the digest ONLY (so any past day replays), a missing digest section resolves to **`unknown`, never `fail`** (a collection gap is not a strategy fault), and each violation carries a **fingerprint** over `strategy|contract_id|shape` — deliberately excluding observed values so one recurring problem dedupes to one Phase-4 issue instead of one per day. **Phase 3 (#534)** adds the `claude -p` triage pass (`services/postmarket_triage.py`) over those violations via the same in-process seam the Stage-1 veto uses (`llm_review_client.invoke_claude_review`, real unpatched OS thread under eventlet): it returns a day assessment, per-violation likely-cause / recurrence / recommended action and draft issue text, persisted to `triage_json` / `llm_status` / `llm_latency_ms`. **The model cannot create findings** — every triage entry must carry a `fingerprint` present in the input, and unrecognised ones are dropped and logged, so injected log text cannot manufacture a violation. Log-derived content rides in a delimited `<untrusted_log_data>` block and the model's output is used only as text and ranking, never as a command or filing decision. Failure is LOUD (`llm_status ∈ ok|skipped_clean_day|skipped_disabled|not_logged_in|cli_missing|unreachable|timeout|parse_failed|error`) and stated in the Telegram summary — a silent skip is the failure this feature exists to catch. GitHub issue filing (Phases 4/5) lands later. | Per-fire gate env `POSTMARKET_REVIEW_ENABLED` (default `true`); fire time env `POSTMARKET_REVIEW_TIME` (default `17:15`); Telegram toggle `NOTIFY_POSTMARKET_REVIEW` (default `true`). Body: `services/postmarket_review_service._postmarket_review_job` (registered by `init_postmarket_review_service`). Digest: `services/postmarket_day_digest.build_day_digest`; log compaction: `services/postmarket_log_digest.build_log_digest`. Contract gates: `POSTMARKET_CONTRACTS_ENABLED` (default `true`), `POSTMARKET_CONTRACTS_DISABLED` (comma-separated `contract_id` or `strategy:contract_id`). Triage gates: `POSTMARKET_TRIAGE_ENABLED` (default `true`), `POSTMARKET_TRIAGE_ON_CLEAN_DAYS` (default `false`), `POSTMARKET_TRIAGE_TIMEOUT_SECONDS` (default `240`); needs the `claude` CLI logged in on the host. Replay: `uv run python -m services.postmarket_review_service --date YYYY-MM-DD --dry-run`. |
| `telegram_inbound_morning_prompt` | ~~`45 8 * * 1-5`~~ | **RETIRED (mode-only, 2026-06-12, B5).** The morning intent prompt is gone — there is no per-day run/pause/halt to set (strategies run continuously in their persistent `strategy_mode`). `register_jobs` no longer schedules this job and removes any stale instance. The Telegram bot now only serves `/status` (reports modes); all intent commands return a deprecation notice pointing at `/api/pause`. | No longer registered. Was gated on `TELEGRAM_INBOUND_ENABLED=true`. |
| `multi_account_login_reminder_0900` / `_1500` + `multi_account_fill_reconcile` + `multi_account_eod_summary` | `0 9 * * 1-5`, `0 15 * * 1-5`, `40 9 * * 1-5`, `35 15 * * 1-5` (IST) | **Multi-account observability (issue #476).** Reminders: Telegram-lists enabled child accounts with strategies selected but no fresh `acct:<id>` session (the 15:00 firing is a LAST-CALL nudge before the 15:20 entries). EOD summary: one line per child account over today's `account_orders` rows (placed/skipped/rejected). **Fill reconciliation (issue #637):** `placed` is only the broker's ACK — Zerodha returns 200 with an order id and can RMS-reject afterwards, and nothing re-checked it, so a refused child order was reported as a trade for ever. `services/account_fill_reconcile.py` re-reads each child's **RAW** orderbook (`get_order_book(token)`; the shared mapper drops `status_message`) with the CHILD's own `acct:<id>` token and turns a post-ACK rejection into `rejected` with the broker's reason, alerting. It corrects only DOWNWARDS — a confirmed fill is left alone. Runs at 09:40 (so a 09:1x open15 mirror does not stay wrong until the afternoon) AND inline at the head of the 15:35 summary, so that report is built on a corrected record. Idempotent with no marker column: a corrected row is no longer `placed`. **Child realized-P&L capture (issue #700):** both the 09:40 and 15:35 bodies then call `services/account_pnl_service.capture_all` — RAW tradebook per child with its own token → fills onto `account_orders` → FIFO pairing → per-leg charges (broker calculator, modelled fallback, labelled) → `account_daily_pnl` upsert (09:40 provisional, 15:35 final); the EOD Telegram line gains `net ₹…` per child, or "P&L not captured". No new job id or thread. | All three fire-time gated on `MULTI_ACCOUNT_ENABLED` (default `false`) AND `data_freshness_service.is_trading_day` — silent for single-account installs and on holidays. Body: `services/account_mirror_summary_service.py` (registered by `init_account_mirror_summary_service` from `app.py`). |
| `eod_watchdog_<strategy>` | `mon-fri` at `min(strategy.eod_exit_time, SIMPLIFIED_ENGINE_EOD_WATCHDOG_TIME)` — default **15:14** for `trending_equity_intraday` | Safety-net EOD flatten for the simplified engine. One cron job per registered intraday strategy; calls `flatten_strategy_positions` (open `trade_journal` rows → opposite-side MARKET via `place_order`, mode-aware sandbox/live). Backstop for the tick-driven `_maybe_flatten_eod`, which can't fire when the broker tick stream dies before close. **Fires at 15:14, one minute before the 15:15 sandbox/broker MIS auto-square-off** — the cap is the 2026-06-10 fix: the watchdog used to fire at the declared 15:20, *after* sandbox had force-closed and started rejecting flatten orders, stranding OIL/HINDZINC/TATAELXSI. Belt to the 15:30 EOD reconciliation suspenders. | Runs on a **dedicated `BackgroundScheduler`** (not the shared instance), `services/eod_watchdog_service.py`. Gated by env `SIMPLIFIED_ENGINE_EOD_WATCHDOG_ENABLED` (default `true`); cap via `SIMPLIFIED_ENGINE_EOD_WATCHDOG_TIME` (default `15:14`). `misfire_grace_time=300`. Started from `app.py` boot after journal rehydrate. |

> The `sector_follow_cap5_vol` strategy also registers its own entry/exit/reset/
> EOD jobs on this same scheduler — see the SectorFollowService process entry.
> The `futures_follow_cap50` strategy likewise registers its own
> reset/entry/exit/watchdog/EOD jobs (09:00/15:20/15:25/15:28/15:30 IST) — see the
> FuturesFollowService process entry (§5).
> The `open15_vol_breakout` strategy (issue #425, sandbox) registers 6 jobs on
> this same scheduler: `open15_arm` 09:10 / `open15_first_candles` 09:16 /
> `open15_entry_verify` (every minute across the entry window) / `open15_exit` /
> `open15_exit_retry` (+2 min) / `open15_summary` (+5 min), mon-fri.
> **Stop-loss counterfactual (issue #704):** a row the per-trade stop (#696)
> closes keeps being marked to the scheduled exit — the risk monitor carries
> it on the same batched quote as `ghost` (never in `portfolio_mtm`, never a
> risk input), `open15_exit` stamps the last mark at the exit
> (`cf_source='live'`), and `open15_summary` + the next `open15_arm` back-fill
> any NULL row from broker 1m bars (`cf_source='bars'`). Columns
> `open15_trades.cf_*`; the one derived figure is `stop_saved_of_row`;
> `/api/stop_scorecard` + the STOP-LOSS SCORECARD card on `/logs`. No flag.
> `open15_entry_verify` (issue #626) asks the broker what happened to each
> ACKNOWLEDGED entry and demotes a post-ACK RMS rejection to a paper fill,
> releasing its `max_trades` slot — an ACK is not a fill, and on 2026-08-18 a
> refused order was carried as a live position and published as a +Rs7,680 gain.
> It runs on the scheduler rather than at entry because entries are placed from
> the ZMQ tick callback, where a synchronous broker call stalls every symbol.
> **Not flag-gated** — `OPEN15_VERIFY_ENTRIES` / `OPEN15_CONFIRM_EXIT_POSITION` /
> `OPEN15_FUNDS_CLAMP` were retired by issue #651 and the behaviour is
> unconditional. Exit defaults to 09:30 (so
> retry 09:32 / summary 09:35) but is **UI-configurable** together with the
> entry cutoff (issue #451: `open15_config.no_entry_after`/`exit_time`, env
> defaults `OPEN15_NO_ENTRY_AFTER` 09:29 / `OPEN15_EXIT_TIME` 09:30, exit
> capped 15:10 to precede the 15:15 MIS square-off) — jobs are (re)pointed at
> the effective times at boot registration and every 09:10 arm. The **trade
> side** is UI-configurable too (issue #503: `open15_config.trade_side`, env
> default `OPEN15_TRADE_SIDE` `both`) — `long_only` / `short_only` gate the
> 09:15 selection itself, so the excluded side is never watched, never
> triggers and never journals a row. A **rolling additive watch list** is
> UI-configurable as well (issue #529: `open15_config.rolling_watchlist_enabled`
> / `rolling_cadence_s` / `rolling_top_n`, env defaults
> `OPEN15_ROLLING_WATCHLIST_ENABLED` **false** / `OPEN15_ROLLING_CADENCE_S` 30
> (clamped 10-300) / `OPEN15_ROLLING_TOP_N` 3 (clamped 1-10)) — when ON, the
> universe is re-ranked on live LTP every cadence inside the entry window and
> the current top-N movers per side are **appended** to the watch list (never
> removed; the entry gate and the `max_trades` cap are unchanged). Each
> addition emits a `watchlist_add` decision-log event and the resulting trade
> row carries `open15_trades.watch_source ∈ {seed, rolling}`. Its tick feed
> is an **own additive
> ZMQ SUB** on the proxy bus (5555), active only 09:14:50 .. exit+5s IST
> (`services/open15_breakout_service.py`). **Ops: the app must be booted before
> 09:15 IST or the day is marked `skipped_late_boot`** — the 09:15 first candle is
> built from live ticks and cannot be reconstructed. Journal: `open15_trades` +
> `open15_day_logs` (per-day decision-log JSON) in `db/openalgo.db`
> (`database/open15_breakout_db.py`); API `/open15_vol_breakout/api/status|trades|decision_log`
> + self-contained viewer at `/open15_vol_breakout/logs`. **Tick capture:** every
> universe symbol's ticks across the whole 09:14:50 → exit+5s window are persisted
> to `tick_logs/open15/` (365d retention; `OPEN15_TICK_CAPTURE` +
> `OPEN15_TICK_CAPTURE_UNIVERSE` both default true; ~120k ticks ≈ 10 MB/day, no
> extra broker load — issue #528). `OPEN15_TICK_CAPTURE_UNIVERSE=false` restores
> the pre-#528 selected-symbols-only capture. Tick-resolution replay data for
> re-backtesting. Flags `OPEN15_*` (PARAMETER_LOG).

**sector_follow 1m feed: boot-time + periodic state-convergence (not a cron).**
The `sector_follow_index_backfill` (`5 16 * * 1-5`) and `sector_follow_stock_backfill`
(`10 16 * * 1-5`) cron jobs were **removed** (commit `5c2a06eff` registered them;
they are gone from `historify_scheduler_service.py`). They are replaced by a
state-convergence check in `services/sector_follow_backfill_scheduler.py`
(`init_sector_follow_backfill`, wired in `app.py`): each backfill service now
exposes `check_and_refresh_if_stale(today)` which reads `MAX(timestamp)` per
symbol from `db/historify.duckdb` and incrementally fetches **only** the indices /
stocks behind today's expected 15:30 IST close (idempotent when fresh;
fail-graceful — a dead-token fetch is logged and alerted, never raised). It runs
**once at boot** (a daemon thread that waits for a broker session, so a restart
after the daily ~3 AM Zerodha re-login auto-catches up overnight staleness) and
then **periodically** every `SECTOR_FOLLOW_PERIODIC_INTERVAL_MIN` minutes
(default 30) inside the `15:30`..`SECTOR_FOLLOW_PERIODIC_END_TIME` (default
`17:00`) IST window on trading days, backing off until the next day once both
universes are fresh. Gated by `SECTOR_FOLLOW_PERIODIC_CHECK_ENABLED` (default
`true`). The per-window CLIs (`python -m services.sector_follow_index_backfill` /
`…stock_backfill --from --to`) remain for manual multi-day historical catch-up;
both still need an active broker session. Writes 1m bars to `market_data`.

**scanner universe feed: boot-time + periodic state-convergence (1m AND daily).**
The scanner-side sibling of the sector_follow convergence above, fixing the two
supply bugs the 2026-06-13 Friday-screener replay surfaced (the in-house
scanner's `SCANNER_SYMBOLS` F&O universe was never backfilled; the stored daily
`D` interval that `ScannerHistoryProvider` reads was universally stale).
`services/scanner_backfill_scheduler.py` (`init_scanner_backfill_scheduler`,
wired in `app.py` next to `init_sector_follow_backfill`) + the backfill module
`services/scanner_universe_backfill.py` keep the scanner universe fresh in **both
storage intervals** (`1m` and `D`): `check_and_refresh_if_stale(today,
interval=…)` reads `MAX(timestamp)` per symbol for the interval from
`historify.duckdb` and incrementally fetches **only** the symbols behind today's
close (idempotent when fresh; fail-graceful; no-op when `SCANNER_SYMBOLS` is
unset). The symbol set is derived live from the `SCANNER_SYMBOLS` env (each
symbol routed to `NSE`/`NSE_INDEX` via
`scanner_presubscribe.resolve_exchange_for_symbol`). Same boot-once +
periodic-in-the-post-close-window shape as sector_follow, gated by
`SCANNER_BACKFILL_ENABLED` (master, default `true`),
`SCANNER_BACKFILL_PERIODIC_CHECK_ENABLED` (default `true`),
`SCANNER_BACKFILL_PERIODIC_INTERVAL_MIN` (default `30`),
`SCANNER_BACKFILL_PERIODIC_END_TIME` (default `17:00`), and
`SCANNER_BACKFILL_INTERVALS` (default `1m,D`). Each interval check writes a
`data_health_check` row (`strategy_name='scanner_universe_1m'` /
`'scanner_universe_D'`) — no schema change. CLI for deep manual catch-up
(notably the one-time initial deep 1m backfill of never-fetched symbols): `python
-m services.scanner_universe_backfill --from --to --interval {1m|D}`. Writes
`1m`/`D` bars to `market_data`. A **third daemon loop** — the **mid-session
straggler re-check** (`ScannerStragglerRecheck`, issue #390) — runs every
`SCANNER_STRAGGLER_RECHECK_MIN` (default 15) min inside **09:20-15:30 IST** on
trading days: it reuses the same `run_backfill_checks(resettle=False)` machinery
to catch up any symbols the 09:16 pre-entry refresh left stale, then invokes the
scanner smoke-check `re_check_and_release()` so a handful of morning-stale
symbols self-heal and the (now per-symbol) smoke post-hold narrows/clears
intraday instead of at 15:30. Gated by `SCANNER_STRAGGLER_RECHECK_ENABLED`
(default `true`).

### Telegram inbound intent bot (Phase 6)

- **Process:** `services/telegram_inbound_service.py` — a `python-telegram-bot`
  poller running on a **real OS thread** with its own asyncio event loop (same
  eventlet-bypass pattern as `telegram_bot_service`). Started from `app.py` boot
  ONLY when `TELEGRAM_INBOUND_ENABLED=true` (default `false` → no-op on deploy).
- **What it does:** polls Telegram for operator commands, gates on the
  `bot_config.telegram_chat_ids` allowlist, and writes the unified
  `strategy_daily_intent` table (`run`/`pause`/`halt` + capital cap). It is the
  INBOUND counterpart to the send-only outbound bot. **Mode flips are not
  exposed** (laptop-only); intent changes preserve the existing routing mode.
  Audit trail: `updated_by=telegram:<chat_id>:<message_id>`.
- **Single poller per token:** Telegram permits one `getUpdates` consumer per bot
  token — do not run the full interactive `telegram_bot_service` poller on the
  same token while this is enabled.
- **DB written:** `db/openalgo.db` → `strategy_daily_intent` (+ reads
  `bot_config`). A lightweight idempotent migration adds the
  `bot_config.telegram_chat_ids` column on older DBs.
- **Design:** [`docs/design/telegram_inbound.md`](design/telegram_inbound.md).

### Simplified-engine EOD journal reconciliation

- **Module:** `services/engine_eod_reconciliation_service.py`
  (`reconcile_engine_journal(date=None, *, strategy_name, dry_run)`).
- **Why:** the engine only writes a `trade_journal` exit row when *it* fires an
  exit (stop/target/trailing/its own EOD flatten). Positions still open at the
  close are flattened by **sandbox's own MIS auto-square-off**, which the engine
  never journaled — so the Telegram EOD summary under-counted trades and P&L
  (confirmed 2026-06-10: 4 entries, 1 journaled exit, 3 invisible square-offs;
  +₹352 shown vs +₹8,327 real).
- **What it does:** for each open journal row on the day, reads `sandbox.db`
  (`sandbox_positions` flat-check + `sandbox_trades` closing fills, **read-only**)
  and stamps the matching exit columns on the open row with
  `exit_reason='sandbox_eod_squareoff'` and gross P&L. Multiple partial close
  fills are summed into one exit row (qty-weighted avg price). Idempotent (the
  `exited_at IS NULL` filter is the dedup key); mid-day safe (skips non-flat
  positions); strategy-scoped so T+1/positional rows are never force-closed.
- **Ordering (load-bearing):** the engine's `_maybe_log_eod_summary` calls
  `_maybe_reconcile_eod_journal(today)` **first**, then reads the journal
  aggregate and fires the Telegram EOD summary — so reconcile → summarize, and an
  all-square-off day (empty in-memory ledger) still summarizes from the journal.
- **Flag:** `ENGINE_EOD_RECONCILIATION_ENABLED` (default `true`; sandbox-mode
  only) — see `docs/PARAMETER_LOG.md`.
- **Backfill (operator-run, not wired):**
  `services/engine_eod_reconciliation_backfill.py` runs reconciliation over a
  date range; **dry-run by default**, writes only with `--apply`.

### E2E test suite

- `test/e2e/test_critical_flows.py` — cross-component seam tests (mode resolution
  fall-through, the unified intent gate as the engines read it, the sector_follow
  entry→exit cycle + kill switch + EOD file sink, and the Phase-6 Telegram inbound
  bot end-to-end). The DB layer is real but bound to a temp SQLite (no production
  DB touched); broker/Telegram boundaries are mocked. Run: `uv run pytest test/e2e/ -v`.
- `test/e2e/test_fno_flows.py` — simplified-engine FnO + LLM veto critical flows
  (21 tests): BUY/SELL breakout→sandbox order, journal entry/exit pairing, veto
  shadow-vs-active enforcement, **veto direction consistency** (the TATAELXSI
  regression anchor — now PASSING after the 2026-06-11 fix that passes
  `signal.action` through as an explicit `direction` kwarg; the SELL-reviewed-as-BUY
  bug is closed), ATR stop, RR trailing, daily kill switch, trade-limit
  and cooldown gates, EOD square-off, and the Telegram EOD-summary semantics
  (gross / realized / closed-only — the anchor for the Telegram-vs-`/mypnl`
  mismatch; the Telegram line is now self-describing: "Realized (closed, gross,
  simplified-engine only) … see /mypnl for net account P&L"). Same hermetic pattern (temp/in-memory SQLite, mocked broker + veto,
  injected clock, no network). Investigation: `outputs/fno_eod_veto_investigation_2026-06-10/`.
- `test/e2e/test_engine_eod_reconciliation.py` — EOD reconciliation (8 tests):
  engine-exit no-op, sandbox square-off journaled, the full 2026-06-10 mixed-day
  scenario (1 engine exit + 3 square-offs → 4 trades, correct total P&L),
  idempotency, mid-day still-open no-op, multiple partial close fills summed into
  one exit row, orphan-fill (no entry created), and past-date backfill. Both
  `trade_journal_db` and `sandbox_db` rebound to temp SQLite — fully hermetic.

## Databases

**SQLite pragma contract (issue #633).** Every SQLAlchemy engine in the process
— the 24 under `database/`, the ~30 `broker/*/database/master_contract_db.py`
engines, and any added later — runs in **WAL** journal mode with an explicit
**10 s `busy_timeout`**, applied by a single `Engine`-level `connect` listener in
[`database/sqlite_tuning.py`](../database/sqlite_tuning.py), armed by importing
the `database` package. This is not a tuning preference: in the previous
rollback-journal mode a long read blocked writers, a blocked writer escalated to
PENDING, and PENDING blocked every NEW reader — which took `openalgo.db` offline
for ~11 minutes on the 2026-08-18 daily master-contract boot (114,268-row
symtoken swap followed by a 38.88 s cache-load read), 50 minutes before market
open. Under WAL readers and writers never block each other, so no single long
read can wall off the database. `synchronous` is deliberately left at its
default (FULL) — WAL is often paired with NORMAL for speed, but that trades
durability on power loss and this DB holds order state. **Two brokers
(`deltaexchange`, `indmoney`) already set WAL on this same DB at import time**,
and additionally set `synchronous=NORMAL`; this listener makes the mode
deterministic for every broker rather than a side effect of which plugin loaded.

⚠️ **Never back up a live database with `cp` / `shutil.copy2` under WAL.** Recent
commits live in the `-wal` sidecar until a checkpoint, so a plain file copy of a
running DB silently omits them — measured: copying a 2-row WAL database produced
a copy in which the table did not exist. Use the sqlite backup API
(`src.backup(dst)`, as `services/futures_follow_t1_backfill.py` now does) or stop
the app first. Read-only (`mode=ro`) access is unaffected, both while running and
after a clean shutdown. Rollback:
`SQLITE_JOURNAL_MODE=DELETE` (journal mode is persisted in the file, so a
rollback also needs a restart). Does not apply to `db/historify.duckdb`, which
is not SQLite.

| DB | Holds | Notes |
|---|---|---|
| `db/openalgo.db` | users, orders, positions, settings, **scan_cycle** (canonical Chartink fire history), strategies, **trade_journal** (one row per round trip; `ltp_at_signal` REAL holds the decision-time LTP for slippage analysis, added 2026-06-07 via boot-time `ALTER TABLE` in `trade_journal_db.init_db`), **sector_follow_trades** (sector_follow_cap5_vol journal — one row per entry/exit in all modes; created idempotently by `database/sector_follow_db.init_db`), **futures_follow_trades** (futures_follow_cap50 journal — one row per NIFTY-futures order leg in sandbox/live; futures-specific columns `nifty_symbol`/`lots`/`entry_price`/`exit_price`/`gross_pnl`/`charges_inr`/`net_pnl`/`margin_inr`/`signal_id`; created idempotently by `database/futures_follow_db.init_db`, also in the boot `db_init_functions` list), **daily_intent** (legacy simplified-engine per-day intent, still read), **strategy_daily_intent** (unified per-strategy `{mode, intent, daily_capital_cap}` control surface keyed `(strategy_name, intent_date)`; created by `database/strategy_daily_intent_db.init_db`; legacy `daily_intent` rows backfilled into it at boot via `migrate_legacy_daily_intent`; read via `services/mode_service.resolve_strategy_mode`), **strategy_mode** (mode-only architecture: the single *persistent* per-strategy operator control — `{strategy_name PK, mode ∈ {live, sandbox} default sandbox, updated_at, updated_by, notes}`; created by `database/strategy_mode_db.init_db`; backfilled from the latest `strategy_daily_intent` row per strategy by `scripts/migrate_strategy_daily_intent_to_strategy_mode.py` (drops the intent/cap axes; legacy `mode='skip'` → `sandbox`); read via `services/mode_service.resolve_mode`; supersedes the `strategy_daily_intent` `mode` column — the intent/pause/halt axis is being moved to a separate self-expiring `strategy_runtime_override` table for automated safety guards), **strategy_runtime_override** (mode-only architecture: the ephemeral, self-expiring safety-guard table — `{id PK, strategy_name, override_type ∈ {pause, kill_switch}, expires_at (UTC), reason, set_by, created_at}`; created by `database/strategy_runtime_override_db.init_db`; written ONLY by automated guards (data-health auto-pause, daily kill-switch) and the sector_follow `/api/pause` emergency override — never an operator daily prompt or Telegram; **lazy expiry** — reads ignore rows past `expires_at`; blocks new ENTRIES only, never exits/EOD; read at engine job-entry via `is_entry_blocked`), **data_health_check** (daily market-data freshness verdicts per strategy — `check_at`, `overall_ok`, `stale_symbols` JSON, `details_json`, `alert_sent`; created by `database/data_health_db.init_db`; written by the 16:30 IST `sector_follow_data_health` job AND by the scanner backfill convergence — one row per interval, `strategy_name='scanner_universe_1m'`/`'scanner_universe_D'`, via `services/scanner_backfill_scheduler`), **signal_decision** (Stage-1 LLM veto-layer audit — one row per candidate review; `direction` TEXT column (`BUY`/`SELL`, nullable) records the side the engine armed, added 2026-06-11 via idempotent boot-time `ALTER TABLE` in `signal_decision_db._migrate_add_direction_column`; previously the side was unrecoverable because the chartink `source` string carries "buy" for both legs), **futures_follow_eval_snapshots** (issue #352: one row per `(strategy_name, eval_date)` — the 15:20 futures_follow entry-evaluation breakdown as JSON (`payload_json`): per-symbol sector_ret/stock_ret/vol_ratio/intraday_source/outcome sorted by closeness to passing, plus source counts, per-gate fail counts, cap-skips and LLM vetoes; created by `database/futures_follow_eval_db.init_db`; written fail-graceful by `FuturesFollowService.run_entry` AFTER placement decisions, idempotent upsert per day; read by `GET /futures_follow_cap50/api/entry_breakdown`), **option_liquidity_daily** (issue #583 — per-underlying, **per-SIDE** option-liquidity score, keyed `(as_of_date, symbol, side)`: `atm_premium_turnover`, `atm_zero_vol_strikes`/`band_strikes`, `atm_spread_pct`, `atm_volume_lots`/`atm_oi_lots`, `atm_trades`/`avg_ticket_inr` (NULL on the broker path — the quote carries no trade count), `daily_pctile` (mid-rank within side) and `option_liquidity_pctile` (its 20-day median, NULL below `OPTION_LIQUIDITY_MIN_DAYS`), `n_days_in_median`, `expiry_used`; created by `database/option_liquidity_db.init_db`; written by the 15:45 IST `option_liquidity_eod` job, idempotent delete-then-insert per date. **Per-side is load-bearing** — on 20-day medians, blending CE and PE misclassifies 17 of 208 names (8 thin only on calls, 9 only on puts; UNOMINDA is CE p28 / PE p10). An empty read means *no data* and consumers MUST fail OPEN), **scanner_comparison** (daily in-house-scanner-vs-Chartink parity verdict — one row per `(date, screener_side)`: `inhouse_count`, `chartink_count`, `intersection_count`, `jaccard`, `ratio`, `false_positives_json`, `false_negatives_json`, `tuning_suggestion`, `telegram_sent`; created by `database/scanner_comparison_db.init_db`; written by the 15:45 IST `scanner_comparison_eod` job; idempotent delete-then-insert per date+side), **broker_accounts** + **account_strategies** (multi-account Phase 1, issue #468 — child broker accounts that will mirror the primary's strategy orders in Phase 2: `broker_accounts` = `{id PK, display_name UNIQUE, broker, broker_client_id, api_key_encrypted, api_secret_encrypted, totp_secret_encrypted NULL, capital_inr, is_enabled default FALSE, last_login_at, created_at, updated_at}` with Kite Connect app credentials Fernet-encrypted via `database.auth_db.encrypt_token`; `account_strategies` = allow-list rows `(account_id, strategy_name) PK` — a row means "this account mirrors this strategy"; created by `database/broker_accounts_db.init_db` (in the boot `db_init_functions` list); a child's DAILY access token is NOT here — it lives in the existing `auth` table under `name='acct:<id>'` written by `services/broker_accounts_service.complete_login` with none of the primary-login side effects; the `auth` table gained a nullable `token_updated_at` (naive UTC, boot-time `ALTER TABLE` in `auth_db._migrate_auth_columns`, stamped by `upsert_auth` on every non-revoke write, issue #719) — the session-expiry path reads it to PRESERVE a token newer than the expiry boundary instead of revoking the one the auto-login just wrote; issue #654 added a nullable `password_encrypted` column + an `auto_login_enabled` per-child toggle for opt-in headless child auto-login (the primary's equivalent user-id + Fernet-encrypted password live in the separate **broker_login_credentials** table, `database/broker_login_credentials_db.py`, write-only, one row per broker; the global auto-login master switch is the single-row **broker_auto_login_settings** table, `database/broker_auto_login_settings_db.py`, UI-toggleable and DB-authoritative with `BROKER_AUTO_LOGIN_ENABLED` demoted to a first-boot seed); managed via `/broker_accounts/api/*` (blueprint `broker_accounts.py`, session-gated `"user" in session` per #462) and the React `/accounts` page; Phase-2 fan-out gates on the UI master switch — **multi_account_settings** single-row table (issue #484: `{enabled default FALSE, primary_book_capital default 10L, updated_at, updated_by}`; DB row WINS, env `MULTI_ACCOUNT_ENABLED`/`PRIMARY_BOOK_CAPITAL` are only the first-read seed/fallback; written via `PUT /broker_accounts/api/settings` from the /accounts control card; consulted at fire time so UI flips apply without restart), **account_orders** (multi-account Phase 2, issue #474 — one row per ATTEMPTED child mirror order: `{account_id, strategy_name, symbol, exchange, action, product, parent_qty, child_qty, factor, parent_orderid, status ∈ {placed, rejected, skipped_no_session, skipped_zero_qty, skipped_no_position, skipped_no_capital, skipped_no_quote, skipped_insufficient_funds, error}, broker_orderid, error_text, created_at}`; created by `database/account_orders_db.init_db` (boot list); written fail-graceful by `services/account_fanout_service.py`, which is invoked fire-and-forget from the ONE seam at the tail of `place_order_service.place_order_with_auth`'s LIVE-accepted branch — mirrors fire ONLY when `MULTI_ACCOUNT_ENABLED=true` AND the parent resolved LIVE AND was broker-accepted AND the `mode_key` is a known strategy with ≥1 enabled child selecting it; sizing is CAPITAL-PER-TRADE (issue #496, supersedes the ratio model): each `account_strategies` row carries `capital_per_trade_inr` (boot ALTER; unset → `skipped_no_capital`, default deny) and OPENING qty = floor(capital ÷ price) / floor(capital ÷ (premium × lotsize)) × lotsize, priced via parent LIMIT price or a live quote (`resolve_sizing_price`, journaled in `account_orders.sizing_price`; quote failure → `skipped_no_quote`); `multi_account_settings.primary_book_capital` is RETIRED from sizing (dormant column), EXIT orders flatten the child's own broker position (`get_open_position` with the child's `acct:<id>` token) instead of scaling; children placed via `broker.<broker>.api.order_api.place_order_api` directly (no recursion through `place_order`); every non-placed outcome Telegrams via `notify("multi_account_mirror", …)`; **issue #700 added fill columns** `fill_price` (volume-weighted across partials) / `fill_qty` (read BY PRESENCE — `NULL` = unknown, `0` = known unfilled) / `fill_at` / `charges_inr` / `charges_source ∈ {broker, modelled}`, written ONLY from the child's own tradebook (`GET /trades`, order_id join) or a one-time Console tradebook import, never from `sizing_price`), **account_daily_pnl** (issue #700 — one row per `(account_id, trade_date IST, strategy_name)` UNIQUE: `realized_gross` (FIFO-paired from the child's fills on THIS strategy's mirror rows), `charges_inr` + `charges_source ∈ {broker, modelled, mixed}` (broker = Kite `POST /charges/orders` via `broker/zerodha/api/charges.py`, else the modelled schedule, always labelled), `realized_net` (derived in the upsert and nowhere else), `n_round_trips`/`n_fills`/`n_open_legs`, `book_realised` (the broker's whole-account positions `realised` for the same symbols — manual trades included — a CROSS-CHECK never summed into the strategy figure), `capture_source ∈ {tradebook, console_csv}`, `finalized`, `captured_at`; same engine/`init_db` as `account_orders`; written by `services/account_pnl_service.capture_account_day` from the 09:40 (provisional) and 15:35 (final) multi-account jobs, the `?recapture=1` page action, and `services/account_console_import.py` (one-time back-fill from a Console tradebook — fetched headlessly per child by `services/console_tradebook_fetch.py`, issue #702, using the child's stored #654 credentials via the Playwright Kite login + Console SSO + Console's own `api/reports/tradebook` endpoint, market-hours-refusing because Kite allows one web session per user; **Console's `order_id` is the EXCHANGE order number, not Kite's**, so the importer matches journalled rows by day/side/quantity/broker-symbol within 180 s instead); **Kite serves the tradebook for TODAY only, so this table is the only durable record of a child's P&L — a missing row means "not captured" and must never render as ₹0**; read by `services/strategy_accounts_pnl.build_accounts_pnl` → `GET /strategies/api/<name>/accounts-pnl`), **job_run** (issue #511 — one row per APScheduler job fire: `{job_id, job_name, scheduled_at (naive UTC), fired_at, run_date (IST YYYY-MM-DD, denormalised), status ∈ {ok, error, missed}, duration_ms, error}`; created by `database/job_run_db.init_db` (boot list); written by the `services/job_run_audit` listener attached to the shared Historify scheduler for `EVENT_JOB_ADDED|SUBMITTED|EXECUTED|ERROR|MISSED` — attached in `app.py` immediately after `init_historify_scheduler` and **before** any service registers jobs, so a boot-time fire is still recorded; makes "did the 15:20 entry job run?" a one-row lookup instead of a 5 MB log grep — the gap that let `journal_reflection` run 3 times in 2 months against a daily schedule unnoticed; pruned to `JOB_RUN_RETENTION_DAYS` (default 90) by the `postmarket_review` job; gated by `JOB_RUN_AUDIT_ENABLED` default `true`), **postmarket_review** (issue #511 — one row per reviewed IST date: `{review_date UNIQUE, created_at, is_trading_day, digest_json, sources_failed, summary_text, elapsed_ms, telegram_sent}`; created by `database/postmarket_review_db.init_db` (boot list); written idempotently (delete-then-insert per date) by the 17:15 IST `postmarket_review` job; #532 added `violations_json` / `n_violations` / `contracts_json` and #534 added `triage_json` / `llm_status` / `llm_latency_ms`, all migrated onto existing installs by `_ensure_columns` since `create_all` never adds columns to an existing table), **cas_straddle_config** / **cas_straddle_trades** / **cas_straddle_polls** / **cas_straddle_sessions** (issue #740 — `cas_320_expiry_straddle`: the single-row UI config (NULL = code default, no env seeds), one row per option LEG (`fill ∈ {real, paper}`, `status ∈ {placed, open, closed, rejected, error}`, decision refs `entry_ref_price`/`exit_ref_price` kept apart from broker fills `entry_price`/`exit_price`, `settlement_cf_pnl` numbers-only), every 2-s poll of spot + the ATM ±2 ladder across 15:14–15:41 on expiry days, and one digest per `(trade_date, underlying)` with the effective config; created by `database/cas_straddle_db.init_db` at job registration; net P&L derived ONLY by `net_pnl_of_row` over `real_closed_rows` — paper legs never join), **cas_ar_config** / **cas_ar_trades** / **cas_ar_polls** / **cas_ar_candidates** (issue #752 — `cas_auction_reversal`: the single-row Settings-card config (issue #755; NULL field → `CAS_AR_*` env seed → code default), one row per CNC position (auction BUY on T, SELL on T+1; `fill ∈ {real, paper, none}` — `none` + `status='unfilled'` = the entry never filled and was cancelled at 15:45, issue #759; decision refs `ref_price`/`iep_at_decision`/`dislocation_pct` apart from fills `entry_price`/`exit_price`; `auction_close` from the EOD job), every 15-s poll of last price + indicative close + imbalance for the F&O universe across 15:14:30–15:33, and one row per symbol that crossed the threshold at the decision (selected or skip reason + the final auction close); created by `database/cas_auction_reversal_db.init_db` at job registration; net P&L only via `net_pnl_of_row` over `real_closed_rows`), **redbar_config** / **redbar_days** / **redbar_trades** (`redbar_put`: the single-row Settings-card config (NULL field → `REDBAR_*` env seed → code default), one row per trade date (red share, NIFTY dist20/ret5, oversold, month net before, tradeable / skip reason, effective config JSON, EOD summary JSON), and one row per SIGNAL — traded or `status='skipped'` + `reason` — with the first candle, the stock plan (entry/stop/target/risk, breakeven flag, stock exit), the put (`opt_symbol`/strike/expiry/lot) and decision quotes `entry_quote`/`exit_quote` kept apart from broker fills `entry_price`/`exit_price`, `fill ∈ {real, paper, none}`, plus the numbers-only stock-short shadow `shadow_gross`/`shadow_charges`; created by `database/redbar_put_db.init_db` at job registration; net P&L only via `net_pnl_of_row` over `real_closed_rows`) | Main DB. Pooling: `NullPool` |
| `db/logs.db` | `traffic_logs` (HTTP request log) | Polluted by pytest hitting localhost |
| `db/latency.db` | latency monitoring | `NullPool` |
| `db/health.db` | health monitoring — `health_metrics` (10 s samples, 7-day retention; issue #744 added machine-wide `sys_nonpaged_mb`, `sys_commit_mb`, `sys_commit_limit_mb`, `sys_handles`, `sys_tcp_total`, `proc_tcp`, `sys_status`, `sys_top_apps` via boot `ensure_health_metric_columns`; free system RAM is the existing `memory_available_mb`) and `health_alerts`. Sidecar files `db/health_run_state.json` + `db/health_unclean_exit.json` (gitignored) hold the run state and the unclean-exit report | `NullPool` |
| `db/sandbox.db` | sandbox trading (₹1 Cr virtual capital) | Engine default target; isolated from live. Auto square-off at exchange close |
| `db/historify.duckdb` | historical OHLC market data (`market_data`); **`fo_bhavcopy_eod`** = expired-contract F&O option EOD recovered from NSE bhavcopy | DuckDB, not SQLite |
| `db/options_history.duckdb` | issue #794 — expired-option **intraday** bars from Dhan `POST /v2/charts/rollingoption`: `options_ohlcv` (keyed ATM-relative `(underlying, expiry_flag, expiry_code, strike_offset, option_type, interval, ts)`; the absolute `strike` on each bar is the contract key, ts is naive IST, zero-volume padded bars kept and read as `traded=false`), `options_fetch_log` (one row per API window, `status ∈ {ok, empty, error}` — drives resume), `dhan_underlyings` (Dhan security ids; never written to `SymToken`) | DuckDB, **separate from historify on purpose**: one RW process per file, and a multi-week backfill must not share the file the live scanner reads. **Not opened by the Flask app** — only research code and the backfill CLI `uv run python -m services.options_history_backfill --underlyings NIFTY --from … --to … [--strikes N] [--dry-run]` (issue #796: `services/dhan_options_client.py` takes its JWT from `services/dhan_token_service.py` (issue #804: the longest-lived of the encrypted **dhan_data_token** row in `openalgo.db` (`database/dhan_token_db.py`) and `DHAN_BROKER_API_KEY`, else a new one generated from the client ID + PIN + TOTP key saved on `/accounts` via `/api/dhan-token`), ≤4 req/s, 90k/day cap, ≤2-day windows; resumes from `options_fetch_log`; stops on token/subscription/cap errors). Path `OPTIONS_HISTORY_DATABASE_PATH` (default `db/options_history.duckdb`), redirected by `test/conftest.py`. Module `database/options_history_db.py`; plan `docs/design/dhan_options_history_plan.md` |

`fo_bhavcopy_eod` (cols: trade_date, symbol, expiry, strike, option_type, OHLC,
settle, volume, oi, lot_size, source) is a **research/backtest artifact**, not
written by the Flask app. Backfilled offline from NSE bhavcopy (UDiFF ≥2024-07-06,
legacy before) by `outputs/r29v2_options_hybrid_2026-06-07/phase1_backfill.py` to
recover daily prices for expired stock options that Kite's master cache purges
(~4.7M rows: 30-symbol R29 universe over 2024-01→2025-11 + 2026-01→05, plus
all-symbol coverage on R8's 55 swing dates). Used to replay equity signals as
options (see `outputs/r29v2_options_hybrid_2026-06-07/`).
Read-only for the app; short-lived
DuckDB RW connections from the backfill coexist with the running app.

All SQLite DBs use `NullPool` (fresh connection per op) — never `StaticPool`.
Indian broker tokens expire ~03:00 IST daily; sandbox reset schedule is
configurable at `/sandbox`.

## Logs — where to look

| File | What's in it | Reliability |
|---|---|---|
| `db/health.db` → `health_metrics` | 10 s samples incl. machine-wide free RAM / non-paged pool (issue #744) | **First stop after an unexplained process death** — the newest rows are the seconds before it; `db/health_unclean_exit.json` has the summary |
| `log/errors.jsonl` | structured ERROR+ (truncated to last 1000 on boot) | **Polluted by pytest** unless isolated — filter test noise first |
| `log/openalgo_YYYY-MM-DD.log` | full text log | Only if `LOG_TO_FILE=True` |
| `log/bridge_stderr.log` | bridge stderr | **UNRELIABLE** (may show stale mtime even after recent calls) |
| `db/openalgo.db` → `scan_cycle` | canonical Chartink fire history | **Trustworthy** — start here for trading-action audits |
| `db/logs.db` → `traffic_logs` | HTTP request log | Polluted by pytest hitting localhost |
| scheduled-task session transcripts | what each Cowork task actually did | **MOST reliable** for "what fired" — `mcp__session_info__read_transcript` |

## Investigation order when something looks wrong mid-market

1. `mcp__scheduled-tasks__list_scheduled_tasks` — what's enabled, `lastRunAt`.
2. `mcp__session_info__list_sessions` — find today's "Fno scan cycle" sessions.
3. `mcp__session_info__read_transcript` — read what each cycle actually did
   (auto-fix? restart? pytest?).
4. `scan_cycle` table (`db/openalgo.db`) — the canonical Chartink fire record.
5. `/preflight` endpoint — current gate state.
6. `errors.jsonl` (last — and only AFTER filtering pytest noise per memory
   `pytest-pollutes-live-db-and-preflight`).

## Symbol format + API auth conventions

See `CLAUDE.md` → "Symbol Format" and "API Authentication" sections. Not
duplicated here. Quick reminder: API key goes in JSON body (`apikey`) or
`X-API-KEY` header; equity symbols are the bare base symbol.

## Strategy control endpoints (sector_follow_cap5_vol)

Blueprint `blueprints/sector_follow.py`, URL prefix `/sector_follow_cap5_vol`.
**API-key authenticated** (`X-API-KEY` header, or `apikey` in JSON body / query
string — same model as `/api/v1`). All read/control the in-process
SectorFollowService singleton; they return `503` if the service isn't initialised.

| Endpoint | Method | Side effect |
|---|---|---|
| `/sector_follow_cap5_vol/api/status` | GET | Read-only: mode, kill switch, today's entries/exits, open book + live MTM |
| `/sector_follow_cap5_vol/api/data_health` | GET | Read-only: live market-data freshness for the 8 indices + 30 stocks (`overall_ok`, `checked_at`, per-symbol `last_ts`/`staleness_days`/`ok`). Queries only — does not write the `data_health_check` row (that's the 16:30 job) |
| `/sector_follow_cap5_vol/api/positions` | GET | Read-only: open positions (with MTM) + today's entries/exits |
| `/sector_follow_cap5_vol/api/pause` | POST | Sets in-memory `manual_pause` **and** writes a durable `strategy_runtime_override` `pause` row (same-day expiry, mode-only B6) so the hold survives a restart and the engine job-entry gate honors it. Halts new entries; open positions still exit T+1. `/api/resume` clears both. Mode flips are laptop-only (`strategy_mode`) |
| `/sector_follow_cap5_vol/api/resume` | POST | Clears manual pause **and** the kill switch |
| `/sector_follow_cap5_vol/api/close_all` | POST | **Emergency square-off of every open position** (mode-aware; not blocked by kill switch). Requires body `{"confirm":"yes"}` |

Blueprint `blueprints/futures_follow.py`, URL prefix `/futures_follow_cap50`. Same
API-key auth + `503`-if-uninitialised model; all read/control the in-process
FuturesFollowService singleton.

| Endpoint | Method | Side effect |
|---|---|---|
| `/futures_follow_cap50/api/status` | GET | Read-only: mode, kill switch, lots held, margin used vs the 50% cap, today's entries/exits, open book + live MTM |
| `/futures_follow_cap50/api/data_health` | GET | Read-only: live market-data freshness for the **sector_follow** signal feed (the futures sleeve fires on that signal set). Queries only — does not write the `data_health_check` row |
| `/futures_follow_cap50/api/positions` | GET | Read-only: open positions (with MTM) + today's entries/exits + lots held + margin used |
| `/futures_follow_cap50/api/entry_breakdown` | GET | Read-only (issue #352): the persisted per-day 15:20 entry-evaluation breakdown (`futures_follow_eval_snapshots` — per-symbol gate inputs/outcomes, source counts, cap-skips, vetoes). Defaults to today (IST); `?date=YYYY-MM-DD` for a past day; `data=null` = no evaluation recorded yet. Auth: API key **or** a valid logged-in browser session (the React strategy-page card uses the session cookie) — the only endpoint on this blueprint with session auth; never triggers an evaluation |
| `/futures_follow_cap50/api/pause` | POST | Sets in-memory `manual_pause` **and** a durable `strategy_runtime_override` `pause` row (same-day expiry). Halts new entries; open positions still exit T+1. Mode flips are laptop-only (`strategy_mode`) |
| `/futures_follow_cap50/api/resume` | POST | Clears manual pause **and** the kill switch |
| `/futures_follow_cap50/api/close_all` | POST | **Emergency square-off of every open position** (mode-aware; not blocked by kill switch). Requires body `{"confirm":"yes"}` |

Blueprint `blueprints/cas_straddle.py`, URL prefix `/cas_320_expiry_straddle` (issue #740).
Mutating endpoints are API-key authenticated; the read-only endpoints AND the
config endpoint also accept a valid logged-in browser session (the React Settings
card). `@check_session_validity` is deliberately not used (its failure path
revokes broker tokens).

| Endpoint | Method | Side effect |
|---|---|---|
| `/cas_320_expiry_straddle/api/status` | GET | Read-only: mode, effective config, today's per-underlying state (expiry day / nearest expiry, ATM, contracts, legs, last target evaluation, poll count), monitor liveness |
| `/cas_320_expiry_straddle/api/config` | GET / POST | GET `{defaults, override, effective, lotsizes}`; POST validates (refuses out-of-bounds, never clamps) + upserts the single `cas_straddle_config` row; applies at the next 15:12 arm |
| `/cas_320_expiry_straddle/api/positions` | GET | Read-only: today's (or `?date=`) journal legs, all fill classes |
| `/cas_320_expiry_straddle/api/sessions` | GET | Read-only: per-(date, underlying) session digests, newest first |
| `/cas_320_expiry_straddle/api/polls` | GET | Read-only: raw poll rows for `?date=` (the research dataset) |
| `/cas_320_expiry_straddle/api/pause` / `resume` | POST | Durable `strategy_runtime_override` pause (same-day expiry) holding the 15:20 entry; exits and the fallback flatten never gated |
| `/cas_320_expiry_straddle/api/close_all` | POST | Emergency SELL of every open leg (`{"confirm":"yes"}`) |

Blueprint `blueprints/cas_auction_reversal.py`, URL prefix `/cas_auction_reversal`
(issue #752). Mutating endpoints are API-key authenticated; read-only endpoints
also accept a logged-in browser session (never `@check_session_validity`).

| Endpoint | Method | Side effect |
|---|---|---|
| `/cas_auction_reversal/api/status` | GET | Read-only: mode, config, today's arm / poll / decision state, candidates, entries |
| `/cas_auction_reversal/api/config` | GET / POST | GET `{defaults, bounds, override, effective, sources, applies_at, day_config}`; POST validates (refuses out-of-bounds, never clamps) and upserts the single `cas_ar_config` row; `null` clears a field; applies at the next 15:14:30 arm. API key or logged-in session (issue #755) |
| `/cas_auction_reversal/api/candidates` | GET | Read-only: `?date=` every symbol that crossed the threshold (ref, IEP, selected / skip reason, final auction close) + poll count |
| `/cas_auction_reversal/api/trades` | GET | Read-only: recent trades (entries + T+1 exits) |
| `/cas_auction_reversal/api/pause` / `resume` | POST | Durable `strategy_runtime_override` pause holding new entries; T+1 exits are never gated |

Blueprint `blueprints/redbar_put.py`, URL prefix `/redbar_put`. Mutating endpoints
are API-key authenticated; read-only endpoints and the config save also accept a
logged-in browser session (never `@check_session_validity`).

| Endpoint | Method | Side effect |
|---|---|---|
| `/redbar_put/api/status` | GET | Read-only: mode, config, today's day verdict, qualifiers, held puts, skipped signals |
| `/redbar_put/api/config` | GET / POST | GET `{defaults, bounds, override, effective, sources, applies_at, day_config}`; POST validates (refuses out-of-bounds) and upserts the single `redbar_config` row; `null` clears a field; applies at the next 09:20:20 arm |
| `/redbar_put/api/trades` | GET | Read-only: recent signal rows (traded, paper, skipped) or `?date=` one day |
| `/redbar_put/api/days` | GET | Read-only: the per-day verdicts |
| `/redbar_put/api/pnl_curve` | GET | Intra-hold gross P&L of one day's real trades (`?date=`, default latest) + traded dates (#806) |
| `/redbar_put/api/pause` / `resume` | POST | Durable `strategy_runtime_override` pause holding new entries; exits are never gated |

Blueprint `blueprints/results_gap.py`, URL prefix `/results_gap`, same access rules
as `redbar_put`.

| Endpoint | Method | Side effect |
|---|---|---|
| `/results_gap/api/status` | GET | Read-only: mode, today's filings and decisions, open trades |
| `/results_gap/api/config` | GET / POST | POST refuses out-of-range values and saves the `results_gap_config` row; `null` clears a field; applies to the next entry or exit check |
| `/results_gap/api/trades` | GET | Read-only: recent signals, including skipped ones |
| `/results_gap/api/pause` / `resume` | POST | Hold new entries for today; exits are never held |

### Unified daily intent (`strategy_daily_intent`)

The pre-market control surface for BOTH the simplified engine and sector_follow
is the `strategy_daily_intent` table (`db/openalgo.db`). One row per
`(strategy_name, intent_date)` declares `mode` (`live`/`sandbox`/`skip` — HOW
orders route) and `intent` (`run`/`pause`/`halt` — WHETHER to act), plus an
optional `daily_capital_cap`. The engines consult
`services/mode_service.resolve_strategy_mode(strategy_name)` at job-entry:
`pause` blocks new entries (exits still run), `halt` blocks everything including
exits. Fall-through when no row exists (flag on): legacy `daily_intent`
(simplified only) → env mode flag → `sandbox/run` default — so deploy is a no-op
until the operator inserts a row. Feature-flagged by
`STRATEGY_DAILY_INTENT_ENABLED` (default `true`). Since issue #440 (2026-07-23)
`place_order_service` (and basket/split/smart/GTT-place/close_position)
dispatches live-vs-sandbox **per strategy** via
`services/mode_service.resolve_order_mode(mode_key)`: LIVE only when the navbar
Analyze/Live toggle is on Live AND that strategy's `strategy_mode` row says
`live` (the strategies-page toggle); no row / unknown label → sandbox (default
deny). The hidden `strategy_mode['__global__']` gate and legacy `daily_intent`
fall-through are retired from dispatch (leftover `__global__` rows are purged
at boot); env mode flags are capped at sandbox. `resolve_effective_mode()`
survives as the analyze overlay only (read decorations + cancel/modify/close
routing, with a sandbox-book orderid lookup for per-order targeting). The
simplified engine's sandbox dispatch still bypasses `place_order_service`
entirely. Full design: `docs/design/strategy_daily_intent.md` + issue #440.

`sector_follow_trades` columns (`database/sector_follow_db.py`): `id`, `strategy_id`,
`mode`, `side` (BUY/SELL), `symbol`, `exchange`, `product`, `quantity`, `price`
(reference price at decision time), `entry_date`, `vol_ratio`, `stock_ret`,
`sector_ret`, `order_id`, `note`, `created_at`. Append-only; no retention/pruning job.

## Broker session lifecycle (login → token persist → WS reinit)

Indian broker tokens expire daily ~3 AM IST, so the operator re-logs in each
trading morning. The WS market-data feed must pick up the new token **without an
OpenAlgo restart** (a restart wipes in-memory state and is risky mid-market).

Flow on every broker login:

1. **Login completion** — `blueprints/brlogin.py` `broker_callback` →
   `utils/auth_utils.handle_auth_success(...)`.
2. **Token persist** — `handle_auth_success` calls
   `database/auth_db.upsert_auth(...)`, which encrypts + stores the token in the
   `auth` table (`db/openalgo.db`) with a `token_updated_at` stamp (#719), clears local auth caches, and **publishes a ZMQ
   `CACHE_INVALIDATE_ALL_{user}` event** (`database/cache_invalidation.py` →
   `SharedZmqPublisher`). This is the single cross-process signal.
3. **UI notification** — `handle_auth_success` → `notify_broker_session_refreshed`
   emits a `broker_session_refreshed` **SocketIO** event (browser dashboard only;
   not the reconnect trigger).
4. **WS proxy reinit** — the **separate WS-proxy subprocess** (`websocket_proxy/
   server.py`, port 8765) receives the ZMQ event in `zmq_listener` →
   `_handle_cache_invalidation` → `_reconnect_broker_adapter(user_id)`: snapshots
   the adapter's held subscriptions, disconnects, `initialize()` (re-reads the new
   token from `auth_db`), `connect()`, and re-subscribes the symbol set. **No
   feature flag** — it is the unconditional default. Failure-graceful (logs
   `logger.exception`, retains the snapshot in `_last_known_subscriptions`, drops
   the dead adapter for lazy rebuild) and idempotent (one adapter reused; disconnect
   precedes every reconnect).

**Why ZMQ, not SocketIO, for the reinit:** the WS proxy runs as its own subprocess
(spawned in `websocket_proxy/app_integration.py` under eventlet), so Flask
SocketIO — in-process to Flask + browser clients — cannot reach it. ZMQ is the only
in-band cross-process channel. Tests: `test/test_broker_session_auto_reconnect.py`
(hermetic; builds the proxy via `WebSocketProxy.__new__`).

5. **Scanner bar-gap recovery (in-process)** — `services/ws_recovery_service.py`
   (`WSRecoveryService`, registered at boot via `init_ws_recovery_service(app)`).
   `notify_broker_session_refreshed` additionally publishes an in-process
   `BrokerSessionRefreshedEvent` on `utils/event_bus`; the recovery service
   subscribes (topic `broker_session_refreshed`) and, per tracked symbol (scanner
   `SCANNER_SYMBOLS` + sector_follow locked-static-30 stocks + mapped sector
   indices), fetches the last `WS_RECOVERY_LOOKBACK_MIN` min of 1m bars via
   `history_service.get_history` and folds them into the live scanner aggregator
   via `MultiIntervalAggregator.replay_bars` — closing the tick-starvation gap
   without an OpenAlgo restart. Idempotent (per-`BarBuilder` timestamp dedup),
   best-effort (per-symbol failures logged + skipped, callback never raises),
   Telegram-summarized. Limitation: Zerodha current-day history lags ~5-15 min, so
   the most-recent bars may be unavailable on a fast reconnect (reported, caught up
   next refresh). No flag. Test: `test/test_ws_recovery_service.py`.

## Known recurring patterns

- **Morning Zerodha token rollover** ~02:00–03:00 IST → WS reconnect burst
  ~02:10–08:55 (pre-market noise, filtered by preflight). A morning
  "Invalid openalgo apikey" 401 is the expired broker session, **not** a bad
  API key — fix by re-login, don't regenerate the key
  (memory `morning-401-broker-session-not-key`).
- **Restart during market hours** → SQLite database-locked burst ~3 sec,
  ~180 errors during multi-DB init.
- **Bridge `/fix-bug` call** → full pytest suite + restart → ~300-400 error
  storm; can lock preflight 45+ min.
- **Bridge `/restart-app` on Windows can hang** → wedges bridge into permanent
  BUSY (409 on all task endpoints). Start OpenAlgo directly with `Start-Process`
  instead (memory `bridge-restart-app-hangs-windows`).
- **Scanner late-start / tick gaps** are usually tick starvation downstream of
  Chartink (scanner passively reads ZMQ), not scanner bugs
  (memory `inhouse-scanner-starved-no-self-subscribe`).

## CI / code-quality gate

- **GitHub Action** `.github/workflows/quality-gate.yml` — runs on PRs to
  `dev`/`main` and pushes to `dev`. **Two jobs (split 2026-06-14):**
  `silent-drops` (minimal — only the custom Semgrep ERROR rules; the **lone job
  to be required on `main`**) and `quality` (ruff blocking + bandit `|| true` +
  Semgrep WARNING informational + public `--config=auto` best-effort —
  **informational** for now, promoted to required once ruff debt clears). Split
  because GitHub gates required checks at the job level, and ruff debt keeps
  `quality` red. CI pins Python 3.12 (no 3.14 eventlet wheels).
- **Custom Semgrep rules** `.semgrep/silent-drops.yml` (6 rules) — silent-drop /
  partial-success anti-patterns. Rule catalog: `audit/silent_drop_audit_2026-06-11.md`.
  Run locally via `uvx semgrep` (NOT in the uv lockfile — version conflict; see
  CLAUDE.md "Code-quality gates"). 3 ERROR rules block; 3 WARNING rules inform.
- **Pre-commit** `.pre-commit-config.yaml` — ruff, bandit, semgrep (ERROR-only),
  detect-secrets, biome on staged files. Enable: `uv pip install pre-commit &&
  pre-commit install`.
- **GitHub Action** `.github/workflows/code-direct-push-guard.yml` — Telegram-alerts
  the operator on a **direct** (non-PR-merge) push to `dev` that touches a runtime
  code path (`services/`, `broker/`, `restx_api/`, `database/`, `blueprints/`,
  `utils/`, `mcp/`, `websocket_proxy/`, `sandbox/`, `frontend/src/`, top-level
  `app.py`, `bridge/`). **Alert-only — never blocks.** Doc/test/CI-only pushes and
  PR-merge commits are exempt. Needs repo secrets `TELEGRAM_BOT_TOKEN` /
  `TELEGRAM_CHAT_ID`. Details: `.github/workflows/README.md`.
- Branch protection on `dev`/`main` is operator-enabled via the GitHub UI.

## Cross-references

- `CLAUDE.md` — coding conventions, deployment specifics, version bumping
- `COWORK_OBJECTIVE.md` — strategic objective
- `strategies/simplified_engine/LEARNINGS.md` — strategy-specific daily learnings
- `strategies/sector_rotation_etf/` — monthly ETF rotation strategy (**scaffold
  only, not live**). Signal computation: `services/sector_rotation_etf_service.py`
  (pure, read-only on `historify.duckdb`, emits recommended-orders JSON — no order
  placement). CLI entry: `services/sector_rotation_etf_cli.py`. Not wired to any
  scheduler; no live mode.
- `strategies/sector_follow_cap5_vol/` — intraday sector-follow strategy, cap-5
  positions, volume tiebreaker (**scaffold-only, `deployable: false`**). Daemon-style
  SectorFollowService (`services/sector_follow_service.py`) registers 5 APScheduler
  jobs (entry/exit/reset/EOD/data-health); control API at `/sector_follow_cap5_vol/api/*`;
  trade journal in `db/openalgo.db` `sector_follow_trades`. Sector-index 1m feed
  kept fresh by the boot+periodic convergence check
  (`services/sector_follow_backfill_scheduler.py`), not a cron. Plan/decisions: `PLAN.md`.
- `strategies/futures_follow_cap50/` — leveraged-beta NIFTY-futures sleeve on the
  sector_follow signal set (**ACTIVE in sandbox, `deployable: true`**; first sandbox
  cycle 2026-06-15). FuturesFollowService (`services/futures_follow_service.py`)
  reuses the
  sector_follow evaluator and registers 5 APScheduler jobs
  (reset/entry/exit/watchdog/EOD, 09:00/15:20/15:25/15:28/15:30 IST); control API at
  `/futures_follow_cap50/api/*`; trade journal in `db/openalgo.db`
  `futures_follow_trades`. Caveat: leveraged beta, not alpha (signal does not predict
  NIFTY). Plan/decisions: `strategies/futures_follow_cap50/PLAN.md`.
- `docs/SIMPLIFIED_ENGINE_HANDOFF.md` — engine integration context
- `docs/COWORK_SESSION_LEARNINGS.md` — Cowork-specific learnings, webhook IDs
- `audit/README.md` — read-only scheduled-task policy + `proposed_fixes.jsonl` schema

## R136 execution modes

Authenticated /r136/ and dashboard toggles use strategy_mode_service.flip_mode. R136 serializes preflight and switching with the strategy ledger, blocks unresolved decisions and disables entries on changes. MinuteFeed invokes live.run for integrated scheduling. The sandbox branch uses runner.advance and simulated fills. Live uses broker.py with OpenAlgo mode, order, status, tradebook and position services. The isolated host schedules runner.tick directly and has no live endpoints. See strategies/r136/README.md.
