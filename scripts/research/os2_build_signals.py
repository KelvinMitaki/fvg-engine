#!/usr/bin/env python3
"""OS-2 — frozen OS-1 overshoot model predictions for limit-order execution.

For FX7 CE-2 events and NQ FUT-1 events (OS-1 target sample: valid_8e=1,
valid path>=240, 2020-2026), fit the frozen OS-1 all8e OLS model on
log1p(MFE_60_R60):
  - dev-fit model (2020-2023) predictions for all rows (used for dev/val/legacy);
  - expanding yearly WF refits 2022-2026 predictions for each test year
    (training years < test year, causal).
Predicted overshoot magnitude expm1(pred_log) is stored raw; OS-2 clips it at
[0.1, 2.0] R60 when constructing the model limit price.

Outputs:
  data/research/overshoot/os2_signals_FX.csv.gz
  data/research/overshoot/os2_signals_NQ.csv.gz
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
from os1_analyze import (
    FX_FEATS, NQ_FEATS, load_targets, load_features, quantile_cut,
)
from pp2c_analyze import fit_ols_cols, predict_ols_cols


def process_market(market, targets_path, events_path, feats, out_path, d):
    rows = load_targets(targets_path)
    N = len(rows)
    cols, seen = load_features(events_path, feats, [r["event_id"] for r in rows])
    y = [math.log1p(max(0.0, float(r["mfe_60_r60"]))) if r["mfe_60_r60"] != ""
         else float("nan") for r in rows]
    periods = [r["period"] for r in rows]
    years = [int(float(r["year"])) for r in rows]
    idx_dev = [i for i in range(N) if periods[i] == "dev"]
    idx_all = [i for i in range(N) if math.isfinite(y[i])]
    means, sds, coef = fit_ols_cols(cols, feats, y, idx_dev)
    pf = predict_ols_cols(cols, feats, means, sds, coef, list(range(N)))
    pw = [float("nan")] * N
    for yr in range(2022, 2027):
        tr = [i for i in idx_all if years[i] < yr]
        te = [i for i in range(N) if years[i] == yr and math.isfinite(y[i])]
        if len(tr) < 500 or not te:
            continue
        m2, s2, c2 = fit_ols_cols(cols, feats, y, tr)
        p = predict_ols_cols(cols, feats, m2, s2, c2, te)
        for i, v in zip(te, p):
            pw[i] = v
        print(f"[{market}] WF {yr} train={len(tr)} test={len(te)} "
              f"elapsed={time.time()-t0:.1f}s", flush=True)
    fields = ["event_id", "market", "pair", "event_key", "side", "period",
              "year", "level_type", "level_family", "r60_bps", "depth_r60",
              "pred_log_fixed", "pred_mfe_fixed", "pred_log_wf", "pred_mfe_wf",
              "mfe60_r60"]
    with gzip.open(out_path, "wt", newline="", encoding="utf-8", compresslevel=6) as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for i, r in enumerate(rows):
            lf = pf[i]
            lw = pw[i]
            mf = math.expm1(max(0.0, lf)) if math.isfinite(lf) else ""
            mw = math.expm1(max(0.0, lw)) if math.isfinite(lw) else ""
            w.writerow({
                "event_id": r["event_id"], "market": market,
                "pair": r.get("pair", market),
                "event_key": int(float(r["event_key"])),
                "side": int(float(r["side"])),
                "period": r["period"], "year": int(float(r["year"])),
                "level_type": r["level_type"],
                "level_family": r.get("level_family", ""),
                "r60_bps": r["r60_bps"], "depth_r60": r["depth_r60"],
                "pred_log_fixed": round(lf, 8) if math.isfinite(lf) else "",
                "pred_mfe_fixed": round(mf, 6) if mf != "" else "",
                "pred_log_wf": round(lw, 8) if math.isfinite(lw) else "",
                "pred_mfe_wf": round(mw, 6) if mw != "" else "",
                "mfe60_r60": r["mfe_60_r60"],
            })
    dev_pf = [pf[i] for i in idx_dev]
    dev_mf = [math.expm1(max(0.0, pf[i])) for i in idx_dev]
    print(f"[{market}] rows={N} features_seen={seen} dev={len(idx_dev)} "
          f"dev pred_mfe p10/p50/p90="
          f"{quantile_cut(sorted(dev_mf),.1):.3f}/"
          f"{quantile_cut(sorted(dev_mf),.5):.3f}/"
          f"{quantile_cut(sorted(dev_mf),.9):.3f} -> {out_path}",
          flush=True)


def main() -> int:
    global t0
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=CM.OUT_ROOT / "overshoot")
    args = ap.parse_args()
    d = args.data_dir; d.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    process_market("FX", d / "os1_targets_FX.csv.gz",
                   CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz",
                   FX_FEATS, d / "os2_signals_FX.csv.gz", d)
    process_market("NQ", d / "os1_targets_NQ.csv.gz",
                   CM.OUT_ROOT / "futures/events_ce2_NQ.csv.gz",
                   NQ_FEATS, d / "os2_signals_NQ.csv.gz", d)
    print(f"Wrote OS-2 signals elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
