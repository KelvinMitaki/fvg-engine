# Strategy Hypothesis Canvas — pairs-v0

- **ID / version:** `pairs-v0`
- **Status:** `researching`
- **Owner:** `kelvin`
- **Created / updated:** `2026-12-26`

## 1. Edge hypothesis
Cross-pair relative value: classic currency crosses built from the FX7 pairs
fluctuate around a slowly moving relationship; when a cross is stretched far
from its recent average, it tends to revert. Candidate payers: temporary
order-flow/liquidity imbalances between related currencies and mean-reverting
cross rates (EURGBP, AUDNZD, EURCHF).

## 2. Universe and data
- Instruments: derived crosses from the existing FX7 D1 bars (no new data):
  - **EURGBP** = EURUSD / GBPUSD → legs: long EURUSD (+1), short GBPUSD (−1);
  - **AUDNZD** = AUDUSD / NZDUSD → legs: long AUDUSD (+1), short NZDUSD (−1);
  - **EURCHF** = EURUSD × USDCHF → legs: long EURUSD (+1), long USDCHF (+1).
- Data: MT5 Pepperstone-Demo D1 bars, aligned on dates present for all pairs.
  Coverage caveat: EURUSD/GBPUSD start late Sep/early Oct 2022; aligned panel
  starts 2022-10-05.
- Splits: development 2022-01-01..2023-12-31, validation 2024-01-01..2025-12-31,
  holdout 2026-01-01..2026-12-26.

## 3. Mechanical specification (screen version)
- **Spread:** `s_t = Σ sign_k × ln(close_k,t)` where `sign_k` is +1/−1 from
  the cross definition above. Hedge ratio fixed at 1 (no regression estimate).
- **Signal:** rolling z-score of `s_t` versus its `N`-day mean and stdev.
  - `z <= -k` → long the spread (buy the first currency vs the second);
  - `z >= +k` → short the spread.
- **Primary parameters:** `N = 20`, `k = 2.0`, `exit_z = 0.0`,
  `max_hold = 10` trading days.
- **Execution:** enter at the **next day’s open**; exit at the next day’s open
  when the z-score crosses 0 or after `max_hold` days. One position per spread
  at a time; spreads trade independently.
- **Weights:** each spread position puts 0.5 weight on each leg with signs
  `0.5 × direction × sign_k` (gross exposure 1.0, currency-neutral cross).
- **Costs (screen):** spread 1.0 pip + slippage 0.2 pips per unit notional
  traded on each leg, at entry and exit; no swap/commission.
- **Pre-registered neighbourhood:** `N ∈ {20, 60}`, `k ∈ {1.5, 2.0}`,
  `max_hold ∈ {10, 20}` (8 variants); primary is `(20, 2.0, 10)`.
- **Null:** random entry days matched for trade count, direction and holding
  period on the same spread panel.

## 4. Cost model and capacity
- Two legs per spread → roughly 2× the cost of a single-pair trade; cost drag
  is a major risk for z-score thresholds that trade often.
- No swap/carry; no commission in screen; EA prototype must include them.
- Capacity fine for USD 50k; legs are liquid majors.

## 5. Expected behaviour
- Frequency: moderate; |z| ≥ 2 should be infrequent, holding up to 10 days.
- Win rate above 50% with small winners/losers; depends on cross stability.
- Should work better in range/risk-neutral regimes; hurt when a cross trends
  (e.g. EURCHF policy regime shifts, AUDNZD commodity/rate divergence).
- Expected low correlation with FVG (intraday, single-pair); may overlap with
  FX directional risk but cross structure is currency-neutral.

## 6. Pre-registered validation plan
- Development 2022–2023; validation 2024–2025; holdout 2026 untouched for
  selection.
- Metrics: pooled/per-spread trade stats (n, win rate, expectancy bps, PF,
  max DD, t-stat), equal-weight daily portfolio Sharpe/ann return/max DD,
  z-score bucket forward spread return diagnostic.
- Neighbourhood: 8 pre-registered variants; require consistent sign across
  neighbours and splits.
- Robustness: cost stress ×1.5–2, spread-level consistency, EA real-tick
  re-test if screen survives.

## 7. Kill criteria
- Validation expectancy ≤ 0 after costs for primary, or no positive plateau in
  the neighbourhood.
- Positive only in one spread/one year, or disappears under cost stress.
- No statistical evidence versus random-entry null.
- Fails EA Strategy Tester real-tick or demo-forward gates.

## 8. Decision log

| Date | Version | Change | Result / evidence | Decision |
|---|---|---|---|---|
| 2026-12-26 | v0 | Initial canvas + screen script | Primary dev +6.8bps, val -4.5bps (t=-0.93, PF 0.75), holdout +8.4bps (t=1.16); n=121 total; null p=0.106; grid 5/8 val positive but 2/8 positive all splits | Archived (screen reject: small sample, no robust edge) |
