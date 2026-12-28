# STC-1 — Multi-market slow trend & carry evaluation (results)

Status: **completed — all four pre-registered primary specs FAILED the
pre-registered continuation gate**
Protocol: `research/stc/2026-12-28-STC-1-protocol.md` (frozen before results)
Script: `scripts/research/stc_eval.py`
Outputs: `data/research/stc/out/` (`stc1_report.md`, `stc1_results.csv`,
`stc1_yearly_returns.csv`, `stc1_contributions.csv`, `stc1_gates.csv`,
`stc1_sleeve_correlations.csv`, `stc1_xsmom_rank_ic.csv`)
No frozen PV-1b/archived files changed; no PnL/strategy promotion.

## 1. Primary specs (cost_mult=1; split Sharpe / annual return)

| Spec | Variant | Dev Sharpe (ret) | Val Sharpe (ret) | Legacy Sharpe (ret) | Gate |
|---|---|---:|---:|---:|---|
| STC-1A TSMOM ETF | L252 monthly | +0.498 (+3.9%) | −0.130 (−0.7%) | +0.331 (+2.4%) | FAILED (5/11) |
| STC-1B XSMOM ETF | L252 frac5 monthly | +0.318 (+4.5%) | +0.043 (+0.4%) | +0.231 (+2.4%) | FAILED (7/11) |
| STC-1C FX carry | legs2 monthly | +0.111 (+0.9%) | +0.349 (+1.4%) | +0.419 (+1.4%) | FAILED (9/11) |
| STC-1D Combined | invvol VT10 cap2 | +0.529 (+5.1%) | +0.221 (+1.6%) | +0.354 (+2.9%) | FAILED (10/13) |

At 2× cost stress:
- TSMOM val Sharpe −0.251 / legacy +0.235.
- XSMOM val −0.016 / legacy +0.180.
- FX carry val +0.348 / legacy +0.416 (survives cost stress).
- Combined val +0.122 / legacy +0.281.
At 4× cost stress, FX carry remains +0.345 val/+0.409 legacy; TSMOM/XSMOM/combined val become negative.

## 2. Gate failure reasons (from `stc1_gates.csv`)

- **STC-1A TSMOM:** val negative at cost 1× and 2×; val/legacy asset-class
  concentration >50% (legacy equities 60% of contribution). Legacy positive
  but val fails. Futures continuous secondary all 4 variants negative val
  (mean val Sharpe −0.255; roll-unadjusted; no primary claim).
- **STC-1B XSMOM:** val positive at 1× but negative at 2× cost; WF years
  positive only 9/18 (50% < 60% threshold); val asset-class concentration
  check fails. Rank IC: dev +0.099, val −0.018, legacy +0.081.
- **STC-1C FX carry:** passes val/legacy returns, Sharpe and 2× cost stress
  (and 15/18 WF years positive), but fails the pre-registered concentration
  gate: val NZD contributes ~68% of aggregate contribution, legacy JPY >100%
  due offsetting other currencies. Low vol (~3.4–4.0% val/legacy) and weak dev
  Sharpe (+0.11). Not promoted; gate cannot be relaxed post hoc.
- **STC-1D combined:** positive val/legacy and survives 2× cost, but val
  contribution is ~90% FX carry (concentration fail) and combined Sharpe does
  not beat the best sleeve (FX carry val .349 vs combined .221; legacy .419 vs
  .354). Equal-weight/trend-only neighborhoods do not change the conclusion.

## 3. Full-grid observations (not promoted)

- TSMOM L126/L63 had positive val Sharpe (+.224/+.088) but weaker legacy
  (+.009/+.097); L252 was negative val; futures secondary all negative val.
- XSMOM L126 variants had positive val and legacy Sharpe (.20–.48 val,
  .15–.42 legacy) but the pre-registered primary L252/frac5 did not clear the
  gate, and rank IC was not stable across splits; these are exploratory cells.
- FX carry all legs1/2 monthly/weekly variants positive val/legacy (Sharpe
  .09–.50), consistent with the carry premium, but concentration and low
  dev/Sharpe prevent promotion.
- Bond carry proxy secondary: val Sharpe +.088, legacy ~0, dev negative —
  no evidence.
- Sleeve correlations (daily net, val/legacy): TSMOM-XSMOM .576/.647;
  FX carry vs trend ~−.012/+.049 (val) and −.047/+.082 (legacy) — carry is
  nearly uncorrelated with trend, consistent with diversification potential,
  but the pre-registered combined gate still failed.

## 4. Decision

All pre-registered primary STC-1 gates **FAILED**. Archive/reject these
specifications as promotion candidates; no post-hoc asset/sleeve selection
rescue. Retain full-grid results; any revisit requires a newly pre-registered
hypothesis (e.g. a genuinely diversified multi-asset carry specification with
commodity term-structure data and independent risk sizing) on a new sample,
not relaxation of this gate. Limitations: ETF vendor data/survivorship bias;
unadjusted futures rolls excluded from primary; policy-rate carry proxy and
limited bond-carry proxy; combined common-date alignment and 5 bps reallocation
cost approximation; research evaluation only, no execution/PnL promotion.
