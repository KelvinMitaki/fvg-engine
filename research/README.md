# Strategy Research Programme

This folder holds the strategy research registry, hypothesis specs and research
notes for strategies explored in parallel with the FVG engine. The full
methodology, pipeline stages, data splits and promotion gates live in
`docs/STRATEGY_RESEARCH.md`.

## Files

- `registry.csv` — every strategy idea, its status, data split and decision.
  Update a row whenever an experiment produces a result; never delete rows
  (archive with a decision instead).
- `specs/TEMPLATE.md` — one-page hypothesis canvas for a new strategy.
- `specs/tsmom_v0.md` — time-series momentum screen.
- `specs/orb_v0.md` — opening-range breakout screen.
- `studies/2026-12-26-initial-screens.md` — results/decisions of the first
  three screens (TSMOM, ORB, post-news).
- `studies/2026-12-26-meanrev-v0.md` — D1 mean-reversion screen results/decision.
- `studies/2026-12-26-xsmom-v0.md` — cross-sectional momentum screen results/decision.
- `studies/2026-12-26-pairs-v0.md` — cross-pair relative value screen results/decision.
- `studies/2026-12-26-carry-v0.md` — policy-rate carry screen results/decision.
- `studies/2026-12-26-dwfvg-v0.md` — daily/weekly FVG + LTF continuation screen results/decision.

## Local data and outputs

Research data and generated reports are local and gitignored:

- `data/research/bars/` — MT5-exported OHLCV CSVs (`scripts/export_research_data.py`).
- `data/research/news/` — calendar snapshot (`fvg_news.csv`).
- `data/research/<study>/` — study reports (`report.md`, `summary.csv`, JSON).

## Initial studies

```bash
scripts/export_research_data.py
python3 scripts/research/study_tsmom.py --timeframe D1
python3 scripts/research/study_orb.py
python3 scripts/research/study_post_news.py
python3 scripts/research/study_meanrev.py --grid
python3 scripts/research/study_xsmom.py --grid
python3 scripts/research/study_pairs.py --grid
scripts/export_policy_rates.py
python3 scripts/research/study_carry.py --grid
python3 scripts/research/study_dwfvg.py
python3 scripts/research/diagnose_dwfvg.py --trades data/research/dwfvg_primary/trades.csv
```

All research scripts use only the Python standard library, matching the rest of
`scripts/`.
