# Strategy Hypothesis Canvas — meanrev-v0

- **ID / version:** `meanrev-v0`
- **Status:** `researching`
- **Owner:** `kelvin`
- **Created / updated:** `2026-12-26`

## 1. Edge hypothesis
Short-horizon mean reversion: when a liquid FX pair is stretched far from its
recent average, it tends to move back toward that average over the next days.
Candidate payers: liquidity providers earning compensation for absorbing
short-term order-flow/overreaction; range-bound central-bank-era FX behaviour.
The TSMOM `v0` quintile diagnostic (Q1 positive, Q5 negative on D1 L=100/200)
motivated this test, but this is a **new pre-registered hypothesis**, not a
sign-flipped momentum rule.

## 2. Universe and data
- Instruments: EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD.
- Data: MT5 Pepperstone-Demo D1 bars exported by
  `scripts/export_research_data.py` (server-day bars; NY close alignment).
- Timeframe: D1 primary.
- Splits: development 2022-01-01..2023-12-31, validation 2024-01-01..2025-12-31,
  holdout 2026-01-01..2026-12-26.
- Coverage caveat: EURUSD/GBPUSD D1 history starts late Sep/early Oct 2022;
  per-symbol results use each pair's available history; pooled aligned
  portfolio starts 2022-10-05.

## 3. Mechanical specification (screen version)
- **Signal:** rolling z-score of close versus its `N`-day simple moving average:
  `z_t = (close_t - mean(close[t-N+1..t])) / stdev(close[t-N+1..t])`.
- **Primary parameters:** `N = 20`, entry threshold `k = 2.0`,
  exit threshold `exit_z = 0.0`, maximum holding `max_hold = 10` trading days.
- **Entry:** at the **next day's open** after a close with:
  - `z_t <= -k` → long (oversold);
  - `z_t >= +k` → short (overbought);
  - only one position per pair at a time; no pyramiding.
- **Exit:** evaluated at each close while in position; exit at the **next day's
  open** when:
  - long: `z_t >= exit_z`; short: `z_t <= exit_z`; or
  - position has been held `max_hold` days.
- **No hard stop loss in v0 screen** (time/mean exit only). An EA prototype
  must add explicit risk controls before any promotion.
- **Costs (screen):** spread 1.0 pip + slippage 0.2 pips round trip, converted
  to return at entry price and deducted once per trade.
- **Neighbourhood screened (pre-registered, no holdout tuning):**
  `N ∈ {10, 20, 50}`, `k ∈ {1.5, 2.0, 2.5}`, `max_hold ∈ {5, 10, 20}`.
  Primary is `(20, 2.0, 10)`; a result is only interesting if the surrounding
  neighbourhood agrees in sign.
- **Null:** random entry days with the same direction mix and holding-period
  distribution, same cost assumption (bootstrap/permutation distribution).

## 4. Cost model and capacity
- Round-trip cost ≈ 1.2 pips (~1 bp on majors); small relative to daily moves
  but material for many short trades.
- No swap/commission/rollover in the screen; EA prototype must include them.
- Capacity ample for a USD 50k retail/demo account; mean-reversion trades can
  cluster across pairs during risk-off episodes, so correlated exposure matters.

## 5. Expected behaviour
- Frequency: modest; entries only when |z| ≥ 2 (roughly a few percent of days
  per pair), holding days.
- Expected win rate above 50% with small average winner/loser; sharp losses in
  trending/breakout regimes.
- Should perform better in range/low-trend regimes; worse in strong trends.
- Expected correlation with FVG moderate/low (different timeframe/driver), but
  both are long/short FX; verify daily P&L correlation before promotion.

## 6. Pre-registered validation plan
- Development 2022–2023; validation 2024–2025; holdout 2026 untouched for
  selection.
- Metrics: trade count, win rate, average net trade return in bps, profit
  factor, cumulative-return max DD, t-stat; equal-weight daily portfolio
  Sharpe/return/max DD; per-symbol/per-split consistency; parameter plateau
  across the pre-registered neighbourhood.
- Signal diagnostic: forward 1-day/5-day returns by z-score bucket (dev+val).
- Null: random-entry matched holding-period test.
- Robustness: neighbouring N/k/max_hold positive; cost stress; exclude best
  trades/days; EA real-tick re-test if screen survives.

## 7. Kill criteria
- Validation expectancy ≤ 0 after costs for primary and no positive plateau in
  the neighbourhood.
- Positive only in one symbol, one year/regime, or disappears when costs are
  stressed ×1.5–2.
- No statistical evidence versus random-entry null.
- Fails EA Strategy Tester real-tick gates or demo-forward gates.

## 8. Decision log

| Date | Version | Change | Result / evidence | Decision |
|---|---|---|---|---|
| 2026-12-26 | v0 | Initial canvas + screen script | Primary dev -8.6bps, val +13.7bps (t=1.29, PF 1.31), holdout +8.3bps (t=0.65); pooled +4.7bps (t=0.63); null p=0.153; grid 24/27 val positive but only 1/27 dev+val+holdout positive; short side +12.9bps all vs long -5.4bps | Archived (screen reject: not robust/significant) |
