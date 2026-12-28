# PV-1 — Prospective lockbox and overlap-aware validation protocol

Date frozen: 2026-12-27
Status: active protocol (PV-0 umbrella). Applies to the prospective clean
lockbox beginning **2027-01-01**. Existing 2020–2026 results remain
exploratory/semi-confirmatory under PV-0 and must not be described as clean
out-of-sample confirmation.

## 1. Purpose and scope

PV-1 performs two jobs:

1. **Methodology calibration (retrospective):** compare overlap-aware inference
   procedures on frozen RL-1 primary results (pair-day cluster-robust SE,
   cluster/wild/block/stationary bootstrap/permutation) to establish the
   standard inference stack for the programme.
2. **Lockbox protocol:** freeze the definitions, model specifications, testing
   families, manifests and decision rules for a one-shot prospective evaluation
   on 2027+ data before any 2027+ outcomes are observed.

No 2027+ data may be inspected for outcome information before the single
lockbox release. Only data availability/row-count/integrity checks without
outcome statistics are permitted beforehand.

## 2. Clean holdout period and data

- **Lockbox period:** NY-time FX session dates from **2027-01-01 through
  2027-12-31** (first full calendar year). Later years are separate prospective
  periods; they are not to be merged into the first release unless a new
  protocol version is registered before access.
- **Data inputs:** FX7 M1 bars (`data/research/bars/m1_bars_<SYM>_M1.csv`) for
  the lockbox period using the same America/New_York session/reference-level
  conventions as RL-1; 2027 calendar/news files only if available under the same
  known-schedule timing rules; no retroactive edits to the 2020–2026 frozen
  definitions.
- **Missingness/gaps:** same outcome validity rules as RL-1/PP-2 (horizons
  crossing >240-minute M1 gaps invalid for affected horizon); dates with
  missing or corrupt bars are excluded only by pre-specified causal data-QA
  rules, documented before looking at outcomes.
- **Frozen 2020–2026 model coefficients:** use `research/pv/PV1_FROZEN_MODELS.json`
  (frozen OLS fits on the full 2020–2026 frozen datasets, generated
  2026-12-27). No refitting, feature re-selection or threshold tuning on 2027+
  data. If an implementation bug requires correction, it must be documented and
  the affected endpoint loses clean confirmatory status and requires a new
  protocol version.

## 3. Locked Level 1 endpoints (confirmatory)

All Level 1 endpoints use the frozen definitions from the original notes and
the same matched-control protocol (pair, 30-min NY time bucket, ATR60 quintile,
period, ±5 bars around events, depth-matched virtual controls; event/control
samples seeded deterministically for the lockbox).

**Primary Level 1 family (BH-FDR across pre-stated tests):**

1. **RL-1 calendar/session levels, h60 primary:** event-minus-control
   differences for `fret_60`, `mfe_60`, `mae_60`, `retin_60`, `peff_60`,
   `cons_60` on the frozen reference-level universe (session/daily/weekly/monthly
   levels, threshold-0 close crossing). Expected signs from RL-1: fret < 0,
   mfe > 0, mae > 0, retin > 0, cons < 0; peff secondary direction.
2. **RL-2A threshold sensitivity:** definitions D0 `close_0`, D1 `close_2bps`,
   D2 `close_5bps`, D3 `close_1atr` (1.0×ATR60 at active-window start);
   primary metrics `mae_60` and `retin_60` across definitions, expected same
   sign as RL-1. Prior wick-only sweep split is descriptive.
3. **RL-2B local swing/cluster levels:** causal M15 K=5 swing pivots and
   swing-cluster levels (pre-specified definitions in RL-2B registry); primary
   `local_swing` h60 {`fret_60`, `mfe_60`, `mae_60`, `retin_60`}; cluster
   family secondary. Expected signs: MFE/MAE/retin > 0; fret direction weak /
   not required significant based on 2020–2026 exploratory results.

**Inference for every Level 1 endpoint:** pair-day cluster-robust SE for the
primary report; overlap-aware sensitivity via joint pair-day cluster bootstrap,
wild cluster-sign permutation, calendar-day circular moving-block bootstrap
(L=1/5/10 days) and stationary bootstrap (mean block 5 days), all 2000 reps
with fixed seeds. Report effect sizes and 95% CIs; BH-FDR within pre-stated
endpoint families; report all endpoints (no selective omission).

## 4. Frozen Level 2 predictive endpoints (pre-specified, secondary gate)

Use `research/pv/PV1_FROZEN_MODELS.json`; features and OLS coefficients are
frozen on 2020–2026 (`pp2c_snap30.csv.gz` M1 target and `ce1_events.csv.gz`
rev240_M1 target). Evaluate on 2027+ events with frozen feature definitions and
valid-path rules; no 2027+ fitting or model selection.

Pre-specified comparisons (BH-FDR within this family; directional expectation
positive ΔAUC / positive Brier improvement relative to nested baseline):

1. **PP-2C coarse context added:** `context_all` vs `base+fine` (snapshot 30m,
   target future primary R60_1.0 reversal after snapshot by 240m at M1).
2. **PP-2C early price added:** `context_all+early_price` vs `context_all`
   (pre-specified key secondary from PP-2C report).
3. **PP-2C early structure added:** `context_all+early_price+structure` vs
   `context_all+early_price` (original PP-2C secondary structure test;
   expected weak/zero based on 2020–2026).
4. **CE-1 combined CE added:** `context_all+all_ce` vs `context_all`
   (M1 rev240 target).

If 2027 event counts are insufficient for a stable evaluation (e.g. <1000
events in a snapshot sample), report inconclusive rather than extending into
2028+ without a new protocol.

## 5. Level 3 economic/trading gate (not authorized by PV-1)

PV-1 does not authorize strategy promotion or PnL claims. Any Level 3 work
requires a separate pre-registered cost/execution protocol (spreads, slippage,
delays, position sizing, capacity, realistic quote/tick data) and must treat
2027+ lockbox outcomes as already-used data if they inform the design.

## 6. Release procedure and no-peeking rules

1. **Freeze date:** 2026-12-27. Manifest hashes stored in
   `research/pv/PV1_LOCKBOX_MANIFEST.csv`.
2. **Single release:** after 2027 data are complete and QA-checked, one
   evaluator runs the frozen lockbox script (to be frozen before release) and
   writes all outputs under `data/research/pv/lockbox_2027/` with a timestamp,
   code hashes and manifest verification log.
3. **One-shot, no iteration:** no 2027+ peeking, model tweaking, threshold
   adjustment, feature changes or adding endpoints after outcome inspection.
   Any exploratory analysis on 2027+ after the release is labelled post hoc and
   cannot be confirmatory.
4. **Reporting:** report all pre-registered endpoints, effect sizes, CIs,
   bootstrap q-values, per-pair and per-period stability, data exclusions,
   deviations and negative results. No omitted arms.
5. **Decision labels:** confirmed/robust only if the pre-registered endpoint
   survives its BH-FDR family and directional/effect-size criterion; otherwise
   rejected/inconclusive. Level 2 confirmed only if it survives its own family
   after Level 1 primary reporting; Level 3 remains separate.
6. **Access log:** append-only `research/pv/lockbox_access_log.csv` records
   who/when/what hash was accessed and what outputs were produced.

## 7. Manifest and amendment policy

- `research/pv/PV1_LOCKBOX_MANIFEST.csv` records SHA256 of frozen scripts,
  registries, notes, this protocol and frozen model coefficients.
- Any amendment before the 2027 release must be dated, documented as a new
  protocol version, re-manifested and disclosed; no silent edits to frozen
  files. After the release, no amendments can restore clean confirmatory status
  to affected endpoints.
