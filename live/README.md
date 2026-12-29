# Storm Radar + Level Monitor (read-only live tool)

Standalone, read-only manual-trading dashboard for the 15 broker symbols:

- **FX7:** EURUSD, GBPUSD, USDJPY, USDCAD, USDCHF, AUDUSD, NZDUSD
- **Indices:** US30, US100 (`NAS100`), US500, US2000
- **Oil:** USOIL (`SpotCrude`; override to `Crude-F` via EA input if needed)
- **Metals:** GOLD (`XAUUSD`), SILVER (`XAGUSD`), PLATINUM (`XPTUSD`)

It combines:

1. **D1.2 NY clock / sessions / RTH / rollover / range-vs-spread**
2. **MR-5b per-symbol volatility calibration** (HAR4 + 10 quadratic terms + 10 causal db4 MODWT wavelet energies) with expected 1h/1d RV range in bps and points, Calm/Normal/Stormy mood, SL/lot for fixed $100 risk, and a warning when expected 1h range < 3× live spread.
3. **Reference-level monitor** (prev day/week/month high/low/open/close, day/week/month open, active Asia/London/NY highs/lows, index RTH open, M15 swing highs/lows) with clean first touch vs already-wicked, break state machine, 5–30m back-inside vs holding-outside, confluence, freshness and reversal-risk labels.
4. **8 practical extras:** high-impact news countdown, live cost-to-range/stop, pre-break range exhaustion, cross-pair USD strength, session/rollover + data-health strip, confluence/freshness state, read-only trade-plan helper, contract/spec guard.

**Safety:** The MQL5 feed and Python tool are strictly read-only. There is no order placement, no auto-trading, no DLL, and no modification of the frozen PV-1b lockbox (`research/pv/*`, verified by `scripts/research/pv1b_lockbox_manifest.py --verify`).

---

## Architecture

```
MT5 terminal (Wine on macOS or native)
  └─ live/mql5/StormRadarFeed.mq5  (EA, read-only)
       └─ MQL5/Files/StormRadar/
            ├─ status.json         heartbeat, server/GMT, history seeding state
            ├─ symbols.json        resolved broker symbol + live contract specs
            ├─ quotes.json         bid/ask/last/tick time for all 15 logical symbols
            ├─ news.csv            high-impact calendar (importance>=2, classified flag)
            └─ bars/M1_<LOGICAL>.bin   fixed 56-byte binary M1 records
                                       (server_epoch, O,H,L,C, tick_volume, spread, pad)

Python (stdlib only, no pandas/numpy)
  ├─ live/storm_radar.py              CLI entry
  ├─ live/storm_radar/*.py            processor, calibration, scores, dashboard
  ├─ live/storm_radar_config.json     symbol map/aliases/risk/session settings
  ├─ live/models/ce2_hmm.json         frozen CE-2 HMM feature artifact (FX)
  └─ live/state/                      generated dashboard/state/models/caches (gitignored)
```

The Python side reads the feed directory only and writes its own outputs under `live/state/`.
Default feed directory is auto-detected at the macOS Wine portable path:

`~/Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5/MQL5/Files/StormRadar`

Override with `--feed-dir PATH` or env `STORM_RADAR_FEED_DIR`.

---

## Setup

### 1. Compile and attach the MQL5 feed EA

The repo includes a Wine compile helper (adjust paths inside `live/compile_mql5.py` if your MT5 is elsewhere):

```bash
python3 live/compile_mql5.py live/mql5/StormRadarFeed.mq5 --kind expert
```

In MT5: open `Navigator → Expert Advisors → StormRadar → StormRadarFeed`, attach it to any chart (e.g. EURUSD M1). Algo Trading permission is **not** required because the EA never trades; leave it off if you prefer. The EA writes files to `MQL5/Files/StormRadar/`.

Inputs of interest:

| Input | Default | Notes |
|---|---|---|
| `InpOutSubdir` | `StormRadar` | output folder under `MQL5/Files` |
| `InpSymbolMap` | explicit logical:candidates list | exact symbol resolution; no substring guessing. Edit `USOIL:Crude-F` or aliases for your broker |
| `InpHistoryFrom` | `2024.01.01` | first M1 bar to seed. Use `2020.01.01` for deepest available history (on the tested Pepperstone demo, all 15 symbols expose M1 bars from 2020; first seeding downloads history and can take several minutes) |
| `InpAutoHistory` | `true` | seeds `M1_<LOGICAL>.bin` on first run and appends closed bars |
| `InpTimerSeconds` | `1` | quote/status heartbeat; seeding may temporarily block the timer while history downloads |
| `InpNewsFutureDays` / `InpNewsPastDays` | `14` / `7` | MT5 economic calendar export window |

On first run, the EA seeds M1 history for all 15 symbols. **This can take a few minutes** (large history download/write) and during that time `status.json` reports `history_pending > 0`; the dashboard shows a seeding warning and auto-calibration waits until it finishes. Subsequent runs start immediately and only append new closed M1 bars.

### 2. Calibrate models

Calibration is per symbol:

- **FX7 history:** merges the full `data/research/bars/m1_bars_<SYMBOL>_M1.csv` 2020–2026 MT5 M1 history with the newest live binary M1 bars so the move forecast trains on ~7 years (or ~6y+ of actual broker history), not just the live seed window.
- **Indices / oil / metals history:** uses the deepest Pepperstone MT5 M1 history available in the live binary (exported from 2020 where available). Training history source, exact date range, months and years are stored in each model and shown in the dashboard calibration table; symbols with under 1 year show an amber **Short history <1y** warning.
- `MR-5b` for all 15 symbols: OLS on 15m NY trading-time panel (HAR4 + 10 quadratic + 10 causal db4 MODWT log energies, stride 8, 7352-interval warmup), targets next-1h and next-1d RV (bps).
- Reversal risk:
  - FX7: frozen PV-1b `CE2_M1_ce1_all8e` OLS linear-probability model (read-only from `research/pv/PV1B_FROZEN_MODELS.json`), features computed causally at first-crossing events; dashboard shows `~0.80 (6y frozen)`.
  - Non-FX (US30/US100/US500/US2000/USOIL/GOLD/SILVER/PLATINUM): own-history OLS linear-probability calibration on RL-1-style first-crossing events, label = primary reversal R60_1.0 within 240m, features = CE-style context + HAR4 + wavelet10; validation AUC on the last 30% time-ordered events is stored and shown in the dashboard calibration table.

```bash
python3 live/storm_radar.py --calibrate
# or a subset:
python3 live/storm_radar.py --calibrate --symbols EURUSD,US100,GOLD
```

Models and caches are written atomically under `live/state/`. `--loop/--serve` can auto-calibrate missing/stale models in the background once `history_pending == 0` (daily refresh; retries back off after failures).

### 3. Run the dashboard

```bash
# continuous loop + local HTTP server (smooth 5s refresh, no page reload)
python3 live/storm_radar.py --serve --open

# or one snapshot (opens live/state/dashboard.html)
python3 live/storm_radar.py --once --open

# plain loop (writes HTML + state JSON every refresh; file auto-reloads)
python3 live/storm_radar.py --loop
```

- HTTP URL: `http://127.0.0.1:8765/dashboard.html`
- Generated files: `live/state/dashboard.html`, `live/state/storm_radar_state.json`
- `--refresh N` overrides the refresh cadence; `--notify` enables optional macOS notifications for high/medium alerts with a cooldown.
- `live/state/` and feed data are gitignored; code, config, model artifact and docs are tracked.

---

## Interpretation notes / provenance

- **MR-5b expected range** is expected realized volatility (RV) in bps for the next 1h / next 1d, converted to price/points using live mid and broker `Point`. It is a risk/regime estimate, not directional alpha. Mood thresholds are calibration-sample predicted-RV quantiles (default p33/p75); Calm ≤ p33, Stormy ≥ p75.
- **FX reversal risk** is the frozen CE-2 all8e linear-probability model (PV-1b, read-only) with a Platt probability-calibration map in `live/models/ce2_calibration.json` fit on 2024–2025 validation events and checked on 2026 legacy (Brier 0.1714→0.1702, logloss 0.5288→0.5111; AUC unchanged). The dashboard shows absolute calibrated bands: **Low <40%**, **Moderate/Mixed 40–78%**, **High ≥78%** (capped display ~80%+/~85%+); raw probabilities are hidden. M15 swing / RTH levels are outside the original RL-1 families and marked as extrapolated. These are not trade signals.
- **Non-FX reversal risk** comes from own-history calibration with Platt probability calibration fit on chronological out-of-fold scores (never in-sample); validation AUC and OOF Brier/logloss before/after calibration are shown in Technical Details. A 45% calibrated reversal probability is shown as Moderate/Mixed, never “Low/Likely to Hold”. If history is insufficient the dashboard shows `n/a` rather than inventing a score.
- **Level state machine** uses completed M1 closes for primary break (first close strictly beyond the level, previous close not beyond), tracks touches/wicks before break, and evaluates 5–30m back-inside vs holding-outside after break. Session windows follow RL-1 conventions (Asia 17:00 prev–00:59 NY, London 01:00–07:59, NY 08:00–16:59; session date starts 17:00 NY). Index RTH is 09:30–16:00 NY. Rollover display: FX 17:00–18:59 NY, others 17:00–17:59 NY.
- **Sizing** always uses live broker `TickSize`, `TickValue`, `Point`, `volume_min/step`, `stops_level` from `symbols.json`; FX pip math is never applied to indices, oil or metals. `TickValue` is assumed to be in account currency (as reported by MT5 for the account); check the contract/spec card and spec guard warnings.
- **Spec guard** validates symbol resolution (exact alias match), positive tick/contract fields, trade mode, quote validity and compares key fields against a stored baseline (`live/state/spec_baseline.json`), warning if broker specs change.
- **No PnL/strategy claim:** this is a monitoring/planning aid for manual trading. It does not place orders.

---

## Config quick reference (`live/storm_radar_config.json`)

- `symbols`: logical → broker + exact alias list + asset class + news currencies + reversal provenance (`fx_ce2` or `own_history`).
- `risk_usd` (100), `sl_expected_range_mult` (1.0), `tp_r_multiples` ([1,2]), `range_warn_spread_multiple` (3.0).
- `history`: FX research M1 CSV directory/pattern used to merge 2020–2026 FX history with live bars, and `short_history_warn_years` (default `1.0`) for the calibration-table amber warning.
- `mr5b`: wavelet levels/window/stride, history refresh, recent panel/feature cache sizes.
- `levels`: recent days loaded, min bars for session/day/week/month stats, swing lookback/keep/age, confluence ATR fraction, exhaustion thresholds.
- `own_history`: ridge (per-sample L2), min events, validation fraction, refresh.
- `ce2`: frozen model path/name, HMM artifact path, Platt calibration artifact path, absolute risk-label bands (`risk_label_low` 0.40, `risk_label_high` 0.78).
- `server_tz` (`Europe/Athens` for Pepperstone EET/EU DST) and `ny_tz` (`America/New_York`). If your broker server uses another zone/DST rule, set both `server_tz` here and EA inputs `InpServerStdOffsetMin`/`InpServerEuDst`.

## Troubleshooting

- **No feed / stale heartbeat:** ensure terminal is running and the EA is attached; check `MQL5/Files/StormRadar/status.json`. If `history_pending > 0`, seeding is in progress.
- **Wrong symbol resolved:** edit `InpSymbolMap` (EA input) and the matching `symbols[].aliases` in `storm_radar_config.json` using exact names; never rely on substring matches.
- **SpotCrude has no tick outside oil hours:** expected; the dashboard flags zero/missing quotes and quote age. Keep `SpotCrude` unless your broker uses `Crude-F`.
- **Server time mismatch warning:** set `server_tz` to the broker server timezone and keep EA `InpServerStdOffsetMin`/`InpServerEuDst` in sync.
- **Calibration slow/insufficient:** first MR-5b/own-history calibration needs enough M1 history (≈ 7352 15m intervals ≈ 77 trading days warmup minimum). Non-FX need ≥300 historical level-crossing events; otherwise own-history risk shows pending/insufficient instead of a score.
- **PV-1b lockbox:** run `python3 scripts/research/pv1b_lockbox_manifest.py --verify` after any changes; this tool only reads the frozen model JSON and never writes to `research/pv/`.
