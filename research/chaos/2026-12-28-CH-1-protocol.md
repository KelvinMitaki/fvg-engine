# CH-1 — Chaos Theory & Nonlinear Dynamics Diagnostic (pre-registration)

Status: **pre-registered**; Level 1 runs now; Level 2 gated on Level 1.
New separate folder/pillar `research/chaos/`; frozen PV-1b lockbox and archived
files untouched.

## 1. Question / hypothesis

Do FX7 and NQ return trajectories contain genuine low-dimensional chaotic /
nonlinear trajectory structure beyond ordinary volatility clustering, or do
they behave like noise + clustering volatility?

- **H1:** RQA recurrence/determinism/laminarity, correlation dimension (D2),
  and largest Lyapunov exponent (LLE) differ from IAAFT surrogates (which
  preserve exact marginal distribution and linear autocorrelation).
- **H0:** Any raw-return deviation from IAAFT surrogates is explained by
  volatility clustering; in volatility-standardized returns no nonlinear
  trajectory structure survives.
- Low prior / diagnostic only; no PnL/trading claim.

## 2. Data and series

- **FX7:** `data/research/multi_resolution_mr3/panel15m.csv.gz` trading-time
  complete NY 15m intervals (2020-01..2026-12), per pair:
  `ret15` bps. 1h return = non-overlapping sum of 4 consecutive 15m `ret15`
  rows (trading-time), date = date of 4th interval.
- **NQ:** `data/research/futures_hf/csv/NQ_1m.csv.gz`, 2020-01-01..2026-10-20
  (available through end of data): build 15m trading-time panel with NY-aligned
  buckets requiring 15 consecutive 1m bars (same as FUT-1 `build_panel`),
  15m return bps; 1h = non-overlapping sum of 4 consecutive 15m rows.
- **Splits:** dev 2020–2023; val 2024–2025; legacy 2026 (through available
  end; NQ 2026 partial reported).
- **Series types:**
  - `raw`: returns as above.
  - `volstd`: causal `r_t / sigma_t` where `sigma_t` = sample standard
    deviation of the trailing 60 same-timeframe returns ending t-1 (current
    excluded; floor 1e-8); requires 60 prior returns.
- Note: NQ 2026 has less data than FX; block counts reported.

## 3. Fixed blocks / method grid (small pre-registered grid)

- Timeframes: `15m`, `1h`; series types: `raw`, `volstd`.
- **Blocks:** fixed length N=256 consecutive returns. Per symbol × timeframe ×
  split: K=4 non-overlapping blocks from equal consecutive segments of the
  split's valid index range (same block starts for raw and volstd; blocks
  require finite volstd). If a segment has <256 rows, no block from it.
- **Block normalization:** subtract block mean, divide by sample std; zero-std
  blocks skipped.
- **Takens embedding:** dimension m=3, delay τ=1 (embedded points N_e=254).
- **RQA:** Euclidean distance on embedded points; fixed recurrence threshold
  ε=1.0 (dimensionless z-scored block); Theiler window=10 (exclude pairs
  |i-j|<=10); line minimum=2.
  - `RR` = recurrent eligible pairs / eligible pairs.
  - `DET` = sum lengths of diagonal recurrence lines >=2 / total recurrence
    points.
  - `LAM` = sum lengths of vertical recurrence lines >=2 / total recurrence
    points (computed via symmetry).
- **Correlation dimension `D2`:** Grassberger–Procaccia correlation integral
  C(r) at fixed radii r ∈ {0.5, 0.75, 1.0, 1.5, 2.0, 3.0}; OLS slope of
  log C(r) vs log r using radii with C(r)>0 (require ≥3 radii). Same pairwise
  distances as RQA.
- **Largest Lyapunov exponent `LLE`:** Rosenstein nearest-neighbor trajectory
  divergence: nearest neighbor for each embedded point excluding |i-j|<=10;
  average log distance over k=1..20 valid pairs; OLS slope of mean log distance
  vs k (k=1..20). Same embedding.
- **IAAFT surrogates:** R=19 independent IAAFT surrogates per block, 20
  iterations, preserving exact sorted return values and Fourier power
  spectrum; deterministic RNG seed `20261228` (global sequential block order).
  Same metrics computed identically for observed and each surrogate.

## 4. Level 1 evaluation / gate

- Per block/metric: observed value; surrogate mean/SD; block z =
  (obs − surrogate mean)/surrogate SD (if SD=0 use 1e-12 floor).
- **Primary family (40 tests):** market group ∈ {FX7 pooled, NQ} × timeframe
  ∈ {15m,1h} × series_type ∈ {raw, volstd} × metric ∈ {RR,DET,LAM,D2,LLE}.
  For each cell, combine all blocks (FX7 pooled: 7 pairs × K4 × 3 splits =84;
  NQ: K4 × 3 splits =12, actual available blocks reported) using mean block z.
  Null distribution = 2000 random draws selecting one surrogate per block
  uniformly and computing mean standardized surrogate z; two-sided empirical
  p = (1 + #{|null mean| >= |observed mean|})/(2000+1). BH-FDR across 40 tests.
- **Split and per-symbol stability:** report mean z/delta per split
  (dev/val/legacy) and per symbol (all 7 FX pairs + NQ); sign counts.
- **Level 1 "genuine beyond volatility clustering" gate:** at least one
  `volstd` cell passes BH-FDR q<0.05, has same sign of mean z in dev, val and
  legacy, and for FX7 ≥6/7 pairs same sign (NQ: all available splits same sign).
  Raw-only significant cells are reported but attributed to volatility
  clustering / non-validation. If no volstd cell passes, Level 1 is negative
  and Level 2 does not run.
- Full block/surrogate/aggregate tables saved; honest full-grid reporting.
- No Level 3 / PnL / trading rules in CH-1 unless a later Level 2 (not part of
  this diagnostic) shows real incremental OOS prediction.

## 5. Level 2 (gated)

Only if Level 1 gate passes: test whether causal rolling RQA/LLE features
(trailing window 256, causal; top surviving metric(s)) add out-of-sample
directional or volatility/overshoot prediction beyond existing HAR4 + Wavelets
(`all8e`) baseline on FX7/NQ CE-2/OS-1 event datasets, dev/val/legacy +
expanding walk-forward, cluster inference, full-grid reporting. Do not run if
Level 1 fails.
