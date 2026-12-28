# Discovery D2.1 extended — M1 multi-scale + rollover audit

Date: 2026-12-27
Data: MT5 FX7 M1 bars 2020-01-01..2026-12-26 (`data/research/bars/m1_bars_<SYM>_M1.csv`,
~2.6M rows/pair; 18.1M valid 1m returns total). Script:
`scripts/research/discovery_multiscale_m1.py`. Local outputs:
`data/research/discovery_multiscale_m1/`.

## 1. Variance scaling across arbitrary minute horizons

Non-overlapping within-NY-day horizons (1m to 660m = 11h):

| minutes | n | std bps | variance ratio vs 1m |
|---:|---:|---:|---:|
| 1 | 18,128,615 | 1.53 | 1.000 |
| 2 | 9,059,113 | 2.15 | 0.983 |
| 3 | 6,038,987 | 2.63 | 0.983 |
| 5 | 3,620,296 | 3.37 | 0.965 |
| 7 | 2,584,472 | 3.97 | 0.957 |
| 11 | 1,641,268 | 4.96 | 0.949 |
| 13 | 1,388,433 | 5.38 | 0.946 |
| 17 | 1,058,777 | 6.15 | 0.945 |
| 23 | 782,407 | 7.13 | 0.939 |
| 30 | 592,587 | 8.19 | 0.949 |
| 45 | 392,124 | 9.97 | 0.939 |
| 60 | 288,915 | 11.62 | 0.956 |
| 60→120 | 139,242 | 16.43 | 0.956 |
| 180 | 88,556 | 20.02 | 0.946 |
| 240 | 63,347 | 23.40 | 0.969 |
| 420 | 35,460 | 31.09 | 0.978 |
| 660 | 22,761 | 39.17 | 0.988 |

- Hurst-like log-log slope: **0.4988** (0.5 = Brownian).
- 1-minute ACF: lag1 **-0.0146**, lag2 -0.0047, lag3 -0.0040, lag5 -0.0039; lags 10/20 ≈ 0.
- Interpretation: multi-scale variance is close to Brownian with a slight short-lag negative autocorrelation (likely bid-ask bounce/microstructure, needs tick data). Extra arbitrary resolutions (7,11,13,17,23,30,45,90,180,420,660m) do not reveal hidden trend/memory structure at this data granularity.

## 2. Minute-level intraday seasonality

1440-bin minute-of-day abs-return profile:
- min **0.47 bps at 16:42 NY**; max **4.45 bps at 08:30 NY**.
- Cross-period profile correlations: 2020-21 vs 2022-23 **0.930**,
  2022-23 vs 2024-25 **0.974**, 2024-25 vs 2026 **0.950**,
  2020-21 vs 2024-25 **0.897**.
- Confirms strong, stable intraday time structure at minute resolution, not just
  5-minute bins.

## 3. Rollover audit — likely data artifact

Top signed-return minute bins by |t|:

| NY time | mean bps | t | n |
|---|---:|---:|---:|
| 18:00 | +1.757 | +61.57 | 11,595 |
| 17:05 | +0.464 | +19.62 | 10,944 |
| 17:30 | +0.225 | +15.28 | 11,730 |
| 08:29 | -0.243 | -13.56 | 12,684 |
| 18:01 | +0.207 | +12.43 | 11,966 |

Raw EURUSD 2024 inspection:
- At 18:00 NY (server 01:00), close-to-close return is positive on ~75% of
  days, median **+1.118 bps**; the 18:00 bar itself has both a positive
  open-gap and positive open-to-close; present on every weekday, including
  Sunday/week open.
- The effect is at the broker daily rollover boundary (server 01:00 / NY 18:00)
  and almost certainly a quote/rollover/stale-bar artifact or synthetic data
  adjustment, not a continuous-market tradable edge.
- Audit action: exclude the 17:00–18:00 NY rollover window from baseline
  statistics / require tick bid-ask verification before using anything from it.

## 4. Tick data acquisition status

- MT5 demo tick probe: historical windows (2018–2026 quarterly) returned 0 ticks;
  recent current-month ticks only (GBPUSD 2026-12-24 2h = 14,665 ticks).
- Dukascopy downloader implemented at `scripts/research/dukascopy_ticks.py`;
  format verified on a sample (LZMA bi5 records `>3I2f`, ask/bid ints scaled by
  1e5/1e3). A concurrent probe hit **HTTP 429** rate limiting after ~14 files.
  Needs polite single/limited-worker scheduling with backoff, or an alternative
  tick source (TrueFX/HistData/futures vendor).
- M1 FX7 2020–2026 is available locally and covers arbitrary minute/hour scales;
  tick-specific hypotheses (D4.2) remain blocked until external tick data is
  acquired.

## Decisions

- D2.1 extended: no multi-scale edge from arbitrary minute resolutions on M1;
  variance scaling ≈ Brownian, tiny negative 1m ACF.
- D1.1: minute-resolution seasonality strongly confirms the 5m result; rollover
  hour anomaly flagged/audited as non-tradeable artifact for now.
- Next: pace/obtain external tick data, then run D3.1 (impulse→retracement
  conditional path stats) and D4.2 (order-flow/microstructure), with rollover
  windows excluded or handled separately.
