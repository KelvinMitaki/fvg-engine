#!/usr/bin/env python3
"""CE-1 analysis — incremental predictive value of conditional event families.

Reads data/research/ce/ce1/ce1_events.csv.gz.
Primary target: future primary reversal (R60_1.0) by 240m at M1 (from frozen PP-2
event labels; event-time prediction, no post-event path features).
Baseline: PP-2C context_all (27 causal pre-event features). Families tested:
seasonal, economic calendar timing windows, market conditions, penetration/
confluence; then all combined. OLS linear probability models; dev 2020-23 fit,
val 2024-25 and legacy 2026; expanding yearly WF 2022-2026 for primary target.
Outputs model tables, incremental comparison table, WF, descriptive condition
table and ce1_report.md.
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
import ce1_build_features as C
from pp2c_analyze import fit_ols_cols, predict_ols_cols, metrics_binary, \
    cluster_dm, bh_fdr, auc_score

MODEL_SPECS = [
    ("context_all", C.BASELINE_FEATS),
    ("context_all+seasonal", C.BASELINE_FEATS + C.SEASONAL_FEATS),
    ("context_all+econ", C.BASELINE_FEATS + C.ECON_FEATS),
    ("context_all+market", C.BASELINE_FEATS + C.MARKET_FEATS),
    ("context_all+penetration", C.BASELINE_FEATS + C.PEN_FEATS),
    ("context_all+all_ce", C.BASELINE_FEATS + C.SEASONAL_FEATS + C.ECON_FEATS
     + C.MARKET_FEATS + C.PEN_FEATS),
]
COMPARISONS = [
    ("seasonal_added", "context_all+seasonal", "context_all"),
    ("econ_added", "context_all+econ", "context_all"),
    ("market_added", "context_all+market", "context_all"),
    ("penetration_added", "context_all+penetration", "context_all"),
    ("all_ce_added", "context_all+all_ce", "context_all"),
]
TARGETS = ["rev240_M1", "rev240_H1", "rev240_H4", "retin60"]
ALL_FEATS = C.BASELINE_FEATS + C.SEASONAL_FEATS + C.ECON_FEATS + \
    C.MARKET_FEATS + C.PEN_FEATS


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path,
                    default=CM.OUT_ROOT / "ce/ce1/ce1_events.csv.gz")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "ce/ce1")
    args = ap.parse_args()
    out_dir = args.out_dir
    t0 = time.time()
    cols = {f: array("d") for f in ALL_FEATS}
    labels = {t: array("b") for t in TARGETS}
    event_key = array("q")
    pair_map = {}; pair_names = []
    per_map = {}; per_names = []
    pair_arr = array("h"); per_arr = array("h")
    fret60 = array("d"); mae60 = array("d")
    N = 0
    with gzip.open(args.data, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            N += 1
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
                cols[fld].append(float(row[fld]) if row[fld] != "" else 0.0)
            tt1 = float(row["tt_M1"]) if row["tt_M1"] != "" else -1.0
            tth1 = float(row["tt_H1"]) if row["tt_H1"] != "" else -1.0
            tth4 = float(row["tt_H4"]) if row["tt_H4"] != "" else -1.0
            labels["rev240_M1"].append(1 if (0 < tt1 <= 240) else 0)
            labels["rev240_H1"].append(1 if (0 < tth1 <= 240) else 0)
            labels["rev240_H4"].append(1 if (0 < tth4 <= 240) else 0)
            rv = row["retin_60"]
            if rv in ("", None):
                labels["retin60"].append(-1)
            else:
                x = float(rv)
                labels["retin60"].append(int(x) if x in (0.0, 1.0) else -1)
            fret60.append(float(row["fret_60"]) if row["fret_60"] != "" else float("nan"))
            mae60.append(float(row["mae_60"]) if row["mae_60"] != "" else float("nan"))
    print(f"loaded N={N} in {time.time()-t0:.1f}s", flush=True)
    # year and cluster arrays
    dcache = {}; year = array("h")
    for i in range(N):
        do = int(event_key[i]) // 1440
        yv = dcache.get(do)
        if yv is None:
            yv = date.fromordinal(do).year; dcache[do] = yv
        year.append(yv)
    cluster_map = {}; clusters = array("i")
    for i in range(N):
        ck = (pair_arr[i], int(event_key[i]) // 1440)
        cid = cluster_map.get(ck)
        if cid is None:
            cid = len(cluster_map); cluster_map[ck] = cid
        clusters.append(cid)
    per_index = {n: idx for idx, n in enumerate(per_names)}
    dev_mask = [per_arr[i] == per_index.get("dev", -1) for i in range(N)]
    val_mask = [per_arr[i] == per_index.get("val", -1) for i in range(N)]
    legacy_mask = [per_arr[i] == per_index.get("legacy", -1) for i in range(N)]
    for t in TARGETS:
        yv = labels[t]
        print(f"target {t}: valid={sum(1 for v in yv if v>=0)} "
              f"rate={sum(v for v in yv if v>=0)/max(1,sum(1 for v in yv if v>=0)):.4f}",
              flush=True)

    model_rows = []; comp_rows = []; pair_rows = []
    for target in TARGETS:
        y_all = labels[target]
        idx_dev = [i for i in range(N) if dev_mask[i] and y_all[i] >= 0]
        idx_val = [i for i in range(N) if val_mask[i] and y_all[i] >= 0]
        idx_leg = [i for i in range(N) if legacy_mask[i] and y_all[i] >= 0]
        preds = {}
        for mname, feats in MODEL_SPECS:
            means, sds, coef = fit_ols_cols(cols, feats, y_all, idx_dev)
            preds[mname] = {
                "val": predict_ols_cols(cols, feats, means, sds, coef, idx_val),
                "legacy": predict_ols_cols(cols, feats, means, sds, coef, idx_leg),
            }
        if target == "rev240_M1":
            for split, idx_eval in (("val", idx_val), ("legacy", idx_leg)):
                pv = [pair_arr[i] for i in idx_eval]
                clv = [clusters[i] for i in idx_eval]
                for cname, a, b in COMPARISONS:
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
            for mname, _ in MODEL_SPECS:
                m = metrics_binary(ye, preds[mname][split])
                model_rows.append({"target": target, "split": split,
                                   "model": mname, **m})
            for cname, a, b in COMPARISONS:
                pa = preds[a][split]; pb = preds[b][split]
                ma = metrics_binary(ye, pa); mb = metrics_binary(ye, pb)
                sqa = [(ye[k] - pa[k]) ** 2 for k in range(len(ye))]
                sqb = [(ye[k] - pb[k]) ** 2 for k in range(len(ye))]
                dm = cluster_dm(sqa, sqb, cl)
                comp_rows.append({
                    "target": target, "split": split, "comparison": cname,
                    "model_a": a, "model_b": b, "n": len(ye),
                    "auc_a": ma["auc"], "auc_b": mb["auc"],
                    "delta_auc": ma["auc"] - mb["auc"],
                    "brier_a": ma["brier"], "brier_b": mb["brier"],
                    "delta_brier": mb["brier"] - ma["brier"],
                    "mse_improve": mb["brier"] - ma["brier"], **dm,
                })
        print(f"[fixed {target}] done {time.time()-t0:.1f}s", flush=True)
    prim_idx = [k for k, r in enumerate(comp_rows)
                if r["target"] == "rev240_M1" and r["split"] == "val"]
    for k, q in zip(prim_idx, bh_fdr([comp_rows[k]["dm_p"] for k in prim_idx])):
        comp_rows[k]["q_primary_val_family"] = q
    for r, q in zip(comp_rows, bh_fdr([r["dm_p"] for r in comp_rows])):
        r["q_exploratory_all"] = q
    CM.write_csv(out_dir / "ce1_model_results.csv", model_rows)
    CM.write_csv(out_dir / "ce1_incremental_comparisons.csv", comp_rows)
    CM.write_csv(out_dir / "ce1_per_pair_stability.csv", pair_rows)

    # expanding yearly WF primary target all models
    y_m1 = labels["rev240_M1"]
    eligible = [i for i in range(N) if y_m1[i] >= 0]
    wf_year_rows = []
    pooled_y = []; pooled = {m: [] for m, _ in MODEL_SPECS}; pooled_cl = []
    for yr in range(2022, 2027):
        tr = [i for i in eligible if year[i] < yr]
        te = [i for i in eligible if year[i] == yr]
        if len(tr) < 1000 or len(te) < 100:
            continue
        yte = [y_m1[i] for i in te]
        for mname, feats in MODEL_SPECS:
            means, sds, coef = fit_ols_cols(cols, feats, y_m1, tr)
            p = predict_ols_cols(cols, feats, means, sds, coef, te)
            m = metrics_binary(yte, p)
            wf_year_rows.append({"target": "rev240_M1", "year": yr,
                                 "model": mname, **m})
            if mname == "context_all":
                pooled_y.extend(yte)
                pooled_cl.extend([clusters[i] for i in te])
            pooled[mname].extend(p)
        print(f"[wf {yr}] n_test={len(te)} done {time.time()-t0:.1f}s", flush=True)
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
            "delta_brier": mb["brier"] - ma["brier"],
            "mse_improve": mb["brier"] - ma["brier"], **dm,
        })
    CM.write_csv(out_dir / "ce1_wf_yearly.csv", wf_year_rows)
    CM.write_csv(out_dir / "ce1_wf_comparisons.csv", wf_comp)

    # descriptive conditional outcome table (primary rev240_M1 and retin60)
    # derive condition markers from features/metadata
    def col(f):
        return cols[f]
    econ_any60 = array("b")
    econ_rel60 = array("b")
    multi_same = array("b")
    for i in range(N):
        econ_any60.append(1 if (col("ev_high_pre60")[i] > 0 or col("ev_high_post60")[i] > 0) else 0)
        econ_rel60.append(1 if (col("ev_rel_high_pre60")[i] > 0 or col("ev_rel_high_post60")[i] > 0) else 0)
        multi_same.append(1 if col("log_same_bar_levels")[i] > 0 else 0)
    # session/level family from baseline flags
    def session_group(i):
        if col("sess_london")[i] > 0:
            return "london"
        if col("sess_ny")[i] > 0:
            return "ny"
        return "asia"
    def family_group(i):
        if col("fam_daily")[i] > 0: return "daily"
        if col("fam_weekly")[i] > 0: return "weekly"
        if col("fam_monthly")[i] > 0: return "monthly"
        return "session"
    # weekday from dow features
    def wd_group(i):
        for f, name in (("dow_mon", "Mon"), ("dow_tue", "Tue"),
                        ("dow_wed", "Wed"), ("dow_thu", "Thu")):
            if col(f)[i] > 0:
                return name
        return "Fri"
    desc_rows = []
    def add_desc(cond_name, group_fn, label_fn):
        groups = defaultdict(list)
        for i in range(N):
            y = labels["rev240_M1"][i]
            if y >= 0:
                groups[group_fn(i)].append(i)
        for g, idxs in sorted(groups.items()):
            n = len(idxs)
            rev = sum(labels["rev240_M1"][i] for i in idxs) / n
            rv_valid = [labels["retin60"][i] for i in idxs if labels["retin60"][i] >= 0]
            retin = sum(rv_valid) / len(rv_valid) if rv_valid else float("nan")
            mae = [mae60[i] for i in idxs if math.isfinite(mae60[i])]
            desc_rows.append({
                "condition": cond_name, "group": g, "n": n,
                "rev240_M1_rate": rev, "retin60_rate": retin,
                "mae60_mean": sum(mae) / len(mae) if mae else float("nan"),
            })
    add_desc("econ_any_high_within60", lambda i: "yes" if econ_any60[i] else "no", None)
    add_desc("econ_relevant_high_within60", lambda i: "yes" if econ_rel60[i] else "no", None)
    add_desc("multi_level_same_bar", lambda i: "yes" if multi_same[i] else "no", None)
    add_desc("weekday", wd_group, None)
    add_desc("session", session_group, None)
    add_desc("level_family", family_group, None)
    CM.write_csv(out_dir / "ce1_descriptive_conditions.csv", desc_rows)

    # report
    def fnum(x, nd=4):
        if x is None or (isinstance(x, float) and not math.isfinite(x)):
            return ""
        return f"{x:.{nd}f}"
    mtab = {(r["target"], r["split"], r["model"]): r for r in model_rows}
    ctab = {(r["target"], r["split"], r["comparison"]): r for r in comp_rows}
    rep = [
        "# CE-1 — Conditional event research: incremental predictive context",
        "",
        f"- Data: frozen RL-1 events with valid >=240m path N={N}; baseline context_all {len(C.BASELINE_FEATS)} causal pre-event features; CE families seasonal {len(C.SEASONAL_FEATS)}, econ {len(C.ECON_FEATS)}, market {len(C.MARKET_FEATS)}, penetration {len(C.PEN_FEATS)}.",
        "- Primary target: future primary reversal R60_1.0 by 240m at M1; secondary H1/H4 and RL-1 retin_60. OLS linear probability; dev 2020-23 -> val 2024-25 + legacy 2026; expanding yearly WF 2022-26.",
        "- Economic calendar uses existing timing/importance/kind only (high-impact=importance3; no actual/consensus/surprise values available; post-window flags use pre-scheduled release times). Pair-day cluster DM; BH-FDR primary family val M1 (5 comparisons); full exploratory q CSV.",
        "- Market family: volatility expansion ratios, position in 60/240-min range, directional distance to favourable 60/240 extreme normalized by range. (Raw high/low distance pairs sum to the range and are algebraically collinear with baseline range features; replaced before final analysis.)",
        "",
        "## 1. Primary target model OOS performance (rev240_M1)",
        "",
        "| split | model | n | base rate | AUC | Brier | R2 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for split in ("val", "legacy"):
        for mname, _ in MODEL_SPECS:
            r = mtab.get(("rev240_M1", split, mname))
            if r:
                rep.append(f"| {split} | {mname} | {r['n']} | {fnum(r['base_rate'])} "
                           f"| {fnum(r['auc'])} | {fnum(r['brier'])} | {fnum(r['r2'])} |")
    rep.extend([
        "",
        "## 2. Incremental comparisons (primary target rev240_M1)",
        "",
        "| split | comparison | n | AUC A | AUC B | ΔAUC | Brier A | Brier B | ΔBrier | DM t | p | q |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in comp_rows:
        if r["target"] != "rev240_M1":
            continue
        q = r.get("q_primary_val_family", r.get("q_exploratory_all"))
        rep.append(f"| {r['split']} | {r['comparison']} | {r['n']} | {fnum(r['auc_a'])} "
                   f"| {fnum(r['auc_b'])} | {fnum(r['delta_auc'])} | {fnum(r['brier_a'])} "
                   f"| {fnum(r['brier_b'])} | {fnum(r['delta_brier'])} "
                   f"| {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} | {fnum(q,4)} |")
    rep.extend([
        "",
        "## 3. Cross-target incremental summary (all_ce vs context_all)",
        "",
        "| target | split | AUC A | AUC B | ΔAUC | Brier A | Brier B | ΔBrier | DM t | p | q |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for target in TARGETS:
        for split in ("val", "legacy"):
            r = ctab.get((target, split, "all_ce_added"))
            if r:
                rep.append(f"| {target} | {split} | {fnum(r['auc_a'])} | {fnum(r['auc_b'])} "
                           f"| {fnum(r['delta_auc'])} | {fnum(r['brier_a'])} | {fnum(r['brier_b'])} "
                           f"| {fnum(r['delta_brier'])} | {fnum(r['dm_t'],2)} "
                           f"| {fnum(r['dm_p'],4)} | {fnum(r.get('q_exploratory_all'),4)} |")
    rep.extend([
        "",
        "## 4. Expanding yearly walk-forward (rev240_M1)",
        "",
        "| model | AUC 2022 | 2023 | 2024 | 2025 | 2026 |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    wf_by = {(r["year"], r["model"]): r for r in wf_year_rows}
    for mname, _ in MODEL_SPECS:
        vals = []
        for yr in range(2022, 2027):
            r = wf_by.get((yr, mname))
            vals.append(fnum(r["auc"]) if r else "")
        rep.append(f"| {mname} | " + " | ".join(vals) + " |")
    rep.extend([
        "",
        "### WF pooled comparisons",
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
        "## 5. Descriptive conditional outcome table",
        "",
        "| condition | group | n | rev240_M1 rate | retin_60 rate | mae_60 mean |",
        "|---|---|---:|---:|---:|---:|",
    ])
    for r in desc_rows:
        rep.append(f"| {r['condition']} | {r['group']} | {r['n']} | {fnum(r['rev240_M1_rate'])} "
                   f"| {fnum(r['retin60_rate'])} | {fnum(r['mae60_mean'])} |")
    rep.extend([
        "",
        "## 6. Per-pair stability (rev240_M1, all_ce vs context_all)",
        "",
        "| pair | split | n | AUC A | AUC B | ΔAUC | Brier A | Brier B | ΔBrier | DM t | p |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in pair_rows:
        if r["comparison"] != "all_ce_added":
            continue
        rep.append(f"| {r['pair']} | {r['split']} | {r['n']} | {fnum(r['auc_a'])} "
                   f"| {fnum(r['auc_b'])} | {fnum(r['delta_auc'])} | {fnum(r['brier_a'])} "
                   f"| {fnum(r['brier_b'])} | {fnum(r['delta_brier'])} "
                   f"| {fnum(r['dm_t'],2)} | {fnum(r['dm_p'],4)} |")
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- All features causal pre-event/at penetration; outcome labels from frozen PP-2 primary reversal / RL-1 retin_60; no post-event path features in CE-1 models (PP-2C covers early path).",
        "- Existing calendar has only selected CPI/PPI/NFP/FOMC events with timing/importance/kind; no actual/consensus/surprise/revisions; econ analysis is event-timing/window only. Calendar covers selected events (~200/yr selected high/med/low importance; 699 high-impact).",
        "- OLS linear probability, uncalibrated; cluster-robust pair-day DM; multiple testing BH-FDR; overlapping events not fully block-bootstrapped; 2026 legacy only; no PnL/cost/strategy claim.",
        "- Confluence event-clustering feature uses trailing 15m events only (known at event bar close); same-bar multi-level counts are simultaneous events at the same M1 close. Economic post-window flags rely on calendar release schedules being known ex ante.",
        "",
    ])
    (out_dir / "ce1_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote CE1 report elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
