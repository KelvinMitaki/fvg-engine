# Strategy Hypothesis Canvas — xsmom-v0

- **ID / version:** `xsmom-v0`
- **Status:** `researching`
- **Owner:** `kelvin`
- **Created / updated:** `2026-12-26`

## 1. Edge hypothesis
Cross-sectional currency momentum: over the next days/weeks, currencies that
have recently been relatively strong against USD tend to keep outperforming
the weakest currencies, and vice versa. Candidate payers: slow information
diffusion, herding/flow continuation, and currency-factor trends. Unlike
time-series momentum (`tsmom-v0`, screened out), this is **relative** strength
across currencies with USD exposure largely hedged out.

## 2. Universe and data
- Instruments: 7 USD pairs from the FX profile:
  - foreign currency vs USD: EUR (EURUSD), GBP (GBPUSD), NZD (NZDUSD),
    AUD (AUDUSD) — foreign value = pair price;
  - USD vs foreign currency: CAD (USDCAD), JPY (USDJPY), CHF (USDCHF) —
    foreign value = 1 / pair price.
- Data: MT5 Pepperstone-Demo D1 bars exported by
  `scripts/export_research_data.py`.
- Timeframe: D1; aligned on dates present for all 7 pairs.
  Coverage caveat: EURUSD/GBPUSD start late Sep/early Oct 2022, so the aligned
  currency panel starts 2022-10-05.
- Splits: development 2022-01-01..2023-12-31, validation 2024-01-01..2025-12-31,
  holdout 2026-01-01..2026-12-26.

## 3. Mechanical specification (screen version)
- For each currency `c`, build its USD value from the daily pair close/open:
  `value_c = price` for XXXUSD pairs, `1/price` for USDXXX pairs.
- **Signal at close t:** `mom_c = value_c[t] / value_c[t-L] - 1`.
  Rank the 7 currencies by `mom_c` descending.
- **Portfolio:** go long the top `legs` currencies, short the bottom `legs`
  currencies. Total long weight = +0.5, total short weight = -0.5, equally
  split within each side (dollar-neutral, gross exposure 1.0).
  - Primary: `legs = 1` → +0.5 top currency, -0.5 bottom currency.
- **Execution:** rebalance at the **next day’s open**; hold until the following
  day’s open (daily rebalance). Returns use open-to-open changes in currency
  USD value.
- **Signal example:** if EUR is the strongest and NZD the weakest over the past
  60 days, long 0.5 EUR vs USD (EURUSD) and short 0.5 NZD vs USD (NZDUSD);
  equal foreign-currency notional means the USD legs largely offset.
- **Costs (screen):** spread 1.0 pip + slippage 0.2 pips per unit notional
  traded, converted to return at the pair open price:
  `cost_c = |Δweight_c| × (spread + slippage) × pip / price_pair`.
  No swap/commission in the screen.
- **Primary parameters:** `L = 60`, `legs = 1`, daily rebalance.
- **Pre-registered neighbourhood:** `L ∈ {20, 60, 120}` × `legs ∈ {1, 2}`
  (6 variants); no holdout tuning.
- **Null:** randomly permute the currency ranks each day (preserves the number
  of long/short legs and turnover pattern, destroys cross-sectional alignment).

## 4. Cost model and capacity
- Round-trip cost per leg ≈ 1.2 pips (~1 bp per leg); total portfolio cost
  depends on turnover and number of legs.
- No carry/rate differential; this is pure relative price momentum.
- Capacity ample for USD 50k; currency legs use liquid majors; correlated legs
  and simultaneous ranking changes across pairs should be tracked.

## 5. Expected behaviour
- Frequency: daily rebalancing, but weights change only when ranks change;
  holding periods can last weeks.
- Expect low-to-moderate turnover; should be low correlation with FVG (slower,
  cross-sectional, dollar-neutral).
- Should perform in trending/dispersion regimes; whipsaw in ranges.
- May have drawdowns in sudden USD risk-off/risk-on reversals.

## 6. Pre-registered validation plan
- Development 2022–2023; validation 2024–2025; holdout 2026 untouched for
  selection.
- Metrics: daily mean return bps, t-stat, annualised Sharpe, max DD, hit rate,
  turnover, gross vs net cost drag; per-split and per-leg (long vs short)
  contributions.
- Signal diagnostic: average cross-sectional rank IC between `mom` and
  forward 1-day/5-day currency returns, per split.
- Neighbourhood: `L {20,60,120}` × `legs {1,2}`; require consistent sign across
  neighbours and splits.
- Null: random rank permutation distribution (mean daily return p-value).
- Robustness: cost stress, removing best days/trades, EA real-tick re-test if
  screen survives.

## 7. Kill criteria
- Validation expectancy ≤ 0 after costs for primary, or no positive plateau in
  the neighbourhood.
- Positive only in one leg/one year/one currency or disappears under cost
  stress ×1.5–2.
- No statistical evidence versus rank-permutation null.
- Fails EA Strategy Tester real-tick gates or demo-forward gates.

## 8. Decision log

| Date | Version | Change | Result / evidence | Decision |
|---|---|---|---|---|
| 2026-12-26 | v0 | Initial canvas + screen script | Primary L60/legs1: dev -0.24bps, val -2.22bps (t=-1.76, Sharpe -1.23), holdout +1.24bps (t=0.78); rank IC dev+val -0.014/-0.020; 0/6 neighbourhood cells positive validation; 0/6 positive all splits | Archived (screen reject) |
