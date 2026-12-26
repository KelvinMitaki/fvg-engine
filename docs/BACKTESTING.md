# Backtesting & Parameter Discovery — MQL5 + Python

Date: 2026-12-25
Related: `rules/VARIABLES.md`, `rules/RULES.md`, `docs/HANDOFF.md`.

## Short answer

**Yes — the MQL5 Strategy Tester can do the detailed, data-driven parameter discovery directly, as long as we build the EA to log candidates and run the sweep as an optimization over EA inputs.** MQL5 is the execution-faithful engine (real spread, swaps, commissions, tick ordering for SL/TP/BE). Python is an **offline analysis layer** on top of the EA's CSV logs for statistics that the tester does not give natively (conditional win rates, feature distributions, walk-forward automation, robustness/bootstrap). We do not need to re-implement the strategy in Python for this; if we ever do, we parity-test it against the EA.

## 1. What the Strategy Tester handles well

- **Parameter sweeps:** every variable in `rules/VARIABLES.md` is an EA `input`. The tester's optimization runs grids / random / genetic scans of those inputs across history.
- **Custom objective:** `OnTester()` returns a custom criterion (not just net profit) — e.g. expectancy, profit factor, PF × √trades with a max-DD penalty. We can also compute and write any metric to a file per pass.
- **Realism:** "Every tick based on real ticks" uses actual bid/ask ticks; spread, commission, swap, stop level, and intrabar SL/TP/BE ordering (2R BE vs 3R TP on the same bar matters) are handled by the broker's own engine.
- **Multi-symbol:** the FX profile scans 7 pairs; all symbols must be in Market Watch with history downloaded. Multi-symbol EAs work in the tester.
- **Trade/candidate logs:** the EA writes append-only CSV (`MQL5/Files`); in the tester, files land in the tester sandbox folder (`Tester/history/.../Files` or common path). These logs hold every candidate signal, every rejection reason, and every feature we need.
- **Answering the trader's exact questions:**
  - *"Widen SL to increase win rate?"* → sweep `sl_adr_multiplier` / `adr_lookback_days`; log win rate, expectancy, DD, trade count. (Note: widening SL also widens TP at fixed RR; the slope of win rate vs RR is the thing to inspect.)
  - *"1:2.5 vs 1:3 vs 1:4?"* → sweep `tp_rr` with BE on/off.
  - *"2 / 3 / 4 losses before stopping?"* → sweep `max_losses_day` and `max_daily_loss_pct`.
  - All of these can be read either from the optimizer's custom criterion or from the exported trade logs.

## 2. What the tester is weak at (and where Python helps)

- **Per-candidate conditional analysis:** "do entries blocked by an opposing H4 FVG at price do worse than entries with none?" (or, under the broader research scope, ">2 valid opposing H4 FVGs within 300 bars"). The tester only summarises trades, not candidate features. **Fix:** the EA logs every evaluated candidate with its features to CSV. Python analyses that dataset.
- **Multi-metric Pareto views:** the optimizer optimises one criterion; it can report a small set of values via `OnTester`, but cross-run ranking on many metrics is easier in pandas.
- **Walk-forward / out-of-sample automation:** the tester has forward mode, but systematic rolling walk-forward, parameter stability heatmaps, bootstrap confidence intervals, per-pair consistency checks are far easier in Python.
- **Data quality diagnostics:** bar/gap/session alignment checks between broker history and screenshot eras; feature distributions. Python.
- **Exploratory research on discretionary branches** (post-DOL continuation classifier, noise metric for TF escalation, multi-asset ranking): build candidate feature labels in Python from exported bars + EA logs, evaluate, then implement the chosen deterministic rule in MQL5.

## 3. Recommended workflow

1. **Build the EA with a `candidate_log` mode.** While it scans, it records every state transition and reason code: HTF opposing FVG counts/ages/TFs, HTF FVG taps, LTF MSS/FVG events, SL from lowest OB, ADR/planned SL, DOL distance, RR check, noise score, news state, session, daily counters, multi-asset scores. This dataset is the foundation for all "which variable matters" questions.
2. **Coarse sweeps in the Strategy Tester** using "1 minute OHLC" (fast) on one variable at a time, then small 2-D grids around stable regions. Do not search huge grids.
3. **Re-run finalists with "Every tick based on real ticks"** and spread stress (e.g. spread ×1.5, added slippage). Test per pair and pooled.
4. **Export trade + candidate logs to Python** for:
   - conditional win rate / expectancy by feature buckets (opposing FVG count, DOL distance, noise score, session, event proximity, ADR regime);
   - parameter stability plots (metric vs parameter value across pairs and folds);
   - walk-forward / out-of-sample splits (e.g. 2018–2022 tune, 2023–2026 validate; or yearly rolling);
   - bootstrap CI on expectancy and drawdown distributions.
5. **Promote only stable parameter sets** (broad plateaus, consistent direction across pairs, acceptable OOS degradation). Then confirm on demo forward.

## 4. Practical constraints to respect

- **History quality:** download all 7 pairs' M1/M5/M15/H1/H2/H3/H4/D1 history in the terminal; check gaps and depth. H2/H3 may need to be synthesized from M1 with the same server alignment; verify before trusting HTF logic.
- **Calendar in tester:** economic calendar APIs do not work in the Strategy Tester → feed the CSV snapshot adapter (same schema as the live calendar conversion). Tag each test by calendar snapshot version.
- **Broker session boundaries:** 17:00 vs 18:00 NY daily close and H4 alignment differ from the screenshots; this affects FVG formation times. Log bar open times (NY + server) and compare before treating screenshot-derived parameters as ground truth.
- **Overfitting discipline:** one-factor sweeps first; out-of-sample holdout; parameter plateau preferred over peak; keep trade counts high enough for statistical confidence; avoid tuning many variables simultaneously.
- **Speed:** full multi-symbol real-tick runs over many years are heavy. Use 1-minute OHLC for coarse discovery, real ticks for finalists; optimize on a representative window per fold.
- **Forward demo is the final arbiter.** Historical sweeps select mechanics/thresholds; they do not prove future edge.

## 5. Where each metric lives

| Need | Tool |
|---|---|
| Execution-faithful trades, spread/swap/BE/SL ordering | MQL5 Strategy Tester (real ticks) |
| Parameter sweeps / grids / custom criterion | MQL5 Strategy Tester optimizer + `OnTester()` |
| Candidate-level features & rejection reasons | EA candidate-log CSV |
| Conditional win rates, feature buckets, classifier research | Python (pandas) on candidate/trade CSVs |
| Walk-forward, stability, bootstrap, cross-pair consistency | Python |
| Live calendar, execution, journal | MQL5 EA (forward demo) |

## 6. Phase 2 headless workflow (macOS, 2026-12-25)

The terminal tree lives at `~/Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5` (referred to below as `$MT5`). `terminal64.exe` is launched through the bundled Wine binary; close any GUI MT5 first.

### 6.1 Compile

```bash
scripts/compile_mql5.sh FVGEngine.mq5              # EA
scripts/compile_mql5.sh FVGCalendarExport.mq5 script  # calendar snapshot exporter
```

Both copy `src/mql5/` into the MT5 tree and compile with `MetaEditor64.exe` via Wine.

### 6.2 Refresh the news snapshot (headless)

`config/fvg_news_export.ini` points at `FVGEngine\FVGCalendarExport` with parameters from `MQL5/Presets/fvg_news_export.set` (`Symbol=EURUSD`, `Period=M5`, `ShutdownTerminal=1`). It exits automatically (~1–2 min):

```bash
WINEPREFIX="$HOME/Library/Application Support/net.metaquotes.wine.metatrader5" WINEDEBUG=-all \
  "/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine" \
  "C:\\Program Files\\MetaTrader 5\\terminal64.exe" \
  /config:"C:\\Program Files\\MetaTrader 5\\config\\fvg_news_export.ini"
```

- Output: `$MT5/MQL5/Files/fvg_news.csv` (plus optional `fvg_news_raw.csv` when `InpDumpAll=true` in the preset).
- Header: `utc_time,ny_time,server_time,currency,country,importance,kind,event_name,event_id`; `kind` is `FOMC_DECISION | FOMC_PRESSER | NFP | CPI | PPI`; `importance` is 1/2/3. The loader reads UTC and uses the configured NY conversion for gating.
- Copy to Common/Files for the Strategy Tester (the tester sandbox wipes local `MQL5/Files` at run start and cannot open the live calendar):

```bash
cp "$MT5/MQL5/Files/fvg_news.csv" \
  "$HOME/Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/users/kelvinmitaki/AppData/Roaming/MetaQuotes/Terminal/Common/Files/fvg_news.csv"
```

- Loader: `NewsLoadCsv()` opens local `MQL5/Files` first, then `FILE_COMMON`; default fail mode is closed (`NEWS_FAIL_CLOSED`).
- Classifier (RULES §9.1): headline-only per relevant currency, country-gated (EUR requires `EU`; national DE/FR/ES/IT releases excluded); FOMC decision/statement + press conference only; NFP is `Nonfarm Payrolls` only (ADP/private payrolls excluded); CPI/PPI exclusions include Tokyo CPI, Cleveland Fed median/trimmed/weighted means; PPI includes Japan `Corporate Goods Price Index` and Canada `IPPI`.
- Dedupe: same `(utc, currency, kind)` keeps the highest-importance row (name tie-break), in both exporter and EA loader. Current snapshot has one event per release: USD 59 CPI/NFP/PPI, FOMC 40+40; EUR has both flash and final HICP (120 CPI); GBP source-calendar gaps leave fewer CPI/PPI rows. EUR final HICP policy is still an open question.

### 6.3 Run the Strategy Tester headless

Example config: `$MT5/config/fvg_all7_exec.ini` (EURUSD/M5 chart selects the tick source only; the EA scans `InpSymbols`; current sample 2025.01.01–2025.06.30, Model=1 = 1-minute OHLC, Deposit 50000, `ShutdownTerminal=1`).

```bash
WINEPREFIX="$HOME/Library/Application Support/net.metaquotes.wine.metatrader5" WINEDEBUG=-all \
  "/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine" \
  "C:\\Program Files\\MetaTrader 5\\terminal64.exe" \
  /config:"C:\\Program Files\\MetaTrader 5\\config\\fvg_all7_exec.ini"
```

- Outputs land in `$MT5/Tester/Agent-127.0.0.1-<n>/MQL5/Files/` (the agent number can be 3000, 3001, ...; always pick the newest directory): `fvg_candidates.csv`, `fvg_trades.csv`, `fvg_sweep_results.csv`. Copy to `.cache/<run>/` to preserve (the tester truncates candidate/trade logs each run; live appends when `InpAppendLogs=true`; sweep appends). Locate the newest output with `ls -lat "$MT5"/Tester/Agent-*/MQL5/Files/fvg_candidates.csv | head`.
- Terminal log should show `FVGNews: loaded <N> events source=CSV range=...` and `FVGEngine init: ... rule=v0.3.8`.
- `[TesterInputs]` syntax: numeric/bool `Name=value||start||step||stop||N`; strings `Name=value`. **Important:** after adding new EA inputs, add them explicitly to `$MT5/config/fvg_all7_exec.ini` (or pass them to the runner); MT5 can reuse stale TesterInputs values for inputs omitted from the INI after a sweep run. Current base config includes `InpHtfScope=2||0||1||3||N`, `InpHtfWithinAtrK=1.0||1.0||0.500000||5.000000||N`, `InpHtfFvgAsDol=false||false||0||true||N`, `InpRequireRetapAfterAsian=true||false||0||true||N`, `InpPostDolPurgeRule=true||false||0||true||N`.

### 6.4 Phase 2 inputs and logs

- **New HTF inputs (v0.3.7):** `InpHtfScope` default `HTF_SCOPE_WITHIN_ATR (2)` with `InpHtfWithinAtrK=1.0`; alternatives `0=all_valid`, `1=on_path`, `3=at_price`. Rule toggles: `InpHtfFvgAsDol=false` (weekly/monthly DOL only), `InpRequireRetapAfterAsian=true` (Asian HTF touch episodes don't arm; require fresh retap at/after 01:00 NY), `InpPostDolPurgeRule=true` (pre-purge HTF FVGs stale; new FVG required after DOL purge). `InpFvgExcludeSessionGap=true` now excludes only real bar-time gaps > TF period (v0.3.8); server-day rollover bars are included.
- **DOL v0.3.4:** `dol_label` can be a weekly/monthly label (`CW_H`, `PW_L`, `CM_H`, `PM_L`, ...) or `FVG_<TF>_BEAR` / `FVG_<TF>_BULL` for an untaken valid opposing HTF FVG near edge; the same `dol_price`/`dol_room_r`/retracement logic applies.
- **Cross-pair ordering:** candidate triggers are grouped by `ts_server` / `trigger_ny` and resolved earliest-first; `exec_reason=ACCOUNT_BUSY:<...>` on later triggers shows the earlier order occupying the slot; same-bar ties go through `LOST_RANKING`.
- **News inputs:** `InpNewsSource` (`NEWS_AUTO` → CSV in tester, live calendar otherwise), `InpNewsCsvFile`, `InpNewsFailMode`, FOMC windows/flat time, NFP/CPI pre-window (`01:00–05:00 NY`), `InpNewsPreCloseMin`, `InpNewsPostDelayMin`, `InpPpiPreBlockMin`, `InpPostNewsM1Minutes`.
- **Candidate log (`Log.mqh`):** key Phase 2 columns are `opposing_count`, `opposing_detail` (`TF:dir:bottom-top:ageN:distXp;...` for the blocking opposing FVGs), `news_state`, `news_events`, `score`, `exec_action`, `exec_reason`, `lot`, `ticket`, `spread_pips`, `day_losses`, `day_pnl_pct`, `day_stopped`, `rule_version`.
- **Trade log (`TradeLog.mqh`):** events `PLACE_LIMIT`, `OPEN`, `BE`, `CLOSE`, `CANCEL_LIMIT`; columns include `entry_type`, `lot`, `price`, `sl`, `tp`, `entry_price`, `sl_pips`, `planned_sl_pips`, `risk_amount`, `risk_pct`, `r_multiple`, `pnl`, `exit_reason`, `score`, `news_state`, `news_events`, `daily_losses`, `daily_pnl_pct`, `day_win`, `day_stopped`, `notes`, `rule_version`.
- **Sweep row (`OnTester` / `WriteSweepRow`):** `criterion = profit / equity_dd_rel_pct`; includes `profit`, `profit_factor`, `equity_dd_rel_pct`, `recovery_factor`, `expected_payoff`, `trades`, `profit_trades`, `loss_trades`, `days_stopped`, `days_won`, plus the swept parameters (`sl_adr_mult`, `adr_lookback_days`, `dol_min_rr`, `tp_rr`, `be_trigger_r`, `max_losses_day`, `max_daily_loss_pct`, etc.). `InpBeTriggerR=0` disables breakeven for the BE on/off sweep.

### 6.5 Sweep runner and offline analysis

- `scripts/run_sweeps.py --sweeps x1 x2 x3 [--from-date YYYY.MM.DD --to-date YYYY.MM.DD]` runs the small one-factor-first grids from `rules/VARIABLES.md`:
  - **X1:** `sl_adr_multiplier` (0.10/0.16/0.22/0.30) × default `adr_lookback_days=5`, plus `adr_lookback_days` 3/4 at 0.16.
  - **X2:** `tp_rr` 2.5/3.0/4.0 × `be_trigger_r` 2.0/off (0.0).
  - **X3:** `max_losses_day` 2/3/4 × `max_daily_loss_pct` 1.0/1.5/2.0 (small grid).
  Each pass writes `.cache/sweeps/<sweep>/<label>/{summary.json,sweep.csv,trades.csv,tester.log}`; candidate logging is disabled for speed and identical configs are cached under `.cache/sweeps/cache/`.
- `scripts/analyze_sweeps.py` reads those outputs and writes `.cache/sweeps/analysis_summary.csv`, `.cache/sweeps/analysis_by_symbol.csv`, and `.cache/sweeps/analysis_report.md` (pooled and per-symbol win rate / PF / expectancy / DD / days stopped).
