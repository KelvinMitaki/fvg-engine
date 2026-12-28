# Research Programme — Multi-Resolution, Reference-Level, Conditional-Event and Price-Path Research

Status: active programme (separate from archived strategy backlog).

## Pillars

- **MR** — Multi-resolution / cross-scale research (`research/multiresolution/`)
- **RL** — Reference-level definitions and event studies (`research/rl/`)
- **CE** — Conditional event research (`research/ce/`)
- **PP** — Forward price-path distributions and geometry (`research/pp/`)
- **PV** — Predictive validation, inference, economic/cost gates (`research/pv/`)

## Validation protocol PV-0

1. **Pre-registration before data inspection.** Each experiment is registered with
   hypothesis, primary endpoints, features, thresholds, horizons, models,
   baselines, statistical tests, trial budget and stopping rules before looking
   at the relevant outcomes.
2. **2026 is no longer a clean holdout.** All prior 2020-2026 results are
   classified as exploratory/semi-confirmatory. For new experiments:
   - development: 2020-2023;
   - validation: 2024-2025;
   - 2026: single legacy confirmation only, no iteration/selection on it;
   - nested purged/embargoed walk-forward for predictive claims;
   - leave-one-instrument-out external checks;
   - future 2027+ data is the prospective clean lockbox for frozen specs.
3. **Overlap-aware inference.** Forward horizons may overlap; use day/session
   cluster-robust standard errors, block/stationary bootstrap or permutation
   preserving serial/event clustering. Do not rely on naive row-level p-values.
4. **Multiple testing.** Pre-declared test families; BH-FDR/Bonferroni/Holm;
   report full search grid; trial counts and search-level nulls where model
   search is used.
5. **Effect sizes over p-values.** Report means/medians/quantiles, differences
   and confidence intervals; interpret economic magnitude.
6. **Evidence levels.** Confirmed/robust; Promising needing validation;
   Statistically detectable but not predictive; Predictive but not yet
   economically useful; Rejected; Inconclusive.
7. **Data separation.** OTC FX broker/quote data, exchange trades, quotes and
   order-book/depth are distinct evidence tiers; never mix them.
8. **Timezone/session discipline.** Use `America/New_York` via `zoneinfo`
   (DST-aware); no fixed UTC offsets. Features must use only information
   available at decision time; bars must be fully formed.
9. **Costs/economic gate.** Level 1 statistical structure ≠ Level 2 predictive
   value ≠ Level 3 economic/trading value. No strategy promotion without
   realistic costs/slippage/delays.

## Reference-level conventions (pre-registered for RL-1)

- **FX session date D (NY time):** starts 17:00 NY on the previous calendar day
  and ends 16:59 NY on D.
- **Session partition (NY):** Asian 17:00 previous day–00:59 D; London
  01:00–07:59 D; New York 08:00–16:59 D.
- **FX day D:** all three sessions of session date D (17:00 prev–16:59 D).
- **FX week:** session dates Monday–Friday; **FX month:** session dates in the
  calendar month.
- **Reference level availability:** only after the source session/day/week/
  month is complete; no future data in level construction.
- **Primary penetration definition:** first completed M1 close strictly beyond
  the level in the active window (side: above high/open/close or below
  low/open/close), with previous M1 close not beyond the level (crossing, not
  already-beyond persistence). Threshold 0 primary; depth recorded continuously
  and normalized by ATR60. Sensitivity thresholds are pre-specified secondary
  analyses.
- **Active windows (pre-registered):**
  - Asian session high/low: 01:00–16:59 NY same session date (London + NY).
  - London session high/low: 08:00 NY same date through 00:59 NY next date.
  - New York session high/low: 17:00 NY same date through 07:59 NY next date.
  - Previous FX day levels: full next FX day.
  - Previous FX week levels: full current FX week.
  - Previous FX month levels: full current FX month.
  - Opening prices: active after the first completed bar of the period.
- **Outcome horizons:** 1, 5, 15, 30, 60, 120 observed M1 bars (trading-time);
  horizons crossing a >240-minute gap are marked invalid for that horizon.
- **Outcome set:** directional final return, MFE (penetration direction), MAE
  (adverse/reversal direction), returned-inside probability and time, path
  efficiency, consolidation fraction, reached-opposite-range probability where
  a paired range exists. Full distributions/thresholds/quantiles reported, not
  only binary reversal/continuation.

## Registry schema

Shared columns: `id, pillar, status, question, hypothesis, data, feature_or_test,
target, baselines, splits, stats, cost_model, decision, updated, notes`.

## Completed experiments

- **RL-1 / PP-1 (2026-12-27):** FX7 M1 2020-2026 point-in-time reference-level
  event study (129,381 events + 129,381 matched controls; 19 level categories;
  1/5/15/30/60/120m full path metrics). Primary h=60 event vs matched control:
  fret −0.685 bps (z −12.81), MAE +1.385 bps (z 22.72), return-inside +6.6pp
  (z 35.88), consolidation −1.6pp, smaller MFE +0.59 bps; stable across
  dev/val/legacy and all 7 pairs. Strong level-category heterogeneity (open/
  close levels strongest; session highs/lows weaker directional). Level 1
  statistical structure confirmed; Level 2/3 pending CE-1/PV-1. Note:
  `research/rl/2026-12-27-RL-1.md`; data `data/research/rl/rl1/`.

- **PP-2 (2026-12-27):** Multi-resolution event-path decomposition on frozen
  RL-1 events (129,378 events × event-anchored M1/M5/M15/M30/H1/H4; 480m
  window). Apparent reversal probability depends strongly on resolution and
  definition (primary R60_1.0 at 480m: M1 .825 → H4 .385; median H4 lag 199m;
  definitions at 480m range .622–.997 with low κ). Hidden M1 structure rises
  sharply in coarse bars: opposing M1 leg bars .109 M5 → .968 H4; H4
  counter-direction bars contain median 13.5 opposing M1 legs. Descriptive
  only; pre-reversal prediction/CE-1 next. Note: `research/pp/2026-12-27-PP-2.md`;
  data `data/research/pp/pp2/`.

- **PP-2C (2026-12-27):** Causal pre-event multi-scale context + early snapshot
  (15/30/60m) path/leg structure predicting future primary reversal after
  snapshot by 240m for M1/H1/H4 labels (128,931 events; OLS linear probability;
  dev→val/legacy + expanding WF 2022-26). M1 snapshot30 val AUC base .7458 →
  context_all .7556 → +early price .7816 → +early structure .7829; coarse
  context added ΔAUC +.0061 (DM t12.17), early price ΔAUC +.0261 (t17.18),
  early DC structure only +.0013/ΔBrier+.0007 (t5.38; legacy ΔAUC −.0001).
  WF pooled: base+fine .7519 → context_all .7616 → +early price .7841 →
  +structure .7848 (ΔAUC+.0007). H1/H4 labels similarly predictable from early
  M1 price path; structure adds ~0. No PnL/cost. Note:
  `research/pp/2026-12-27-PP-2C.md`; data `data/research/pp/pp2c/`.

- **CE-1 (2026-12-27):** Pre-event conditional context families (seasonal,
  economic-calendar timing windows, market conditions, penetration/confluence)
  added to PP-2C `context_all`; 128,931 frozen RL-1 events; primary target
  future primary reversal R60_1.0 by 240m at M1; secondary H1/H4/retin_60;
  dev→val/legacy + expanding WF 2022–26; OLS linear probability, pair-day
  cluster DM, BH-FDR. Combined CE: M1 val AUC .7675→.7703 (ΔAUC +.0028,
  ΔBrier +.0015, t6.57), legacy .7672→.7733 (+.0062/+.0033, t7.10), WF pooled
  AUC .7730→.7770 (ΔAUC +.0040, t9.90). Penetration/confluence and market
  condition families robust; econ timing small (legacy p≈.05); seasonal near
  zero/WF negative. Directionally positive across H1/H4/retin60; Brier improved
  7/7 pairs val+legacy (AUC 3/7 val, 7/7 legacy). Calendar timing/importance
  only (no surprises); market distance features replaced pre-final due to
  collinearity with baseline range (documented); trailing-only event clustering.
  Small incremental predictive value only; no PnL/cost. Note:
  `research/ce/2026-12-27-CE-1.md`; data `data/research/ce/ce1/`.

- **PP-2D (2026-12-27):** Limited tick-resolution forward-path pilot (HistData
  bid/ask quotes, EURUSD/GBPUSD Sep–Nov 2025 only; 1,303 frozen RL-1 events +
  1,334 controls; 1,270 event / 1,321 control valid-240 sample; 156 pair-day
  clusters; timestamps NY-local aligned shift0; anchor basis median .17 bps;
  spread median .54 bps, spread/R60 .058). Primary A tick vs frozen PP-2 M1
  (240m): reversal R60_1.0 prob .6354 vs .6157 (diff +.0197, p.082 q.109 ns);
  detection lag among 733 dual reversals mean −5.21 min (p.017 q.034), median
  −1.96 min, 86.1% earlier; max favourable excursion 10.99 vs 10.05 bps (+.94,
  z5.66 q<1e-7); max adverse +.14 ns; tick-only transient 5.83%, M1-only
  3.86%. Primary B tick event-control 60m: returned-inside +10.2pp (q<1e-6),
  fret −.60 bps (p.15), MFE +.16 ns, MAE +.61 (p.072). Secondary: earlier lag
  at 60/480; max_fav_480 +.93 bps (z7.9); threshold definitions mostly
  positive; conservative adverse quote incidence same; event-control 240m
  return-inside +7.0pp but R60 mismatch (event 13.79 vs control 11.08 bps)
  invalidates clean reversal-threshold comparison. Limited exploratory Level 1
  pilot (2 pairs, 3 months, 2025 not holdout); no OOS/predictive/PnL claim.
  Note: `research/pp/2026-12-27-PP-2D.md`; data `data/research/pp/pp2d/`.

- **RL-2A (2026-12-27):** Penetration-threshold sensitivity on frozen RL-1
  reference-level universe (129,381 D0 events; D1 close_2bps 125,374; D2
  close_5bps 118,134; D3 close_1atr 127,493; identical matching/outcomes).
  Primary h60 MAE event-control diff +1.385/+1.573/+1.734/+1.472 bps and
  return-inside +6.65/+9.96/+9.48/+8.77pp across D0/D1/D2/D3; all 8 primary
  tests FDR-significant (z 23–41), 10/10 period+pair groups positive for all
  definitions. Secondary fret −0.685/−0.748/−0.799/−0.732 bps; MFE
  +0.589/+0.699/+0.895/+0.630 bps; consolidation more negative. Prior
  wick-only touch rate 43.6% D0 rising to 69.1% D2; D0 swept vs clean
  (descriptive unmatched) weaker continuation (fret −0.18 vs −1.33 bps),
  lower MAE (8.32 vs 9.10), higher return-inside (.856 vs .801). Level 1
  robust to penetration thresholds; no PnL. Note:
  `research/rl/2026-12-27-RL-2A.md`; data `data/research/rl/rl2a/`.

- **RL-2B (2026-12-27):** Causal local swing and swing-cluster reference-level
  event study (M15 K=5 pivots from NY-aligned M1 buckets, 24h active windows;
  swing_high 48,869/swing_low 49,266; cluster_high 4,660/cluster_low 4,589;
  matched controls RL-1 protocol; 214,768 rows, 15,035 pair-day clusters).
  Primary local_swing h60: MFE +1.088 bps (z14.5), MAE +1.001 (z14.3),
  return-inside +3.05pp (z16.7), consolidation −1.01pp, all q≈0; directional
  fret −0.105 bps ns (p=.15). MFE/MAE/return-inside positive/significant in
  10/10 period+pair groups. Swing_cluster shows same pattern (MFE +1.037,
  MAE +1.019, return-inside +2.89pp, all q<1e-6; fret ns). Local swing levels
  broaden Level 1 path structure with stronger symmetric excursion expansion
  but much weaker directional continuation than RL-1 open/close calendar
  levels. Pre-specified K/active/cluster parameters not tuned; Level 1 only,
  no PnL. Note: `research/rl/2026-12-27-RL-2B.md`; data
  `data/research/rl/rl2b/`.

- **PV-1 (2026-12-27):** Overlap-aware inference calibration + prospective
  lockbox freeze. Calibration on frozen RL-1 events/controls (258,762 rows;
  15,261 pair-day clusters; 2,181 calendar-day clusters; 2,000 reps): pair-day
  cluster SE is 1.12–1.67× naive iid SE at h60 (1.12–1.72× h120); naive SE
  anti-conservative by up to 67%. Joint pair-day cluster bootstrap, wild
  cluster-sign permutation (Rademacher on pair-day clusters), circular
  moving-block bootstrap over chronological calendar-day clusters (L=1/5/10),
  and stationary bootstrap (mean block 5 days) all agree with cluster-robust
  inference: 6/6 h60 primary and 6/6 h120 metrics significant (wild p .0005,
  peff .0025/.0005; block/stationary p ≤.016); no sign/significance reversal.
  Frozen 2026-12-27: `docs/PV1_LOCKBOX_PROTOCOL.md`; 4 PP-2C + 2 CE-1 OLS
  coefficients in `research/pv/PV1_FROZEN_MODELS.json`; SHA256 manifest
  `research/pv/PV1_LOCKBOX_MANIFEST.csv` 42 files verified 0 mismatch. 2027+
  prospective lockbox one-shot; PV-2 planned/blocked until data available. No
  PnL/cost. Note: `research/pv/2026-12-27-PV-1.md`; calibration data
  `data/research/pv/pv1/`.

- **CE-2 / Section 8E (2026-12-27):** Wavelet/quadratic/HMM incremental CE-1
  reversal prediction ablation. CE-1 events 128,931; valid_8e=123,439 after
  causal wavelet warmup (5,492 early dev excluded). Models OLS linear
  probability fit dev: ce1=context_all+all_ce (57); +har4; +causal db4 MODWT
  wave10; +quad (HAR4+10 quadratic); +hmm2; +all8e26. M1 val/legacy AUC:
  ce1 .7705/.7735 → +har .7964/.7941, +wave .7913/.7879, +quad .7965/.7936,
  +hmm .7765/.7779, +all8e .8028/.7975 (Brier .1849/.1848→.1729/.1745).
  Incremental val/legacy ΔAUC: wave +.0208/+.0143 (DM t11.69/6.78), quad
  +.0259/+.0201, hmm +.0059/+.0044, all8e +.0323/+.0240 (t16.09/8.68); wild
  cluster p .0005, q≈0. Quad arm ≈ har arm (.7965 vs .7964 val; .7936 vs
  .7941 legacy) → nonlinear quadratic terms beyond HAR4 negligible; HAR4
  volatility state and wavelets drive gains. WF 2022–26 all8e ΔAUC +.0342
  (t23.14) vs ce1, higher every year; all8e val 7/7 pairs ΔAUC/Brier positive
  (legacy 6/7). H1/H4 reversal gains positive; retin60 not improved. Range:
  Level 2 predictive exploratory; no PnL/cost; 2026 legacy only; PV-1 lockbox
  frozen endpoints unchanged (CE-2 not in 2027 lockbox without new protocol).
  Note: `research/ce/2026-12-27-CE-2.md`; data `data/research/ce/ce2/`.

- **PV-1b / v2 lockbox upgrade (2026-12-27):** Pre-2027 amendment to include
  post-PV-1 CE-2 all8e (2020–2026 val AUC ~.803) as a confirmatory Level 2
  endpoint. v1 Level 1/Level 2 endpoints, coefficients, decision rules
  unchanged. Frozen 6 CE-2 M1 rev240 OLS models on full 2020–2026 CE-2 common
  sample (valid_8e=123,439; feature counts 57/61/67/71/59/83) added to
  `research/pv/PV1B_FROZEN_MODELS.json` (12 models total with v1). v2 Level 2
  FDR family = v1 4 comparisons + CE-2 all8e vs ce1 (5 tests; v1-only q also
  reported); directional expectation ΔAUC>0/Brier improvement; pair-day cluster
  DM + wild cluster-sign 2000; other CE2 arms exploratory. Protocol
  `docs/PV1B_LOCKBOX_PROTOCOL.md`; active manifest
  `research/pv/PV1B_LOCKBOX_MANIFEST.csv` (SHA256 verified); v1 manifest kept
  historical. No 2027+ data accessed; PV-2 blocked until 2027 complete. No
  PnL/cost. Note: `research/pv/2026-12-27-PV-1b.md`.
