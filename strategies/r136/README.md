# R136 paper portfolio

Open Strategies > R136 sandbox. The authenticated OpenAlgo route /r136/ uses a separate SQLite paper ledger in db/r136_paper.db. The only execution path is the local fill simulator. No orders reach the broker or the shared sandbox order book. Disabled on a fresh install. Enabling entries permits a single new decision per NSE session. Disabling entries preserves monitoring of existing positions.

Reuses the R135 signal sequence and R136 capital and fill arithmetic, sector map, scanner ticks, BarBuilder, Historify cursor, scheduler, Flask session and CSRF. The default recommendation is partial monthly, retaining half of positive monthly net. Other options include adaptive monthly, fixed, daily, monthly, quarterly and annual. All trading parameters and defaults are declared once in settings.py and exposed in the form. Minutes are relative to 09:15 IST. Candle duration is one minute. Rates use fractions except slippage in basis points. Initial capital locks after the first decision. Changing model or ceiling starts a new sizing period after any open position settles. Changes do not rewrite prior trades.

Rebalance on the first eligible scan of each period. Withdrawals are idle simulated cash included in total wealth. The adaptive pause uses total wealth drawdown, not trading-account drawdown. The ceiling limits sizing capital rather than leveraged notional. The recommendation reflects backtest #876. It does not guarantee liquidity. Paper fills use adverse OHLC mean prices and a participation allowance. Feed delays, sample coverage and tick-derived volume can change results. At insufficient coverage or on missed entries skip the signal. Incomplete exits, gaps and unresolved sessions require review. No automatic restart after a risk pause.

For an isolated review run from the checkout with the project environment:

    python -m strategies.r136.web --book PATH_TO_PRIVATE_DB --feed PATH_TO_HISTORIFY --port 5136 --enable

This process binds to 127.0.0.1, uses local CSRF-protected controls, and assumes a trusted local desktop. It subscribes to the existing local OpenAlgo ZMQ publisher, without starting a broker session. Market data must be available through that publisher or up-to-date Historify minutes. When Historify is busy the local host uses cached history plus live closed scanner bars. Start before the open. Verify the heartbeat and last tick independently. A running process does not imply a connected feed. No autostart after reboot. The integrated and isolated books are separate.

Run python -m pytest test/r136/test_paper.py --confcutdir=test/r136 from the repository root.
