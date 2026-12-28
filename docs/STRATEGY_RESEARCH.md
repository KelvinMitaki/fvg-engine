# Strategy Research Programme — Method, Pipeline & Gates

Date: 2026-12-26
Related: `rules/RULES.md`, `docs/BACKTESTING.md`, `docs/HANDOFF.md`,
`research/registry.csv`, `research/specs/`.

## Short answer

Treat alternative strategies as a **gated research pipeline**, not an indicator
search. Generalise the existing FVG infrastructure (candidate/trade CSV logs,
headless MT5 Strategy Tester runs, Python offline analysis, NY-time/session/risk
modules) into a strategy-agnostic harness, screen ideas cheaply before writing
EAs, and promote only strategies that pass pre-registered out-of-sample,
robustness, demo-forward and portfolio-fit gates. The goal is a small portfolio
of 3–5 independently profitable, structurally distinct strategies, including the
FVG engine.

---

## 1. Principles

1. **Edge hypothesis first.** Every idea starts with a named economic payer:
   risk premium, behavioural under/overreaction, structural flows, liquidity
   provision, or microstructure/session patterns. If we cannot say why the edge
   exists and persists, it is probably noise.
2. **One spec, one version, one decision.** Each strategy gets a one-page
   hypothesis canvas (`research/specs/TEMPLATE.md`) before any code or data
   exploration. Any rule/parameter change creates a new version and resets the
   demo-forward clock.
3. **Cheap falsification before MQL5.** Run event studies / signal-quantile
   screens in Python on exported bars before building an EA. The Strategy
   Tester is the execution-faithful validator, not the first place an idea is
   tested.
4. **Cost-first.** Estimate round-trip spread, commission and slippage in `R`
   before building. If the hypothesised gross edge is not at least ~1.5–2× the
   cost, drop it or move it to a slower timeframe.
5. **Pre-register splits and gates.** Decide development/validation/holdout
   dates and pass/fail thresholds before running the study. Never tune on the
   holdout.
6. **Log everything.** Every signal, rejection reason and feature is logged, as
   the FVG EA already does (`src/mql5/fvg/Log.mqh`, `TradeLog.mqh`). The
   research registry counts every experiment and variant.
7. **Portfolio value matters more than standalone beauty.** A strategy must be
   independently profitable after costs, but promotion also requires low
   correlation with FVG and the other portfolio members.

### Current sample contamination

The FVG rulebook `v0.3.4`–`v0.3.7` iterations were all selected on 2025 H1
(`docs/HANDOFF.md` §7). That window is therefore **in-sample** for FVG and must
not be used to judge new FVG variants as out-of-sample. New strategies use the
default splits below; FVG itself needs a fresh validation window (e.g.
2022–2024 plus 2025 H2/2026, with the final holdout untouched until promotion).

---

## 2. Proposed strategy portfolio

Prioritise mechanically definable families with distinct drivers. Target 3–5
strategies including FVG.

| Family | Mechanical sketch | Edge hypothesis | Priority |
|---|---|---|---|
| **FVG intraday structure** (existing) | HTF FVG tap + LTF MSS/FVG trigger, fixed RR | Liquidity/structure continuation | Core (in validation) |
| **Time-series momentum** (`tsmom`) | Daily/H4 breakout or sign of past return; volatility-scaled position; fixed holding/rebalance | Risk premia, herding, slow information diffusion | P1 |
| **Opening-range breakout** (`orb`) | Session opening range; break of range high/low; stop opposite side; fixed RR or session exit | Intraday volatility/liquidity around session opens | P1 |
| **Post-news drift/fade** (`postnews`) | Event study around CPI/NFP/FOMC; then M1/M5 continuation or fade rule | Under/overreaction, order-flow imbalance | P1 (screen) |
| **Short-horizon mean reversion** (`meanrev`) | Z-score vs VWAP/EMA; exit on revert; volatility filter | Liquidity provision, overreaction | P2 |
| **Cross-sectional momentum** (`xsmom`) | Rank currencies/assets by past return or rate differential; long top/short bottom | Currency factor momentum / carry | P2 (needs multi-asset data) |
| **Cross-pair relative value** (`pairs`) | Spread z-score on related pairs (e.g. EURGBP vs components) | Temporary mispricing / mean-reverting spread | P3 |
| **Carry / funding** (`carry`) | Hold high-yield vs low-yield currencies; periodic rebalance | Interest-rate differential risk premium | P3 (swap modelling risk) |

**Avoid starting with:** market-making/arbitrage/HFT, grid/martingale systems,
indicator mashups with no rationale, strategies requiring DOM/L2 or sub-second
fills, and complex ML as a first pass. Add ML only as a filter on a simple
baseline that already works.

---

## 3. Data splits

Default for new strategies (MT5 server-time dates; 5 years available
2022–2026):

| Split | Window | Use |
|---|---|---|
| Development | 2022-01-01 .. 2023-12-31 | Signal discovery, parameter exploration |
| Validation | 2024-01-01 .. 2025-12-31 | Walk-forward / OOS checks, robustness |
| Holdout | 2026-01-01 .. 2026-12-26 | Untouched until final promotion review |

- Rolling walk-forward folds are preferred over a single split; keep the final
  holdout untouched.
- For FVG, 2025 H1 is in-sample; treat it accordingly. Reserve a clean window
  for final FVG validation.
- Correlated assets (the 7 FX pairs share USD/risk factors) are **not**
  independent samples. Cluster bootstrap/t-stats by day or symbol group.
- Record data snapshot, bar coverage and cost assumptions with every result.

Data export:

```bash
scripts/export_research_data.py   # bars -> data/research/bars/, news -> data/research/news/
```

The export script compiles and runs `src/mql5/ResearchBarExport.mq5` headlessly
through the local MT5/Wine terminal. Bars carry both `time_server` and `time_ny`
(converted with the broker server offset + EU DST), so intraday session rules
use NY wall-clock time directly.

---

## 4. Pipeline stages and gates

### Stage 0 — Hypothesis canvas
Complete `research/specs/TEMPLATE.md`: universe, data, exact mechanical signal,
entry/exit/sizing, cost budget, expected frequency, edge hypothesis, failure
modes, pre-registered splits and kill criteria. Add a row to
`research/registry.csv`.

### Stage 1 — Cheap Python signal screen
Using exported bars and `scripts/research/common.py`:

- event study / forward-return buckets by signal strength;
- monotonicity: stronger signal should give better forward return;
- consistency across symbols, splits and regimes;
- **randomised-entry / permutation null**: compare against randomly timed
  trades matched for session, count, holding period and direction balance;
- execution delay and cost sensitivity;
- no lookahead: decisions on closed bars, execution at next bar open / next
  session.

Reject ideas that only work with perfect fills, a single subperiod, or a single
symbol.

### Stage 2 — Prototype EA + Strategy Tester
Implement the frozen spec as a separate strategy module/EA (do not add branches
to `FVGEngine.mq5`). Reuse shared `src/mql5/fvg/` utilities (`Bars`, `NyTime`,
`Sessions`, `Risk`, `Log`, `TradeLog`, `Execution`, `News`). Requirements:

- candidate and trade logging from day one;
- coarse `1 minute OHLC` sweeps for discovery, then `Every tick based on real
  ticks` for finalists;
- walk-forward / OOS validation, parameter plateau (not a sharp peak);
- stress tests: spread ×1.5–2, slippage, one-bar delayed entry, parameter
  perturbation;
- bootstrap confidence intervals on expectancy (cluster by day/symbol) and
  multiple-testing correction (deflated Sharpe / trial count / PBO);
- cost-adjusted PF, expectancy in `R`, Sharpe/Sortino, max DD, Calmar,
  MAE/MFE, best-trade/day dependency, per-symbol and per-year breakdown.

### Stage 3 — Frozen demo forward test
Freeze code, config, parameters and version/hash. Run on demo alongside FVG in
its own risk bucket/account (FVG's account-wide 1-slot and daily limits must
not entangle strategies). Pre-register test length and minimum trade count
(e.g. intraday FX: 3–6 months **or** 50–100 closed trades, whichever is later;
low-frequency strategies: 6–12 months). During the test:

- no rule/parameter changes — a change resets the forward clock;
- daily reconciliation of expected signal price vs fill, spread, slippage,
  rejection and missed-signal rate;
- compare forward expectancy/drawdown to the backtest distribution using a
  pre-registered acceptance band and sequential test (do not stop on the first
  lucky/unlucky week);
- keep an operational kill switch for execution/broker failures.

### Stage 4 — Promotion review and monitoring
All gates in §5 must pass for a small allocation. Monitor rolling expectancy,
profit factor, drawdown and execution drift (control charts/CUSUM); revalidate
periodically; log every change. Any failure archives the strategy with the
reason — do not re-tune on the same holdout.

---

## 5. Promotion criteria (default gates)

All metrics are **net of realistic costs**. These are starting gates; adjust
for trade frequency and pre-register before the test.

| Gate | Suggested standard |
|---|---|
| **Statistical significance** | Cost-adjusted expectancy > 0 with bootstrap lower confidence bound > 0 (or Monte Carlo 5th-percentile expectancy > 0); t-stat > ~2 after clustering by day/symbol; deflated Sharpe passes after counting trials. Typically ≥200 closed backtest trades across multiple symbols/regimes and ≥50–100 forward trades (frequency-dependent). |
| **Profitability / risk** | Net profit factor ≥ ~1.25–1.3; annualised Sharpe ≥ ~0.7–1.0 standalone (or clear portfolio contribution); max DD ≤ ~15–20% at intended risk; Calmar ≥ ~0.5; removing the best 5% of trades/days leaves expectancy positive. |
| **Robustness** | OOS/walk-forward expectancy ≥ ~60–70% of in-sample; positive in a majority of folds/years/symbols; neighbouring parameters remain positive; survives 1.5–2× cost stress, one-bar delay and slippage; alternative broker/data source behaves similarly. |
| **Distinctness / portfolio fit** | Daily P&L correlation with FVG and existing strategies low (roughly <0.3, or clearly diversifying); combined portfolio Sharpe improves and max DD stays within budget; independent risk allocation; capacity fits the account; no conflict with one-position/daily-limit mechanics. |
| **Operational quality** | Demo-forward execution parity within tolerance; restart recovery clean; unattended operation; complete logs/alerts; reproducible code/config and reviewable diff. |

### Kill criteria (pre-register)

Archive a strategy with a written reason if it fails a hard gate at its current
stage, if forward expectancy falls below the pre-registered lower band after
the minimum sample, if drawdown/drift exceeds the pre-registered limit, or if
execution parity fails. Revisit only with a genuinely new hypothesis and new
data.

---

## 6. Tooling layout

- `research/registry.csv` — strategy/experiment registry (never delete rows).
- `research/specs/` — hypothesis canvases: `TEMPLATE.md`, `tsmom_v0.md`,
  `orb_v0.md`.
- `src/mql5/ResearchBarExport.mq5` — bar export script (server + NY times).
- `scripts/export_research_data.py` — headless compile/run/download wrapper.
- `scripts/research/common.py` — stdlib-only data loading, stats, bootstrap,
  trade simulator, null tests.
- `scripts/research/study_tsmom.py` — time-series momentum screen.
- `scripts/research/study_orb.py` — opening-range breakout screen.
- `scripts/research/study_post_news.py` — post-news event study.
- `scripts/research/study_meanrev.py` — D1 mean-reversion screen.
- `scripts/research/study_xsmom.py` — D1 cross-sectional currency momentum screen.
- `scripts/research/study_pairs.py` — D1 cross-pair relative-value screen.
- `scripts/research/study_carry.py` — policy-rate carry screen.
- `scripts/research/study_dwfvg.py` — D1/W1 FVG + M15/M5 continuation screen.
- `scripts/research/diagnose_dwfvg.py` — feature diagnostics on dwfvg trade log.
- `scripts/export_policy_rates.py` — BIS daily policy-rate export for carry research.
- `scripts/analyze_trade_log.py` — strategy-agnostic EA trade-log analysis
  (shared `event=CLOSE` schema: expectancy + bootstrap CI, PF, DD, splits,
  symbols, exit reasons, best-5% trimmed mean).
- Outputs: `data/research/<study>/report.md`, `summary.csv`, `*.json`
  (gitignored local outputs).

Initial study results and decisions are recorded in
`research/studies/` and `research/registry.csv`: tsmom-v0, orb-v0, meanrev-v0,
xsmom-v0, pairs-v0 and dwfvg-v0 were screened out; postnews-v0 and carry-v0 were
parked. Those screens are local-data diagnostics, not promotion decisions.

### Command examples

```bash
scripts/export_research_data.py --symbols EURUSD,GBPUSD,USDCAD,USDJPY,USDCHF,NZDUSD,AUDUSD \
  --timeframes D1,H4,H1,M5 --from-date 2022.01.01 --to-date 2026.12.26

python3 scripts/research/study_tsmom.py --timeframe D1
python3 scripts/research/study_tsmom.py --timeframe H4 --lookbacks 30,60,120,240
python3 scripts/research/study_orb.py --session ny --or-minutes 60 --rr 2.0
python3 scripts/research/study_orb.py --session london --or-minutes 60 --rr 2.0
python3 scripts/research/study_post_news.py
```

Research screens are **not** promotion decisions. A positive screen only earns
the right to a frozen MQL5 prototype and Strategy Tester validation.
