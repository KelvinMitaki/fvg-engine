# Handoff — FVG Engine

Date: 2026-12-25 (updated after the trader's authoritative v0.3 rule clarifications)
Purpose: preserve the context and decisions from the strategy discussion and the corpus review.

## 1. The strategy (authoritative — see `rules/RULES.md` v0.3)

Full normative rules are in **`rules/RULES.md` v0.3**; parameters and sweep ranges are in **`rules/VARIABLES.md`**. Summary:

- **FVG-only continuation model.** No reversal/turtle-soup setups, no IOFED, no `FVG+OB` confluence zones. Order blocks are used **only** to place the stop loss.
- **Definitions (mechanical):**
  - FVG = 3-candle imbalance: bullish when `low(c3) > high(c1)` (close of c3 above c1 high), zone `[high(c1), low(c3)]`; bearish mirror. Gaps are not FVGs.
  - Invalidation = same-TF candle **closes beyond the zone**; a wick through remains valid; unlimited reclaims while valid.
  - MSS/BOS = 3-candle swing high/low (middle high > neighbours), later candle **closes** above the swing wick; no expiry; long-wick exception deferred.
  - OB = down candle (bull) / up candle (bear); SL below/above the body of the lowest/highest OB formed before the MSS expansion.
  - HTF = **H4, H3, H2, H1 only** (weekly/daily removed).
  - DOL = **weekly and monthly highs/lows only** (daily excluded for now); setup invalidated when price reaches DOL.
- **Flow:** no opposing HTF FVG (lookback, start 300 bars/TF) → wait for a valid HTF FVG on any HTF → wait for price to trade into it → entry-TF MSS + qualifying FVG (M5+M5, M5+M15, M15+M15 when M5 noisy; M1+M1 post-news) → entry at signal close; retracement waits only for (1) DOL closer than 3R or (2) price already beyond planned SL distance +1 pip → SL at lowest/highest OB body → TP 1:3RR → BE at 2R.
- **SL sizing:** derived from the asset's 3–5 day average daily range (e.g. EURUSD ~8 pips when ADR ~50; scales with ADR); 1 pip tolerance.
- **Risk / daily limits:** 0.5% per trade; one 3RR win stops the day; 3 losses or 1.5% cumulative stops the day; breakevens do not count. Re-entry: new MSS or reused old MSS + new M5/M15 FVG.
- **Sessions (NY local time):** Asian never traded; entries 01:00–13:00 (pre-London 01–02, London 02–05, lunch 05–07, NY 07–11, late-London 11–13); nothing after 13:00 except FOMC press-conference window 14:31–15:00. "EST" = NY local clock (UTC−4 summer / UTC−5 winter).
- **News:** high-impact = FOMC (decision + press conference), NFP, CPI, PPI (conditional). Never during release. NFP/CPI: pre-news entries allowed until T−30, close open trade at T−30 if no 3RR, resume ≥T+5 on M1. FOMC: only after 14:30 press conference, earliest 14:31, stop looking 15:00. PPI: may hold through; pre-PPI entry at least 1h before.
- **Multi-asset:** when several assets trigger together, choose the one with the largest movement ("pronunciation"); metric to be calibrated.
- **Grading:** assigned after the fact by the trader; not part of the EA logic.

Open rule questions are listed in `rules/RULES.md` §12.A; calibrated variables in `rules/VARIABLES.md`.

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

A. Rule decisions pending from the trader (FVG precision, DOL anchors, entry-FVG age, HTF wick-through while HTF candle forms, retracement mechanics, re-entry SL, daily reset/basis, FOMC-day morning entries, concurrent positions).
B. Calibrations via backtest (`rules/VARIABLES.md` §K — SL/ADR multiplier, TP RR, loss limits, HTF lookback scope, noise thresholds, post-DOL classifier, multi-asset metric, PPI gating, retracement mode/expiry).
C. Deferred: indices/metals/oil profiles, futures vs CFD data, broker bar alignment, Friday/holiday handling, calendar fail mode, spread/slippage.

## 6. Session / project move

This session was moved from `/Users/kelvinmitaki/workspace/budj` to `/Users/kelvinmitaki/workspace/fvg-engine`.
