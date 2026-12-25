# Handoff — FVG Engine

Date: 2026-12-25
Purpose: preserve the context and decisions from the initial strategy discussion now that the project has moved out of `budj`.

## 1. The strategy (as given so far)

User trades only Fair Value Gaps (FVGs), refined for high-probability setups:

- When price trades into a higher-timeframe FVG (W, D, H4, H3, H2, H1), drop to lower timeframe:
  - FX and metals: M5
  - Indices: M1
- Look for a market structure shift / break of structure (MSS/BOS).
- The displacement/MSS must contain an FVG on the confirmation timeframe while price expands.
- Price must close beyond the structure level — a wick alone is invalid.
- Price does not have to retrace into the M5/M1 FVG; if the stop loss would be too wide, wait for a retracement before entry.
- Risk 0.5% per trade, target 1:3 RR.
- Win → stop for the day. Loss → 1–2 more retries (total 2–3 trades), same or different instrument, depending on market conditions.
- Long environment: no opposing bearish HTF FVG formed during the drop into the bullish FVG or in the recent price range.
- Liquidity: daily/weekly/monthly highs/lows and sweeps; two post-purge continuation scenarios (deep continuation after purge; second-leg FVG after first FVG holds).
- Sessions: London and New York only; no Asian session.

Known gaps: many discretionary terms ("recent", "meaningful", "deep", "too wide", "one-sided") must be turned into deterministic rules/parameters. Original description also cuts off at `45/30/15/5/1 mi…`.

## 2. Accounts / profiles

- Account 1: US30, US100, US500, US2000, gold, silver, platinum, USOIL.
- Account 2: FX — EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD.
- Two profiles with similar core rules; entry timeframe differs (indices M1 vs FX/metals M5).
- Indices M1 MSS is currently discretionary; user can identify valid vs invalid and has screenshot examples to share so the definition can become mechanical.
- Preferred starting point: **FX first** — simpler rules than indices.

## 3. Platform/tooling decisions

Chosen:

- **MT5 + MQL5 Expert Advisor** as the production engine.
- Run **locally on macOS** using MetaQuotes' MT5 macOS build (Wine-based).
- No Pine Script; no Python execution bridge.
- Journal = append-only CSV in `MQL5/Files`; optional offline Python analysis (CSV/SQLite). No PostgreSQL needed.
- Testing = forward demo primary; MT5 Strategy Tester/diagnostic replay for mechanical validation, not edge optimization.
- News = MT5 built-in economic calendar for live/demo; CSV snapshot adapter only for Strategy Tester (calendar APIs return 4014 in tester).
- Broker: clean demo shortlist under evaluation (IC Markets, Pepperstone, FP Markets, Exness); platinum spreads expected to be wide — use spread guard and check in demo.
- Mac limitations noted: machine must be awake; community bridges not chosen. A Windows VPS only later for 24/7 unattended operation.

## 4. Useful technical facts established

- MT5 Strategy Tester supports multi-symbol EAs; all testing symbols must be in Market Watch and history downloaded.
- Tick modes: `Every tick based on real ticks` for realistic M1 SL/TP ordering; `Every tick`/`1 minute OHLC`/`Open prices only` for faster logic checks.
- Economic calendar functions do not work in Strategy Tester; export snapshot CSV on connected terminal, load in tester.
- Calendar history coverage can be incomplete for older periods; verify.
- MT5 Python package is Windows-only (not used in chosen architecture).
- MT5 backtests don't prove future edge; use historical data to verify detector/rule logic, not to overfit.

## 5. Open items before coding

1. Finish `rules/RULES.md` FX v1 intake (user will lay out all rules).
2. Confirm broker/demo details, exact symbol names, server time.
3. Install MT5 macOS + create FX demo account.
4. Confirm M1 MSS examples for later indices work.
5. Build small MQL5 connectivity/logging EA, then FX detectors step by step.

## 6. Session/project move

This session was moved from `/Users/kelvinmitaki/workspace/budj` to `/Users/kelvinmitaki/workspace/fvg-engine`.
