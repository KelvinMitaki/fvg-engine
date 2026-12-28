# OpenCode Thread: Multi-Resolution Research Pillar (MR-1 to MR-6)

- **Session ID:** `ses_d4e209f21ffdiX0ygxTZ570wlA`
- **Starting from seq:** `3655`
- **Ending at seq:** `5541`

---

## User (2026-12-27 15:36:33 EAT)

I've reviewed the experiments and I think we're making good progress.

However, I want to revisit one particular aspect of the original research direction: **combining information across different temporal resolutions.**

I don't think we've fully explored this yet.

So far, we've investigated statistical properties at different resolutions, such as variance scaling and autocorrelation. That's useful, but I want to go further.

I want us to investigate whether combining information from different temporal scales reveals relationships that cannot be detected when analysing each scale independently.

For example, consider simultaneously analysing:

- Tick-level data.
- 2-tick, 3-tick, 5-tick and other tick aggregations.
- 1-second and 5-second data.
- 1-minute, 2-minute, 3-minute, 7-minute, 11-minute and other minute aggregations.
- Hourly resolutions, including non-standard intervals.
- Higher-level 4-hour, 8-hour and daily data.

I want us to investigate whether the behaviour at one resolution contains information about subsequent behaviour at another.

Some possible experiments:

1. Does tick-level order-flow or quote behaviour provide predictive information about subsequent 1-minute or 5-minute returns?
2. Can combinations of short-, medium- and long-term volatility measurements identify market regimes more accurately than individual measurements?
3. Are there recurring relationships between price displacement at one resolution and retracement behaviour at another?
4. Can we discover particular combinations of temporal scales that consistently provide better predictive information?
5. Do these relationships change depending on time of day, weekday, volatility regime or market conditions?

### 1. Unconventional mathematical and computational approaches

I also want us to explore mathematical approaches that go beyond conventional technical analysis and standard quantitative trading techniques.

In particular, investigate:

- **Wavelet analysis:** Decompose price and volatility behaviour into different time scales and investigate whether events at particular scales are related to subsequent movements at other scales.
- **Multifractal analysis:** Investigate whether market behaviour exhibits different scaling properties across time horizons, and whether these properties change across market conditions.
- **Information theory:** Measure how much information different temporal scales contain about future market behaviour. Investigate whether combining scales provides additional information beyond what each scale contains independently.
- **Transfer entropy:** Investigate directional information flow between temporal scales. For example, whether short-term market behaviour provides information about subsequent medium-term behaviour, and vice versa.
- **Recurrence quantification analysis:** Investigate whether market behaviour revisits previous states or exhibits recurring patterns in its underlying dynamics.
- **Symbolic regression:** Allow computational methods to discover mathematical relationships between market variables without manually specifying the final equation or relationship in advance.
- **Evolutionary algorithms:** Explore whether computational search can discover useful combinations of variables, transformations and mathematical relationships across different scales. Apply strict controls against overfitting.
- **Hidden-state and regime-transition models:** Investigate whether markets move between latent states with different statistical properties, and whether multiple temporal resolutions improve the identification of those states.
- **Nonlinear dependency modelling:** Investigate relationships between temporal scales that ordinary correlation and linear models might fail to detect.

I don't want these techniques implemented just for the sake of using sophisticated mathematics. Each experiment should have a clear research question, a measurable hypothesis and a way to determine whether the result is meaningful.

I also want you to think beyond this list. If there are other mathematical, statistical, computational or information-theoretic methods that could help uncover hidden relationships in financial time series, investigate them and explain why they are relevant.

### 2. Testing whether multiple resolutions provide additional information

Importantly, don't simply generate hundreds of timeframes and search for whichever combination produces the best historical backtest. That would invite severe overfitting.

We need proper baselines, statistical significance tests, multiple-testing controls, walk-forward validation and an untouched holdout.

One important distinction: I want us to test whether combining different resolutions adds genuine predictive information beyond what the individual resolutions already provide.

For example, compare:

- A model using only tick-level information.
- A model using only 1-minute information.
- A model using only hourly information.
- A model combining all three.

Then determine whether the combined model produces a statistically meaningful improvement out of sample, and whether that improvement survives realistic execution costs.

Where appropriate, measure incremental predictive information using information-theoretic methods, conditional dependence, ablation tests and other suitable techniques.

We should also distinguish between:

- Relationships that are statistically detectable.
- Relationships that improve predictions.
- Relationships that remain stable across different periods and market conditions.
- Relationships that could eventually support profitable trading after execution costs.

These are not the same thing.

### 3. Expanding beyond FX

I also want us to eventually expand this research beyond FX into exchange-traded index futures and other liquid markets, while accounting for their different market structures.

In particular, distinguish between OTC FX quote data and exchange-traded market data. Where suitable data is available, investigate whether trade-level and order-book information reveals relationships that cannot be observed using ordinary price data.

### 4. Research methodology and expected output

Let's create this as a separate research pillar rather than treating it as another minor extension of the existing experiments.

I don't want us to rush into building another trading strategy. I want us to understand whether there are exploitable relationships between different temporal scales first.

For each experiment, document:

1. The research question and hypothesis.
2. The mathematical method being investigated.
3. The data and temporal resolutions used.
4. The experimental design and baseline comparisons.
5. The statistical results and significance.
6. Out-of-sample and walk-forward results.
7. Stability across different periods, instruments and market conditions.
8. Whether the finding adds predictive information beyond existing features.
9. Whether the finding has any plausible practical or trading application.
10. Limitations, potential sources of bias and reasons to reject the hypothesis.

Do not assume that a relationship exists. Equally, don't dismiss an approach simply because it doesn't resemble conventional trading strategies.

The objective is to systematically investigate the mathematical structure of financial markets, discover relationships that may not be obvious through conventional analysis, and determine which findings are genuinely robust.

I want the research to be exploratory in its methods but rigorous in its conclusions.

---

## OpenCode (2026-12-27 15:36:33 EAT)

I’ll set up a dedicated multi-resolution research pillar and run the first experiment: a multi-scale volatility/return predictability study with explicit single-scale baselines, incremental-information tests, walk-forward evaluation and a holdout.

---

## OpenCode (2026-12-27 15:43:14 EAT)

I set up the **multi-resolution research pillar** as a separate track and ran its first experiment, **MR-1**. It produced a real, robust finding: **combining temporal resolutions adds genuine out-of-sample predictive information for volatility — but not for direction.**

## What was set up

- `docs/MULTIRESOLUTION_RESEARCH.md` — pillar charter: research questions, mathematical methods (wavelet, multifractal, information theory, transfer entropy, RQA, nonlinear dependency, hidden-state models, symbolic regression/evolution), the 10-point experiment protocol, split discipline, multiple-testing controls, and data tiers including exchange-traded markets.
- `research/multiresolution/registry.csv` — separate registry:
  - MR-1: multi-scale HAR forecast test (completed)
  - MR-2: information-theoretic / nonlinear incremental information (planned)
  - MR-3: wavelet / multifractal scale structure (planned)
  - MR-4: hidden-state / regime models (planned)
  - MR-5: symbolic regression / evolutionary search (planned)
  - MR-6: exchange-traded futures/order-book expansion (planned)

## MR-1: what was tested

**Question:** Do features from multiple resolutions improve out-of-sample forecasts beyond the best single-resolution model?

- Data: FX7 M1 bars 2020–2026 aggregated to 15-minute intervals (791,358 rows).
- Features at four scales:
  - `rv1m`: mean absolute 1-minute return inside the 15m interval
  - `rv15m`: realized volatility over the 15m interval
  - `rv1h`: realized volatility over the last 4 intervals
  - `rv1d`: previous NY day’s realized volatility
  - returns at 1m/15m/1h/1d
- Targets:
  - next-15m realized volatility (log)
  - next-1h realized volatility (log)
  - next-15m return (bps)
- Models: constant mean; single-scale models (`1m`, `15m`, `1h`, `1d`); `combined_vol` (all four volatility scales); `combined_vol_ret` (volatility + returns).
- Fit on dev 2020–2023, evaluated on validation 2024–2025 and untouched holdout 2026, plus **expanding yearly walk-forward 2022–2026**. Best single-scale model selected on validation only.

### Volatility results — combining resolutions clearly adds information

OOS R² vs constant:

| Target | Split | Best single (1h) | Combined vol | Combined vol+ret | ΔMSE vs best | DM t |
|---|---|---:|---:|---:|---:|---:|
| Next 15m RV | Val | .6354 | **.6667** | .6671 | .01188 | +22.67 |
| Next 15m RV | Holdout | .6435 | **.6837** | .6840 | .01662 | +21.59 |
| Next 1h RV | Val | .6025 | **.6518** | .6522 | .01541 | +23.38 |
| Next 1h RV | Holdout | .6380 | **.6986** | .6988 | .02139 | +21.17 |

- The 1h scale is the strongest single scale, but adding the 1m, 15m and 1d scales improves R² by **3–6 percentage points** on validation and holdout.
- Incremental MSE gains are highly significant under day-clustered DM tests (t > 21).
- Adding return features on top of volatility features adds essentially nothing (`.6667 → .6671`, `.6837 → .6840`).

**Expanding walk-forward R² (1h → combined):**

| Target | 2022 | 2023 | 2024 | 2025 | 2026 |
|---|---:|---:|---:|---:|---:|
| Next 15m RV | .620 → **.645** | .572 → **.605** | .662 → **.693** | .590 → **.622** | .616 → **.658** |
| Next 1h RV | .658 → **.704** | .531 → **.583** | .620 → **.668** | .565 → **.617** | .606 → **.668** |

Every walk-forward year shows the same improvement, including the 2026 holdout.

### Direction results — essentially nothing

| Target | Split | Best single (15m) | Combined |
|---|---|---:|---:|
| Next 15m return | Val | .0001 | .0000 |
| Next 15m return | Holdout | .0003 | .0003 |

Multi-scale return features do not predict direction; R² is essentially zero. This is a clean separation: **predictable volatility structure, no directional edge.**

## What this means

- **This is the first clear positive discovery from the new pillar:** temporal scales carry non-redundant information for volatility forecasting. It is not just “volatility is persistent”; the combined multi-scale model beats the best single-scale model out of sample, in every walk-forward year.
- It is **not a trading strategy**: there is no directional PnL, no transaction-cost model, and a volatility forecast only helps position sizing, stop sizing, expected range, execution timing, or regime classification. The practical use must be tested by conditioning a future genuinely positive directional signal on the volatility forecast.
- Caveats: linear OLS only; pooled across pairs (per-symbol/regime breakdown is next); RV from M1 close returns rather than ticks/order flow; high R² partly reflects volatility clustering and intraday seasonality.

## Files

- `scripts/research/multi_resolution_har.py`
- `research/multiresolution/2026-12-27-MR-1.md`
- `research/multiresolution/registry.csv`
- `docs/MULTIRESOLUTION_RESEARCH.md`
- Local output: `data/research/multi_resolution_mr1/`

## Next

1. **MR-1 extension:** per-symbol and regime/time-of-day stability of the incremental volatility gain; test whether the volatility forecast adds value when conditioning a simple execution/timing rule.
2. **MR-2 — Information theory / nonlinear incremental information:** mutual information, conditional MI and transfer entropy across scales with permutation/surrogate nulls; test whether nonlinear scale-to-scale dependence adds information beyond the linear HAR model.
3. **MR-3 — Wavelet / multifractal scale structure** with phase-randomised surrogates.
4. **MR-4 — hidden-state/regime models** using multi-resolution features.
5. Later: **MR-6 exchange-traded futures/order-book data** to compare market structures.

---

## User (2026-12-27 15:49:32 EAT)

okay, we can continue

---

## OpenCode (2026-12-27 15:49:32 EAT)

I’ll run MR-2 next — an information-theoretic/transfer-entropy test of whether multi-scale features add information beyond the 1-hour scale. First I’ll save the MR-1 feature panel so we can reuse it.

---

## OpenCode (2026-12-27 15:53:08 EAT)

Now I’ll run MR-2: information-theoretic conditional dependence and transfer entropy across the MR-1 scales, with day-level permutation nulls.

---

## OpenCode (2026-12-27 15:55:34 EAT)

The MR-2 script ran, but I found two things to fix: missing `target_rv1h` values in the panel need safe parsing (done), and I want to to optimize the permutation loops so we can run enough permutations for proper multiple-testing control, plus add split-stability and per-symbol checks. Let me rewrite it with a compact contingency-table approach.

---

## OpenCode (2026-12-27 15:56:19 EAT)

The rewritten script is fast (~15s for 9 permutations including data prep). Actual effect sizes match the first run. I'll now launch the full 999-permutation run in the background for proper multiple-testing resolution.

---

## OpenCode (2026-12-27 15:56:24 EAT)

I’ve launched the full **MR-2** run (999 circular-shift permutations, 18 tests, val/holdout + per-symbol stability) in the background. Preliminary 9-permutation results already show the full effect pattern:

- **Volatility scales:** very strong dependence (e.g., `MI_vol_joint4 ≈ 0.242 nats`, `CMI` beyond 1h ≈ 0.042 nats), consistent across all 7 pairs and both val/holdout.
- **Return scales:** statistically detectable only because N is huge, but tiny in magnitude (`MI_ret_joint4 ≈ 0.0177 nats`, <2% of target entropy).
- **Transfer entropy:** short-scale → next 1h RV is strong (~0.038–0.040 nats); `ret15 → future 1h RV` is tiny (~0.004 nats).

I’ll finalize the note, registry, and report once the permutation run completes.

---

## OpenCode (2026-12-27 15:58:50 EAT)

## MR-2 — Information-theoretic cross-scale dependence

**High-level result:** Cross-scale information is strong, robust, and incremental for **volatility**, but statistically detectable yet economically negligible for **directional returns**. All 18 pre-specified tests exceeded all 999 permutations (`p = q = 0.001`, passing Bonferroni threshold `0.00278`).

### What was tested

- Data: MR-1 feature panel — FX7 M1 2020–2026 aggregated to 15-minute intervals, features at **1m / 15m / 1h / 1d**.
- Evaluation: val 2024–2025 + untouched holdout 2026 (**342,182 rows**, **334,628** consecutive 15m TE pairs).
- States: per-symbol 3-bin tertiles computed on dev only, after symbol×hour-of-day mean adjustment.
- Method:
  - Mutual information `MI` between scale states and next-15m RV / return states.
  - Conditional MI `CMI` beyond current 1h volatility state.
  - Transfer entropy `TE(source_t → next-1h RV | current 1h state)`.
- Null: **999 circular row-shift permutations per symbol**, preserving each source’s autocorrelation and marginals while breaking target alignment.
- Multiple-testing controls: permutation p-values, BH-FDR q-values, Bonferroni threshold, plus effect sizes relative to target entropy.

### Volatility: strong incremental cross-scale information

| Statistic | Actual (nats) | Null mean | Val | Holdout |
|---|---:|---:|---:|---:|
| MI_vol_1m | 0.175880 | 0.004213 | 0.181039 | 0.157955 |
| MI_vol_15m | 0.173456 | 0.004214 | 0.179464 | 0.153910 |
| MI_vol_1h | 0.200136 | 0.005352 | 0.210728 | 0.171515 |
| MI_vol_1d | 0.091907 | 0.007543 | 0.097997 | 0.071501 |
| **MI_vol_joint4** | **0.242420** | 0.009596 | 0.252306 | 0.213355 |
| CMI_vol_1m given 1h | 0.026941 | 0.000434 | 0.025738 | 0.028273 |
| CMI_vol_15m given 1h | 0.025780 | 0.000436 | 0.024915 | 0.026393 |
| CMI_vol_1d given 1h | 0.017986 | 0.003840 | 0.018276 | 0.015522 |
| **CMI_vol_joint3 given 1h** | **0.042284** | 0.004243 | 0.041578 | 0.041841 |

- Joint 4-scale MI = **0.2424 nats** = **24.2% of target entropy** `H(rv_next15) = 1.0014`.
- Increment over the best single scale (1h) is **0.0423 nats** = **4.2% of target entropy** — and matches `CMI(joint 1m+15m+1d | 1h)` exactly, confirming internal consistency.
- Every scale adds conditional information beyond 1h; all 7 pairs are positive and val/holdout values are consistent.

### Transfer entropy: short-scale volatility → future 1h volatility

| Statistic | Actual (nats) | Null mean | Val | Holdout |
|---|---:|---:|---:|---:|
| TE_rv1 → next rv1h \| rv1h | 0.038422 | 0.000564 | 0.038726 | 0.037079 |
| **TE_rv15 → next rv1h \| rv1h** | **0.039869** | 0.000565 | 0.040241 | 0.038425 |
| TE_rv1d → next rv1h \| rv1h | 0.012282 | 0.000994 | 0.012902 | 0.010225 |
| TE_ret15 → next rv1h \| rv1h | 0.003883 | 0.000074 | 0.003523 | 0.004561 |

Strong directional information flow from 1m/15m volatility state into next-1h volatility state conditional on current 1h state. Return-to-volatility TE is ~10× smaller.

### Returns: statistically detectable, economically tiny

| Statistic | Actual (nats) | Null mean | Val | Holdout |
|---|---:|---:|---:|---:|
| MI_ret_1m | 0.006214 | 0.000061 | 0.006290 | 0.005896 |
| MI_ret_15m | 0.007751 | 0.000060 | 0.007463 | 0.007924 |
| MI_ret_1h | 0.007643 | 0.000059 | 0.007650 | 0.007275 |
| MI_ret_1d | 0.000820 | 0.000048 | 0.000773 | 0.000817 |
| **MI_ret_joint4** | **0.017656** | 0.000409 | 0.017815 | 0.017349 |

- Return MI is detectable because `N = 342,182`, but joint4 is only **1.6% of target return entropy** (`H = 1.0878` nats).
- This is consistent with MR-1’s directional R² ≈ 0.000 and is not economically meaningful.

### Stability

- All 7 symbols positive on every statistic.
- Per-symbol ranges:
  - `MI_vol_joint4`: **0.1460–0.3412** (median 0.1924)
  - `CMI_vol_joint3_given_1h`: **0.0321–0.0497** (median 0.0357)
  - `MI_ret_joint4`: **0.0095–0.0257** (median 0.0194)
  - `TE_rv15→rv1h_next`: **0.0329–0.0463** (median 0.0374)
  - `TE_ret15→rv1h_next`: **0.0031–0.0059** (median 0.0035)
- Val and 2026 holdout replicate in direction and magnitude.

### Interpretation and limitations

- **Volatility: genuine multi-scale structure.** Combined scales carry information beyond the strongest single scale, consistent with MR-1’s linear HAR improvement. Useful for volatility forecasting, expected-range estimation, sizing, and execution-timing features.
- **Direction: no meaningful edge.** Tiny return MI is statistically detected but far too small for trading; no PnL/cost claim is made.
- **Caveats:** 3-bin discretisation; MI captures linear and nonlinear dependence together, so a residual-based test would be needed to isolate pure nonlinear gain; no time-of-day/regime stratification yet; no tick/order-flow data yet.

### Files updated

- `scripts/research/multi_resolution_info.py`
- `research/multiresolution/2026-12-27-MR-2.md`
- `research/multiresolution/registry.csv` — MR-2 marked `completed_vol_yes_return_tiny`
- `docs/MARKET_DISCOVERY.md` — MR-2 summary added
- Outputs: `data/research/multi_resolution_mr2/{report.md,info_stats.csv,info_stats_by_symbol.csv}`

**Next:** MR-3 wavelet/multifractal scale structure with phase-randomised surrogates, plus a follow-up nonlinear-residual and regime/time-of-day stratification test.

---

## User (2026-12-27 16:09:31 EAT)

okay cool, we can proceed to the next step

---

## OpenCode (2026-12-27 16:09:31 EAT)

I’ll move to **MR-3: wavelet and multifractal scale structure with surrogate controls**. First, let me inspect the data grid and check what utilities exist so I design the test correctly.

---

## OpenCode (2026-12-27 16:12:48 EAT)

The 15m grid rebuild now includes Mondays (~168k intervals per pair vs ~113k in the MR-1 panel). I’ll save a clean trading-time panel for both waveform and multifractal analyses.

---

## OpenCode (2026-12-27 16:15:10 EAT)

The complete 15m panel is built (1,178,730 intervals across FX7) and the script prototypes check out (FFT reconstruction exact, causal wavelet computation fast). I’ll launch both MR-3A (wavelet forecasts) and MR-3B (multifractal/DFA with surrogates) now.

---

## OpenCode (2026-12-27 16:15:33 EAT)

Both MR-3 components are running in the background: the causal MODWT wavelet forecast models (MR-3A) and the block/rolling MF-DFA with phase-randomized and shuffled surrogates (MR-3B). I’ll analyze and document them as soon as they finish.

---

## OpenCode (2026-12-27 16:17:04 EAT)

MR-3A first pass shows a small but consistent incremental volatility gain from wavelet energies (e.g., next-1h RV R² .64145→.64417 val, .64928→.65194 holdout; DM t ≈ +7.3–7.5), with no directional improvement. I’m rerunning it with per-symbol stability tables while the multifractal/surrogate run finishes.

---

## OpenCode (2026-12-27 16:17:15 EAT)

MR-3B finished: observed multifractal width is strongly above both nulls (0.246 vs 0.055 phase-randomized, 0.171 shuffled), but rolling DFA features add essentially no consistent OOS forecast value beyond HAR. Waiting for the per-symbol wavelet rerun to complete, then I’ll finalize MR-3 notes and report.

---

## OpenCode (2026-12-27 16:19:09 EAT)

## MR-3 — Wavelet & multifractal scale structure

**High-level result:** Wavelet scale energies add a **small but robust out-of-sample volatility forecast gain** beyond HAR (especially next-1h RV), while FX 15m returns show **genuine multifractal width beyond surrogate nulls** — but neither produces a directional edge, and rolling DFA/multifractal features do not add consistent forecast value.

### Data correction while preparing MR-3

The MR-1/MR-2 HAR panel had accidentally dropped Mondays: Sunday's short session had <80 intervals, making `prev_day_rv = None`, which skipped all Monday rows. I recorded the caveat in the MR-1/MR-2 notes and rebuilt a complete 15m trading-time panel directly from M1:

- **1,178,730 intervals** across FX7, ~168k per pair, Mondays included.
- Overnight/weekend gaps are treated as the next interval's return (trading-time convention).
- MR-3 uses this complete panel.

### MR-3A — Causal MODWT wavelet energy forecasts

- 10-level **causal db4 MODWT** on 15m returns (past lags only — verified no lookahead).
- Features: log trailing-1-day energy at each of 10 dyadic scales (~30m to ~21d).
- HAR baseline: log `rv1`, `rv15`, `rv1h`, `rv1d`.
- Targets: next-15m RV, next-1h RV, next-15m return.
- Sample: 281,812 rows every 4th interval (dev 154,856 / val 85,126 / holdout 41,830).

| Target | Split | HAR R² | HAR+wave R² | Wave-only R² | ΔMSE | DM t | p |
|---|---|---:|---:|---:|---:|---:|---:|
| next-15m RV | val | 0.63710 | **0.63808** | 0.28833 | +0.000383 | 5.63 | 1.8e-8 |
| next-15m RV | holdout | 0.63790 | **0.63885** | 0.36048 | +0.000381 | 5.76 | 8.6e-9 |
| next-1h RV | val | 0.64145 | **0.64417** | 0.34463 | +0.000872 | 7.45 | 9.2e-14 |
| next-1h RV | holdout | 0.64928 | **0.65194** | 0.42533 | +0.000897 | 7.30 | 2.8e-13 |
| next-15m return | val | -0.00042 | -0.00055 | -0.00014 | -0.003789 | -2.31 | 0.021 |
| next-15m return | holdout | 0.00070 | 0.00047 | -0.00023 | -0.005049 | -2.61 | 0.0089 |

- **Volatility: genuine but small incremental gain** — ~0.001 R² for next-15m RV, ~0.0027–0.0030 R² for next-1h RV; relative MSE reduction ~0.3% and ~0.76%.
- **Per-symbol stability:** next-1h RV positive in **7/7 symbols** in both val and holdout (ΔR² 0.00145–0.00411 val; 0.00028–0.00609 holdout). Next-15m RV 7/7 val, 6/7 holdout.
- **Walk-forward 2022–2026:** HAR+wave beats HAR in **every year** for both volatility targets (e.g., next-1h R²: 2022 .72252→.72410; 2024 .66316→.66621; 2026 .62434→.62688).
- **Direction: no gain** — return R² ≈0; adding wavelet features slightly worsens (DM t negative, 1/7 symbols positive).

### MR-3B — MF-DFA and surrogate controls

Block MF-DFA on 286 non-overlapping 4,096-bar blocks; width `ΔH = H(-4) − H(4)`, compared with 19 phase-randomised (power-spectrum preserving) and 19 shuffled (amplitude-distribution preserving) surrogates per block:

| Group | Blocks | Obs width | Phase width | Shuffle width | Obs−phase | t | Obs−shuffle | t |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| all | 286 | **0.2455** | 0.0550 | 0.1707 | +0.1905 | 53.3 | +0.0748 | 23.6 |
| dev | 168 | 0.2435 | 0.0543 | 0.1602 | +0.1891 | 40.5 | +0.0833 | 20.9 |
| val | 84 | 0.2524 | 0.0557 | 0.1868 | +0.1967 | 27.4 | +0.0656 | 11.2 |
| holdout | 34 | 0.2388 | 0.0566 | 0.1827 | +0.1822 | 24.5 | +0.0561 | 5.8 |

- Observed multifractal width is **far above both nulls**: 100% of blocks exceed phase mean; 92% exceed shuffle mean.
- Stable across dev/val/holdout and all 7 symbols (100% blocks above phase in every symbol).
- H(2) ≈ **0.496** (phase 0.497, shuffle 0.504) — no long-range second-moment persistence; multifractality is real nonlinear/scale-dependent structure.

### Rolling DFA/multifractal forecasts — no consistent incremental value

Rolling window 2,048 bars, stride 96 bars (~daily), 12,125 rows; features H(2) and ΔH.

| Target | Split | HAR R² | HAR+DFA R² | ΔMSE | DM t | p |
|---|---|---:|---:|---:|---:|---:|
| next-1h RV | val | 0.64104 | 0.64183 | +0.000253 | 1.87 | 0.061 |
| next-1h RV | holdout | 0.68695 | 0.68701 | +0.000022 | -0.16 | 0.876 |
| next-1d RV | val | 0.55346 | 0.55437 | +0.000146 | 1.75 | 0.080 |
| next-1d RV | holdout | 0.66769 | 0.66726 | -0.000089 | -0.98 | 0.329 |
| next-1d return | val | -0.00005 | -0.00035 | -0.000780 | -0.54 | 0.590 |
| next-1d return | holdout | -0.00211 | -0.00296 | -0.001719 | -0.66 | 0.507 |

- Val improvements are marginal and **fail to replicate in holdout** (sign flips on all targets); walk-forward is mixed/small.
- Conclusion: multifractal width is a real statistical property, not a useful predictor beyond HAR at these horizons.

### Takeaways

- **Statistically detectable / real:** multifractal width beyond phase/shuffle nulls; wavelet scale energies carry information beyond HAR.
- **Improves OOS predictions:** wavelet → small but consistent volatility forecast gain; DFA → no; direction → no.
- **Stable across periods/instruments:** wavelet next-1h gain positive 7/7 symbols and every WF year; block MF-DFA width positive across all periods/symbols.
- **Tradable:** not established — no directional signal, no PnL/cost test; wavelet gain is a small volatility/risk-model improvement, not a strategy.

### Files updated

- `scripts/research/mr3_build_panel.py`
- `scripts/research/multi_resolution_wavelet.py`
- `scripts/research/multi_resolution_multifractal.py`
- `research/multiresolution/2026-12-27-MR-3.md`
- `research/multiresolution/registry.csv` — MR-3 completed with decision `wavelet_small_vol_gain_mf_real_not_predictive`
- `docs/MARKET_DISCOVERY.md` — MR-3 summary and panel caveat
- Outputs under `data/research/multi_resolution_mr3/`

**Next:** MR-4 — hidden-state / regime-transition models using multi-resolution features (HMM/Markov-switching/change-point comparisons against single-scale baselines), then later MR-5 constrained symbolic/evolutionary search and MR-6 exchange-traded/order-book data.

---

## User (2026-12-27 16:35:08 EAT)

okay cool, we can proceed to the next step

---

## OpenCode (2026-12-27 16:35:08 EAT)

Moving to **MR-4: hidden-state / regime-transition models**. I’ll fit Gaussian HMMs on single-scale vs multi-scale features, evaluate causal filtered-state forecasts and future-regime classification, and compare against HAR and threshold baselines.

---

## OpenCode (2026-12-27 16:38:07 EAT)

The HMM prototype is working and fast (~0.2s/EM iteration per symbol). I’m launching the full MR-4 run with six HMM variants (single-scale 15m/1h/1d, multi-scale K2, multi-scale K3, and vol+return features) plus calibrated regime-classification and forecast comparisons.

---

## OpenCode (2026-12-27 16:38:11 EAT)

MR-4 is running in the background. Once it finishes I’ll inspect the HMM diagnostics, regime-classification metrics, incremental forecast tests, and then add walk-forward validation for the key models.

---

## OpenCode (2026-12-27 16:41:28 EAT)

The first MR-4 pass revealed a calibration bug: the Newton step sign in the logistic calibration was inverted, flipping/shuffling some classification scores (impossible AUCs like 0.26). The HMM fits themselves and regression results are unaffected. I’ll fix the calibration and rerun the evaluation.

---

## OpenCode (2026-12-27 16:41:56 EAT)

The calibration sign is fixed and verified on synthetic data (recovers ~(-0.5, 1.0)). I’ll rerun MR-4 so the regime-classification metrics are clean; HMM fits and regression results will replicate.

---

## OpenCode (2026-12-27 16:42:05 EAT)

The corrected MR-4 rerun is in progress. Once it completes I’ll review the clean classification and regression metrics, then run walk-forward validation for the key HMM comparisons.

---

## OpenCode (2026-12-27 16:45:29 EAT)

The corrected results show a clear pattern: multi-scale HMMs improve **next-1h** high-vol regime classification substantially (AUC ~0.88 vs ~0.85 single-15m/1h, ~0.75 single-1d), while the **single-1d** HMM is best for next-1d regimes. Forecast gains beyond HAR remain negligible. I’ll now add per-symbol checks and expanding-year walk-forward validation for the key models.

---

## OpenCode (2026-12-27 16:46:26 EAT)

The extension (per-symbol stability + 2022–2026 expanding-year walk-forward HMMs) is running. It will tell us whether the multi-scale regime-identification advantage holds across symbols and out-of-sample years, and whether any forecast gain survives walk-forward.

---

## OpenCode (2026-12-27 16:52:56 EAT)

## MR-4 — Hidden-state / regime-transition models

**High-level result:** Combining resolutions improves **short-horizon regime identification** — a multi-scale HMM identifies next-1h high-volatility regimes better than any single-scale HMM, across all 7 pairs and every walk-forward year — but **not daily regimes**, where the single 1d-scale HMM is best. Hidden-state probabilities add **no robust forecast information beyond HAR**, and return features add nothing.

### Design

- Data: FX7 complete 15m trading-time panel sampled at ~1h cadence (`stride=4`): **294,349 rows** (dev 167,554; val 85,126; holdout 41,669).
- Features z-scored per symbol on dev only.
- Models: Gaussian diagonal HMMs fit by Baum-Welch EM on dev 2020–2023:
  - Single-scale: `single_15m`, `single_1h`, `single_1d`
  - Multi-scale: `multi_vol` (1m/15m/1h/1d volatility), `multi_vol_K3`, `multi_vol_ret` (adds 15m/1h/1d returns)
- Causal evaluation: forward-filtered posteriors `P(state | x_{1:t})`.
- Regime labels: next-1h and next-1d RV above per-symbol dev median.
- Baselines: HAR (vol/return), current-1d-vol threshold (`thr1d`).
- Validation: dev-fit val/holdout, per-symbol checks, and expanding yearly walk-forward 2022–2026 with HMMs refit each year on prior data.

### HMM diagnostics

| Model | K | diag persistence | State duration (~h) | State means (z) |
|---|---:|---|---|---|
| single_15m | 2 | .9249/.9161 | 13.3 / 11.9 | [-.612] vs [.684] |
| single_1h | 2 | .9246/.9196 | 13.3 / 12.4 | [-.685] vs [.731] |
| single_1d | 2 | .9927/.9905 | 136.7 / 105.4 | [-.678] vs [.882] |
| multi_vol | 2 | .8868/.8736 | 8.8 / 7.9 | low across 4 scales vs high across 4 |
| multi_vol_K3 | 3 | .7665/.6802/.7368 | 4.3 / 3.1 / 3.8 | low/mid/high separated |

Multi-scale states switch faster (~8h) than daily states (~4–6 days), which explains why they help short-horizon regime classification but not daily regimes.

### Regime classification — future high-vol state

**Next-1h regime:**

| Model | AUC val / holdout | Brier val / holdout | LogLoss val / holdout |
|---|---:|---:|---:|
| thr1d | .6902 / .6645 | .2011 / .1931 | .5924 / .5756 |
| single_15m | .8526 / .8348 | .1475 / .1433 | .4536 / .4463 |
| single_1h | .8496 / .8308 | .1486 / .1453 | .4557 / .4504 |
| single_1d | .7514 / .7276 | .1947 / .1869 | .5770 / .5613 |
| **multi_vol** | **.8782 / .8572** | **.1306 / .1295** | **.4113 / .4104** |
| multi_vol_K3 | .8709 / .8464 | .1313 / .1324 | .4223 / .4287 |
| multi_vol_ret | .8712 / .8534 | .1359 / .1326 | .4268 / .4207 |

- Multi_vol beats single_15m on Brier by .01684/.01372 (DM t **27.68/17.18**), single_1h by .01799/.01576 (t **26.19/20.60**), single_1d by .06405/.05739 (t **41.50/30.58**).
- **Per-symbol:** multi_vol beats single_15m in **7/7 symbols** in both val and holdout; single_1d beats multi in **0/7**.
- **Walk-forward pooled 2022–2026:** multi_vol AUC **.8837**, Brier .1352 vs single_15m .8565/.1524, single_1d .7600/.1986, threshold .6909/.2070. Multi_vol wins every year: AUC .8717/.8645/.8774/.8738/.8580 vs single_15m .8452/.8261/.8515/.8461/.8340.

**Next-1d regime:**

| Model | AUC val / holdout | Brier val / holdout | LogLoss val / holdout |
|---|---:|---:|---:|
| thr1d | .7399 / .7132 | .1751 / .1621 | .5349 / .5053 |
| single_15m | .7474 / .7378 | .1896 / .1762 | .5624 / .5316 |
| single_1d | **.8046 / .7708** | **.1646 / .1492** | **.5112 / .4745** |
| multi_vol | .7533 / .7420 | .1854 / .1715 | .5530 / .5214 |
| multi_vol_K3 | .7323 / .7187 | .1924 / .1816 | .5752 / .5538 |

- **Single_1d is best for daily regimes:** multi_vol vs single_1d Brier difference −.02086/−.02231 (DM t **−4.70/−4.64**; multi worse).
- Per-symbol: single_1d beats multi in **7/7 val**, **6/7 holdout**.
- WF pooled 2022–2026: single_1d AUC **.8344**, Brier .1612 vs multi_vol .7596/.1942; single_1d wins every year.

### Forecast increment beyond HAR — negligible

|| HAR R² | HAR+multi_vol R² | HAR+multi_vol_K3 R² |
|---|---:|---:|---:|
| next-15m RV val | .63933 | .63933 | .63941 |
| next-15m RV holdout | .64165 | .64176 | .64180 |
| next-1h RV val | .64418 | .64417 | .64417 |
| next-1h RV holdout | .65310 | .65311 | .65319 |
| next-1d RV val | .55024 | .55166 | .55265 |
| next-1d RV holdout | .65802 | .65789 | .65847 |
| next-15m return | ~0 | ~0 | ~0 |

- Walk-forward pooled DM (2022–2026): HAR+multi_vol vs HAR:
  - next-15m RV: ΔMSE −.000005, t −0.57 (ns)
  - next-1h RV: ΔMSE −.000030, t **−5.38** (slightly worse)
  - next-1d RV: ΔMSE +.000043, t 0.56 (ns)
  - next-15m return: t −0.73 (ns)
- Per-symbol ΔR² flips sign across symbols; no consistent forecast improvement.
- **Conclusion:** HMM regime probabilities are nonlinear functions of the same volatility features already in HAR and add no robust predictive alpha.

### Interpretation

- **Regime identification:** multi-resolution features genuinely improve **next-1h latent volatility-regime identification** (AUC ~.88, Brier ~.13, beating single-scale and threshold; 7/7 pairs; all WF years). For **next-1d regimes**, the dedicated **single daily-scale HMM** is better — more scales is not universally better; it depends on the forecast horizon.
- **Forecast/trading:** No incremental forecast improvement beyond HAR; no directional edge; no PnL or cost test. Regime posteriors are useful as a short-horizon risk/execution-timing feature, not a standalone strategy.
- **Returns:** adding return features to the HMM does not improve regime identification.

### Limitations

- Latent states are unsupervised; evaluation depends on dev-median future-vol labels.
- Gaussian diagonal emissions; K=2 primary; EM local optima possible.
- Multi-scale HMM yields faster-switching states (~8h), not slow daily regimes.
- No time-of-day/regime stratification, tick/order-book or exchange data; no PnL/cost validation.

### Files updated

- `scripts/research/multi_resolution_hmm.py`
- `scripts/research/multi_resolution_hmm_ext.py`
- `research/multiresolution/2026-12-27-MR-4.md`
- `research/multiresolution/registry.csv` — MR-4 marked `completed_multiscale_short_regime_no_forecast`
- `docs/MARKET_DISCOVERY.md` — MR-4 summary added
- Outputs: `data/research/multi_resolution_mr4/`

**Next:** MR-5 constrained symbolic/evolutionary search (with nested walk-forward and trial-count controls), or MR-6 exchange-traded futures/order-book data for market-structure expansion.

---

## User (2026-12-27 17:41:16 EAT)

okay cool, we can proceed to the next step

---

## OpenCode (2026-12-27 17:41:16 EAT)

Moving to **MR-5: constrained symbolic/evolutionary search**. I’ll implement a small expression-tree GP search for nonlinear cross-scale corrections to HAR, with nested walk-forward search, trial counting, a quadratic nonlinear baseline, and a return-target negative control.

---

## OpenCode (2026-12-27 17:44:28 EAT)

MR-5 is running in the background: 10 evolutionary searches (primary dev targets, nested WF years, and permuted-residual null searches) with trial counting and quadratic/return controls. I’ll report the formulas and OOS results when it finishes.

---

## OpenCode (2026-12-27 17:45:31 EAT)

MR-5 finished quickly. The evolutionary search did **not** find a stable edge over HAR (mixed walk-forward; y_lrv1h formula failed holdout; return control failed as expected), but the predefined **HAR+quadratic** nonlinear baseline showed a notable OOS volatility improvement. I’ll verify that quadratic result carefully (significance, per-symbol, walk-forward) before finalizing MR-5.

---

## OpenCode (2026-12-27 17:45:54 EAT)

The quadratic-baseline verification is running. MR-5 itself shows the GP search is unstable across walk-forward folds, while one simple formula for next-15m RV (`abs(lrv15 - lrv1)`) generalized to holdout but was still dominated by the quadratic HAR baseline. I’ll report both once the verification finishes.

---

## OpenCode (2026-12-27 17:47:37 EAT)

## MR-5 — Constrained symbolic/evolutionary search

**High-level result:** The evolutionary symbolic search found **no robust incremental OOS edge beyond HAR** — the primary next-1h RV formula failed holdout, walk-forward formulas changed every year, and the return negative control failed as expected. However, the pre-specified **HAR+quadratic** nonlinear baseline turned out to be a **robust positive discovery**: quadratic volatility cross-terms/squares improve out-of-sample volatility forecasts significantly across symbols and walk-forward years, with no directional gain.

### Design

- Data: FX7 complete 15m panel sampled `stride=8` (~2h cadence): **147,176 rows** (dev 83,778; val 42,564; holdout 20,834).
- Features: 8 standardized features at 1m/15m/1h/1d vol and returns; z-scored per symbol on inner-train only.
- Search: expression-tree GP with `+,-,*,protected /,sq,abs`, depth ≤4, ≤10 nodes, pop=72 × gens=20, one fixed seed; every unique expression counted (`668–861` unique trials per search).
- Fitness: OLS(HAR + `a+b*f`) residual correction via Frisch-Waugh-Lovell on capped subsamples; top 12 re-ranked on full inner-validation year.
- Nested walk-forward 2022–2026: inner-train `< y−1`, inner-val `y−1`, formula frozen, coefficients refit on train `< y`, tested year `y`.
- Primary dev fold (y=2024): inner train 2020–2022, inner val 2023; frozen formula evaluated on val 2024–25 and untouched 2026.
- Controls: linear HAR, HAR+quadratic (4 linear + 4 squares + 6 products = 14 terms), 3 permuted-residual null searches, next-15m return negative control.

### MR-5A — Symbolic search results

| Target | Split | HAR R² | HAR+quad R² | HAR+sym R² | sym ΔMSE | DM t vs HAR | p |
|---|---|---:|---:|---:|---:|---:|---:|
| next-1h RV | val 2024–25 | .64887 | **.65514** | .64941 | +.000176 | 1.42 | .1545 |
| next-1h RV | holdout 2026 | .65341 | **.65946** | .65317 | −.000082 | −0.97 | .3322 |
| next-15m RV | val 2024–25 | .64192 | **.64763** | .64384 | +.000754 | 4.64 | ~0 |
| next-15m RV | holdout 2026 | .64369 | **.64941** | .64550 | +.000731 | 3.48 | .0005 |
| next-15m return | val | −.00065 | −.00880 | −.00186 | −.033832 | −1.65 | .0983 |
| next-15m return | holdout | .00026 | .00082 | −.00032 | −.013360 | −1.08 | .2811 |

- Primary next-1h formula `(lrv1d - abs(((lrv15 + ret1) + ret1)))` had inner-validation significance even after trial adjustment (`2.5e-7 × 715 ≈ .00018`), yet failed on val/holdout — a clear selection-overfitting warning.
- One simple next-15m formula `abs((lrv15 - lrv1))` did generalize to val/holdout (R² +.0019/.0018), but was **dominated by the quadratic baseline** (DM vs quad −4.48/−3.67).
- Return negative control: no OOS gain.
- Nested WF 2022–2026 for next-1h RV produced a different formula each year, with DM t: **−3.87 (2022), 0.58 (2023), 1.29 (2024), 0.62 (2025), 2.01 (2026)** — no stable relationship.
- Null calibration: actual best val-sub gain .000761 exceeded all 3 permuted-residual searches (best nulls ≈ −.000001/−.000058/−.000050; p=.25 with 3 perms — resolution limited).

### MR-5B — Verified quadratic HAR discovery

Quadratic HAR = 4 log-vol features + squares + pairwise products (14 terms), OLS; verified separately.

| Target | Split | HAR R² | HAR+quad R² | DM t | p | Per-symbol ΔR²>0 |
|---|---|---:|---:|---:|---:|---|
| next-1h RV | val | .64887 | **.65514** | 7.62 | 2.5e-14 | **7/7** (median +.00604) |
| next-1h RV | holdout | .65341 | **.65946** | 3.98 | 6.9e-5 | **7/7** (median +.00616) |
| next-15m RV | val | .64192 | **.64763** | 4.98 | 6.5e-7 | **7/7** (median +.00466) |
| next-15m RV | holdout | .64369 | **.64941** | 4.03 | 5.6e-5 | **7/7** (median +.00861) |
| next-1d RV | val | .55065 | **.55969** | 6.92 | 4.4e-12 | — |
| next-1d RV | holdout | .65818 | **.66290** | 4.83 | 1.3e-6 | — |
| next-15m return | val | −.00065 | −.00880 | −2.50 | .012 | negative control |
| next-15m return | holdout | .00026 | .00082 | −0.52 | .603 | negative control |

**Expanding WF 2022–2026 (quad vs HAR, DM t):**

| Target | 2022 | 2023 | 2024 | 2025 | 2026 | Pooled DM t | p |
|---|---:|---:|---:|---:|---:|---:|---:|
| next-1h RV | 2.96 | 5.43 | 6.72 | 3.89 | 3.49 | **9.44** | 3.6e-21 |
| next-15m RV | −0.40 | 1.73 | 4.30 | 2.93 | 3.64 | 1.97 | .0487 |
| next-1d RV | −0.42 | 5.18 | 5.31 | 4.32 | 4.88 | 8.76 | 1.9e-18 |
| next-15m return | −1.12 | −2.18 | −2.02 | −0.87 | −0.72 | negative | — |

- Nonlinear volatility interactions/squares add real, stable forecast information: next-1h RV positive in **all 5 WF years and 7/7 symbols**, next-15m/1d positive in 4/5 years; return control shows no gain.
- This was a pre-specified baseline, not an evolved symbolic formula — the symbolic search did not beat it.

### Interpretation

- **Statistically detectable / predictive improvement:** quadratic HAR does improve OOS volatility forecasts beyond linear HAR (~+.005–.009 R²; 1–2% MSE reduction depending target); no return improvement.
- **Stable across periods/instruments:** quadratic next-1h gain is positive every WF year and 7/7 symbols in val & holdout; symbolic formulas are unstable across folds.
- **Tradable:** not tested — no PnL/cost/capacity; volatility/risk/execution-timing feature only, not a directional strategy.
- **Overfitting lesson:** expressive GP search easily selects 2023 noise; trial counts, inner-vs-holdout comparison, null searches, and the quadratic baseline all highlight this.

### Limitations

- One GP seed/small budget; operators/depth constrained; not an exhaustive symbolic search.
- Only 3 permutation null searches; holdout is the decisive control.
- Quadratic model is a 14-term polynomial, not sparse/interpreted; 2022 exception for next-15m/1d WF; no time-of-day/regime stratification.
- No tick/exchange order-flow data; no PnL/cost test.

### Files updated

- `scripts/research/multi_resolution_symbolic.py`
- `scripts/research/multi_resolution_quadratic_check.py`
- `research/multiresolution/2026-12-27-MR-5.md`
- `research/multiresolution/registry.csv` — MR-5 marked `completed_symbolic_no_robust_edge_quadratic_vol_gain`
- `docs/MARKET_DISCOVERY.md` — MR-5 summary added
- Outputs under `data/research/multi_resolution_mr5/`

**Next:** either a focused parsimonious quadratic-term ablation (which squares/products drive the robust vol gain, and whether it combines with wavelet/HMM features) or move to **MR-6 exchange-traded futures/order-book expansion** (`planned`, data acquisition needed).

---

## User (2026-12-27 17:51:09 EAT)

> a focused parsimonious quadratic-term ablation (which squares/products drive the robust vol gain, and whether it combines with wavelet/HMM features)

okay cool, we can proceed with this first

---

## OpenCode (2026-12-27 17:51:09 EAT)

I’ll run the focused follow-up: (1) quadratic-term ablation identifying which squares/products drive the gain, with inner-dev forward selection and OOS verification; (2) combination tests with causal wavelet energies and HMM regime posteriors; and (3) per-symbol plus walk-forward checks for the key combinations.

---

## OpenCode (2026-12-27 17:52:27 EAT)

The quadratic-ablation and wavelet/HMM combination experiment is running in the background (ablation, inner-dev forward selection, combined models, per-symbol checks, and walk-forward). I’ll summarize which terms drive the gain and whether wavelet/HMM add anything once it completes.

---

## OpenCode (2026-12-27 17:58:10 EAT)

The ablation/combination results are clear. One additional notable side finding: causal wavelet energies produce a much larger gain for **next-1d RV** than for next-1h; I’m running a quick walk-forward/per-symbol verification for that target before writing up.

---

## OpenCode (2026-12-27 17:58:39 EAT)

The quadratic-term ablation and combination results are in: quadratic + wavelet clearly combine (7/7 symbols, robust WF), while HMM posteriors add nothing. I’m waiting for the quick next-1d walk-forward/per-symbol verification of the large wavelet gain before finalizing the write-up.

---

## OpenCode (2026-12-27 18:00:26 EAT)

## MR-5b — Quadratic-term ablation & wavelet/HMM combination

**High-level result:** The quadratic volatility gain is **not driven by a single term** — it is spread across correlated squares/interactions. `sq_lrv1` is the best single-term proxy for next-1h RV; `sq_lrv1h` and `lrv1h*lrv1d` are the most non-redundant terms in the full quadratic. **Wavelet energies and quadratic terms are complementary** for volatility forecasts (strong OOS and walk-forward; 7/7 symbols), with a particularly large wavelet gain for **next-1d RV**. **HMM posteriors add nothing** beyond quadratic/wavelet.

### Setup

- Combined FX7 panel, stride-8 (~2h), after causal J10 MODWT warmup: **140,827 rows** (dev 77,429; val 42,564; holdout 20,834).
- Models: HAR, HAR+quadratic (10 nonlinear terms), HAR+wave (10 causal wavelet energies), HAR+HMM (2 causal regime posteriors), and combinations.
- Dev 2020–2023 fit; val 2024–2025; holdout 2026; per-symbol checks; expanding WF 2022–2026 for non-HMM models.

### Term attribution

**Inner-dev forward-selected term sets (2020–22 → 2023):**

| Target | Selected terms |
|---|---|
| next-1h RV | `sq_lrv1`, `sq_lrv15`, `sq_lrv1h`, `lrv1*lrv15` |
| next-15m RV | `sq_lrv1`, `sq_lrv1h`, `sq_lrv15`, `lrv1*lrv15` |
| next-1d RV | `sq_lrv1d`, `lrv1h*lrv1d`, `sq_lrv1h`, `lrv1*lrv1h` |

**Single-term OOS for next-1h (DM t vs HAR, val / holdout):**

| Term | val | holdout |
|---|---:|---:|
| `sq_lrv1` | 2.05 (p .04) | **4.50 (p 7e-6)** |
| `sq_lrv1h` | 4.73 (p 2e-6) | 0.95 (ns) |
| `sq_lrv15` | −0.34 | 3.04 (p .002) |
| `lrv1*lrv15` | 0.85 | 3.93 (p 8e-5) |
| `lrv1*lrv1d` | 3.81 | 0.05 |
| `lrv15*lrv1d` | 3.54 | 0.02 |
| `lrv1h*lrv1d` | 2.04 | −1.58 |

- Only **`sq_lrv1`** is significantly positive in both val and holdout as a single term.
- For next-15m, no single term is positive-significant in both splits — the full quadratic works through nonlinear combination.
- Leave-one-out from full quadratic (next-1h) identifies **`sq_lrv1h`** (val t 4.45 p 8e-6; holdout t 3.13 p .0017) and **`lrv1h*lrv1d`** (val t 5.03 p 5e-7; holdout t 3.36 p .0008) as most non-redundant across both splits.

**Parsimonious quadratic OOS (selected on inner dev; frozen):**

| Target | HAR R² val/holdout | Pars R² val/holdout | DM t val/holdout | Full quad R² val/holdout |
|---|---:|---:|---:|---:|
| next-1h | .64626/.64938 | .64920/.65200 | 5.72/3.26 | **.65235/.65524** |
| next-15m | .63957/.63923 | .64334/.64238 | 4.40/3.76 | **.64498/.64540** |
| next-1d | .54755/.65139 | .55472/.65493 | 5.75/3.83 | **.55567/.65634** |

- A 4-term quadratic subset gives real OOS improvement, but full quadratic remains better.

### Wavelet + quadratic combination (main finding)

| Target | Model | R² val / holdout | DM t vs HAR (val/holdout) | Increment over previous |
|---|---|---:|---:|---:|
| next-1h | HAR | .64626/.64938 | — | — |
| next-1h | HAR+quad | .65235/.65524 | 7.36/3.80 | — |
| next-1h | HAR+wave | .64880/.65200 | 6.65/6.28 | — |
| next-1h | **HAR+quad+wave** | **.65439/.65716** | **8.99/4.94** | vs quad **5.82/5.46**; vs wave **6.98/3.48** |
| next-15m | HAR | .63957/.63923 | — | — |
| next-15m | **HAR+quad+wave** | **.64554/.64586** | **5.36/4.40** | vs quad **3.79/2.83**; vs wave **4.65/4.06** |
| next-1d | HAR | .54755/.65139 | — | — |
| next-1d | HAR+wave | .58659/.68232 | 6.41/7.03 | — |
| next-1d | **HAR+quad+wave** | **.59028/.68419** | **7.09/7.35** | vs quad **6.09/6.74**; vs wave **6.47/3.49** |

**Per-symbol stability (next-1h):**

| Comparison | val >0 | holdout >0 | Median ΔR² val/holdout |
|---|---:|---:|---:|
| quad+wave vs HAR | **7/7** | **7/7** | +.00805/+.00848 |
| quad+wave vs quad | **7/7** | **7/7** | +.00169/+.00169 |
| quad+wave+HMM vs quad | 5/7 | 4/7 | +.00073/+.00109 |

- Wavelet adds significantly beyond quadratic on both val and holdout; quadratic also adds beyond wavelet — they are **not redundant**.
- **Walk-forward 2022–2026 pooled (non-HMM):**
  - next-1h: HAR+quad+wave vs HAR t **10.55** (p 5.3e-26); vs quad t **8.21** (p 2.2e-16); vs wave t **7.83**.
  - next-15m: HAR+quad+wave vs HAR t **7.20**; vs quad t **4.64**; vs wave t **6.35**.
- **Next-1d focused check:** HAR+wave beats HAR in every WF year; pooled DM t **10.59** (p 3.2e-26); quad+wave vs HAR t **11.56**; quad+wave vs wave t **8.94** (p 4e-19). Per-symbol wavelet ΔR² 7/7 val, 6/7 holdout (median +.0402/+.0319); quadratic increment beyond wavelet is heterogeneous per symbol holdout (3/7 positive despite pooled positive) — wavelet is the dominant stable next-1d driver.
- **Parsimonious + wavelet for next-1h** nearly matches full quadratic: val R² .65136 vs .65235 (DM −0.34 p .74); holdout .65425 vs .65524 (DM .08 p .93). For next-15m, full quadratic remains better (holdout p .032).

### HMM increment — none

- HAR+HMM vs HAR: val DM t 0.86 (p .39), holdout 1.23 (p .22).
- HAR+quad+HMM vs HAR+quad: val t 1.09 (p .28), holdout **−3.26** (worse).
- HAR+quad+wave+HMM vs HAR+quad+wave: val t 1.36 (p .17), holdout **−1.93** (p .054, worse).
- HMM regime posteriors are useful for MR-4 state classification, but add no incremental volatility forecast value once quadratic/wavelet features are included.

### Takeaways

- **Term attribution:** nonlinear curvature matters, but terms are correlated; `sq_lrv1` is the robust single next-1h term; `sq_lrv1h` and `lrv1h*lrv1d` carry non-redundant info in full quadratic; parsimonious 4-term subsets capture part of the gain, full quadratic strongest.
- **Best volatility forecast stack:** HAR + quadratic + causal wavelet energies (next-1h R² .654/.657; next-15m .646/.646; next-1d .590/.684). Robust across 7/7 symbols and WF years for next-1h; wavelet especially strong next-1d.
- **HMM:** no incremental forecast value; keep as regime classifier/feature only.
- **Trading:** still volatility/risk/execution-timing only; no directional edge, PnL or cost test.

### Files updated

- `scripts/research/multi_resolution_quadratic_ablation.py`
- `scripts/research/multi_resolution_1d_comb_check.py`
- `research/multiresolution/2026-12-27-MR-5b-quadratic-ablation.md`
- `research/multiresolution/registry.csv` — added MR-5b `completed_quad_wave_complementary_hmm_redundant`
- `docs/MARKET_DISCOVERY.md` — MR-5b summary added
- Outputs under `data/research/multi_resolution_mr5/ablation/`

**Next:** MR-6 exchange-traded futures/order-book expansion (data acquisition), or a focused volatility-model stack ablation (parsimonious quadratic terms × wavelet scales × HMM conditioning) if you want to refine the volatility forecast before moving markets.

---

## User (2026-12-27 18:04:17 EAT)

okay cool, we can proceed to the next step

---

## OpenCode (2026-12-27 18:04:17 EAT)

I’ll move to **MR-6: exchange-traded market structure expansion**. First I’ll inspect what futures/index/metal data is available locally or via accessible public sources, since MR-6 depends on data acquisition.

---

## OpenCode (2026-12-27 18:04:38 EAT)

Local data has only FX; public exchange-traded sources are reachable. I’ll check available exchange futures bar data and whether the free NQ tick/order-book preview is practical to ingest for a trade-level MR-6 test.

---

## OpenCode (2026-12-27 18:05:18 EAT)

Exchange futures bars are available from Yahoo (10y daily, 2y hourly, 60d 5m), and the free NQ trade-level preview (22.9M trades Feb–Mar 2025) is accessible. I’ll download both in parallel: futures bars for cross-market replication and NQ trades for the trade-level/order-flow MR-6 test.

---

## OpenCode (2026-12-27 18:06:53 EAT)

The NQ trade preview downloaded (22.9M trades, 2 months). I’ll parse it into 1-minute bars plus trade-flow statistics (buy/sell volume, trade count, large-trade flow, realized variance), and inspect gaps/side quality before designing the OOS trade-level tests.

---

## OpenCode (2026-12-27 18:07:45 EAT)

Both MR-6 components are in progress: futures bar analysis (MR-6A) and the NQ trade parser (22.9M trades → 1m bars). I’ll inspect the parsed trade data quality and then run the trade-flow OOS tests.

---

## OpenCode (2026-12-27 18:08:59 EAT)

The NQ trade data parsed cleanly: 22.9M trades, 55,029 minute bars, essentially no unknown sides, and I excluded the 2025-03-17 roll day. I’ll now run the trade-flow OOS tests (fixed Feb→Mar split plus expanding daily walk-forward).

---

## OpenCode (2026-12-27 18:09:08 EAT)

MR-6A (futures bars) completed with mixed replication: cost-to-range is far lower in index/metals futures than OTC FX (except 6E), and some vol effects appear in ES/NQ/YM/GC/SI, but the quadratic/wavelet/volume stack is not uniformly stable across futures symbols/periods. MR-6B (NQ trade-level order-flow) is still running; I’ll inspect its results next.

---

## OpenCode (2026-12-27 18:09:15 EAT)

MR-6B script had a missing import; fixed and rerunning the trade-flow tests now.

---

## OpenCode (2026-12-27 18:10:54 EAT)

Both MR-6 components are complete. I’ll write up the cross-market futures results and the NQ trade-flow findings, update the registry/docs, then summarize.

---

## OpenCode (2026-12-27 18:11:29 EAT)

## MR-6 — Exchange-traded expansion: futures bars & NQ trade-level order flow

**High-level result:** Exchange-traded index/metals futures have much lower cost-to-range than OTC FX (except 6E), but the FX multi-resolution volatility stack does **not** replicate uniformly in Yahoo futures bars. In NQ trade-level data, order flow/trade activity adds **no robust directional edge** (gross spread ≈ cost), but adds a **small, robust incremental volatility forecast gain** beyond ordinary OHLCV bars.

### Data acquired

- **MR-6A — futures bars (Yahoo Finance, delayed/aggregated front-month continuous):**
  - ES, NQ, YM, GC, SI, CL, 6E.
  - 60m (~2024-08..2026-12, ~13.7k bars/symbol), 1d (10y, ~2,515 bars/symbol), 5m (60d for cost/range).
  - Not roll-adjusted; vendor OHLCV, not trade tape/order book.
- **MR-6B — NQ trade-level preview (tickstream free sample, Feb–Mar 2025):**
  - 22.9M trades → 55,029 1m bars; 50,752 modelling rows after requiring 60 consecutive prior minutes + next 5 minutes.
  - Excluded NQ roll day 2025-03-17 (208.5-point contract step) and tiny pre-open days; 80 unknown-side trades of 22.9M.
  - Trades-only; no quotes/order-book depth.

### MR-6A — futures bars: mixed replication, clear cost/range difference

**Hourly futures volatility forecasts (val / holdout):**

| Target | Model | R² val / holdout | DM t vs HAR val/holdout |
|---|---|---:|---:|
| next-1h log range | HAR | .7482 / .5365 | — |
| | HAR+quad | .7524 / **.5569** | 0.89 / **5.08** |
| | HAR+wave | .7484 / .5366 | 0.79 / −0.13 |
| | HAR+quad+wave+vol | **.7535** / **.5591** | **4.31** / 4.92 |
| next-1d log range | HAR | .8315 / .9175 | — |
| | HAR+wave | **.8411** / **.9207** | **3.20** / **2.64** |
| | HAR+quad | .8238 / .9134 | −2.32 / −3.28 |
| | HAR+quad+wave+vol | .8353 / .9190 | 1.30 / 1.18 |

- **Partial replication:** quadratic helps hourly next-1h holdout (R² +.020, t 5.08) but val is ns and per-symbol is unstable (4/7 val, 5/7 holdout; 6E holdout ΔR² −0.27). Wavelet helps next-1d hours (val/holdout t 3.20/2.64), consistent with the FX next-1d wavelet result. Volume adds little and is unstable.

**Daily futures:** HAR+wave helps next-day val (R² .1855→.2302, t 3.97) but holdout is marginal (t 1.82 p .068) and it fails next-5d val (t −6.19). Quadratic flips signs across targets; volume features are unreliable. Per-symbol stability is poor (daily quad+wave positive only 2/7 val, 4/7 holdout). Likely confounded by unadjusted rolls and Yahoo volume quality — treat as a noisy check, not a clean rejection.

**Cost-to-range (5m median range vs assumed 2-tick round-trip cost):**

| Market | Symbol | Median 5m range bps | Cost bps | Cost/range |
|---|---|---:|---:|---:|
| futures | NQ | 11.92 | .181 | **.015** |
| futures | ES | 6.93 | .675 | .097 |
| futures | GC | 10.71 | .525 | .049 |
| futures | SI | 18.99 | 2.161 | .114 |
| futures | CL | 17.51 | 2.338 | .134 |
| futures | 6E | 2.28 | .910 | .398 |
| OTC FX | EURUSD | 2.79 | ~1.10 | .394 |
| OTC FX | USDJPY | 3.39 | ~.81 | .239 |
| OTC FX | NZDUSD | 4.24 | ~2.00 | .473 |

- Exchange index/metals futures have much lower relative transaction costs than OTC FX (NQ ~26× lower cost/range); 6E future is similar to OTC FX.

### MR-6B — NQ trade-level order flow

**Fixed Feb→Mar OOS (DM vs OHLCV price baseline):**

| Target | Model | R² | DM t vs price | p |
|---|---|---:|---:|---:|
| next-1m return | price | −.00059 | — | — |
| | price+OFI | −.00058 | 0.45 | .653 |
| | price+trade | −.00069 | −0.41 | .681 |
| | trade-only | .00008 | 1.44 | .150 |
| next-5m return | price+trade | −.00270 | −2.03 | .043 (worse) |
| | trade-only | −.00033 | 2.07 | .038 (marginal) |
| next-1m log range | price | .80593 | — | — |
| | price+OFI | .80623 | **2.80** | **.0051** |
| | price+trade | **.80934** | **3.22** | **.0013** |
| next-5m log range | price | .90132 | — | — |
| | price+trade | **.90569** | **3.98** | **7e-5** |

- **Direction: no edge.** Fixed/WF return gains are ns or negative; expanding daily WF next-1m return price+trade vs price t 1.23 p .22. OOS decile spread **0.273 bps** ≈ NQ round-trip cost (~0.25–0.5 bps) → not tradable.
- **Volatility: small but robust incremental gain.** Trade-flow features improve next-1m/5m range forecast beyond OHLCV bars: R² +.0034/+.0044, DM t 3.22/3.98. Regular session 09:30–16:00 NY next-1m range price+trade vs price t **5.15** (p 2.6e-7). Expanding daily WF (22 March days) next-1m range mean daily R² .74889→.75174, DM t **3.30** p **.00096**.
- Trade-only (no price features) is not better than price for vol; OFI alone adds less than full trade activity; **trade-count/size/RV/large-flow features add beyond OFI**.
- Descriptive: return AC1 −.008; range AC1 .798; OFI5 AC1 .805 (5m order-flow persistent), OFI1 AC1 .025; OFI1 correlation with next return −.005; relative volume correlation with next range +.216. Trade flow is informative mainly for **near-term volatility/activity**, not direction.

### Takeaways

- **Statistically / economically:** exchange futures cost/range structure is far more favorable than OTC FX for index/metals; trade-level flow adds genuine but small vol forecast information; no directional edge.
- **Stability:** NQ vol gain replicates across full/regular sessions and expanding WF; MR-6A futures bar stack is not uniform across symbols/horizons (and Yahoo bar/roll quality is a major caveat).
- **Tradable:** no — no return edge, no PnL/cost optimisation; volatility forecasting use only.
- **Next data gate:** multi-year multi-symbol exchange trade/quote/order-book data (licensed) to test book-depth/OFI microstructure properly; current MR-6B is single-symbol, 2-month, trades-only.

### Files updated

- `scripts/research/mr6_fetch_yahoo.py`
- `scripts/research/multi_resolution_futures.py`
- `scripts/research/mr6_parse_nq_ticks.py`
- `scripts/research/multi_resolution_nq_tradeflow.py`
- `research/multiresolution/2026-12-27-MR-6.md`
- `research/multiresolution/registry.csv` — MR-6 completed (`completed_futures_bar_mixed_tradeflow_vol_yes_return_no`)
- `docs/MARKET_DISCOVERY.md` — MR-6 summary added
- Outputs under `data/research/mr6/`

---

