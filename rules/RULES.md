# FVG Engine — Master Rulebook

Version: `v0.2-evidence` (2026-12-25)
Status: FX section evidence-based draft from 83 Discord trade reviews (weeks 6–18). Core model understood; exact algorithmic definitions and grading semantics remain OPEN pending user confirmation. Indices / metals / oil deferred.

Companion evidence map: `rules/EVIDENCE.md` (citations, quotes, grading analysis, contradictions).

Legend for rule types:

- **H** = hard filter (deterministic yes/no)
- **P** = parameter (tunable, default recorded)
- **D** = currently discretionary (must become H/P or be dropped for full mechanical)
- **OPEN** = not yet defined — needs user input
- Evidence tags: **E-strong** = explicit in ≥3 threads or stated as a rule; **E-med** = 1–2 threads / inferred; **E-open** = not stated in corpus.

Conventions:

- Primary clock for all times in this rulebook, comments and journals: **New York time** (`America/New_York`) — UTC−5 (EST) in winter, UTC−4 (EDT) in summer, switching automatically on US DST rules (2nd Sunday in March 02:00 → 1st Sunday in November 02:00 local). Logs also carry raw UTC and broker server timestamps.
- Broker server clock on Pepperstone-Demo: UTC+2 in winter (probe 2026-12-25). Never hardcode offsets; convert from UTC with DST rules (offline Python: `zoneinfo`, EA: US DST function).
- The corpus was written with charts on UTC−4/UTC−5 and the trader writes "EST" year-round; all cited times are the trader's stated New York times, normalized to NY clock.
- `R` = initial risk per trade.
- Every definition must be computable from closed bars (unless explicitly tick-based).
- Rule IDs remain stable. Any rule change bumps the rulebook/config version.

---

## 0. Evidence base

- 83 Discord threads (t001–t083, weeks 6–18), 270 screenshots, OCR'd and reviewed; see `rules/EVIDENCE.md` §0.
- Grade counts: A+ 35, A- 26, A plain 16, B+ 4, B+ plain 1, no grade 1 (t042).
- Instruments: FX 40 (EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD, EURGBP), indices 26 (NQ/US100, ES/US500, US30, US2000, JP255, UK 100), metals 16 (XAUUSD, XAGUSD, XPTUSD), oil 1 (USOIL).
- Entry timeframes observed: M1 for indices, M5 for FX/metals (M15/M1 occasionally for refinement).
- The corpus is a **review journal**, not a formal spec: many rules are stated conversationally and some callouts contradict thread titles. Every inferred rule is tagged; unresolved items are in §16.

---

## 1. Accounts & universe

### 1.1 FX profile (CURRENT FOCUS)

- Account: Pepperstone-Demo demo (Pepperstone Group Limited), USD 50,000, 1:400, hedging; server clock UTC+2 in winter (verified by probe 2026-12-25). Login not stored in repo.
- Instruments: EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD — all exist with plain names (no suffix); 5 digits (USDJPY 3), contract 100k, min lot 0.01/step 0.01, stops level 0, floating spread.
- Entry/confirmation timeframe: **M5** [E-strong; t061 says indices are usually M1, FX/metals M5; M15 fallback in t014/t022/t025/t081].
- Sessions: London and New York preferred; Asian session allowed but lower probability / downgraded (see §10). [E-strong]
- Broker symbol names/suffixes: CONFIRMED plain names (probe 2026-12-25). Second-profile check: US30, US500, US2000, XAUUSD, XAGUSD, XPTUSD exist; US100 and USOIL names not found (resolve later).

### 1.2 Indices / metals / oil profile (DEFERRED)

- Account: TBD (demo broker/server/login)
- Instruments: US30, US100, US500, US2000, XAUUSD, XAGUSD, XPTUSD, USOIL
- Entry/confirmation timeframe:
  - US30, US100, US500, US2000: **M1** [E-strong; t061]
  - Gold, silver, platinum: **M5** [E-strong; t015, t025, t047, t069, t081]
  - USOIL: **OPEN** (M1 or M5?)
- M1 index MSS is currently discretionary; labelled `VALID` / `INVALID` screenshots needed to define mechanical criteria (§6.4).
- Data source nuance: the trader sometimes uses **futures** charts for indices and even FX (t040 CHF futures; t066 "we prioritise futures"; t034 CFD charts differed). MT5 Pepperstone CFDs may not match; decide whether to accept CFD-only data or source futures. **OPEN**

---

## 2. Strategy overview (mechanical pipeline)

Observed top-down flow (E-strong across corpus; see `EVIDENCE.md` §1):

1. **HTF context** (§3): mark PD arrays (FVGs, FVG+OB) on 1D/4H/3H/2H/1H and liquidity levels/DOL (§4).
2. **Bias** (§3): longs only when all opposing bearish HTF PD arrays are invalidated (candle close beyond zone); shorts mirror. One-sided market (no opposing FVG formed during the drop) strengthens the setup (t015).
3. **Location** (§3–§5): wait for price to trade into the qualifying HTF FVG(+OB). Exception: if major liquidity was already purged and all opposing HTFs are invalidated, an entry may be taken without the HTF FVG tap (t020).
4. **LTF confirmation** (§6): on entry TF (M5 FX/metals, M1 indices; M15/M1 fallback), wait for **BOS/MSS** + **FVG(+OB)**; enter on **candle close** or on retracement if SL too wide / 1:3RR not achievable.
5. **Risk** (§7–§8): SL beyond last OB (or lowest OB / wick); TP fixed 1:3RR at DOL/next PD array, prioritizing low-hanging 1:3RR over ultimate DOL.
6. **Management** (§8–§9): 0.5% risk; stop for day after win; up to 2 retries (3 entries/day); Asian session downgraded; avoid pre-news entries; news is manipulation fuel.

---

## 3. Higher-timeframe environment & invalidation (FX)

### 3.1 PD arrays and timeframes

- **HTF-1 (H, E-strong)**: Mark PD arrays on **1D, 4H, 3H, 2H, 1H** (1W appears in t033/t042; 15m/5m for refinement in t002/t014/t025/t081).
- **HTF-2 (H, E-strong)**: A PD array is an FVG, an OB, or an `fvg + OB` confluence zone (§5).
- **HTF-3 (H, E-strong)**: Longs only when **all opposing bearish HTF FVGs (+OB) are invalidated**; shorts only when all opposing bullish HTF FVGs (+OB) are invalidated. Examples: t011, t019, t020, t023, t029, t038, t044, t046, t048, t052, t054, t060, t071, t078, t083.
- **HTF-4 (H, E-strong)**: **Invalidation = candle close beyond the zone on the zone's timeframe** (not a wick). Evidence: t026 (wicked through 2hr/3hr zone but respected), t044 (4hr close), t052 (1:55 1hr close), t060 (2:55 close), t061 (1hr close), t083 (21:00 1hr close). Exact body/wick and full-zone vs FVG-part rule: **OPEN**.
- **HTF-5 (H, E-strong)**: The last opposing HTF array is the "last line of defence" (t007, t011, t019, t020, t046, t052, t060); entry waits for its invalidation candle close (t052, t060).
- **HTF-6 (H, E-med)**: **One-sided condition**: no opposing HTF FVG formed while price drops into the target FVG (t015: "no bearish fvgs were formed — strong indication price didn't want to go lower"). Exact lookback ("recent price range") **OPEN**.
- **HTF-7 (H, E-med)**: Post-purge exception: if liquidity has already been taken (e.g., NY lows purged during Asian) **and** all opposing HTF FVGs are invalidated, entry may be taken without price trading to an HTF FVG (t020). If liquidity had not been taken, price must trade to an HTF FVG before entry (t020).
- **HTF-8 (D, E-med)**: Counter-HTF tolerance: a higher-TF opposing array that is not yet invalidated may be disregarded if invalidated on all other HTFs and already traded to 3+ times (t074, graded A-). Needs mechanical threshold or removal. **OPEN**
- **HTF-9 (D, E-med)**: Lower-TF evidence can override a still-valid higher-TF FVG (t083: short despite 4hr bullish FVG already traded to, because price failed to follow through and formed bearish 1hr FVG+OB). **OPEN** — clarify priority.

### 3.2 Selection when multiple arrays exist

- **HTF-10 (P, E-med)**: Next PD array in the direction of the trade is the target/DOL (t014, t047, t072); nearest qualifying array is used for entry (t012, t020, t033).
- **HTF-11 (OPEN)**: Exact priority when multiple HTF FVGs overlap or stack; whether 3H/2H/1H arrays take precedence over 4H/1D; how far back to look.

---

## 4. Liquidity and DOL (FX)

### 4.1 Tracked levels

- **LIQ-1 (H, E-strong)**: Track and label: weekly/monthly/daily highs & lows; previous week/day highs & lows; equal highs/lows; session highs/lows (Asian, pre-London, London, London lunch, NY, late NY); all-time highs; news/CPI highs (t001, t003, t011, t012, t015, t017–t020, t023, t026, t030, t034, t036–t043, t046, t049, t051, t057, t060–t062, t064, t065, t069, t070, t073–t077, t079–t083).
- **LIQ-2 (H, E-strong)**: **DOL** (draw on liquidity) = next level price is expected to draw toward; target selection prioritizes low-hanging liquidity/1:3RR over the ultimate DOL (§8).

### 4.2 Purge / sweep

- **LIQ-3 (H, E-strong)**: **Purge/sweep** = price trades beyond a tracked level (wick or body) and then rejects/returns. A sweep that reverses immediately is a "turtle soup" (t037, t038, t040). Multiple takes of the same level weaken the reversal case (t040).
- **LIQ-4 (H, E-med)**: **Valid sweep** = price reverses immediately and expands in the prior direction after taking the level; hesitation/consolidation after the purge weakens the reversal case (t075).
- **LIQ-5 (H, E-strong)**: **Post-purge continuation**: if a major level is purged and price shows no willingness to reverse / fails to return into the range, look for continuation setups in the purge direction (t015, t016, t027, t029, t036, t037, t044, t081, t083).
- **LIQ-6 (H, E-med)**: **Double purge** possible (t044: Tuesday daily low purged on FOMC, price pulled back and closed in, no 4hr FVG formed, then continued previous direction); rare.
- **LIQ-7 (H, E-strong)**: **Liquidity already taken before entry lowers quality**: A+ → A- (t030 weekly low purge before FVG; t042 weekly high purge + Asian; t040, t052) or A+ → B+ (t011 "liquidity DOL had already been taken"). A major low/high purge can also signal possible reversal (t052).
- **LIQ-8 (H, E-strong)**: **DOL hit before entry** = downgrade A+ → A- (t003).
- **LIQ-9 (OPEN)**: Exact "major" level list; minimum wick/close beyond to count as purge; time window after purge; measurable "aggressive continuation" / "lack of willingness"; equal-touch count; how to distinguish "purged and reversed" vs "purged and continued".

---

## 5. FVG / OB definitions and states (working definitions — exact rules OPEN)

- **FVG-1 (H, E-open)**: Working definition: classic 3-candle imbalance. Bullish FVG = gap between candle 1 high and candle 3 low after an up-displacement; bearish FVG = gap between candle 1 low and candle 3 high after a down-displacement. **OPEN**: body-vs-wick gap, minimum size per TF, whether middle candle must be displacement.
- **FVG-2 (H, E-open)**: Working definition: OB = last opposite-colour candle before the displacement leg (bullish OB = last down candle before up-move; bearish OB = last up candle before down-move). **OPEN**: exact candle selection and body-vs-wick boundaries.
- **FVG-3 (H, E-strong)**: `fvg + OB` = confluence zone where FVG and OB overlap; drawn as a single rectangle. `plain fvg` = FVG without OB confluence (labels `4hr fvg` t015/t069, `2hr fvg` t019, `bearish 1hr fvg` t066/t073, `bearish 4hr fvg` t078, `1hr fvg` t054/t071). See §14 for "plain" in grades.
- **FVG-4 (H, E-strong)**: Zone is confirmed/formed on the **close** of the candle that completes the pattern (`formed once the 21:00 candle closed`, `formed once the 2AM candle closed`, t011, t020, t044, t060, t081).
- **FVG-5 (H, E-strong)**: **Touched/traded to** = price enters the zone (wick or body) and may reject; a zone can be tapped multiple times and still be respected (t019, t026, t028, t047, t049, t074, t077, t080, t081).
- **FVG-6 (H, E-strong)**: **Invalidated** = candle close beyond the zone on its timeframe (§3.1 HTF-4). A wick through that closes back inside is not invalidation (t026).
- **FVG-7 (H, E-med)**: **Reclaimed FVG** = FVG previously traded to but not invalidated, then traded to again and respected (t007, t060).
- **FVG-8 (H, E-med)**: **GAP / volume imbalance** can act as FVG/PD array (t001 daily volume imbalance/GAP).
- **FVG-9 (D, E-med)**: **IOFED** — verbatim in t002, t003, t011, t044, t047, t048, t049, t051, t053, t069, t071. Used when price taps the FVG and immediately rejects/expands (one-touch rejection). Best reading: **"in-and-out FVG"**. Confirm with user; decide if it is a required entry pattern or descriptive. **OPEN**
- **FVG-10 (OPEN)**: How many touches weaken a zone; whether zones are redrawn/merged when overlapping; minimum gap size; zone expiry.

---

## 6. LTF confirmation and entry trigger (FX)

### 6.1 Timeframe

- **ENT-1 (H, E-strong)**: Entry TF = **M5 for FX/metals**, **M1 for indices** (t061: "indices is usually 1 min TF entries"; t026: drop to 1m when 5m lacks PD arrays; t002/t014/t022/t025/t081: 15m fallback/confirmation).
- **ENT-2 (P, E-med)**: Use M15 when 5m has no qualifying FVG and 15m BOS+FVG is clean (t014, t022, t025, t081); use M1 when 5m lacks PD arrays during high volatility (t026) or for precision (t007, t031, t037, t044, t046, t057, t058, t061, t065, t066, t072, t073, t075, t079).

### 6.2 BOS / MSS

- **ENT-3 (H, E-strong)**: Wait for **BOS/MSS** on entry TF after price reaches the HTF zone. `BOS` and `MSS` are used interchangeably (t045 "first MSS"; elsewhere `BOS`).
- **ENT-4 (H, E-strong)**: BOS must be accompanied by an **entry-TF FVG (+OB)**; no FVG → no entry:
  - t003: "as long as we have a 5 min fvg and a BOS, that's enough for a long entry".
  - t014: 5m BOS 3:30 but no 5m FVG → no entry; entry on 3:45 close with 15m OB SL.
  - t042: 5m BOS 18:20, first 5m FVG 18:40 → entry.
  - t047: 5m BOS 1:35, no 5m FVG → no entry.
  - t083: 5m BOS 3:00, 5m FVG at 3:05 close → entry.
  - t044: 1m BOS 10:13, 1m FVG 10:14 → entry.
  - t077: 5m BOS 2:40, 5m FVG 2:50 close → entry.
- **ENT-5 (H, E-strong)**: **Entry on candle close** (close of the candle that forms the entry-TF FVG / after BOS). t026: "we wait for candle closures before making our entries"; t012 (9:50 close after 9:45 BOS), t014 (3:45 close), t037 (9:31 close), t039 (7:55 close), t083 (3:05 close).
- **ENT-6 (H, E-strong)**: **Retracement into the entry-TF FVG is not required** if risk is acceptable; entry can be at market on close/expansion (t001, t003, t004, t007, t016, t037, t043, t072, t083).
- **ENT-7 (H, E-strong)**: **Wait for retracement** when SL is too wide or 1:3RR is not achievable at the immediate entry; retracement into entry-TF FVG/OB tightens SL (t036, t038, t043, t045, t053, t060, t062, t066, t069, t073, t078, t081).
- **ENT-8 (H, E-med)**: Choose the BOS that gives an acceptable SL and 1:3RR to the next DOL/PD array; 1st/2nd/3rd BOS may have different risk/probability (t066); later BOS also used after stop-outs (t045, t049, t051, t061, t075, t079, t081).
- **ENT-9 (H, E-med)**: **BOS validity**:
  - t050: "invalid 1 min BOS" = not enough candles formed before the BOS, especially 1m; preceded by a 3-candle pattern.
  - t008: not pronounced → smaller position / risk management.
  - t071: "wasn't the perfect BOS but we would still take the trade" (A plain).
  - t061: "unnatural" BOS → loss.
  - t081: invalid 5m BOS → stopped out.
  - **OPEN**: exact swing definition (lookback/fractal), close-by-body vs wick, minimum candles before BOS, displacement size.
- **ENT-10 (H, E-med)**: Equities open 09:30 ET is a manipulation window; wait for the post-open BOS (t002, t037, t038, t049).
- **ENT-11 (OPEN)**: Exact entry price options (close of FVG candle vs close of BOS candle vs limit at FVG edge); whether pending orders are used; slippage handling; exact "too-wide SL" threshold per instrument (§7).

---

## 7. Stop loss (FX)

- **SL-1 (H, E-strong)**: Default SL beyond the OB anchoring the entry-TF move (below bullish OB for longs, above bearish OB for shorts). Variants in corpus:
  - below 1m OB (t001, t013, t029, t031, t065, t079);
  - above OB wick (t017, t025);
  - above/below body of last OB (t041: "as long as our SL is above the body of the last OB, our entry should be safe"; t077: bodies of last 5m OB avoided BE stop-out);
  - lowest OB / as low as possible when price retraces deep (t047, t036);
  - last 5m/1m OB before expansion (t043, t049, t053, t060, t079);
  - highest bearish OB (t057);
  - first orderblock when price left 1/5/15m FVGs (t008);
  - 15m OB when no 5m FVG (t014);
  - below lowest low to prevent premature exits (t012).
- **SL-2 (H, E-strong)**: **Per-instrument max SL caps** (observed):
  - USDCHF ~9 pips max (t062); 8 pips considered or wait 6 pips (t040); 13 pips too wide (t062).
  - USDCAD 10 pips "quite a lot"; wait ≤8 pips (t060).
  - NZDUSD 10.7 pips too wide (t053); 8.8 pips too wide (t055); 5–6 pips typical (t017); 6.2 pips (t071); 5 pips needed for TP (t043).
  - GBPUSD 11.7 pips acceptable (t056).
  - EURUSD 17 pips unlikely clean entry; 9 pips reasonable during FOMC (t046).
  - USDJPY 20.8 pips (0.208) accepted (t078).
  - Indices/metals examples: US2000 26 pts (t066), US30 76 pts (t072), NQ 34 pts (t074), XAUUSD 7.71 (0.178%) (t047), XAGUSD 0.210 (0.355%) (t069). `#rules` initial notes: NAS100 30 pips, SP500 5–8 pips, XAUUSD 30–50 pips (×10).
  - **OPEN**: finalize table as hard caps or ATR-based; confirm units (pips vs points vs price).
- **SL-3 (H, E-strong)**: If SL > cap or too wide → wait for retracement into entry-TF FVG/OB to tighten SL (t036, t038, t043, t045, t053, t060, t062, t069, t073, t078, t081); sometimes wait for next BOS / closer OB (t045, t053, t060).
- **SL-4 (H, E-med)**: SL may be placed to allow breakeven at 1:2RR when the near target is weekly high and expansion beyond is unknown (t004).
- **SL-5 (H, E-med)**: **Breakeven**: once trade reaches ≥2RR, move stop to breakeven (t079: 2.68RR "more than 2RR which is the minimum for breakeven"; t077 BE risk if SL too tight). Confirm if mandatory rule. **OPEN**
- **SL-6 (D, E-med)**: Aggressive trailing only when initial RR to next DOL is ~1:1.2 (t013); not standard. **OPEN**
- **SL-7 (OPEN)**: Exact OB boundary for SL (body vs wick; which OB when multiple); "lowest OB" selection; SL around news/spread; SL for indices/metals/oil; whether SL is set at order placement (server-side) and never widened.

---

## 8. Take profit, RR and trade management (FX)

- **TP-1 (H, E-strong)**: Default target = **fixed 1:3RR** (screenshots show RR 3.0–3.5; t001–t083).
- **TP-2 (H, E-strong)**: **Prioritize low-hanging 1:3RR** over ultimate DOL; price need not reach weekly high/next PD array if 1:3RR is achieved (t012, t066, t071, t078). Target can sit inside/at the next PD array (t072).
- **TP-3 (H, E-strong)**: Target is a named liquidity/DOL/PD array (daily/weekly/monthly high/low, equal highs/lows, session highs/lows, next FVG+OB, all-time high, CPI high). If DOL is closer than 3R, wait for retracement to improve RR (t038, t069, t073, t078); if DOL is farther, take 1:3RR at/near DOL (t012, t072).
- **TP-4 (H, E-strong)**: **No partials** mentioned; full position exits at TP or SL.
- **TP-5 (H, E-med)**: **Breakeven at ≥2RR** (t079); **trailing** only in the t013 exception (initial RR ~1:1.2 to weekly high). **OPEN** — confirm whether to implement BE/trailing in EA v1.
- **TP-6 (OPEN)**: Target selection priority when multiple DOLs/PD arrays exist; what to do if DOL is between 2R and 3R; whether TP must be exactly 3R from entry or at DOL with RR ≥3; rounding/tick rules.

---

## 9. Risk, retries and daily limits (FX)

- **RISK-1 (H, E-strong)**: Risk **0.5% of account per trade** (initial description; trade tool examples consistent with ~$250 risk on $50k: e.g., t001 Qty 86 × 2.9 pts = $249.4; t011 Qty 500k × 5 pips = $250).
- **RISK-2 (H, E-strong)**: **Stop trading for the day after a win** (initial description; no counter-example in corpus).
- **RISK-3 (H, E-strong)**: **Retries allowed after a loss**: up to 2 retries = **3 total entries/day**; evidence: "3rd and final entry" (t061, t081), "third ... final entry" (t045), 3 entries (t019, t028), and many 2nd-entry threads (t001, t004, t005, t011, t026, t027, t031, t033, t034, t036, t041, t043, t044, t049, t050, t051, t053, t054, t055, t060, t075, t079).
- **RISK-4 (OPEN)**: Deterministic rule for 2 vs 3 max trades ("depending on market conditions" in initial description); whether retries must be same instrument/setup or any new qualifying setup; whether same direction only; whether a BE trade counts as win/loss/retry; max daily loss/circuit breaker; correlation/basket cap; risk on balance vs equity; lot rounding/min lot; daily reset time (NY midnight vs broker midnight vs session start).
- **RISK-5 (OPEN)**: Multi-instrument scanning priority when several pairs qualify simultaneously; one position at a time per symbol vs across account.

---

## 10. Sessions and time window (FX)

- **SESS-1 (H, E-strong)**: **Asian session is lower probability** — downgrade A+ → A- or B+ (t042, t048, t055, t019; t015 AMD). "Asian trades rarely pan out from the data set" (t048). Do not treat as hard block unless user confirms; currently **downgrade**.
- **SESS-2 (H, E-med)**: **Explicit time window** exists: entries at 23:00, 23:55, 00:20 were "outside our time window" (t064, t065); "our earliest trade would have been made at 1AM EST" (t064); entry at 1:03 allowed (t065). Earliest valid entries observed: 1:00–1:03 AM (t020, t065), 1:30–1:45 (t025, t049, t052), 2:00–3:00 (t043, t053, t083), 4:10–6:00 (t006, t056, t062, t081). Latest FX entries: ~8:45–9:52 AM (t015, t038); FOMC exception 14:31 (t046); USDCHF CPI 9:07–9:08 (t040). **OPEN**: exact window start/end (working hypothesis 01:00–11:00 NY; confirm).
- **SESS-3 (H, E-med)**: **Late NY / NY close** (13:00–15:00 NY): rare; indices only; "wouldn't have taken it on currencies" (t072; t041 13:02 NQ; t016 15:10 XPT exception). **OPEN** — decide if FX blocks 11:00–24:00, and whether metals follow FX.
- **SESS-4 (P, E-strong)**: Trader's session labels (NY time): Asian ~18:00/19:00–00:00; pre-London ~00:00–02:00; London ~02:00–05:00; London lunch ~05:00–06:00; NY ~08:30–11:00; late NY ~13:00–15:00; equities open 09:30. These are the trader's conventions, not exact exchange clocks; confirm exact boundaries and DST handling.
- **SESS-5 (OPEN)**: Friday cutoff; holiday handling; no-new-trades cutoff before session end; whether entries exactly on session boundary allowed.

---

## 11. News and economic calendar (FX)

- **NEWS-1 (H, E-strong)**: High-volatility events act as manipulation/liquidity drivers: CPI, PPI, PCE, FOMC (decision + minutes + press conference), NFP, Euro Flash Manufacturing/Services PMI, initial jobless claims (t007, t008, t016, t019, t026, t034, t040, t044, t045, t046, t061, t069).
- **NEWS-2 (H, E-strong)**: **No entries shortly before high-volatility news**: t061 (1m BOS 8:27 before 8:30 jobless claims skipped; 5m post-news entry 8:50), t019 (two pre-PMI entries lost; 4:30 post-news entry), t046 (pre-press-conference entry skipped; 14:31 post-conference entry). **OPEN**: exact blackout before/after per event; whether only high-impact blocks; event-currency mapping.
- **NEWS-3 (H, E-med)**: News wicks can purge liquidity (t026, t034, t040) and create double purges (t044); after news, wait for post-news BOS/FVG (t019, t046, t061).
- **NEWS-4 (H, E-med)**: During high volatility with no 5m PD arrays, drop to 1m (t026).
- **NEWS-5 (H, E-med)**: FOMC timing: decision 14:00 ET, press conference ~14:30 ET (t046).
- **NEWS-6 (H, E-strong)**: Data source split: forward demo = MT5 built-in economic calendar (verified working); Strategy Tester = exported calendar CSV snapshot (calendar functions unavailable in tester).
- **NEWS-7 (OPEN)**: Importance levels; exposure mapping per symbol (e.g., EURUSD → EUR + USD); blackout before/after; action on open positions/pending orders; cooldown/re-evaluation; missing/stale calendar fail-closed policy; unscheduled news; mapping for indices/metals/oil; whether FOMC press conference end is the unblock time.

---

## 12. Execution, costs and edge cases (FX)

- **EXEC-1 (OPEN)**: Max spread per instrument and/or spread as fraction of SL/ATR; skip if exceeded.
- **EXEC-2 (OPEN)**: Order type/filling mode; slippage tolerance/max deviation; retry on requote.
- **EXEC-3 (OPEN)**: Symbol specs: digits, point, tick value, contract size, min/max lot, min stop distance, freeze level (probe Pepperstone-Demo and record).
- **EXEC-4 (OPEN)**: Weekend/rollover gap handling; swap/commission impact on 1:3RR.
- **EXEC-5 (OPEN)**: Restart/reconnect recovery: rebuild daily counters/open-position state from history/files; EA state persistence; server-side SL/TP protection.
- **EXEC-6 (OPEN)**: Logging failure behaviour (fail-open vs fail-closed).

---

## 13. Logging and audit

Every candidate and decision logged as append-only CSV, including rejections:

- timestamp (NY time + UTC + broker server time), account/profile, instrument, session
- config/rulebook version
- HTF FVG/OB candidates: timeframe, direction, boundaries, formation time, state (fresh/touched/reclaimed/invalidated)
- opposing-FVG flags, liquidity levels/sweep state, post-purge scenario
- LTF BOS/MSS details (swing level, close, candle count), entry-TF FVG details, close-beyond status, SL distance, entry mode (market-on-close vs retracement)
- decision + rejection reason(s)
- order id / ticket / SL / TP / result / MFE / MAE
- screenshot/reference id (tNNN / image)

---

## 14. Grading scheme (observed; semantics OPEN)

- **GRADE-1 (E-strong)**: Labels observed: `A+ setup` (35), `A- setup` (26), `A plain setup` (16), `B+ setup` (4), `B+ plain setup` (1), no grade (1: t042, callout says A-). Grade is setup quality/probability, not outcome or RR.
- **GRADE-2 (E-strong)**: **A+** = textbook alignment: clean HTF PD array, opposing HTF arrays invalidated, DOL intact, valid/pronounced BOS, entry at BOS/close with acceptable SL, 1:3RR to DOL/next PD array, London/NY, no news risk (t011, t012, t013, t014, t016, t024, t025, t048, t056).
- **GRADE-3 (E-strong)**: **A- / downgrades from A+**: DOL hit before entry (t003); earlier HTF-touch entry would have lost / first entry stopped out and retried (t004, t005, t012, t026, t027, t034, t036, t041, t049, t050, t051, t061, t075, t079); major liquidity purged before FVG formed (t030, t040, t042); Asian session (t042, t048, t055); counter-HTF 4hr FVG not invalidated (t074); trading with higher-TF bullish daily FVG present and no lower HTF FVGs (t070); SL/retracement/re-entry issues (t043, t053, t055).
- **GRADE-4 (E-strong)**: **B+**: liquidity/DOL already taken before entry (t011 "more of a B+ setup than an A+ because liquidity DOL had already been taken"; t020); multiple stop-outs/retries (t028, t045, t081; t019 two pre-news losses then post-news win). Thread t011 is A+ for the primary entry and B+ for the alternative 2nd entry — multiple entries in one thread can have different grades.
- **GRADE-5 (E-med, unresolved)**: **"plain"** — two hypotheses:
  - **P1 (preferred)**: "plain" = standard/neutral grade (not +/not −); A plain sits between A+ and A-; used when valid setup has an imperfection that does not drop it to A- (needed retracement for 1:3RR t038/t069/t073/t078; 1:3RR before next PD array/DOL t066/t071/t072; imperfect BOS t071; non-typical entry/SL t065; "A- or A plain" t065; "more of an A plain setup rather than an A+ setup" t072).
  - **P2**: "plain" = plain FVG (HTF FVG without OB confluence). Fits 6/17 plain threads (t015, t019, t066, t069, t073, t078) but contradicted by t006, t038, t072, t083 (plain grade with explicit `fvg + OB` zones). Possibly trader vocabulary leaking into grade labels.
  - **OPEN**: confirm P1 vs P2; confirm ordering `A+ > A plain > A- > B+ > B+ plain`; confirm whether grade affects EA behaviour (trade only A+/A plain? size by grade? journal label only?).
- **GRADE-6 (E-med)**: Discrepancies: t071 title A+ vs callout A plain; t042 no title grade vs callout A-; t006 A plain with `+ OB` zones unexplained; t083 title USD/CHF vs charts USDCAD. See `EVIDENCE.md` §3.5.

---

## 15. Contradictions and data-quality issues

1. t083 title `USD/CHF` vs charts `USDCAD` (resolved: USDCAD).
2. t071 title `A+ setup` vs callout `A plain setup` (use callout → A plain).
3. t042 no title grade vs callout A- (use callout → A-).
4. t006 A plain with `2hr fvg + OB` / `5 min fvg + OB`; 15m trade tool at equal daily lows BOS — unresolved.
5. "plain" vs `+ OB` conflict (t006, t038, t072, t083).
6. Time notation (`17:00PM`, `18:50AM`, `13:00PM`, `14:00PM`, `15PM`, `00:00AM`, `23:00PM`, `20:00PM`); "EST" used while charts show UTC−4 (EDT).
7. Session labels differ from exact exchange clocks (London at 2 AM NY, London lunch 5–6 AM NY).
8. Futures vs CFD data divergence (t034, t040, t066; "we prioritise futures").
9. Typos: `1:33RR` (t012), `1-3RR` (t025), `pre-mature exists` (t012), `IOFED`.
10. t001 uses daily volume imbalance/GAP as FVG (special case).
11. Early threads t001–t010 lack instrument in title; resolved from headers.
12. No formal algorithmic definitions in corpus for FVG, OB, BOS, purge, "valid" criteria — main gaps.

---

## 16. FX v1 intake checklist (status)

| # | Item | Status |
|---|---|---|
| 1 | FX account/leverage/broker demo details and symbol names | DONE (probe 2026-12-25) |
| 2 | Confirmation timeframe M5; additional FVG timeframes | M5 confirmed; M15/M1 fallback observed; M45/M30 not used in corpus — confirm |
| 3 | FVG creation/touch/invalidation per HTF | Working definitions in §5; exact body/wick/min-size OPEN |
| 4 | "Recent"/opposing FVG/one-sided rule | Opposing-invalidation rule strong; exact lookback/HTF set OPEN |
| 5 | Liquidity levels, sweep, post-purge scenarios | Tracked levels strong; exact sweep/continuation thresholds OPEN |
| 6 | M5 swing, MSS/BOS, close-beyond, displacement, displacement FVG | BOS+FVG+close rule strong; swing/displacement/valid-BOS exact OPEN |
| 7 | Entry trigger, SL, too-wide threshold, retracement entry | Entry-close/retracement strong; SL caps partial; exact OB SL OPEN |
| 8 | Retry logic and daily reset; 2 vs 3 trades | Max 3 entries evidence strong; 2-vs-3/daily reset OPEN |
| 9 | Sessions and news blackout policy | Window exists (01:00 start evidence); exact end/blackout OPEN |
| 10 | Spread cap and execution edge cases | OPEN |
| 11 | Grading semantics and EA use of grade | Hypotheses in §14; OPEN |
| 12 | IOFED meaning | Best reading "in-and-out FVG"; OPEN |
| 13 | Indices/metals/oil profile | Deferred; US100/USOIL symbol names unresolved |

### Priority questions for user

1. FVG exact rule: 3-candle body-gap or wick-gap? minimum size?
2. OB exact rule: which candle, body or wick? How is `fvg + OB` zone bounded?
3. BOS exact rule: swing lookback, close vs wick, minimum candles before BOS, "3-candle pattern"?
4. HTF set: only 1D/4H/3H/2H/1H, or also 1W/15m? How far back for opposing FVGs?
5. Invalidation: candle close beyond zone on that TF — body close or any close? full zone or FVG part?
6. Entry price: close of FVG candle vs BOS candle vs limit at FVG? When is retracement mandatory?
7. SL: body vs wick; immediate OB vs lowest OB; confirm per-pair max SL caps.
8. Time window: exact start/end in NY time for FX; Asian allowed or blocked? Late NY FX?
9. News: which events, blackout before/after, currency mapping, FOMC press conference, missing calendar.
10. Retries: max 3/day confirmed? same instrument? BE counts? daily reset?
11. Grading: confirm rubric/ordering; what "plain" means; does grade change EA behaviour?
12. IOFED: confirm meaning and whether required.

---

## 17. References

- `rules/EVIDENCE.md` — full evidence map, quotes, grading analysis, contradictions, thread index.
- `data/ocr/digest.md` — compact OCR callouts for all 83 threads.
- `data/ocr/notes/tNNN.md` — per-thread OCR notes.
- `data/analysis/batch_03_notes.md`, `batch_04_notes.md`, `batch_06_notes.md`, `batch_12_notes.md` — full-image notes for 24 threads.
- `data/discord/threads.json` — thread metadata (titles, grades, instruments).
- `scripts/ocr_vision.swift`, `scripts/ocr_all.py`, `scripts/ocr_to_notes.py`, `scripts/ocr_digest.py`, `scripts/discord_export.py`.
