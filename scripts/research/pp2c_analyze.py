#!/usr/bin/env python3
"""PP-2C analysis — incremental predictive value of multi-scale context and early structure.

Reads pp2c_snap{15,30,60}.csv.gz. Primary snapshot=30m, primary horizon=240m.
Targets: future primary reversal (R60_1.0) after snapshot and by 240m for
M1/H1/H4 labels. OLS linear-probability models; OOS dev2020-23 -> val2024-25
and legacy 2026; expanding yearly walk-forward 2022-2026 for M1 primary target.
Outputs model tables, incremental comparisons, WF, snapshot sensitivity and
pp2c_report.md.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import statistics
import sys
import time
from array import array
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR
import pp2c_build_features as B

MODEL_SPECS = [
    ("base", B.BASE_FEATS),
    ("base+fine", B.BASE_FEATS + B.FINE_FEATS),
    ("base+coarse", B.BASE_FEATS + B.COARSE_FEATS),
    ("context_all", B.BASE_FEATS + B.FINE_FEATS + B.COARSE_FEATS),
    ("context_all+early_price",
     B.BASE_FEATS + B.FINE_FEATS + B.COARSE_FEATS + B.EARLY_PRICE_FEATS),
    ("context_all+early_price+structure",
     B.BASE_FEATS + B.FINE_FEATS + B.COARSE_FEATS + B.EARLY_PRICE_FEATS
     + B.EARLY_STRUCT_FEATS),
]
COMPARISONS = [
    ("coarse_context_added", "context_all", "base+fine"),
    ("fine_context_added", "context_all", "base+coarse"),
    ("early_price_added", "context_all+early_price", "context_all"),
    ("early_structure_added", "context_all+early_price+structure",
     "context_all+early_price"),
]
TARGETS = ["y_M1", "y_H1", "y_H4"]


def auc_score(y, p):
    pairs = sorted(zip(p, y), key=lambda x: x[0])
    n_pos = sum(y)
    n_neg = len(y) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5
    rank_sum = 0.0
    i = 0; n = len(pairs); rank = 1
    while i < n:
        j = i + 1
        while j < n and pairs[j][0] == pairs[i][0]:
            j += 1
        avg = (rank + (rank + (j - i) - 1)) / 2.0
        for k in range(i, j):
            if pairs[k][1]:
                rank_sum += avg
        rank += j - i; i = j
    return (rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def bh_fdr(pvals):
    m = len(pvals)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvals[i])
    q = [1.0] * m; prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        val = min(prev, pvals[i] * m / rank)
        q[i] = val; prev = val
    return q


def load_snapshot(path):
    feature_names = B.BASE_FEATS + B.FINE_FEATS + B.COARSE_FEATS + \
        B.EARLY_PRICE_FEATS + B.EARLY_STRUCT_FEATS
    cols = {f: array("d") for f in feature_names}
    labels = {t: array("b") for t in TARGETS}
    event_key = array("q")
    pair_map = {}; pair_names = []
    per_map = {}; per_names = []
    pair_arr = array("h"); per_arr = array("h")
    n = 0
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            n += 1
            event_key.append(int(row["event_key"]))
            for fld, mp, names, arr, col in (
                ("pair", pair_map, pair_names, pair_arr, "pair"),
                ("period", per_map, per_names, per_arr, "period"),
            ):
                v = row[fld]
                idx = mp.get(v)
                if idx is None:
                    idx = len(names); mp[v] = idx; names.append(v)
                arr.append(idx)
            for f in feature_names:
                cols[f].append(float(row[f]) if row[f] != "" else 0.0)
            for t in TARGETS:
                v = int(row[t])
                labels[t].append(v)
    return {"n": n, "cols": cols, "labels": labels, "event_key": event_key,
            "pair": pair_arr, "period": per_arr, "pair_names": pair_names,
            "period_names": per_names}


def fit_ols_cols(cols, feat_names, y, idxs):
    p = len(feat_names)
    n = len(idxs)
    means = [0.0] * p; sds = [0.0] * p
    for j, f in enumerate(feat_names):
        c = cols[f]
        s = 0.0
        for i in idxs:
            s += c[i]
        m = s / n
        ss = 0.0
        for i in idxs:
            d = c[i] - m
            ss += d * d
        means[j] = m
        sds[j] = math.sqrt(ss / n) if ss > 0 else 1.0
    dim = p + 1
    A = [[0.0] * dim for _ in range(dim)]
    b = [0.0] * dim
    z = [0.0] * dim
    fcols = [cols[f] for f in feat_names]
    for i in idxs:
        yi = y[i]
        for j in range(p):
            z[j] = (fcols[j][i] - means[j]) / sds[j]
        z[p] = 1.0
        for r in range(dim):
            zr = z[r]
            b[r] += zr * yi
            Ar = A[r]
            for c in range(r, dim):
                Ar[c] += zr * z[c]
    for r in range(dim):
        for c in range(r):
            A[r][c] = A[c][r]
    coef = HAR.solve_linear(A, b)
    return means, sds, coef


def predict_ols_cols(cols, feat_names, means, sds, coef, idxs):
    p = len(feat_names)
    fcols = [cols[f] for f in feat_names]
    out = []
    for i in idxs:
        s = coef[p]
        for j in range(p):
            s += coef[j] * (fcols[j][i] - means[j]) / sds[j]
        out.append(s)
    return out


def metrics_binary(y, p):
    n = len(y)
    if n == 0:
        return {}
    brier = sum((y[i] - p[i]) ** 2 for i in range(n)) / n
    mae = sum(abs(y[i] - p[i]) for i in range(n)) / n
    mean_y = sum(y) / n
    denom = sum((v - mean_y) ** 2 for v in y) / n
    r2 = 1.0 - brier / denom if denom > 0 else 0.0
    auc = auc_score(y, p)
    return {"n": n, "base_rate": mean_y, "auc": auc, "brier": brier,
            "mae": mae, "r2": r2, "mse": brier}


def cluster_dm(sq_a, sq_b, cluster_ids):
    """Paired day/pair-day cluster DM on squared errors; positive = A better."""
    sums = {}; counts = {}
    for i in range(len(sq_a)):
        c = cluster_ids[i]
        sums[c] = sums.get(c, 0.0) + (sq_b[i] - sq_a[i])
        counts[c] = counts.get(c, 0) + 1
    vals = [sums[c] / counts[c] for c in sums]
    n = len(vals)
    if n < 2:
        return {"dm_t": 0.0, "dm_p": 1.0, "dm_days": n}
    mean = sum(vals) / n
    sd = (sum((v - mean) ** 2 for v in vals) / (n - 1)) ** 0.5
    t = mean / (sd / math.sqrt(n)) if sd > 0 else 0.0
    return {"dm_t": t, "dm_p": math.erfc(abs(t) / math.sqrt(2.0)),
            "dm_days": n, "mean_cluster_diff": mean}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", type=Path, default=CM.OUT_ROOT / "pp/pp2c")
    args = ap.parse_args()
    d = args.dir
    out_dir = d
    t0 = time.time()
    D = load_snapshot(d / "pp2c_snap30.csv.gz")
    print(f"loaded snap30 N={D['n']} in {time.time()-t0:.1f}s", flush=True)
    cols = D["cols"]; labels = D["labels"]; pair = D["pair"]
    period = D["period"]; pnames = D["period_names"]; event_key = D["event_key"]
    N = D["n"]
    # year array from event_key local day ordinal
    date_cache = {}
    year = array("h")
    for i in range(N):
        do = int(event_key[i]) // 1440
        yv = date_cache.get(do)
        if yv is None:
            dt = date.fromordinal(do); yv = dt.year; date_cache[do] = yv
        year.append(yv)
    # cluster ids pair + day
    cluster_map = {}
    clusters = array("i")
    for i in range(N):
        key = (pair[i], int(event_key[i]) // 1440)
        cid = cluster_map.get(key)
        if cid is None:
            cid = len(cluster_map); cluster_map[key] = cid
        clusters.append(cid)

    per_index = {name: idx for idx, name in enumerate(pnames)}
    dev_mask = [period[i] == per_index.get("dev", -1) for i in range(N)]
    val_mask = [period[i] == per_index.get("val", -1) for i in range(N)]
    legacy_mask = [period[i] == per_index.get("legacy", -1) for i in range(N)]

    model_rows = []
    comp_rows = []
    # fixed dev -> val/legacy for all targets
    for target in TARGETS:
        y_all = labels[target]
        idx_dev = [i for i in range(N) if dev_mask[i] and y_all[i] >= 0]
        idx_val = [i for i in range(N) if val_mask[i] and y_all[i] >= 0]
        idx_leg = [i for i in range(N) if legacy_mask[i] and y_all[i] >= 0]
        y_dev = {i: y_all[i] for i in idx_dev}
        # fit models
        preds = {}
        for mname, feats in MODEL_SPECS:
            means, sds, coef = fit_ols_cols(cols, feats, y_all, idx_dev)
            pv = predict_ols_cols(cols, feats, means, sds, coef, idx_val)
            pl = predict_ols_cols(cols, feats, means, sds, coef, idx_leg)
            preds[mname] = {"val": pv, "legacy": pl}
        for split, idx_eval in (("val", idx_val), ("legacy", idx_leg)):
            y_eval = [y_all[i] for i in idx_eval]
            cl_eval = [clusters[i] for i in idx_eval]
            for mname, _ in MODEL_SPECS:
                pr = preds[mname][split]
                m = metrics_binary(y_eval, pr)
                model_rows.append({"target": target, "snapshot": 30,
                                   "split": split, "model": mname, **m})
            for cname, a, b in COMPARISONS:
                pa = preds[a][split]; pb = preds[b][split]
                ma = metrics_binary(y_eval, pa); mb = metrics_binary(y_eval, pb)
                sqa = [(y_eval[k] - pa[k]) ** 2 for k in range(len(y_eval))]
                sqb = [(y_eval[k] - pb[k]) ** 2 for k in range(len(y_eval))]
                dm = cluster_dm(sqa, sqb, cl_eval)
                comp_rows.append({
                    "target": target, "snapshot": 30, "split": split,
                    "comparison": cname, "model_a": a, "model_b": b,
                    "n": len(y_eval),
                    "auc_a": ma["auc"], "auc_b": mb["auc"],
                    "delta_auc": ma["auc"] - mb["auc"],
                    "brier_a": ma["brier"], "brier_b": mb["brier"],
                    "delta_brier": mb["brier"] - ma["brier"],
                    "mse_improve": mb["brier"] - ma["brier"],
                    **dm,
                })
        print(f"[fixed {target}] done {time.time()-t0:.1f}s", flush=True)
    # BH q within primary family (M1 val, 4 comparisons) and full
    prim_idx = [k for k, r in enumerate(comp_rows)
                if r["target"] == "y_M1" and r["split"] == "val"]
    qprim = bh_fdr([comp_rows[k]["dm_p"] for k in prim_idx])
    for k, q in zip(prim_idx, qprim):
        comp_rows[k]["q_primary_val_family"] = q
    qall = bh_fdr([r["dm_p"] for r in comp_rows])
    for r, q in zip(comp_rows, qall):
        r["q_exploratory_all"] = q
    CM.write_csv(out_dir / "pp2c_model_results_snap30.csv", model_rows)
    CM.write_csv(out_dir / "pp2c_incremental_comparisons_snap30.csv", comp_rows)

    # expanding yearly walk-forward for primary target y_M1, key models
    wf_models = ["base+fine", "context_all", "context_all+early_price",
                 "context_all+early_price+structure"]
    model_map = dict(MODEL_SPECS)
    y_m1 = labels["y_M1"]
    eligible = [i for i in range(N) if y_m1[i] >= 0]
    wf_year_rows = []
    pooled_y = []; pooled = {m: [] for m in wf_models}; pooled_cl = []
    for yr in range(2022, 2027):
        tr = [i for i in eligible if year[i] < yr]
        te = [i for i in eligible if year[i] == yr]
        if len(tr) < 1000 or len(te) < 100:
            continue
        yte = [y_m1[i] for i in te]
        for mname in wf_models:
            feats = model_map[mname]
            means, sds, coef = fit_ols_cols(cols, feats, y_m1, tr)
            p = predict_ols_cols(cols, feats, means, sds, coef, te)
            m = metrics_binary(yte, p)
            wf_year_rows.append({"target": "y_M1", "snapshot": 30, "year": yr,
                                 "model": mname, **m})
            if mname == "base+fine":
                pooled_y.extend(yte)
                pooled_cl.extend([clusters[i] for i in te])
            pooled[mname].extend(p)
        print(f"[wf year {yr}] n_test={len(te)} done {time.time()-t0:.1f}s", flush=True)
    wf_comp_rows = []
    for cname, a, b in COMPARISONS:
        if a not in pooled or b not in pooled:
            continue
        ma = metrics_binary(pooled_y, pooled[a]); mb = metrics_binary(pooled_y, pooled[b])
        sqa = [(pooled_y[k] - pooled[a][k]) ** 2 for k in range(len(pooled_y))]
        sqb = [(pooled_y[k] - pooled[b][k]) ** 2 for k in range(len(pooled_y))]
        dm = cluster_dm(sqa, sqb, pooled_cl)
        wf_comp_rows.append({
            "target": "y_M1", "snapshot": 30, "split": "expanding_wf_2022_2026",
            "comparison": cname, "model_a": a, "model_b": b,
            "n": len(pooled_y), "auc_a": ma["auc"], "auc_b": mb["auc"],
            "delta_auc": ma["auc"] - mb["auc"],
            "brier_a": ma["brier"], "brier_b": mb["brier"],
            "delta_brier": mb["brier"] - ma["brier"],
            "mse_improve": mb["brier"] - ma["brier"], **dm,
        })
    CM.write_csv(out_dir / "pp2c_wf_yearly_snap30.csv", wf_year_rows)
    CM.write_csv(out_dir / "pp2c_wf_comparisons_snap30.csv", wf_comp_rows)

    # snapshot sensitivity 15 and 60 for primary target y_M1 key models
    snap_rows = []
    for snap in (15, 60):
        Ds = load_snapshot(d / f"pp2c_snap{snap}.csv.gz")
        cols_s = Ds["cols"]; y_s = Ds["labels"]["y_M1"]
        per_s = Ds["period"]; pnames_s = Ds["period_names"]
        per_idx_s = {n: i for i, n in enumerate(pnames_s)}
        dev_s = [i for i in range(Ds["n"]) if per_s[i] == per_idx_s.get("dev", -1) and y_s[i] >= 0]
        val_s = [i for i in range(Ds["n"]) if per_s[i] == per_idx_s.get("val", -1) and y_s[i] >= 0]
        leg_s = [i for i in range(Ds["n"]) if per_s[i] == per_idx_s.get("legacy", -1) and y_s[i] >= 0]
        preds_s = {}
        for mname in wf_models:
            feats = model_map[mname]
            means, sds, coef = fit_ols_cols(cols_s, feats, y_s, dev_s)
            preds_s[mname] = {
                "val": predict_ols_cols(cols_s, feats, means, sds, coef, val_s),
                "legacy": predict_ols_cols(cols_s, feats, means, sds, coef, leg_s),
            }
        for split, idx_eval in (("val", val_s), ("legacy", leg_s)):
            ye = [y_s[i] for i in idx_eval]
            for cname, a, b in (("coarse_context_added", "context_all", "base+fine"),
                                ("early_structure_added",
                                 "context_all+early_price+structure",
                                 "context_all+early_price")):
                pa = preds_s[a][split]; pb = preds_s[b][split]
                ma = metrics_binary(ye, pa); mb = metrics_binary(ye, pb)
                sqa = [(ye[k] - pa[k]) ** 2 for k in range(len(ye))]
                sqb = [(ye[k] - pb[k]) ** 2 for k in range(len(ye))]
                cl_s = [Ds["pair"][i] for i in idx_eval]  # rough; use pair clusters? better event day:
                # build cluster ids from event_key in Ds
                cmap = {}; cl = []
                for i in idx_eval:
                    ck = (Ds["pair"][i], int(Ds["event_key"][i]) // 1440)
                    cid = cmap.get(ck)
                    if cid is None:
                        cid = len(cmap); cmap[ck] = cid
                    cl.append(cid)
                dm = cluster_dm(sqa, sqb, cl)
                snap_rows.append({
                    "target": "y_M1", "snapshot": snap, "split": split,
                    "comparison": cname, "model_a": a, "model_b": b,
                    "n": len(ye), "auc_a": ma["auc"], "auc_b": mb["auc"],
                    "delta_auc": ma["auc"] - mb["auc"],
                    "brier_a": ma["brier"], "brier_b": mb["brier"],
                    "delta_brier": mb["brier"] - ma["brier"], **dm,
                })
        print(f"[snapshot {snap}] done {time.time()-t0:.1f}s", flush=True)
    CM.write_csv(out_dir / "pp2c_snapshot_sensitivity.csv", snap_rows)

    # report
    def fnum(x, nd=4):
        if x is None or (isinstance(x, float) and not math.isfinite(x)):
            return ""
        return f"{x:.{nd}f}"
    mtab = {(r["target"], r["split"], r["model"]): r for r in model_rows}
    ctab = {(r["target"], r["split"], r["comparison"]): r for r in comp_rows}
    rep = [
        "# PP-2C — Causal pre-event context & early path structure for reversal prediction",
        "",
        f"- Data: RL-1 frozen events, valid 240m path={N} rows; snapshot 30m; targets future primary reversal R60_1.0 after snapshot by 240m (M1/H1/H4).",
        "- Feature sets: base (15); +fine pre-context W=5/15 (6); +coarse W=60/240 (6); context_all (27); +early price path (8); +early DC-leg structure (9).",
        "- Models: OLS linear-probability models; dev 2020-2023 fit; val 2024-2025 and legacy 2026; expanding yearly WF 2022-2026 for M1 target. Cluster-robust pair-day DM on squared error; BH q primary family M1 val 4 comparisons; full exploratory q in CSV.",
        "",
        "## 1. Model OOS performance (snapshot 30m)",
        "",
        "| target | split | model | n | base rate | AUC | Brier | R2 |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ]
    for target in TARGETS:
        for split in ("val", "legacy"):
            for mname, _ in MODEL_SPECS:
                r = mtab.get((target, split, mname))
                if r:
                    rep.append(f"| {target} | {split} | {mname} | {r['n']} | {fnum(r['base_rate'])} "
                               f"| {fnum(r['auc'])} | {fnum(r['brier'])} | {fnum(r['r2'])} |")
    rep.extend([
        "",
        "## 2. Incremental comparisons (positive ΔAUC/ΔBrier improvement = model A better)",
        "",
        "| target | split | comparison | n | AUC A | AUC B | ΔAUC | Brier A | Brier B | ΔBrier | DM t | p | q |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in comp_rows:
        q = r.get("q_primary_val_family", r.get("q_exploratory_all"))
        rep.append(
            f"| {r['target']} | {r['split']} | {r['comparison']} | {r['n']} "
            f"| {fnum(r['auc_a'])} | {fnum(r['auc_b'])} | {fnum(r['delta_auc'])} "
            f"| {fnum(r['brier_a'])} | {fnum(r['brier_b'])} | {fnum(r['delta_brier'])} "
            f"| {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} | {fnum(q,4)} |"
        )
    rep.extend([
        "",
        "## 3. Expanding yearly walk-forward (M1 target, 2022-2026)",
        "",
        "| year | model | n | AUC | Brier | R2 |",
        "|---:|---|---:|---:|---:|---:|",
    ])
    for r in wf_year_rows:
        rep.append(f"| {r['year']} | {r['model']} | {r['n']} | {fnum(r['auc'])} "
                   f"| {fnum(r['brier'])} | {fnum(r['r2'])} |")
    rep.extend([
        "",
        "### WF pooled comparisons",
        "",
        "| comparison | n | AUC A | AUC B | ΔAUC | Brier A | Brier B | ΔBrier | DM t | p |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in wf_comp_rows:
        rep.append(
            f"| {r['comparison']} | {r['n']} | {fnum(r['auc_a'])} | {fnum(r['auc_b'])} "
            f"| {fnum(r['delta_auc'])} | {fnum(r['brier_a'])} | {fnum(r['brier_b'])} "
            f"| {fnum(r['delta_brier'])} | {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} |"
        )
    rep.extend([
        "",
        "## 4. Snapshot sensitivity (M1 target, snapshots 15/30/60m)",
        "",
        "| snapshot | split | comparison | n | AUC A | AUC B | ΔAUC | ΔBrier | DM t | p |",
        "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    # include primary snapshot30 rows for comparison
    for r in comp_rows:
        if r["target"] == "y_M1" and r["comparison"] in ("coarse_context_added", "early_structure_added"):
            rep.append(f"| 30 | {r['split']} | {r['comparison']} | {r['n']} "
                       f"| {fnum(r['auc_a'])} | {fnum(r['auc_b'])} | {fnum(r['delta_auc'])} "
                       f"| {fnum(r['delta_brier'])} | {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} |")
    for r in snap_rows:
        rep.append(f"| {r['snapshot']} | {r['split']} | {r['comparison']} | {r['n']} "
                   f"| {fnum(r['auc_a'])} | {fnum(r['auc_b'])} | {fnum(r['delta_auc'])} "
                   f"| {fnum(r['delta_brier'])} | {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} |")
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- Features and labels strictly causal at snapshot: features use only pre-event bars and post-event bars 1..snapshot; labels use future PP-2 reversal times after snapshot to 240m; events already reversed by snapshot are ineligible.",
        "- OLS linear-probability models; no logistic/regularization; AUC/Brier/R2 reported; OOS dev->val/legacy and expanding WF; multiple testing BH-FDR (primary family and full exploratory CSV).",
        "- Snapshot H1/H4 target labels use frozen PP-2 primary reversal times at those resolutions; coarse labels have few boundaries and low base rates.",
        "- Predictive value only; no trading strategy/PnL/cost; 2026 legacy confirmation only; overlapping events handled by pair-day cluster DM but not full event-overlap bootstrap.",
        "",
    ])
    (out_dir / "pp2c_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote PPT2C report elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
