#!/usr/bin/env python3
"""PV-1b (v2) — freeze CE-2 M1 models for the 2027+ lockbox.

Preserves v1 frozen models and adds six CE-2 M1 rev240 OLS models fit on the
full 2020-2026 CE-2 common valid_8e sample. No 2027+ data.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import sys
import time
from array import array
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import ce1_build_features as C1
import ce2_build_features as C2
from pp2c_analyze import fit_ols_cols

CE1_BASE = C1.BASELINE_FEATS + C1.SEASONAL_FEATS + C1.ECON_FEATS + \
    C1.MARKET_FEATS + C1.PEN_FEATS
ARMS = [
    ("CE2_M1_ce1", CE1_BASE),
    ("CE2_M1_ce1_har", CE1_BASE + C2.HAR_FEATS),
    ("CE2_M1_ce1_wave", CE1_BASE + C2.WAVE_FEATS),
    ("CE2_M1_ce1_quad", CE1_BASE + C2.HAR_FEATS + C2.QUAD_FEATS),
    ("CE2_M1_ce1_hmm", CE1_BASE + C2.HMM_FEATS),
    ("CE2_M1_ce1_all8e", CE1_BASE + C2.ALL_8E_FEATS),
]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--v1-models", type=Path,
                    default=CM.ROOT / "research/pv/PV1_FROZEN_MODELS.json")
    ap.add_argument("--ce2", type=Path,
                    default=CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz")
    ap.add_argument("--out", type=Path,
                    default=CM.ROOT / "research/pv/PV1B_FROZEN_MODELS.json")
    args = ap.parse_args()
    t0 = time.time()
    all_feats = CE1_BASE + C2.ALL_8E_FEATS
    cols = {f: array("d") for f in all_feats}
    y = array("b")
    n_total = 0; n_valid = 0
    with gzip.open(args.ce2, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            n_total += 1
            if int(float(row.get("valid_8e", "0"))) != 1:
                continue
            n_valid += 1
            tt = float(row["tt_M1"]) if row["tt_M1"] not in ("", None) else -1.0
            y.append(1 if 0 < tt <= 240 else 0)
            for ft in all_feats:
                v = row.get(ft, "")
                cols[ft].append(float(v) if v not in ("", None) else 0.0)
    idx = list(range(n_valid))
    print(f"loaded ce2 total={n_total} valid_8e={n_valid} in {time.time()-t0:.1f}s",
          flush=True)
    v1 = json.loads(args.v1_models.read_text(encoding="utf-8"))
    models = dict(v1.get("models", {}))
    for name, feats in ARMS:
        means, sds, coef = fit_ols_cols(cols, feats, y, idx)
        pos = sum(y)
        models[name] = {
            "dataset": "ce2_events.csv.gz (valid_8e=1 common sample)",
            "target": "rev240_M1 (future primary reversal R60_1.0 by 240m at M1)",
            "n_fit": n_valid, "positive_rate": pos / n_valid,
            "features": list(feats),
            "means": [round(v, 10) for v in means],
            "sds": [round(v, 10) for v in sds],
            "coef": [round(v, 10) for v in coef],
            "intercept": round(coef[-1], 10) if coef else float("nan"),
        }
        print(f"fitted {name} features={len(feats)} elapsed={time.time()-t0:.1f}s",
              flush=True)
    obj = {
        "protocol": "PV-1b",
        "version": 2,
        "parent": "PV-1",
        "frozen_date": "2026-12-27",
        "note": ("v2 lockbox model set: v1 models preserved plus six CE-2 M1 "
                 "models fit on full 2020-2026 CE-2 valid_8e common sample; no "
                 "2027+ data used. Standardization: (x-mean)/sd; intercept in "
                 "coef[-1]."),
        "models": models,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(obj, indent=2, sort_keys=True), encoding="utf-8")
    print(f"Wrote {args.out} models={len(models)} elapsed={time.time()-t0:.1f}s",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
