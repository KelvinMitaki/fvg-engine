# L3 Economic & Execution Test — pre-registered protocol

Date: 2026-12-27. Separate post-PV-1 exploratory Level 3 experiment. Does not
modify any frozen PV-1b lockbox artifact (new files under `research/l3/`,
`scripts/research/l3_*`). No 2027+ data.

Registry: `research/l3/registry.csv` (L3-1).

## Signals

Read-only inputs: FX7 M1 bars 2020-2026; frozen CE-2 events
(`data/research/ce/ce2/ce2_events.csv.gz`, `valid_8e=1`) and PP-2C snapshot30
events (`data/research/pp/pp2c/pp2c_snap30.csv.gz`).

1. **CE-2 immediate at level break:** OLS linear-probability `ce1+all8e`
   (CE-1 context_all+all_ce + HAR4 + causal wavelet10 + quadratic10 + HMM2)
   fit on dev 2020-2023 valid_8e rows for target `rev240_M1`; predict reversal
   probability at event close. Variants: `ALL` (unfiltered), `TOP20`, `TOP10`
   (dev-prediction 80th/90th percentile cutoffs frozen and applied to all
   splits/WF), `P70` (raw predicted >=0.70), `P80` (>=0.80). Trade direction =
   reversal = `-event_side`; entry at next M1 open after event bar close.
2. **PP-2C 30m snapshot:** OLS `context_all+early_price` on `pp2c_snap30`
   features for target `y_M1`, fit on dev 2020-2023 rows with `y_M1>=0`;
   decision at snapshot30 close, entry at next M1 open (event bar +31m);
   population `y_M1>=0`; same five signal variants from predicted reversal
   probability.
3. **Walk-forward 2022-2026:** models refit each year on all prior valid years
   (CE-2 valid_8e; PP-2C y_M1>=0); thresholds remain dev-fixed/absolute.
   Dev 2020-2023 reported as fit/threshold-selection (in-sample) only; val
   2024-2025 and 2026 legacy are fixed dev-fit evaluations.

Level groups: `prev_day_close`, `prev_week_close`, `day_open`,
`session_highlow` (asia/london/ny high/low), `other`.

## Execution grid (40 configs)

- **36 factorial:** SL {0.5, 1.0, 1.5}×R60 × TP {RR1.5, RR2, RR3} ×
  BE {none, BE@1R} × hold {120m, 240m}.
- **4 sensitivity configs at reference (SL=1.0R60, TP=RR2, BE=none, hold=240m):**
  `SL_extreme` (stop beyond decision-time adverse penetration extreme plus
  0.1×R60 buffer; skip if risk<=0), `TP_level` (penetration reference level in
  reversal direction; skip if not on profit side), `TP_1R60` (1.0×R60 target),
  `BE@1.5R`.
- R60 price = `exp(log_r60)/1e4 * event_bar_close` from frozen CE-1/CE-2
  features; R60 floor as frozen. Entry at next M1 open after decision close.
- **Conservative intrabar:** per bar, check current stop first (gap fill at
  worse of open/stop), then TP (exact TP price); if SL and TP both touched in
  the same bar assume SL first; BE trigger is checked after TP and moves stop
  to entry for subsequent bars (BE stop also checked before TP; gap fill
  worse of open/entry); time exit at close of last held bar.
- **Rollover:** exclude entries with entry bar NY minute in 17:00–18:59
  (1020–1139). If an open trade reaches the rollover window, force exit at the
  open of the first 17:00 NY bar; no holding across rollover.
- Require full held M1 window (observed bars; gaps >240m invalidate the trade
  for that hold config).
- **Costs:** round-trip all-in pips 0.0 (gross), 0.8 (Raw ECN + commission +
  slippage), 1.2 (standard), 2.0 (stress), subtracted from gross price PnL
  (`pip_size` 0.01 JPY pairs else 0.0001); net R = net price PnL / initial risk
  distance; net bps = net price PnL / entry * 1e4. No extra capacity model.

## Reporting and gate

- Report every combination (all signals × all 40 configs × all 4 costs) for
  dev/val/legacy and WF 2022-2026; per-pair breakdown across all combinations
  for dev/val/legacy and WF pooled; level-family check for all signals/costs at
  the reference config.
- Metrics: trade count, net expectancy R and bps, win rate (net R>0), profit
  factor (sum positive net R / abs sum negative net R), max drawdown in R on
  the trade sequence ordered by entry time (cumulative net R).
- **Pre-registered economic gate (no strategy promotion without passing):**
  positive net expectancy at 2.0 pips stress in BOTH val and 2026 legacy and WF
  pooled, PF>1 at 2.0 pips, >=100 val trades and >=50 legacy trades, positive
  expectancy in >=5/7 pairs in val, not driven by a single pair/year. Otherwise
  reject/inconclusive; report all grid rows and losers honestly.
