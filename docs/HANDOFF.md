# Handoff — FVG Engine

Date: 2026-12-25 (updated after the trader's authoritative v0.3 rule clarifications)
Purpose: preserve the context and decisions from the strategy discussion and the corpus review.

## 1. The strategy (authoritative — see `rules/RULES.md` v0.3.8)

Full normative rules are in **`rules/RULES.md` v0.3.8**; parameters and sweep ranges are in **`rules/VARIABLES.md`**. Summary:

- **FVG-only continuation model.** No reversal/turtle-soup setups, no IOFED, no `FVG+OB` confluence zones. Order blocks are used **only** to place the stop loss.
- **Definitions (mechanical):**
  - FVG = 3-candle imbalance: bullish when `low(c3) > high(c1)` (close of c3 above c1 high), zone `[high(c1), low(c3)]`; bearish mirror. Gaps are not FVGs.
  - Invalidation = same-TF candle **closes beyond the zone**; a wick through remains valid; unlimited reclaims while valid. Validity is judged on closed HTF bars; the LTF trigger may fire while the HTF candle is still forming and price is beyond the FVG low (`htf_wickthrough_policy = closed_bars_only` default; `wait_htf_close` / `wait_return_inside` are research variants).
  - MSS/BOS = 3-candle swing high/low (middle high > neighbours), later candle **closes** above the swing wick; no expiry; long-wick exception deferred.
  - OB = down candle (bull) / up candle (bear); SL below/above the body of the lowest/highest OB formed before the MSS expansion.
  - HTF = **H4, H3, H2, H1 only** (weekly/daily removed).
  - DOL = **weekly and monthly highs/lows only** (v0.3.5; opposing HTF FVG DOL was v0.3.4 and reverted after testing); daily highs/lows can be revisited later with more context/data/backtesting. Setup invalidated when price reaches DOL. Near-but-untouched opposing FVGs do not block bias and are not DOL candidates in the default rule.
  - **Asian HTF touch rule (v0.3.5):** an HTF FVG touch episode starting in Asian session (`17:00–00:59 NY`) does not arm a setup; price must leave and re-trade/reclaim the HTF FVG as a fresh touch episode at/after `01:00 NY` before an entry may be considered (`InpRequireRetapAfterAsian=true`).
  - **Post-DOL-purge rule (v0.3.7):** after a DOL low/high purge, HTF FVGs formed at or before the purge are stale (`POST_DOL_PURGE_STALE_FVG`); require a fresh HTF FVG formed after the purge on the continuation leg (lower for shorts / higher for longs) before arming (`InpPostDolPurgeRule=true`).
  - **Session-gap filter fix (v0.3.8):** only real bar-time discontinuities (> TF period, weekend/holiday) exclude an FVG; the normal broker day-rollover bar (00:00 server / ~17:00 NY) is valid. The AUDUSD 2025-01-30 H4 bearish FVG (09:00/13:00/17:00 NY, zone 0.62174–0.62242) is now included; the 2025-01-31 09:30 long is no longer taken.
- **Flow:** no **valid opposing HTF FVG within 1×ATR(TF) of price** (v0.3.6 `within_atr` K=1; H4–H1, own-TF 300-bar lookback; distant or invalidated opposing zones do not block) → wait for a valid HTF FVG on any HTF (fresh touch after Asian prohibited; see below) → wait for price to trade into it (most recent tap wins if several are eligible; active setup persists until invalidated/DOL) → entry-TF MSS + qualifying FVG (M5+M5, M5+M15, M15+M15 when M5 noisy; M1+M1 post-news) → entry at signal close; retracement waits only for (1) DOL closer than 3R or (2) price already beyond planned SL distance +1 pip → SL at lowest/highest OB body → TP 1:3RR → BE at 2R.
- **SL sizing:** derived from the asset's 3–5 day average daily range (e.g. EURUSD ~8 pips when ADR ~50; scales with ADR); 1 pip tolerance.
- **Risk / daily limits:** risk 0.5% of equity at entry; one 3RR win stops the day; 3 losses or 1.5% of day-start equity stops the day; breakevens do not count. Reset 00:00 NY. Re-entry: new MSS or reused old MSS + new M5/M15 FVG; SL on a reused-MSS re-entry is recomputed from the stop-out bar to the new trigger.
- **Sessions (NY local time):** Asian 17:00–00:59 never traded; entries 01:00–13:00 (pre-London 01–02, London 02–05, lunch 05–07, NY 07–11, late-London 11–13); nothing after 13:00 except FOMC press-conference window 14:31–15:00. "EST" = NY local clock (UTC−4 summer / UTC−5 winter).
- **News:** high-impact = FOMC (decision + press conference), NFP, CPI, PPI (conditional). Never during release. NFP/CPI: pre-news entries **only 01:00–05:00 NY** (pre-London + London; no lunch 05:00–07:00 or NY pre-news); exit at 1:3RR or T−30min; resume ≥T+5 on M1. FOMC: normal morning entries 01:00–13:00 allowed; all positions closed before 14:00 NY; if the day already hit a 1:3RR win, skip FOMC; otherwise trade after the press conference 14:31–15:00. PPI: may hold through; pre-PPI entry at least 1h before.
- **Multi-asset / cross-pair order (RULES §6.9):** chronological first-come-first-served by trigger bar close across symbols; one account-wide position/pending slot; an earlier-formed HTF FVG that was never traded into does not arm or reserve the slot; same-bar simultaneous triggers use largest movement ("pronunciation"; metric to be calibrated).
- **Grading:** assigned after the fact by the trader; not part of the EA logic.

All rule decisions are resolved (defaults adopted where not explicitly answered); remaining items are calibrations in `rules/RULES.md` §12.B and deferred items in §12.C. Parameters in `rules/VARIABLES.md`.

## 2. Accounts / profiles

- Account 1 (deferred): US30, US100, US500, US2000, gold, silver, platinum, USOIL.
- Account 2 (current focus): FX — EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD.
- Two profiles with the same core rules; entry timeframe differs (indices M1 in their eventual profile, FX M5 / M15). Start with **FX**.
- Pepperstone-Demo probe done (symbols plain names, server UTC+2 winter, specs captured). US100/USOIL names still unresolved for the second profile.

## 3. Platform / tooling decisions

- **MT5 + MQL5 Expert Advisor** as production engine; local macOS MT5; no Pine Script; no Python execution bridge.
- **Journal:** append-only CSV in `MQL5/Files` — every candidate (including rejections) with full context. Optional offline Python analysis (CSV/SQLite); no PostgreSQL.
- **News:** MT5 built-in calendar for live/demo; CSV snapshot adapter for Strategy Tester (calendar APIs return 4014 in tester).
- **Backtesting / parameter discovery:** Strategy Tester runs the real EA with all rules as inputs; use `OnTester` + candidate/trade CSV logs. Python offline analysis consumes the EA's logged candidates/trades for conditional stats, walk-forward and robustness. MQL5 is the execution-faithful source of truth; Python is the analysis layer.
- **Testing stance (revised from v0.2):** Strategy Tester is used for both rule verification and parameter sweeps (with out-of-sample splits, stability checks, real-tick finalists); demo forward testing is the final arbiter.
- **Broker:** demo shortlist (IC Markets, Pepperstone, FP Markets, Exness) — see `docs/broker-demo-checklist.md`. Wide spreads on platinum-class assets → spread guard.

## 4. Useful technical facts

- MT5 Strategy Tester supports multi-symbol EAs; all testing symbols must be in Market Watch and history downloaded.
- Tick modes: `Every tick based on real ticks` for realistic SL/TP ordering; `1 minute OHLC` for coarse sweeps.
- Economic calendar functions do not work in Strategy Tester → CSV snapshot.
- MT5 Python package is Windows-only (not used in this architecture).
- H2/H3 timeframes exist in MQL5 but need broker history/alignment verification; screenshot-era H4 bars may not align with broker bars (verify). Broker daily close ~17:00 NY vs screenshots (17:00/18:00) is a known reconciliation issue.
- Screenshots/corpus: 83 threads, 270 images, OCR'd; evidence map and v0.2 → v0.3 reconciliation in `rules/EVIDENCE.md`.

## 5. Open items — see `rules/RULES.md` §12

A. Rule decisions: all resolved (trader answers + defaults adopted, `rules/RULES.md` §12.A). No blocking rule question remains.
B. Calibrations via backtest (`rules/VARIABLES.md` §K — SL/ADR multiplier, TP RR, loss limits, HTF lookback and opposing scope/K (`within_atr` K=1.0 default), noise thresholds, post-DOL classifier, multi-asset metric, PPI gating, wick-through policy, retracement expiry, pre-window handling).
C. Deferred: indices/metals/oil profiles, daily highs/lows as future DOL extension, futures vs CFD data, broker bar alignment, Friday/holiday handling, calendar fail mode, spread/slippage.

## 6. Session / project move

This session was moved from `/Users/kelvinmitaki/workspace/budj` to `/Users/kelvinmitaki/workspace/fvg-engine`.

## 7. Current implementation status (2026-12-26)

- **EA source:** `src/mql5/FVGEngine.mq5` + modular includes under `src/mql5/fvg/` (`Types`, `Utils`, `NyTime`, `Sessions`, `Config`, `Bars`, `Fvg`, `Mss`, `Ob`, `Dol`, `NewsClass`, `Risk`, `Log`, `TradeLog`, `News`, `Engine`, `Execution`). Rule version string `v0.3.8`.
- **Phase 1/2 implemented:** NY clock/session mapping; FVG/MSS/OB/DOL detection (weekly/monthly DOL only by default; `InpHtfFvgAsDol` research toggle); HTF setup state machine with `within_atr` K=1 opposing-FVG bias scope, Asian-touch retap rule and post-DOL-purge continuation rule; news gating (FOMC/NFP/CPI/PPI, pre-news close, post-news M1/M1); daily loss/win limits; chronological cross-pair execution with one account-wide slot; market/limit entries, BE at 2R (0 disables), TP 3R, pending cancellation, restart reconciliation; candidate/trade/sweep CSV logs.
- **News snapshot:** calendar exporter `src/mql5/FVGCalendarExport.mq5` is run headlessly with `config/fvg_news_export.ini` + `MQL5/Presets/fvg_news_export.set`; it writes `MQL5/Files/fvg_news.csv` (header `utc_time,ny_time,server_time,currency,country,importance,kind,event_name,event_id`; optional raw dump `fvg_news_raw.csv`). For Strategy Tester, copy `fvg_news.csv` to `Terminal/Common/Files/` because the tester sandbox wipes local `MQL5/Files`.
- **News classifier:** headline-only per relevant currency, country-gated (EUR uses country `EU` only); FOMC decision + press conference only; NFP `Nonfarm Payrolls` only; CPI/PPI with exclusions per RULES §9; dedupe keeps highest-importance variant per `(utc, currency, kind)`. Known open item: EUR snapshot contains both flash and final HICP releases; decide whether final HICP should be excluded from blackout.
- **Backtest workflow:** use `docs/BACKTESTING.md` §6 for the headless `wine terminal64.exe /config:...` commands, sandbox output paths, and input/log notes; `scripts/run_sweeps.py` runs the X1–X3 grids and `scripts/analyze_sweeps.py` builds the offline pooled/per-symbol reports under `.cache/sweeps/`. Tester log output is wiped at the start of each run; copy outputs to `.cache/` if you need to keep them. The active agent folder is `Tester/Agent-127.0.0.1-<n>/MQL5/Files/` (`n` can change between runs; pick the newest by timestamp).
- **Latest validation run (`.cache/run_exec_all7_v4`, 2026-12-26):** 2025-01-01..2025-06-30 all 7 pairs, 1-minute OHLC, rule v0.3.4 — 238 opens / 237 closes (36 TP, 172 SL, 27 BE, 2 news closes), net −$18,801, PF 0.52, equity DD 39.95%. News gating fired (NFP/CPI blackout, PPI block, FOMC blackout, pre-news closes). FVG-DOL path fired (9,384 trigger rows with `FVG_<TF>_BEAR/BULL` target; 506 setups invalidated by `DOL_REACHED` at an FVG DOL; 140 retracement waits with an FVG DOL). This is a rule-validation sample, not a tuned result.
- **Initial X1–X3 sweeps (`.cache/sweeps/`, 2026-12-26):** no grid flipped the edge on 2025 H1; all passes stayed negative (PF 0.49–0.61). Best relative result was X2 `tp=2.5R` + BE off: 218 trades, net −$15,619, PF 0.61, DD 34.5%, 23.4% win ex-BE. X1 best `sl_adr_multiplier=0.10`/ADR 5d: 233 trades, net −$17,134, PF 0.58, DD 37.6%; widening SL to 0.30 did not help. X3 `loss3_cap10` reduced trades to 190 and DD to 35.6% but net was −$16,353, PF 0.51. Full tables in `.cache/sweeps/analysis_summary.csv` and `analysis_report.md`. Baseline v4 conditional cuts: FVG-DOL trades 142 / 15.9% win / −$12,766; weekly-monthly DOL 95 / 19.5% / −$6,216; MARKET entries 59 / 11.8% / −$7,265 vs LIMIT 177 / 19.2% / −$11,506; M5 entries carry the bulk (188 trades, 15.7% win, −$17,671).
- **Rule A/B tests (`.cache/sweeps/ab/`, 2026-12-26, 2025 H1):** baseline v4 238 opens / −$18,801 / PF 0.51 / DD 40.0; `nofvgdol` 190 / −$13,958 / PF 0.56 / DD 29.4; `retap` 244 / −$12,376 / PF 0.71 / DD 26.7; `both` 166 / −$8,832 / PF 0.71 / DD 19.8% (165 closes: 31 TP, 117 SL, 14 BE, 3 news closes). Both changes adopted as v0.3.5 defaults (`InpHtfFvgAsDol=false`, `InpRequireRetapAfterAsian=true`); still negative on 2025 H1.
- **Opposing-FVG scope A/B (`.cache/sweeps/scope/`, v0.3.5 defaults, 2025 H1):** `within_atr` K=1 **PF 0.79 / −$6,359 / DD 17.4% / 177 opens** (best); `at_price` PF 0.71 / −$8,594 / DD 19.8; `on_path_to_dol` PF 0.67 / −$8,319 / DD 21.2; `within_atr` K=2/3/5 PF 0.65/0.59/0.54; `all_valid` PF 0.56 / −$5,570 / 67 trades. Adopted `within_atr` K=1.0 as v0.3.6 default.
- **v0.3.6 validation (`.cache/run_exec_all7_v6`, 2025 H1):** rule v0.3.6 default `within_atr` K=1: 177 opens / 176 closes (34 TP, 110 SL, 29 BE, 3 news closes), net −$6,359, PF 0.79, equity DD 17.35%. The 2025-01-20 AUDUSD sandwich short is now rejected at 01:00 with `BIAS_OPPOSING_FVG` (`H2:bull:0.61998-0.62041:dist3.1p`; H2 ATR ~18p). New chart-review export in `data/analysis/v6_review/` (111 actual losses). Pending-bias cancellation and trigger-time DOL state refresh were tested and rejected (PF 0.66/0.69); code reverted to original pending/DOL mechanics. Base tester INI now includes explicit `InpHtfScope=2`, `InpHtfWithinAtrK=1.0`, `InpHtfFvgAsDol=false`, `InpRequireRetapAfterAsian=true` to avoid stale TesterInputs reuse.
- **v0.3.7 validation (`.cache/run_exec_all7_v7`, 2025 H1):** post-DOL-purge continuation rule (pre-purge/purge-leg HTF FVGs stale; fresh HTF FVG after purge required): 149 opens / 148 closes (28 TP, 91 SL, 25 BE, 4 news closes), net −$5,139, PF 0.791, DD 15.76%, days stopped 39. `POST_DOL_PURGE_STALE_FVG` invalidations fired 58 times; the 2025-01-13 AUDUSD continuation shorts after the prior low purge are gone (0 AUDUSD Jan13 trades). New chart-review export in `data/analysis/v7_review/` (92 actual losses); v6 review retained. Base tester INI explicitly includes `InpPostDolPurgeRule=true`.
- **v0.3.8 validation (`.cache/run_exec_all7_v8`, 2025 H1):** session-gap fix (normal day-rollover FVGs included): 139 opens / 138 closes (31 TP, 77 SL, 26 BE, 4 news closes), OnTester net +$588.61, PF 1.024, equity DD 11.61%, days stopped 40. The 2025-01-31 AUDUSD long (and its later stopped-out entry) is no longer taken; AUDUSD Jan31 has 0 trades. Chart-review export in `data/analysis/v8_review/` (78 actual losing closes); keep `v7_review` for comparison. This is the first positive 2025 H1 validation sample, but still a small single-window result — widen sample / out-of-sample before drawing conclusions.
- **Wide validation 2022–2025 (`.cache/run_wide_2022_2025`, v0.3.8 defaults K=1):** 1235 opens / 1235 closes across 2022-01-03..2025-12-30, 1-minute OHLC — net **−$34,329.04**, PF **0.754**, equity DD **71.59%**, recovery −0.899, expected payoff −$27.80/trade (263 profit / 972 loss trades; 344 days stopped). By year: 2022 −$9,232 (PF 0.83), 2023 −$18,399 (0.57), 2024 −$4,577 (0.79), 2025 −$2,121 (0.88). Every pair negative; biggest leaks: MARKET entries 649 trades −$30,970 PF 0.58 vs LIMIT 584 −$3,086 PF 0.95; LONG −$22,463 vs SHORT −$11,866; EURUSD −$10,153. K=1 is only positive on the 2025 H1 sub-sample; full 4-year sample shows no validated edge. Next decision should be rule overhaul / pivot planning rather than further K tuning.
