# R136 execution controls

Open Strategies > R136 controls in authenticated OpenAlgo. Default is Sandbox with entries disabled. The standard dashboard toggle and /r136/ use the same strategy mode preflight and audit. Switch only while flat with no unresolved decisions. A change disables entries in both ledgers. Verify the destination settings each time. The isolated review server remains sandbox-only.

## Live activation

1. Check the broker account, market feed and global Analyze setting. Select Live through the dashboard or type LIVE on the R136 panel and switch. Live requires both the persistent strategy mode and effective Live routing.
2. Review the live sizing and risk settings. This is a new ledger with independent capital, settings and history in the same SQLite database. No paper profits or withdrawals are carried over. Confirm the intended account and do not share an NSE MIS position in the selected symbol with other strategies.
3. Check Enable new live entries, type LIVE in the settings confirmation and save. Disabling entries preserves exit monitoring. Never enable Analyze while exposed, as the global override blocks broker routing including exits.
4. To return to sandbox, wait for a confirmed flat position or request a market exit using EXIT. An exit request is handled on a scheduler cycle. Verify actual execution at the broker. Pending, rejected exits, uncertain acknowledgments and position mismatches require broker review. The switch does not liquidate exposure or cancel orders. Do not retry uncertain orders. Unresolved ledger records require manual reconciliation before a switch.
5. Switch to Sandbox and enable sandbox entries as desired.

Live uses NSE MIS market orders via place_order with the r136 mode key. Entry participation uses the previous completed minute. Exits request the confirmed remaining quantity. Stops are monitored by the application and are not resting broker orders. The service, scanner and broker session must stay available. Settlement uses broker tradebook fills and matching position quantities, including confirmed partial cancellations. Fees are estimates. Live slippage is reflected in execution prices. There is no automatic broker withdrawal or deposit. Backtest results cannot establish actual execution quality.

## Sandbox

Reuses the R135 signal sequence and R136 capital and fill arithmetic, sector map, scanner ticks, BarBuilder, Historify cursor, scheduler, Flask session and CSRF. The default recommendation is partial monthly, retaining half of positive monthly net. Other options include adaptive monthly, fixed, daily, monthly, quarterly and annual. All trading parameters and defaults are declared once in settings.py and exposed in the form. Minutes are relative to 09:15 IST. Candle duration is one minute. Rates use fractions except slippage in basis points. Initial capital locks after the first decision. Changing model or ceiling starts a new sizing period after any open position settles. Changes do not rewrite prior trades.

Rebalance on the first eligible scan of each period. Withdrawals are idle simulated cash included in total wealth. The adaptive pause uses total wealth drawdown, not trading-account drawdown. The ceiling limits sizing capital rather than leveraged notional. The recommendation reflects backtest #876. It does not guarantee liquidity. Paper fills use adverse OHLC mean prices and a participation allowance. Feed delays, sample coverage and tick-derived volume can change results. At insufficient coverage or on missed entries skip the signal. Incomplete exits, gaps and unresolved sessions require review. No automatic restart after a risk pause.

For an isolated review run from the checkout with the project environment:

    python -m strategies.r136.web --book PATH_TO_PRIVATE_DB --feed PATH_TO_HISTORIFY --port 5136 --enable

This process binds to 127.0.0.1, uses local CSRF-protected controls, and assumes a trusted local desktop. It subscribes to the existing local OpenAlgo ZMQ publisher, without starting a broker session. Market data must be available through that publisher or up-to-date Historify minutes. When Historify is busy the local host uses cached history plus live closed scanner bars. Start before the open. Verify the heartbeat and last tick independently. A running process does not imply a connected feed. No autostart after reboot. The integrated and isolated books are separate.

Run python -m pytest test/r136 --confcutdir=test/r136 from the repository root.
