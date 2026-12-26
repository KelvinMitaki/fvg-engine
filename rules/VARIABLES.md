# FVG Engine — Parameter & Backtest Variable Registry

Version: `v0.3.8` (2026-12-26)
Companion to `rules/RULES.md` v0.3.8. Every tunable in the EA lives here with a default, a sweep range and the hypothesis it tests. Rule IDs refer to `RULES.md`.

Status legend: **FIXED** = rule constant (sweep only for research); **SEED** = default is an informed guess, must be calibrated; **RESEARCH** = A/B variable for data to decide; **OPEN** = needs data.

---

## A. Time, sessions, data

| ID | Parameter | Default | Sweep / alternatives | Notes |
|---|---|---|---|---|
| A1 | Clock | `America/New_York` | — | DST automatic; logs also UTC + server |
| A2 | `session_asia` (FX) | 17:00–00:59 NY | 18:00–00:59 for assets with 18:00 open | Asian never traded; ends 00:59 |
| A3 | `session_trade_start_ny` | 01:00 | — | Pre-London starts 01:00 (no dead zone; Asian ends 00:59) |
| A4 | `session_windows` | pre-London 01–02, London 02–05, lunch 05–07, NY 07–11, late-London 11–13 | — | Allowed entries 01:00–13:00 NY |
| A5 | `session_end_inclusive` | false | true | Half-open windows |
| A6 | `fomc_window` | 14:31–15:00 | — | Only after press conference |
| A7 | `entry_price_ref` | `signal_bar_close` | `next_bar_open` | Rule-level vs execution detail |
| A8 | `fvg_exclude_session_gap` | true (only bar-time gaps > TF period; v0.3.8) | false | Gap ≠ FVG; normal server-day rollover (00:00 server / NY17:00) is not a gap |
| A9 | `bar_timeframes` | bias H4/H3/H2/H1; entry M5/M15/M1; DOL weekly/monthly | — | Verify H2/H3 history + alignment on broker |

## B. FVG / MSS / OB definitions

| ID | Parameter | Default | Sweep / alternatives | Hypothesis |
|---|---|---|---|---|
| B1 | `fvg_require_same_colour` | false | true | Does requiring 3 same-colour candles improve win rate? |
| B2 | `fvg_zone_bounds` | `wick` | `body` | Zone boundaries (high(c1)→low(c3) vs bodies) |
| B3 | `fvg_min_gap_ticks` | 0 | 0, 2, 5, 10, 0.1×ATR | Filter tiny imbalances |
| B4 | `mss_pivot_side_bars` | 1 | 1, 2 | Swing fractal width (user: 1 bar each side) |
| B5 | `mss_swing_expiry_bars` | 0 (none) | 0, 50, 100, 300 | Swing expiry |
| B6 | `mss_ignore_long_wick` | false | deferred | Long-wick exception |
| B7 | `ob_window_start` | `htf_tap` | `pivot_low` | Lower bound for "lowest OB" |
| B8 | `ob_rank_metric` | `body_extreme` | `candle_extreme` | Ranking OBs for SL |
| B9 | `sl_buffer_pips` | 0 | 0, 0.5, spread, 1.0 | Buffer beyond OB body |
| B10 | `purge_min_ticks` | 0 | 0, 1, 5 | Min penetration to count as purge |
| B11 | `dol_hit_mode` | `touch` | `close` | When DOL is "reached" |

## C. HTF bias and opposing lookback

| ID | Parameter | Default | Sweep / alternatives | Hypothesis |
|---|---|---|---|---|
| C1 | `htf_bias_set` | H4, H3, H2, H1 | — | Fixed by rule |
| C2 | `htf_lookback_bars` | 300 per TF | 100, 200, 300, 500, 1000 | User's suggested 300; test sensitivity; each opposing FVG judged on its own TF |
| C3 | `htf_opposing_scope` | `within_atr` (v0.3.6) | `at_price`, `on_path_to_dol`, `all_valid` | Which opposing FVGs block. 2025 H1 scope A/B (pre-v0.3.6): within_atr K=1 PF 0.79 / −$6,359; at_price 0.71 / −$8,594; on_path 0.67 / −$8,319; K=2/3/5 0.65/0.59/0.54 |
| C4 | `htf_opposing_max_atr` | 1.0 (v0.3.6, `InpHtfWithinAtrK`) | 0.5, 1.0, 1.5, 2.0, 3.0, 5.0 | Distance cap if `within_atr`: valid opposing FVG blocks when within K × ATR(TF) of current price |
| C5 | `htf_opposing_include_reclaimed` | true | false | Does a reclaimed opposing zone still block? |
| C6 | `htf_fvg_min_age_bars` / `max_age_bars` | 0 / lookback | — | Optional setup age filter |
| C7 | `htf_setup_multi_tap_arms` | true | false | Each re-touch arms again |
| C8 | `htf_wickthrough_policy` | `closed_bars_only` | `wait_htf_close`, `wait_return_inside` | LTF trigger may fire while the HTF candle is still open and price is beyond the FVG low (default, trader decision); data picks the variant |
| C9 | `require_retap_after_asian` | true (v0.3.5; `InpRequireRetapAfterAsian`) | false | HTF FVG touch episodes starting 17:00–00:59 NY do not arm; fresh retrade/reclaim from 01:00 NY onward required |

## D. DOL

| ID | Parameter | Default | Sweep / alternatives | Hypothesis |
|---|---|---|---|---|
| D1 | `dol_candidate_set` | current+prev week high/low; current+prev month high/low (**weekly/monthly only**, v0.3.5) | `InpHtfFvgAsDol=true` (v0.3.4 research toggle, worse on 2025 H1); all untaken weekly/monthly extremes | Opposing HTF FVG DOL reverted after 142 trades / 15.9% win / −$12,766 vs WM 95 / 19.5% / −$6,216; daily highs/lows later with more context/data/backtesting |
| D2 | `dol_min_rr` | 3.0 | 2.5, 3.0, 4.0 | Room check before entry |
| D3 | `post_dol_purge_rule` | true (v0.3.7; `InpPostDolPurgeRule`) | false; future feature classifier | After DOL purge require a fresh HTF FVG formed after purge (pre-purge/purge-leg FVG stale); feature classifier for continuation strength still future refinement |
| D4 | `post_dol_continuation_enabled` | true | false | Whether to allow post-purge setups at all |

## E. Entry, TF selection, retracement, re-entry

| ID | Parameter | Default | Sweep / alternatives | Hypothesis |
|---|---|---|---|---|
| E1 | `entry_variants_enabled` | V1, V2, V3 | each on/off; V4 post-news | Does M15 fallback help or dilute? |
| E2 | `entry_fvg_window` | `since_htf_tap` | `since_mss_swing`, `last_N_bars`, `any_valid` | Default adopted |
| E3 | `entry_fvg_max_age_bars` | 0 (none) | 10, 20, 50 | Age limit for entry FVG |
| E4 | `noise_metric` | `efficiency_ratio` | whipsaw count, bar-overlap ratio, ATR5/ATR15 | Quantify "noisy M5" for V3 |
| E5 | `noise_lookback_bars` | 24 | 12, 24, 50 | Noise window |
| E6 | `noise_er_threshold` | 0.30 | 0.2, 0.3, 0.4, 0.5 | Below → allow M15 escalation |
| E7 | `post_news_entry_tf` | M1 | — | Fixed by rule post-news |
| E8 | `post_news_revert_mode` | `atr_ratio` | time-based, volatility z-score | Quantify M1→M5 revert |
| E9 | `post_news_atr_ratio_threshold` | 0.5 | 0.3, 0.5, 0.7 | Switch back to 5m |
| E10 | `sl_tolerance_pips` | 1 | 0, 1, 2 | 8→9 pip allowance |
| E11 | `retracement_entry_mode` | `limit_order` | `wait_close_at_level`, `wait_new_trigger` | Default adopted |
| E12 | `retracement_expiry_bars` | 0 (none) | 5, 10, 20 | Timeout for retracement wait |
| E13 | `prewindow_handling` | `retracement_entry` | `wait_for_sweep` (A/B test) | Open research branch (§6.6) |
| E14 | `reentry_old_mss_allowed` | true | false | Re-entry rule |
| E15 | `reentry_fvg_tf` | M5 or M15 | — | New FVG requirement |
| E16 | `reentry_sl_window` | `since_stopout` | `original_mss_expansion` | Trader decision: recompute lowest OB from stop-out to new trigger |

## F. SL sizing (ADR-based)

| ID | Parameter | Default | Sweep / alternatives | Hypothesis |
|---|---|---|---|---|
| F1 | `adr_lookback_days` | 5 | 3, 4, 5 | User said 3–5 days |
| F2 | `adr_range_type` | high−low of D1 | true range | Avg daily move definition |
| F3 | `sl_adr_multiplier` | 0.16 (seed, EURUSD 8/50) | 0.10–0.30; per pair | User's "widen SL" question |
| F4 | `sl_planned_min_pips` / `max_pips` | none | optional clamps | Sanity |
| F5 | `sl_max_per_pair` | none (derived) | corpus caps as checks: EURUSD 9, USDCHF 9, USDCAD 8, NZDUSD 8, GBPUSD 11.7, EURUSD FOMC 9, USDJPY 20.8 | Screenshots → calibration references |

## G. Risk, exits, daily limits

| ID | Parameter | Default | Sweep / alternatives | Hypothesis |
|---|---|---|---|---|
| G1 | `risk_per_trade_pct` | 0.5 | 0.25, 0.5, 0.75, 1.0 | Sizing |
| G2 | `risk_basis` | equity at entry | balance, day-start equity | Default adopted |
| G3 | `tp_rr` | 3.0 | 2.5, 3.0, 4.0 | User asked which RR is best |
| G4 | `use_dol_as_tp_if_farther` | false | true | Research: TP at DOL if >3R |
| G5 | `be_trigger_r` | 2.0 | 1.5, 2.0, 2.5, off (`0` disables BE) | BE at 2R rule |
| G6 | `be_offset_pips` | 0 | spread, 0.5, 1.0 | BE fill safety |
| G7 | `be_eval` | tick | bar_close | 2R reach evaluation |
| G8 | `max_losses_day` | 3 | 2, 3, 4 | User asked 2 vs 3 vs 4 |
| G9 | `max_daily_loss_pct` | 1.5 | 1.0, 1.5, 2.0 | User-specified 1.5% |
| G10 | `win_stops_day` | true | false | Rule |
| G11 | `be_counts_as_loss` | false | — | Rule (BE excluded) |
| G12 | `max_open_positions` | 1 | 2, N | Default adopted |
| G13 | `daily_reset_time_ny` | 00:00 | 01:00, broker midnight | Default adopted |
| G14 | `forced_news_close_loss_counts` | true | false | Default adopted |
| G15 | `non_tp_profit_stops_day` | false | true | Consistent with post-news continuation |

## H. News

| ID | Parameter | Default | Sweep / alternatives | Hypothesis |
|---|---|---|---|---|
| H1 | `high_impact_events` | FOMC, NFP, CPI, PPI | ± PCE, PMI, jobless claims | v0.3 set |
| H2 | `news_pre_close_minutes` | 30 | 15, 30, 45 | NFP/CPI close-open positions |
| H3 | `news_post_delay_minutes` | 5 | 0, 5, 10, 15 | Earliest post-release entry |
| H4 | `fomc_entry_start_ny` | 14:31 | 14:30, 14:31 | Rule |
| H5 | `fomc_entry_end_ny` | 15:00 | — | Stop looking |
| H6 | `ppi_pre_entry_block_minutes` | 60 | 30, 60, 90 | At least 1h before PPI |
| H7 | `ppi_mode` | `always_rule` | `speed_gated` | "Depends on how fast price moves" |
| H8 | `ppi_speed_metric` / threshold | TBD | post-release range/ATR | If speed-gated |
| H9 | `other_news_block` | false | true | Jobless claims/PMI/PCE etc. |
| H10 | `news_calendar_fail_mode` | `fail_closed` | `fail_open` | Missing feed |
| H11 | `fomc_day_morning_entries_allowed` | true | false | Trader decision: normal 01:00–13:00 entries allowed |
| H12 | `nfp_cpi_pre_news_entry_window` | `prelondon_london_01_05` | `any_before_cutoff` (research), `london_02_05` | Trader decision: 01:00–05:00 NY (pre-London + London) for pre-news entries; no lunch/NY pre-news |
| H13 | `fomc_flat_before_ny` | 14:00 | 14:00, 14:25 | Trader decision: all positions closed before 14:00 NY |
| H14 | `fomc_skip_if_day_win` | true | false | Trader decision: if the day already hit 1:3RR, do not trade FOMC |

## I. Multi-asset selection

| ID | Parameter | Default | Sweep / alternatives | Hypothesis |
|---|---|---|---|---|
| I1 | `signal_rank_metric` | `displacement_adr` | `tick_volume_z`, `range_z`, `fvg_size`, composite | "Largest pronunciation/movement" |
| I2 | `rank_lookback_bars` | 20 | 10, 20, 50 | Window for z-scores |
| I3 | `simultaneous_window` | same bar close | N seconds | Grouping simultaneous signals |
| I4 | `cross_pair_priority` | `earliest_trigger` (v0.3.4, RULES §6.9) | same-bar ranking by I1 only | One account slot; earlier trigger wins; untouched HTF FVG does not reserve |

## J. Execution / logging

| ID | Parameter | Default | Sweep / alternatives | Notes |
|---|---|---|---|---|
| J1 | `max_spread_pips` (per pair) | TBD | measure demo | Spread guard |
| J2 | `max_slippage_points` | TBD | | Order execution |
| J3 | `magic_number` | profile-defined | | EA |
| J4 | `log_candidates` | true | | Append-only CSV |
| J5 | `log_rejections` | true | | Every rejection reason |

---

## K. Experiment matrix (what we sweep first)

| # | Question (trader's words) | Variables | Design |
|---|---|---|---|
| X1 | "Widen SL to increase win rate?" | `sl_adr_multiplier` × `adr_lookback_days` | Grid F3 × F1 per pair; metrics: win rate, expectancy, profit factor, max DD, trade count. Look for stable plateau, not a spike. |
| X2 | "Better at 1:2.5, 1:3, or 1:4?" | `tp_rr` (G3) | With BE at 2R on/off (G5); per pair and pooled. |
| X3 | "2, 3 or 4 losses/day?" | `max_losses_day` (G8) × `max_daily_loss_pct` (G9) | Portfolio of 7 pairs; metric: expectancy, DD, number of trading days stopped. |
| X4 | "How far back for opposing FVG?" | `htf_lookback_bars` (C2) × `htf_opposing_scope` (C3) × `htf_opposing_max_atr` (C4) | Default `within_atr` K=1.0 (v0.3.6); candidate-level feature log: count/age/distance/TF of blocking opposing FVGs → conditional win-rate; then rule threshold. |
| X5 | "When is M5 noisy → 15m?" | E4, E5, E6 | Compare V1+V2 vs V1+V2+V3; find metric cut-off that improves expectancy without killing trade count. |
| X6 | "Post-news: 1m vs 5m switch" | E8, E9 | Post-release trade sample; compare fixed-time vs ATR-ratio switch. |
| X7 | "Purged DOL: reverse or continue?" | D3, D4 | Label post-purge events; fit simple rule (closes beyond, displacement/ADR, time beyond) to separate continuation vs reversal. |
| X8 | "Wait for retracement vs wait for Asian high sweep" | E13 | A/B on pre-window setups; win rate / missed trades. |
| X9 | "Largest pronunciation asset" | I1, I2 | Log all simultaneous candidates with metrics; compare chosen vs others. |
| X10 | "BE at 2R?" | G5 (off / 1.5 / 2 / 2.5) | Effect on expectancy (BE reduces losses but may cut winners). |
| X11 | "Retracement entry mechanics" | E11, E12 | Limit vs wait-close; expiry sweep. |
| X12 | "PPI speed gate" | H7, H8 | Compare always-rule vs speed-gated; small sample — log first. |

---

## L. Recommended backtest discipline

1. **One-factor sweeps first**, then small 2D grids around stable values. Avoid large parameter searches.
2. **Out-of-sample split** (e.g. 2018–2022 tune, 2023–2026 validate) and walk-forward windows.
3. **Stability over peak:** prefer broad plateaus across neighbouring parameter values and across pairs.
4. **Metric choice:** use a custom `OnTester` criterion that balances expectancy, trade count and drawdown (e.g. `profit_factor × sqrt(trades)` with DD penalty), not net profit alone.
5. **Execution realism:** coarse sweeps on "1 minute OHLC"; finalists re-run "Every tick based on real ticks"; spread stress (e.g. ×1.5) and slippage.
6. **Forward demo** is the final arbiter; the tester calibrates mechanics and thresholds only.
7. **Log candidates, not only trades:** candidate-level CSVs from the same EA are the dataset for the conditional statistics MQL5 alone does not give you.
