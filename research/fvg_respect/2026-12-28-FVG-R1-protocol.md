# FVG-R1 — FVG Respect vs Fail study (pre-registration)

Status: **pre-registered**; L1 may run now, L2 gated on L1, L3 gated on L2.
New separate folder/pillar `research/fvg_respect/`; frozen PV-1b lockbox and
archived strategy files untouched. FX7 M1 data 2020-01-01 17:00 NY ..
2026-12-24 14:55 NY. 2025 H1 excluded from any EA-parity/combination
evaluation; L1/L2 report 2025 H1 sensitivity where relevant.

Scripts (new):
- `scripts/research/fvgr_build_events.py` — HTF bars, FVG zones/first taps,
  outcomes, causal tap features; controls + L1 analysis in
  `fvgr_l1_analyze.py` (or integrated).
- `scripts/research/fvgr_l2_model.py` — conditional L2 model.
- `scripts/research/fvgr_l3_combine.py` — only if L2 gate passes.

## Level 1 (FVG-L1) — structural respect/fail vs matched controls

**HTF bars (from NY M1):**
- H1: NY clock-hour bucket; complete if >=50 M1 bars.
- H4: NY 4-hour bucket (`hour//4`); complete if >=200 M1 bars.
- D1: NY calendar date (00:00–23:59 NY); complete if >=600 M1 bars.
- OHLC = first open, max high, min low, last close. H1/H4 FVG detection requires
  three consecutive available complete bars with exact period spacing; D1 uses
  three consecutive available complete D1 bars (trading-day gaps allowed).

**FVG definitions (same as archived v0.3.8):**
- Bullish: `low(c3) > high(c1)`; zone top=`low(c3)`, bottom=`high(c1)`.
- Bearish: `high(c3) < low(c1)`; zone top=`low(c1)`, bottom=`high(c3)`.
- Confirmation at close of c3 (`confirm_key` = end boundary of c3 bucket).

**First tap / event:**
- Scan M1 bars with start key >= `confirm_key`; bullish tap = first M1 bar with
  `low < zone_top`; bearish tap = first M1 bar with `high > zone_bottom`.
- Event decision at tap bar close; reference price = **near boundary**
  (`ref = zone_top` for bull, `zone_bottom` for bear); far boundary =
  zone_bottom (bull) / zone_top (bear); zone width = top-bottom.
- Event sample requires valid forward M1 paths for 60m, 240m and EOD
  (next h observed M1 bars after tap bar, no >240-minute key gap; EOD = future
  bars after tap bar on the same NY calendar date, at least 1). M1 bars are
  observed bars (2020–2026 full coverage).

**Outcomes (future bars after tap bar, from reference price):**
- `respected_h` = 1 if tap-bar close and all future bar closes in horizon are
  not strictly beyond the far boundary (bull: close < zone_bottom; bear:
  close > zone_top); else 0. Horizons h = 60m, 240m observed bars and EOD.
- `mfe_h_bps = max_{k=1..h} dir*(favourable extreme_k - ref)/ref*1e4`
  (fav extreme = high for bull, low for bear).
- `mae_h_bps = max_{k=1..h} -dir*(adverse extreme_k - ref)/ref*1e4`
  (adverse extreme = low for bull, high for bear). EOD same over remaining
  bars of the NY date. Direction `dir=+1` bull, `-1` bear.

**Matched non-FVG controls:**
- For each valid event sample, candidate controls are M1 bars in the same
  pair, same split (dev 2020–2023 / val 2024–2025 / legacy 2026), same NY hour,
  same R60 quintile (R60_bps = max(0.5, trailing-60 M1 high-low range / close
  *1e4); per-pair quintile edges computed on dev 2020–2023 M1 bars, frozen),
  valid same 60/240/EOD path, and not within ±60 minutes of any FVG first-tap
  event (all timeframes) in that pair. Sample one control without replacement
  per (pair, split, hour, R60 quintile) cell with deterministic RNG seed
  20261228; fallback with replacement if a cell exhausts.
- Control virtual zone: same direction as event; reference `ref_c = close of
  control bar`; width = event's relative `width_bps = width/ref*1e4`; far
  boundary = `ref_c*(1 - dir*width_bps/1e4)`. Compute same respected/MFE/MAE
  outcomes over the control bar's future paths. (Exact relative width match,
  same pair/hour/vol bucket/split; control is non-FVG by exclusion.)

**L1 inference:**
- Paired event-control differences; cluster-robust (event pair-day) t/p;
  primary family = 3 timeframes (D1,H4,H1) × 3 horizons (60m,240m,EOD) = 9
  paired respect-rate differences, BH-FDR across 9. Full MFE/MAE paired
  differences and dev/val/legacy/2025H1-sensitivity tables reported
  (secondary/descriptive; BH/q where applicable).
- **L1 "real difference" gate for L2:** at least one timeframe has
  FDR-significant (q<0.05) paired respect-rate difference at 240m or EOD with
  the same sign in dev (2020–2023) and val (2024–2025), and MFE/MAE paired
  difference in the economically consistent direction (respected higher =>
  MFE higher and/or MAE lower). If gate fails, L2 may only be run as an
  explicitly labelled exploratory quick check; L3 remains blocked.
- Controls/report also list n pairs, unique controls, missing-cell/dropout
  counts.

## Level 2 (FVG-L2) — causal tap-time prediction of Respected vs Disrespected

Runs only if L1 gate passes (or as labelled exploratory quick check).

- **Sample:** L1 FVG events with valid 240m outcome and non-missing ADR20 /
  feature rows; splits train dev 2020–2023, val 2024–2025, legacy 2026
  (plus val-ex-2025H1 sensitivity; 2025H1 excluded from EA parity).
- **Primary target:** `respected_240m` (1=respected, 0=disrespected);
  secondary `respected_60m`, `respected_eod`.
- **Causal tap features (at tap bar close):**
  - structural `M0`: `log(width_bps)`, `log(gap_adr)` (zone width / prior-20
    completed D1 ADR), `log(disp_adr)` (|close(c3)-open(c1)|/ADR), `log_age_min`
    (tap-confirm minutes), `fresh` (age_min <= timeframe minutes), `dir_bull`,
    timeframe dummies (H4,H1 vs D1), pair dummies, session dummies (Asian
    17:00–00:59, prelondon 1–1:59, london 2–4:59, lunch 5–6:59, ny 7–10:59,
    late_london 11–12:59, other 13–16:59; drop one), `log_r60_bps`.
  - `M1 = M0 + HAR4 + wavelets`: `lrv1,lrv15,lrv1h,lrv1d` (15m panel causal
    HAR4 at last completed 15m interval ending <= tap close), `wave_short`
    (mean lw1–3), `wave_long` (mean lw8–10) from causal db4 MODWT (J=10,
    window96) as in CE-2/FVG-A1.
- **Models:** linear probability OLS (standardized features; drop reference
  category per dummy; fit dev only) for M0 and M1. Predictions clipped [0,1]
  for all models in L2 comparison. No hyperparameter sweep.
- **L2 inference/gate:**
  - Primary val family = 2 tests: (i) M1 vs dev base-rate constant Brier
    paired cluster-DM p; (ii) M1 vs M0 Brier paired cluster-DM p; BH-FDR
    across 2. Report val/legacy AUC, Brier, IC, MSE; per-timeframe and
    per-horizon exploratory q.
  - **L2 support gate for L3:** M1 vs constant val q<0.05 with positive Brier
    improvement, val AUC >=0.55, legacy AUC >=0.55 and positive Brier
    improvement/direction, and clean-val (excluding 2025H1) direction
    consistent; otherwise no L3.
  - No PnL/trading claim in L2.

## Level 3 (FVG-L3) — conditional combination with archived FVG strategies

Status: **activated after L2 support gate passed (fvgr_l2_gate.json)**;
details frozen here before L3 outcome evaluation.

- **Frozen score:** L2 M1 linear-probability model for `respected_240`
  (`data/research/fvg_respect/fvgr_l2_model.json`, fit dev 2020-2023 only;
  application clips prediction to [0,1]). Threshold bands frozen from the
  dev-period L2 event score distribution: `HIGH75` = score >= dev p75;
  `HIGH50` = score >= dev p50; `LOW25` = score <= dev p25; `ALL` = baseline
  unfiltered. All bands reported; no threshold search/tuning.
- **dwfvg-v0 (primary archived log, `data/research/dwfvg_primary/trades.csv`):**
  only `setup_tf=='D1'` trades can be scored by the D1/H4/H1 L2 model (W1
  trades reported as unscored; count reported). For each D1 trade:
  reconstruct its broker-D1 FVG zone from `research_bars_{sym}_D1.csv`
  matching `setup_form_ts` (c3 server start), same pair/direction; verify zone
  width matches logged `fvg_size_pips` within 10%; find the first NY M1 tap
  after c3 close (same rules as L1), compute the same causal tap-time L2
  features (ref near boundary, width_bps, gap_adr, disp_adr, age_min, fresh,
  session, r60_bps, HAR4+wavelets from panel15m at tap close), and apply the
  frozen L2 M1 score. If no valid zone/features/score -> unscored. Costs:
  logged `gross_r`/`net_r` with logged cost_R = gross_r - net_r at 1.2 pips;
  evaluate net R at round-trip 0.8 / 1.2 / 2.0 pips via
  `gross_r - cost_R*(c/1.2)`. Splits: dev 2022-2023; val = 2024 + 2025H2
  (2025H1 excluded); legacy = 2026.
- **FVG EA v0.3.8 wide (secondary archived log,
  `.cache/run_wide_2022_2025/fvg_trades_wide.csv`):** trade log lacks zone
  metadata; mapping is an explicitly approximate external check (not primary
  promotion). Reconstruct decision time (PLACE_LIMIT ts_ny for limit, else
  OPEN ts_ny), pair, direction. Candidate zones are L1 H4/H1 events with
  available L2 score, same pair/direction, first tap before decision, and not
  invalidated before decision (no M1 close beyond far boundary between tap and
  decision). Choose the most recent-tapped active zone (tie H4 before H1);
  score applies. Report mapping coverage and all unmapped counts. Costs:
  reconstruct gross_r = dir*(exit_price-entry_price)/abs(entry_price-open_sl)
  from OPEN/CLOSE prices and initial SL (sl_pips); risk_pips =
  abs(entry_price-open_sl)/pip; net_r_cost = gross_r - cost_pips/risk_pips at
  0.8/1.2/2.0 pips; also report logged r_multiple baseline. Splits: dev
  2022-2023; val 2024; legacy 2025H2; 2025H1 excluded.
- **L3 evaluation/gate:** for each log × band × split × cost (0.8/1.2/2.0):
  n, mean net R, total R, win rate, PF; cluster-robust (pair, entry-day) high
  minus low mean R difference. L3 conditioning evidence requires HIGH75 net
  expectancy at 1.2 pips > ALL baseline in both val and legacy AND HIGH75 net
  expectancy >0 at 2.0 pips in both val and legacy; otherwise no evidence/no
  promotion. Full grid reported; baseline FVG rules unchanged; 2025H1
  excluded; no PnL/strategy promotion.
