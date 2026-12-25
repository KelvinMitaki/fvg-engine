# FVG Engine

Systematic implementation of the FVG strategy in MetaTrader 5 via an MQL5 Expert Advisor, developed and forward-tested locally on macOS against broker demo accounts.

**Status:** pre-implementation — extracting and freezing the rulebook. First profile: **FX (M5 confirmation)**. Indices (M1 MSS), metals and oil follow after FX is nailed down.

## Decisions so far

- **Platform:** MT5 terminal + MQL5 Expert Advisor. No Pine Script, no Python execution bridge.
- **Runtime:** local macOS MT5 (MetaQuotes' macOS build). Revisit a Windows VPS only if/when 24/7 unattended operation is needed.
- **Accounts/profiles:** one EA codebase, per-account/per-asset-class configs. FX account vs indices/metals/oil account; start with FX.
- **Journal:** append-only CSV from the EA (`MQL5/Files`). Optional offline Python analysis (CSV/SQLite). PostgreSQL is not needed.
- **News:** live MT5 built-in economic calendar for forward demo. CSV snapshot adapter for Strategy Tester only (calendar APIs do not work inside the tester).
- **Testing:** demo forward testing is primary. Strategy Tester and diagnostic replay only verify rule/engine mechanics; not for edge optimisation.
- **Platinum:** assume wide spreads; add a mechanical spread guard and revisit after demo comparison.
- **Broker:** start from a demo shortlist (IC Markets, Pepperstone, FP Markets, Exness) — see `docs/broker-demo-checklist.md`.

## Layout

- `rules/RULES.md` — master rulebook, single source of truth (currently FX intake).
- `docs/HANDOFF.md` — summary of decisions and context so far.
- `docs/broker-demo-checklist.md` — broker/demo evaluation checklist.
- `docs/mt5-mac-setup.md` — local MT5 install notes for macOS.
- `src/mql5/` — Expert Advisor source (to be built).
- `data/` — logs/analysis outputs (ignored by git).
- `screenshots/` — reference examples (M1 MSS etc.).

## Next steps

1. Complete the FX rules in `rules/RULES.md` (unresolved items marked OPEN).
2. Install MT5 for macOS and log in to a demo account; confirm the full symbol list.
3. Build the first small MQL5 EA: symbol/timeframe probe + CSV logging skeleton.
4. FX pipeline: HTF FVG/bias detector → M5 MSS/FVG trigger → risk/news/session guards → dry-run log → demo execution.
