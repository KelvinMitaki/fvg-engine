#!/usr/bin/env python3
"""MR-5 follow-up — verification of the quadratic nonlinear HAR baseline.

The predetermined HAR+quadratic baseline (squares + pairwise products of the
four log-vol features) showed a sizeable OOS gain in MR-5. This script verifies
it: dev-fit val/holdout, day-clustered DM vs HAR, per-symbol ΔR2, and expanding
yearly walk-forward 2022-2026. Also runs the same check on next-15m return as
a negative control.

Usage:
  python3 scripts/research/multi_resolution_quadratic_check.py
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
import multi_resolution_hmm as H

VOL_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d"]
RET_FEATS = ["ret1", "ret15", "ret1h", "ret1d"]


def base_tuple(r, feats):
    return tuple(r[f] for f in feats)


def quad_tuple(r, feats):
    xs = [r[f] for f in feats]
    out = list(xs)
    out.extend([x * x for x in xs])
    for i in range(len(xs)):
        for j in range(i + 1, len(xs)):
            out.append(xs[i] * xs[j])
    return tuple(out)


def fit_predict(train_rows, test_rows, target, feats, quad):
    ytr = [r[target] for r in train_rows]
    if quad:
        Xtr = [quad_tuple(r, feats) for r in train_rows]
    else:
        Xtr = [base_tuple(r, feats) for r in train_rows]
    means, sds, coef = HAR.fit_ols(Xtr, ytr)
    const_mean = sum(ytr) / len(ytr)
    preds = []
    for r in test_rows:
        x = quad_tuple(r, feats) if quad else base_tuple(r, feats)
        preds.append(HAR.predict_ols(x, means, sds, coef))
    return preds, const_mean


def eval_preds(rows, target, preds, const_mean):
    y = [r[target] for r in rows]
    sq = [(y[i] - preds[i]) ** 2 for i in range(len(rows))]
    mse = sum(sq) / len(sq)
    mae = sum(abs(y[i] - preds[i]) for i in range(len(rows))) / len(rows)
    mse_const = sum((v - const_mean) ** 2 for v in y) / len(y)
    r2 = 1.0 - mse / mse_const if mse_const > 0 else 0.0
    day_sq = defaultdict(list)
    for i, r in enumerate(rows):
        day_sq[r["day"]].append(sq[i])
    return {"n": len(rows), "mae": mae, "mse": mse, "r2": r2,
            "day_sq": day_sq}


def day_dm(a, b):
    common = [d for d in a if d in b]
    diffs = []
    for d in common:
        diffs.append(sum(b[d]) / len(b[d]) - sum(a[d]) / len(a[d]))
    md = sum(diffs) / len(diffs)
    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
    t = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
    return t, math.erfc(abs(t) / math.sqrt(2.0)), len(common)


def main() -> int:
    t0 = time.time()
    by_sym = H.load_panel(CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    rows_by_sym = H.build_rows(by_sym, 8)
    all_rows = [r for s in sorted(rows_by_sym) for r in rows_by_sym[s]]
    dev = [r for r in all_rows if r["split"] == "dev"]
    val = [r for r in all_rows if r["split"] == "val"]
    hold = [r for r in all_rows if r["split"] == "holdout"]
    print(f"rows={len(all_rows)} dev={len(dev)} val={len(val)} holdout={len(hold)} "
          f"({time.time()-t0:.1f}s)", flush=True)

    out_dir = CM.OUT_ROOT / "multi_resolution_mr5"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_rows = []
    for target, feats in (("y_lrv1h", VOL_FEATS), ("y_lrv15", VOL_FEATS),
                          ("y_lrv1d", VOL_FEATS), ("y_ret15", RET_FEATS)):
        for split_name, test_rows in (("val", val), ("holdout", hold)):
            p_base, cm = fit_predict(dev, test_rows, target, feats, False)
            p_quad, _ = fit_predict(dev, test_rows, target, feats, True)
            mb = eval_preds(test_rows, target, p_base, cm)
            mq = eval_preds(test_rows, target, p_quad, cm)
            t, pv, days = day_dm(mq["day_sq"], mb["day_sq"])
            out_rows.append({
                "target": target, "split": split_name, "n": len(test_rows),
                "base_r2": mb["r2"], "quad_r2": mq["r2"],
                "base_mse": mb["mse"], "quad_mse": mq["mse"],
                "mse_improve": mb["mse"] - mq["mse"],
                "dm_t": t, "dm_p": pv, "days": days,
                "scope": "dev_fit",
            })
            print(f"[{target} {split_name}] HAR R2={mb['r2']:.5f} quad R2={mq['r2']:.5f} "
                  f"DM t={t:.2f} p={pv:.4g}", flush=True)

    # per-symbol dev-fit val/holdout ΔR2 for vol targets
    bysym_rows = []
    for target in ("y_lrv1h", "y_lrv15"):
        for sym in sorted(rows_by_sym):
            rs = rows_by_sym[sym]
            d = [r for r in rs if r["split"] == "dev"]
            for split_name in ("val", "holdout"):
                te = [r for r in rs if r["split"] == split_name]
                p_base, cm = fit_predict(d, te, target, VOL_FEATS, False)
                p_quad, _ = fit_predict(d, te, target, VOL_FEATS, True)
                mb = eval_preds(te, target, p_base, cm)
                mq = eval_preds(te, target, p_quad, cm)
                bysym_rows.append({
                    "target": target, "split": split_name, "symbol": sym,
                    "base_r2": mb["r2"], "quad_r2": mq["r2"],
                    "delta_r2": mq["r2"] - mb["r2"],
                    "mse_improve": mb["mse"] - mq["mse"],
                })
    CM.write_csv(out_dir / "quadratic_bysym.csv", bysym_rows)

    # expanding yearly walk-forward 2022-2026
    wf_rows = []
    wf_day_sq = defaultdict(lambda: defaultdict(list))
    for target, feats in (("y_lrv1h", VOL_FEATS), ("y_lrv15", VOL_FEATS),
                          ("y_lrv1d", VOL_FEATS), ("y_ret15", RET_FEATS)):
        for y in range(2022, 2027):
            train = [r for r in all_rows if (r["day"] // 10000) < y]
            test = [r for r in all_rows if (r["day"] // 10000) == y]
            if not test:
                continue
            p_base, cm = fit_predict(train, test, target, feats, False)
            p_quad, _ = fit_predict(train, test, target, feats, True)
            mb = eval_preds(test, target, p_base, cm)
            mq = eval_preds(test, target, p_quad, cm)
            t, pv, days = day_dm(mq["day_sq"], mb["day_sq"])
            wf_rows.append({
                "target": target, "year": y, "n": len(test),
                "base_r2": mb["r2"], "quad_r2": mq["r2"],
                "mse_improve": mb["mse"] - mq["mse"],
                "dm_t": t, "dm_p": pv,
            })
            for d, v in mb["day_sq"].items():
                wf_day_sq[(target, "base")][d].extend(v)
            for d, v in mq["day_sq"].items():
                wf_day_sq[(target, "quad")][d].extend(v)
            print(f"[WF {target} {y}] HAR R2={mb['r2']:.5f} quad R2={mq['r2']:.5f} "
                  f"DM t={t:.2f}", flush=True)
    CM.write_csv(out_dir / "quadratic_walkforward.csv", wf_rows)

    wf_pool = []
    for target in ("y_lrv1h", "y_lrv15", "y_lrv1d", "y_ret15"):
        a = wf_day_sq.get((target, "quad")); b = wf_day_sq.get((target, "base"))
        if a and b:
            t, pv, days = day_dm(a, b)
            wf_pool.append({"target": target, "dm_t": t, "dm_p": pv, "days": days})
    CM.write_csv(out_dir / "quadratic_wf_pooled.csv", wf_pool)

    # report
    rep = [
        "# MR-5 follow-up — HAR+quadratic nonlinear baseline verification",
        "",
        f"- Data: same stride-8 MR-5 rows ({len(all_rows)}); HAR 4 log-vol features vs full quadratic (4 linear + 4 squares + 6 products = 14 features), OLS.",
        "- Dev fit 2020-2023; val 2024-2025; holdout 2026; expanding WF 2022-2026.",
        "",
        "## Dev-fit OOS",
        "",
        "| target | split | n | HAR R2 | HAR+quad R2 | ΔMSE | DM t | p | days |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in out_rows:
        rep.append(
            f"| {r['target']} | {r['split']} | {r['n']} | {r['base_r2']:.5f} "
            f"| {r['quad_r2']:.5f} | {r['mse_improve']:.6f} "
            f"| {r['dm_t']:.2f} | {r['dm_p']:.4g} | {r['days']} |"
        )
    rep.extend([
        "",
        "## Per-symbol ΔR2 (dev-fit)",
        "",
        "| target | split | symbols ΔR2>0 | ΔR2 min | ΔR2 median | ΔR2 max |",
        "|---|---|---|---:|---:|---:|---:|",
    ])
    for target in ("y_lrv1h", "y_lrv15"):
        for split in ("val", "holdout"):
            vals = sorted(r["delta_r2"] for r in bysym_rows
                          if r["target"] == target and r["split"] == split)
            pos = sum(1 for v in vals if v > 0)
            rep.append(
                f"| {target} | {split} | {pos}/{len(vals)} | {vals[0]:.5f} "
                f"| {vals[len(vals)//2]:.5f} | {vals[-1]:.5f} |"
            )
    rep.extend([
        "",
        "## Expanding walk-forward R2",
        "",
        "| target | year | HAR R2 | HAR+quad R2 | ΔMSE | DM t | p |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    for r in wf_rows:
        rep.append(
            f"| {r['target']} | {r['year']} | {r['base_r2']:.5f} | {r['quad_r2']:.5f} "
            f"| {r['mse_improve']:.6f} | {r['dm_t']:.2f} | {r['dm_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Pooled WF DM (quad vs HAR)",
        "",
        "| target | DM t | p | days |",
        "|---|---:|---:|---:|",
    ])
    for r in wf_pool:
        rep.append(f"| {r['target']} | {r['dm_t']:.2f} | {r['dm_p']:.4g} | {r['days']} |")
    (out_dir / "quadratic_check.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'quadratic_check.md'} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
