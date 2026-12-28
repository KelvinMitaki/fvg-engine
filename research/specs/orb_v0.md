# Strategy Hypothesis Canvas — orb-v0

- **ID / version:** `orb-v0`
- **Status:** `researching`
- **Owner:** `kelvin`
- **Created / updated:** `2026-12-26`

## 1. Edge hypothesis
Once a session's opening range is established, a decisive break of its high or
low tends to continue during that session because of participation/flow shifts
and intraday volatility clustering. Candidate payers: liquidity providers on the
wrong side of the opening auction / session flow, and trend-following
participation after the range break.

## 2. Universe and data
- Instruments: EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD.
- Data: MT5 Pepperstone-Demo M5 bars with `time_ny` from
  `scripts/export_research_data.py`.
- Timeframe: M5 execution; NY-time sessions.
- Splits: development 2022-01-01..2023-12-31, validation 2024-01-01..2025-12-31,
  holdout 2026-01-01..2026-12-26.

## 3. Mechanical specification (screen version)
- **Sessions (NY time):**
  - `ny`: opening range `[07:00, 08:00)`, breakout window `[08:00, 11:00)`.
  - `london`: opening range `[01:00, 02:00)` (pre-London hour), breakout window
    `[02:00, 05:00)` (London session).
  - OR length parameter `--or-minutes` (default 60; also test 30).
- **Opening range:** high/low of all M5 bars whose open time is inside the OR
  window; skip day if OR missing/incomplete.
- **Signal:** first M5 bar in the breakout window whose **close** is strictly
  above OR high (long) or below OR low (short). One trade per symbol per day.
  Optional buffer `--buffer-pips` (default 0).
- **Entry:** next M5 bar open in the signal direction.
- **Stop loss:** opposite side of the opening range.
- **Take profit:** entry ± `rr × (entry − stop)` (default `rr = 2.0`).
- **Exit:** SL/TP or market close at the last bar of the breakout window
  (`05:00` / `11:00` NY). If both SL and TP lie within the same M5 bar, assume
  SL is hit first (conservative).
- **Sizing:** fixed fractional risk in the EA prototype; screen reports R
  multiples.
- **Costs (screen):** round-trip spread 1.0 pip + slippage 0.2 pip, deducted
  from gross P&L in price terms.
- **Parameters screened:** sessions `ny`, `london`; OR length 30/60 min; RR
  1.5/2.0/3.0; stop = opposite OR side (primary). Random-entry null inside the
  same breakout window.

## 4. Cost model and capacity
- Spread is the main enemy: round-trip cost must be small relative to the OR
  width and stop distance. Stress spread ×1.5–2 and slippage in the EA stage.
- No news filter in v0; NFP/CPI/FOMC days are included and may be separated in
  the conditional analysis (existing calendar snapshot).
- Capacity fine for USD 50k; M5 fills on majors are realistic on demo.

## 5. Expected behaviour
- Frequency: up to one trade per symbol per session (often fewer due to no
  breakout); ~hundreds of trades over 5 years across 7 pairs.
- Win rate lower than 50% with RR 2; profitability depends on breakout
  follow-through and cost control.
- Should perform better in directional/high-vol sessions; whipsaw in ranges.
- Expected low-to-moderate correlation with FVG (different trigger; intraday
  session driver), though both trade London/NY hours — check overlap.

## 6. Pre-registered validation plan
- Development/validation/holdout splits as above.
- Metrics: expectancy in R, win rate, PF, cumulative R, max DD in R, per symbol,
  session, split, long/short.
- Null: random entries in the breakout window with the same direction mix,
  stop/TP/window-exit logic (bootstrap distribution).
- Robustness: OR length 30 vs 60; RR neighbourhood; cost ×1.5–2; one-bar delayed
  entry; NY vs London session consistency.

## 7. Kill criteria
- Validation expectancy ≤ 0 after costs for both sessions and all RR/OR
  neighbourhoods, or edge exists in only one symbol/year.
- Cost stress (×1.5–2 spread) flips expectancy negative.
- Fails statistical gate in EA Strategy Tester with real-tick data.

## 8. Decision log

| Date | Version | Change | Result / evidence | Decision |
|---|---|---|---|---|
| 2026-12-26 | v0 | Initial canvas + screen script | OR60 RR2 val: NY -0.079R (t -4.21), London -0.114R (t -6.12); gross ≈ 0R, cost drag 0.09–0.12R; beats random null p≈0.007 but not costs; OR30/RR1.5/RR3 negative | Archived (screen reject); v1 would need materially different structure |
