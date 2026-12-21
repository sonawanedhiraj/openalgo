# R107 / R108 - 2026 index-option backtests on real Dhan bars (issues #814, #815)

Reports (on dev):
- `docs/research/strategy/dd_nifty/2026-12-21_r107_dd_nifty_real_options_2026.md`
- `docs/research/strategy/cas_320_expiry_straddle/2026-12-21_r108_cas_straddle_dhan_2026.md`

Inputs:
- Option bars: `db/options_history.duckdb` (read-only), NIFTY/SENSEX WEEK `expiry_code 1`, ATM+-10.
- Spot: the R101-DD Kite 5m cache (main repo `backtest/r101_dd_nifty/data/`), plus
  `dhan_index_1m.parquet` (2026-10-01..12-18) and `dhan_index_daily.csv` (official daily OHLC,
  NIFTY/BANKNIFTY/SENSEX 2024-12-01..2026-12-19: `fetch_dhan_index_daily.py out.csv FROM TO NIFTY=13 BANKNIFTY=25 SENSEX=51`).
  The DD scripts (R107/R109/R110) take their R1/S1 pivots from this file's official close (2026-12-21 audit),
  not from the last 5m bar of the day.
  Both were fetched with the two `fetch_dhan_index_*.py` scripts, run from the main repo with
  `PYTHONPATH=.` (they take an output path; token via `services.dhan_token_service`).
- `spot_pass.py` / `build_5m.py` are copies of the untracked R101-DD spot-pass scripts, so the signal is unchanged.

Run (from this directory):

    PYTHONIOENCODING=utf-8 uv run --project <main repo> python r107_dd_nifty_options.py
    PYTHONIOENCODING=utf-8 uv run --project <main repo> python r108_cas_straddle.py

R108 also reads `cas_straddle_sessions` from `db/openalgo.db` (read-only URI) for the cross-check.
Outputs go to `out/`.

## R109 (issue #817): the same DD rules on BANKNIFTY and SENSEX

    # from the main repo, one Dhan client at a time:
    PYTHONPATH=. uv run python <this dir>/fetch_dhan_index_1m_year.py <this dir>/dhan_index_1m_2026.parquet 2025-12-01 2026-12-18 BANKNIFTY=25 SENSEX=51
    # then here:
    PYTHONIOENCODING=utf-8 uv run --project <main repo> python r109_dd_bnf_sensex.py

## R110 (issue #819): the DD rules on 2025, all three indices (out-of-sample)

    # from the main repo:
    PYTHONPATH=. uv run python <this dir>/fetch_dhan_index_1m_year.py <this dir>/dhan_index_1m_2025.parquet 2024-12-01 2025-12-31 NIFTY=13 BANKNIFTY=25 SENSEX=51
    # then here:
    PYTHONIOENCODING=utf-8 uv run --project <main repo> python r110_dd_2025.py 2025
