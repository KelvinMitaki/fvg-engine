# Backtesting & Parameter Discovery — MQL5 + Python

Date: 2026-12-25
Related: `rules/VARIABLES.md`, `rules/RULES.md`, `docs/HANDOFF.md`.

## Short answer

**Yes — the MQL5 Strategy Tester can do the detailed, data-driven parameter discovery directly, as long as we build the EA to log candidates and run the sweep as an optimization over EA inputs.** MQL5 is the execution-faithful engine (real spread, swaps, commissions, tick ordering for SL/TP/BE). Python is an **offline analysis layer** on top of the EA's CSV logs for statistics that the tester does not give natively (conditional win rates, feature distributions, walk-forward automation, robustness/bootstrap). We do not need to re-implement the strategy in Python for this; if we ever do, we parity-test it against the EA.

## 1. What the Strategy Tester handles well

- **Parameter sweeps:** every variable in `rules/VARIABLES.md` is an EA `input`. The tester's optimization runs grids / random / genetic scans of those inputs across history.
- **Custom objective:** `OnTester()` returns a custom criterion (not just net profit) — e.g. expectancy, profit factor, PF × √trades with a max-DD penalty. We can also compute and write any metric to a file per pass.
- **Realism:** "Every tick based on real ticks" uses actual bid/ask ticks; spread, commission, swap, stop level, and intrabar SL/TP/BE ordering (2R BE vs 3R TP on the same bar matters) are handled by the broker's own engine.
- **Multi-symbol:** the FX profile scans 7 pairs; all symbols must be in Market Watch with history downloaded. Multi-symbol EAs work in the tester.
- **Trade/candidate logs:** the EA writes append-only CSV (`MQL5/Files`); in the tester, files land in the tester sandbox folder (`Tester/history/.../Files` or common path). These logs hold every candidate signal, every rejection reason, and every feature we need.
- **Answering the trader's exact questions:**
  - *"Widen SL to increase win rate?"* → sweep `sl_adr_multiplier` / `adr_lookback_days`; log win rate, expectancy, DD, trade count. (Note: widening SL also widens TP at fixed RR; the slope of win rate vs RR is the thing to inspect.)
  - *"1:2.5 vs 1:3 vs 1:4?"* → sweep `tp_rr` with BE on/off.
  - *"2 / 3 / 4 losses before stopping?"* → sweep `max_losses_day` and `max_daily_loss_pct`.
  - All of these can be read either from the optimizer's custom criterion or from the exported trade logs.

## 2. What the tester is weak at (and where Python helps)

- **Per-candidate conditional analysis:** "do entries with >2 opposing H4 FVGs within 300 bars do worse than entries with none?" The tester only summarises trades, not candidate features. **Fix:** the EA logs every evaluated candidate with its features to CSV. Python analyses that dataset.
- **Multi-metric Pareto views:** the optimizer optimises one criterion; it can report a small set of values via `OnTester`, but cross-run ranking on many metrics is easier in pandas.
- **Walk-forward / out-of-sample automation:** the tester has forward mode, but systematic rolling walk-forward, parameter stability heatmaps, bootstrap confidence intervals, per-pair consistency checks are far easier in Python.
- **Data quality diagnostics:** bar/gap/session alignment checks between broker history and screenshot eras; feature distributions. Python.
- **Exploratory research on discretionary branches** (post-DOL continuation classifier, noise metric for TF escalation, multi-asset ranking): build candidate feature labels in Python from exported bars + EA logs, evaluate, then implement the chosen deterministic rule in MQL5.

## 3. Recommended workflow

1. **Build the EA with a `candidate_log` mode.** While it scans, it records every state transition and reason code: HTF opposing FVG counts/ages/TFs, HTF FVG taps, LTF MSS/FVG events, SL from lowest OB, ADR/planned SL, DOL distance, RR check, noise score, news state, session, daily counters, multi-asset scores. This dataset is the foundation for all "which variable matters" questions.
2. **Coarse sweeps in the Strategy Tester** using "1 minute OHLC" (fast) on one variable at a time, then small 2-D grids around stable regions. Do not search huge grids.
3. **Re-run finalists with "Every tick based on real ticks"** and spread stress (e.g. spread ×1.5, added slippage). Test per pair and pooled.
4. **Export trade + candidate logs to Python** for:
   - conditional win rate / expectancy by feature buckets (opposing FVG count, DOL distance, noise score, session, event proximity, ADR regime);
   - parameter stability plots (metric vs parameter value across pairs and folds);
   - walk-forward / out-of-sample splits (e.g. 2018–2022 tune, 2023–2026 validate; or yearly rolling);
   - bootstrap CI on expectancy and drawdown distributions.
5. **Promote only stable parameter sets** (broad plateaus, consistent direction across pairs, acceptable OOS degradation). Then confirm on demo forward.

## 4. Practical constraints to respect

- **History quality:** download all 7 pairs' M1/M5/M15/H1/H2/H3/H4/D1 history in the terminal; check gaps and depth. H2/H3 may need to be synthesized from M1 with the same server alignment; verify before trusting HTF logic.
- **Calendar in tester:** economic calendar APIs do not work in the Strategy Tester → feed the CSV snapshot adapter (same schema as the live calendar conversion). Tag each test by calendar snapshot version.
- **Broker session boundaries:** 17:00 vs 18:00 NY daily close and H4 alignment differ from the screenshots; this affects FVG formation times. Log bar open times (NY + server) and compare before treating screenshot-derived parameters as ground truth.
- **Overfitting discipline:** one-factor sweeps first; out-of-sample holdout; parameter plateau preferred over peak; keep trade counts high enough for statistical confidence; avoid tuning many variables simultaneously.
- **Speed:** full multi-symbol real-tick runs over many years are heavy. Use 1-minute OHLC for coarse discovery, real ticks for finalists; optimize on a representative window per fold.
- **Forward demo is the final arbiter.** Historical sweeps select mechanics/thresholds; they do not prove future edge.

## 5. Where each metric lives

| Need | Tool |
|---|---|
| Execution-faithful trades, spread/swap/BE/SL ordering | MQL5 Strategy Tester (real ticks) |
| Parameter sweeps / grids / custom criterion | MQL5 Strategy Tester optimizer + `OnTester()` |
| Candidate-level features & rejection reasons | EA candidate-log CSV |
| Conditional win rates, feature buckets, classifier research | Python (pandas) on candidate/trade CSVs |
| Walk-forward, stability, bootstrap, cross-pair consistency | Python |
| Live calendar, execution, journal | MQL5 EA (forward demo) |
