# FVG-R1 — FVG Respect vs Fail study (L1/L2/L3 results)

Status: **completed** — L1 real difference found; L2 gate passed per protocol;
L3 conditioning gate **FAILED** on both archived FVG logs; no strategy
promotion. New separate folder `research/fvg_respect/`; frozen PV-1b and
archived files untouched.

Protocol: `research/fvg_respect/2026-12-28-FVG-R1-protocol.md`
Registry: `research/fvg_respect/registry.csv`
Outputs: `data/research/fvg_respect/` (`fvgr_l1_*`, `fvgr_l2_*`,
`fvgr_l3_*`, events all/matched, matched controls).

## Level 1 — Objective FVG respect vs matched non-FVG controls

- 73,750 valid first-tap events matched 1:1 to controls (D1 2,727; H4 13,935;
  H1 57,088; 1,764 horizon-excluded; zero unmatched). Controls same pair,
  split, NY hour, R60 quintile, exact relative width, ±60m FVG-tap exclusion.
- **Primary respected-rate differences (FVG − control), 9-test BH-FDR:**

| TF | Horizon | n | FVG respected | Control respected | Δ | t | q | ΔMFE bps (t) | ΔMAE bps (t) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| D1 | 60m | 2,727 | .7488 | .7789 | −.0301 | −2.48 | .0199 | +1.57 (4.50) | +2.60 (6.18) |
| D1 | 240m | 2,727 | .6124 | .6238 | −.0114 | −0.18 | .9625 | +0.13 (0.10) | +0.78 (−0.06) |
| D1 | EOD | 2,727 | .5090 | .5097 | −.0007 | 0.78 | .5589 | −1.93 (−2.44) | −1.60 (−3.16) |
| H4 | 60m | 13,935 | .6074 | .6199 | −.0126 | −0.05 | .9625 | +1.38 (11.05) | +1.52 (6.44) |
| **H4** | **240m** | 13,935 | .4565 | .4379 | **+.0186** | 6.86 | <.0001 | +0.76 (3.47) | −0.19 (−6.57) |
| **H4** | **EOD** | 13,935 | .3839 | .3673 | **+.0166** | 6.36 | <.0001 | −0.36 (−2.45) | −1.09 (−8.19) |
| H1 | 60m | 57,088 | .4334 | .4522 | −.0188 | −2.56 | .0189 | +1.01 (16.57) | +1.43 (13.74) |
| **H1** | **240m** | 57,088 | .2675 | .2650 | **+.0024** | 5.88 | <.0001 | +0.50 (2.63) | +0.45 (−5.00) |
| H1 | EOD | 57,088 | .2169 | .2198 | −.0029 | 3.56 | .0008 | −0.00 (−3.79) | +0.20 (−8.05) |

- Real but modest structural differences: H4 240m/EOD ~+1.7–1.9pp respected
  vs controls (split-consistent dev/val/legacy; 2025H1 EOD negative),
  H1 240m +0.24pp, H1 EOD −0.29pp; D1/H1 60m lower respect. H4 240m also
  higher MFE; H4 EOD lower MFE and MAE.
- L1 real-difference gate **passed** (H4 240/EOD, H1 240/EOD), so L2 ran.

## Level 2 — Causal tap-time prediction of Respected vs Disrespected

- Sample n=70,740 (dev 38,857 / val 21,539 / legacy 10,344; val-ex-2025H1
  16,056); target `respected_240m`; M0 structural features vs M1=M0+HAR4+
  wavelets; OLS fit dev 2020–2023.
- **M1 OOS: val AUC .7954 / Brier .1647 vs constant .2162; legacy AUC .8046 /
  Brier .1630; val-ex-2025H1 AUC .7958.** M0 nearly identical (.7943).
- Primary comparisons val: M1 vs constant ΔBrier +.0515, cluster DM t=38.7,
  q<.0001; M1 vs M0 ΔBrier +.00025, t=1.92, p=.0551, q=.0551 (HAR/wavelets
  add little; structural/timeframe/session/age/width features dominate;
  within-timeframe val AUC still D1 .878, H4 .823, H1 .766).
- **L2 support gate PASSED** (all 7 pre-registered checks); frozen model saved
  `fvgr_l2_model.json` with predictions `fvgr_l2_predictions.csv.gz`; L3
  activated.

## Level 3 — Combine frozen Hold/Fail score with archived FVG logs

- Frozen L2 M1 score bands from dev event scores: p25=.1710, p50=.3224,
  p75=.4640; baseline FVG rules unchanged; 2025H1 excluded; costs
  0.8/1.2/2.0 pips.
- **dwfvg-v0 primary config:** D1 trades reconstructed from broker D1 zones
  (817 unique zones; 2,420 D1 trades; 1,256 W1 unscored; 1,734 trade rows in
  splits; 1,695 scored). Baseline remains negative: val ALL −0.241R (n306),
  legacy −0.163R (n470). HIGH75 at 1.2 pips: val −0.225R (slightly better
  than ALL), legacy −0.200R (worse than ALL); at 2.0 pips HIGH75 val −0.332R,
  legacy −0.303R. LOW25 tiny n (7 val, 6 legacy) positive but inconsistent/
  unusable.
- **FVG EA v0.3.8 wide:** approximate mapping to active L1 H4/H1 zones
  (1,094 trade rows in splits; 1,084 scored; 10 unmapped). Baseline val ALL
  −0.259R (n291), legacy −0.329R (n134). HIGH75 at 1.2 pips val −0.461R
  (worse), legacy −0.135R; at 2.0 pips val −0.640R, legacy −0.318R. LOW25
  val n=18 positive +0.975R but tiny/not replicated in legacy (−0.228R).
- **L3 conditioning gate FAILED both logs** (1/4 checks each): HIGH75 does not
  beat ALL baseline in both val and legacy at 1.2 pips and is not positive at
  2.0 pips. No strategy/PnL promotion; baseline FVG rules unchanged.

## Decision / caveats

- FVG zones do show small but statistically real respect/fail differences vs
  matched controls (mainly H4 240m/EOD), and causal tap features strongly
  predict respect/fail OOS (AUC ~.80); however, the frozen score did not
  improve the archived dwfvg-v0 or FVG v0.3.8 strategies under realistic
  costs, and both baselines remain negative.
- Caveats: 73,750 events have overlapping windows (cluster-robust inference
  used); L2 is linear probability OLS; the score is dominated by structural/
  timeframe features and HAR/wavelets add ~nothing; only D1 dwfvg trades were
  scored (W1 unscored); EA mapping approximate (no zone IDs, only H4/H1 zones);
  archived baselines negative; L3 cost reconstructions; no PnL/strategy
  promotion; 2025H1 excluded for EA parity and reported sensitivity; 2027+
  untouched.
