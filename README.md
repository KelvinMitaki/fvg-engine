# FVG Engine

Systematic implementation of the FVG strategy in MetaTrader 5 via an MQL5 Expert Advisor, developed and forward-tested locally on macOS against broker demo accounts.

**Status:** Phase 2 FX EA implemented (rulebook `v0.3.8`): HTF FVG/MSS/OB/DOL state machine, `within_atr` K=1 opposing-FVG bias, Asian HTF retap rule, post-DOL-purge continuation rule, corrected session-gap filter, weekly/monthly DOL only, news gating (FOMC/NFP/CPI/PPI), daily limits, execution (market/limit, BE 2R, TP 3R), candidate/trade/sweep CSV logs, headless calendar exporter and X1–X3 sweep tooling. First profile: **FX (M5 confirmation)**; current work is wider-sample validation and further rule review. Indices (M1 MSS), metals and oil follow after FX is nailed down.

## Decisions so far

- **Platform:** MT5 terminal + MQL5 Expert Advisor. No Pine Script, no Python execution bridge.
- **Runtime:** local macOS MT5 (MetaQuotes' macOS build). Revisit a Windows VPS only if/when 24/7 unattended operation is needed.
- **Accounts/profiles:** one EA codebase, per-account/per-asset-class configs. FX account vs indices/metals/oil account; start with FX.
- **Journal:** append-only CSV from the EA (`MQL5/Files`). Optional offline Python analysis (CSV/SQLite). PostgreSQL is not needed.
- **News:** live MT5 built-in economic calendar for forward demo. CSV snapshot adapter for Strategy Tester only (calendar APIs do not work inside the tester).
- **Testing:** demo forward testing is the final arbiter. Strategy Tester does both rule verification and parameter sweeps (every input is an EA input; candidate signals are logged to CSV). Offline Python analysis on the EA's logged candidates/trades provides deeper statistics (conditional win rates, walk-forward, robustness). See `rules/RULES.md` §12 and `rules/VARIABLES.md` §L.
- **Platinum:** assume wide spreads; add a mechanical spread guard and revisit after demo comparison.
- **Broker:** start from a demo shortlist (IC Markets, Pepperstone, FP Markets, Exness) — see `docs/broker-demo-checklist.md`.

## Layout

- `rules/RULES.md` — master rulebook, single source of truth (FX normative `v0.3.8`).
- `rules/VARIABLES.md` — parameter registry: defaults, sweep ranges, hypothesis-per-variable and experiment matrix.
- `rules/EVIDENCE.md` — evidence synthesis from the 83-thread Discord review corpus + v0.2 → v0.3 reconciliation (superseded screenshot-derived assumptions).
- `docs/HANDOFF.md` — summary of decisions and context so far.
- `docs/BACKTESTING.md` — how MQL5 Strategy Tester + Python offline analysis split the parameter-discovery work.
- `docs/STRATEGY_RESEARCH.md` — strategy research programme: pipeline stages, data splits, hypothesis canvas and promotion gates.
- `docs/broker-demo-checklist.md` — broker/demo evaluation checklist.
- `docs/mt5-mac-setup.md` — local MT5 install notes for macOS.
- `research/` — strategy research registry, hypothesis specs and study notes (`research/registry.csv`, `research/specs/`, `research/studies/`).
- `src/mql5/` — Expert Advisor source (`FVGEngine.mq5`, `FVGCalendarExport.mq5`, `ResearchBarExport.mq5`, shared `fvg/*.mqh` modules).
- `scripts/compile_mql5.sh` — compile an MQL5 source into the installed MT5 tree.
- `scripts/run_sweeps.py` / `scripts/analyze_sweeps.py` — headless X1–X3 Strategy Tester sweeps and offline analysis.
- `scripts/export_research_data.py` — headless bar/calendar export for offline strategy research.
- `scripts/research/` — stdlib-only research screens (`common.py`, `study_tsmom.py`, `study_orb.py`, `study_post_news.py`).
- `scripts/analyze_trade_log.py` — strategy-agnostic trade-log analysis (shared `event=CLOSE` schema).
- `scripts/discord_export.py` — Discord bot exporter (threads + screenshots).
- `scripts/ocr_vision.swift`, `ocr_all.py`, `ocr_to_notes.py`, `ocr_digest.py` — local macOS Vision OCR pipeline for teal callouts.
- `data/` — logs/analysis outputs (ignored by git).
- `screenshots/` — reference examples (M1 MSS etc.; downloaded Discord images ignored by git).

## Next steps

1. Run the X1–X3 sweeps on the 2025 H1 sample (`scripts/run_sweeps.py --sweeps x1 x2 x3`) and review the offline analysis (`scripts/analyze_sweeps.py`).
2. Widen the validation window (2022–2025) and run out-of-sample checks on the stable parameter regions.
3. Re-run finalists with every-tick real-tick data, then move to demo forward testing.
