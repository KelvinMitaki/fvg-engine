#!/usr/bin/env python3
"""PV-1 — freeze Level 2 OLS model coefficients on 2020-2026 data.

Writes research/pv/PV1_FROZEN_MODELS.json for prospective 2027+ lockbox
evaluation. Models fitted only on frozen 2020-2026 datasets; no 2027+ data.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
import time
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import pp2c_build_features as P2C
import ce1_build_features as C1
from pp2c_analyze import fit_ols_cols


def load_pp2c_features(path, features):
    cols = {f: array("d") for f in features}
    y = array("b")
    n = 0
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            y.append(int(float(row["y_M1"])))
            for ft in features:
                v = row.get(ft, "")
                cols[ft].append(float(v) if v not in ("", None) else 0.0)
            n += 1
    idx = [i for i in range(n) if y[i] >= 0]
    return cols, y, idx, n


def load_ce1_features(path, features):
    cols = {f: array("d") for f in features}
    y = array("b")
    n = 0
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            tt = float(row["tt_M1"]) if row["tt_M1"] not in ("", None) else -1.0
            y.append(1 if 0 < tt <= 240 else 0)
            for ft in features:
                v = row.get(ft, "")
                cols[ft].append(float(v) if v not in ("", None) else 0.0)
            n += 1
    idx = [i for i in range(n) if y[i] >= 0]
    return cols, y, idx, n


def model_record(name, dataset, target, features, cols, y, idx):
    means, sds, coef = fit_ols_cols(cols, features, y, idx)
    pos = sum(y[i] for i in idx)
    return {
        "dataset": dataset, "target": target, "n_fit": len(idx),
        "positive_rate": pos / len(idx) if idx else float("nan"),
        "features": list(features),
        "means": [round(v, 10) for v in means],
        "sds": [round(v, 10) for v in sds],
        "coef": [round(v, 10) for v in coef],
        "intercept": round(coef[-1], 10) if coef else float("nan"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pp2c", type=Path,
                    default=CM.OUT_ROOT / "pp/pp2c/pp2c_snap30.csv.gz")
    ap.add_argument("--ce1", type=Path,
                    default=CM.OUT_ROOT / "ce/ce1/ce1_events.csv.gz")
    ap.add_argument("--out", type=Path,
                    default=CM.ROOT / "research/pv/PV1_FROZEN_MODELS.json")
    args = ap.parse_args()
    t0 = time.time()
    pp_feats_all = (P2C.BASE_FEATS + P2C.FINE_FEATS + P2C.COARSE_FEATS +
                    P2C.EARLY_PRICE_FEATS + P2C.EARLY_STRUCT_FEATS)
    ce_feats_all = (C1.BASELINE_FEATS + C1.SEASONAL_FEATS + C1.ECON_FEATS +
                    C1.MARKET_FEATS + C1.PEN_FEATS)
    pp_models = [
        ("PP2C_base_fine", P2C.BASE_FEATS + P2C.FINE_FEATS),
        ("PP2C_context_all", P2C.BASE_FEATS + P2C.FINE_FEATS + P2C.COARSE_FEATS),
        ("PP2C_context_all_early_price",
         P2C.BASE_FEATS + P2C.FINE_FEATS + P2C.COARSE_FEATS + P2C.EARLY_PRICE_FEATS),
        ("PP2C_context_all_early_price_structure",
         P2C.BASE_FEATS + P2C.FINE_FEATS + P2C.COARSE_FEATS +
         P2C.EARLY_PRICE_FEATS + P2C.EARLY_STRUCT_FEATS),
    ]
    ce_models = [
        ("CE1_context_all", C1.BASELINE_FEATS),
        ("CE1_context_all_all_ce",
         C1.BASELINE_FEATS + C1.SEASONAL_FEATS + C1.ECON_FEATS +
         C1.MARKET_FEATS + C1.PEN_FEATS),
    ]
    cols_pp, y_pp, idx_pp, n_pp = load_pp2c_features(args.pp2c, pp_feats_all)
    print(f"loaded PP2C rows={n_pp} eligible={len(idx_pp)} in {time.time()-t0:.1f}s",
          flush=True)
    cols_ce, y_ce, idx_ce, n_ce = load_ce1_features(args.ce1, ce_feats_all)
    print(f"loaded CE1 rows={n_ce} eligible={len(idx_ce)} in {time.time()-t0:.1f}s",
          flush=True)
    models = {}
    for name, feats in pp_models:
        models[name] = model_record(name, "pp2c_snap30.csv.gz", "y_M1",
                                    feats, cols_pp, y_pp, idx_pp)
        print(f"fitted {name} features={len(feats)} elapsed={time.time()-t0:.1f}s",
              flush=True)
    for name, feats in ce_models:
        models[name] = model_record(name, "ce1_events.csv.gz", "rev240_M1",
                                    feats, cols_ce, y_ce, idx_ce)
        print(f"fitted {name} features={len(feats)} elapsed={time.time()-t0:.1f}s",
              flush=True)
    obj = {
        "protocol": "PV-1",
        "frozen_date": "2026-12-27",
        "note": ("OLS linear-probability coefficients fit on full frozen "
                 "2020-2026 datasets; no 2027+ data used. Standardization: "
                 "(x-mean)/sd; intercept in coef[-1]. Evaluate frozen features "
                 "with these coefficients on 2027+ lockbox."),
        "models": models,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(obj, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Wrote {args.out} models={len(models)} elapsed={time.time()-t0:.1f}s",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
