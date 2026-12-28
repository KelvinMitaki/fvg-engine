# PV-1b (v2) — Lockbox protocol amendment: CE-2 all8e confirmatory endpoint

Date frozen: 2026-12-27
Protocol version: **PV-1b / v2** (supersedes active PV-1 v1 manifest;
v1 protocol and frozen files remain preserved for audit)
Status: active prospective lockbox protocol for **2027-01-01 onward**

## 1. Amendment summary (pre-2027, no lockbox data accessed)

PV-1 v1 was frozen earlier on 2026-12-27 with Level 2 lockbox endpoints
covering PP-2C and CE-1 models only. Subsequently, post-PV-1 exploratory CE-2
(Section 8E) established that adding causal HAR4 volatility-state features and
causal db4 wavelet energies to CE-1 (`ce1+all8e`) materially improves
2020–2026 M1 reversal prediction (val AUC .7705→.8028, legacy
.7735→.7975; WF ΔAUC +.0342). In accordance with the PV-1 amendment policy,
**before any 2027+ outcomes exist or are accessed**, v2:

1. preserves all v1 Level 1 and Level 2 endpoints, definitions, model
   coefficients and decision rules unchanged;
2. freezes six CE-2 M1 rev240 OLS models on the full 2020–2026 CE-2 common
   (`valid_8e=1`, n=123,439) sample in
   `research/pv/PV1B_FROZEN_MODELS.json`;
3. adds **CE-2 all8e vs ce1** as a confirmatory Level 2 endpoint for the 2027
   lockbox;
4. publishes the v2 manifest `research/pv/PV1B_LOCKBOX_MANIFEST.csv`, which
   supersedes the v1 manifest as the active verification list. The v1 manifest
   is retained as a historical audit record.

No 2027+ data were used for any freeze, fit, or decision in v1 or v2.

## 2. Lockbox period and data (unchanged from PV-1)

- **Period:** NY-time FX session dates **2027-01-01 through 2027-12-31**; one
  release only; no partial-year outcome peeking; only availability/integrity
  checks before release.
- **Data:** FX7 M1 bars for 2020–2027 (historical 2020–2026 frozen plus the
  2027 lockbox year) using the same America/New_York conventions as RL-1/PP-2;
  2027 calendar/news data only under the existing schedule-only rules.
- **Missingness/gaps:** same 240-minute gap/horizon validity rules as RL-1/PP-2;
  exclude dates only by pre-specified causal QA rules before outcome analysis.

## 3. Frozen model artifacts

### 3.1 v1 models (unchanged)

`research/pv/PV1_FROZEN_MODELS.json` remains valid and contains:
- 4 PP-2C M1 snapshot30 models (`PP2C_base_fine`, `PP2C_context_all`,
  `PP2C_context_all_early_price`,
  `PP2C_context_all_early_price_structure`);
- 2 CE-1 M1 rev240 models (`CE1_context_all`, `CE1_context_all_all_ce`).

### 3.2 v2 model set (active lockbox)

`research/pv/PV1B_FROZEN_MODELS.json` contains all v1 models plus six CE-2 M1
rev240 models fit on full 2020–2026 CE-2 common sample (`valid_8e=1`,
n=123,439; no 2027+ data):
- `CE2_M1_ce1` = CE-1 `context_all+all_ce` (57 features);
- `CE2_M1_ce1_har` = +HAR4;
- `CE2_M1_ce1_wave` = +10 causal db4 MODWT energies;
- `CE2_M1_ce1_quad` = +HAR4+10 quadratic HAR terms;
- `CE2_M1_ce1_hmm` = +2 HMM posteriors;
- `CE2_M1_ce1_all8e` = +HAR4+wave10+quadratic10+HMM2 (26 features).

Each record stores ordered feature names, means, sds and coefficients.
Standardization is `(x-mean)/sd`, intercept `coef[-1]`.

### 3.3 Frozen CE-2 feature pipeline for 2027

Features for 2027 events must be produced by the frozen definitions in
`scripts/research/ce2_build_features.py`:
- 2027 RL-1 reference-level events produced by frozen RL-1 definitions/scripts;
- CE-1 pre-event context features produced by frozen
  `ce1_build_features.py` definitions;
- 15m trading-time panel extended from MR-3/5b definitions over 2020–2027
  M1 bars;
- event feature interval = latest completed 15m interval whose close ≤ event
  decision close (`event_key+1` NY minute);
- HAR4/wavelet10 (J=10, W=96, causal db4 MODWT, same 7352-interval warmup; with
  full 2020–2027 history all 2027 events satisfy warmup); quadratic10 over HAR4;
- HMM2: 2-state Gaussian HMMs fit on dev 2020–2023 pooled stride-8 grid rows
  after per-symbol dev z-scoring, causally filtered over each symbol's
  stride-8 grid from warmup, deterministic given frozen dev data; no 2027
  refitting/tuning;
- 2027 event inclusion for CE-2 endpoint requires `valid_8e=1`;
- no feature definition or hyperparameter changes permitted on 2027+; any
  implementation bug requiring correction is a protocol deviation and affected
  endpoints lose clean confirmatory status.

## 4. Locked endpoints and decision rules

### 4.1 v1 endpoints (unchanged, still confirmatory)

- **Level 1 primary family:** RL-1 calendar/session h60 six metrics; RL-2A
  threshold definitions D0–D3 MAE/retin; RL-2B local_swing h60 primary four
  metrics (and cluster secondary); expected signs, FDR families and inference
  unchanged from `docs/PV1_LOCKBOX_PROTOCOL.md`.
- **Level 2 v1 family:** PP-2C coarse added, PP-2C early price added, PP-2C
  early structure added, CE-1 all_ce added (4 comparisons; BH-FDR).

### 4.2 v2 added CE-2 confirmatory endpoint

**Primary v2 CE-2 comparison:** on 2027+ events with `valid_8e=1` and valid
M1 future-path target, evaluate frozen `CE2_M1_ce1_all8e` vs frozen
`CE2_M1_ce1` OOS for target **M1 future primary reversal R60_1.0 by 240m**
(`rev240_M1`, same CE-1 label definition).
- Metrics: AUC, Brier, R²; paired pair-day cluster-robust DM on squared error;
  PV-1 wild cluster-sign permutation (Rademacher on pair-day clusters, 2000
  reps).
- Directional expectation: ΔAUC > 0 and Brier improvement > 0 for all8e vs ce1.
- **v2 Level 2 FDR family:** the 4 v1 comparisons plus this CE-2 comparison =
  **5 tests**, BH-FDR. Also report the v1-only 4-test BH q for audit continuity.
- Decision: CE-2 Level 2 endpoint is confirmed only if it survives the v2
  5-test BH-FDR family and shows the pre-stated sign (ΔAUC>0, ΔBrier
  improvement>0); otherwise report rejected/inconclusive. Report all arms and
  all outcomes regardless of direction.
- Secondary exploratory (descriptive only, not in confirmatory family): the
  other five frozen CE-2 M1 arms (`ce1_har`, `ce1_wave`, `ce1_quad`,
  `ce1_hmm`, and baseline `ce1`) reported with q-values; no selection or
  promotion from them.

### 4.3 Level 3

Unchanged: PV-1b does not authorize PnL/cost/strategy claims; separate
economic/execution gate required.

## 5. Release, manifest, versioning and access log

- Active manifest: `research/pv/PV1B_LOCKBOX_MANIFEST.csv` — SHA256 of frozen
  protocol, v2 model file, v1 model file, scripts, registries, notes, CE-2
  artifacts and frozen derived datasets. Verify with
  `python3 scripts/research/pv1b_lockbox_manifest.py --verify`.
- v1 manifest `research/pv/PV1_LOCKBOX_MANIFEST.csv` remains a historical
  record of the v1 freeze; v2 manifest is the active verification list.
- One-shot 2027 release: run frozen lockbox evaluation after 2027 data are
  complete and QA-checked; write all outputs under
  `data/research/pv/lockbox_2027/`; log manifest verification and access in
  `research/pv/lockbox_access_log.csv`.
- No 2027+ peeking, refitting, feature/threshold selection or endpoint
  additions after release. Any post-release analysis is post hoc and cannot be
  confirmatory.
- Any pre-release amendment requires a new version number, dated documentation,
  re-manifesting and disclosure; after release no amendment can restore clean
  confirmatory status for affected endpoints.

## 6. Limitations carried forward

- CE-2 is fit on OLS linear-probability models (uncalibrated); HMM/feature
  pipeline is more complex than CE-1 and must be executed exactly as frozen.
- 2020–2026 exploratory results (including CE-2 gains) are not clean holdout
  confirmation; the 2027 lockbox is the first prospective test.
- CE-2 primary endpoint covers M1 rev240; H1/H4 CE-2 targets are not in the
  v2 confirmatory family (additional targets would require a new amendment);
  no PnL/cost/Level 3 claim.
