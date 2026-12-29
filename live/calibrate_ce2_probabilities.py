#!/usr/bin/env python3
"""Fit Platt calibration for the frozen FX CE-2 all8e reversal model.

Reads the frozen PV-1b model read-only and the local 2020-2026 CE-2 event
study CSV, then fits a 2-parameter Platt map on 2024-2025 validation rows and
checks it on 2026 legacy rows. Writes live/models/ce2_calibration.json.

No 2027+ lockbox data is read or modified.
"""
from __future__ import annotations

import csv
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from storm_radar.ce2 import load_frozen_ce2  # noqa: E402
from storm_radar.mathstats import (  # noqa: E402
    auc_score,
    brier,
    clip,
    fit_platt,
    logloss,
)


def main() -> int:
    frozen_path = ROOT / "research/pv/PV1B_FROZEN_MODELS.json"
    events_path = ROOT / "data/research/ce/ce2/ce2_events.csv.gz"
    out_path = ROOT / "live/models/ce2_calibration.json"
    model = load_frozen_ce2(frozen_path, "CE2_M1_ce1_all8e")
    if model is None:
        raise SystemExit("frozen CE-2 model not found")
    names = model["features"]
    means = model["means"]
    sds = model["sds"]
    coef = model["coef_features"]
    intercept = float(model.get("intercept", 0.0))

    by_period: dict[str, list[tuple[float, int]]] = {"val": [], "legacy": []}
    with gzip.open(events_path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if int(float(row.get("valid_8e", "0"))) != 1:
                continue
            per = row.get("period")
            if per not in by_period:
                continue
            s = intercept
            for j, fn in enumerate(names):
                v = float(row.get(fn) or 0.0)
                sd = sds[j] if j < len(sds) and sds[j] else 1.0
                s += coef[j] * (v - means[j]) / sd
            tt = float(row["tt_M1"]) if row["tt_M1"] not in ("", None) else -1.0
            y = 1 if 0 < tt <= 240 else 0
            by_period[per].append((s, y))

    val = by_period["val"]
    legacy = by_period["legacy"]
    val_s = [x[0] for x in val]
    val_y = [x[1] for x in val]
    a, b = fit_platt(val_s, val_y)
    if not (b > 0):
        raise SystemExit("Platt fit failed (non-positive slope)")

    def metrics(rows):
        s = [x[0] for x in rows]
        y = [x[1] for x in rows]
        raw = [clip(v, 0.0, 1.0) for v in s]
        cal = [1.0 / (1.0 + pow(2.718281828459045, -(a + b * v))) for v in s]
        return {
            "n": len(rows),
            "base_rate": round(sum(y) / len(y), 6),
            "auc": round(auc_score(y, raw), 6),
            "brier_raw": round(brier(y, raw), 6),
            "brier_calibrated": round(brier(y, cal), 6),
            "logloss_raw": round(logloss(y, raw), 6),
            "logloss_calibrated": round(logloss(y, cal), 6),
            "mean_raw_clipped": round(sum(raw) / len(raw), 6),
            "mean_calibrated": round(sum(cal) / len(cal), 6),
        }

    artifact = {
        "model_name": "CE2_M1_ce1_all8e",
        "method": "platt",
        "a": round(a, 8),
        "b": round(b, 8),
        "fit_period": "val (2024-2025 CE-2 valid_8e events)",
        "n_fit": len(val),
        "val_metrics": metrics(val),
        "legacy_check": metrics(legacy),
        "note": (
            "Calibrated probability = sigmoid(a + b * raw_OLS_score). Fit on "
            "2024-2025 CE-2 validation rows; check on 2026 legacy. Frozen "
            "PV-1b files are read-only and 2027+ lockbox data were not used."
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(artifact, indent=2, sort_keys=True), encoding="utf-8")
    print(json.dumps(artifact, indent=2, sort_keys=True))
    print(f"wrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
