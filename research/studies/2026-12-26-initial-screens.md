# Initial research screens — 2026-12-26

Status: exploratory screens only, **not** promotion decisions.
Data: MT5 Pepperstone-Demo bars exported 2022-01-01..2026-12-26 via
`scripts/export_research_data.py`; calendar snapshot `data/research/news/fvg_news.csv`.

## Data coverage notes

- Aligned D1 sample used by TSMOM: 1,095 timestamps, 2022-10-05..2026-12-24.
  EURUSD D1/H4 history starts 2022-09-29 and GBPUSD 2022-10-05 in the local
  Pepperstone history; the other five pairs start 2022-01-03. The aligned
  portfolio therefore starts 2022-10-05 while per-symbol samples can be longer.
- New-strategy splits pre-registered: dev 2022-2023, val 2024-2025, holdout 2026.
- FVG `v0.3.4`–`v0.3.7` used 2025 H1, so that window remains in-sample for FVG.

## 1. Time-series momentum (`tsmom-v0`) — screened out

Spec: `research/specs/tsmom_v0.md`; script: `scripts/research/study_tsmom.py`.
Cost: 1.0 pip spread, half-spread per unit position change. Equal-weight 7-pair
portfolio, daily/H4 sign of past L-period return, close-to-close.

Pooled validation (2024-2025):

| TF | lookback | n | mean bar | t | Sharpe | max DD |
|---|---:|---:|---:|---:|---:|---:|
| D1 | 20 | 519 | -0.000026 | -0.19 | -0.14 | 6.0% |
| D1 | 55 | 519 | -0.000072 | -0.49 | -0.34 | 6.6% |
| D1 | 100 | 519 | -0.000149 | -1.06 | -0.74 | 9.6% |
| D1 | 200 | 519 | 0.000031 | 0.25 | 0.18 | 5.0% |
| H4 | 30 | 3114 | -0.000039 | -1.70 | -1.18 | 13.0% |
| H4 | 60 | 3114 | -0.000037 | -1.59 | -1.11 | 12.6% |
| H4 | 120 | 3114 | -0.000011 | -0.47 | -0.33 | 6.8% |
| H4 | 240 | 3114 | -0.000012 | -0.49 | -0.34 | 7.0% |

- No robust positive momentum in validation or holdout.
- D1 quintile monotonicity for L=100/200 runs **backwards** (Q1 positive, Q5
  negative), consistent with reversal rather than momentum on this basket.
  If mean reversion is pursued it needs a separate pre-registered spec, not a
  flipped TSMOM after seeing the data.
- Permutation null (signals circularly shifted relative to returns): D1 L=100
  p=0.996; H4 L=120 p=0.164. Decision: **archive `tsmom-v0`**.

## 2. Opening-range breakout (`orb-v0`) — screened out

Spec: `research/specs/orb_v0.md`; script: `scripts/research/study_orb.py`.
Sessions NY: OR 07:00+60m, breakout 08:00-11:00; London: OR 01:00+60m,
breakout 02:00-05:00. Entry next M5 open, SL opposite OR side, TP = 2R,
exit session end; costs spread 1.0 + slippage 0.2 pip round trip.

Pooled validation (2024-2025), OR 60m RR 2.0:

| session | n | win% | exp R | PF | max DD R | t |
|---|---:|---:|---:|---:|---:|---:|
| NY | 3598 | 40.7% | -0.079 | 0.85 | 297.0 | -4.21 |
| London | 3586 | 40.6% | -0.114 | 0.79 | 411.2 | -6.12 |

- Gross expectancy before costs is roughly zero (NY all-sample +0.008R,
  London -0.012R); cost drag is ~0.09–0.12R per trade and turns it clearly
  negative.
- Breakout timing/direction is better than random entry on the same valid days
  (random null ≈ -0.30R NY / -0.38R London, p≈0.007), so there is signal in
  the breakout timing, but it is not enough to cover costs in this structure.
- Neighbourhood also negative: OR30 RR2 NY val -0.139R / London -0.231R;
  OR60 RR1.5 NY -0.081R / London -0.119R; OR60 RR3 NY -0.065R / London -0.110R.
- Decision: **archive `orb-v0`**. A v1 would be a materially different spec
  (e.g. volatility/buffer filter, wider stop/limit entry), not a threshold tweak.

## 3. Post-news event study (`postnews-v0`) — parked

Script: `scripts/research/study_post_news.py`. USD events (257 unique:
40 FOMC decision, 40 FOMC presser, 59 NFP, 59 CPI, 59 PPI), 7 FX pairs averaged
per event; `cont = sign(reaction 0-30m) * subsequent drift`.

| group | n | cont 60m bps | t | cont 120m bps | t |
|---|---:|---:|---:|---:|---:|
| all | 257 | -1.18 | -1.61 | -2.46 | -1.44 |
| CPI | 59 | -1.29 | -1.29 | -0.79 | -0.18 |
| FOMC decision | 40 | -2.90 | -1.27 | +0.23 | 0.04 |
| FOMC presser | 40 | +0.29 | 0.09 | -0.19 | -0.04 |
| NFP | 59 | -0.94 | -1.00 | -6.45 | -1.92 |
| PPI | 59 | -1.14 | -1.12 | -3.52 | -1.97 |

- Mean continuation is slightly negative (fade-like) but weak; no positive
  drift, and net of costs is worse. Event-time spread widening is not modelled,
  so real execution would be more expensive.
- Splits: dev/val/holdout all cont60 ≤ 0. Decision: **park**; revisit only if
  a new hypothesis or tick-level execution model justifies it.

## Registry update

`research/registry.csv` has been updated: tsmom-v0 and orb-v0 archived after
screen rejection; postnews-v0 parked. P2/P3 families remain in backlog.
