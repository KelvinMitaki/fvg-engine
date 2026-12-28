# Strategy Hypothesis Canvas — dwfvg-v0 (Daily/Weekly FVG + LTF continuation)

- **ID / version:** `dwfvg-v0`
- **Status:** `researching` (pre-registered, not yet tested)
- **Owner:** `kelvin`
- **Created / updated:** `2026-12-26`

## 1. Edge hypothesis
A fresh/reclaimed D1 or W1 FVG acts as the higher-timeframe context; once price
trades into it, an LTF MSS + FVG gives a lower-timeframe continuation entry.
Removing the H4–H1 opposing-FVG bias and weekly/monthly DOL isolates the raw
D1/W1 FVG + LTF trigger edge. Variants test whether reclaimed taps, purges of
prior lows/highs, and the age of the FVG change the outcome.

## 2. Universe and data
- Instruments: FX7 — EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD.
- HTF data: MT5 native **D1** and **W1** bars (server time; no weekly
  aggregation from D1).
- LTF data: MT5 **M15** and **M5** bars.
- FVG/MSS/OB definitions: same as current `rules/RULES.md` (`v0.3.8`):
  - 3-candle FVG, wick zone bounds, confirmed on closed candle;
  - session/weekend opening gaps excluded (`fvg_exclude_session_gap=true`);
  - 3-candle fractal swing (1 bar each side), close-through MSS;
  - OB body extreme used for stop-loss anchor.
- Splits: development 2022-01-01..2023-12-31, validation 2024-01-01..2025-12-31,
  holdout 2026-01-01..2026-12-26.
- Coverage caveat: EURUSD/GBPUSD history starts late Sep/early Oct 2022;
  aligned panel starts 2022-10-05.

## 3. HTF context and tap rules

### 3.1 Valid D1/W1 FVG
- A D1/W1 FVG is valid until a same-timeframe **closed bar** closes beyond the
  zone (bullish: close < zone_bottom; bearish: close > zone_top).
- Only the latest relevant FVG(s) are considered per the priority variant below.
- **Opposing FVGs are ignored** (no bias filter).
- **Weekly/monthly DOL are removed** (no DOL room check or DOL invalidation).

### 3.2 First tap (strict)
- Bullish FVG: first tap occurs when price trades **strictly below the top edge**
  (`low < zone_top`). Reaching/touching the top edge exactly does **not** count.
- Bearish FVG: first tap occurs when price trades **strictly above the bottom
  edge** (`high > zone_bottom`). Touching exactly does not count.
- It does not need to reach the far edge of the zone; trading inside the near
  edge is enough.
- While the current D1/W1 candle is still open and price is beyond the zone, the
  FVG remains valid and LTF triggers may fire (`closed_bars_only` — same as
  current rules). If that candle later closes beyond the far edge, the FVG is
  invalidated for subsequent setups, but intraday entries already taken that
  day stand.

### 3.3 Setup lifecycle / re-entry
- A first tap arms a setup. If an entry is stopped out while the D1/W1 FVG is
  still valid (its candle has not closed beyond the zone), another LTF
  MSS + FVG trigger may re-enter while the setup remains valid.
- A newer D1/W1 FVG that gets tapped **replaces** the older active setup.
- A later touch of the same FVG after the first tap episode is **reclaimed**.
- Re-entries during the same still-open HTF tap episode are logged with the
  same tap identity; a new touch after leaving/re-entering is a new reclaimed
  tap.

### 3.4 Tap scenarios (analysed as groups/features)
1. **Fresh:** first tap only, FVG never touched before, not reclaimed.
2. **Reclaimed:** FVG already tapped before (traded into at least twice,
   still valid, including re-entries after stop-outs).
3. **Reclaimed split by purge:**
   - For bullish D1 FVG: a retest day's **low goes below the immediately
     previous trading day's low**, while its close stays inside/above the zone
     bottom (FVG remains valid).
   - For bearish D1 FVG: a retest day's **high goes above the immediately
     previous trading day's high**, while its close stays inside/below the
     zone top.
   - **W1:** same rule using the previous weekly bar's low/high.
   - **Plain retest:** a later tap that does not take the previous day's/week's
     extreme.
4. **Purge timing (recorded per setup/tap):**
   - `formation_to_first_tap_days`: trading days/weeks from FVG confirmation to
     first tap (immediate next bar vs delayed by a few days).
   - `first_tap_to_retest_purge_days`: gap between first tap and a later purge.
   - Bucket these after testing: e.g. 1, 2, 3–5, 6–10, 10+ bars.

### 3.5 HTF priority variants
Test all three:
- Prefer **W1 over D1** when both exist.
- Prefer **D1 over W1**.
- Prefer the **most recently tapped/formed** FVG regardless of D1/W1.

## 4. LTF entry trigger and execution
- **Variants:** M15 MSS + M15 FVG; M5 MSS + M5 FVG (separate, not fallback).
- Same entry rules as current `rules/RULES.md` §6.1–6.7:
  - entry FVG must form after the HTF FVG first tap and still be valid at the
    trigger;
  - MSS must form after the HTF FVG was tapped;
  - signal candle = first closed bar where valid MSS and qualifying FVG both
    exist; entry at signal candle close / next tick;
  - qualifying FVG may form before or after MSS, as per existing rules;
  - re-entry on new MSS or reused old MSS + new LTF FVG, same as existing.
- **Stop loss (A + C, inherited from current engine):**
  - anchor: below lowest bullish OB body (long) / above highest bearish OB body
    (short) in the entry-TF window from HTF tap to MSS;
  - `sl_buffer_pips` = 0 default;
  - planned SL from ADR (3–5 day ADR × `sl_adr_multiplier`, default 0.16 as
    current); 1-pip tolerance; if stop is too wide, wait for retracement
    (pending limit at computed level) per existing §6.5 case 2;
  - DOL room / DOL retracement case removed with DOL.
- **Take profit / BE:**
  - TP fixed at **1:3 RR** or **1:5 RR** (two variants);
  - **BE at 2R for both** (move SL to entry when price reaches +2R; no offset).
- **Risk / limits:** risk per trade test **0.5%** and **0.3%** equity;
  one account-wide position, daily loss/win limits, cross-pair sequencing and
  other risk/execution rules same as current engine.
- **Sessions:** two variants:
  - Asian session **blocked** (current rule: no entries/taps armed in Asia);
  - Asian session **allowed** (entries can occur during Asian hours).
- **News:** news gating rules unchanged (FOMC/NFP/CPI/PPI; CSV snapshot in
  tester, live calendar on demo).
- **Spread guard / max slippage:** same engine defaults; spread guard to be
  calibrated.

## 5. Test matrix
Signal dimensions:
- LTF trigger: M15/M15 or M5/M5 (2)
- TP: 1:3 or 1:5 (2); BE 2R fixed
- HTF state group: fresh / reclaimed / reclaimed+purge / reclaimed no-purge
  (analysed groups; purge/tap metadata recorded)
- Priority: W1>D1 / D1>W1 / newest (3)
- Session: Asian blocked / allowed (2)
- Risk: 0.5% / 0.3% (2; affects equity/daily-limit outcomes more than raw R)
= up to 72 signal/execution combinations (×2 risk sizing).

Timing variables (`formation_to_first_tap_days`,
`first_tap_to_purge_days`) are recorded per trade for conditional analysis
rather than hard-coded as separate EAs; all tested combinations are logged in
the registry.

## 6. Validation plan and gates
- Pre-register all combinations; use development 2022–2023, validation
  2024–2025, holdout 2026 untouched for selection.
- Metrics: trade count, win rate, expectancy in R, PF, max DD, MAE/MFE,
  per-symbol/per-year/per-split, portfolio Sharpe, cost sensitivity; compare
  fresh vs reclaimed vs purge groups and timing buckets.
- Cheap Python screen / separate EA Strategy Tester profile first; real-tick
  finalists; demo forward is final arbiter.
- Multiple-testing discipline: report the full combination matrix, not only
  the best cells; require parameter/neighbourhood consistency across splits.
- Promotion gates: same as `docs/STRATEGY_RESEARCH.md` §5 (bootstrap CI,
  OOS degradation, robustness to cost stress, low correlation with FVG,
  demo-forward parity). Data caveat: FVG definitions/rules were developed on
  2022–2025; treat 2026 holdout carefully and prefer fresh data if available.

## 7. Kill criteria
- No positive cost-adjusted expectancy in validation for any coherent
  neighbourhood; or only isolated best cells with inconsistent neighbours.
- Positive only in one trigger/RR/priority/session/risk setting or one
  symbol/year; disappears under cost stress.
- Reclaimed/purge scenario only works with cherry-picked timing bucket.
- Fails real-tick EA, robustness or demo-forward gates.

## 8. Decision log

| Date | Version | Change | Result / evidence | Decision |
|---|---|---|---|---|
| 2026-12-26 | v0 | Pre-registered spec from trader clarifications | Screen (7 pairs, D1/W1+M15/M5, 24 cells, 140143 trades): 0/24 cells positive; best -0.077R, worst -0.197R; primary M15/3R/newest/blocked fresh -0.058R, reclaimed_no_purge -0.061R, reclaimed_purge -0.148R; all splits negative; gross ≈0, costs kill | Archived (screen reject) |
| 2026-12-26 | v0 + features | Feature diagnostic (session/hour/vol pct/trend/FVG size/displacement/pair rank) on primary + early OOS 2020-2021 export (broker common history 2020+; 54122 trades, 24 cells) | 0 feature candidates positive across splits + 2x cost; early OOS 0/24 cells positive, best -0.140R, worst -0.334R, primary -0.225R | Archived (confirmed on earlier data; stop) |
