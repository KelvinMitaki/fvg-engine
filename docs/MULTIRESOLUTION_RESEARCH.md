# Multi-Resolution & Nonlinear Discovery Research Pillar

Date: 2026-12-27
Status: active separate research pillar (not a trading-strategy branch of the FVG backlog).

## Mission

Determine whether combining information across temporal resolutions reveals
predictive/structural information beyond what individual resolutions contain —
with rigorous baselines, out-of-sample/walk-forward validation, multiple-testing
controls, an untouched holdout and realistic execution-cost checks.

The question is **incremental information**, not "generate many timeframes and
pick the best backtest."

## Research questions

1. Does information at one resolution predict subsequent behaviour at another
   (tick/seconds → minutes → hours → days)?
2. Do multi-resolution combinations improve out-of-sample predictions/regimes
   beyond single-resolution models (ablation / incremental R² / conditional
   dependence / information-theoretic measures)?
3. Which relationships are (a) statistically detectable, (b) improve
   predictions, (c) stable across periods/instruments/regimes, and (d) plausibly
   tradable after costs? These are separate gates.
4. Do relationships change with time of day, weekday, volatility regime or
   market conditions?
5. Where do trade-level / order-book data (exchange-traded futures/equities,
   or real FX quote feeds) reveal structure absent from bar/price data?

## Mathematical/computational methods to investigate

- **Multi-scale volatility/return models:** HAR-style heterogeneous
  autoregression across 1m/5m/15m/1h/4h/D1 scales; ablate single-scale features.
- **Wavelet analysis:** MODWT/DWT scale decomposition of returns, volatility
  and energy; cross-scale lead-lag; phase-randomised surrogates.
- **Multifractal analysis:** DFA, multifractal spectrum, Hurst across scales
  and regimes; time-varying scaling exponents.
- **Information theory:** mutual information, conditional mutual information,
  transfer entropy between scales and future targets; symbolic discretisation
  with permutation/surrogate nulls.
- **Recurrence quantification analysis:** recurrence rate/determinism/laminarity
  across scales; surrogate data comparison.
- **Nonlinear dependency:** distance correlation, rank/quantile dependence,
  conditional distributions, nonlinear regression/trees beyond linear corr.
- **Hidden-state / regime-transition models:** HMM/Markov-switching/change-point
  models over multi-resolution features; regime forecast evaluation.
- **Symbolic regression / evolutionary search:** constrained search over
  interpretable feature combinations with strict nested walk-forward, trial
  counting, deflated Sharpe/PBO-style controls; discovery only after clean
  baseline facts.
- **Time deformation / event-time:** tick/volume/dollar/range clocks versus
  calendar time; cross-resolution sampling.

## Experimental protocol (all experiments)

For every experiment document and log:

1. Research question and pre-registered hypothesis.
2. Mathematical method and exact definitions.
3. Data, resolutions, timestamp alignment, cleaning rules.
4. Experimental design, baselines and ablation comparisons.
5. Statistical results (effect sizes, confidence intervals, p-values with
   valid block/time-series nulls).
6. Walk-forward and untouched-holdout results.
7. Stability across periods, instruments, sessions and volatility regimes.
8. Incremental predictive information beyond existing features
   (nested-model comparison, conditional dependence, information-theoretic
   gain, ablation).
9. Practical/trading applicability and cost sensitivity.
10. Limitations, bias sources and explicit reasons to reject.

### Split discipline

- Default main sample: 2020-2026. Dev 2020-2023; validation 2024-2025; holdout
  2026. Walk-forward expanding/rolling fits by year where relevant.
- New hypotheses are pre-registered in `research/multiresolution/registry.csv`.
- Multiple testing: record every model/target/variant; report full matrices;
  use block/day-cluster uncertainty, deflated Sharpe / FDR / trial count.
- No strategy/promotion decisions from in-sample fit; costs and capacity matter.

## Data tiers

- **Tier 0 (have):** FX7 M1/M5/M15/H1/H4/D1/W1 2020-2026; HistData FX
  EURUSD/GBPUSD ticks 2025-09..11; restricted MT5 demo tick sample (feed
  quality flagged).
- **Tier 1 (later):** exchange-traded index futures / metals (CME/COMEX or
  broker CFD) with trade-level/order-book data where available; contrast OTC
  FX quote data vs exchange trade/order-book structure.
- **Tier 2:** true FX ECN L2 feeds or paid futures tick/order-book data.

## Experimental roadmap

| ID | Question | Method | Status |
|---|---|---|---|
| MR-1 | Do multi-scale volatility/return features improve OOS forecasts beyond single-scale models? | HAR-style linear nested models; ablation; incremental R²/MSE/day-cluster DM; dev/val/holdout + yearly | running/first |
| MR-2 | Is incremental information nonlinear / information-theoretic beyond linear predictors? | Mutual information / conditional MI / transfer entropy across scales; permutation nulls | planned |
| MR-3 | Do wavelet/multifractal scale energies predict one another / future behaviour? | MODWT/wavelet energies, DFA, multifractal spectrum; IAAFT/phase surrogates | planned |
| MR-4 | Do multi-resolution features improve latent-regime identification? | HMM/Markov-switching/change-point models vs single-scale baselines | planned |
| MR-5 | Are there interpretable nonlinear formulas across scales? | symbolic regression / evolutionary search with nested walk-forward & trial control | planned |
| MR-6 | Does exchange trade/order-book data reveal cross-scale structure absent from OTC quotes? | futures order book/trade flow vs price bars; cross-market analysis | planned (data needed) |

## Notes

- Existing discovery notes for D1–D5 are under `research/discovery/`.
- This pillar is separate but reuses the same data discipline and evaluation
  standards (`docs/STRATEGY_RESEARCH.md`, `docs/MARKET_DISCOVERY.md`).
