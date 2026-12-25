# FVG Engine

Systematic implementation of the FVG strategy in MetaTrader 5 via an MQL5 Expert Advisor, developed and forward-tested locally on macOS against broker demo accounts.

**Status:** pre-implementation — FX rulebook frozen at `v0.3.2` from the trader's authoritative clarifications; next is the FX EA + candidate logging. First profile: **FX (M5 confirmation)**. Indices (M1 MSS), metals and oil follow after FX is nailed down.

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

- `rules/RULES.md` — master rulebook, single source of truth (FX normative `v0.3.2`).
- `rules/VARIABLES.md` — parameter registry: defaults, sweep ranges, hypothesis-per-variable and experiment matrix.
- `rules/EVIDENCE.md` — evidence synthesis from the 83-thread Discord review corpus + v0.2 → v0.3 reconciliation (superseded screenshot-derived assumptions).
- `docs/HANDOFF.md` — summary of decisions and context so far.
- `docs/BACKTESTING.md` — how MQL5 Strategy Tester + Python offline analysis split the parameter-discovery work.
- `docs/broker-demo-checklist.md` — broker/demo evaluation checklist.
- `docs/mt5-mac-setup.md` — local MT5 install notes for macOS.
- `src/mql5/` — Expert Advisor source (`FVGProbe.mq5` probe first).
- `scripts/compile_mql5.sh` — compile an MQL5 source into the installed MT5 tree.
- `scripts/discord_export.py` — Discord bot exporter (threads + screenshots).
- `scripts/ocr_vision.swift`, `ocr_all.py`, `ocr_to_notes.py`, `ocr_digest.py` — local macOS Vision OCR pipeline for teal callouts.
- `data/` — logs/analysis outputs (ignored by git).
- `screenshots/` — reference examples (M1 MSS etc.; downloaded Discord images ignored by git).

## Next steps

1. Run `FVGProbe` on the demo terminal; read `fvg_probe.tsv` for symbol names, specs, history depth and calendar availability.
2. Confirm the remaining rule questions in `rules/RULES.md` §12.A; the rest are tunable via `rules/VARIABLES.md`.
3. FX pipeline: HTF FVG/bias detector → M5 MSS/FVG trigger → risk/news/session guards → candidate CSV log → Strategy Tester sweeps → demo execution.
