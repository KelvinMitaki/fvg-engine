#!/usr/bin/env python3
"""MR-4 extension — per-symbol stability + expanding-year walk-forward HMMs.

Reuses `multi_resolution_hmm.py` data/HMM utilities. Two parts:

A. Per-symbol stability (dev-fit models): fit multi_vol, single_15m, single_1d
   on dev; causal filtered p(high-vol state); per-symbol AUC for next-1h and
   next-1d high-vol labels (val/holdout); per-symbol incremental ΔR2 of
   HAR+HMM vs HAR for next RV targets.

B. Expanding yearly walk-forward 2022-2026 for the same three HMMs:
   - HMMs refit each year on all prior rows (Baum-Welch EM), filtered causally
     through the full sequence with that year's parameters.
   - Regime classification: per-year and pooled AUC/Brier/logloss (logistic
     calibration fit on prior years only); compare multi_vol vs single_15m /
     single_1d vs threshold baseline.
   - Regression: OLS on prior years with current-year HMM probabilities;
     per-year R2 and pooled day-clustered DM for HAR vs HAR+HMM and multi vs
     single comparisons.

Usage:
  python3 scripts/research/multi_resolution_hmm_ext.py
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR
import multi_resolution_hmm as H

KEY_MODELS = ["multi_vol", "single_15m", "single_1d"]


def fit_model_on_rows(rows_by_sym, model_name, train_pred, max_iter=15):
    """Fit HMM on rows for symbols where train_pred(row) is True; return params."""
    spec = H.HMM_MODELS[model_name]
    fields = spec["fields"]; K = spec["K"]; d = len(fields)
    seqs = []
    for sym in sorted(rows_by_sym):
        seq = []
        for r in rows_by_sym[sym]:
            if train_pred(r):
                seq.append(tuple(r["z_" + f] for f in fields))
        if seq:
            seqs.append(seq)
    params = H.hmm_em_fit(seqs, K, d, max_iter=max_iter, tol=1e-5, verbose=False)
    return params


def attach_posteriors(rows_by_sym, model_name, params):
    spec = H.HMM_MODELS[model_name]
    fields = spec["fields"]; K = spec["K"]
    for sym in sorted(rows_by_sym):
        rows = rows_by_sym[sym]
        seq = [tuple(r["z_" + f] for f in fields) for r in rows]
        posts = H.hmm_filter(seq, params)
        for i, r in enumerate(rows):
            for k in range(K):
                r[f"p_{model_name}_{k}"] = posts[i][k]
            r[f"p_{model_name}_high"] = posts[i][K - 1]


def day_dm_from_sq(day_sq_a, day_sq_b):
    """Return DM stats for model a vs b using day-level mean squared errors.

    Positive t = a has lower day-level MSE than b (a better).
    """
    common = [d for d in day_sq_a if d in day_sq_b]
    if len(common) < 5:
        return None
    diffs = []
    for d in common:
        ma = sum(day_sq_a[d]) / len(day_sq_a[d])
        mb = sum(day_sq_b[d]) / len(day_sq_b[d])
        diffs.append(mb - ma)
    md = sum(diffs) / len(diffs)
    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
    tstat = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
    return {"dm_t": tstat, "dm_p": math.erfc(abs(tstat) / math.sqrt(2.0)),
            "dm_days": len(common), "mean_improve_day_mse": md}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr4")
    ap.add_argument("--stride", type=int, default=4)
    ap.add_argument("--skip-bysym", action="store_true")
    ap.add_argument("--skip-wf", action="store_true")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    by_sym = H.load_panel(args.panel)
    rows_by_sym = H.build_rows(by_sym, args.stride)
    rows_by_sym = H.standardize_and_labels(rows_by_sym)
    all_rows = [r for s in sorted(rows_by_sym) for r in rows_by_sym[s]]
    print(f"rows={len(all_rows)} ready in {time.time()-t0:.1f}s", flush=True)

    # ------------------------------------------------------------------
    # Part A — per-symbol stability with dev-fit models
    # ------------------------------------------------------------------
    bysym_cls_rows = []
    bysym_reg_rows = []
    if not args.skip_bysym:
        t1 = time.time()
        for mname in KEY_MODELS:
            params = fit_model_on_rows(rows_by_sym, mname,
                                       lambda r: r["split"] == "dev", max_iter=20)
            attach_posteriors(rows_by_sym, mname, params)
            print(f"[bysym] fitted {mname} in {time.time()-t1:.1f}s total", flush=True)
        # per-symbol classification AUC
        for label_key in ("reg_next1h", "reg_next1d"):
            for split in ("val", "holdout"):
                for mname in KEY_MODELS:
                    for sym in sorted(rows_by_sym):
                        ev = [r for r in rows_by_sym[sym] if r["split"] == split]
                        ys = [r[label_key] for r in ev]
                        ps = [r[f"p_{mname}_high"] for r in ev]
                        auc = H.auc_score(ys, ps)
                        bysym_cls_rows.append({
                            "label": label_key, "split": split, "model": mname,
                            "symbol": sym, "n": len(ev), "auc": auc,
                        })
        CM.write_csv(out_dir / "hmm_bysym_classification.csv", bysym_cls_rows)
        # per-symbol regression ΔR2 for vol targets
        vol_models = {
            "HAR": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"]),
            "HAR+multi_vol": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"],
                                         r["p_multi_vol_1"]),
            "HAR+single_15m": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"],
                                          r["p_single_15m_1"]),
            "HAR+single_1d": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"],
                                         r["p_single_1d_1"]),
        }
        for sym in sorted(rows_by_sym):
            rs = rows_by_sym[sym]
            dev = [r for r in rs if r["split"] == "dev"]
            for tkey in ("y_lrv15", "y_lrv1h", "y_lrv1d"):
                ydev = [r[tkey] for r in dev]
                cmean = sum(ydev) / len(ydev)
                fitted = {}
                for mn, fn in vol_models.items():
                    fitted[mn] = HAR.fit_ols([fn(r) for r in dev], ydev)
                for split in ("val", "holdout"):
                    ev = [r for r in rs if r["split"] == split]
                    yev = [r[tkey] for r in ev]
                    mse_const = sum((y - cmean) ** 2 for y in yev) / len(ev)
                    r2s = {}
                    for mn, fn in vol_models.items():
                        means, sds, coef = fitted[mn]
                        sq = [(r[tkey] - HAR.predict_ols(fn(r), means, sds, coef)) ** 2
                              for r in ev]
                        mse = sum(sq) / len(sq)
                        r2s[mn] = 1.0 - mse / mse_const if mse_const > 0 else 0.0
                    bysym_reg_rows.append({
                        "symbol": sym, "target": tkey, "split": split,
                        "har_r2": r2s["HAR"],
                        "multi_r2": r2s["HAR+multi_vol"],
                        "single15_r2": r2s["HAR+single_15m"],
                        "single1d_r2": r2s["HAR+single_1d"],
                        "delta_multi": r2s["HAR+multi_vol"] - r2s["HAR"],
                        "delta_single15": r2s["HAR+single_15m"] - r2s["HAR"],
                        "delta_single1d": r2s["HAR+single_1d"] - r2s["HAR"],
                    })
        CM.write_csv(out_dir / "hmm_bysym_regression.csv", bysym_reg_rows)
        print(f"[bysym] done in {time.time()-t1:.1f}s", flush=True)

    # ------------------------------------------------------------------
    # Part B — expanding yearly walk-forward 2022-2026
    # ------------------------------------------------------------------
    wf_year_cls = []
    wf_year_reg = []
    wf_cls_pooled = {}  # (label, model) -> {"ys": [...], "ps": [...]}
    wf_reg_day_sq = defaultdict(lambda: defaultdict(list))  # (target,model) -> day -> [sq...]
    wf_reg_sse = {}  # per-year aggregate maybe
    wf_class_models = KEY_MODELS + ["thr1d"]
    reg_models = ["HAR", "HAR+multi_vol", "HAR+single_15m", "HAR+single_1d"]
    wf_cls_pool_rows = []
    reg_comp_rows = []
    wf_specs = [
        ("y_lrv15", "rv_next15", "HAR"),
        ("y_lrv1h", "rv_next1h", "HAR"),
        ("y_lrv1d", "rv_next1d", "HAR"),
        ("y_ret15", "ret_next15", "HAR_ret"),
    ]
    if not args.skip_wf:
        for y in range(2022, 2027):
            ty = time.time()
            train_pred = lambda r, yy=y: (r["day"] // 10000) < yy
            test_rows = [r for r in all_rows if (r["day"] // 10000) == y]
            train_rows = [r for r in all_rows if (r["day"] // 10000) < y]
            if not test_rows or len(train_rows) < 1000:
                continue
            # fit HMMs on prior years and attach posteriors to all rows
            for mname in KEY_MODELS:
                params = fit_model_on_rows(rows_by_sym, mname, train_pred, max_iter=15)
                attach_posteriors(rows_by_sym, mname, params)
            # threshold baseline calibration per label on train
            for label_key in ("reg_next1h", "reg_next1d"):
                for tv in (0.0, 1.0):
                    sub = [r for r in train_rows if r["thr1d"] == tv]
                    rate = sum(r[label_key] for r in sub) / len(sub) if sub else 0.5
                    for r in all_rows:
                        if r["thr1d"] == tv:
                            r["wf_thr_prob_" + label_key] = rate
                # calibrate HMM p_high on training rows only (subsample) and score test rows
                for mname in KEY_MODELS + ["thr1d"]:
                    if mname == "thr1d":
                        pkey = "wf_thr_prob_" + label_key
                        cal_test = [r[pkey] for r in test_rows]
                        cal_train = None
                    else:
                        raw_key = f"p_{mname}_high"
                        tr_sub = train_rows[::4]
                        xs = []
                        ys = []
                        for r in tr_sub:
                            p = r[raw_key]
                            if p < 1e-6:
                                p = 1e-6
                            elif p > 1.0 - 1e-6:
                                p = 1.0 - 1e-6
                            xs.append(math.log(p / (1.0 - p)))
                            ys.append(r[label_key])
                        a, b = H.fit_logistic_1d(xs, ys, max_iter=15)
                        cal_test = [H.apply_logistic(a, b, r[raw_key]) for r in test_rows]
                    ys_test = [r[label_key] for r in test_rows]
                    key = (label_key, mname)
                    wf_cls_pooled.setdefault(key, {"ys": [], "ps": []})
                    wf_cls_pooled[key]["ys"].extend(ys_test)
                    wf_cls_pooled[key]["ps"].extend(cal_test)
                    # per-year metrics
                    ps = []
                    for p in cal_test:
                        if p < 1e-6:
                            p = 1e-6
                        elif p > 1.0 - 1e-6:
                            p = 1.0 - 1e-6
                        ps.append(p)
                    n = len(ys_test)
                    brier = sum((ps[i] - ys_test[i]) ** 2 for i in range(n)) / n
                    logloss = -sum(ys_test[i] * math.log(ps[i])
                                   + (1 - ys_test[i]) * math.log(1 - ps[i])
                                   for i in range(n)) / n
                    auc = H.auc_score(ys_test, ps)
                    wf_year_cls.append({
                        "label": label_key, "year": y, "model": mname,
                        "n": n, "auc": auc, "brier": brier, "logloss": logloss,
                    })
            # regression: fit OLS on train rows with current HMM posteriors
            for tkey, label, base_name in wf_specs:
                if tkey == "y_ret15":
                    model_defs = {
                        "HAR_ret": lambda r: (r["ret1"], r["ret15"], r["ret1h"], r["ret1d"]),
                        "HAR_ret+multi_vol": lambda r: (r["ret1"], r["ret15"], r["ret1h"],
                                                         r["ret1d"], r["p_multi_vol_1"]),
                    }
                    mnames = list(model_defs.keys())
                    base_key = "HAR_ret"
                else:
                    model_defs = {
                        "HAR": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"]),
                        "HAR+multi_vol": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"],
                                                     r["lrv1d"], r["p_multi_vol_1"]),
                        "HAR+single_15m": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"],
                                                      r["lrv1d"], r["p_single_15m_1"]),
                        "HAR+single_1d": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"],
                                                     r["lrv1d"], r["p_single_1d_1"]),
                    }
                    mnames = list(model_defs.keys())
                    base_key = "HAR"
                ytr = [r[tkey] for r in train_rows]
                cmean = sum(ytr) / len(ytr)
                yte = [r[tkey] for r in test_rows]
                mse_const = sum((v - cmean) ** 2 for v in yte) / len(yte)
                for mn in mnames:
                    fn = model_defs[mn]
                    means, sds, coef = HAR.fit_ols([fn(r) for r in train_rows], ytr)
                    sq = [(r[tkey] - HAR.predict_ols(fn(r), means, sds, coef)) ** 2
                          for r in test_rows]
                    mse = sum(sq) / len(sq)
                    mae = sum(abs(r[tkey] - HAR.predict_ols(fn(r), means, sds, coef))
                              for r in test_rows) / len(test_rows)
                    r2 = 1.0 - mse / mse_const if mse_const > 0 else 0.0
                    wf_year_reg.append({
                        "target": label, "year": y, "model": mn, "n": len(test_rows),
                        "mae": mae, "mse": mse, "r2": r2,
                    })
                    for i, r in enumerate(test_rows):
                        wf_reg_day_sq[(label, mn)][r["day"]].append(sq[i])
            print(f"[WF year {y}] done in {time.time()-ty:.1f}s", flush=True)

        CM.write_csv(out_dir / "hmm_wf_classification_yearly.csv", wf_year_cls)
        CM.write_csv(out_dir / "hmm_wf_regression_yearly.csv", wf_year_reg)

        # pooled classification metrics + comparisons
        wf_cls_pool_rows = []
        for (label_key, mname), d in sorted(wf_cls_pooled.items()):
            ys = d["ys"]; ps = d["ps"]
            n = len(ys)
            ps_c = []
            for p in ps:
                if p < 1e-6:
                    p = 1e-6
                elif p > 1 - 1e-6:
                    p = 1 - 1e-6
                ps_c.append(p)
            brier = sum((ps_c[i] - ys[i]) ** 2 for i in range(n)) / n
            logloss = -sum(ys[i] * math.log(ps_c[i]) + (1 - ys[i]) * math.log(1 - ps_c[i])
                           for i in range(n)) / n
            auc = H.auc_score(ys, ps_c)
            wf_cls_pool_rows.append({
                "label": label_key, "model": mname, "n": n,
                "auc": auc, "brier": brier, "logloss": logloss,
            })
        CM.write_csv(out_dir / "hmm_wf_classification_pooled.csv", wf_cls_pool_rows)

        # Regression pooled comparisons (day-cluster DM)
        reg_comp_rows = []
        targets = ["rv_next15", "rv_next1h", "rv_next1d", "ret_next15"]
        for label in targets:
            if label == "ret_next15":
                pairs = [("HAR_ret+multi_vol", "HAR_ret")]
            else:
                pairs = [
                    ("HAR+multi_vol", "HAR"),
                    ("HAR+single_15m", "HAR"),
                    ("HAR+single_1d", "HAR"),
                    ("HAR+multi_vol", "HAR+single_15m"),
                    ("HAR+multi_vol", "HAR+single_1d"),
                ]
            for a, b in pairs:
                da = wf_reg_day_sq.get((label, a))
                db = wf_reg_day_sq.get((label, b))
                if not da or not db:
                    continue
                dm = day_dm_from_sq(da, db)
                if dm:
                    reg_comp_rows.append({
                        "target": label, "model_a": a, "model_b": b,
                        **dm,
                    })
        CM.write_csv(out_dir / "hmm_wf_regression_pooled_comparisons.csv", reg_comp_rows)

    # ------------------------------------------------------------------
    # Report
    # ------------------------------------------------------------------
    rep = [
        "# MR-4 extension — per-symbol stability & expanding yearly walk-forward",
        "",
        f"- Rows={len(all_rows)}; stride={args.stride}; key models={KEY_MODELS}.",
        "- Part A: dev-fit HMMs, causal filtered posteriors, per-symbol AUC / ΔR².",
        "- Part B: expanding WF 2022-2026, HMM refit each year on prior rows; calibration on prior rows; OLS on prior rows.",
        "",
    ]
    if bysym_cls_rows:
        rep.extend([
            "## Per-symbol classification AUC (dev-fit models)",
            "",
            "| label | split | model | symbols | AUC min | AUC median | AUC max |",
            "|---|---|---|---:|---:|---:|---:|",
        ])
        keys = sorted({(r["label"], r["split"], r["model"]) for r in bysym_cls_rows})
        for label, split, mname in keys:
            vals = sorted(r["auc"] for r in bysym_cls_rows
                          if r["label"] == label and r["split"] == split and r["model"] == mname)
            rep.append(
                f"| {label} | {split} | {mname} | {len(vals)} "
                f"| {vals[0]:.4f} | {vals[len(vals)//2]:.4f} | {vals[-1]:.4f} |"
            )
    if bysym_reg_rows:
        rep.extend([
            "",
            "## Per-symbol ΔR2 vs HAR (dev-fit HMMs), val+holdout median/positive counts",
            "",
            "| target | split | model | symbols ΔR2>0 | ΔR2 min | ΔR2 median | ΔR2 max |",
            "|---|---|---|---:|---:|---:|---:|",
        ])
        for target in ("y_lrv15", "y_lrv1h", "y_lrv1d"):
            for split in ("val", "holdout"):
                for col, label in (("delta_multi", "HAR+multi_vol"),
                                   ("delta_single15", "HAR+single_15m"),
                                   ("delta_single1d", "HAR+single_1d")):
                    vals = sorted(r[col] for r in bysym_reg_rows
                                  if r["target"] == target and r["split"] == split)
                    if not vals:
                        continue
                    pos = sum(1 for v in vals if v > 0)
                    rep.append(
                        f"| {target} | {split} | {label} | {pos}/{len(vals)} "
                        f"| {vals[0]:.5f} | {vals[len(vals)//2]:.5f} | {vals[-1]:.5f} |"
                    )
    if wf_year_cls:
        rep.extend([
            "",
            "## Walk-forward classification (pooled 2022-2026)",
            "",
            "| label | model | n | AUC | Brier | LogLoss |",
            "|---|---|---:|---:|---:|---:|",
        ])
        for r in wf_cls_pool_rows:
            rep.append(
                f"| {r['label']} | {r['model']} | {r['n']} | {r['auc']:.4f} "
                f"| {r['brier']:.4f} | {r['logloss']:.4f} |"
            )
        rep.extend([
            "",
            "### WF classification by year (AUC)",
            "",
            "| label | model | 2022 | 2023 | 2024 | 2025 | 2026 |",
            "|---|---|---:|---:|---:|---:|---:|",
        ])
        for label in ("reg_next1h", "reg_next1d"):
            for mname in wf_class_models:
                xs = {r["year"]: r["auc"] for r in wf_year_cls
                      if r["label"] == label and r["model"] == mname}
                if not xs:
                    continue
                rep.append(
                    f"| {label} | {mname} | "
                    + " | ".join(f"{xs.get(y, float('nan')):.4f}" for y in range(2022, 2027))
                    + " |"
                )
    if wf_year_reg:
        rep.extend([
            "",
            "## Walk-forward regression R2 by year",
            "",
            "| target | model | 2022 | 2023 | 2024 | 2025 | 2026 |",
            "|---|---|---:|---:|---:|---:|---:|",
        ])
        mnames_order = ["HAR", "HAR+multi_vol", "HAR+single_15m", "HAR+single_1d",
                        "HAR_ret", "HAR_ret+multi_vol"]
        labels_order = ["rv_next15", "rv_next1h", "rv_next1d", "ret_next15"]
        for label in labels_order:
            for mname in mnames_order:
                xs = {r["year"]: r["r2"] for r in wf_year_reg
                      if r["target"] == label and r["model"] == mname}
                if not xs:
                    continue
                rep.append(
                    f"| {label} | {mname} | "
                    + " | ".join(f"{xs.get(y, float('nan')):.5f}" for y in range(2022, 2027))
                    + " |"
                )
        rep.extend([
            "",
            "## Walk-forward pooled regression comparisons (positive DM t = model A better)",
            "",
            "| target | model A | model B | ΔMSE day | DM t | p | days |",
            "|---|---|---|---:|---:|---:|---:|",
        ])
        for r in reg_comp_rows:
            rep.append(
                f"| {r['target']} | {r['model_a']} | {r['model_b']} "
                f"| {r['mean_improve_day_mse']:.6f} | {r['dm_t']:.2f} "
                f"| {r['dm_p']:.4g} | {r['dm_days']} |"
            )
    rep.append("")
    (out_dir / "extension_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'extension_report.md'} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
