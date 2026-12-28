#!/usr/bin/env python3
"""CH-1 post-hoc synthetic control (not part of pre-registered 40-test family).

Checks the CH-1 RQA/D2/LLE + IAAFT pipeline on:
  - white noise / AR(1) (IAAFT should yield z ~0)
  - GARCH(1,1) returns and trailing-60 vol-standardized GARCH returns
    (residual volatility clustering should mimic RQA/D2/LLE deviations).
Outputs data/research/chaos/ch1_synthetic_control.csv/.md.
"""
from __future__ import annotations

import math
import random
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import ch1_l1 as CH

OUT = Path(__file__).resolve().parents[2] / "data/research/chaos"


def run_series(name, arr, start=1000, step=3000, nblocks=6, seed=123):
    blocks = []
    for k in range(nblocks):
        st = start + k * step
        if st + CH.N <= len(arr):
            blocks.append(arr[st:st + CH.N])
    res = {m: [] for m in CH.METRICS}
    for bi, b in enumerate(blocks):
        if any(not math.isfinite(v) for v in b):
            continue
        obs = CH.compute_metrics(b)
        if obs is None:
            continue
        rng = random.Random(seed + bi)
        surs = {m: [] for m in CH.METRICS}
        for _ in range(CH.R_SURR):
            sx = CH.iaaft(b, rng)
            mm = CH.compute_metrics(sx)
            if mm:
                for m in CH.METRICS:
                    surs[m].append(mm[m])
        for m in CH.METRICS:
            vals = [s for s in surs[m] if math.isfinite(s)]
            if len(vals) >= 5 and math.isfinite(obs[m]):
                mu = sum(vals) / len(vals)
                sd = statistics.stdev(vals) if len(vals) >= 2 else 1e-12
                if sd <= 1e-12:
                    sd = 1e-12
                res[m].append((obs[m] - mu) / sd)
    return {"series": name, "n_blocks": len(blocks),
            **{m: (sum(v) / len(v) if v else float("nan"))
               for m, v in res.items()}}


def main() -> int:
    rng = random.Random(7)
    n = 30000
    omega, alpha, beta = 0.02, 0.08, 0.88
    r = []; sig2 = 1.0
    for t in range(n):
        sig2 = omega + alpha * (r[-1] ** 2 if r else 1.0) + beta * sig2
        r.append(math.sqrt(sig2) * rng.gauss(0, 1))
    x = []; prev = 0.0
    for t in range(n):
        prev = 0.5 * prev + rng.gauss(0, 1); x.append(prev)
    rows = []
    rows.append(run_series("AR1_raw", x))
    rows.append(run_series("AR1_volstd", CH.make_volstd(x)))
    rows.append(run_series("GARCH_raw", r))
    rows.append(run_series("GARCH_volstd", CH.make_volstd(r)))
    import csv
    with (OUT / "ch1_synthetic_control.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["series", "n_blocks"] + CH.METRICS)
        w.writeheader()
        for row in rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) and math.isfinite(v) else "")
                        for k, v in row.items()})
    lines = ["# CH-1 post-hoc synthetic control (not pre-registered)", "",
             "Mean block z (observed vs 19 IAAFT surrogates) for AR(1) and GARCH(1,1), raw and trailing-60 vol-standardized.", "",
             "| series | n_blocks | " + " | ".join(CH.METRICS) + " |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        lines.append(f"| {row['series']} | {row['n_blocks']} | " +
                     " | ".join(f"{row[m]:.2f}" if math.isfinite(row[m]) else ""
                                for m in CH.METRICS) + " |")
    lines += ["", "Interpretation: AR(1) yields z~0 (IAAFT preserves linear ACF); GARCH, including after trailing-60 vol standardization, reproduces the main CH-1 signature (RR/DET positive, D2 negative; LLE small/mixed). This indicates the CH-1 volstd RQA/D2 deviations are consistent with residual nonlinear volatility clustering, not proof of low-dimensional deterministic chaos.", ""]
    (OUT / "ch1_synthetic_control.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
