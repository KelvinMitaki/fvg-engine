# Strategy Hypothesis Canvas — tsmom-v0

- **ID / version:** `tsmom-v0`
- **Status:** `researching`
- **Owner:** `kelvin`
- **Created / updated:** `2026-12-26`

## 1. Edge hypothesis
Time-series momentum: instruments that have risen over the past L periods tend
to outperform over the next period (and vice versa). Candidate payers:
slow information diffusion, herding/underreaction, and currency risk-premia
trends. The effect is documented across asset classes and decades but may be
weak/regime-dependent on a 7-pair USD-heavy FX basket.

## 2. Universe and data
- Instruments: EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD.
- Data: MT5 Pepperstone-Demo bars exported by `scripts/export_research_data.py`
  (server + NY timestamps).
- Timeframes: D1 primary; H4 robustness (6 bars/day).
- Splits: development 2022-01-01..2023-12-31, validation 2024-01-01..2025-12-31,
  holdout 2026-01-01..2026-12-26.

## 3. Mechanical specification (screen version)
- **Signal:** at the close of bar `t`, `past_return = close[t] / close[t-L] - 1`.
  Long if `past_return > 0`, short if `< 0`, flat if `= 0`.
- **Entry:** at the next bar close (or next-bar open in the EA prototype);
  screen uses close-to-close returns for simplicity.
- **Exit / rebalance:** rebalance daily (D1) / every 6 bars (H4) to the current
  sign; hold until sign flips.
- **Sizing (screen):** equal-weight across the 7 pairs for the pooled portfolio
  (each pair ±1 unit notional); per-pair results also reported. EA prototype
  will test volatility-scaled sizing.
- **Lookbacks screened:** D1: 20 / 55 / 100 / 200 days; H4: 30 / 60 / 120 / 240
  bars (5 / 10 / 20 / 40 days).
- **Costs (screen):** 1.0 pip bid-ask spread charged as half-spread per unit
  position change (a full +1 → -1 flip costs 1.0 pip), converted with each
  pair's pip size and price (no swap, no commission).
- **Null:** random sign / permutation of signal signs with the same long
  fraction; compare mean daily return distribution.

## 4. Cost model and capacity
- Seed round-trip cost: 1.0 pip per position change on FX majors (validate
  against demo spreads; JPY pip = 0.01, others 0.0001).
- Low turnover at 20–200 day lookbacks, so spread should be a small share of
  gross edge; swap/rollover omitted from the screen and must be added in the EA.
- Capacity ample for a USD 50k demo/retail account.

## 5. Expected behaviour
- Frequency: low-to-moderate; positions persist for days/weeks.
- Expect modest Sharpe (single-market trend is weak); portfolio breadth across
  7 correlated pairs helps less than across asset classes.
- Should perform better in trending/high-dispersion regimes; whipsaw in ranges.
- Expected low correlation with intraday FVG (different timeframe/driver).

## 6. Pre-registered validation plan
- Development: 2022–2023; validation: 2024–2025; holdout: 2026.
- Metrics: annualised Sharpe, mean daily return, t-stat, max DD, hit rate,
  turnover, cost drag; per-pair and per-split.
- Null: sign permutation (1000 draws) and random-entry matched holding period.
- Robustness: neighbouring lookbacks positive; sign/size monotonicity;
  cost ×2; H4 vs D1 consistency.

## 7. Kill criteria
- No positive cost-adjusted expectancy on validation for any robust lookback
  plateau (neighbouring lookbacks all ≤ 0).
- Positive result exists only in one symbol or one year, or disappears at 2×
  cost.
- Fails statistical gate once implemented in EA/Tester with real-tick data.

## 8. Decision log

| Date | Version | Change | Result / evidence | Decision |
|---|---|---|---|---|
| 2026-12-26 | v0 | Initial canvas + screen script | D1 val Sharpe: L20 -0.14, L55 -0.34, L100 -0.74, L200 +0.18; H4 val all negative; D1 L100/200 quintiles show reversal (Q1>Q5); null p(L100)=0.996 | Archived (screen reject) |
