#!/usr/bin/env python3
"""CE-2 (Section 8E) — wavelet/quadratic/HMM incremental CE-1 prediction ablation.

Reads data/research/ce/ce2/ce2_events.csv.gz. Primary target rev240_M1;
primary BH family = 4 arms vs CE-1 {wave, quad, hmm, all8e} on val M1.
OLS linear probability; dev 2020-2023; val 2024-2025; legacy 2026; expanding
yearly WF 2022-2026 for M1; pair-day cluster DM + PV-1 wild cluster-sign p.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import random
import sys
import time
from array import array
from collections import defaultdict
from datetime import date
from operator import mul
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import ce1_build_features as C1
import ce2_build_features as C2
from pp2c_analyze import (fit_ols_cols, predict_ols_cols, metrics_binary,
                          cluster_dm, bh_fdr)

TARGETS = ["rev240_M1", "rev240_H1", "rev240_H4", "retin60"]
CE1_BASE = C1.BASELINE_FEATS + C1.SEASONAL_FEATS + C1.ECON_FEATS + \
    C1.MARKET_FEATS + C1.PEN_FEATS
ARMS = [
    ("ce1", CE1_BASE),
    ("ce1+har", CE1_BASE + C2.HAR_FEATS),
    ("ce1+wave", CE1_BASE + C2.WAVE_FEATS),
    ("ce1+quad", CE1_BASE + C2.HAR_FEATS + C2.QUAD_FEATS),
    ("ce1+hmm", CE1_BASE + C2.HMM_FEATS),
    ("ce1+all8e", CE1_BASE + C2.ALL_8E_FEATS),
]
COMPARISONS = [
    ("wave_added", "ce1+wave", "ce1"),
    ("quad_added", "ce1+quad", "ce1"),
    ("hmm_added", "ce1+hmm", "ce1"),
    ("all8e_added", "ce1+all8e", "ce1"),
    ("har_added", "ce1+har", "ce1"),
]
PRIMARY_COMPS = {"wave_added", "quad_added", "hmm_added", "all8e_added"}
ALL_FEATS = CE1_BASE + C2.ALL_8E_FEATS


def wild_cluster_sign_p(diffs, clusters, reps=2000, seed=42):
    sums = {}
    for i, v in enumerate(diffs):
        c = clusters[i]
        sums[c] = sums.get(c, 0.0) + v
    arr = list(sums.values())
    obs = abs(sum(arr))
    if not arr or obs == 0:
        return 1.0
    rng = random.Random(seed)
    m = len(arr)
    count = 0
    for _ in range(reps):
        w = [1 if rng.getrandbits(1) else -1 for _ in range(m)]
        if abs(sum(map(mul, w, arr))) >= obs:
            count += 1
    return (count + 1) / (reps + 1)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path,
                    default=CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "ce/ce2")
    ap.add_argument("--wild-reps", type=int, default=2000)
    args = ap.parse_args()
    out_dir = args.out_dir
    t0 = time.time()
    cols = {f: array("d") for f in ALL_FEATS}
    labels = {t: array("b") for t in TARGETS}
    event_key = array("q")
    pair_map = {}; pair_names = []; pair_arr = array("h")
    per_map = {}; per_names = []; per_arr = array("h")
    N_total = 0; N_valid = 0
    excl_by_period = defaultdict(int)
    with gzip.open(args.data, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            N_total += 1
            if int(float(row.get("valid_8e", "0"))) != 1:
                excl_by_period[row["period"]] += 1
                continue
            N_valid += 1
            event_key.append(int(row["event_key"]))
            for fld, mp, names, arr in (
                ("pair", pair_map, pair_names, pair_arr),
                ("period", per_map, per_names, per_arr),
            ):
                v = row[fld]
                idx = mp.get(v)
                if idx is None:
                    idx = len(names); mp[v] = idx; names.append(v)
                arr.append(idx)
            for fld in ALL_FEATS:
                v = row.get(fld, "")
                cols[fld].append(float(v) if v not in ("", None) else 0.0)
            tt1 = float(row["tt_M1"]) if row["tt_M1"] not in ("", None) else -1.0
            tth1 = float(row["tt_H1"]) if row["tt_H1"] not in ("", None) else -1.0
            tth4 = float(row["tt_H4"]) if row["tt_H4"] not in ("", None) else -1.0
            labels["rev240_M1"].append(1 if 0 < tt1 <= 240 else 0)
            labels["rev240_H1"].append(1 if 0 < tth1 <= 240 else 0)
            labels["rev240_H4"].append(1 if 0 < tth4 <= 240 else 0)
            rv = row.get("retin_60", "")
            if rv in ("", None):
                labels["retin60"].append(-1)
            else:
                x = float(rv)
                labels["retin60"].append(int(x) if x in (0.0, 1.0) else -1)
    N = N_valid
    print(f"total rows={N_total} valid_8e={N_valid} excluded={N_total-N_valid} "
          f"{dict(excl_by_period)} in {time.time()-t0:.1f}s", flush=True)
    dcache = {}; year = array("h")
    for i in range(N):
        do = int(event_key[i]) // 1440
        yv = dcache.get(do)
        if yv is None:
            yv = date.fromordinal(do).year; dcache[do] = yv
        year.append(yv)
    cmap = {}; clusters = array("i")
    for i in range(N):
        ck = (pair_arr[i], int(event_key[i]) // 1440)
        cid = cmap.get(ck)
        if cid is None:
            cid = len(cmap); cmap[ck] = cid
        clusters.append(cid)
    per_index = {name: idx for idx, name in enumerate(per_names)}
    dev_mask = [per_arr[i] == per_index.get("dev", -1) for i in range(N)]
    val_mask = [per_arr[i] == per_index.get("val", -1) for i in range(N)]
    legacy_mask = [per_arr[i] == per_index.get("legacy", -1) for i in range(N)]
    print("target validity:", {t: (sum(1 for v in labels[t] if v >= 0),
                                    sum(v for v in labels[t] if v >= 0) /
                                    max(1, sum(1 for v in labels[t] if v >= 0)))
                               for t in TARGETS}, flush=True)

    model_rows = []; comp_rows = []; pair_rows = []
    m1_preds = None; m1_idx = {}
    for target in TARGETS:
        y_all = labels[target]
        idx_dev = [i for i in range(N) if dev_mask[i] and y_all[i] >= 0]
        idx_val = [i for i in range(N) if val_mask[i] and y_all[i] >= 0]
        idx_leg = [i for i in range(N) if legacy_mask[i] and y_all[i] >= 0]
        preds = {}
        for mname, feats in ARMS:
            means, sds, coef = fit_ols_cols(cols, feats, y_all, idx_dev)
            preds[mname] = {
                "val": predict_ols_cols(cols, feats, means, sds, coef, idx_val),
                "legacy": predict_ols_cols(cols, feats, means, sds, coef, idx_leg),
            }
            print(f"[fit {target} {mname}] feats={len(feats)} elapsed={time.time()-t0:.1f}s",
                  flush=True)
        if target == "rev240_M1":
            m1_preds = preds; m1_idx = {"val": idx_val, "legacy": idx_leg}
            for split, idx_eval in (("val", idx_val), ("legacy", idx_leg)):
                pv = [pair_arr[i] for i in idx_eval]
                clv = [clusters[i] for i in idx_eval]
                for cname, a, b in COMPARISONS:
                    if cname not in PRIMARY_COMPS:
                        continue
                    pa = preds[a][split]; pb = preds[b][split]
                    for pid, pname in enumerate(pair_names):
                        sub = [k for k in range(len(idx_eval)) if pv[k] == pid]
                        if not sub:
                            continue
                        ye = [y_all[idx_eval[k]] for k in sub]
                        sa = [pa[k] for k in sub]; sb = [pb[k] for k in sub]
                        ma = metrics_binary(ye, sa); mb = metrics_binary(ye, sb)
                        sqa = [(ye[j] - sa[j]) ** 2 for j in range(len(ye))]
                        sqb = [(ye[j] - sb[j]) ** 2 for j in range(len(ye))]
                        dm = cluster_dm(sqa, sqb, [clv[k] for k in sub])
                        pair_rows.append({
                            "target": target, "split": split, "pair": pname,
                            "comparison": cname, "n": len(ye),
                            "auc_a": ma["auc"], "auc_b": mb["auc"],
                            "delta_auc": ma["auc"] - mb["auc"],
                            "brier_a": ma["brier"], "brier_b": mb["brier"],
                            "delta_brier": mb["brier"] - ma["brier"],
                            "dm_t": dm["dm_t"], "dm_p": dm["dm_p"],
                        })
        for split, idx_eval in (("val", idx_val), ("legacy", idx_leg)):
            ye = [y_all[i] for i in idx_eval]
            cl = [clusters[i] for i in idx_eval]
            for mname, _ in ARMS:
                m = metrics_binary(ye, preds[mname][split])
                model_rows.append({"target": target, "split": split,
                                   "model": mname, **m})
            for cname, a, b in COMPARISONS:
                pa = preds[a][split]; pb = preds[b][split]
                ma = metrics_binary(ye, pa); mb = metrics_binary(ye, pb)
                sqa = [(ye[k] - pa[k]) ** 2 for k in range(len(ye))]
                sqb = [(ye[k] - pb[k]) ** 2 for k in range(len(ye))]
                dm = cluster_dm(sqa, sqb, cl)
                rec = {
                    "target": target, "split": split, "comparison": cname,
                    "model_a": a, "model_b": b, "n": len(ye),
                    "auc_a": ma["auc"], "auc_b": mb["auc"],
                    "delta_auc": ma["auc"] - mb["auc"],
                    "brier_a": ma["brier"], "brier_b": mb["brier"],
                    "delta_brier": mb["brier"] - ma["brier"], **dm,
                }
                if target == "rev240_M1" and cname in PRIMARY_COMPS:
                    d = [sqb[k] - sqa[k] for k in range(len(ye))]
                    rec["wild_p"] = wild_cluster_sign_p(
                        d, cl, reps=args.wild_reps,
                        seed=9000 + (0 if split == "val" else 1) * 100 +
                        ["wave_added", "quad_added", "hmm_added", "all8e_added"].index(cname))
                comp_rows.append(rec)
        print(f"[target {target} done] elapsed={time.time()-t0:.1f}s", flush=True)

    prim_idx = [k for k, r in enumerate(comp_rows)
                if r["target"] == "rev240_M1" and r["split"] == "val" and
                r["comparison"] in PRIMARY_COMPS]
    for k, q in zip(prim_idx, bh_fdr([comp_rows[k]["dm_p"] for k in prim_idx])):
        comp_rows[k]["q_primary_val_family"] = q
    for r, q in zip(comp_rows, bh_fdr([r["dm_p"] for r in comp_rows])):
        r["q_exploratory_all"] = q
    CM.write_csv(out_dir / "ce2_model_results.csv", model_rows)
    write_rows_comp = list(comp_rows)
    field_set = []
    for r in write_rows_comp:
        for k in r:
            if k not in field_set:
                field_set.append(k)
    with open(out_dir / "ce2_incremental_comparisons.csv", "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=field_set, restval="")
        w.writeheader(); w.writerows(write_rows_comp)

    # WF pooled for primary target M1
    y_m1 = labels["rev240_M1"]
    eligible = [i for i in range(N) if y_m1[i] >= 0]
    wf_year_rows = []
    pooled_y = []; pooled = {m: [] for m, _ in ARMS}; pooled_cl = []
    for yr in range(2022, 2027):
        tr = [i for i in eligible if year[i] < yr]
        te = [i for i in eligible if year[i] == yr]
        if len(tr) < 1000 or len(te) < 100:
            continue
        yte = [y_m1[i] for i in te]
        for mname, feats in ARMS:
            means, sds, coef = fit_ols_cols(cols, feats, y_m1, tr)
            p = predict_ols_cols(cols, feats, means, sds, coef, te)
            m = metrics_binary(yte, p)
            wf_year_rows.append({"target": "rev240_M1", "year": yr,
                                 "model": mname, **m})
            if mname == "ce1":
                pooled_y.extend(yte)
                pooled_cl.extend([clusters[i] for i in te])
            pooled[mname].extend(p)
        print(f"[wf {yr}] n_test={len(te)} elapsed={time.time()-t0:.1f}s", flush=True)
    wf_comp = []
    for cname, a, b in COMPARISONS:
        ma = metrics_binary(pooled_y, pooled[a]); mb = metrics_binary(pooled_y, pooled[b])
        sqa = [(pooled_y[k] - pooled[a][k]) ** 2 for k in range(len(pooled_y))]
        sqb = [(pooled_y[k] - pooled[b][k]) ** 2 for k in range(len(pooled_y))]
        dm = cluster_dm(sqa, sqb, pooled_cl)
        wf_comp.append({
            "target": "rev240_M1", "split": "expanding_wf_2022_2026",
            "comparison": cname, "model_a": a, "model_b": b,
            "n": len(pooled_y), "auc_a": ma["auc"], "auc_b": mb["auc"],
            "delta_auc": ma["auc"] - mb["auc"],
            "brier_a": ma["brier"], "brier_b": mb["brier"],
            "delta_brier": mb["brier"] - ma["brier"], **dm,
        })
    CM.write_csv(out_dir / "ce2_wf_yearly.csv", wf_year_rows)
    CM.write_csv(out_dir / "ce2_wf_comparisons.csv", wf_comp)
    # pair stability CSV
    if pair_rows:
        fields = list(pair_rows[0].keys())
        CM.write_csv(out_dir / "ce2_pair_stability.csv", pair_rows, fieldnames=fields)

    # report
    def fnum(x, nd=4):
        if x is None or (isinstance(x, float) and not math.isfinite(x)):
            return ""
        return f"{x:.{nd}f}"
    mtab = {(r["target"], r["split"], r["model"]): r for r in model_rows}
    rep = [
        "# CE-2 (Section 8E) — wavelet/quadratic/HMM incremental CE-1 prediction ablation",
        "",
        f"- Data: CE-1 events rows={N_total}; valid_8e (wavelet warmup/HMM available)={N_valid}; excluded={N_total-N_valid} ({dict(excl_by_period)}); dev 2020-2023 / val 2024-2025 / legacy 2026.",
        f"- Models: OLS linear probability standardized, fit dev: ce1=context_all+all_ce (57); +har(4); +wave(10 causal db4 MODWT energies); +quad(HAR4+10 quadratic HAR terms); +hmm(2 posterior features); +all8e(26).",
        "- Primary BH family: 4 arms vs ce1 on val M1 rev240 {wave, quad, hmm, all8e}; pair-day cluster DM on squared error; PV-1 wild cluster-sign permutation 2000; other targets/metrics exploratory q in CSV.",
        "",
        "## 1. Primary target rev240_M1 model OOS performance",
        "",
        "| split | model | n | base rate | AUC | Brier | R2 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for split in ("val", "legacy"):
        for mname, _ in ARMS:
            r = mtab.get(("rev240_M1", split, mname))
            if r:
                rep.append(f"| {split} | {mname} | {r['n']} | {fnum(r['base_rate'])} "
                           f"| {fnum(r['auc'])} | {fnum(r['brier'])} | {fnum(r['r2'])} |")
    rep.extend([
        "",
        "## 2. M1 incremental comparisons (positive ΔAUC / ΔBrier = model A better)",
        "",
        "| split | comparison | n | AUC A | AUC B | ΔAUC | Brier A | Brier B | ΔBrier | DM t | p | q | wild p |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in comp_rows:
        if r["target"] != "rev240_M1":
            continue
        q = r.get("q_primary_val_family", r.get("q_exploratory_all"))
        rep.append(f"| {r['split']} | {r['comparison']} | {r['n']} | {fnum(r['auc_a'])} "
                   f"| {fnum(r['auc_b'])} | {fnum(r['delta_auc'])} | {fnum(r['brier_a'])} "
                   f"| {fnum(r['brier_b'])} | {fnum(r['delta_brier'])} "
                   f"| {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} | {fnum(q,4)} "
                   f"| {fnum(r.get('wild_p'),4)} |")
    rep.extend([
        "",
        "## 3. Cross-target all8e_added vs ce1 (exploratory q)",
        "",
        "| target | split | AUC A | AUC B | ΔAUC | Brier A | Brier B | ΔBrier | DM t | p | q_all |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in comp_rows:
        if r["comparison"] != "all8e_added":
            continue
        rep.append(f"| {r['target']} | {r['split']} | {fnum(r['auc_a'])} | {fnum(r['auc_b'])} "
                   f"| {fnum(r['delta_auc'])} | {fnum(r['brier_a'])} | {fnum(r['brier_b'])} "
                   f"| {fnum(r['delta_brier'])} | {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} "
                   f"| {fnum(r.get('q_exploratory_all'),4)} |")
    rep.extend([
        "",
        "## 4. Expanding yearly walk-forward (rev240_M1)",
        "",
        "Yearly AUC by model:",
        "",
        "| year | " + " | ".join(m for m, _ in ARMS) + " |",
        "|---:|" + "---:|" * len(ARMS),
    ])
    wf_by = {(r["year"], r["model"]): r for r in wf_year_rows}
    for yr in sorted({r["year"] for r in wf_year_rows}):
        vals = " | ".join(fnum(wf_by.get((yr, m), {}).get("auc")) for m, _ in ARMS)
        rep.append(f"| {yr} | {vals} |")
    rep.extend([
        "",
        "| comparison | n | AUC A | AUC B | ΔAUC | Brier A | Brier B | ΔBrier | DM t | p |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in wf_comp:
        rep.append(f"| {r['comparison']} | {r['n']} | {fnum(r['auc_a'])} | {fnum(r['auc_b'])} "
                   f"| {fnum(r['delta_auc'])} | {fnum(r['brier_a'])} | {fnum(r['brier_b'])} "
                   f"| {fnum(r['delta_brier'])} | {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} |")
    rep.extend([
        "",
        "## 5. Per-pair stability summary (M1, primary comparisons)",
        "",
    ])
    for cname in ("wave_added", "quad_added", "hmm_added", "all8e_added"):
        sub = [r for r in pair_rows if r["comparison"] == cname]
        for split in ("val", "legacy"):
            ss = [r for r in sub if r["split"] == split]
            pos_auc = sum(1 for r in ss if r["delta_auc"] > 0)
            pos_br = sum(1 for r in ss if r["delta_brier"] > 0)
            rep.append(f"- {cname} {split}: pairs={len(ss)}, ΔAUC>0 {pos_auc}/{len(ss)}, "
                       f"ΔBrier>0 {pos_br}/{len(ss)}; mean ΔAUC={fnum(sum(r['delta_auc'] for r in ss)/max(1,len(ss)))}.")
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- Causal features: latest completed 15m interval ≤ event decision close; wavelet/quadratic warmup common sample; HMM fit on dev-only pooled stride-8 panel rows after per-symbol dev z-scoring, causally filtered; no 2027+ data.",
        "- CE-1 model baseline is the published context_all+all_ce OLS linear-probability model; all arms same target/sample/splits; no calibration transform.",
        "- Pair-day cluster DM on squared error; wild cluster-sign permutation p on primary M1 comparisons (2000 reps); BH-FDR primary val M1 4 comparisons; exploratory q in CSV; 2026 legacy only; 2020-2026 exploratory under PV-0; no PnL/cost/strategy claim.",
        "- Quadratic arm uses 10 terms over HAR4 log-vol features (MR-5b definitions) plus HAR4 main effects; it is not a full quadratic expansion of all 57 CE-1 features.",
        "",
    ])
    (out_dir / "ce2_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote CE2 report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
