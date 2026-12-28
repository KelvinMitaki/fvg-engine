# STC-1 — Multi-market slow trend & carry programme (pre-registration)

Status: **pre-registered — data acquisition/verification phase; backtests not yet run**
Pillar: `STC` (slow trend & carry; new separate programme, not a revival of
archived FX-only `tsmom-v0`/`xsmom-v0`/`carry-v0` strategies)
Registry: `research/stc/registry.csv`. Frozen PV-1b lockbox and archived
strategy results untouched.

Scripts (new, separate):
- `scripts/research/stc_fetch_data.py` — Yahoo ETF/futures daily, FRED rates,
  BIS policy rates long history.
- `scripts/research/stc_fetch_fx.py` — Yahoo FX spot daily (7 USD pairs).
- `scripts/research/stc_verify_data.py` — coverage/QA and manifest.
- Data: `data/research/stc/{etf,futures,fx,rates}/`, QA in `qa/`.

## 1. Questions / hypotheses

- **H-TSMOM:** Time-series momentum across a diversified cross-asset panel of
  liquid instruments at weeks–months horizons has positive net risk-adjusted
  returns out-of-sample after realistic ETF costs/financing, with broad
  asset-class/per-instrument stability.
- **H-XSMOM:** Cross-sectional momentum across the same cross-asset panel adds
  positive net return and/or diversification relative to time-series momentum.
- **H-CARRY:** FX carry (policy-rate differentials) and available rate/curve
  carry proxies have positive net returns and/or improve the combined
  portfolio; no claim is made for commodity term-structure carry because
  contract-level curve data are unavailable.
- **H-COMB:** An equal-risk, volatility-targeted combination of trend and carry
  sleeves improves out-of-sample Sharpe and/or drawdown vs individual sleeves.
- **Low-prior honesty:** These are economically motivated risk-premium/
  behavioural hypotheses, not microstructure/pattern claims. Failures and
  cost-stressed failures will be reported in full; no PnL promotion from
  full-grid subsets.

## 2. Data acquired / verification

- **Primary tradable panel — ETFs (total return):** Yahoo Finance daily
  2000-01-03..2026-12-24, adjusted close (splits/distributions) + dividend/split
  events. 30 liquid ETFs spanning:
  - equities: SPY, QQQ, IWM, DIA, EFA, EEM, VGK, EWJ
  - bonds: SHY, IEF, TLT, LQD, HYG, TIP, EMB
  - commodities: GLD, SLV, DBC, USO, UNG, CORN, WEAT
  - FX: FXE, FXY, FXB, FXA, FXC, FXF, UUP
  - real estate: VNQ
  Coverage: 23 ETFs by 2006, 27 by 2007, 28 by 2008, 30 by 2012 (CORN starts
  2010-06, WEAT 2011-09; others 2000–2007). Zero duplicate dates/missing
  adjclose in QA. See `data/research/stc/qa/DATA_QA.md`.
- **Secondary verification panel — futures front-month continuous:** Yahoo
  Finance daily continuous series for 28 markets (ES,NQ,YM,RTY; ZT,ZF,ZN,ZB;
  GC,SI,HG,CL,BZ,NG,ZC,ZS,ZW,KC,SB,CT; 6E,6B,6J,6C,6A,6N,6S,6M); 26–28 markets
  available from 2000–2002 (RTY 2017-07, BZ 2007-07). **Yahoo continuous
  futures are unadjusted for rolls** and show large roll/contract anomalies
  (e.g., CL=F max abs daily return 3.06, 6J=F 9.04; many commodity >5% jumps);
  contract IDs/roll table and term structure are not available from this free
  feed. Therefore futures are secondary robustness only and excluded from
  primary gates; no roll-adjusted PnL claim will be made.
- **FX spot:** Yahoo daily spot closes for EURUSD, GBPUSD, USDJPY, USDCAD,
  USDCHF, AUDUSD, NZDUSD (7 pairs; USD + 7 majors = 8 currencies); coverage
  EURUSD/GBPUSD/USDJPY/USDCAD/USDCHF/NZDUSD from 2003/2000, AUDUSD 2006-05;
  last date 2026-12-27.
- **Rates / carry:** FRED daily Fed funds (DFF), Treasury constant-maturity
  yields (1m,3m,6m,1y,2y,3y,5y,7y,10y,20y,30y; 1954/1962+ histories, DGS1MO
  2001+), HY OAS, IG OAS (FRED returned only 2023-12+ history for the two OAS
  series — credit-carry use is secondary/limited); BIS daily central-bank
  policy rates for the 8 majors (USD/EUR/GBP/CAD/JPY/CHF/NZD/AUD; 61,564 rows,
  2000-01..2026-12; JPY starts 2000-08).
- **Data limitations (documented in QA):** vendor Yahoo data are delayed/
  aggregated; current-liquid ETF universe has survivorship/selection bias; daily
  adjusted closes approximate total return but do not separately model ETF
  expense ratios/tracking error (embedded in NAV); no intraday fills/bid-ask;
  no historical futures contract rolls/term structure; commodity carry missing;
  policy rates are proxies for broker swap/financing; exact broker fees absent.
- **Point-in-time rules:** no future data used in signals/weights; only data
  known at the close of the rebalance decision date (prior close) is used;
  returns applied from next trading day; all rolling windows trailing only.

## 3. Splits / evaluation

- Date universe: use available history (data starts 2000; signals require
  trailing 252 trading days and 60-day volatility, so effective OOS starts
  after enough warmup).
- **Dev:** 2008-01-01..2015-12-31 (in-sample/development diagnostic; includes
  only data available at each date, dynamic asset eligibility).
- **Val:** 2016-01-01..2020-12-31.
- **Legacy:** 2021-01-01..2026-12-24 (confirmation; includes COVID/2022 cycles).
- **Expanding annual walk-forward:** report every calendar year 2009–2026 with
  expanding available history; no future data; any model parameter that needs
  fitting (if introduced later) must be fit only on prior years, never on the
  test year. Base specs below are mechanical/no fitted parameters.
- **2027+ is a clean future lockbox; not used.**
- Per-spec evaluation: daily net returns -> daily/monthly metrics, per-calendar
  year, per-asset-class/per-instrument breakdown, turnover, costs, and
  drawdown. Daily returns are not assumed IID: report monthly t-stat and
  Newey-West/HAC t-stat (lag 5) alongside block-bootstrap/permutation nulls.
- All results reported across full pre-registered neighbourhood; no
  winner-only reporting; no promotion from a single subset.

## 4. Pre-registered specifications

Common conventions:
- Rebalance at month-end close using data through that close; new weights
  applied from next trading day close-to-close returns (shifted by one day).
  Monthly primary; weekly sensitivity where specified.
- Returns: ETF total-return daily `adjclose` pct change; excess returns over
  cash computed as `r_etf - r_cash` where `r_cash = DFF/100/252` (or
  prior-day DFF/365 calendar-day accrual), to treat long/short as
  collateralized positions; costs and short-borrow fees charged separately.
- Volatility: annualized stdev of trailing 60 daily returns (sqrt(252)).
- Costs (ETF primary): 5 bps one-way per unit notional traded (turnover sum
  abs weight change), stress 10/20 bps; short borrow fee 50 bps/year on gross
  short notional (stress 100 bps); no separate commission/expense (expense
  embedded in ETF NAV); cash financing via excess-return convention above.
- FX carry costs: 1.2 pips per unit notional traded round-trip-equivalent
  all-in (stress 2.0 pips), as in earlier FX research; carry accrual uses
  prior-close policy rate differential/365; no broker swap/rollover data.
- No lookahead: signals use only returns/rates through decision close;
  rebalance executed next session.

### STC-1A — Time-series momentum (TSMOM)

- Universe: all eligible ETFs in the 30-symbol panel at each rebalance
  (minimum 252 daily returns history and positive prices); futures panel
  evaluated separately as secondary robustness (same signal, documented roll
  caveat, no primary gate).
- Primary signal: `sign(P_t / P_{t-252} - 1)` (12-month time-series momentum);
  neighborhood lookbacks `L ∈ {63, 126, 252}` trading days (3 variants) and
  weekly rebalance sensitivity at primary lookback.
- Position sizing: for eligible assets i at month-end t:
  `u_i = sign_i / sigma_i` where `sigma_i` = annualized trailing 60d vol;
  `w0_i = u_i / sum_j |u_j|` (equal risk contribution, gross = 1);
  estimate trailing 60d portfolio vol `sigma_p` of `w0`; scale
  `s = min(2.0, 0.10 / sigma_p)` (target 10% annual vol, 2x cap);
  final `w_i = s * w0_i` (flat if no eligible assets/zero vol).
- Rebalance monthly; turnover costs on `sum |w_new - w_old|`; monthly holding
  return uses fixed target weights within month (drift approximation noted;
  drift-exact sensitivity optional).
- Primary variants: 1 (L=252 monthly), neighborhood L={63,126,252} + weekly.
- Metrics: net Sharpe, CAGR, vol, max DD, Calmar, turnover, cost drag,
  per-asset-class contribution, per-split and yearly.

### STC-1B — Cross-sectional momentum (XSMOM)

- Universe: same eligible ETF panel (no futures primary).
- Primary signal: rank eligible assets by `P_t / P_{t-252} - 1`; long top
  `k = max(1, floor(N/5))`, short bottom `k`; weights equal within side,
  total long +0.5, total short -0.5 (dollar-neutral, gross = 1).
  Primary monthly rebalance. Neighborhood: lookbacks {63,126,252}; top/bottom
  `k = max(1, N//10)` and `max(1,N//3)`; no vol-targeting primary (raw
  dollar-neutral) plus a vol-targeted sensitivity (same 10% target/cap2).
- Costs/borrow/excess-return conventions as above.
- Also report cross-sectional rank IC (monthly) against next-month asset
  returns, per-split; factor long-short belongs to same spec.

### STC-1C — Carry (FX primary + rate/curve secondary proxy)

- **FX carry primary:** 8 currencies vs USD (USD, EUR, GBP, CAD, JPY, CHF,
  NZD, AUD) using BIS daily policy rates known at prior close; use daily FX
  spot closes (7 USD pairs) to compute currency USD-value spot returns.
  Rank currencies by latest policy rate as of prior close (tie-break
  deterministic currency order USD,EUR,GBP,CAD,JPY,CHF,NZD,AUD).
  Primary: long top `legs=2`, short bottom `legs=2` (total +0.5/-0.5;
  equal split within legs; USD weight implicit through USD pairs), monthly
  rebalance using prior-day rates; daily P&L = spot USD-value return + carry
  accrual `sum w_c * (rate_c - rate_USD)/100 * days/365` - costs 1.2 pips
  per unit traded (stress 2.0 pips). Neighborhood: legs {1,2}; monthly/weekly
  rebalance. No broker swap data; policy-rate proxy caveat.
- **Bond carry proxy (secondary, exploratory only):** universe SHY (2y),
  IEF (10y), TLT (30y); at month-end use FRED prior-close Treasury yields
  (DGS2/DGS10/DGS30) minus prior-close DFF as carry yield; score each ETF by
  `(yield - DFF) / trailing_60d_annualized_vol`; long top 1, short bottom 1
  equal weights (±0.5, gross 1), monthly rebalance, same ETF cost/borrow
  conventions. This is a duration/carry cross-sectional proxy, not a full
  futures-curve carry model; STC-1C primary gate is FX carry only and commodity
  term-structure carry is a documented data block.
- **Equity dividend carry proxy** (trailing 12m ETF distributions / price)
  and **credit carry** (HY OAS/IG OAS proxies) may be reported as secondary
  exploratory only, never primary gate.

### STC-1D — Combined / volatility-targeted portfolio

- Sleeves: primary TSMOM (STC-1A L=252), primary XSMOM (STC-1B L=252),
  primary FX carry (STC-1C legs=2). All sleeve return series aligned by date.
- Primary combination: at each month-end, estimate each sleeve's trailing
  60d annualized vol; inverse-vol weights `v_s ∝ 1/σ_s` normalized such that
  sleeve risk contributions sum to 1; combined pre-scale portfolio; scale to
  target 10% annual vol using trailing 60d of the combined series, cap total
  leverage 2x; monthly rebalance; costs per sleeve and aggregate.
- Neighborhood: equal-weight sleeves; trend-only combination (TSMOM+XSMOM);
  not a large hyperparameter search.
- Report incremental value: combined vs best component (Sharpe, return,
  max DD, correlation matrix, risk contributions); no promotion unless
  combined improves OOS risk-adjusted metrics and survives cost stress.

## 5. Pre-registered evaluation metrics and evidence gates

Metrics: daily net returns; annualized mean/CAGR, annualized vol, Sharpe,
Sortino, max drawdown, Calmar, hit rate, turnover, net/gross/cost decomposition,
monthly t-stat and HAC t-stat (lag 5), block-bootstrap p-values/permutation
nulls, per-year returns, per-asset-class and per-symbol contribution,
correlation matrix among sleeves/assets. All splits (dev/val/legacy) and WF
years reported; cost stress ×2 (primary stress) and ×4 where applicable.

Pre-registered continuation gate (research candidate, not EA promotion):
- Primary spec at primary cost must have positive net Sharpe in **val and
  legacy**, positive net total return in **val and legacy**, survive **2× cost
  stress** in both val and legacy, positive in ≥4/5 aligned WF years (or ≥60%
  of years), and no single asset/sleeve contributing >50% of total PnL in
  either val or legacy; max drawdown and turnover reported.
- Combined portfolio must show OOS improvement over its best sleeve on Sharpe
  and/or max drawdown while remaining positive net in val and legacy.
- If gates fail, archive/reject the spec; no post-hoc subperiod/asset selection
  rescue. All full-grid results retained in CSVs and report.
- No PnL/strategy promotion; further work only after gates and, if desired,
  EA/demo execution validation (costs/rolls/swaps still need broker verification).

## 6. Kill criteria

- Negative or zero net expectancy/Sharpe in val or legacy for primary specs.
- Positive only in one period/one asset class or driven by a single instrument/
  sleeve; fails 2× cost stress; fails permutation/bootstrap null; excessive DD;
  no OOS improvement over baseline.
- Data quality/provenance failure (e.g., survivorship bias material, futures
  roll artifacts unresolvable) invalidating conclusions.

## 7. Execution status

- Data acquisition/QA scripts and outputs created; backtests/evaluation scripts
  **not yet run**. `STC-1` protocol frozen here before any performance results
  are computed. Next step: implement and run STC-1A/1B/1C/1D evaluation on
  acquired data, with full-grid reporting.
