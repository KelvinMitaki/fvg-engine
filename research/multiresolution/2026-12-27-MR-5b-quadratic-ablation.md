# MR-5b — Quadratic-term ablation & combination with wavelet/HMM features

Date: 2026-12-27
Scripts:
- `scripts/research/multi_resolution_quadratic_ablation.py`
- `scripts/research/multi_resolution_1d_comb_check.py` (next-1d focused check)

Local outputs: `data/research/multi_resolution_mr5/ablation/`
(`ablation_report.md`, `quad_ablation_single.csv`, `quad_ablation_loo.csv`,
`quad_forward_selection.csv`, `combo_models.csv`, `combo_comparisons.csv`,
`combo_bysym.csv`, `combo_walkforward_yearly.csv`,
`combo_walkforward_compare.csv`, `combo1d_check.md`, `combo1d_bysym.csv`,
`combo1d_walkforward.csv`, `combo1d_wf_compare.csv`).

## 1. Research question and hypotheses

Follow-up to MR-5:

1. **H1 (term attribution):** identify which squares/products of the four HAR
   log-vol features drive the robust HAR+quadratic OOS volatility gain, and
   check whether a small parsimonious subset captures it.
2. **H2 (wavelet combination):** causal wavelet scale energies (MR-3) add
   incremental OOS volatility forecast information beyond quadratic HAR.
3. **H3 (HMM combination):** HMM regime posteriors (MR-4) add incremental OOS
   information beyond quadratic/wavelet HAR.
4. **H4 (next-1d wavelet):** wavelet energies add strongly for next-1d RV
   (untested in MR-3, which targeted next-15m/1h RV).

## 2. Mathematical methods

- **Data panel:** FX7 complete 15m panel, sampled stride=8 (~2h cadence), after
  the causal J=10 db4 MODWT warmup used in MR-3A. Rows=**140,827** (dev 77,429;
  val 42,564; holdout 20,834).
- **Features:**
  - HAR: `lrv1, lrv15, lrv1h, lrv1d` (4).
  - Quadratic terms: 4 squares + 6 pairwise products = 10 (full quadratic = 14
    features with HAR linear terms).
  - Wavelet: 10 causal MODWT trailing-96-bar log energies `lw1..lw10`
    (no lookahead, fixed transform; identical construction to MR-3A).
  - HMM: causal filtered posterior probabilities of high-vol state from
    `multi_vol` K=2 (diagA .798/.791) and `single_1d` K=2 (diagA .986/.982)
    Gaussian HMMs fit on dev rows only, then filtered forward through full
    sequence (2 features total).
- **Term ablation (H1):**
  - Single-term OOS: HAR + each one quadratic term (10 models), dev fit
    2020-2023, eval val/holdout, day-clustered DM vs HAR.
  - Leave-one-out: full quadratic vs full-minus-each-term on val/holdout;
    positive DM = full better (term non-redundant).
  - Inner-dev forward selection: fit on 2020-2022, evaluate 2023, add up to 4
    terms sequentially; frozen parsimonious set evaluated on val/holdout.
- **Combination models (H2/H3/H4):** HAR; HAR+quad; HAR+wave; HAR+HMM;
  HAR+quad+wave; HAR+quad+HMM; HAR+quad+wave+HMM; parsimonious quadratic variants.
  Paired day-clustered DM on squared error for nested additions. Dev-fit
  val/holdout; per-symbol stability on primary target y_lrv1h and next-1d;
  expanding WF 2022-2026 for non-HMM models (wavelet features causal/fixed,
  coefficients refit yearly; HMM evaluated dev-fit val/holdout only).
- **Targets:** next-1h RV (primary), next-15m RV, next-1d RV. No PnL/cost test.

## 3. Data and splits

- 140,827 rows stride-8 after wavelet warmup; dev 2020-2023, val 2024-2025,
  holdout 2026. Eval rows are later in time than all fits; wavelet features use
  only past lags; HMM states fit on dev.

## 4. Results — H1: which terms drive the quadratic gain?

### Inner-dev selected parsimonious term sets (2020-22 → 2023)

| Target | Selected terms (in order) |
|---|---|
| next-1h RV | `sq_lrv1`, `sq_lrv15`, `sq_lrv1h`, `lrv1*lrv15` |
| next-15m RV | `sq_lrv1`, `sq_lrv1h`, `sq_lrv15`, `lrv1*lrv15` |
| next-1d RV | `sq_lrv1d`, `lrv1h*lrv1d`, `sq_lrv1h`, `lrv1*lrv1h` |

### Single-term OOS (DM t vs HAR; val / holdout)

| Term | next-1h val | next-1h holdout | next-15m val | next-15m holdout |
|---|---:|---:|---:|---:|
| sq_lrv1 | 2.05* | **4.50*** | -1.26 | 3.58* |
| sq_lrv15 | -0.34 | 3.04* | -2.53 | 2.09 |
| sq_lrv1h | **4.73*** | 0.95 | **4.11*** | 0.56 |
| sq_lrv1d | 2.67* | 1.14 | 2.45 | -0.31 |
| lrv1*lrv15 | 0.85 | 3.93* | -1.89 | 3.01* |
| lrv1*lrv1h | -3.81 | 0.74 | -3.37 | 1.56 |
| lrv1*lrv1d | 3.81* | 0.05 | 2.82* | -0.95 |
| lrv15*lrv1h | -4.66 | -0.29 | -3.66 | 0.49 |
| lrv15*lrv1d | 3.54* | 0.02 | 2.53 | -0.96 |
| lrv1h*lrv1d | 2.04 | -1.58 | 1.85 | -2.31 |

- For next-1h, only **sq_lrv1** (squared 1m volatility) is significantly
  positive in both val and holdout (val t 2.05, holdout t 4.50). Others are
  split-specific.
- For next-15m, no single term is significantly positive in both splits — the
  full quadratic works through combination/collinearity rather than one term.

### Leave-one-out from full quadratic (DM full vs full-minus-term, positive = term helps)

- Next-1h terms whose removal hurts **both** val and holdout significantly:
  **`sq_lrv1h`** (val t 4.45 p 8e-6; holdout t 3.13 p .0017) and
  **`lrv1h*lrv1d`** (val t 5.03 p 5e-7; holdout t 3.36 p .0008).
  `lrv1*lrv1d` is strong val (t 5.15), weaker holdout (t 1.31); others are
  mostly one-sided or redundant.
- Term attribution conclusion: the quadratic gain is **distributed across
  correlated curvature/interaction terms**, not one unique term. `sq_lrv1` is
  the best single-term proxy for next-1h; `sq_lrv1h` and `lrv1h*lrv1d` are the
  most non-redundant in the full model.

### Parsimonious quadratic models (selected on inner dev; OOS val/holdout)

| Target | Model | HAR R² | pars R² | DM t vs HAR | p | Full quad R² |
|---|---|---:|---:|---:|---:|---:|
| next-1h | val | .64626 | .64920 | 5.72 | 1.0e-8 | .65235 |
| next-1h | holdout | .64938 | .65200 | 3.26 | .0011 | .65524 |
| next-15m | val | .63957 | .64334 | 4.40 | 1.1e-5 | .64498 |
| next-15m | holdout | .63923 | .64238 | 3.76 | .00017 | .64540 |
| next-1d | val | .54755 | .55472 | 5.75 | 8.7e-9 | .55567 |
| next-1d | holdout | .65139 | .65493 | 3.83 | .00013 | .65634 |

- Parsimonious 4-term models improve OOS significantly but are weaker than
  full quadratic; full quadratic remains best for all three vol horizons.
- Parsimonious + wavelet matches full quadratic for next-1h: val R² .65136 vs
  .65235 (DM -0.34 p .74), holdout .65425 vs .65524 (DM .08 p .93); not for
  next-15m (full quad better holdout p .032).

## 5. Results — H2/H3: combination with wavelet and HMM

### Combined OOS (val / holdout)

| Target | Model | R² val/holdout | DM t vs HAR val/holdout | DM t vs previous val/holdout |
|---|---|---:|---:|---:|
| next-1h | HAR | .64626/.64938 | — | — |
| next-1h | HAR+quad | .65235/.65524 | 7.36/3.80 | — |
| next-1h | HAR+wave | .64880/.65200 | 6.65/6.28 | — |
| next-1h | HAR+HMM | .64635/.64955 | 0.86/1.23 (ns) | — |
| next-1h | **HAR+quad+wave** | **.65439/.65716** | **8.99/4.94** | vs quad **5.82/5.46**; vs wave **6.98/3.48** |
| next-1h | HAR+quad+HMM | .65246/.65505 | 7.42/3.63 | vs quad 1.09/-3.26 |
| next-1h | HAR+quad+wave+HMM | .65452/.65710 | 9.09/4.86 | vs quad+wave 1.36/-1.93 |
| next-15m | HAR | .63957/.63923 | — | — |
| next-15m | HAR+quad | .64498/.64540 | 4.83/4.22 | — |
| next-15m | HAR+wave | .64047/.64008 | 5.11/4.13 | — |
| next-15m | **HAR+quad+wave** | **.64554/.64586** | **5.36/4.40** | vs quad **3.79/2.83**; vs wave **4.65/4.06** |
| next-15m | HAR+quad+wave+HMM | .64557/.64583 | 5.36/4.40 | vs quad+wave 0.71/-0.63 |
| next-1d | HAR | .54755/.65139 | — | — |
| next-1d | HAR+quad | .55567/.65634 | 6.52/4.65 | — |
| next-1d | **HAR+wave** | **.58659/.68232** | **6.41/7.03** | — |
| next-1d | **HAR+quad+wave** | **.59028/.68419** | **7.09/7.35** | vs quad 6.09/6.74; vs wave 6.47/3.49 |
| next-1d | HAR+quad+wave+HMM | .59131/.68464 | 7.09/7.35 | vs quad+wave 1.44/-0.49 |

- **Wavelet adds beyond quadratic significantly on both val/holdout:**
  next-1h quad+wave vs quad ΔMSE .000656/.000652 (DM t 5.82/5.46, p ~5e-9/5e-8);
  next-15m ΔMSE .000219/.000186 (t 3.79/2.83); next-1d huge.
- **Quadratic adds beyond wavelet:** next-1h t 6.98/3.48; next-15m 4.65/4.06;
  next-1d 6.47/3.49.
- **HMM adds nothing beyond quadratic/wavelet:** HAR+HMM val/holdout ns;
  HAR+quad+HMM vs quad val ns, holdout significantly worse (t -3.26);
  added to quad+wave val ns, holdout negative (t -1.93 p .054). No consistent
  incremental forecast value.

### Per-symbol stability for primary next-1h target

| Metric | val symbols >0 | holdout symbols >0 | median ΔR² val/holdout |
|---|---:|---:|---:|
| quad vs HAR | 7/7 | 6/7 | +.00607/+.00604 |
| quad+wave vs HAR | **7/7** | **7/7** | **+.00805/+.00848** |
| quad+wave vs quad | **7/7** | **7/7** | **+.00169/+.00169** |
| quad+wave+HMM vs HAR | 6/7 | 6/7 | +.00748/+.00789 |
| quad+wave+HMM vs quad | 5/7 | 4/7 | +.00073/+.00109 |

- Quad+wave improves over HAR in all 7 symbols both splits; wavelet adds over
  quad in all 7 symbols both splits; HMM addition is mixed.

### Next-1d focused check (H4)

- HAR+wave: val R² .54755→.58659 (+.0390), DM t 6.41 p 1e-10; holdout
  .65139→.68232 (+.0309), t 7.03 p 2e-12.
- Per-symbol wavelet ΔR²: 7/7 val (median +.0402), 6/7 holdout (median +.0319).
- Expanding WF 2022-2026; HAR+wave beats HAR every year (e.g., 2023
  .46535→.50430; 2024 .53651→.58069; 2026 .61165→.64265); pooled DM:
  - HAR+wave vs HAR: t 10.59, p 3.2e-26
  - HAR+quad+wave vs HAR: t 11.56, p 6.7e-31
  - HAR+quad+wave vs HAR+wave: t 8.94, p 4.0e-19
- Per-symbol quadratic increment on top of wavelet: 6/7 val positive but only
  3/7 holdout positive (heterogeneous), though pooled holdout/WF effects are
  significant positive; wavelet is the dominant stable next-1d addition.

### Walk-forward pooled 2022-2026 (non-HMM models)

| Target | Comparison | DM t | p | days |
|---|---|---:|---:|---:|
| next-1h | HAR+quad vs HAR | 8.20 | 2.4e-16 | 1555 |
| next-1h | HAR+wave vs HAR | 9.17 | 4.9e-20 | 1555 |
| next-1h | HAR+quad+wave vs HAR+quad | 8.21 | 2.2e-16 | 1555 |
| next-1h | HAR+quad+wave vs HAR+wave | 7.83 | 5.0e-15 | 1555 |
| next-1h | HAR+quad+wave vs HAR | 10.55 | 5.3e-26 | 1555 |
| next-15m | HAR+quad+wave vs HAR+quad | 4.64 | 3.6e-6 | 1555 |
| next-15m | HAR+quad+wave vs HAR+wave | 6.35 | 2.1e-10 | 1555 |
| next-15m | HAR+quad+wave vs HAR | 7.20 | 5.9e-13 | 1555 |

- Quad+wave combination is robust across walk-forward years and symbols;
  wavelet and quadratic are complementary, not redundant.

## 6. Out-of-sample and walk-forward

- All model coefficients fit on dev/train only; val/holdout untouched; wavelet
  features causal; HMM params fit on dev.
- Quadratic term patterns are noisy for individual terms; full quadratic and
  quad+wave replicate WF and holdout.
- Wavelet next-1d gain verified val/holdout, per-symbol and all WF years.
- HMM no incremental gain in any split.

## 7. Stability across periods, instruments, conditions

- Next-1h: quad+wave beats HAR 7/7 symbols val & holdout and WF every year;
  quad+wave beats quad 7/7 val & holdout.
- Next-15m: combined quad+wave val/holdout/WF positive.
- Next-1d: wavelet positive 7/7 val, 6/7 holdout, every WF year; quadratic
  increment on wave mixed per-symbol holdout but pooled positive.
- Not stratified by time-of-day/regime; no tick/exchange order-flow data.

## 8. Incremental predictive information

- Quadratic terms add real nonlinear vol information beyond linear HAR, but
  spread across correlated squares/intersections; parsimonious 4-term set
  captures part; full quadratic is stronger.
- Wavelet adds real incremental vol information beyond quadratic (next-1h,
  next-15m, massively next-1d); quadratic adds beyond wavelet too.
- HMM posteriors add no consistent incremental forecast information.
- No directional return result; prior MR-5 return control negative.

## 9. Practical/trading applicability

- Best current volatility forecast stack: HAR + quadratic + causal wavelet
  energies (next-1h R² .654/.657 vs HAR .646/.649; next-15m .646/.646 vs
  .640/.639; next-1d .590/.684 vs .548/.651). Useful for volatility/risk/
  execution-timing models (sizing, stops, expected range), not a directional
  strategy; no PnL/cost/capacity test.
- HMM state posteriors remain useful for regime classification (MR-4) but not
  for incremental forecasting once quadratic/wavelet features are present.

## 10. Limitations

- Quadratic terms raw (pooled across symbols) as in MR-5; z-scored per-symbol
  variant not compared here; correlations among terms make attribution
  non-unique.
- Parsimonious term selection used a single inner year 2023; selection not
  nested per outer WF fold; full quadratic/quad+wave WF verified.
- HMM combination evaluated dev-fit val/holdout only (no yearly HMM refit in
  WF); HMM had no signal anyway.
- Per-symbol next-1d quadratic beyond wavelet heterogeneous (3/7 holdout
  positive despite pooled positive); don't overstate quadratic beyond wavelet
  for next-1d.
- No time-of-day/regime stratification; no exchange/tick data; no PnL/cost;
  wavelet feature construction is causal but uses fixed warmup/stride.

## Decision

**MR-5b complete.** Quadratic volatility gain is **not attributable to one
unique term** — `sq_lrv1` is the best single next-1h term; `sq_lrv1h` and
`lrv1h*lrv1d` are the most non-redundant in the full quadratic; parsimonious
4-term models capture part of the gain. **Wavelet energies and quadratic terms
are complementary** for volatility forecasts (quad+wave best; 7/7 symbols;
strong WF), with a particularly large wavelet gain for next-1d RV. **HMM
posteriors add nothing** to forecast accuracy beyond quadratic/wavelet. No
directional or PnL claim.
