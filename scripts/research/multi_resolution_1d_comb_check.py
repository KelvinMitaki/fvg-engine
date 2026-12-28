#!/usr/bin/env python3
"""Focused check: combined HAR+wavelet (+quadratic) for next-1d RV.

Reuses MR-5 ablation data builder. Verifies the large next-1d wavelet gain with
per-symbol dev-fit val/holdout and expanding walk-forward 2022-2026.
"""
from __future__ import annotations

import math
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR
import multi_resolution_quadratic_ablation as QA


def fit_predict(train, test, target, fn):
    ytr = [r[target] for r in train]
    means, sds, coef = HAR.fit_ols([fn(r) for r in train], ytr)
    cm = sum(ytr) / len(ytr)
    pred = [HAR.predict_ols(fn(r), means, sds, coef) for r in test]
    return pred, cm


def mets(rows, target, pred, cm):
    y = [r[target] for r in rows]
    sq = [(y[i] - pred[i]) ** 2 for i in range(len(rows))]
    mse = sum(sq) / len(sq)
    const = sum((v - cm) ** 2 for v in y) / len(y)
    day_sq = defaultdict(list)
    for i, r in enumerate(rows):
        day_sq[r["day"]].append(sq[i])
    return {"n": len(rows), "mse": mse, "r2": 1.0 - mse / const if const > 0 else 0.0,
            "day_sq": day_sq}


def main() -> int:
    t0 = time.time()
    by_sym = QA.load_panel(CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    rows_by_sym = QA.build_combined_rows(by_sym, 8)
    all_rows = [r for s in sorted(rows_by_sym) for r in rows_by_sym[s]]
    out_dir = CM.OUT_ROOT / "multi_resolution_mr5/ablation"
    target = "y_lrv1d"
    models = {
        "HAR": QA.make_feats(),
        "HAR+quad": QA.make_feats(term_names=tuple(QA.QUAD_NAMES)),
        "HAR+wave": QA.make_feats(wave=True),
        "HAR+quad+wave": QA.make_feats(term_names=tuple(QA.QUAD_NAMES), wave=True),
    }
    # per-symbol dev-fit val/holdout
    bysym = []
    for sym in sorted(rows_by_sym):
        rs = rows_by_sym[sym]
        dev = [r for r in rs if r["split"] == "dev"]
        for split in ("val", "holdout"):
            te = [r for r in rs if r["split"] == split]
            r2s = {}
            for mn, fn in models.items():
                pred, cm = fit_predict(dev, te, target, fn)
                r2s[mn] = mets(te, target, pred, cm)["r2"]
            bysym.append({
                "symbol": sym, "split": split,
                "har_r2": r2s["HAR"], "quad_r2": r2s["HAR+quad"],
                "wave_r2": r2s["HAR+wave"], "quad_wave_r2": r2s["HAR+quad+wave"],
                "delta_wave": r2s["HAR+wave"] - r2s["HAR"],
                "delta_quad_wave": r2s["HAR+quad+wave"] - r2s["HAR"],
                "delta_quad_wave_vs_wave": r2s["HAR+quad+wave"] - r2s["HAR+wave"],
            })
    CM.write_csv(out_dir / "combo1d_bysym.csv", bysym)
    print(f"bysym done {time.time()-t0:.1f}s", flush=True)
    # expanding WF
    wf_rows = []
    day_sq = defaultdict(lambda: defaultdict(list))
    for y in range(2022, 2027):
        train = [r for r in all_rows if (r["day"] // 10000) < y]
        test = [r for r in all_rows if (r["day"] // 10000) == y]
        for mn, fn in models.items():
            pred, cm = fit_predict(train, test, target, fn)
            m = mets(test, target, pred, cm)
            wf_rows.append({"target": target, "year": y, "model": mn,
                            "n": len(test), "mse": m["mse"], "r2": m["r2"]})
            for d, vals in m["day_sq"].items():
                day_sq[mn][d].extend(vals)
        print(f"WF {y} done {time.time()-t0:.1f}s", flush=True)
    CM.write_csv(out_dir / "combo1d_walkforward.csv", wf_rows)
    # pooled comparisons
    comp = []
    for a, b in (("HAR+wave", "HAR"), ("HAR+quad+wave", "HAR"),
                 ("HAR+quad+wave", "HAR+wave"), ("HAR+quad", "HAR")):
        dm = QA.day_dm(day_sq[a], day_sq[b])
        comp.append({"target": target, "model_a": a, "model_b": b, **dm})
    CM.write_csv(out_dir / "combo1d_wf_compare.csv", comp)

    rep = [
        "# Focused check — next-1d RV: HAR+wavelet (+quadratic)",
        "",
        f"- Combined stride-8 rows={len(all_rows)} (same as MR-5 ablation); dev 2020-2023; val; holdout 2026.",
        "",
        "## Per-symbol ΔR2 (dev-fit)",
        "",
        "| split | metric | symbols >0 | min | median | max |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for split in ("val", "holdout"):
        for col in ("delta_wave", "delta_quad_wave", "delta_quad_wave_vs_wave"):
            vals = sorted(r[col] for r in bysym if r["split"] == split)
            pos = sum(1 for v in vals if v > 0)
            rep.append(f"| {split} | {col} | {pos}/{len(vals)} | {vals[0]:.5f} "
                       f"| {vals[len(vals)//2]:.5f} | {vals[-1]:.5f} |")
    rep.extend([
        "",
        "## Expanding WF R2",
        "",
        "| year | HAR | HAR+quad | HAR+wave | HAR+quad+wave |",
        "|---:|---:|---:|---:|---:|",
    ])
    by = {(r["year"], r["model"]): r["r2"] for r in wf_rows}
    for y in range(2022, 2027):
        rep.append(
            f"| {y} | {by[(y,'HAR')]:.5f} | {by[(y,'HAR+quad')]:.5f} "
            f"| {by[(y,'HAR+wave')]:.5f} | {by[(y,'HAR+quad+wave')]:.5f} |"
        )
    rep.extend([
        "",
        "## Pooled WF DM",
        "",
        "| model A | model B | DM t | p | days |",
        "|---|---|---:|---:|---:|",
    ])
    for r in comp:
        rep.append(f"| {r['model_a']} | {r['model_b']} | {r['dm_t']:.2f} "
                   f"| {r['dm_p']:.4g} | {r['dm_days']} |")
    (out_dir / "combo1d_check.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'combo1d_check.md'} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
