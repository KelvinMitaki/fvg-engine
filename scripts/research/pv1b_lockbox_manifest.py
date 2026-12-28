#!/usr/bin/env python3
"""PV-1b (v2) — generate or verify the amended lockbox SHA256 manifest.

Usage:
  python3 scripts/research/pv1b_lockbox_manifest.py            # write manifest
  python3 scripts/research/pv1b_lockbox_manifest.py --verify   # verify manifest
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

FROZEN_FILES = [
    # protocols / registries / manifests
    ("docs/RESEARCH_PROGRAMME.md", "protocol"),
    ("docs/PV1_LOCKBOX_PROTOCOL.md", "protocol_v1"),
    ("docs/PV1B_LOCKBOX_PROTOCOL.md", "protocol_v2"),
    ("research/pv/registry.csv", "registry"),
    ("research/pv/PV1_FROZEN_MODELS.json", "frozen_models_v1"),
    ("research/pv/PV1B_FROZEN_MODELS.json", "frozen_models_v2"),
    ("research/pv/PV1_LOCKBOX_MANIFEST.csv", "manifest_v1_historical"),
    ("research/rl/registry.csv", "registry"),
    ("research/pp/registry.csv", "registry"),
    ("research/ce/registry.csv", "registry"),
    ("research/multiresolution/registry.csv", "registry"),
    # notes
    ("research/pv/2026-12-27-PV-1.md", "note"),
    ("research/pv/2026-12-27-PV-1b.md", "note"),
    ("research/rl/2026-12-27-RL-1.md", "note"),
    ("research/rl/2026-12-27-RL-2A.md", "note"),
    ("research/rl/2026-12-27-RL-2B.md", "note"),
    ("research/pp/2026-12-27-PP-2.md", "note"),
    ("research/pp/2026-12-27-PP-2C.md", "note"),
    ("research/pp/2026-12-27-PP-2D.md", "note"),
    ("research/ce/2026-12-27-CE-1.md", "note"),
    ("research/ce/2026-12-27-CE-2.md", "note"),
    # scripts
    ("scripts/research/common.py", "script"),
    ("scripts/research/multi_resolution_har.py", "script"),
    ("scripts/research/multi_resolution_wavelet.py", "script"),
    ("scripts/research/multi_resolution_hmm.py", "script"),
    ("scripts/research/multi_resolution_quadratic_ablation.py", "script"),
    ("scripts/research/rl1_build_events.py", "script"),
    ("scripts/research/rl1_analyze.py", "script"),
    ("scripts/research/pp2_build_metrics.py", "script"),
    ("scripts/research/pp2_analyze.py", "script"),
    ("scripts/research/pp2c_build_features.py", "script"),
    ("scripts/research/pp2c_analyze.py", "script"),
    ("scripts/research/ce1_build_features.py", "script"),
    ("scripts/research/ce1_analyze.py", "script"),
    ("scripts/research/ce2_build_features.py", "script"),
    ("scripts/research/ce2_analyze.py", "script"),
    ("scripts/research/pp2d_build_metrics.py", "script"),
    ("scripts/research/pp2d_analyze.py", "script"),
    ("scripts/research/rl2a_build_events.py", "script"),
    ("scripts/research/rl2a_analyze.py", "script"),
    ("scripts/research/rl2b_build_events.py", "script"),
    ("scripts/research/rl2b_analyze.py", "script"),
    ("scripts/research/pv1_validation.py", "script"),
    ("scripts/research/pv1_freeze_models.py", "script"),
    ("scripts/research/pv1_lockbox_manifest.py", "script"),
    ("scripts/research/pv1b_freeze_models.py", "script"),
    ("scripts/research/pv1b_lockbox_manifest.py", "script"),
    # frozen derived datasets
    ("data/research/rl/rl1/events.csv.gz", "data"),
    ("data/research/pp/pp2c/pp2c_snap30.csv.gz", "data"),
    ("data/research/ce/ce1/ce1_events.csv.gz", "data"),
    ("data/research/ce/ce2/ce2_events.csv.gz", "data"),
    ("data/research/rl/rl2a/events_close_0.csv.gz", "data"),
    ("data/research/rl/rl2a/events_close_2bps.csv.gz", "data"),
    ("data/research/rl/rl2a/events_close_5bps.csv.gz", "data"),
    ("data/research/rl/rl2a/events_close_1atr.csv.gz", "data"),
    ("data/research/rl/rl2b/events.csv.gz", "data"),
    ("data/research/pv/pv1/pv1_calibration.csv", "calibration_output"),
    ("data/research/pv/pv1/pv1_calibration_report.md", "calibration_output"),
]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1 << 20)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest", type=Path,
                    default=CM.ROOT / "research/pv/PV1B_LOCKBOX_MANIFEST.csv")
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if args.verify:
        if not args.manifest.exists():
            print("manifest missing", args.manifest)
            return 1
        bad = 0; missing = 0; checked = 0
        with args.manifest.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                p = CM.ROOT / row["path"]
                if not p.exists():
                    print(f"MISSING {row['path']}")
                    missing += 1
                    continue
                checked += 1
                if sha256(p) != row["sha256"]:
                    print(f"HASH MISMATCH {row['path']}")
                    bad += 1
        print(f"verified files={checked} missing={missing} mismatch={bad}")
        return 1 if (bad or missing) else 0
    rows = []
    for rel, role in FROZEN_FILES:
        p = CM.ROOT / rel
        if not p.exists():
            rows.append({"path": rel, "role": role, "exists": 0,
                         "bytes": 0, "sha256": ""})
            continue
        rows.append({"path": rel, "role": role, "exists": 1,
                     "bytes": p.stat().st_size, "sha256": sha256(p)})
    args.manifest.parent.mkdir(parents=True, exist_ok=True)
    CM.write_csv(args.manifest, rows,
                 fieldnames=["path", "role", "exists", "bytes", "sha256"])
    print(f"Wrote {args.manifest} files={len(rows)} "
          f"missing={sum(1 for r in rows if not r['exists'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
