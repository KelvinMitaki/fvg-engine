#!/usr/bin/env python3
"""OS-1 pre-registered secondary checks not in the primary script.

- binary dev-median (p50) exceedance across h=15..240
- continuous total level overshoot log1p(depth_r60 + MFE_h_R60) across h
- continuous log1p(MFE_h_bps) across h and raw-bps h60 regression
- calibration by predicted-score decile for the primary all8e h60 endpoints

Same data, features, splits, dev-fit OLS and cluster-DM inference as OS-1.
Secondary/exploratory only; no PnL.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
import time
from array import array
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
from os1_analyze import (
    HORIZONS, FX_FEATS, FX_BASE, NQ_FEATS, NQ_BASE,
    load_targets, load_features, quantile_cut, spearman,
    cluster_spearman_boot,
)
from pp2c_analyze import (
    fit_ols_cols, predict_ols_cols, metrics_binary, cluster_dm,
)
from rl1_analyze import bh_fdr


def decile_rows(pred, actual_bps, actual_mfe, y_bin, pred_bin, n=10):
    order = sorted(range(len(pred)), key=lambda i: pred[i])
    rows = []
    for d in range(n):
        lo = d * len(order) // n
        hi = (d + 1) * len(order) // n
        idxs = order[lo:hi]
        if not idxs:
            continue
        rows.append({
            "decile": d + 1, "n": len(idxs),
            "pred_mean": sum(pred[i] for i in idxs) / len(idxs),
            "actual_mfe60_mean": sum(actual_mfe[i] for i in idxs) / len(idxs),
            "actual_bps60_mean": sum(actual_bps[i] for i in idxs) / len(idxs),
            "pred_prob_mean": sum(pred_bin[i] for i in idxs) / len(idxs),
            "obs_topq75_rate": sum(y_bin[i] for i in idxs) / len(idxs),
        })
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path,
                    default=CM.OUT_ROOT / "overshoot")
    ap.add_argument("--boot-reps", type=int, default=200)
    args = ap.parse_args()
    d = args.data_dir
    t0 = time.time()
    extra_rows = []
    cal_rows = []
    markets = {}
    # load per market once
    fx_rows = load_targets(d / "os1_targets_FX.csv.gz")
    nq_rows = load_targets(d / "os1_targets_NQ.csv.gz")
    for market, rows, ev_path, base, allf in (
        ("FX", fx_rows, CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz",
         FX_BASE, FX_FEATS),
        ("NQ", nq_rows, CM.OUT_ROOT / "futures/events_ce2_NQ.csv.gz",
         NQ_BASE, NQ_FEATS),
    ):
        N = len(rows)
        cols, _ = load_features(ev_path, allf, [r["event_id"] for r in rows])
        periods = [r["period"] for r in rows]
        years = array("h", (int(float(r["year"])) for r in rows))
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
        mfe = {h: [float(r[f"mfe_{h}_r60"]) if r[f"mfe_{h}_r60"] != ""
                   else float("nan") for r in rows] for h in HORIZONS}
        bps = {h: [float(r[f"mfe_{h}_bps"]) if r[f"mfe_{h}_bps"] != ""
                   else float("nan") for r in rows] for h in HORIZONS}
        depth = [float(r["depth_r60"]) for r in rows]
        cuts = {}
        for h in HORIZONS:
            s = sorted(mfe[h][i] for i in idx_dev)
            cuts[h] = {"p50": quantile_cut(s, 0.50),
                       "p75": quantile_cut(s, 0.75)}
        print(f"[{market}] loaded N={N} elapsed={time.time()-t0:.1f}s",
              flush=True)

        def run_target(tag, y, idx_eval_splits=("val", "legacy")):
            preds = {}
            for mname, feats in (("base_context", base), ("all8e", allf)):
                means, sds, coef = fit_ols_cols(cols, feats, y, idx_dev)
                preds[mname] = {}
                for split, idx in (("val", idx_val), ("legacy", idx_leg)):
                    p = predict_ols_cols(cols, feats, means, sds, coef, idx)
                    preds[mname][split] = p
                    yt = [y[i] for i in idx]
                    mse = sum((yt[k] - p[k]) ** 2 for k in range(len(idx))) / len(idx)
                    mae = sum(abs(yt[k] - p[k]) for k in range(len(idx))) / len(idx)
                    my = sum(yt) / len(yt)
                    var = sum((v - my) ** 2 for v in yt) / len(yt)
                    extra_rows.append({
                        "market": market, "split": split, "target": tag,
                        "model": mname, "n": len(idx),
                        "mse": mse, "mae": mae,
                        "r2": 1 - mse / var if var > 0 else 0.0,
                        "spearman_ic": spearman(p, yt),
                    })
                cl = [clusters[i] for i in idx_val]
                yt = [y[i] for i in idx_val]
                sqa = [(yt[k] - preds[mname]["val"][k]) ** 2 for k in range(len(idx_val))]
                if mname == "all8e":
                    sqa_all = sqa
                else:
                    sqa_base = sqa
            cl = [clusters[i] for i in idx_val]
            dm = cluster_dm(sqa_all, sqa_base, cl)
            extra_rows.append({
                "market": market, "split": "val", "target": tag,
                "model": "all8e_vs_base_context", "n": len(idx_val),
                "mse_a": sum(sqa_all) / len(sqa_all),
                "mse_b": sum(sqa_base) / len(sqa_base),
                "mse_improve": sum(sqa_base) / len(sqa_base) - sum(sqa_all) / len(sqa_all),
                **dm,
            })

        # p50 binary across horizons
        for h in HORIZONS:
            y = [1 if mfe[h][i] >= cuts[h]["p50"] else 0 for i in range(N)]
            preds = {}
            for mname, feats in (("base_context", base), ("all8e", allf)):
                means, sds, coef = fit_ols_cols(cols, feats, y, idx_dev)
                preds[mname] = {}
                for split, idx in (("val", idx_val), ("legacy", idx_leg)):
                    p = predict_ols_cols(cols, feats, means, sds, coef, idx)
                    preds[mname][split] = p
                    yb = [y[i] for i in idx]
                    mb = metrics_binary(yb, p)
                    extra_rows.append({
                        "market": market, "split": split,
                        "target": f"binary_p50_mfe_{h}", "model": mname,
                        "n": len(idx), "auc": mb["auc"], "brier": mb["brier"],
                        "base_rate": mb["base_rate"],
                    })
            cl = [clusters[i] for i in idx_val]
            yb = [y[i] for i in idx_val]
            sqa = [(yb[k] - preds["all8e"]["val"][k]) ** 2 for k in range(len(idx_val))]
            sqb = [(yb[k] - preds["base_context"]["val"][k]) ** 2 for k in range(len(idx_val))]
            dm = cluster_dm(sqa, sqb, cl)
            extra_rows.append({
                "market": market, "split": "val", "target": f"binary_p50_mfe_{h}",
                "model": "all8e_vs_base_context", "n": len(idx_val),
                "mse_a": sum(sqa) / len(sqa), "mse_b": sum(sqb) / len(sqb),
                "mse_improve": sum(sqb) / len(sqb) - sum(sqa) / len(sqa),
                **dm,
            })
            print(f"[{market}] p50 h{h} done elapsed={time.time()-t0:.1f}s",
                  flush=True)
        # total level overshoot log1p(depth + MFE_h) and log bps across horizons
        for h in HORIZONS:
            y_os = [math.log1p(max(0.0, depth[i] + mfe[h][i])) for i in range(N)]
            run_target(f"log_total_overshoot_{h}", y_os)
            y_bps = [math.log1p(max(0.0, bps[h][i])) for i in range(N)]
            run_target(f"log_mfe_bps_{h}", y_bps)
            print(f"[{market}] overshoot/bps h{h} done elapsed={time.time()-t0:.1f}s",
                  flush=True)
        # raw bps h60 OLS (linear scale, report R2/MAE)
        y_raw = [bps[60][i] for i in range(N)]
        preds = {}
        for mname, feats in (("base_context", base), ("all8e", allf)):
            means, sds, coef = fit_ols_cols(cols, feats, y_raw, idx_dev)
            for split, idx in (("val", idx_val), ("legacy", idx_leg)):
                p = predict_ols_cols(cols, feats, means, sds, coef, idx)
                yt = [y_raw[i] for i in idx]
                mse = sum((yt[k] - p[k]) ** 2 for k in range(len(idx))) / len(idx)
                mae = sum(abs(yt[k] - p[k]) for k in range(len(idx))) / len(idx)
                my = sum(yt) / len(yt)
                var = sum((v - my) ** 2 for v in yt) / len(yt)
                extra_rows.append({
                    "market": market, "split": split, "target": "raw_bps_mfe_60",
                    "model": mname, "n": len(idx), "mse": mse, "mae": mae,
                    "r2": 1 - mse / var if var > 0 else 0.0,
                    "spearman_ic": spearman(p, yt),
                })
        # calibration for primary h60 all8e continuous + topq75
        y_log = [math.log1p(max(0.0, mfe[60][i])) for i in range(N)]
        y_bin = [1 if mfe[60][i] >= cuts[60]["p75"] else 0 for i in range(N)]
        mc, sc, cc = fit_ols_cols(cols, allf, y_log, idx_dev)
        mb, sb, cb = fit_ols_cols(cols, allf, y_bin, idx_dev)
        for split, idx in (("val", idx_val), ("legacy", idx_leg)):
            pc = predict_ols_cols(cols, allf, mc, sc, cc, idx)
            pb = predict_ols_cols(cols, allf, mb, sb, cb, idx)
            dr = decile_rows(pc, [bps[60][i] for i in idx],
                             [mfe[60][i] for i in idx],
                             [y_bin[i] for i in idx], pb)
            for row in dr:
                row.update({"market": market, "split": split})
                cal_rows.append(row)
        print(f"[{market}] calibration done elapsed={time.time()-t0:.1f}s",
              flush=True)
    def write_rows(path, rows):
        keys = []
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys, restval="")
            w.writeheader(); w.writerows(rows)
    write_rows(d / "os1_secondary_extra.csv", extra_rows)
    write_rows(d / "os1_calibration.csv", cal_rows)
    # brief report
    def fn(v, nd=4):
        if isinstance(v, float):
            return f"{v:.{nd}f}" if math.isfinite(v) else ""
        return str(v)
    rep = [
        "# OS-1 secondary extras — p50 exceedance, total overshoot, bps, calibration",
        "",
        "Pre-registered secondary/exploratory checks; no PnL claims. Models dev-fit OLS (base_context/all8e), val 2024-2025 and legacy 2026, day/pair-day cluster DM.",
        "",
        "## all8e vs base_context on secondary targets (val)",
        "",
        "| market | target | n | improve(MSE) | DM t | p |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in extra_rows:
        if r.get("model") == "all8e_vs_base_context" and r["split"] == "val":
            rep.append(f"| {r['market']} | {r['target']} | {r['n']} "
                       f"| {fn(r.get('mse_improve'),6)} | {fn(r.get('dm_t'),2)} "
                       f"| {fn(r.get('dm_p'))} |")
    rep.extend([
        "",
        "## all8e val metrics by target",
        "",
        "| market | target | n | R2 | IC | AUC | Brier |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in extra_rows:
        if r.get("model") == "all8e" and r["split"] == "val":
            rep.append(f"| {r['market']} | {r['target']} | {r['n']} "
                       f"| {fn(r.get('r2'))} | {fn(r.get('spearman_ic'))} "
                       f"| {fn(r.get('auc'))} | {fn(r.get('brier'))} |")
    rep.extend([
        "",
        "## Calibration (all8e h60, val): decile 1 = lowest predicted",
        "",
        "| market | decile | n | pred logMFE | actual MFE60 R60 | actual bps | pred P(topq75) | obs topq75 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in cal_rows:
        if r["split"] == "val":
            rep.append(f"| {r['market']} | {r['decile']} | {r['n']} "
                       f"| {fn(r['pred_mean'])} | {fn(r['actual_mfe60_mean'])} "
                       f"| {fn(r['actual_bps60_mean'])} | {fn(r['pred_prob_mean'])} "
                       f"| {fn(r['obs_topq75_rate'])} |")
    rep.append("")
    (d / "os1_secondary_extra.md").write_text("\n".join(rep) + "\n",
                                              encoding="utf-8")
    print(f"Wrote OS-1 secondary extras elapsed={time.time()-t0:.1f}s",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
