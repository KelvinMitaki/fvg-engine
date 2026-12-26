# Evidence Synthesis — Discord Trade-Review Corpus

Version: `v0.3.8-evidence` (2026-12-26) — corpus analysis from `v0.2`, reconciled against `rules/RULES.md` `v0.3.8`.
Companion to `rules/RULES.md` and `rules/VARIABLES.md`. This document maps the rule claims seen in the 83-thread Discord corpus to their source threads (`tNNN`) and separates **observed**, **inferred**, and **superseded** items.

> **Normative source:** `rules/RULES.md` v0.3.8 is the single source of truth. This file is a historical evidence map of the screenshot/review corpus. Where the corpus and RULES.md disagree, RULES.md wins.

---

## v0.2 → v0.3 reconciliation (2026-12-25)

The trader clarified the authoritative model after the screenshots were shared. The corpus is a review journal from a period when the rules were still evolving, so several screenshot-derived assumptions are now **superseded**. They stay documented here for context and as calibration references.

| # | v0.2 (screenshot-derived) | v0.3 authoritative rule |
|---|---|---|
| 1 | HTF bias set included 1W and 1D (plus 4H/3H/2H/1H) | **H4, H3, H2, H1 only** (weekly/daily removed from HTF) |
| 2 | PD arrays included `FVG + OB` confluence zones; OB used for context | **FVG-only model**; OB used **only** to place the SL (`sl below/above body of lowest/highest OB`) |
| 3 | IOFED was a recurring pattern term | **Not part of the model**; removed |
| 4 | Asian session allowed but lower probability (downgrade) | **Asian session is NEVER traded** (FX: 17:00–00:59 NY) |
| 5 | DOL included daily, equal, and session highs/lows | **DOL = weekly highs/lows and monthly highs/lows only** (daily excluded for now) |
| 6 | Counter-HTF tolerance (t074), lower-TF overriding higher-TF (t083), one-sided condition (t015), no-HTF-tap after liquidity taken (t020) | Not in the authoritative model; **one-sided** subsumed by opposing-FVG rule; **t020/no-tap and t074/t083 exceptions superseded** unless reconfirmed |
| 7 | Reversal / "turtle soup" setups discussed | **Continuation setups only**; no reversal/turtle-soup trades |
| 8 | Grading (`A+`, `A-`, `A plain`, `B+`, `B+ plain`) analysed as a potential input | **Post-hoc journal labels only**; never used by the EA. The "plain" analysis is no longer blocking |
| 9 | Retracement taken whenever SL/RR was unsuitable (many examples) | Narrowed to **exactly two cases**: (1) DOL closer than 3R at the trigger; (2) price already beyond planned SL distance +1 pip tolerance |
| 10 | Per-instrument SL caps inferred from screenshots (USDCHF ~9, USDCAD 8, NZDUSD 8, EURUSD 9, GBPUSD 11.7, USDJPY 20.8) | Replaced by **3–5 day average daily range → planned SL**; screenshot numbers become calibration sanity checks |
| 11 | Max 3 entries/day (1 win stop; 2 retries) | **Win stops day; 3 losses or 1.5% cumulative stops day; BEs don't count**; trade count itself not capped |
| 12 | News blocks for jobless claims, PMI, PCE, etc. observed in screenshots | **High-impact set = FOMC, NFP, CPI, PPI (conditional)**; other releases no longer block by default |
| 13 | Session labels approximate (London 2–5 AM, lunch 5–6, NY 8:30–11, late NY 13–15) | Exact NY windows: Asian 17:00–00:59; pre-London 01–02, London 02–05, lunch 05–07, NY 07–11, late-London 11–13; nothing after 13:00 except FOMC 14:31–15:00 |
| 14 | Invalidation only when HTF FVG closed beyond | Also **setup invalidated when price reaches DOL** |
| 15 | "No opposing FVG formed during the drop" (t015) as a separate filter | Subsumed by the opposing-FVG lookback check |
| 16 | Live futures charts used for some screenshots ("we prioritise futures") | Deferred data-source issue; FX profile will use Pepperstone CFDs |
| 17 | Time notation "EST" with UTC−4 charts treated as a data-quality contradiction | It is the trader's name for the **NY local clock** (EDT UTC−4 in summer, EST UTC−5 in winter); not a contradiction. All time references normalized to `America/New_York` |

### Old blockers — status after the clarification

| Prior question | v0.3 status |
|---|---|
| FVG definition | **Resolved** (3-candle; close c3 > high c1; middle-candle unvisited region; gaps excluded). Minor precedences in RULES §12.A #1 |
| OB definition | **Resolved for SL** (bull OB = down candle, bear OB = up candle; SL below/above body of lowest/highest OB). Window details OPEN |
| MSS/BOS validity | **Resolved** (1-bar swing high/low; later candle *closes* above/below the swing wick; no expiry; long-wick exception deferred) |
| HTF set & lookback | HTF set **resolved** (H4–H1); lookback **OPEN** → 300-bar starting parameter + framework |
| Invalidation | **Resolved** (same-TF close outside FVG; wick-through valid; unlimited reclaims) |
| Entry price / trigger | **Resolved** (entry only after MSS + qualifying FVG; FVG before or after MSS; retracement only in two cases). Fill/retracement mechanics OPEN |
| SL | **Mostly resolved** (OB body; 3–5 day ADR; 1 pip tolerance). Multiplier formula + OB window OPEN |
| Time window | **Resolved** (01:00–13:00 NY; Asian never; FOMC 14:31–15:00) |
| News policy | **Resolved** for FOMC/NFP/CPI/PPI; PPI speed condition + FOMC-day edge cases OPEN |
| Retries / daily limits | **Resolved** (0.5% risk; win stops; 3 losses or 1.5%; BE excluded; re-entry rule). Reset time/basis OPEN |
| Grading | **Resolved** — post-hoc, excluded from logic |
| IOFED | **Resolved** — not part of the model |

### v0.3.1–v0.3.2 clarifications (trader answers to the open rule questions)

- **Asian session** runs **17:00–00:59 NY** for FX (the 00:00–01:00 "dead zone" is gone; entries start 01:00).
- **HTF FVG wick-through** while the forming HTF candle is still open does **not** invalidate — the LTF trigger may fire; `htf_wickthrough_policy` = `closed_bars_only` (default) / `wait_htf_close` / `wait_return_inside` will be decided by data.
- **Re-entry SL** on a reused MSS is recomputed from the **stop-out bar** to the new trigger (`reentry_sl_window = since_stopout`).
- **FOMC day:** normal morning entries 01:00–13:00 allowed; all positions flat **before 14:00 NY**; if the day already hit a 1:3RR win → stop the day, do not trade FOMC; otherwise FOMC entries 14:31–15:00 after the press conference.
- **NFP/CPI:** pre-news entries **only 01:00–05:00 NY (pre-London + London)**; exit at 1:3RR or close at T−30min; post-news from T+5min on M1. London lunch (05:00–07:00) and later excluded.
- All remaining defaults (FVG precision, DOL anchors/touch, entry-FVG window, retracement mechanics, daily reset/risk basis, concurrent positions, PPI rule) were adopted.
- **Daily highs/lows as DOL** are explicitly deferred (revisit later with more context/data/backtesting).

### v0.3.3 clarification — opposing HTF FVG scope

- An opposing HTF FVG (H4/H3/H2/H1, own-TF 300-bar lookback) blocks a setup **only while price is trading at it and the zone has not been invalidated on its timeframe**. If price is far from the zone, entries are allowed; invalidated zones do not block.
- EA default implements this as `htf_opposing_scope = at_price`: the latest closed M5 bar range must overlap the valid opposing zone.
- The user's original corpus wording ("no opposing bearish FVG above") is therefore read narrowly: only an opposing zone currently being traded at, not every valid zone overhead.

### v0.3.4 clarification — opposing HTF FVG as DOL and cross-pair order

- A valid opposing HTF FVG that price is **close to but has not touched** does not block bias; it becomes the next draw on liquidity at its near edge (bearish bottom for longs; bullish top for shorts), alongside weekly/monthly highs/lows. If it is closer than 3R at the LTF trigger, wait for retracement per RULES §6.5; if price reaches it before entry, the setup is void (§4.3).
- Cross-pair selection is chronological: earlier trigger takes the single account slot; an earlier-formed HTF FVG that was never traded into does not reserve the slot.

### v0.3.5 clarification — remove opposing FVG DOL; Asian HTF touch retap

- **Opposing HTF FVG as DOL removed** (reverted): v0.3.4 testing showed FVG-DOL trades underperformed weekly/monthly DOL; 2025 H1 isolated A/B: no-FVG-DOL PF 0.56 / −$13,958 vs baseline FVG-DOL PF 0.51 / −$18,801.
- **Asian HTF touch rule added:** an HTF FVG touch episode starting in the Asian session (17:00–00:59 NY) does not arm a setup; price must leave and re-trade/reclaim the zone as a fresh touch episode at/after 01:00 NY. Both rule changes combined: PF 0.71 / −$8,832 / DD 19.8% on 2025 H1 (still negative; wider data pending).

### v0.3.6 clarification — opposing-FVG scope and pending-order fixes

- **2025-01-20 AUDUSD sandwich trade:** short triggered with a bearish H2 setup FVG above (`0.62150–0.62204`) and a bullish H2 opposing FVG below (`0.61998–0.62041`); at_price did not block at the 01:00 trigger because price (`0.62072`) was 3.1 pips above the bullish zone. The pending sell limit survived the 01:05 touch of the opposing zone and filled at 01:54:40 into a loss. Investigation confirmed the bullish H2 FVG exists in the broker data exactly (formation candles 17:00/19:00/21:00 NY on 19 Jan; engine stamps formTime 21:00 NY).
- **Scope A/B on 2025 H1 (pre-fix, v0.3.5 defaults):** within_atr K=1 PF 0.79 / −$6,359 / DD 17.4%; at_price PF 0.71 / −$8,594 / DD 19.8%; on_path_to_dol PF 0.67 / −$8,319; within_atr K=2/3/5 PF 0.65/0.59/0.54. Default changed to `within_atr` K=1.0.
- **Attempted fixes rejected:** with within_atr K=1 on 2025 H1, clean scope was PF 0.79 / −$6,359 (177 opens); canceling pending limits on opposing bias gave PF 0.66 / −$11,559 (195 opens); trigger-time DOL state refresh gave PF 0.69 / −$10,270 (190 opens). Both reverted; the 2025-01-20 AUDUSD trade is already rejected at signal under within_atr (`BIAS_OPPOSING_FVG`).

### v0.3.7 clarification — post-DOL-purge continuation

- After a DOL purge, an HTF FVG formed at or before the purge (including on the purge leg) is low-probability/stale and must not arm a continuation setup. Wait for a new HTF FVG to form on the leg lower (short) / higher (long) after the purge confirming continuation, then trade into that new FVG.
- 2025-01-13 AUDUSD example: DOL low purged at `2025-01-12 23:30 NY`; H2 bearish FVG formed `2025-01-12 23:00 NY`; it is now rejected/stale (`POST_DOL_PURGE_STALE_FVG`), eliminating the three Jan 13 continuation shorts.
- 2025 H1 validation: 149 opens / net −$5,139 / PF 0.791 / DD 15.8% (vs v0.3.6: 177 opens / −$6,359 / PF 0.789 / DD 17.4%).

### v0.3.8 clarification — session-gap filter

- The AUDUSD 2025-01-30 H4 bearish FVG (candles 09:00/13:00/17:00 NY; zone 0.62174–0.62242) is valid; it was wrongly discarded because the c3 bar starts at server 00:00 (NY 17:00), the broker's daily rollover, which `HasSessionGap()` treated as a session break.
- Session-gap exclusion now applies only when consecutive bars have a time gap greater than the timeframe period (weekend/holiday/opening discontinuity), not to normal contiguous server-day rollover bars.

### What the corpus is still used for

- **Calibration sanity checks:** screenshot SL distances per pair (RULES §7.2 / VARIABLES F5), retracement examples, BE example (t079), pre-news close behaviour, session timing examples.
- **Corpus vocabulary:** `FVG`, `MSS/BOS`, `OB`, `DOL`, `reclaimed FVG`, `purge`.
- **Screenshot regression fixtures:** compare EA-detected FVGs/MSS on MT5 data with screenshot examples (allowing for broker daily-close/open and bar-alignment differences).
- **Open data-source question:** futures vs CFD divergence (t034, t040, t066) remains unresolved and deferred.

---

## v0.2 corpus analysis (historical, unchanged below)

The sections below document what the screenshots showed during the v0.2 review. Read them with the reconciliation table above in mind.

---

## 0. Corpus & method

- **Source**: Discord server `kevin's trading journal`, channel `trade-reviews`; 83 threads from week 6 through week 18 (t001–t083), 270 PNG screenshots, exported via bot API to `screenshots/discord/` (git-ignored). Metadata in `data/discord/threads.json`.
- **OCR**: macOS Vision pipeline (`scripts/ocr_vision.swift` → `scripts/ocr_all.py` → `scripts/ocr_to_notes.py` → `scripts/ocr_digest.py`). Teal callout boxes are detected by colour mask and re-OCR'd at higher resolution. All 270 images OCR'd; every thread's callouts were reviewed from the digest.
- **Manual image review**: 24 threads were reviewed in full image detail (`data/analysis/batch_03_notes.md`, `batch_04_notes.md`, `batch_06_notes.md`, `batch_12_notes.md`). Ambiguous OCR items were checked against the original PNGs (t006, t071, t083, IOFED callout in t071).
- **Caveats**: OCR can misread times/typos; the trader's own notes contain typos, inconsistent time formats (`17:00PM EST`, `18:50AM EST`, `13:00PM EST`), and occasional clipped text. Callout quotes below are paraphrased unless in quotation marks. Times are the trader's stated New York local times; "EST" is used year-round for the NY clock — the screenshot charts are UTC−4 (EDT) for most of the corpus and UTC−5 (EST) for the November threads.

### Grade counts (from thread titles)

| Grade | Count | FX | Index | Metal | Oil |
|---|---:|---:|---:|---:|---:|
| A+ setup | 35 | 17 | 10 | 7 | 1 |
| A- setup | 26 | 11 | 11 | 4 | 0 |
| A plain setup | 16 | 8 | 5 | 3 | 0 |
| B+ setup | 4 | 2 | 0 | 2 | 0 |
| B+ plain setup | 1 | 1 | 0 | 0 | 0 |
| no grade (t042) | 1 | 1 | 0 | 0 | 0 |
| **Total** | **83** | **40** | **26** | **16** | **1** |

Notes:
- FX class here includes EURGBP (t006) and cross-checked unlabeled early threads.
- t001–t010 have no instrument in the thread title; instrument resolved from chart headers: t001/t002/t008 SPX500, t003/t005 XAUUSD, t004 GBPUSD, t006 EURGBP, t007 USDCHF, t009 NZDUSD, t010 EURUSD.
- t042 title has no grade; its callout says "making this an A- setup".
- t071 title says `A+ setup`; its callout says "for an A plain setup".
- t083 title says `USD/CHF`; all three chart headers read `U.S. Dollar / Canadian Dollar` (USDCAD), and the chart label reads `USDCAD`.

---

## 1. The strategy in one paragraph (observed)

Top-down, liquidity-driven FVG model. On HTF (1D / 4H / 3H / 2H / 1H, occasionally 1W or 15m/5m), mark **PD arrays** (FVGs and FVG+OB zones) and **DOL** (draw on liquidity: weekly/monthly/daily highs/lows, equal highs/lows, session highs/lows, prior day/week levels, all-time highs). Build a directional bias: for longs, all opposing bearish HTF PD arrays must be **invalidated** (a candle on that HTF closes beyond the zone); for shorts, mirror. Price should then trade into the qualifying HTF bullish FVG (+OB) (or, after a liquidity purge with all opposing HTF arrays invalidated, an entry may be taken without the HTF FVG tap — t020). On the entry timeframe (M5 for FX/metals; M1 for indices; sometimes M15/M1 for confirmation), wait for a **BOS/MSS** that leaves an **FVG (+OB)**; enter on the **candle close** (or on a retracement into the entry-TF FVG if the stop is too wide or 1:3RR is not yet achievable). Stop beyond the last OB (or lowest OB / wick, see §2.5). Target a fixed **1:3RR** at the next liquidity/PD array, prioritising the low-hanging 1:3RR over the ultimate DOL. Risk 0.5% per trade; stop for the day after a win; allow up to 2 retries (3 total entries/day). Asian-session setups are lower probability (A+ → A- or B+); high-volatility news is treated as a manipulation event and pre-news entries are avoided.

---

## 2. Rule evidence

### 2.1 HTF environment, bias and invalidation

**Observed (strong):**
- HTF set used for PD arrays: 1D, 4H, 3H, 2H, 1H (t006, t014, t017, t019, t020, t047, t049, t073, t083); 1W appears occasionally (t033, t042); 15m/5m are used for refinement (t002, t014, t025, t081). Timeframe token counts across OCR headers: 1h 68, 5m 61, 1m 37, 1D 34, 4h 28, 2h 18, 15m 8, 1W 3, 3h 2.
- Bias rule: **all opposing HTF FVGs (+OB) must be invalidated before looking for entries in the opposite direction**. Examples:
  - t011: "the daily bearish fvg + OB was invalidated confirming bullish prices"; later the 1hr bearish fvg + OB invalidated at 18:00 EST, "only after then would we consider looking for higher prices".
  - t020: bearish 1hr fvg + OB invalidated at 1:00 AM, "we could start to look for longs going forward".
  - t023: bullish 1hr fvg + OB must be invalidated; it is invalidated on the 2:00 AM candle close, "only then would we start looking for shorts, 3AM EST onwards".
  - t052: 5m BOS at 1:35 and 5m FVG existed, but "still no entry ... until the bullish 1hr fvg + OB was invalidated at 1:55AM EST candle closure".
  - t054: "price invalidated the bearish 1 hr fvg + OB which would be the only PD array to be respected for bearish prices".
  - t060: entry waits for the 2:55 AM candle close that invalidates the bearish 1hr fvg + OB.
  - t071: bearish 4hr fvg invalidated once the 4hr candle starting at 21:00 closed.
  - t078: bullish 4hr fvg + OB invalidated once the 4hr candle starting at 1 AM closed; the 5 AM 4hr candle formed the bearish 4hr fvg.
  - t083: bearish 1hr fvg + OB formed once the 21:00 candle closed; short narrative despite price being inside a higher-TF bullish 4hr fvg that had already been traded to (lower-TF evidence overrides).
- **Invalidation = candle close beyond the zone on that timeframe**; a wick through is not invalidation:
  - t026: price "wicked through" the 2hr/3hr fvg + OB multiple times "but respecting it".
  - t052/t060/t061/t083: invalidation tied to a specific HTF candle close (e.g., "once the 7AM EST 1hr candle closed", "once the 3AM EST 1 hour candle closed").
  - t044: bearish 4hr fvg invalidated once the 4hr candle opening at 6 AM closed.
- **One-sided / no opposing FVG formed during the drop**: t015: as price traded lower to the 4hr fvg, "no bearish fvgs were formed — this was a strong indication that price didn't want to go lower".
- **Exception — liquidity already purged + all opposing HTFs invalidated**: t020: "given that liquidity had already been taken, we don't need price to trade to a HTF fvg before looking for an entry as long as all bearish HTF fvgs have been invalidated ... if liquidity hadn't been taken, we would want to see price trade to a HTF fvg before looking for an entry."
- **Counter-HTF tolerance (A- nuance)**: t074: bearish 4hr fvg + OB was not yet invalidated, but it was invalidated on all other HTFs and had been traded to 3 times; "we would expect it to be invalidated ... if we would have waited for it to be invalidated, we would have missed the entire move". (Graded A-.)
- **Futures vs CFD priority**: t066: "this happened in futures but not in CFDs and we prioritise futures"; t034 notes CFD charts differed from futures; t040 used CHF futures for a USDCHF entry "since it had a clearer price action compared to the actual USD/CHF FOREX CFD". This matters for data source mapping on MT5.

**Open:** exact algorithmic FVG/OB definitions; exact lookback for "opposing HTF FVG"; whether all HTFs must agree; treatment of a higher-TF FVG that is still valid (t083) vs lower-TF invalidation; how to handle futures/CFD discrepancies in MT5.

### 2.2 Liquidity, DOL and post-purge behaviour

**Observed (strong):**
- DOL / liquidity levels named across the corpus: weekly high/low (t011, t012, t014, t015, t017, t018, t030, t042, t043, t060, t062, t063, t070, t076, t081, t083), monthly high/low (t001, t003), daily high/low (t003, t012, t017, t018, t025, t027, t038, t040, t042, t046, t051, t054, t060, t064, t065, t066, t074, t075), previous week's high/low (t018, t042, t052, t062, t083), equal highs/lows (t011, t012, t015, t018, t019, t026, t030, t036, t037, t038, t040, t043, t049, t051, t061, t070, t073, t079, t081), session highs/lows: Asian (t001, t019, t043, t062, t065, t069, t075, t077, t079, t082), London (t034, t040, t061, t079, t080), pre-London (t043, t077, t080, t083), London lunch (t026, t034, t040, t052, t061, t079, t080), NY (t020, t036, t057, t061), late NY (t023, t038, t057, t069), all-time highs (t051, t065), CPI/news highs (t040).
- **Purge/sweep**: price trades beyond a level and rejects/returns; equal highs/lows are a magnet ("draw on liquidity"). A "turtle soup" is a false breakout/purge that reverses (t037, t038, t040).
- **Post-purge continuation**: if a major level is purged and price shows **no willingness to reverse / fails to return into the range**, expect continuation in the purge direction and look for continuation setups (t015, t016, t027, t029, t036, t037, t044, t081, t083).
  - t015: equal weekly highs purged during Asian; "lack of willingness to return back into the range" + AMD + bullish daily close → higher prices.
  - t037: weekly low & equal daily lows purged; "no signs of price wanting to reverse for a turtle soup as it kept on expanding lower ... only look for bearish continuation trades".
  - t081: previous week's weekly low purged Monday, Monday's daily low purged Tuesday, still failed to expand higher → bearish continuation.
  - t083: weekly low purged Thursday, price failed to expand higher and stayed bearish during Asian → short.
  - t075: "for a valid Liquidity sweep on a major high/low, price should reverse immediately and start expanding the previous direction" — hesitation/consolidation after the purge weakens the reversal case.
  - t040: if it were a turtle-soup reversal, "we shouldn't see price try and take out liquidity multiple times, it would do it once and remain heavy on the downside"; multiple takes confirmed continuation.
- **Purge before setup lowers grade**:
  - t030: 5 AM 1hr candle purged previous week's weekly low and formed the bearish 1hr fvg → "this would take this trade from an A+ to an A- type setup".
  - t042: weekly high purge + Asian session → "making this an A- setup".
  - t052: weekly low purged at 3 AM; returning to the bearish 1hr fvg during London lunch would not be shorted "because a major low (weekly low) had already been purged and there's a possibility we would have seen a reversal".
  - t011: B+ alternative entry because "liquidity DOL had already been taken".
- **Liquidity taken before entry → lower grade / lower probability**: t011, t020, t052, t060, t081. But t020 explicitly allows entry without HTF FVG tap in this case if all opposing HTFs invalidated.
- **Double purge**: t044 (Tuesday daily low purged during FOMC release, price pulled back and closed in, forming no 4hr FVG → "classic example where we see a double purge before rejecting and expanding in the previous direction though they rarely").
- **DOL hit before entry**: t003 — price hit first DOL (weekly high) before giving an entry → A+ to A-.

**Open:** exact list of "major" levels; minimum wick beyond level to count as purge; time window after purge; measurable definition of "aggressive continuation" / "lack of willingness"; how many equal touches make a level; how to encode "DOL already taken" vs "purged but no reversal"; priority when multiple DOLs exist.

### 2.3 FVG / OB / PD array definitions and states

**Observed / inferred:**
- **PD array** = price delivery array; in the corpus this means an FVG, an OB, or an FVG+OB confluence zone. Zones are drawn as rectangles on the chart; labels are `fvg`, `fvg + OB`, `OB`, `daily fvg + OB`, etc.
- **FVG** (working definition, not stated algorithmically in the corpus): classic 3-candle imbalance. Bullish FVG = gap between candle 1 high and candle 3 low after an up-displacement; bearish FVG = gap between candle 1 low and candle 3 high after a down-displacement. The exact body-vs-wick rule is **OPEN**.
- **OB** (working definition, not stated algorithmically): the last opposite-colour candle before the displacement leg (bullish OB = last down candle before the up-move; bearish OB = last up candle before the down-move). Zones labeled `fvg + OB` combine the FVG and OB into one rectangle. Exact OB boundaries (body vs wick) are **OPEN**.
- **"plain" FVG** = FVG without OB confluence, explicitly visible as labels `4hr fvg` (t015, t069), `2hr fvg` (t019), `bearish 1hr fvg` (t066, t073), `bearish 4hr fvg` (t078), `1hr fvg` (t054), `4hr fvg` (t065), `1hr fvg` (t071). See §3 for why this does not fully explain the grade label "plain".
- **Touched / traded to**: price enters the zone (wick or body) and may reject. `IOFED` (verbatim in t002, t003, t011, t044, t047, t048, t049, t051, t053, t069, t071) is used exactly when price taps the FVG and immediately rejects without acceptance — best reading: **"in-and-out FVG"** (one-touch, immediate rejection/expansion). Meaning still to confirm with the user.
- **Invalidated**: candle close beyond the zone on the zone's timeframe (see §2.1). A wick through that closes back inside is not invalidation (t026).
- **Reclaimed FVG**: an FVG previously traded to but not invalidated, then traded to again and respected (t007: 2hr fvg + OB "acted as a reclaimed fvg that had already been traded to earlier but not invalidated yet"; t060: bullish 1hr fvg + OB used as a reclaimed fvg after the opposing bearish 1hr fvg + OB was invalidated).
- **GAP / volume imbalance as FVG**: t001 uses "the daily volume imbalance as our PD array to behave as FVG" / "daily volume imbalance/GAP".
- **Zone can be traded to multiple times**: t019 (2hr fvg twice), t026 (2hr/3hr fvg + OB multiple times wicking through but respecting), t028 (daily fvg + OB 3 consecutive days), t047 (4hr fvg + OB multiple times), t049 (3hr fvg twice), t074 (bearish 4hr fvg + OB traded 3 times), t077 (bearish 2hr fvg + OB), t080 (bearish 1hr fvg + OB multiple times 3–8 AM), t081 (bearish 1hr fvg + OB traded 3–7 AM).
- **Timeframe construction**: FVG/OB is confirmed once the candle closes (`formed once the 21:00 candle closed`, `formed once the 2AM candle closed`, etc.). The zone's formation time is the close of the candle that completes the 3-candle pattern.

**Open:** exact FVG and OB algorithms; minimum gap size; whether the zone is body-based or wick-based; how `fvg + OB` zone bounds are computed when the two overlap partially; how many touches before a zone is considered weak; whether "IOFED" is a formal entry pattern or just descriptive.

### 2.4 LTF confirmation and entry trigger

**Observed (strong):**
- **Entry timeframe**: M5 for FX/metals, M1 for indices. t061: "this is one of the few times we consider making entries on 5 min TF as indices is usually 1 min TF entries". t026: when 5m had no PD arrays during PCE news, "we would drop into the 1 min timeframe for our 2nd entry". M15 is occasionally used for confirmation/entry (t002, t014, t025, t081) and M5 for indices occasionally (t061). t081: 15m chart was "much cleaner" for XAGUSD index-style management.
- **BOS / MSS**: after price reaches the HTF zone, wait for a break of structure on the entry TF. `BOS` and `MSS` are used interchangeably (t045: "first MSS at 2:40AM EST"; elsewhere `BOS`). Entry requires a BOS **plus an FVG (+OB) on the entry TF**:
  - t003: "as long as we have a 5 min fvg and a BOS, that's enough for a long entry".
  - t014: 5m BOS at 3:30 but "still no fvgs on the 5 min that we would use for an entry"; entry on the 3:45 candle close with SL above the 15m OB.
  - t042: 5m BOS at 18:20, "but there wasn't an entry up to this point. price kept on expanding higher and our first 5 min FVG formed 18:40 EST".
  - t047: 5m BOS at 1:35 "but there wasn't a 5 min fvg so no entry".
  - t083: 5m BOS at 3:00 "but at this point we didn't have a 5 min fvg yet which we had to wait until the 5 min candle closure of 3:05AM EST".
  - t044: first 1m BOS 10:13; first 1m FVG formed 10:14 → entry.
  - t077: 5m BOS at 2:40 but no bearish 5m FVG yet; FVG formed at 2:50 close → entry.
- **Entry on candle close**: t026: "we wait for candle closures before making our entries". t012: entry as soon as the 9:50 candle closes after the 9:45 BOS. t014: entry on close of the 3:45 candle. t037: entry once the 9:31 candle closed. t083: 3:05 candle closure. t039: once the 7:55 candle closed. t044: 1m FVG formed 10:14 → entry.
- **Retracement into LTF FVG not required** if risk acceptable:
  - t003: "we get our BOS at 6:55AM without return to the fvg ... as long as we have a 5 min fvg and a BOS, that's enough".
  - t004: "this is enough for an entry without requiring price to trade back lower to the 5 min fvg + OB".
  - t007: 1m BOS 9:12 leaves a 1m fvg + OB → entry "without waiting for price to have to trade to the fvg".
  - t037: "price never traded back into the 1 min fvg + OB so if we had waited for price to trade back to it, we would have missed our short entry".
  - t016: 5m BOS 15:05; entry 15:10 as 5m fvg + OB formed while expanding.
  - t072: 1m BOS 15:15 triggered entry immediately.
- **Retracement required when stop is too wide or 1:3RR not achievable at the immediate entry**:
  - t036: price had expanded 8 pips from SL → wait for retracement to 5–6 pips from SL; entry on next 5m candle at 6:00.
  - t038: 1m BOS 9:45 would not give 1:3RR to DOL → wait for retracement lower, entry 9:52.
  - t043: only way to hit TP was to wait for 8:15 retracement higher after 8:10 BOS for a 5 pip SL.
  - t045: third 5m BOS at 7:45 would be an 8 pip SL; waiting until 7:50/8:00 gave 7/6 pip SL.
  - t053: 5m BOS 3:55 gave 10.7 pip SL (too wide) → wait for retracement or take closest OB.
  - t060: 10 pip SL to last OB was "quite a lot for USD/CAD" → wait for retracement to ≤8 pip SL; entry 3:45.
  - t062: 13 pip SL too wide for USDCHF (max ~9 pips) → wait for retracement into 5m fvg + OB for 9 pip SL; entry 5:15. Note: waiting for 8 pips would have missed the entry.
  - t066: 1st 1m BOS high risk/low probability; 2nd 1m BOS medium risk/high probability with exactly 1:3RR; 3rd low risk/high probability but no 1:3RR to DOL → chose 2nd.
  - t069: 5m BOS 1:25 wouldn't trigger if targeting equal lows → wait for retracement higher; entry 1:30.
  - t073: 1m BOS at 7:09 wouldn't give 1:3RR to next DOL (bullish 3hr fvg) → wait for retracement; entry 7:15.
  - t078: first 5m BOS 11:10 wouldn't give 1:3RR → wait for retracement; entry 11:15.
  - t081: after 15m BOS at 7:45, wait for retracement; 8:00 candle taps 15m fvg → entry.
- **Multiple BOS candidates**: choose the BOS that yields an acceptable SL and 1:3RR to the next DOL/PD array (t066); entries can also be taken on the 2nd/3rd BOS after a stop-out (t045, t049, t051, t061, t075, t079, t081).
- **BOS validity**:
  - t050: "invalid 1 min BOS" — "there weren't enough candle formed before the 1 min BOS took place especially in the 1 min timeframe"; a "3 candle pattern" preceded it.
  - t008: "BOS isn't as pronounced as we would want it to be hence risk management is key ... consider entering with a small position".
  - t071: 5m BOS at 2:30 "wasn't the perfect BOS but we would still take the trade".
  - t061: 1m BOS at 7:14 "wasn't the best BOS because it looked 'unnatural' and it would ultimately lead to a loss".
  - t081: 5m BOS at 3:55 "wasn't a valid one" (stopped out).
  - t015/t025/t058/t063/t082: valid BOS examples.
- **Entry TF fallback / confirmation**:
  - t002: 5m fvg + OB traded at 9:30 equities open; better entry wait post-equities open for 1m BOS + 1m fvg + OB (9:31).
  - t006: 5m entry at 4:10; alternative 15m entry at equal daily lows BOS with SL above 15m OB.
  - t020: immediate 1:00 AM entry with SL below 5m OB, or wait for 15m BOS at 1:40–1:45 for more confirmation.
  - t022: 5m BOS 21:10 but no qualifying 5m FVG; 15m fvg + OB formed and traded.
  - t025: 15m BOS 1:30 + 15m fvg 1:45 → entry, SL above 15m OB wick.
  - t026: PCE news; no 5m PD arrays → drop to 1m for 2nd entry.
  - t081: 15m BOS + 15m fvg for the final entry.
- **Equities open**: t002 waits for 9:30 equities open for manipulation; t037 entry after 9:30 spike + 1m BOS at 9:31; t038 9:30 spike lower, 1m BOS 9:45; t049 9:30 equities open expansion back to 3hr fvg.

**Open:** exact swing-high/low definition for BOS (lookback, fractal, candle count); body vs wick break; minimum displacement/close distance; exact "valid BOS" criteria (how many candles before, "3-candle pattern" definition); how to quantify "pronounced"/"perfect"/"unnatural" BOS; exact FVG formation validation inside the displacement leg; when to use M1/M15 vs M5; exact entry price rule (close of FVG candle vs close of BOS candle vs retracement limit).

### 2.5 Stop loss

**Observed (strong):**
- **Primary rule**: SL beyond the OB that anchors the entry-TF move (below bullish OB for longs, above bearish OB for shorts). Variants:
  - below 1m OB (t001, t013, t029, t031, t065, t079);
  - above OB wick (t017: "if we had a tight stoploss we would have been stopped out here at 3:25AM EST ... that's why we need our SL to be above the OB wick"; t025: above wick of 15m OB);
  - above body of last OB (t041: "as long as our SL is above the body of the last OB, our entry should be safe"; t041 2nd entry SL above body of last OB);
  - lowest OB / as low as possible (t047: "our SL wasn't at the immediate OB formed during the expansion higher because we would have been stopped out ... place our SL ideally on the lowest OB or as low as possible"; t036: "if our SL had been at the body of the 5 min OB, we would have been stopped out ... consider having our SL on an OB that's a bit lower and not the immediate one");
  - last 5m bearish OB (t043, t053, t060); last 1m OB before the drop (t079); highest bearish OB (t057); first orderblock when price left 1/5/15m FVGs (t008); 15m OB when no 5m FVG (t014); bodies of last 5m OB (t077: using bodies instead of wick avoided BE stop-out);
  - below lowest low (t012: "important that we have our stoploss below the lowest low to prevent pre-mature exits").
- **SL distance caps / acceptability (instrument-specific)**:
  - USDCHF: max ~9 pips (t062); 8 pips considered, or wait for 6 pips (t040); 13 pips "quite a lot" (t062).
  - USDCAD: 10 pips "quite a lot"; wait for ≤8 pips (t060).
  - NZDUSD: 10.7 pips too wide → wait for retracement (t053); 8.8 pips too wide → wait for ≤8 pips (t055); 5–6 pips typical (t017); 6.2 pips (t071).
  - GBPUSD: 11.7 pips acceptable because GBPUSD expands a lot and entry was at the wick/daily body (t056).
  - EURUSD: 17 pips unlikely to get a clean entry; 9 pips reasonable during FOMC (t046).
  - USDJPY: 20.8 pips (0.208, 0.132%) accepted (t078).
  - NZDUSD 5 pips needed to hit TP (t043).
  - Indices/metals examples: US2000 26 pts (t066), US30 76 pts (t072), XAUUSD 7.71 (0.178%) (t047), XAGUSD 0.210 (t0355%) (t069), NQ 34 pts (t074). #rules notes: NAS100 30 pips, SP500 5–8 pips, XAUUSD 30–50 pips (×10).
- **If SL too wide**: wait for retracement into entry-TF FVG/OB to tighten SL (t036, t038, t043, t045, t053, t060, t062, t069, t073, t078, t081); sometimes take the closer OB or wait for next BOS (t045, t053, t060).
- **SL may be placed to allow breakeven at 1:2RR** when weekly high is the only near target (t004: "allows us 1:2RR when the weekly high is hit so that we can breakeven because we don't know how far high it would expand").
- **Breakeven management**: t079: trade reached 2.68RR before reversing; "more than 2RR which is the minimum for breakeven" → stop moved to breakeven. t077: if SL had been at the wick high instead of bodies of last 5m OB, would have been stopped at BE on a 1:3RR exact hit.
- **Aggressive trailing exception**: t013: initial target weekly high was only 1:1.2RR, so "we would be trailing our stoploss aggressively as price could take out the weekly high and reject"; price kept expanding to 1:3RR.

**Open:** exact OB boundary for SL (body vs wick; which OB when multiple); exact "lowest OB" selection; per-instrument max SL table (pips/points or ATR); when to use body vs wick; whether BE at ≥2RR is a rule or a one-off; whether trailing is allowed only when DOL is <3R; SL handling around news/spread; SL for indices/metals/oil.

### 2.6 Take profit, RR and trade management

**Observed (strong):**
- **Fixed 1:3RR** is the default target; screenshots show `Risk/reward ratio: 3`, 3.0, 3.01, 3.02, 3.03, 3.04, 3.06, 3.07, 3.14, 3.15, 3.27, 3.3, 3.34, 3.5 (t001, t002, t004, t011, t021, t025, t026, t031, t037, t040, t042, t043, t044, t047, t057, t062, t069, t071, t072, t074, t075, t077, t078, t079, t080, t083).
- **Low-hanging fruit**: prioritize the 1:3RR target over the ultimate DOL; price does not need to reach the weekly high/next PD array if 1:3RR is achieved:
  - t012: "always prioritise low hanging fruit ... the low hanging fruit is the 1:3RR and not the weekly high as we don't need price to take it".
  - t066: 3rd BOS low risk/high probability but "wouldn't give us a 1:3RR to our next draw on liquidity — which made the 2nd 1 min BOS the best one".
  - t071: "we didn't need price to reach the next PD array for the 1:3RR".
  - t078: target the next bullish 4hr fvg "which would have been enough to get our 1:3RR trade setup".
  - t072: immediate entry gave 1:3RR higher inside the bearish 4hr fvg + OB; waiting for the DOL low and retracement would have missed the trade.
- **Target selection**: DOL/liquidity/next PD array (daily/weekly/monthly high/low, equal highs/lows, session highs/lows, next FVG+OB zone, all-time high). Sometimes target sits inside the next PD array (t072). Sometimes 1:3RR is reached before the DOL (t012, t034, t066, t071).
- **If DOL is closer than 3R**: wait for retracement to improve RR (t038, t069, t073, t078) or target a nearer level; if DOL is farther, take 1:3RR at/near DOL (t012, t072).
- **No partials** are mentioned anywhere in the corpus.
- **Trailing**: only t013 (aggressive trailing when initial RR to weekly high was 1:1.2); not standard.
- **Breakeven**: t079 (at ≥2RR minimum for BE); t004 (1:2RR to weekly high to allow BE); t077 (BE risk if SL too tight). Likely a rule: move to BE once ≥2RR if price shows reversal risk; confirm with user.
- **Outcome grading**: grade is assigned to the setup, not the P&L (some A- setups win; A+ setups can have lower initial RR and trail).

**Open:** exact target selection priority when multiple DOLs/PD arrays exist; whether target must be a named liquidity level or can be arbitrary 3R; handling when DOL is between 2R and 3R; whether BE at ≥2RR is mandatory; whether trailing is allowed; partials (assume none); TP for indices/metals/oil.

### 2.7 Sessions and time window

**Observed (strong):**
- **Sessions named**: Asian (accumulation), pre-London, London, London lunch, NY, late NY, NY close, equities open (9:30 AM ET).
- **Asian session is lower probability**:
  - t048: "the only thing reducing this trade probability is the time factor — given that it took place during the asian session and we know asian trades rarely pan out from the data set that we have gathered so far. that would make this trade from an A+ to an A- setup".
  - t042: "making this an A- setup because of the weekly high purge and the setup taking place during the asian session".
  - t055: "this goes to show us why not to make trades during the asian session even though all the conditions align"; first entry stopped at 2:10 AM London, 2nd entry at 4:15 AM wins.
  - t019: first two Asian/pre-news entries lost; post-news 4:30 AM entry potential winner.
  - t015: AMD — Asian/London consolidation, NY manipulation 7–8 AM, distribution higher.
- **Explicit time window**:
  - t065: first 1m BOS at 23:00 "still no entry because it was outside our time window"; entry at 1:03 AM allowed.
  - t064: entry at 23:55/00:20 "outside our time window"; "our earliest trade would have been made at 1AM EST"; entry then at 2 AM.
  - t008: 00:00 AM 1hr fvg tap was "a low risk buy (even tho it's outside our session trading hours)" — exception noted.
  - t072: 15:15 PM entry during NY close — "rare we see these setups take place and we wouldn't have taken it on currencies but on indices, there's some volatility that kicks in towards market close".
  - t041: entry 13:02 late NY (index); t016 entry 15:10 (XPT); t040 DOL hit 14:45 late NY; t046 FOMC entry 14:31 allowed.
  - Earliest valid entries observed: 1:00–1:03 AM (t020, t065); 1:30–1:45 (t025, t049, t052); 2:00–3:00 (t043, t053, t083); 4:10–6:00 (t006, t056, t062, t081). Latest FX entries: ~8:45–9:52 AM (t015, t038); t046 FOMC 14:31; t040 9:07–9:08; t061 8:50.
- **Session definitions inferred** (trader's labels, NY time): Asian ~18:00/19:00–00:00; pre-London ~00:00–02:00; London ~02:00–05:00; London lunch ~05:00–06:00; NY ~08:30–11:00; late NY ~13:00–15:00; equities open 09:30. These labels do not match standard London/NY clock boundaries exactly (the trader's "EST" is used loosely across EDT/EST; e.g., "London session at 2AM EST" while chart clock is UTC−4). **OPEN** — confirm exact windows in NY time.
- **Manipulation timings**: equities open 9:30 (t002, t037, t038, t049); NY AM 7–9 AM (t015, t040); FOMC 14:00/14:30 (t046); CPI/PPI/PCE/NFP 8:30 (t008, t026, t034, t040); PMI 3:15–3:30 (t019); jobless claims 8:30 (t061).

**Open:** exact start/end of trading window per profile (FX vs indices/metals); whether Asian setups are blocked or allowed with downgrade; exact session boundaries for "pre-London", "London lunch", "late NY", "NY close"; how to handle DST; whether Friday has an early cutoff; holiday handling.

### 2.8 News and economic calendar

**Observed (strong):**
- **News events treated as manipulation/liquidity drivers**: CPI (t007, t009, t040), PPI (t008), PCE (t026), FOMC (t016 minutes, t044, t045, t046), NFP (t034), Euro Flash PMI (t019), initial jobless claims (t061).
- **Do not enter shortly before high-volatility news**:
  - t061: 1m BOS at 8:27 before jobless claims 8:30 → "we wouldn't enter because we know how volatile that news could be with our last experiences with stoplosses not being respected"; instead 5m BOS after 8:50 close → 3rd entry.
  - t019: first two entries (1:35, 2:55) ahead of Euro PMI 3:15–3:30 both lost; 4:30 post-news entry potential winner.
  - t046: 1m BOS at 14:12 before FOMC press conference skipped; entry post-press conference 14:31 with 9 pip SL; 17 pip pre-conference SL also a reason to skip.
- **News creates the manipulation leg into HTF FVG** (t007 CPI, t008 PPI, t016 FOMC minutes, t026 PCE, t034 NFP, t040 CPI, t046 FOMC, t069 CPI); after news, wait for the BOS/FVG.
- **During high volatility, drop to 1m** if 5m has no PD arrays (t026).
- **News wicks can purge liquidity** (t026 London lunch highs, t034 London lunch highs, t040 Asian & London equal highs) and can produce double purges (t044).
- **FOMC timing**: decision 14:00, press conference ~14:30 (t046).
- **Calendar/data source**: MT5 built-in economic calendar is the forward-demo source; CSV snapshot for Strategy Tester (see RULES.md §6).

**Open:** which importance levels block entries (high only? medium?); currency exposure mapping per symbol; exact blackout before/after each event; whether to block entries only or also manage open trades; what to do if calendar feed is missing/stale; how to handle unscheduled news; event mapping for indices/metals/oil; whether FOMC press conference end is the unblock time.

### 2.9 Retries, daily limits and trade count

**Observed (strong):**
- **Retries after stop-out are normal**: t001 ("if we get stopped out, we would look for a reentry"), t004, t005, t011, t019 (two losses then third), t026, t027, t028 (two losses then third), t031, t033, t034, t036, t041, t043, t044, t045 (first/second stopped, third final), t049, t050, t051, t053, t054, t055, t060, t061 ("2 earlier losses" then "3rd and final entry"), t075, t079, t081 ("3rd and final entry").
- **Max 3 entries/day**: "3rd and final entry" (t061, t081); t045 "third ... final entry"; t019 "3rd entry"; t028 three entries; consistent with 1 initial + 2 retries.
- **Stop for the day after a win**: initial description; corpus threads generally review one winning sequence and stop; no counter-example of trading after a win found.
- **2 vs 3 trades depending on market conditions**: initial description; not mechanically defined in corpus. t061/t081 show 3 entries allowed after 2 losses; some days only 1–2 setups exist.
- **Same or different instrument**: corpus threads are single-instrument reviews; retries are on the same instrument/setup sequence. Cross-instrument retry not evidenced.

**Open:** deterministic rule for 2 vs 3 max trades; whether retries must be same instrument/direction/setup or any new qualifying setup; daily reset time (NY midnight vs broker midnight vs session start); max daily loss; whether a BE trade counts as win/loss/retry; correlation/basket cap across symbols; risk based on balance vs equity; lot rounding.

---

## 3. Grading scheme analysis

### 3.1 Observed labels and distribution

`A+ setup` (35), `A- setup` (26), `A plain setup` (16), `B+ setup` (4), `B+ plain setup` (1), no grade (1, t042). The grade is in the Discord thread title (assigned by the trader) and sometimes explained in a callout.

### 3.2 What the grades clearly encode

- **Grade measures setup quality / probability, not outcome or RR.** All setups target 1:3RR; A- setups can win cleanly (t012, t042), and A+ setups can require trailing (t013).
- **A+** = textbook alignment: clean HTF PD array, opposing HTF arrays invalidated, DOL intact (not already purged), valid/pronounced BOS, entry on BOS/close with acceptable SL, 1:3RR to DOL/next PD array, London/NY session, no news risk. Explicit A+ descriptions: t011 (DOL untouched, daily bearish invalidated, 4hr tap, 1hr bearish invalidated, 5m BOS), t012 ("clean 1:3RR", though title A- for first entry stopped), t013, t014, t016, t024, t025 ("clean A+ setup"), t048 ("otherwise it was a clean A+ setup" but Asian → A-), t056 ("1:3RR A+ setup" with 11.7 pip SL).
- **A- / downgrades from A+** — explicit reasons found:
  - DOL hit before entry (t003: "moves this from an A+ to an A- setup").
  - Earlier HTF-touch entry would have lost / first entry stopped out and retried (t004, t005, t012, t026, t027, t034, t036, t041, t049, t050, t051, t061, t075, t079).
  - Major liquidity purged before FVG formed (t030, t040, t042).
  - Asian session (t042, t048; t055).
  - Counter-HTF 4hr FVG not yet invalidated (t074).
  - Taking a trade while a higher-TF bullish daily FVG exists with no lower HTF FVGs (t070).
  - Retracement/SL widening issues and re-entries (t043, t053, t055).
- **B+** — explicit reasons:
  - Liquidity/DOL already taken before entry (t011: "more of a B+ setup than an A+ because liquidity DOL had already been taken"; also t020, t028, t045, t081).
  - Multiple stop-outs/retries (t028, t045, t081: 2 losses then 3rd entry wins; t019: 2 pre-news losses then 3rd post-news entry).
  - t011's B+ is an **alternative 2nd entry** in an A+ thread; the thread grade is A+ for the primary entry. So a single thread can contain multiple grades for different entries.
- **t042 no grade in title, A- in callout**: weekly high purge + Asian session.

### 3.3 What "plain" means — unresolved, evidence conflicts

Two hypotheses:

**Hypothesis P1 — "plain" = standard/neutral grade (not plus, not minus).**
- Fits the label pattern `A plain` as the unadorned A between A+ and A-, and `B+ plain` as a B+ that is not further modified (or a typo/one-off).
- Fits callout language: t071 "wasn't the perfect BOS ... for an A plain setup"; t072 "more of an A plain setup rather than an A+ setup"; t065 "this is not our typical entry so this would only qualify for an A- or A plain setup as opposed to an A+ setup"; t078 "easy A plain 1:3RR setup"; t038 "A plain setup" after waiting for retracement; t066 "2nd 1 min BOS ... best one ... for an A plain setup"; t069/t073 similar (wait for retracement for 1:3RR).
- Under P1, "plain" is a quality grade between A+ and A- (or simply "A, not A+/A-"), used when the setup is valid but has one imperfection that doesn't drop it to A-.

**Hypothesis P2 — "plain" = plain FVG (HTF FVG without OB confluence).**
- Fits 6 of 17 "plain" threads: t015 (`4hr fvg`), t019 (`2hr fvg`), t066 (`bearish 1hr fvg`), t069 (`4hr fvg`), t073 (`bearish 1hr fvg`), t078 (`bearish 4hr fvg`).
- **Contradicted by 4 plain threads with explicit `+ OB` zones**: t006 (`2hr fvg + OB` and `5 min fvg + OB`), t038 (`1hr fvg + OB`), t072 (`1hr fvg + OB`), t083 (`bearish 1hr fvg + OB`). Also t047/t052/t054/t060 use `+ OB` and are plain.
- Could be that "plain" refers to the **entry-TF** FVG being plain (no OB) rather than the HTF zone: t083 waits for a 5m FVG (no OB mentioned); t038 uses 1m OB only for SL; t072 has 1m BOS without mentioning 1m FVG; but t006 explicitly has `5 min fvg + OB`, so even that fails for t006.
- t019 is the only `B+ plain`; its HTF zone is a plain `2hr fvg` (no OB) — consistent with P2, but a single data point.

**Best current reading:** P1 is more consistent overall (the callout explanations tie "plain" to imperfections/retracement/imperfect BOS rather than to OB absence), with P2 likely being the trader's underlying vocabulary for "plain FVG" that sometimes leaks into the grade label. The t006 case remains unexplained (has `+ OB` zones, early week 7, actual trade tool is a 15m entry at equal daily lows BOS with SL above 2hr fvg+OB; possibly graded on the 15m entry or on the retracement-before-liquidity-take note).

### 3.4 Ordering (hypothesis)

`A+ > A plain > A- > B+ > B+ plain` (or `B+ plain` at the same tier as B+). Evidence:
- A+ downgraded to A- explicitly (t003, t004, t005, t030, t042, t048).
- A+ downgraded to A plain explicitly (t065, t071, t072).
- A+ → B+ explicitly (t011) when liquidity already taken.
- No explicit A- → B+ downgrade statement found, but B+ examples are lower-quality/retry-heavy.
- "plain" appears with both A and B+, suggesting it is a modifier of the base grade rather than a separate tier.

### 3.5 Title vs callout discrepancies

| Thread | Title | Callout / chart | Interpretation |
|---|---|---|---|
| t071 | `A+ setup` | "for an A plain setup" (imperfect BOS; 1:3RR before next PD array) | Callout is more precise; title likely stale. Use callout → A plain. |
| t042 | no grade | "making this an A- setup" (weekly high purge + Asian session) | Callout supplies grade → A-. |
| t083 | `USD/CHF` | All charts: `U.S. Dollar / Canadian Dollar` / `USDCAD`, price 1.39739 | Title instrument typo; instrument is USDCAD. |
| t011 | `A+ setup` | Primary entry A+; alternative 2nd entry "more of a B+ setup" | Thread grade applies to primary entry; multiple entries can have different grades. |
| t006 | `A plain setup` | Zones `2hr fvg + OB`, `5 min fvg + OB`; 15m trade tool at equal daily lows BOS | "plain" not explained; unresolved. |

---

## 4. Contradictions and data-quality issues

1. **Instrument mismatch** — t083 title `USD/CHF` vs charts `USDCAD`. Resolved in favour of charts.
2. **Grade mismatch** — t071 title A+ vs callout A plain; t042 no title grade vs callout A-.
3. **"plain" vs `+ OB`** — t006, t038, t072, t083 are "plain" yet show `fvg + OB` zones.
4. **Time notation** — `17:00PM`, `18:50AM`, `13:00PM`, `14:00PM`, `15PM`, `00:00AM`, `23:00PM`, `20:00PM`; "EST" used while charts show UTC−4 (EDT). Normalize all to NY time; confirm whether trader means ET.
5. **Session labels** — "London session at 2AM EST", "London lunch" at 5–6 AM EST, "NY session" at 8:30–10 AM EST, "late NY" 13–15 PM, "NY close" 15 PM. These are the trader's conventions, not exact market clock boundaries.
6. **Timeframe notation** — chart headers `5`, `1`, `15` = minutes; callouts say "5 min", "1 min", "15 min"; `1hr(3hr) fvg` in t047; 3h charts appear in t014, t047, t049, t073.
7. **Futures vs CFD** — t066 and t034 note divergences; t040 uses CHF futures for USDCHF; t066 "we prioritise futures". MT5 Pepperstone CFDs will not always match the trader's futures charts.
8. **"1:33RR" typo** (t012), **"1-3RR"** (t025), **"pre-mature exists"** (t012), **"IOFED"** spelling.
9. **OCR/typos in callouts** — many spelling errors; quotes in this document are corrected for readability but thread IDs are authoritative. Ambiguous critical items were visually verified.
10. **Early threads t001–t010** lack instrument in title; resolved from headers. t001 uses a "daily volume imbalance/GAP" as FVG (not a classic 3-candle FVG) — special case.
11. **No explicit algorithmic definitions** in the corpus for FVG, OB, BOS, purge, or "valid" criteria; these are the main gaps to close with the user.

---

## 5. Open questions for the user (prioritized)

> **Superseded by `rules/RULES.md` §12 and `rules/VARIABLES.md` (v0.3).** Kept below for history; use the v0.3 lists for current open items.

### Blocking for FX EA v1 (as of v0.2)
1. **FVG definition**: exact 3-candle rule — body-to-body or wick-to-wick? Is a gap required on close or any wick gap? Minimum size per timeframe?
2. **OB definition**: which candle (last opposite close? last opposite body? first candle of impulse?), and body vs wick boundaries. How is `fvg + OB` zone drawn when they only partially overlap?
3. **BOS/MSS definition**: swing high/low lookback; close beyond by body or wick; minimum candles before BOS ("valid BOS" / "3-candle pattern"); how to quantify "pronounced"/"perfect"/"unnatural".
4. **HTF set and lookback**: which timeframes count for opposing FVGs (1D/4H/3H/2H/1H only? 1W? 15m?); "recent price range" lookback; whether all HTFs must agree; how to handle a valid higher-TF FVG when lower TFs say opposite (t083).
5. **Invalidation**: exact rule = candle close beyond zone on that TF? Body close or any close? Does a wick through count? Does the close need to be beyond the full zone or just the FVG part?
6. **Entry trigger**: exact entry price — close of the candle that forms the entry-TF FVG? close of BOS candle? market at next open? limit at FVG? When is retracement required vs optional?
7. **SL**: body vs wick; which OB (immediate vs lowest); exact per-instrument max SL thresholds (FX: USDCHF ~9, USDCAD ~8, NZDUSD ~8, GBPUSD ~11.7, EURUSD ~9?); whether SL at lowest OB or immediate OB by default.
8. **Time window**: exact start/end in NY time for FX (evidence: earliest ~1:00 AM, latest FX ~9:52 AM; FOMC 14:31 exception; Asian blocked/downgraded). Is the window 1:00 AM–11:00 AM? No entries 00:00–01:00? What about 10:00–12:00?
9. **News policy**: which events block entries (high-impact only? all currencies or quote/base only?); blackout before/after; FOMC press conference; jobless claims; PMI; whether open trades are managed; missing calendar behaviour.
10. **Retries/daily limits**: max 3 entries/day? same instrument or any? does a BE count? daily reset time; 2 vs 3 deterministic rule; max daily loss.
11. **Grading**: confirm grade rubric and ordering; what "plain" means (P1 vs P2); whether grades affect EA behaviour (e.g., only A+/A plain traded? position size by grade? skip B+?) or are journal labels only.
12. **IOFED**: confirm meaning ("in-and-out FVG"?) and whether it is a required pattern for entry or just descriptive.

### Non-blocking / later profiles
13. **Indices**: entry TF M1 confirmed; "futures vs CFD" data source on Pepperstone; index SL thresholds (NAS100 30, SP500 5–8, etc.); M1 BOS "valid/invalid" criteria; equities open/session rules; US100/USOIL symbol names on Pepperstone-Demo.
14. **Metals/oil**: M5 confirmation confirmed? XAU/XAG/XPT SL thresholds; USOIL entry TF; contract specs.
15. **Risk sizing**: 0.5% confirmed; balance vs equity; lot rounding; correlation/basket cap.
16. **Execution**: max spread per symbol; slippage; filling mode; stop level; weekend/rollover handling; restart recovery.

---

## 6. Proposed mechanical defaults (to confirm/reject)

> **Superseded by `rules/VARIABLES.md` (v0.3).** Kept for history; the current parameter registry lives in `rules/VARIABLES.md`.

These are the defaults I would encode if the user wants to start coding before every detail is resolved. Each is marked with confidence.

| Area | Proposed default | Confidence |
|---|---|---|
| Clock | All rules/logs in `America/New_York`; broker UTC+2 winter → convert via UTC + US DST | High |
| Risk | 0.5% of account per trade; fixed 1:3RR | High |
| Max entries/day | 3 (1 initial + 2 retries); stop after TP; reset at NY midnight (confirm) | Medium |
| HTF set | 1D, 4H, 3H, 2H, 1H for bias/PD arrays; 15m/5m/1m for refinement | High |
| Bias | Longs only if no valid bearish HTF FVG+OB above/overhead; shorts mirror; invalidate on HTF candle close beyond zone | High |
| Entry TF | M5 for FX/metals; M1 for indices; M15 fallback if no M5 FVG and confirmation needed | High |
| Entry trigger | Entry-TF BOS + entry-TF FVG (+OB) formed; enter at close of FVG candle; retracement only if SL > cap or 1:3RR not achievable | High |
| SL | Beyond last OB (wick/body per instrument; default beyond OB wick, with "lowest OB" option if retracement deep); per-instrument pip/point cap | Medium |
| TP | 1:3RR at DOL/next PD array; if DOL closer than 3R, wait for retracement; if DOL farther, take 1:3RR at/near DOL | High |
| Management | No partials; BE at ≥2RR (confirm); trailing only when DOL <3R (confirm) | Low/Medium |
| Sessions | Trade window ~01:00–11:00 NY (confirm exact); Asian blocked or downgraded; late NY indices only | Low/Medium |
| News | Block new entries before/after high-impact events (blackout TBD, e.g., 30 min before/15 min after; FOMC 14:00–14:30); wait for post-news BOS | Medium |
| FVG | 3-candle imbalance, body-gap working definition (confirm wick rule) | Low |
| OB | Last opposite-colour candle before displacement; body or wick TBD | Low |
| BOS | Close beyond prior swing high/low; minimum N candles before BOS (e.g., 3); swing lookback TBD | Low |
| Logging | Append-only CSV with NY + UTC + server time; every candidate/rejection | High |

---

## 7. Thread index (grade rationale quick reference)

| Thread | Instrument | Grade | Key grading driver (evidence) |
|---|---|---|---|
| t003 | XAUUSD | A- | DOL hit before entry |
| t004 | GBPUSD | A- | earlier 1hr FVG entry would have lost; 2nd entry wins |
| t005 | XAUUSD | A- | earlier Asian entry would have lost; 2nd entry wins |
| t006 | EURGBP | A plain | unresolved (zones `fvg + OB`; 15m entry at equal daily lows BOS) |
| t007 | USDCHF | A plain | CPI manipulation; reclaimed 2hr fvg + OB; 1m BOS entry |
| t011 | NZDUSD | A+ (B+ alt.) | primary A+; alternative 2nd entry B+ because liquidity already taken |
| t012 | XAGUSD | A- | first entry stopped; 2nd entry 1:3RR; "A+ would have held 1hr fvg + OB" |
| t015 | XAGUSD | A plain | 4hr plain fvg; AMD; 5m BOS 8:40/entry 8:45; no SL/RR stated |
| t019 | EURUSD | B+ plain | 2hr plain fvg; pre-news entries lost; 3rd post-news wins |
| t020 | EURUSD | B+ | liquidity already taken (NY lows purged Asian); no HTF tap needed |
| t026 | EURUSD | A- | first entry stopped ahead of PCE; 2nd entry 1m post-news |
| t030 | ES | A- | weekly low purged before bearish 1hr FVG formed |
| t038 | US2000 | A plain | waited for retracement after 1m BOS to get 1:3RR |
| t042 | USDCHF | A- (callout) | weekly high purge + Asian session |
| t045 | NZDUSD | B+ | multiple stop-outs; 3rd final entry wins |
| t046 | EURUSD | A plain | FOMC; 17 pip pre-conference skipped; 9 pip post-conference entry |
| t047 | XAUUSD | A plain | 4hr fvg + OB multiple taps; SL at lowest OB; waited retracement |
| t048 | XPTUSD | A- | Asian session (would be A+ otherwise) |
| t052 | EURUSD | A plain | entry after opposing 1hr fvg + OB invalidated; weekly low purged later |
| t054 | USDCAD | A plain | 1hr plain fvg; first entry after daily high purge lost; 2nd wins |
| t060 | USDCAD | A plain | reclaimed 1hr fvg + OB; 10 pip SL too wide → 8 pip retracement |
| t061 | US2000 | A- | two losses then 3rd final entry; news block at 8:30 |
| t065 | NQ | A plain | non-typical entry/SL at lowest 1m OB → "A- or A plain" |
| t066 | US2000 | A plain | 2nd 1m BOS chosen for exactly 1:3RR; 3rd had no 1:3RR |
| t069 | XAGUSD | A plain | 4hr plain fvg; waited retracement for 1:3RR |
| t071 | NZDUSD | A+ title / A plain callout | imperfect BOS; 1:3RR before next PD array |
| t072 | US30 | A plain | 1:3RR not at DOL; 15:15 NY close; indices only |
| t073 | US30 | A plain | bearish 1hr plain fvg; waited retracement for 1:3RR |
| t074 | NQ | A- | bearish 4hr fvg + OB not yet invalidated (all other HTFs invalidated; 3 taps) |
| t075 | NQ | A- | first entry loss; 2nd entry wins |
| t078 | USDJPY | A plain | bearish 4hr plain fvg; waited retracement for 1:3RR |
| t079 | US500 | A- | first entry loss; 2nd entry; BE at 2.68RR |
| t080 | XPTUSD | A- | multi-tap 1hr fvg + OB; 5m BOS entry; likely retry/context |
| t081 | XAGUSD | B+ | two losses; 3rd final entry; 15m chart cleaner |
| t083 | USDCAD | A plain | title says USD/CHF; 5m BOS without 5m FVG until 3:05 close; lower-TF bearish despite 4hr bullish FVG |
