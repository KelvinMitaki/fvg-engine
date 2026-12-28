#!/usr/bin/env python3
"""OS-1 analysis — causal CE-2 features predicting overshoot/MFE.

Primary targets: log1p(MFE_60_R60) continuous and top-quartile MFE_60
exceedance (dev p75 cutoff frozen). Models per market: B0 base_context (27)
vs B1 all8e (53), OLS fit dev 2020-2023; val 2024-2025, legacy 2026,
expanding WF 2022-2026. FX7 + NQ separately. No trading/PnL.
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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import ce1_build_features as C1
import ce2_build_features as C2
import futures_events as FE
import futures_ce2_features as FC
from rl1_analyze import bh_fdr, quantile
from pp2c_analyze import fit_ols_cols, predict_ols_cols, metrics_binary, cluster_dm

HORIZONS = [15, 30, 60, 120, 240]
PRIMARY_H = 60
FX_FEATS = C1.BASELINE_FEATS + C2.ALL_8E_FEATS
FX_BASE = C1.BASELINE_FEATS
NQ_FEATS = FE.BASE_FEATS + FE.CONTEXT_FEATS + FC.ALL_8E_FEATS
NQ_BASE = FE.BASE_FEATS + FE.CONTEXT_FEATS


def quantile_cut(sorted_vals, q):
    n = len(sorted_vals)
    pos = q * (n - 1)
    lo = int(math.floor(pos)); hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    f = pos - lo
    return sorted_vals[lo] * (1 - f) + sorted_vals[hi] * f


def spearman(x, y):
    n = len(x)
    if n < 3:
        return float("nan")
    def ranks(v):
        order = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i + 1
            while j < n and v[order[j]] == v[order[i]]:
                j += 1
            avg = (i + j - 1) / 2.0 + 1.0
            for k in range(i, j):
                r[order[k]] = avg
            i = j
        return r
    rx = ranks(x); ry = ranks(y)
    mx = sum(rx) / n; my = sum(ry) / n
    num = sum((rx[i]-mx)*(ry[i]-my) for i in range(n))
    dx = math.sqrt(sum((rx[i]-mx)**2 for i in range(n)))
    dy = math.sqrt(sum((ry[i]-my)**2 for i in range(n)))
    return num / (dx*dy) if dx > 0 and dy > 0 else 0.0


def cluster_spearman_boot(pred, actual, clusters, reps=200, seed=42):
    """Cluster bootstrap CI for Spearman rank IC."""
    by = defaultdict(list)
    for i, v in enumerate(pred):
        by[clusters[i]].append(i)
    clist = list(by)
    rng = random.Random(seed)
    vals = []
    for _ in range(reps):
        idxs = []
        for _j in range(len(clist)):
            idxs.extend(by[clist[rng.randrange(len(clist))]])
        p = [pred[i] for i in idxs]; a = [actual[i] for i in idxs]
        vals.append(spearman(p, a))
    vals.sort()
    return (quantile(vals, 0.025), quantile(vals, 0.975))


def load_targets(path):
    rows = []
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            try:
                v240 = float(row["mfe_240_r60"]) if row["mfe_240_r60"] != "" else float("nan")
            except ValueError:
                v240 = float("nan")
            if not math.isfinite(v240):
                continue
            if row["period"] not in ("dev", "val", "legacy"):
                continue
            rows.append(row)
    return rows


def load_features(path, feature_names, event_ids):
    id_map = {eid: i for i, eid in enumerate(event_ids)}
    N = len(event_ids)
    cols = {f: array("d", [0.0]) * N for f in feature_names}
    seen = bytearray(N)
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            eid = row.get("event_id")
            idx = id_map.get(eid)
            if idx is None:
                continue
            for ft in feature_names:
                v = row.get(ft, "")
                cols[ft][idx] = float(v) if v not in ("", None) else 0.0
            seen[idx] = 1
    # if any missing (should not), keep zeros; report
    return cols, sum(seen)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=CM.OUT_ROOT / "overshoot")
    ap.add_argument("--boot-reps", type=int, default=200)
    args = ap.parse_args()
    d = args.data_dir; t0 = time.time()
    markets = {}
    # FX
    fx_rows = load_targets(d / "os1_targets_FX.csv.gz")
    fx_ids = [r["event_id"] for r in fx_rows]
    fx_cols, fx_seen = load_features(CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz",
                                     FX_FEATS, fx_ids)
    print(f"FX target rows={len(fx_rows)} features_seen={fx_seen} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    # NQ
    nq_rows = load_targets(d / "os1_targets_NQ.csv.gz")
    nq_ids = [r["event_id"] for r in nq_rows]
    nq_cols, nq_seen = load_features(CM.OUT_ROOT / "futures/events_ce2_NQ.csv.gz",
                                     NQ_FEATS, nq_ids)
    print(f"NQ target rows={len(nq_rows)} features_seen={nq_seen} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    markets = {
        "FX": {"rows": fx_rows, "cols": fx_cols, "base": FX_BASE, "all": FX_FEATS},
        "NQ": {"rows": nq_rows, "cols": nq_cols, "base": NQ_BASE, "all": NQ_FEATS},
    }
    primary_rows = []
    secondary_rows = []
    wf_rows = []
    details = {}
    for market, md in markets.items():
        rows = md["rows"]; cols = md["cols"]
        N = len(rows)
        periods = [r["period"] for r in rows]
        years = array("h", (int(float(r["year"])) for r in rows))
        # clusters pair-day (FX) / day (NQ)
        cmap = {}; clusters = array("i")
        for i, r in enumerate(rows):
            day = int(float(r["event_key"])) // 1440
            ck = (r.get("pair", market), day)
            cid = cmap.get(ck)
            if cid is None:
                cid = len(cmap); cmap[ck] = cid
            clusters.append(cid)
        idx_dev = [i for i in range(N) if periods[i] == "dev"]
        idx_val = [i for i in range(N) if periods[i] == "val"]
        idx_leg = [i for i in range(N) if periods[i] == "legacy"]
        # target arrays
        mfe = {h: [float(r[f"mfe_{h}_r60"]) if r[f"mfe_{h}_r60"] != "" else float("nan")
                   for r in rows] for h in HORIZONS}
        y_log = {h: [math.log1p(max(0.0, mfe[h][i])) for i in range(N)] for h in HORIZONS}
        # dev cutoffs per horizon (p50/p75)
        cuts = {}
        for h in HORIZONS:
            s = sorted(mfe[h][i] for i in idx_dev)
            cuts[h] = {"p50": quantile_cut(s, 0.50), "p75": quantile_cut(s, 0.75)}
        y_bin = {h: [1 if mfe[h][i] >= cuts[h]["p75"] else 0 for i in range(N)]
                 for h in HORIZONS}
        details[market] = {
            "N": N, "clusters": len(cmap), "dev": len(idx_dev),
            "val": len(idx_val), "legacy": len(idx_leg),
            "mfe_med_60": quantile_cut(sorted(mfe[60][i] for i in idx_dev), 0.5),
            "mfe_p75_60": cuts[60]["p75"],
            "mfe_med_240": quantile_cut(sorted(mfe[240][i] for i in idx_dev), 0.5),
        }
        print(f"[{market}] N={N} clusters={len(cmap)} dev/val/legacy="
              f"{len(idx_dev)}/{len(idx_val)}/{len(idx_leg)} "
              f"MFE60 med={details[market]['mfe_med_60']:.3f} "
              f"p75={cuts[60]['p75']:.3f} R60 elapsed={time.time()-t0:.1f}s",
              flush=True)
        # Primary continuous h60 + binary topq75
        for mname, feats in (("base_context", md["base"]), ("all8e", md["all"])):
            means, sds, coef = fit_ols_cols(cols, feats, y_log[60], idx_dev)
            pv = predict_ols_cols(cols, feats, means, sds, coef, idx_val)
            pl = predict_ols_cols(cols, feats, means, sds, coef, idx_leg)
            md[f"pred_cont_{mname}"] = {"val": pv, "legacy": pl,
                                        "fit": (means, sds, coef)}
            meansb, sdsb, coefb = fit_ols_cols(cols, feats, y_bin[60], idx_dev)
            bv = predict_ols_cols(cols, feats, meansb, sdsb, coefb, idx_val)
            bl = predict_ols_cols(cols, feats, meansb, sdsb, coefb, idx_leg)
            md[f"pred_bin_{mname}"] = {"val": bv, "legacy": bl,
                                       "fit": (meansb, sdsb, coefb)}
        for split, idx in (("val", idx_val), ("legacy", idx_leg)):
            ytrue = [y_log[60][i] for i in idx]
            yraw = [mfe[60][i] for i in idx]
            yb = [y_bin[60][i] for i in idx]
            cl = [clusters[i] for i in idx]
            for mname in ("base_context", "all8e"):
                p = md[f"pred_cont_{mname}"][split]
                mse = sum((ytrue[k]-p[k])**2 for k in range(len(idx))) / len(idx)
                mae = sum(abs(ytrue[k]-p[k]) for k in range(len(idx))) / len(idx)
                my = sum(ytrue) / len(ytrue)
                var = sum((v-my)**2 for v in ytrue) / len(ytrue)
                r2 = 1 - mse/var if var > 0 else 0.0
                ic = spearman(p, yraw)
                rough = {}
                if split == "val":
                    lo, hi = cluster_spearman_boot(p, yraw, cl,
                                                   reps=args.boot_reps,
                                                   seed=100 + (0 if market == "FX" else 50))
                    rough = {"ic_ci_lo": lo, "ic_ci_hi": hi}
                primary_rows.append({
                    "market": market, "split": split, "target_type": "continuous_log_mfe_60",
                    "model": mname, "n": len(idx), "mse": mse, "mae": mae,
                    "r2": r2, "spearman_ic": ic, **rough})
                pb = md[f"pred_bin_{mname}"][split]
                mb = metrics_binary(yb, pb)
                primary_rows.append({
                    "market": market, "split": split, "target_type": "binary_topq75_mfe_60",
                    "model": mname, "n": len(idx), "auc": mb["auc"],
                    "brier": mb["brier"], "base_rate": mb["base_rate"]})
            # comparisons all8e vs base_context
            pa = md["pred_cont_all8e"][split]; pb = md["pred_cont_base_context"][split]
            sqa = [(ytrue[k]-pa[k])**2 for k in range(len(idx))]
            sqb = [(ytrue[k]-pb[k])**2 for k in range(len(idx))]
            dm = cluster_dm(sqa, sqb, cl)
            primary_rows.append({
                "market": market, "split": split, "target_type": "comparison_continuous",
                "model": "all8e_vs_base_context", "n": len(idx),
                "mse_a": sum(sqa)/len(sqa), "mse_b": sum(sqb)/len(sqb),
                "mse_improve": sum(sqb)/len(sqb)-sum(sqa)/len(sqa), **dm})
            ba = md["pred_bin_all8e"][split]; bb = md["pred_bin_base_context"][split]
            sqa = [(yb[k]-ba[k])**2 for k in range(len(idx))]
            sqb = [(yb[k]-bb[k])**2 for k in range(len(idx))]
            dmb = cluster_dm(sqa, sqb, cl)
            primary_rows.append({
                "market": market, "split": split, "target_type": "comparison_binary",
                "model": "all8e_vs_base_context", "n": len(idx),
                "brier_a": sum(sqa)/len(sqa), "brier_b": sum(sqb)/len(sqb),
                "brier_improve": sum(sqb)/len(sqb)-sum(sqa)/len(sqa), **dmb})
        # Secondary horizons / quantiles / raw levels
        for h in HORIZONS:
            for mname, feats in (("base_context", md["base"]), ("all8e", md["all"])):
                means, sds, coef = fit_ols_cols(cols, feats, y_log[h], idx_dev)
                for split, idx in (("val", idx_val), ("legacy", idx_leg)):
                    p = predict_ols_cols(cols, feats, means, sds, coef, idx)
                    yt = [y_log[h][i] for i in idx]; yr = [mfe[h][i] for i in idx]
                    mse = sum((yt[k]-p[k])**2 for k in range(len(idx)))/len(idx)
                    my = sum(yt)/len(yt)
                    var = sum((v-my)**2 for v in yt)/len(yt)
                    r2 = 1 - mse/var if var > 0 else 0
                    secondary_rows.append({
                        "market": market, "split": split, "horizon": h,
                        "target_type": "continuous_log_mfe_r60", "model": mname,
                        "n": len(idx), "r2": r2, "mse": mse,
                        "spearman_ic": spearman(p, yr)})
                meansb, sdsb, coefb = fit_ols_cols(cols, feats, y_bin[h], idx_dev)
                for split, idx in (("val", idx_val), ("legacy", idx_leg)):
                    p = predict_ols_cols(cols, feats, meansb, sdsb, coefb, idx)
                    yb = [y_bin[h][i] for i in idx]
                    mb = metrics_binary(yb, p)
                    secondary_rows.append({
                        "market": market, "split": split, "horizon": h,
                        "target_type": "binary_p75_mfe_r60", "model": mname,
                        "n": len(idx), "auc": mb["auc"], "brier": mb["brier"]})
        # Expanding WF 2022-2026 for primary h60 continuous/binary
        pooled_y_cont = []; pooled_y_raw = []; pooled_y_bin = []
        pooled_pred = {m: [] for m in ("base_context", "all8e")}
        pooled_pred_bin = {m: [] for m in ("base_context", "all8e")}
        pooled_cl = []
        for yr in range(2022, 2027):
            tr = [i for i in range(N) if years[i] < yr]
            te = [i for i in range(N) if years[i] == yr]
            if len(tr) < 500 or len(te) < 100:
                continue
            for mname, feats in (("base_context", md["base"]), ("all8e", md["all"])):
                means, sds, coef = fit_ols_cols(cols, feats, y_log[60], tr)
                p = predict_ols_cols(cols, feats, means, sds, coef, te)
                yt = [y_log[60][i] for i in te]
                mse = sum((yt[k]-p[k])**2 for k in range(len(te)))/len(te)
                my = sum(yt)/len(yt); var = sum((v-my)**2 for v in yt)/len(yt)
                r2 = 1 - mse/var if var > 0 else 0
                meansb, sdsb, coefb = fit_ols_cols(cols, feats, y_bin[60], tr)
                pb = predict_ols_cols(cols, feats, meansb, sdsb, coefb, te)
                yb = [y_bin[60][i] for i in te]
                mb = metrics_binary(yb, pb)
                wf_rows.append({"market": market, "year": yr, "model": mname,
                                "n": len(te), "r2_log_mfe60": r2,
                                "spearman_ic": spearman(p, [mfe[60][i] for i in te]),
                                "auc_topq75": mb["auc"], "brier_topq75": mb["brier"]})
                if mname == "base_context":
                    pooled_y_cont.extend(yt)
                    pooled_y_raw.extend(mfe[60][i] for i in te)
                    pooled_y_bin.extend(yb)
                    pooled_cl.extend(clusters[i] for i in te)
                pooled_pred[mname].extend(p)
                pooled_pred_bin[mname].extend(pb)
        if pooled_y_cont:
            for mname in ("base_context", "all8e"):
                p = pooled_pred[mname]; pb = pooled_pred_bin[mname]
                mse = sum((pooled_y_cont[k]-p[k])**2 for k in range(len(p)))/len(p)
                my = sum(pooled_y_cont)/len(pooled_y_cont)
                var = sum((v-my)**2 for v in pooled_y_cont)/len(pooled_y_cont)
                r2 = 1 - mse/var if var > 0 else 0
                mb = metrics_binary(pooled_y_bin, pb)
                wf_rows.append({"market": market, "year": "pooled", "model": mname,
                                "n": len(p), "r2_log_mfe60": r2,
                                "spearman_ic": spearman(p, pooled_y_raw),
                                "auc_topq75": mb["auc"],
                                "brier_topq75": mb["brier"]})
            # pooled comparisons
            pa = pooled_pred["all8e"]; pb = pooled_pred["base_context"]
            sqa = [(pooled_y_cont[k]-pa[k])**2 for k in range(len(pa))]
            sqb = [(pooled_y_cont[k]-pb[k])**2 for k in range(len(pb))]
            dm = cluster_dm(sqa, sqb, pooled_cl)
            wf_rows.append({"market": market, "year": "pooled",
                            "model": "all8e_vs_base_context_cont",
                            "n": len(pa), "mse_a": sum(sqa)/len(pa),
                            "mse_b": sum(sqb)/len(pb),
                            "mse_improve": sum(sqb)/len(pb)-sum(sqa)/len(pa),
                            **dm})
            ba = pooled_pred_bin["all8e"]; bb = pooled_pred_bin["base_context"]
            sqa = [(pooled_y_bin[k]-ba[k])**2 for k in range(len(ba))]
            sqb = [(pooled_y_bin[k]-bb[k])**2 for k in range(len(bb))]
            dmb = cluster_dm(sqa, sqb, pooled_cl)
            wf_rows.append({"market": market, "year": "pooled",
                            "model": "all8e_vs_base_context_bin",
                            "n": len(ba), "brier_a": sum(sqa)/len(ba),
                            "brier_b": sum(sqb)/len(bb),
                            "brier_improve": sum(sqb)/len(bb)-sum(sqa)/len(ba),
                            **dmb})
    # BH primary q on val 4 tests: continuous comparison + binary comparison per market
    prim_idx = [k for k, r in enumerate(primary_rows)
                if r.get("split") == "val" and
                r.get("target_type") in ("comparison_continuous", "comparison_binary")]
    qvals = bh_fdr([primary_rows[k]["dm_p"] for k in prim_idx])
    for k, q in zip(prim_idx, qvals):
        primary_rows[k]["q_primary"] = q
    # write CSVs with union fields
    def write_rows(path, rows):
        if not rows:
            return
        keys = []
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys, restval="")
            w.writeheader(); w.writerows(rows)
    write_rows(d / "os1_primary_results.csv", primary_rows)
    write_rows(d / "os1_secondary_results.csv", secondary_rows)
    write_rows(d / "os1_wf_results.csv", wf_rows)
    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v): return ""
            return f"{v:.{nd}f}"
        return str(v)
    rep = [
        "# OS-1 — Causal CE-2 features for overshoot/MFE prediction",
        "",
        f"- FX events={details['FX']['N']} clusters={details['FX']['clusters']} (dev/val/legacy {details['FX']['dev']}/{details['FX']['val']}/{details['FX']['legacy']}); "
        f"NQ events={details['NQ']['N']} clusters={details['NQ']['clusters']} (dev/val/legacy {details['NQ']['dev']}/{details['NQ']['val']}/{details['NQ']['legacy']}).",
        f"- Dev MFE_60 R60 median/p75: FX {details['FX']['mfe_med_60']:.3f}/{details['FX']['mfe_p75_60']:.3f}, NQ {details['NQ']['mfe_med_60']:.3f}/{details['NQ']['mfe_p75_60']:.3f}; MFE targets recomputed from M1 highs/lows after decision close.",
        "- Models per market: B0 base_context (27) vs B1 all8e (53, +HAR4+wavelet10+quadratic10+HMM2), OLS on log1p(MFE_60_R60); primary binary top-quartile OLS probability; dev 2020-2023 fit; val 2024-2025, legacy 2026; expanding WF 2022-2026; day/pair-day cluster DM; BH primary family 4 tests.",
        "",
        "## 1. Primary continuous log1p(MFE_60_R60)",
        "",
        "| market | split | model | n | R2 | MSE | MAE | Spearman IC | IC boot CI |",
        "|---|---|---|---:|---:|---:|---:|---:|---|",
    ]
    for r in primary_rows:
        if r.get("target_type") == "continuous_log_mfe_60" and r.get("split") in ("val", "legacy"):
            ci = (f"{fn(r.get('ic_ci_lo'))}..{fn(r.get('ic_ci_hi'))}"
                  if r.get("ic_ci_lo") is not None else "")
            rep.append(f"| {r['market']} | {r['split']} | {r['model']} | {r['n']} "
                       f"| {fn(r.get('r2'))} | {fn(r.get('mse'))} | {fn(r.get('mae'))} "
                       f"| {fn(r.get('spearman_ic'))} | {ci} |")
    rep.extend([
        "",
        "## 2. Primary binary top-quartile MFE_60",
        "",
        "| market | split | model | n | AUC | Brier | base rate |",
        "|---|---|---|---:|---:|---:|---:|",
    ])
    for r in primary_rows:
        if r.get("target_type") == "binary_topq75_mfe_60" and r.get("split") in ("val", "legacy"):
            rep.append(f"| {r['market']} | {r['split']} | {r['model']} | {r['n']} "
                       f"| {fn(r.get('auc'))} | {fn(r.get('brier'))} | {fn(r.get('base_rate'))} |")
    rep.extend([
        "",
        "## 3. Primary comparisons (all8e vs base_context; positive improve = B1 better)",
        "",
        "| market | split | target | n | A | B | improve | DM t | p | q |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in primary_rows:
        if r.get("target_type") == "comparison_continuous":
            rep.append(f"| {r['market']} | {r['split']} | log MFE60 MSE | {r['n']} "
                       f"| {fn(r.get('mse_a'))} | {fn(r.get('mse_b'))} | {fn(r.get('mse_improve'))} "
                       f"| {fn(r.get('dm_t'),2)} | {fn(r.get('dm_p'))} | {fn(r.get('q_primary'))} |")
        elif r.get("target_type") == "comparison_binary":
            rep.append(f"| {r['market']} | {r['split']} | topq75 Brier | {r['n']} "
                       f"| {fn(r.get('brier_a'))} | {fn(r.get('brier_b'))} | {fn(r.get('brier_improve'))} "
                       f"| {fn(r.get('dm_t'),2)} | {fn(r.get('dm_p'))} | {fn(r.get('q_primary'))} |")
    rep.extend([
        "",
        "## 4. WF pooled 2022-2026 and secondary horizons",
        "",
    ])
    for r in wf_rows:
        if r.get("year") == "pooled" and r.get("model") in ("base_context", "all8e"):
            rep.append(f"- {r['market']} WF pooled {r['model']}: n={r['n']} R2={fn(r.get('r2_log_mfe60'))} "
                       f"IC={fn(r.get('spearman_ic'))} AUC={fn(r.get('auc_topq75'))} Brier={fn(r.get('brier_topq75'))}")
        elif r.get("year") == "pooled" and r.get("model", "").startswith("all8e_vs"):
            rep.append(f"- {r['market']} {r['model']}: improve={fn(r.get('mse_improve', r.get('brier_improve')))} "
                       f"DM t={fn(r.get('dm_t'),2)} p={fn(r.get('dm_p'))}")
    rep.extend(["", "Secondary horizon CSV: `os1_secondary_results.csv`; WF yearly: `os1_wf_results.csv`.", ""])
    (d / "os1_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote OS1 report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
