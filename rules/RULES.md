# FVG Engine — Master Rulebook

Version: `v0.3.8` (2026-12-26)
Status: **FX normative rulebook**, built from the trader's authoritative clarifications (2026-12-25). Supersedes `v0.2-evidence`. The 83-thread Discord corpus is now supporting evidence and calibration data, not the source of rules.

Companion documents:
- `rules/VARIABLES.md` — every tunable parameter, default, sweep range and the hypothesis it tests.
- `rules/EVIDENCE.md` — corpus evidence map with a **v0.2 → v0.3 reconciliation** table (what was superseded and why).

Rule labels used throughout:

- **RULE** — normative, implement exactly.
- **P** — parameterized; value lives in `rules/VARIABLES.md`.
- **OPEN** — not yet determined; needs a user decision or backtest calibration.

---

## Conventions

- **Clock:** all rules, sessions, news times and logs use **New York local time** (`America/New_York`). The trader writes "EST" year-round for this clock: UTC−4 during US daylight saving (Mar–Nov, EDT) and UTC−5 otherwise (Nov–Mar, EST). DST follows US rules (2nd Sunday in March 02:00 → 1st Sunday in November 02:00 local). Never hardcode an offset; convert broker server time → UTC → NY (`zoneinfo` offline; US DST function in the EA). Logs carry NY, UTC and broker server timestamps.
- **Bars:** every pattern is evaluated on closed bars and confirmed at the close of the bar that completes it.
- **Signal / entry time:** the close timestamp of the signal candle (the candle whose close satisfies the entry trigger). Session windows apply to this timestamp.
- **`R`:** initial risk per trade = `|entry − initial SL|`.
- **Direction:** long = bullish, short = bearish. Mirrors are always implied.
- **Entry TF** = lower timeframe used for the entry trigger (M5 / M15 / M1 post-news).
- **HTF** = H4, H3, H2, H1 only (see §4).
- **Opposing FVG** = an FVG in the opposite direction to the intended trade on the HTF bias set.
- **Numeric price:** use mid price for rule evaluation and logging; ask for long fills, bid for short fills.
- Where this document conflicts with `EVIDENCE.md` (screenshot-derived), **this document wins**.

---

## Glossary

| Term | Meaning |
|---|---|
| **FVG** | Fair Value Gap. Three-candle imbalance (§3.1). |
| **MSS / BOS** | Market Structure Shift / Break of Structure — synonyms in this model (§3.5). |
| **OB** | Order Block. Used **only** to place the stop loss (§3.6). |
| **HTF / LTF** | Higher timeframe / lower timeframe. |
| **SL** | Stop loss. |
| **TP** | Take profit. |
| **DOL** | Draw on liquidity — weekly / monthly highs and lows only (v0.3.5; opposing HTF FVG DOL was v0.3.4 and reverted; §3.8, §5). |
| **TF** | Timeframe. |
| **Reclaimed FVG** | An FVG traded into multiple times (wicked through or not) that has never been invalidated (§3.3). |
| **Purge** | Price went below a low or above a high. Reversal vs continuation is a separate question (§3.7). |
| **Signal candle** | The candle whose close satisfies the entry trigger (§6.3). |
| **Planned SL** | SL distance derived from the asset's 3–5 day average daily range (§7.2). |

**Explicitly NOT part of the model** (do not implement): grading as a trading input, IOFED, `FVG + OB` confluence zones, reversal / turtle-soup setups, Asian-session trading, daily / equal / session highs & lows as DOL, trading during a high-impact news release.

---

## 1. Scope and accounts

- **Current focus: FX profile.** Instruments: EURUSD, GBPUSD, USDCAD, USDJPY, USDCHF, NZDUSD, AUDUSD.
- **Broker:** Pepperstone-Demo, USD 50,000, leverage 1:400, hedging; server clock UTC+2 in winter (probe 2026-12-25). Symbol names are plain (no suffix); 5 digits (USDJPY 3).
- **Indices, metals, oil:** deferred. Same core definitions; each asset class gets its own profile/config (entry TF for indices is M1 in the eventual profile). See §12.
- **Grading** (`A+`, `A-`, `A plain`, `B+`, `B+ plain`) is assigned by the trader after the fact. It does **not** feed any EA decision, filter, or sizing rule and is excluded from this rulebook.
- **Signal filter is FVG only.** Order blocks are used only to compute SL.

---

## 2. Data model

### 2.1 Timeframes used

| Purpose | Timeframes |
|---|---|
| HTF bias + HTF FVG setup | **H4, H3, H2, H1** (weekly and daily are removed from HTF) |
| Entry trigger | **M5** (primary), **M15** (fallback), **M1** (post-news only) |
| DOL levels | weekly highs/lows, monthly highs/lows (D1 bars in NY calendar) only (v0.3.5) |

### 2.2 Data hygiene

- **Closed bars only.** A candle that is still forming cannot confirm an FVG, an invalidation, or an MSS. (Exception: while an HTF candle is still open and price is beyond a valid HTF FVG, the FVG is not yet invalidated and an LTF trigger may fire — `htf_wickthrough_policy`, §3.2.)
- **Session gaps:** a real market break / weekend or holiday opening gap is **not** an FVG; 3-candle patterns where consecutive bars have a time gap greater than the bar period are excluded (`fvg_exclude_session_gap = true`). The broker's daily rollover bar (`00:00 server` ≈ `17:00 NY`) is a normal contiguous bar and is **not** treated as a session gap (v0.3.8 fix).
- **Daily boundaries:** Pepperstone daily bars roll around 17:00 NY; screenshots were made on another platform (17:00 vs 18:00 and different H2/H3/H4 bar alignment). Expect formation-time differences; log both NY and server bar opens and reconcile later (OPEN, deferred).
- **H2 / H3:** MQL5 exposes H2/H3 timeframes, but broker history/bar alignment must be verified on Pepperstone-Demo before relying on them; otherwise synthesize from M1 with the same server alignment.
- **Week/month aggregation (NY):** week starts Monday 00:00 NY; month starts on the 1st 00:00 NY. DOL highs/lows are computed from the D1-bucketed / tick history over those windows.

---

## 3. Definitions (normative)

### 3.1 FVG — DEF-FVG (RULE)

For three consecutive closed candles on timeframe `T`, indexed `c1, c2, c3` (`c3` = forming third candle):

- **Bullish FVG:** `low(c3) > high(c1)`.
  - Zone: `zone_bottom = high(c1)`, `zone_top = low(c3)`.
- **Bearish FVG:** `high(c3) < low(c1)`.
  - Zone: `zone_bottom = high(c3)`, `zone_top = low(c1)`.
- **Confirmed at the close of `c3`.**
- Rationale: three candles moving higher with `close(c3) > high(c1)` implies the middle candle left an unvisited region; the unvisited region exists exactly when `low(c3) > high(c1)`. (If `low(c3)` does not clear `high(c1)`, there is no gap, so no FVG.)
- **Gaps are excluded.** A session/weekend/holiday opening gap is never treated as an FVG. 3-candle windows with a bar-time discontinuity greater than the timeframe period are rejected (`fvg_exclude_session_gap = true`); a normal server-day rollover bar (00:00 server / ~17:00 NY) is contiguous and valid (v0.3.8).
- **Precision parameters (P — defaults adopted):**
  - `fvg_require_same_colour` (default `false`): whether all three candles must close in the trend colour (`close > open` for bullish).
  - `fvg_zone_bounds` (default `wick`): `wick` = `high(c1) → low(c3)` as above; alternative `body` uses candle bodies.
  - `fvg_min_gap_ticks` (default `0`): minimum zone height filter.
  - No additional candle-direction condition beyond `low(c3) > high(c1)` by default (research option only).

### 3.2 FVG invalidation — DEF-INV (RULE)

Evaluated on the **same timeframe that formed the FVG**, on closed candles:

- **Bullish FVG invalidated** when any later candle closes **below `zone_bottom`**: `close < zone_bottom`.
  - A wick below `zone_bottom` that closes at or above `zone_bottom` does **not** invalidate.
- **Bearish FVG invalidated** when any later candle closes **above `zone_top`**: `close > zone_top`.
- Invalidation is permanent; an invalidated FVG does not reactivate.
- A valid FVG may be traded into arbitrarily many times as long as no candle closes beyond it.
- **Intrabar wick-through while the HTF candle is still forming (P):** validity is judged on **closed HTF bars only** (default). While the current HTF candle is still open and price is below a bullish FVG's `zone_bottom` intrabar, the FVG remains valid and an LTF trigger **may fire**. This is a research variable, not a settled rule — `htf_wickthrough_policy`:
  - `closed_bars_only` (default): no wait; LTF trigger can fire while the HTF candle is still open and price is beyond the FVG low;
  - `wait_htf_close`: require the forming HTF candle to close without invalidating before allowing the LTF trigger;
  - `wait_return_inside`: require price to trade back inside the zone after a wick-through.
  Backtest these three variants.

### 3.3 Reclaimed FVG — DEF-RECLAIM (RULE)

- A still-valid FVG that has been traded into at least twice (any mix of wick-through or body entry, each time followed by a close back inside/above the zone for bullish, inside/below for bearish) without an invalidating close.
- **State label / feature only.** It does not block or qualify an entry by itself. A reclaimed FVG remains tradable until invalidated.

### 3.4 Swing high / swing low — DEF-SWING (RULE)

- **Pivot high** at bar `p`: `high(p) > high(p−1)` **and** `high(p) > high(p+1)`. Confirmed at the close of `p+1`.
- **Pivot low** at bar `p`: `low(p) < low(p−1)` **and** `low(p) < low(p+1)`. Confirmed at the close of `p+1`.
- One bar to each side (3-candle fractal); no lookback parameter.
- **No expiry** for now (`mss_swing_expiry_bars = 0`).

### 3.5 MSS / BOS — DEF-MSS (RULE)

`MSS` and `BOS` are the same event. For bullish:

1. Have an active (not yet broken) pivot high at `p` with level `high(p)`.
2. A **later** candle `b` closes above that level: `close(b) > high(p)`.
3. The first bar that does this is the **bullish MSS bar**, confirmed at its close. Only a close counts — a wick above `high(p)` is not an MSS.
4. Once broken, the pivot high is consumed. If several active pivot highs are below `close(b)`, all of them are consumed and one MSS event is recorded.

Bearish mirror: an active pivot low `low(p)` is broken by a close below it (`close(b) < low(p)`).

- Note: `b` is necessarily `≥ p+2`, because `close(b) > high(p)` implies `high(b) > high(p)`, which rules out `b = p+1` (since `p` being a pivot high requires `high(p) > high(p+1)`).
- **Swing expiry:** none for now.
- **Long-wick exception:** deferred (`mss_ignore_long_wick = false`).
- An MSS is valid without any requirement of "pronunciation" at this stage; the entry-FVG requirement is the quality filter. Quantifying "valid / unnatural BOS" remains a research item.

### 3.6 Order block — DEF-OB (RULE)

Order blocks serve **only** as the stop-loss anchor; no entry requires an OB.

- **Bullish OB** = a down candle: `close < open`.
- **Bearish OB** = an up candle: `close > open`.
- **Long SL:** among bullish-OB candles in the SL window (see §7.2), choose the **lowest OB** (default rank by body low = `close` for a down candle) and place the SL **below its body** (`body_low − buffer`).
- **Short SL:** among bearish-OB candles in the window, choose the **highest OB** and place the SL **above its body** (`body_high + buffer`; body high = `close` for an up candle).
- **SL window start (P — default adopted):** bars from the first touch of the HTF FVG through the MSS bar. Alternative (sweep): from the entry-TF swing low anchoring the MSS leg.
- **Rank metric (P):** body extreme (default) vs candle extreme (wick).

### 3.7 Purge — DEF-PURGE (RULE)

- **Purge** = price traded below a reference low or above a reference high. No reversal implication.
- Whether price then reversed or continued is a separate classification (§5.3). A minimum penetration filter is parameterized (`purge_min_ticks`, default 0).

### 3.8 DOL — DEF-DOL (RULE)

- **DOL levels (v0.3.5):** weekly highs/lows and monthly highs/lows **only**. The v0.3.4 opposing-HTF-FVG DOL extension was tested on 2025 H1 and reverted (FVG-DOL trades: 142 trades, 15.9% win, −$12,766 vs weekly/monthly DOL 95 trades, 19.5% win, −$6,216). Daily highs/lows remain excluded for now; they can be added later with more context, more data and backtesting (treat as a future extension variable, not a current rule). The EA keeps `InpHtfFvgAsDol` (default `false`) as a research toggle only.
- **Candidate set (default adopted):** current-week high/low, previous-week high/low, current-month high/low, previous-month high/low. For a long, the lowest untaken candidate **above** current price is the DOL; for a short, the highest untaken candidate **below** current price is the DOL.
- A valid opposing HTF FVG that is **close but not yet touched** does not block bias (§4.1); it is not a DOL in the default rule.
- **DOL reached (default adopted):** price trades at or beyond the level (touch). Close-beyond is an alternative (`dol_hit_mode = touch | close`).
- DOL has three uses:
  1. **Room check:** the DOL must be at least `3R` away from the entry (precondition, §5.2).
  2. **Setup invalidation:** if price reaches the DOL before an entry is taken, the HTF setup is void (§4.3).
  3. **Post-DOL continuation:** entries may be allowed after a DOL purge if conditions in §4.4 are met.

### 3.9 HTF / LTF

- **HTF set for this rulebook:** `{H4, H3, H2, H1}`. No weekly/daily, no 15m/5m in the HTF bias check.
- **LTF:** entry timeframes per §6.1.

---

## 4. HTF context, bias and setup

### 4.1 Bias — HTF-1 (RULE, lookback P/OPEN)

- **Long bias** requires: no valid opposing (bearish) FVG **blocking under the active opposing-FVG scope** on any of H4, H3, H2, H1 within the opposing-lookback window.
- **Short bias** requires: no valid opposing (bullish) FVG **blocking under the active scope** on any of H4, H3, H2, H1 within the window.
- **Validity** per DEF-INV: the opposing FVG must still be valid on its own timeframe (no same-TF close beyond the zone). An invalidated opposing FVG does not block.
- **`within_atr` scope (v0.3.6 default, `K = 1.0`):** a valid opposing FVG blocks when its zone is within `K × ATR(TF)` of current price (ATR = 14-bar average high-low of the opposing TF, as computed in `Engine.mqh`). At `K=1`, nearby opposing zones within roughly one TF bar-range block; distant zones do not. This replaced `at_price` as default after the 2025-01-20 AUDUSD sandwich trade and scope A/B on 2025 H1:
  - `within_atr K=1`: PF 0.79 / −$6,359 / DD 17.4% (best)
  - `at_price` (v0.3.5 default): PF 0.71 / −$8,594 / DD 19.8%
  - `on_path_to_dol`: PF 0.67 / −$8,319 / DD 21.2%
  - `within_atr K=2/3/5`: PF 0.65 / 0.59 / 0.54
  - `all_valid`: tested as baseline; see sweep logs
  - An opposing FVG must be valid and within its own timeframe's lookback window; each opposing FVG is judged against that TF's window (e.g. H4 opposing FVG against 300 H4 bars, H1 against 300 H1 bars).
  - A reclaimed opposing FVG that is still valid and within the scope distance still blocks.
  - An opposing FVG outside the scope distance does **not** block; under the v0.3.5+ default it is not a DOL candidate either and is ignored for bias/room.
- **Lookback:** `htf_lookback_bars` per HTF, working default **300 bars**, to be calibrated. Scope alternatives remain research/sweep variables (`InpHtfScope` / `InpHtfWithinAtrK`):
  - `within_atr` (**default**, `K=1.0`): valid opposing FVG within `K × ATR(TF)` of current price.
  - `at_price` (v0.3.3–v0.3.5 default; research): valid opposing FVG overlapping the latest closed M5 bar range.
  - `on_path_to_dol`: only opposing FVGs between current price and the intended monthly/weekly DOL.
  - `all_valid`: any valid opposing FVG formed within N bars (broad baseline).
  - optionally `untapped_only` vs including reclaimed zones.
- Bias is evaluated at signal time on closed HTF bars; the blocking-opposing detail (TF, zone, age, distance) is recorded in the candidate log (`opposing_count`, `opposing_detail`).

### 4.2 Setup activation — HTF-2 (RULE)

With bias valid in the trade direction:

1. **Find a valid direction-aligned HTF FVG** on any of H4 / H3 / H2 / H1 (formed within lookback, not invalidated; a reclaimed FVG still qualifies).
2. **Arm the setup when price trades into that HTF FVG** (for a bullish FVG: `low ≤ zone_top`).
   - Each re-touch of a still-valid HTF FVG can arm the setup again.
   - **Asian touch rule (v0.3.5):** an HTF FVG touch episode that **starts during the Asian session (17:00–00:59 NY)** does not arm a setup. If price traded into the HTF FVG during Asia, it must leave and **re-trade/reclaim it as a fresh touch episode at or after 01:00 NY** before an entry may be considered. A touch episode still running from Asia into 01:00 without a fresh re-touch does not qualify. This aligns setup activation with SESS-1 (Asian session never traded; setups there ignored). The EA toggle is `InpRequireRetapAfterAsian` (default `true`).
   - **Post-DOL-purge rule (v0.3.7):** if a DOL low/high has just been purged, only HTF FVGs formed **after** that purge may arm/setup in the purge direction; pre-purge FVGs (including one formed on the purge leg) are skipped/invalidated (`POST_DOL_PURGE_STALE_FVG`). See §4.4.
3. **Setup precedence:** if several valid aligned HTF FVGs are eligible, the **most recently tapped** one wins (exact tie: higher timeframe first, H4 → H1). The newest tap becomes the active setup; once a setup is active it stays active until invalidated (§4.3) or DOL is reached. A newer HTF FVG does not replace an active setup while the active setup remains valid.
4. While armed, watch the entry timeframes for the LTF trigger (§6). An entry may occur only while the HTF setup is still valid (§4.3).

**State pipeline:**

```
1 IDLE          no valid bias/setup
2 BIAS_OK       no opposing HTF FVG at current price (H4–H1, lookback)
3 HTF_ZONE      valid aligned HTF FVG exists (formed in lookback)
4 ARMED         price has traded into the HTF FVG
5 LTF_WAIT      monitoring entry TF for MSS + qualifying FVG
6 TRIGGER       MSS + qualifying FVG both confirmed at a bar close
7 ENTER / WAIT_RETRACEMENT   (only the two cases in §6.5)
8 IN_TRADE      fixed SL, TP = 3R, BE at 2R
9 DONE          SL → re-entry check; TP win → stop day; limits → stop day
Kill events from any state: HTF FVG invalidated on its TF; DOL reached; session window ends;
daily limit hit; news blackout.
```

### 4.3 HTF setup invalidation — HTF-3 (RULE)

A setup is invalidated by either:

1. **The HTF FVG is invalidated** on its own timeframe (same-TF close beyond the zone, DEF-INV, judged on **closed** HTF bars), or
2. **Price reaches the DOL** before an entry is taken (setup-void condition, not just a downgrade).

While the current HTF candle is still open and price is beyond the zone, the FVG is **not yet** invalidated and the LTF trigger may fire; the behaviour is a research variable (`htf_wickthrough_policy`, §3.2).

Daily/risk limits and session/news windows can also stop the day for the setup. A new qualifying HTF FVG can start a new setup afterwards.

### 4.4 Post-DOL-purge continuation — HTF-4 (RULE, v0.3.7)

- **Rule (trader clarification 2026-12-26):** when price **purges/reaches a DOL** (takes out a DOL low/high), an HTF FVG that formed **at or before the purge** is stale and must **not** arm a setup or be used for a continuation entry from that zone. For example, after a bearish 1H FVG forms while price purges the weekly/previous-week low, do not short from that FVG; wait for **another HTF FVG (H1/H2/H3/H4) to form on the leg lower** after the purge, confirming price did not reverse and expand, then trade into that new FVG normally. Long mirror: wait for a new HTF FVG formed on the leg higher after a high DOL purge.
- **Mechanics implemented (EA):**
  - Purge times are tracked per symbol/direction: (a) crossing a fixed previous-week/previous-month high/low DOL level (`PW_H/L`, `PM_H/L`), and (b) `DOL_REACHED` invalidation of an active setup (any DOL level).
  - A setup arm or active setup is rejected if its HTF FVG `formTime <= last purge time` for its direction; reason `POST_DOL_PURGE_STALE_FVG`. Only FVGs formed **after** the purge are eligible; normal HTF-lookback, tap, retap, bias, DOL-room and LTF trigger rules then apply.
  - Toggle: `InpPostDolPurgeRule` (default `true`).
- The earlier "quantify did-not-consolidate/stay-directional" feature list remains a future refinement; the v0.3.7 rule uses the new-HTFFVG-after-purge confirmation as the deterministic continuation test.

### 4.5 Superseded v0.2 assumptions

- **No-HTF-tap exception** (v0.2 HTF-7, t020: enter without an HTF FVG tap when liquidity was already taken and opposing HTFs invalidated) is **not restated** in the authoritative model. Treated as **superseded** unless reconfirmed.
- **One-sided condition** (v0.2 HTF-6, t015: no opposing FVG formed during the drop) is subsumed by the opposing-FVG check; not a separate rule.
- **Counter-HTF tolerance** (v0.2 HTF-8, t074) and **lower-TF overrides higher-TF** (v0.2 HTF-9, t083) are screenshot-era hypotheses and not normative.

---

## 5. DOL and liquidity

- **DOL-1 (RULE).** DOL candidates are weekly highs/lows and monthly highs/lows only (see DEF-DOL for the candidate set; opposing HTF FVG DOL reverted in v0.3.5). Daily, equal, and session highs/lows are **not** DOL for now (daily may be revisited later with more context/data/backtesting).
- **DOL-2 (RULE).** A trade may be taken only if `(DOL_distance from entry) ≥ 3R`. If the DOL is closer than 3R at the trigger, wait for retracement (§6.5 case 1).
- **DOL-3 (RULE).** If price reaches the DOL before an entry is taken, the HTF setup is invalid (§4.3). The DOL need not be the TP (TP is fixed 3R, §7.3).
- **DOL-4 (RULE).** Post-DOL-purge continuation setups are allowed per §4.4 once the continuation test is quantified.
- **DOL-5 (RULE).** Liquidity already taken before entry is no longer just a "downgrade" (v0.2 grading); it matters only through DOL-3 (setup invalid), DOL-2 (room), and §4.4 (post-purge continuation).
- **Post-purge classification (OPEN).** Deterministic distinction between "purged DOL and reversed" vs "purged DOL and continued" (§4.4).
- **Session highs/lows** (e.g. the high formed inside an HTF FVG during the pre-window move) are **not** DOL levels now; they may be used only in the open retracement-vs-sweep research branch (§6.6).

---

## 6. Entry model (FX)

### 6.1 Entry timeframe selection — ENT-1 (RULE, escalation P/OPEN)

Allowed entry variants, in this order:

| Variant | MSS TF | FVG TF | When |
|---|---|---|---|
| V1 | M5 | M5 | Default |
| V2 | M5 | M15 | Valid M5 MSS but no qualifying M5 FVG; a qualifying M15 FVG exists |
| V3 | M15 | M15 | M5 is noisy (escalation condition parameterized) |
| V4 | M1 | M1 | Post-news entries only (§9) |

- **V1–V3 are FX entries.** V4 applies only in the post-news window.
- **FVG timing:** the entry FVG may form **before or after** the MSS. The entry occurs only after **both** exist:
  `trigger_time = max(MSS confirmation close, FVG confirmation close)`.
- **"Noisy M5" quantifier (OPEN):** candidate metrics in `VARIABLES.md` — e.g. efficiency ratio (net move / path length) over N bars, whipsaw count, ATR compression, overlap ratio. Default proposal: Kaufman efficiency ratio below threshold on M5 → allow V3. This is a calibration item.
- **Post-news M1 → M5 revert (OPEN):** switch back when volatility normalizes (e.g. ATR(1m)/ATR(5m) falls below threshold, or after X minutes). Parameterized.
- **Entry FVG qualification window (P — default adopted):** a qualifying entry-TF FVG is part of the current setup — formed **after the HTF FVG first touch**, still valid at the trigger. Alternative: any valid direction-aligned FVG on the entry TF regardless of age. `entry_fvg_window = since_htf_tap | last_N_bars` (P).

### 6.2 MSS qualification — ENT-2 (RULE)

- The MSS must be a valid bullish/bearish MSS per DEF-MSS on the chosen entry TF, formed **after** the HTF FVG was touched.
- `swing high has no expiry`; the setup can reuse an old MSS for re-entry (§6.7).

### 6.3 Trigger and entry price — ENT-3 (RULE)

- **Signal candle** = the first closed candle at which (valid MSS) **and** (qualifying entry FVG) are both true.
- **Entry** = market order immediately after the signal candle closes. Rule-level reference price = close of the signal candle (`entry_price_ref = signal_bar_close`); actual fill uses ask (long) / bid (short) plus slippage.
- **Entry allowed only if** all of the following hold at the signal close:
  1. HTF bias valid (§4.1), HTF setup armed and not invalidated (§4.2–4.3).
  2. Entry-TF trigger valid (§6.1–6.2).
  3. SL from the lowest OB (§7.2) and DOL room (§DOL-2) conditions pass — otherwise enter `WAIT_RETRACEMENT` (§6.5).
  4. Entry timestamp inside a trading window (§8).
  5. Daily limits not reached (§7.5); news rules allow entry (§9).
- **Pre-window signals:** a trigger that fires outside a trading window is not entered immediately; the setup stays on watch into the window open (§6.6).

### 6.4 SL / TP computation — see §7.

### 6.5 Retracement waits — exactly two cases — ENT-4 (RULE)

We only wait for retracement in these two situations:

1. **DOL room shortage:** at the trigger, the DOL would be reached in less than 3R:
   `(DOL − entry) / (entry − SL) < 3` (long).
   Wait for a retracement deep enough that `(DOL − p) / (p − SL) ≥ 3`.
   Limit price (long): `p ≤ (DOL + 3·SL) / 4`. Short mirror: `p ≥ (DOL + 3·SL) / 4` with SL above entry.
2. **SL distance too wide:** the market has moved beyond the planned SL distance (plus tolerance) from the lowest-OB stop:
   `entry − SL > planned_sl + 1 pip` (long; `sl_tolerance_pips = 1`).
   Wait for retracement to `entry_price = SL + planned_sl` (long) / `SL − planned_sl` (short), or closer.
   Example: planned SL 8 pips; signal occurs 10 pips from SL → wait; 9 pips (within 1-pip tolerance) is allowed.

- If both conditions apply, use the **stricter** limit price (further from SL for a long: the lower price).
- **Retracement entry mechanics (P — default adopted):** pending limit order at the computed limit price; alternative = wait for a candle to close at/beyond the level before entry. Invalidation cancels: HTF FVG invalidated, DOL reached, window end, news blackout, daily limit. Optional timeout `retracement_expiry_bars` (default none). (v0.3.6 tested pending-bias cancellation and trigger-time DOL state refresh; both were rejected on 2025 H1 — see §12 row 17 — so the original mechanics remain.)
- No other retracement triggers exist in v0.3.

### 6.6 Pre-window setups and the sweep-vs-retracement branch — ENT-5 (P / OPEN)

A setup can complete while the market is outside the trading window (e.g. HTF FVG tapped at 00:00 NY, M5 MSS + FVG formed before 01:00). Rules:

- No entry before **01:00 NY**. At window open the setup is re-checked:
  - If still valid and the risk is within tolerance, it may be entered; if the risk is too wide, wait for retracement per §6.5 case 2.
- **OPEN research branch (the Asian-high example):** after a pre-window setup, price may instead retrace to the HTF FVG (making it a reclaimed FVG), sweep the high/low formed inside the HTF FVG (e.g. the 00:00 high), and only then reverse / continue with a fresh M5 MSS + FVG. Two competing behaviours to test:
  - `prewindow_handling = retracement_entry`: enter the existing setup on a retracement to acceptable risk.
  - `prewindow_handling = wait_for_sweep`: wait for the pre-window high/low to be taken (inside the HTF FVG) and a fresh M5 MSS + M5 FVG.
  Data/backtest should decide; parameterized.

### 6.7 Re-entries — ENT-6 (RULE)

After a stop-out, a re-entry is allowed when:

- **(a)** a **new** entry-TF MSS forms, or
- **(b)** the **old** entry-TF MSS is reused,
- **and** in both cases a **new qualifying FVG** on M5 or M15 forms after the stop-out.

Requirements: the HTF setup is still valid (§4.3), the trading window is open (§8), daily limits not hit (§7.5), news rules allow entry (§9).

- **SL on a reused-MSS re-entry (RULE):** the old SL was hit, so the lowest-OB rule is re-anchored. Recompute the SL window from the **stop-out bar** to the new FVG/trigger, and use the lowest OB formed before the new expansion (`reentry_sl_window = since_stopout`).
- **Fresh HTF FVG re-touch after a stop-out (default):** not required while the HTF setup remains valid (HTF FVG valid, DOL not reached).

### 6.8 Multi-asset selection — ENT-7 (RULE, metric OPEN)

- When multiple assets produce a valid simultaneous trigger, choose the one with the **largest "pronunciation" / movement** (shows the most volume/momentum).
- **Metric OPEN.** Candidates in `VARIABLES.md`: MSS displacement normalized by ADR/ATR, recent range z-score, tick-volume z-score at the MSS/FVG, FVG size, or a combination. All can be logged and tested; the tie window = same bar close (per timeframe).
- Default proposal: largest normalized MSS displacement (`(close_MSS − swing_low) / ADR` for longs; mirror for shorts).

### 6.9 Cross-pair sequencing — ENT-8 (RULE)

- **Chronological first-come-first-served:** all symbol triggers are queued with their trigger bar close and resolved in ascending time order. The earliest valid trigger within the trading window is executed first, even when another pair triggers later in the same session.
- **One account-wide slot:** while a position or pending limit order is active (`max_open_positions = 1`), later triggers are rejected (`ACCOUNT_BUSY`) and are not queued for stale later entry. Once the slot frees (including after a stop-out), a later pair may enter only when its own trigger occurs under the normal rules, subject to daily loss/win limits (§7.5).
- **Earlier pair re-entry:** if the earlier pair stops out and its setup remains valid, its re-entry (§6.7) is evaluated on the same trigger-time basis; it wins the slot if its trigger occurs before another pair's trigger.
- **Untouched HTF FVG does not reserve the slot:** a pair that formed an HTF FVG earlier but price never traded into it has no armed setup and no entry priority. A later pair whose HTF FVG is actually traded into and triggers may be entered first.
- **Same-bar ties:** triggers on the same bar close use ENT-7 largest-movement ranking, then deterministic symbol tie-break.

---

## 7. Risk, SL sizing, TP, breakeven, daily limits

### 7.1 Risk per trade — RISK-1 (RULE)

- Risk **0.5% of the account per trade** (`risk_per_trade_pct = 0.5`). Position size = risk amount / (SL distance × tick value), rounded down to lot step.
- **Risk basis (default adopted):** 0.5% of **equity at entry**; daily loss is measured against **day-start equity**.
- Risk per trade is configurable for backtesting (0.25 / 0.5 / 0.75 / 1.0).

### 7.2 Stop loss — SL-1..SL-4 (RULE)

- **Anchor:** lowest bullish OB (long) / highest bearish OB (short) that formed before the expansion that produced the MSS, per DEF-OB; SL placed **below/above the OB body**, plus `sl_buffer_pips` (default 0).
- **Window (default adopted):** from the HTF FVG first touch through the MSS/trigger window; alternative to sweep: from the swing low.
- **TF of the OB:** same as the entry trigger TF (M5 default; M15 for V3; M1 for V4).
- **Planned SL distance (P):** derived from the asset's **3–5 day average daily range**:
  `ADR = mean_{k=1..N}(high(D1_k) − low(D1_k))`, `N ∈ {3,4,5}` (default 5, excluding the incomplete current day);
  `planned_sl = sl_adr_multiplier × ADR`.
  - Anchor example: EURUSD ADR ≈ 50 pips → 8 pip SL (multiplier ≈ 0.16); if ADR rises to 80 pips, the SL widens proportionally. Calibrate the multiplier per pair (and test a global one).
  - For USDJPY a pip = 0.01; use pip-normalized units per instrument.
- **Tolerance:** entries up to 1 pip above the planned SL are allowed (e.g. 9 vs 8). Beyond that → retracement wait (§6.5 case 2).
- SL is set at order placement (server-side) and never widened.

### 7.3 Take profit — TP-1..TP-3 (RULE)

- **TP = fixed 1:3 RR** from entry (`tp_rr = 3.0`). No partials.
- DOL must be ≥3R away at entry (§DOL-2); TP need not coincide with the DOL — 3R is the "low-hanging fruit".
- Backtest variants to test: `tp_rr ∈ {2.5, 3.0, 4.0}` (the trader explicitly asked whether 2.5 / 3 / 4 performs better).
- No trailing by default (trailing was a screenshot-era exception; a parameter can enable it later).

### 7.4 Breakeven — BE-1 (RULE, evaluation P)

- When the trade reaches **2R** (`mfe ≥ 2R`) and TP (3R) has not been hit, move the SL to **breakeven** (entry price), so a retrace exits at BE.
- `be_trigger_r = 2.0`; `be_offset_pips = 0` (+ spread optional). Evaluation default: on tick (intrabar reach of 2R); alternative bar close.
- Applies to every trade (not optional).

### 7.5 Daily limits — RISK-2..RISK-5 (RULE)

All limits are account-wide across the FX profile, regardless of pair.

- **Win → stop for the day:** one trade hitting its 1:3RR TP ends trading for the day.
- **Loss limits:** stop for the day at whichever comes first:
  - **3 losing trades** (`max_losses_day = 3`; test 2 / 3 / 4), or
  - **cumulative realized loss ≥ 1.5%** of day-start equity (`max_daily_loss_pct = 1.5`).
- **Breakevens do NOT count** (neither as a win, a loss, nor toward the 1.5%).
- **Re-entries** are allowed while limits are not hit; losses can be on the same pair or spread across pairs.
- **Defaults adopted (parameterized):**
  - daily reset time — **00:00 NY** (`daily_reset_time_ny = 00:00`).
  - accounting for forced pre-news closes: any realized loss counts toward the 3 losses and 1.5% cap; a profit close below 3R does **not** trigger the "win stops day" rule (consistent with the news rule that allows post-news setups after a 1:2RR close).
  - concurrent positions: `max_open_positions = 1` account-wide (the simultaneous-signal rule suggests one pick at a time).
- A win that happens after some losses still stops the day; a loss does not stop the day unless a limit is hit.

---

## 8. Sessions and time window

### 8.1 Windows (New York local time)

| Window | NY time | Trade? |
|---|---|---|
| Asian session | 17:00 → 00:59 (FX; 18:00 → 00:59 for assets with 18:00 daily open) | **NEVER** |
| Pre-London | 01:00 → 02:00 | Yes |
| London | 02:00 → 05:00 | Yes |
| London lunch | 05:00 → 07:00 | Yes |
| New York | 07:00 → 11:00 | Yes |
| "Late London" (trader's label for the 11:00–13:00 block) | 11:00 → 13:00 | Yes |
| After 13:00 | 13:00 → 24:00 | **No**, except FOMC press-conference window |
| FOMC press conference exception | 14:31 → 15:00 | Yes (only if FOMC conditions met, §9) |

- **SESS-1 (RULE):** the Asian session is **never** traded and setups there are ignored; Asian runs **17:00–00:59 NY** for FX (18:00–00:59 for assets with 18:00 daily open). The first possible entry of the day is **01:00 NY**.
- **SESS-2 (RULE):** entries are permitted continuously **01:00–13:00 NY**; nothing after 13:00 except the FOMC window (earliest 14:31, stop looking at 15:00).
- **SESS-3 (RULE):** window applies to the **signal candle close timestamp** (and pending retracement orders are cancelled when the window ends, or at setup invalidation/news). Boundary convention: windows are half-open `[start, end)` (`session_end_inclusive = false`).
- **SESS-4 (RULE):** pre-window signals follow §6.6 (wait until 01:00; then enter or wait for retracement).
- **SESS-5 (OPEN):** Friday cutoff, holiday handling, rollover/spread widening at bar boundaries, DST boundary bars.
- DST is automatic via the NY clock: the windows shift in UTC with US daylight saving; no fixed UTC offsets.

### 8.2 Session labels

The trader's names map to the times above ("London session at 2AM" = 02:00 NY). Labels are cosmetic; the logged and enforced rule is the NY-time window.

---

## 9. News and economic calendar

### 9.1 High-impact event set — NEWS-1 (RULE, PPI trigger P/OPEN)

Only these are high-impact:

- **FOMC** — interest-rate decision **and** press conference.
- **NFP**.
- **CPI**.
- **PPI** — conditional ("depends on how fast price is moving"); see §9.4.

All other releases (jobless claims, flash PMI, PCE, GDP, etc.) are **not** blackout events by default (`other_news_block = false`); this supersedes screenshot-era caution.

**Never trade during the release.** No entry while the release window is active.

### 9.2 NFP and CPI — NEWS-2 (RULE)

(These releases normally occur in the NY session, e.g. 08:30 NY.)

1. **Before the release — entries allowed only in the 01:00–05:00 NY window (pre-London 01:00–02:00 + London 02:00–05:00).** No pre-news entries in London lunch (05:00–07:00) or the NY pre-news block. London lunch is too close to CPI/NFP and no meaningful movement is expected (`nfp_cpi_pre_news_entry_window = [01:00, 05:00)`).
2. **Open position:** exit at the 1:3RR TP if hit, otherwise **close at market 30 minutes before** the release (`news_pre_close_minutes = 30`).
   - If the 1:3RR TP hit before the release → close at TP and **stop for the day**; do not trade the news.
   - If closed at less than 1:3RR (e.g. 1:2RR) at T−30min → the day may continue; look for post-release setups.
3. **Never trade during the release.**
4. **Post-release entries:** **earliest 5 minutes after** (`news_post_delay_minutes = 5`), using **M1 MSS + M1 FVG** (§6.1 V4), until volatility normalizes back to M5/M15.

### 9.3 FOMC — NEWS-3 (RULE)

- Two releases: rate decision (~14:00 NY) and press conference (~14:30 NY).
- **Morning trading is allowed:** normal entries 01:00–13:00 NY are permitted on FOMC day.
- **Flat before 14:00:** any open position must be closed **before 14:00 NY** (`fomc_flat_before_ny = 14:00`).
- **Win rule:** if a trade already hit its 1:3RR TP earlier in the day, stop for the day and **do not trade FOMC**.
- **No entries on the rate decision or before the press conference** (13:00–14:31 is outside the normal window / inside the FOMC blackout).
- **After the press conference:** earliest **14:31** if all conditions are met. **Stop looking at 15:00** if no valid entry by then.

### 9.4 PPI — NEWS-4 (RULE, defaults adopted)

- PPI is a **conditional** high-impact event (depends on how fast price is moving).
- Default: **always apply the PPI rule** (enter before ≥1 hour, after, or hold through). Entries are allowed before or after, and positions may be held through. A **pre-PPI entry must be at least 1 hour before** the release (`ppi_pre_entry_block_minutes = 60`: no new entries in the 60 minutes before PPI). Post-release entries follow the post-news rules (M1).
- **Pre-PPI entry TF:** normal M5/M15 (the 1m post-news TF applies only after the release).
- **Speed condition:** the deterministic criterion for "how fast price is moving" remains a research variable (`ppi_mode = always_rule | speed_gated`; log the speed metric, e.g. post-release range/ATR spike, for later gating).

### 9.5 Calendar implementation — NEWS-5 (RULE)

- **Forward/demo:** MT5 built-in economic calendar (`CalendarValueHistory`, etc.).
- **Strategy Tester:** calendar APIs do not work in the tester → use an exported **CSV snapshot** adapter (same schema).
- Map events to symbols by currency exposure (base + quote legs for FX; later for indices/metals/oil). Convert release times to NY time.
- **OPEN:** missing/stale calendar fail policy (default: fail-closed — no new entries if a high-impact event cannot be verified), unscheduled news, mapping for other asset classes.

### 9.6 Post-news volatility/TF logic — NEWS-6 (P / OPEN)

- Post-news entries use **1m MSS + 1m FVG** because price moves fast; waiting for a 5m trigger can miss the move.
- As volatility slows, the 1m chart becomes noisy and the model returns to 5m. This switch must be quantified:
  - Candidate metrics: ATR(1m)/ATR(5m) ratio percentile, realized range z-score, time since release, FVG formation rate.
  - Also applies to the M5→M15 "noisy" escalation (§6.1).
- `post_news_entry_tf = M1`, `post_news_m1_revert_mode` etc. in `VARIABLES.md`.

### 9.7 USDJPY note

USDJPY can spike randomly with no news. Keep per-symbol logging of spread/tick volatility and allow per-symbol overrides (spread guard, max SL, disable) after data review. Not a hard rule yet.

---

## 10. Execution, costs and edge cases

- **EXEC-1 (OPEN):** spread guard per symbol (max spread / spread as fraction of SL or ATR); skip entry if exceeded.
- **EXEC-2 (OPEN):** order type/filling mode, max slippage/deviation, requote/retry.
- **EXEC-3 (RULE):** verify symbol specs at runtime (digits, point, tick value, lot min/step, stops level, freeze level) and log them.
- **EXEC-4 (OPEN):** weekend/rollover gaps, swap/commission impact on 1:3RR.
- **EXEC-5 (RULE):** SL and TP set server-side at order placement; EA restart/reconnect must rebuild state (open positions, daily counters, last MSS) from terminal history + an append-only state file.
- **EXEC-6 (OPEN):** logging failure behaviour (fail-open vs fail-closed).
- **EXEC-7 (RULE, default adopted):** max concurrent positions = `1` account-wide (`max_open_positions = 1`); one position per symbol.

---

## 11. Logging and audit

Append-only CSV files in `MQL5/Files`. Log **every candidate** (not only trades), including rejections. Minimum fields:

- **Timestamp trio:** NY time (canonical), UTC, broker server time; signal bar open/close times.
- **Context:** account/profile, symbol, config/rulebook version, current session window, daily counters (losses, realized P&L %, wins), open positions.
- **HTF:** each HTF FVG candidate (TF, direction, zone bottom/top, formation bar, age in bars, state fresh/touched/reclaimed/invalidated, touch count); opposing-FVG list/count at signal (TF, age, distance to price, valid?) — EA fields `opposing_count` and `opposing_detail`; HTF FVG tapped (bar/time).
- **DOL:** candidate levels (weekly/monthly high/low and untaken opposing HTF FVG near edges with source anchor), chosen DOL, distance from entry, DOL ≥3R pass/fail, DOL reach/purge events.
- **LTF:** entry TF chosen (V1–V4 + reason/noise score), pivot high/low (bar, level, confirmation time), MSS bar/time/close, qualifying FVG (TF, zone, formation time, age, valid), trigger bar close.
- **SL/RR:** lowest-OB details (TF, bar, body low/high, SL level, window start used), planned SL from ADR (ADR value, N, multiplier), actual SL distance in pips, tolerance check, DOL room check, retracement case and computed limit price.
- **News:** events considered, blackout state, pre-news close actions, post-news mode, calendar source/version, missing-data flags.
- **Multi-asset:** all simultaneous candidates and their movement scores, chosen symbol and score.
- **Decision:** accepted/rejected + reason code(s), entry price/fill, order ticket, lot, SL, TP, BE move event, exit reason/time/price, R multiple, MFE/MAE, spread at entry.
- **Reference:** optional thread/screenshot id for comparison.

---

## 12. Status and open items (v0.3.8)

### A. Rule decisions — resolved (trader answers + defaults adopted)

No blocking rule questions remain. The trader answered #2 (partly), #4, #6, #8, #9 explicitly; the other defaults were accepted on 2026-12-25.

| # | Item | Resolution (v0.3.8) |
|---|---|---|
| 1 | FVG precision | No colour filter; wick-based zone `high(c1)→low(c3)`; gaps excluded; no min size |
| 2 | DOL anchors | Current + previous week/month highs/lows, plus near edge of untaken valid opposing HTF FVGs (v0.3.4); touch = reached. Daily highs/lows deferred to a future extension with more context/data/backtesting |
| 3 | Entry FVG window | Qualifying FVG formed after the HTF FVG first touch, still valid |
| 4 | HTF wick-through while the HTF candle is still open | **Do not wait** for HTF close or price back inside: the LTF trigger may fire while the HTF candle is open and price is beyond the FVG low. **Variable** `htf_wickthrough_policy` = `closed_bars_only` (default) / `wait_htf_close` / `wait_return_inside`; data will decide |
| 5 | Retracement mechanics | Pending limit at the computed price; cancel on invalidations/window end; optional expiry variable |
| 6 | Re-entry SL (old MSS reused) | Recompute the lowest OB from the stop-out bar to the new trigger/expansion |
| 7 | Daily reset / risk basis | Reset 00:00 NY; risk 0.5% of equity at entry; loss cap vs day-start equity; forced pre-news losses count; profits below 3R do not stop the day |
| 8 | FOMC day | Morning entries 01:00–13:00 allowed; any open position closed **before 14:00 NY**; if a trade already hit its 1:3RR win → stop day and do not trade FOMC; otherwise trade only after the press conference 14:31–15:00 |
| 9 | NFP / CPI pre-news entries | **Only 01:00–05:00 NY** (pre-London 01:00–02:00 + London 02:00–05:00) pre-news; no London lunch (05:00–07:00), no NY pre-news entries. Exit at 1:3RR or T−30min; post-news from T+5min on M1. |
| 10 | Concurrent positions | `max_open_positions = 1` account-wide |
| 11 | Pre-window sweep branch | Research A/B branch: `prewindow_handling = retracement_entry` (default) vs `wait_for_sweep` |
| 12 | Opposing HTF FVG scope | **v0.3.6 default: `within_atr`, K=1.0** — valid opposing FVG blocks when within 1×ATR(TF) of current price. `at_price` (v0.3.3–v0.3.5) retained as research; `on_path_to_dol`, `within_atr`, `all_valid` sweepable. Scope A/B on 2025 H1: within_atr K=1 PF 0.79 / −$6,359 vs at_price 0.71 / −$8,594 (both pre-v0.3.6 fixes) |
| 13 | Multiple eligible HTF setups / newer HTF FVGs | Most recent HTF tap wins; active setup persists until invalidated/DOL; a later HTF FVG is usable once the prior setup is invalidated (v0.3.3 confirmation) |
| 14 | Opposing HTF FVG as DOL | **Reverted in v0.3.5.** v0.3.4 experiment made it a DOL candidate; 2025 H1 A/B showed FVG DOL trades 142 / 15.9% win / −$12,766 vs weekly-monthly DOL 95 / 19.5% / −$6,216. Weekly/monthly highs/lows only again; `InpHtfFvgAsDol` stays as a false-default research toggle |
| 15 | Cross-pair sequencing | Chronological trigger order across symbols: earlier trigger takes the single account slot first; a pair that formed an HTF FVG but was never traded into has no armed setup and does not reserve the slot; after the earlier trade closes, later pairs can enter on their own later triggers; same-bar ties use ENT-7 (v0.3.4) |
| 16 | Asian HTF FVG touch / retap | An HTF FVG touch episode starting 17:00–00:59 NY does not arm a setup; price must retrade/reclaim it as a fresh touch episode at/after 01:00 NY (v0.3.5). A/B on 2025 H1: both the DOL revert + retap rule improved final PF from 0.51 to 0.71 and net from −$18.8k to −$8.8k (still negative; wider sample pending) |
| 17 | Pending-order bias cancellation & trigger DOL refresh | **Tested and rejected (v0.3.6).** With within_atr K=1 on 2025 H1: clean scope PF 0.79 / −$6,359 / 177 opens; cancel-pending-on-bias PF 0.66 / −$11,559 / 195 opens; trigger DOL state refresh PF 0.69 / −$10,270 / 190 opens. Both attempted fixes were reverted; the 2025-01-20 AUDUSD sandwich trade is already blocked at signal by within_atr scope (`BIAS_OPPOSING_FVG`, H2 bull dist 3.1p vs H2 ATR ~18p) |
| 18 | Post-DOL-purge continuation | **Implemented v0.3.7.** After a DOL purge, pre-purge/purge-leg HTF FVGs cannot arm or remain active (`POST_DOL_PURGE_STALE_FVG`); only a fresh HTF FVG formed after the purge (on the leg lower for shorts / higher for longs) may set up. 2025 H1: 149 opens vs 177, net −$5,139 vs −$6,359, PF 0.79, DD 15.8% vs 17.4%; removes the 2025-01-13 AUDUSD H2 continuation shorts after the prior DOL low purge |
| 19 | Session-gap FVG filter | **Fixed v0.3.8.** Broker day-rollover bar (00:00 server ≈ 17:00 NY) was falsely treated as a session gap, discarding valid FVGs such as the AUDUSD 2025-01-30 H4 bearish FVG (09:00/13:00/17:00 candles, zone 0.62174–0.62242). Now only bar-time gaps > TF period (weekend/holiday/open) are excluded |

### B. Quantifications to settle by backtest / data (no user answer needed unless you disagree with the proposed metric)

- **HTF opposing-FVG lookback framework:** default 300 HTF bars (per TF) and scope `within_atr` K=1.0 (v0.3.6); test 100 / 200 / 300 / 500 and K / scope alternatives (`at_price`, `on_path_to_dol`, `all_valid`); label features per candidate.
- **ADR → planned SL:** `sl_adr_multiplier` per pair (seed 0.16 from EURUSD 8/50) and N = 3/4/5 days.
- **"Noisy M5" → M15 escalation:** efficiency ratio / whipsaw-count thresholds; post-news M1→M5 revert threshold/time.
- **Post-DOL-purge continuation refinement:** simple v0.3.7 rule implemented (fresh HTF FVG formed after purge required); optional strength classifier (closes beyond, displacement/ADR, time beyond, counter-MSS absence) remains a future refinement (§4.4).
- **"Largest pronunciation/movement" multi-asset score:** displacement/ADR vs tick-volume z-score vs recent-range z-score.
- **PPI "how fast" trigger:** always-on PPI rule vs speed-gated.
- **Risk/exit sweeps:** risk 0.25/0.5/0.75%; TP 2.5/3/4; max losses 2/3/4; daily loss cap 1.0/1.5/2.0%; BE 2R vs 1.5/2.5R or off; SL buffer; FVG min gap.
- **Retracement expiry** and **pre-window handling** (A/B branch).

### C. Deferred / later profiles

- Indices, metals, oil profiles (including M1 index entries, symbol names US100/USOIL on Pepperstone, SL metrics).
- **Daily highs/lows as DOL** — rejected for now; revisit later with more context, more data and backtesting (same for equal / session highs/lows as DOL).
- Futures vs CFD data divergence (corpus used futures; MT5 has CFDs).
- Broker daily boundaries (17:00 vs 18:00 NY) and H2/H3/H4 bar alignment vs screenshots.
- Session edge cases: Friday cutoff, holidays, rollover.
- Calendar fail mode and coverage.
- Spread/slippage/execution guards, restart recovery.

---

## 13. Change log

- **v0.3.8 (2026-12-26):** session-gap filter corrected — removed the `IsServerDayStartBar` exclusion; only actual bar-time discontinuities (> TF period) exclude FVG patterns. Valid FVGs whose c2/c3 starts at server 00:00 / NY 17:00 are now included (e.g. AUDUSD 2025-01-30 H4 bearish FVG).
- **v0.3.7 (2026-12-26):** post-DOL-purge continuation rule added — after a DOL purge, HTF FVGs formed at/before the purge are stale (`POST_DOL_PURGE_STALE_FVG`); require a fresh HTF FVG formed after the purge on the continuation leg (lower for shorts, higher for longs). 2025 H1: opens 177→149, net −$6,359→−$5,139, PF 0.791, DD 17.4%→15.8%. Toggle `InpPostDolPurgeRule=true`.
- **v0.3.6 (2026-12-26):** opposing-FVG scope default changed from `at_price` to `within_atr` K=1.0 after the 2025-01-20 AUDUSD sandwich trade (price between bearish setup FVG and bullish opposing FVG) and scope A/B on 2025 H1: within_atr K=1 PF 0.79 / −$6,359 / DD 17.4% vs at_price 0.71 / −$8,594 / DD 19.8%; on_path 0.67 / −$8,319; within_atr K=2/3/5 0.65/0.59/0.54; all_valid PF 0.56 / −$5,570 / 67 trades. Pending-bias cancellation and trigger-time DOL state refresh were tested and rejected. New v0.3.6 candidate/trade review logs exported to `data/analysis/v6_review/`.
- **v0.3.5 (2026-12-26):** trader-requested rule corrections after trade review — reverted opposing HTF FVG as a DOL candidate (weekly/monthly highs/lows only; `InpHtfFvgAsDol=false` research toggle retained); added Asian HTF FVG touch rule (touch episodes starting 17:00–00:59 NY do not arm; price must re-trade/reclaim from 01:00 NY onward; `InpRequireRetapAfterAsian=true`). Isolated and combined A/B on 2025 H1: baseline PF 0.51 / −$18,801; no-FVG-DOL PF 0.56 / −$13,958; retap-only PF 0.71 / −$12,376; both PF 0.71 / −$8,832 (DD 19.8%). Still no positive edge on this sample.
- **v0.3.4 (2026-12-25, same day):** untaken valid opposing HTF FVGs (H4–H1, own-TF lookback) added to the DOL candidate set at their near edge (`FVG_<TF>_BEAR` bottom for longs, `FVG_<TF>_BULL` top for shorts); used as next draw with the same 3R room/retracement and setup-invalidation rules as weekly/monthly DOLs; cross-pair chronological sequencing clarified/documented (ENT-8).
- **v0.3.3 (2026-12-25, same day):** trader clarifications — opposing HTF FVG blocks bias **only while price is trading at it and it remains valid** on its own timeframe; distant or invalidated opposing FVGs do not block; per-TF 300-bar lookback applies to the opposing FVG's timeframe; most-recent-tap precedence confirmed; active setup persists until invalidated; daily limits are 3 stop-outs / 1.5% (BE excluded, more than 3 entries allowed).
- **v0.3.2 (2026-12-25, same day):** NFP/CPI pre-news entry window widened from London-only (02:00–05:00) to **01:00–05:00 NY (pre-London + London)** per trader decision; London lunch (05:00–07:00) and later remain excluded.
- **v0.3.1 (2026-12-25, same day):** trader answers applied — Asian session 17:00–00:59 NY; HTF wick-through is a variable (`closed_bars_only` default, no waiting for HTF close/return inside); re-entry SL recomputed from the stop-out; FOMC day morning entries allowed, flat before 14:00, no FOMC if day already won; NFP/CPI pre-news entries only in London session 02:00–05:00 NY; all remaining defaults adopted; DOL daily extension explicitly deferred to future data/context.
- **v0.3 (2026-12-25):** rewritten from the trader's authoritative clarifications. HTF reduced to H4/H3/H2/H1; FVG-only model; OB for SL only; IOFED, `FVG+OB`, grading, reversal setups removed from logic; FVG/MSS/OB/invalidation definitions made algorithmic; DOL restricted to weekly/monthly; two retracement cases only; sessions fixed (Asian never, 01:00–13:00 NY + FOMC 14:31–15:00); news rules (FOMC/NFP/CPI/PPI); daily limits (win stops, 3 losses or 1.5%, BE excluded); re-entry rule; BE at 2R; SL derived from 3–5 day ADR; HTF lookback framework proposed; `VARIABLES.md` added.
- **v0.2-evidence (2026-12-25):** evidence-based draft from the 83-thread Discord corpus (see `EVIDENCE.md`). Superseded in parts by v0.3 — see reconciliation table in `EVIDENCE.md`.

---

## 14. References

- `rules/VARIABLES.md` — parameter registry, defaults, sweep ranges, experiment matrix.
- `rules/EVIDENCE.md` — corpus evidence map + v0.2 → v0.3 reconciliation.
- `data/ocr/digest.md`, `data/ocr/notes/tNNN.md` — OCR callouts per thread.
- `data/discord/threads.json` — thread metadata.
- `screenshots/discord/` — reference screenshots (git-ignored).
- `docs/HANDOFF.md` — project context and decisions.
