# Market Discovery Programme — Charter

Date: 2026-12-27
Status: active discovery track, separate from the retired FVG/strategy backlog.

## Mission

Search for repeatable, cost-surviving statistical structure in regulated markets
(FX, indices, metals, futures) using time, price, liquidity, volume and
multi-resolution data. Treat the market as an unknown, noisy, adaptive system —
not as a chart-pattern library and not as a single "algorithm" to be guessed.

**Core question:** Which measurable statistical properties reject a
cost-adjusted random-walk/null model consistently out of sample?

## What we are not doing

- Not assuming the market is centrally "algorithmically controlled". Algorithms
  participate heavily; a single controlling algorithm is unproven and
  unfalsifiable. Study observable footprints instead.
- Not starting with FVGs, order blocks, ICT/SMC, trendlines or retail indicators.
- Not using crypto as the primary lab (regulated FX/indices/futures first).
- Not brute-forcing indicators or black-box ML on bars and picking the best
  backtest.
- Not treating a single positive bucket/cell as an edge.

## What would count as an edge

A stable, measurable conditional distribution or predictive relationship that:

1. survives realistic spread, commission, slippage and capacity constraints;
2. persists across dev/validation/holdout time blocks and multiple instruments;
3. survives multiple-testing correction and deflated Sharpe / PBO checks;
4. has an economic or structural reason to exist (scheduled flows, liquidity
   provision, order-flow imbalance, volatility regime, etc.) or is robust enough
   to be treated as an empirical anomaly worth stress-testing;
5. is implementable within our execution constraints (or explicitly classified
   as research-only if only capturable by faster infrastructure).

## Research pillars

### D1 — Intraday time-dependence and calendar structure
Session/minute-of-day/hour-of-day distributions of return, volatility, range,
volume, spread; day-of-week, week-of-month, month/quarter-end, holiday,
fixing windows, economic releases, roll/expiry. Test with block bootstrap and
time-shift nulls. Split by pair and regime.

### D2 — Multi-resolution structure
Compare data aggregated at many temporal resolutions: ticks, 2/3/5/… tick bars,
1/2/3/5/7/11-minute bars, 1/2/3/4/7/11-hour bars, daily/weekly. Ask whether
behaviour at one scale predicts/holds relationship with another scale, whether
variance scaling deviates from Brownian, and whether cross-scale signals add
information.

### D3 — Path shape and conditional transitions
Study impulses, pullbacks, consolidations and transitions in event time:
after a displacement of size X, what is the distribution of retracement
magnitude/duration? Does it depend on volatility, session, trend context,
volume/order flow? Avoid fixed candlestick patterns; use normalized path
statistics and conditional probabilities.

### D4 — Microstructure and order flow (tick/quote/L2 required)
Signed trade autocorrelation, order-flow imbalance, microprice, spread/queue
dynamics, trade-size clustering, sub-second timing, Hawkes/self-exciting
arrival processes, volume/dollar/range bars, price impact and reversion.
Test whether predictive relations survive spread/slippage.

### D5 — Cross-asset / network / information flow
Lead-lag among related instruments, transfer entropy/Granger, correlation
matrix eigenvalues vs random-matrix theory, currency/common factors,
cross-sectional residual structure. Only at horizons our execution can access.

### D6 — Nonlinear dynamics / statistical physics diagnostics
Hurst/DFA/multifractal scaling, permutation/sample entropy, recurrence
quantification, embedding/correlation dimension, Lyapunov estimates,
regime/change-point detection, surrogate-data tests. Use as diagnostics and
regime features; do not assume low-dimensional chaos.

### D7 — Computational discovery / ML
Symbolic regression, regularized/boosted models, sequence models and feature
selection on engineered event-time features; strict purged walk-forward,
embargo, block-bootstrap, deflated Sharpe/PBO, cost stress. ML is a tool, not
a substitute for a hypothesis and clean data.

## Data tiers

- **Tier 0 (have):** MT5 D1/W1/M15/M5 bars for FX7, 2020-2026 (plus early
  2022-2026 files), news snapshot.
- **Tier 1 (next):** MT5 tick/quote history via `CopyTicksRange` (depth to be
  probed); MT5 M1 bars; other regulated symbols available on the demo (US30,
  US500, US2000, XAUUSD, XAGUSD, XPTUSD).
- **Tier 2 (if Tier 1 too shallow):** Dukascopy/TrueFX/HistData FX tick data;
  CME/futures vendor data if budget allows.

## Data discipline

- UTC/server/NY timestamps explicitly tracked; DST-safe.
- Tick data stored separately (not mixed with bars); quality checks: duplicate
  timestamps, negative spreads, gaps, weekend/stale quotes, range outliers.
- Pre-register every experiment in `research/discovery/registry.csv`: ID,
  question, data, feature, null, split, cost model, decision.
- Discovery sample and final holdout separated in time and instrument; never
  tune on the holdout.
- Report effect sizes and confidence intervals, not just p-values; count every
  trial; apply FDR/deflated Sharpe/PBO where multiple variants are searched.

## First experiments

| ID | Experiment | Data | Main test |
|---|---|---|---|
| D1.1 | Intraday seasonality baseline | MT5 M5/D1 FX7 2020-2026 | minute/hour-of-day return/volatility/range vs block-shuffled null; dev/val/holdout |
| D2.1 | Multi-scale variance scaling / autocorrelation | MT5 M5/M15/D1 + later M1/ticks | variance ratio, Hurst/DFA, autocorrelation across resolutions |
| D3.1 | Displacement → retracement conditional stats | M5/M15 (later ticks) | after k×ATR impulse, distribution of retracement depth/duration; conditioning on session/volatility |
| D4.1 | Tick-history depth probe | MT5 `CopyTicksRange` | coverage by symbol/year/month; decide export plan |
| D4.2 | Order-flow/event-time baseline | tick/quote data | trade-sign autocorrelation, OFI, spread/quote dynamics, Hawkes stats |
| D5.1 | Cross-pair lead-lag / RMT | M5/D1 + later ticks | lagged cross-correlation/transfer entropy; eigenvalue spectrum |

## Immediate sequence

1. Probe MT5 tick depth (`ResearchTickProbe.mq5` -> `data/research/ticks/`).
2. Run D1.1 and D2.1 on existing bar data; write baseline memo.
3. If tick history is shallow, acquire Dukascopy/TrueFX data for EURUSD/GBPUSD
   and build the tick event-time pipeline.
4. Run D4.2 + D3.1; only then decide which hypothesis deserves an event-driven
   prototype and pre-registered strategy spec.

## Status 2026-12-27

- D1.1 baseline done: strong, stable intraday volatility/volume seasonality
  (cross-period minute-profile correlation 0.89–0.96; max abs 5m return at
  08:30 NY ≈6.1 bps, min 17:50 ≈1.1 bps). Hour 17–18 signed anomaly flagged for
  artifact audit.
- D2.1 baseline done: multi-scale variance ratios ~0.91–0.99 and Hurst-like
  slope 0.496 ≈ Brownian; 5m ACF lag1 −0.020; no strong multi-scale signal on
  bars.
- D4.1 tick probe: MT5 demo historical ticks are shallow (old windows returned
  0 even after retry; current-month ticks exist). Need external FX tick data
  (Dukascopy/TrueFX/HistData) for D4.2/D3.1.
- Notes: `research/discovery/2026-12-27-baseline-D1-D2.md`; scripts:
  `scripts/research/discovery_baseline.py`, `scripts/run_tick_probe.py`.
- M1 export (FX7, 2020–2026, 2.6M bars/pair) completed; M1 multi-scale baseline
  (`scripts/research/discovery_multiscale_m1.py`) confirms Hurst 0.4988,
  VR 0.939–0.988 across 1m–11h, 1m ACF lag1 −0.0146, strong 1440-bin intraday
  seasonality (profile corr 0.93–0.97). Flagged 18:00 NY rollover artifact
  (+1.76 bps, t=61.6) for exclusion/tick verification.
- Dukascopy tick downloader implemented (`scripts/research/dukascopy_ticks.py`);
  sample format verified; concurrent probing hit HTTP 429, so polite pacing or
  alternative tick source needed before D4.2/D3.1 tick work.
- D4.2 prototype done: polite downloader + 23h EURUSD 2025-01-02 sample
  (102,410 ticks; median spread 0.30 pips; tick ACF1 +0.215; sign ACF1 +0.09;
  N-tick VR 1.23–1.88; 1s ACF1 +0.015). Single-day quote sample only; need
  multi-day/multi-pair data. Tick pipeline script:
  `scripts/research/discovery_tick_microstructure.py`; note:
  `research/discovery/2026-12-27-D4.2-tick-pipeline.md`.
- MT5 tick export + 12-day persistence check: exporter `ResearchTickExport.mq5`
  / `export_mt5_ticks.py`, analysis `discovery_tick_persistence.py`. MT5 demo
  ticks show opposite microstructure to Dukascopy (tick ACF1 -0.20/-0.26,
  sign ACF -0.29/-0.31, VR<1, 84% zero-spread rows) → suspect synthetic/demo
  feed; D4.2 blocked on feed quality until multi-week real quote data is
  acquired. Note: `research/discovery/2026-12-27-D4.2-tick-persistence.md`.
- HistData FX tick zips acquired (EURUSD/GBPUSD 2025-09..11, 9.4M ticks, 78
  days/pair, spreads .40/.70 pips). Persistence confirmed: EURUSD tick ACF1
  +.103 (92% days), VR10 1.25 (100%); GBPUSD tick ACF1 +.045 (82%), VR10 1.14.
  D4.2b sampled tick momentum gross 0.005–0.009 bps vs spread .38–.59 bps; net
  strongly negative → real quote microstructure but not retail tradable.
  HistData scripts: `histdata_ticks.py`, `discovery_tick_histdata.py`,
  `discovery_tick_predictability.py`; note:
  `research/discovery/2026-12-27-D4.2-histdata-ticks.md`.
- D5.1 cross-asset lead-lag completed on FX7 M15 (2020–2026, 171,467 aligned
  returns): average pairwise corr -0.048/-0.029; top eigenvalue 4.33/4.45
  (strong common USD factor); raw lead-lag stable 0/294; residual 10/294 with
  |corr|≤0.025 (noise). No useful cross-asset lead-lag edge. Script:
  `discovery_cross_asset.py`; note:
  `research/discovery/2026-12-27-D5.1-cross-asset.md`.
- D3.1c path-efficiency conditioning: choppy Q1 retraces more (ret med .839,
  hit50 69.1%) than clean Q4 (.607, 58.0%), stable across periods, but gross
  fade payoff only +.004–.014R and net −.136 to −.169R in every ER quartile.
  **Impulse/path family closed.** Note:
  `research/discovery/2026-12-27-D3.1c-path-efficiency.md`.
- D1.2 time-of-day volatility/execution: dev 288-bin profile predicts OOS
  val/holdout (corr .946/.933; MAE .380 vs .620 val); cost/expected-move ratios
  range 0.85×–4.94×; strong execution/risk feature. Directional 15m rule in
  high-vol buckets gross fade only +.09/.11 bps vs cost 1.26 bps (net −1.17);
  not standalone alpha. Keep as conditioning feature. Note:
  `research/discovery/2026-12-27-D1.2-time-volatility.md`.
- Notes: `research/discovery/2026-12-27-baseline-M1-multiscale.md`.
- D3.1 path-shape baseline done on M1: 15m ≥2σ impulses (N=105,529) retrace
  median 0.703D, hit 50% retracement 63.4% within 60m, t50 median 30m, final
  mean -0.011D — stable across 2020-2026 and all 7 pairs. Pre-London retraces
  most (hit50 72.7%), late-London least (54.6%); 3σ+ impulses retrace less.
  Not yet an edge; next test fade/continuation rule with stop/costs. Note:
  `research/discovery/2026-12-27-D3.1-path-shape.md`.
- D3.1b explicit fade/continuation rule family done: 8 variants (fade vs
  continuation × target .5/.75D × stop .5/1D; H=60m; 1.2 pip round-trip cost).
  All 8 net negative (-0.148 to -0.341R); gross edge ~0 (+0.01–0.02R fade,
  negative continuation); cost drag ~0.15R because impulse stops ~6–8 pips;
  no period rescue. Rule family rejected. Note:
  `research/discovery/2026-12-27-D3.1b-impulse-strategy.md`.
- Multi-resolution pillar: `docs/MULTIRESOLUTION_RESEARCH.md`,
  `research/multiresolution/registry.csv`.
- MR-1 completed: multi-scale HAR features improve OOS volatility forecasts
  over best single scale (1h): next-15m RV val R² .6354→.6667, holdout
  .6435→.6837; next-1h RV val .6025→.6518, holdout .6380→.6986; DM t +21–23;
  every walk-forward year 2022–2026 improved. Next-15m direction R² ≈0.000;
  volatility yes, direction no. Note:
  `research/multiresolution/2026-12-27-MR-1.md`.
- MR-2 completed (information-theoretic, 999 circular-shift permutations,
  342,182 eval rows, 7 pairs): all 18 pre-specified tests p=q=.001 (Bonferroni
  .00278). Vol joint MI .2424 nats (24.2% of target entropy) vs best single
  1h .2001; increment .0423 = CMI joint3 given 1h (.0423); CMI 1m/15m/1d
  .0269/.0258/.0180. TE short-scale vol → next-1h vol | current 1h: rv15
  .0399, rv1 .0384, rv1d .0123, ret15 .0039. Return joint MI .0177 nats
  (1.6% of H) — statistically detectable at massive N but negligible; MR-1
  direction R² ~0. Stable val/holdout and all 7 symbols. Note:
  `research/multiresolution/2026-12-27-MR-2.md`.
- Panel caveat found during MR-3: MR-1/2 HAR panel dropped Mondays (Sunday
  short session gave prev_day_rv=None). MR-3 rebuilt complete 15m trading-time
  panel from M1 (1,178,730 intervals, Mondays included) for its tests.
- MR-3 completed (wavelet + multifractal): causal db4 MODWT J=10 scale
  energies add small robust OOS vol forecast gain beyond HAR: next-15m RV
  R² val .63710→.63808, holdout .63790→.63885 (DM t 5.6/5.8); next-1h RV
  val .64145→.64417, holdout .64928→.65194 (t 7.5/7.3); 7/7 symbols positive
  next-1h, every WF year 2022–26 improved. Direction no gain. Block MF-DFA
  width .2455 vs phase-randomised .0550 (t 53, 100% blocks) and shuffled
  .1707 (t 24); H2≈.496. Rolling DFA H2/width added no consistent forecast
  value (holdout t −0.16 next1h, −0.98 next1d). Note:
  `research/multiresolution/2026-12-27-MR-3.md`.
- MR-4 completed (Gaussian HMM hidden-state models): multi-scale HMM
  identifies next-1h high-vol regimes better than single-scale: dev-fit AUC
  val .8782/holdout .8572 vs single_15m .8526/.8348 and single_1d
  .7514/.7276; 7/7 symbols better; WF pooled 2022–26 AUC .8837 vs .8565
  (every year). For next-1d regimes **single_1d** HMM is best (AUC .8046/.7708;
  WF .8344 vs multi .7596; 7/7 val, 6/7 holdout). Return-augmented HMM no gain.
  HAR+posterior forecast gains negligible; WF pooled next-1h slightly worse
  (t −5.38); no directional edge. Note:
  `research/multiresolution/2026-12-27-MR-4.md`.
- MR-5 completed (constrained symbolic/evolutionary search + quadratic
  baseline): GP found no robust OOS edge beyond HAR for primary next-1h RV
  (val DM t 1.42 ns, holdout t −0.97; WF formulas unstable; return control
  failed). One simple formula `abs(lrv15 - lrv1)` improved next-15m RV
  val/holdout (R² +.0019/.0018, t4.64/3.48) but was dominated by quadratic
  HAR. Pre-specified **HAR+quadratic** nonlinear baseline verified robust
  volatility gain: next-1h RV R² val .64887→.65514, holdout .65341→.65946
  (DM t 7.62/3.98), 7/7 symbols, all WF years positive pooled t 9.44;
  next-15m/1d similar; return control negative. Note:
  `research/multiresolution/2026-12-27-MR-5.md`.
- MR-5b completed (quadratic ablation + combination): quadratic gain spread
  across correlated terms; only `sq_lrv1` is consistent single next-1h term
  (val t2.05/holdout t4.50); LOO flags `sq_lrv1h` and `lrv1h*lrv1d` as most
  non-redundant; 4-term parsimonious quad adds OOS but full quad stronger.
  **Wavelet+quadratic are complementary**: next-1h quad+wave vs quad DM t
  5.82/5.46, vs HAR R² .64626→.65439 val/.64938→.65716 holdout; 7/7 symbols
  quad+wave>quad and >HAR; WF vs HAR t10.55 / vs quad t8.21. Next-15m quad+wave
  vs quad t3.79/2.83. **Next-1d wavelet huge**: R² .54755→.58659 val,
  .65139→.68232 holdout, all WF years, pooled HAR+wave vs HAR t10.59. **HMM
  adds nothing** beyond quad/wave (val ns, holdout negative). Note:
  `research/multiresolution/2026-12-27-MR-5b-quadratic-ablation.md`.
- MR-6 completed (exchange-traded phase): MR-6A Yahoo futures bars
  (ES,NQ,YM,GC,SI,CL,6E): cost/range much lower in index/metals futures vs
  OTC FX (NQ .015 vs FX ~.4; 6E .40 similar); vol stack replication mixed
  (hourly quad next-1h holdout t5.08 but val ns/per-symbol unstable; wavelet
  next-1d val/holdout t3.20/2.64; daily wave next-day val t3.97 holdout
  t1.82 but fails next-5d; volume unreliable; unadjusted rolls). MR-6B NQ
  trade-level preview (22.9M trades, Feb-Mar 2025, roll day excluded):
  trade-flow adds no directional edge (fixed/WF DM ns/negative; decile spread
  .273 bps ≈ cost .25-.5 bps) but adds small robust **next-1m/5m volatility**
  forecast info beyond OHLCV (R² +.0034/+.0044, DM t3.22/3.98; regular session
  t5.15; expanding WF next-1m vol t3.30 p .001). No order-book/quotes; single
  symbol/2mo. Note: `research/multiresolution/2026-12-27-MR-6.md`.
