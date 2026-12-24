# Event-Driven AI Trading System: Backtest & Execution Blueprint

> **Architecture:** Dual-Model Pipeline combining **Claude** (Engineering, Ingestion & Backtest Infrastructure) with **GPT-5 Thinking** (Catalyst Scoring & Probability Calibration) and **Deterministic Python Rules** (Live Order Routing).
> **Target Universe:** Liquid Indian Equities & F&O (NSE Top 200 / F&O Segment) — adaptable to US Equities or Crypto.
> **Holding Horizon:** 1 to 3 Trading Days (Post-Event Drift).

---

## 1. System Architecture & Division of Labor

| Pipeline Stage | Assigned Engine | Core Responsibility |
| :--- | :--- | :--- |
| **1. Data & Backtest Engine** | **Claude (Sonnet / Opus)** | Writes Python ingestion scripts, point-in-time historical replay loops, abnormal return math, Indian tax/slippage models, and broker API wrappers. |
| **2. Catalyst Scoring** | **GPT-5 Thinking (API)** | Evaluates unstructured filings against consensus expectations and trailing price run-up; returns strict JSON probability and surprise scores. |
| **3. Live Execution** | **Deterministic Python** | Executes limit orders, spread routing, and position sizing via broker API (Zerodha Kite / Dhan) with zero LLM latency or hallucination risk at order time. |
| **4. Weekly Post-Mortem** | **GPT-5 Thinking** | Audits live trade logs against realized gaps and slippage to detect prompt drift or calibration decay. |

---

## 2. Phase A: Historical Backtesting Blueprint (Weeks 1–3)

### Step 1: Point-in-Time Dataset Assembly
* **Universe Selection:** Restrict to NSE F&O stocks (~180–200 liquid names) to guarantee tight bid-ask spreads and avoid lower-circuit traps.
* **Catalyst Sample:** Collect **100 to 150 historical events** across the last 4–6 quarters. Start with one repeatable catalyst type (e.g., Quarterly Earnings Releases or Major Order Wins / SEBI Disclosures).
* **Exact Timestamping:** Record the exact exchange disclosure timestamp (e.g., `16:42 IST` post-market vs. `13:15 IST` intraday). Never rely on daily candle dates alone.
* **Baseline Context Bundle (Pre-Event Only):** Package only information available strictly prior to timestamp *t*:
  * Trailing 20-day stock return vs. Nifty 50 (to detect pre-event run-up).
  * Consensus EPS/revenue estimates or prior order-book scale.
  * At-the-money (ATM) options implied move prior to the announcement.

### Step 2: Blind LLM Replay Loop
Use **Claude** to build a Python replay script that strips all future dates/prices and sends each historical context bundle to **GPT-5 Thinking** with a forced JSON schema:

```json
{
  "event_id": "INFY_Q3_FY26",
  "surprise_score": 3,
  "priced_in_risk": "LOW",
  "direction": "LONG",
  "confidence_pct": 74,
  "expected_holding_days": 3,
  "key_catalyst_driver": "FY guidance raised 100 bps above street consensus with margin expansion.",
  "invalidation_trigger": "Opening gap exceeds +4.5% above prior close."
}
```

### Step 3: Abnormal Return & Friction Modeling
* **Entry Timestamp Simulation:**
  * *Post-Close News (after 15:30 IST):* Simulate entry at the **09:30 IST** VWAP/open (15 minutes after open) to let opening auction volatility settle.
  * *Intraday News (09:15–15:00 IST):* Simulate entry **5 minutes after** the exchange disclosure timestamp to account for PDF parsing and API turnaround.
* **Benchmark-Adjusted Return (Alpha):**
  $$	ext{Abnormal Return} = 	ext{Stock Return}_{(	ext{Entry} 	o 	ext{Exit})} - 	ext{Nifty 50 Return}_{(	ext{Entry} 	o 	ext{Exit})}$$
  Measure across **1-day, 2-day, and 3-day** holding windows.
* **Realistic Indian Transaction Cost Stack:** Deduct round-trip STT, exchange transaction charges, SEBI turnover fees, stamp duty, GST, plus a conservative **0.15% to 0.25% slippage penalty** per leg.

### Step 4: Go / No-Go Validation Gates

| Metric | Minimum Passing Threshold | Purpose |
| :--- | :--- | :--- |
| **Sample Size** | $\ge 80$ triggered trades | Prevents overfitting to 5–10 lucky earnings reactions. |
| **Probability Calibration** | Brier Score $< 0.23$ (70%+ bucket wins $\ge 65\%$) | Ensures model confidence maps accurately to true win probability. |
| **Net Profit Factor** | $\ge 1.45$ after costs & slippage | Confirms edge survives real Indian market friction. |
| **Max Drawdown** | $< 12\%$ on simulated equity curve | Verifies gap losses do not wipe out multi-month gains. |

---

## 3. Phase B: Paper Trading & Live Execution Plan (Weeks 4–8)

### Step 1: Live Event Ingestion Pipeline
1. **Listener Service:** Poll BSE/NSE corporate announcement RSS/JSON endpoints every 15–30 seconds during market hours and after-hours windows (`15:30–21:00 IST`).
2. **Zero-Cost Pre-Filter:** Regex/keyword filter for your chosen catalyst (e.g., `"Financial Results"`, `"Order"`, `"Award of Contract"`) and match against your NSE F&O whitelist.
3. **Context Builder & GPT-5 Thinking Call:** Fetch live spot price, 20-day relative strength, and ATM straddle implied move via broker API; invoke GPT-5 Thinking with medium/high reasoning effort (target turnaround: 8–15 seconds).

### Step 2: Deterministic Execution Guardrails (No LLM at Order Routing)
* **Rule 1 — Gap-Exhaustion Filter (Anti-Chasing):** If the stock has already gapped beyond **75% of the options-implied move** (or $> 4.5\%$ for cash equities) by `09:30 IST`, **abort the trade**. Most of the catalyst edge is already priced in.
* **Rule 2 — Instrument Selection:**
  * *Cash Equity (CNC / MTF):* Best for 2–3 day drift trades when implied volatility is elevated and option premiums are overpriced.
  * *Debit Spreads (Bull Call / Bear Put Spread):* Best for high-conviction catalysts where you want strictly capped overnight gap risk. Avoid naked option buying right before earnings due to IV crush.
* **Rule 3 — Order Type & Hard Time Stop:**
  * *Entry:* Place marketable limit orders capped at `Ask + 0.15%` (never raw market orders).
  * *Exit:* Hard time stop at **15:15 IST on Day 3** regardless of P&L. Never convert a stalled event trade into a long-term hold.

---

## 4. Risk Management & Rollout Schedule

| Rollout Stage | Duration | Capital Allocation & Graduation Criteria |
| :--- | :--- | :--- |
| **Stage 1: Shadow / Paper** | 20–25 live events | **₹0 real capital.** Log live signals, theoretical `09:30 IST` fills, and actual slippage. Graduate only if live fills match backtest assumptions within `0.20%`. |
| **Stage 2: Micro-Live** | 25–30 live events | **0.25% max risk per trade** (e.g., ₹2,500 max gap risk on a ₹10L account). Verify broker API stability, margin utilization, and execution discipline. |
| **Stage 3: Scaled Live** | Ongoing | **0.50% to 1.00% max risk per trade**; max 3 concurrent open positions; pause system automatically if rolling 15-trade drawdown hits `5%`. |

---

> **Risk & Compliance Note:** Event-driven trading carries severe overnight gap risk where stop-loss orders cannot guarantee execution at your trigger price. Size positions assuming a worst-case `8%–10%` adverse gap on cash holdings, adhere to SEBI algorithmic trading guidelines for API automation, and validate all live market data feeds independently of LLM outputs.
