# Strategy Hypothesis Canvas — carry-v0

- **ID / version:** `carry-v0`
- **Status:** `researching`
- **Owner:** `kelvin`
- **Created / updated:** `2026-12-26`

## 1. Edge hypothesis
Currency carry: higher-interest-rate currencies tend to outperform
lower-interest-rate currencies because holders earn the interest differential
(and, in risk-on regimes, high-yield currencies also appreciate). Candidate
payers: investors demanding compensation for bearing currency/risk-off risk;
central-bank policy differentials.

## 2. Universe and data
- Instruments: all 8 currencies vs USD: USD plus EUR, GBP, CAD, JPY, CHF, NZD,
  AUD from the FX7 pairs.
- FX data: MT5 Pepperstone-Demo D1 bars, aligned on dates present for all
  pairs (panel starts 2022-10-05 due to EURUSD/GBPUSD history).
- Rates: **BIS central bank policy rates (daily)** filtered to US, euro area,
  UK, Canada, Japan, Switzerland, New Zealand, Australia via
  `scripts/export_policy_rates.py`
  (source: `https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip`).
  Forward-fill latest known rate; use prior day's rate for signals/accrual to
  avoid lookahead. No 3-month interbank rates/broker swap history used —
  policy-rate differential is a proxy for carry.
- Splits: development 2022-01-01..2023-12-31, validation 2024-01-01..2025-12-31,
  holdout 2026-01-01..2026-12-26.

## 3. Mechanical specification (screen version)
- **Signal:** rank all 8 currencies by the latest policy rate as of the prior
  close. Long top `legs` currencies, short bottom `legs` currencies.
  Total long weight = +0.5, total short weight = −0.5; equal split within legs.
  USD weight is implicit in the USD pairs (only non-USD currencies are traded).
  Example: if USD and GBP are highest and JPY/CHF lowest, long USD vs shorts
  in JPY/CHF implemented via USDJPY/USDCHF; if AUD is highest and EUR lowest,
  long AUDUSD / short EURUSD.
- **Rebalance:** primary monthly — at the first trading day of a new calendar
  month, at the open, using prior-close rates; weights held until next month's
  rebalance.
- **P&L components (daily):**
  - spot: open-to-open change in currency USD value weighted by current weights;
  - carry: `Σ w_c × (rate_c − rate_USD)/100 × calendar_days / 365`, using rates
    known as of the prior close (USD leg implicit);
  - costs: spread 1.0 + slippage 0.2 pips per unit notional traded at
    rebalance, converted at pair open price.
- **Primary parameters:** monthly rebalance, `legs = 1`.
- **Pre-registered neighbourhood:** `freq ∈ {monthly, weekly}` × `legs ∈ {1, 2}`
  (4 variants); no holdout tuning.
- **Null:** randomly permute the currency rate ranks at each rebalance,
  preserving leg count and weight structure; same costs.

## 4. Cost model and capacity
- Monthly rebalance → low turnover; spread cost small relative to annual carry.
- No commission/swap execution modelling; policy rates are a proxy, not actual
  broker swap rates. Broker swap/rollover must be verified on demo before any
  EA promotion.
- Capacity ample for USD 50k; all legs are liquid majors.

## 5. Expected behaviour
- Low turnover, holding weeks/months; returns dominated by carry accrual plus
  spot moves.
- Should do well when rate differentials are stable and risk appetite is
  normal; suffer in risk-off unwinds (high-yield currencies drop) and when
  rate expectations shift.
- Expected low correlation with intraday FVG, but correlated with USD/global
  risk factors; check against existing portfolio.

## 6. Pre-registered validation plan
- Development 2022–2023; validation 2024–2025; holdout 2026 untouched for
  selection.
- Metrics: daily net return bps decomposed into spot/carry/cost, t-stat,
  annualised Sharpe, ann return, max DD, hit rate, turnover, per-split; carry
  yield and average long/short rate differential.
- Neighbourhood: 4 variants; require consistent sign across variants/splits.
- Null: rank-permutation distribution (mean daily return p-value).
- Robustness: cost stress ×1.5–2; alternative rate source (3m interbank) later;
  EA real-tick/demo swap verification if screen survives.

## 7. Kill criteria
- Validation expectancy ≤ 0 after costs for primary, or no positive plateau.
- Positive only in one period/one leg/one currency, or disappears after cost
  stress.
- No statistical evidence versus rank-permutation null.
- Fails EA Strategy Tester/demo-forward gates, or broker swap data contradicts
  the policy-rate proxy materially.

## 8. Decision log

| Date | Version | Change | Result / evidence | Decision |
|---|---|---|---|---|
| 2026-12-26 | v0 | Initial canvas + rate export + screen script | Primary monthly/legs1: all +0.67bps/day (carry +0.91, spot -0.22, cost 0.01), t=0.76, Sharpe 0.37; dev/val/holdout all positive (val t=0.27); null p=0.113; grid 4/4 positive all splits; cost stress unchanged | Parked (needs actual broker swap data; not promoted) |
