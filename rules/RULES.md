# FVG Engine — Master Rulebook

Version: `v0-intake` (2026-12-25)
Status: FX section in progress. Indices / metals / oil deferred.

Legend for rule types:

- **H** = hard filter (deterministic yes/no)
- **P** = parameter (tunable, default recorded)
- **D** = currently discretionary (must become H/P or be dropped for full mechanical)
- **OPEN** = not yet defined — needs user input

Conventions:

- Primary clock for all times in this rulebook, comments and journals: **New York time** (`America/New_York`) — UTC−5 (EST) in winter, UTC−4 (EDT) in summer, switching automatically on US DST rules (2nd Sunday in March 02:00 → 1st Sunday in November 02:00 local). Logs also carry raw UTC and broker server timestamps.
- Broker server clock on Pepperstone-Demo: UTC+2 in winter (probe 2026-12-25). Never hardcode offsets; convert from UTC with DST rules (offline Python: `zoneinfo`, EA: US DST function).
- `R` = initial risk per trade.
- Every definition must be computable from closed bars (unless explicitly tick-based).
- Rule IDs remain stable. Any rule change bumps the rulebook/config version.

---

## 1. Accounts & universe

### 1.1 FX profile (CURRENT FOCUS)

- Account: Pepperstone-Demo demo (Pepperstone Group Limited), USD 50,000, 1:400, hedging; server clock UTC+2 in winter (verified by probe 2026-12-25). Login not stored in repo.
- Instruments: EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD — all exist with plain names (no suffix); 5 digits (USDJPY 3), contract 100k, min lot 0.01/step 0.01, stops level 0, floating spread.
- Entry/confirmation timeframe: M5 [from initial description — confirm]
- Sessions: London and New York only; no Asian session [confirm exact windows, expressed in New York time (`America/New_York`)]
- Broker symbol names/suffixes: CONFIRMED plain names (probe 2026-12-25). Second-profile check: US30, US500, US2000, XAUUSD, XAGUSD, XPTUSD exist; US100 and USOIL names not found (resolve later).

### 1.2 Indices / metals / oil profile (DEFERRED)

- Account: TBD (demo broker/server/login)
- Instruments: US30, US100, US500, US2000, XAUUSD, XAGUSD, XPTUSD, USOIL
- Entry/confirmation timeframe:
  - US30, US100, US500, US2000: M1
  - Gold, silver, platinum: M5 [from initial description — confirm]
  - USOIL: **OPEN** (M1 or M5?)
- M1 index MSS is currently discretionary; labelled `VALID` / `INVALID` screenshots needed to define mechanical criteria.

---

## 2. Higher-timeframe environment (FX)

From initial description:

- Strategy trades only FVGs.
- Price must trade into a higher-timeframe FVG on **W, D, H4, H3, H2 or H1**.
- Longs: target is a bullish HTF FVG. There must be **no bearish HTF FVG** formed either while price drops into the bullish FVG or in the recent price range (one-sided bullish condition).
- Shorts: mirror logic.
- Pay attention to daily/weekly/monthly highs and lows; recently purged major high/low affects conviction.
- Post-purge exceptions:
  1. Purge major high/low, then aggressive continuation beyond it, then a qualifying HTF FVG forms.
  2. Purge, first HTF FVG forms and holds, then a second leg/FVG forms for confirmation.

OPEN — need exact definitions:

- FVG definition (3-candle gap? body vs wick? minimum gap size per timeframe?)
- FVG touched vs mitigated vs fully invalidated (exact price/close rule)
- "Recent price range" lookback per HTF (bars, time, or since a named swing)
- "One-sided" rule: opposing FVG must be unfilled? any size? distance/time threshold? which HTFs count?
- Selection when multiple HTF FVGs exist/overlap
- "Drop into the FVG" leg definition (start point, end point, what leg is measured)
- Measurable criteria for both post-purge scenarios (how deep/aggressive; time limits; failure conditions)
- Original sentence cut off at `45/30/15/5/1 mi…` — clarify whether M45/M30/M15 FVG timeframes are also used

---

## 3. Liquidity (FX)

From initial description:

- Track daily, weekly and monthly highs/lows.
- A recent sweep/purge of a major high/low is significant; post-purge continuation scenarios above can qualify a trade.
- A sweep followed by aggressive continuation and a new HTF FVG can be valid.

OPEN — need exact definitions:

- Exact list of liquidity levels considered ("major" high/low)
- Sweep definition (wick beyond by how much? close back inside? within N bars?)
- Time window after a sweep during which the scenario remains valid
- Exact measurable definition of "aggressive continuation" / "deep"
- Failure/invalidation conditions for post-purge scenarios

---

## 4. LTF confirmation & entry trigger (FX)

From initial description:

- Drop to M5 in FX/metals after price reaches the HTF FVG.
- Wait for a **market structure shift / break of structure (MSS/BOS)** on M5.
- The displacement/MSS must contain an **FVG on the same timeframe (M5)** while price expands.
- Price must **close** beyond the structure level — a wick is not enough.
- Retracement into the M5 FVG is **not required** to look for entry; if the MSS is valid with its M5 FVG, entry depends on stop distance.
- If the stop loss is too wide, wait for a retracement before entry.

OPEN — need exact definitions:

- Swing high/low definition (lookback, 2-bar/3-bar fractal, etc.)
- BOS vs MSS distinction, if any
- Close-beyond rule (close by how much? candle body? ATR/tick tolerance?)
- Displacement definition (body size, ATR multiple, number of candles, speed)
- FVG requirement inside the displacement leg (exact definition + validation)
- Entry price options (market at close beyond structure vs limit at FVG; which applies when)
- Stop loss placement (swing beyond structure? displacement origin? FVG edge? fixed?)
- "Too-wide stop" threshold (fixed pips/points or ATR multiple per instrument) and retracement entry rules
- Whether invalidation occurs if price closes back inside structure before entry

---

## 5. Risk & trade management (FX)

From initial description:

- Risk per trade: **0.5%** of account.
- Target: **1:3 RR**.
- If a trade wins: stop trading for the day.
- If a trade loses: allow 1–2 retries (2–3 total trades per day depending on market conditions; same or different instrument).

OPEN — need exact definitions:

- What counts as a win/loss (TP/SL only? manual close? BE?)
- What counts as a "retry" (new qualifying setup vs re-entry of same setup?)
- Deterministic rule for choosing 2 vs 3 trades ("depending on market conditions" must become mechanical or fixed)
- Daily reset time (broker server midnight vs EAT midnight)
- Max daily loss and whether any circuit breaker applies
- Whether partials/trailing/manual intervention are allowed (assume none for full mechanical)
- Correlation/basket risk cap across related instruments
- Sizing details (risk based on balance or equity? lot rounding; min lot constraints)

---

## 6. Sessions, news & calendar (FX)

From initial description:

- London and New York sessions only; no Asian session.

OPEN — need exact definitions:

- Exact session windows (broker server time and EAT), including DST handling
- No-new-trades cutoff before session end / Friday / holidays?
- News policy:
  - Which event importance level(s) block trading?
  - Exposure mapping per instrument (e.g. EURUSD → EUR + USD)
  - Blackout window before/after event
  - Action on pending orders / existing positions
  - Cooldown/re-evaluation after release
  - Behaviour if calendar feed is missing/stale (proposal: fail closed = block entries)
- Data source split:
  - Forward demo: MT5 built-in calendar
  - Strategy Tester: exported calendar CSV snapshot (calendar functions unavailable in tester)

---

## 7. Execution, costs & edge cases (FX)

OPEN — need exact definitions:

- Maximum allowed spread per instrument (and/or spread as fraction of SL/ATR); skip if exceeded
- Order type/filling mode; slippage tolerance; max deviation
- Symbol specs: digits, point, tick value, contract size, min/max lot, min stop distance, freeze level
- Handling of gaps over weekend / rollover
- Restart/reconnect recovery: rebuild daily counters and open-position state from history/files
- EA state persistence (open positions protected by server SL/TP; EA restart safety)
- Logging failure behaviour

---

## 8. Logging & audit

Every candidate and decision should be logged as append-only CSV, including rejections:

- timestamp (server time + EAT), account/profile, instrument, session
- config/rulebook version
- HTF FVG candidates: timeframe, direction, boundaries, formation time, state
- opposing-FVG flags, liquidity levels/sweep state, post-purge scenario
- LTF MSS/FVG details, close-beyond status, SL distance, entry mode
- decision + rejection reason(s)
- order id / ticket / SL / TP / result / MFE / MAE
- screenshot/reference id

---

## 9. FX v1 intake checklist (to complete before coding)

1. Confirm FX account/leverage/broker demo details and symbol names
2. Confirm FX confirmation timeframe = M5 and any additional FVG timeframes (M45/M30/M15?)
3. Define FVG (creation + touch + invalidation) for each HTF
4. Define "recent" / opposing FVG / one-sided market rule
5. Define liquidity levels, sweep, and both post-purge scenarios
6. Define M5 swing, MSS/BOS, close-beyond, displacement, displacement FVG
7. Define entry trigger, SL placement, "too-wide stop" threshold, retracement entry
8. Define retry logic and daily reset; determinism for 2 vs 3 trades
9. Define sessions and news blackout policy
10. Define spread cap and execution edge cases
