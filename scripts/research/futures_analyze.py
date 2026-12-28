#!/usr/bin/env python3
"""FUT-1 analysis — NQ/GC Level 1 event study + NQ CE-2 Level 2 model/signals."""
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
import futures_events as FE
import futures_ce2_features as FC
from rl1_analyze import bh_fdr, diff_stats, group_stats, quantile
from pp2c_analyze import fit_ols_cols, predict_ols_cols, metrics_binary, cluster_dm

METRICS = ["fret", "mfe", "mae", "retin", "peff", "cons"]
HORIZON = 60
SKIP_NEG = {"retin"}
BASE_CONTEXT = FE.BASE_FEATS + FE.CONTEXT_FEATS
ALL8E = BASE_CONTEXT + FC.ALL_8E_FEATS


def load_rl_file(path):
    metrics = {m: array("d") for m in METRICS}
    is_ct = bytearray()
    period = []; pair = []
    clusters = array("i"); cmap = {}
    n = 0
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            n += 1
            is_ct.append(1 if row["is_control"] == "1" else 0)
            period.append(row["period"])
            p = row["pair"]
            day = int(float(row["trade_day"]))
            ck = (p, day)
            cid = cmap.get(ck)
            if cid is None:
                cid = len(cmap); cmap[ck] = cid
            clusters.append(cid)
            for m in METRICS:
                v = row.get(f"{m}_{HORIZON}", "")
                try:
                    metrics[m].append(float(v) if v not in ("", None) else float("nan"))
                except ValueError:
                    metrics[m].append(float("nan"))
    ev = [i for i in range(n) if is_ct[i] == 0 and period[i] in ("dev", "val", "legacy")]
    ct = [i for i in range(n) if is_ct[i] == 1 and period[i] in ("dev", "val", "legacy")]
    return {"n": n, "ev": ev, "ct": ct, "period": period,
            "clusters": clusters, "metrics": metrics, "nclusters": len(cmap)}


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


def quantile_cut(sorted_vals, q):
    n = len(sorted_vals)
    pos = q * (n - 1)
    lo = int(math.floor(pos)); hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    f = pos - lo
    return sorted_vals[lo] * (1 - f) + sorted_vals[hi] * f


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=CM.OUT_ROOT / "futures")
    ap.add_argument("--wild-reps", type=int, default=2000)
    args = ap.parse_args()
    d = args.data_dir
    t0 = time.time()
    # ---- Level 1 NQ/GC event vs matched controls h60 ----
    rl_rows = []
    for sym in ("NQ", "GC"):
        path = d / f"events_{sym}.csv.gz"
        if not path.exists():
            continue
        D = load_rl_file(path)
        for m in METRICS:
            st = diff_stats(D["metrics"][m], D["ev"], D["ct"], D["clusters"],
                            skip_negative=(m in SKIP_NEG))
            rl_rows.append({"symbol": sym, "metric": m, **st})
        # period splits secondary
        for per in ("dev", "val", "legacy"):
            evp = [i for i in D["ev"] if D["period"][i] == per]
            ctp = [i for i in D["ct"] if D["period"][i] == per]
            if len(evp) < 20 or len(ctp) < 20:
                continue
            for m in METRICS:
                st = diff_stats(D["metrics"][m], evp, ctp, D["clusters"],
                                skip_negative=(m in SKIP_NEG))
                rl_rows.append({"symbol": sym, "metric": f"{m}_60__{per}", **st})
        print(f"RL {sym} n={D['n']} clusters={D['nclusters']} elapsed={time.time()-t0:.1f}s",
              flush=True)
    # BH only primary 6 per symbol
    for sym in ("NQ", "GC"):
        idx = [k for k, r in enumerate(rl_rows)
               if r["symbol"] == sym and r["metric"] in METRICS]
        if idx:
            qs = bh_fdr([rl_rows[k]["p"] for k in idx])
            for k, q in zip(idx, qs):
                rl_rows[k]["q"] = q
    CM.write_csv(d / "fut1_level1_h60.csv", rl_rows,
                 fieldnames=list(rl_rows[0].keys()) if rl_rows else None)

    # ---- Level 2 NQ CE model ----
    ce_path = d / "events_ce2_NQ.csv.gz"
    rows = []
    with gzip.open(ce_path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            rows.append(row)
    valid_rows = [r for r in rows
                  if r.get("period") in ("dev", "val", "legacy") and
                  int(float(r.get("valid_8e", "0"))) == 1 and
                  int(float(r.get("avail_m1", "0"))) >= 240]
    N = len(valid_rows)
    cols = {f: array("d") for f in ALL8E}
    y = array("b")
    year = array("h")
    per = []
    day_arr = array("i")
    key_arr = array("q")
    for row in valid_rows:
        for ft in ALL8E:
            v = row.get(ft, "")
            cols[ft].append(float(v) if v not in ("", None) else 0.0)
        y.append(int(float(row["rev240_M1"])))
        key_arr.append(int(float(row["event_key"])))
        do = int(float(row["day_ord"]))
        yr = int(float(row["event_year"]))
        year.append(yr); per.append(row["period"]); day_arr.append(do)
    cmap = {}; clusters = array("i")
    for i, do in enumerate(day_arr):
        cid = cmap.get(do)
        if cid is None:
            cid = len(cmap); cmap[do] = cid
        clusters.append(cid)
    print(f"CE NQ valid_model={N} clusters={len(cmap)} elapsed={time.time()-t0:.1f}s",
          flush=True)
    idx_dev = [i for i in range(N) if per[i] == "dev"]
    idx_val = [i for i in range(N) if per[i] == "val"]
    idx_leg = [i for i in range(N) if per[i] == "legacy"]
    models = {}
    for mname, feats in (("base_context", BASE_CONTEXT), ("all8e", ALL8E)):
        means, sds, coef = fit_ols_cols(cols, feats, y, idx_dev)
        pr = predict_ols_cols(cols, feats, means, sds, coef, list(range(N)))
        models[mname] = {"means": means, "sds": sds, "coef": coef, "prob": pr}
        print(f"fit {mname} feats={len(feats)} n_dev={len(idx_dev)} "
              f"elapsed={time.time()-t0:.1f}s", flush=True)
    # model metrics and comparisons
    model_rows = []; comp_rows = []
    for split, idx in (("dev", idx_dev), ("val", idx_val), ("legacy", idx_leg)):
        ye = [y[i] for i in idx]
        cl = [clusters[i] for i in idx]
        preds = {}
        for mname, feats in (("base_context", BASE_CONTEXT), ("all8e", ALL8E)):
            p = [models[mname]["prob"][i] for i in idx]
            preds[mname] = p
            mm = metrics_binary(ye, p)
            model_rows.append({"split": split, "model": mname, "n": len(ye),
                               "base_rate": mm["base_rate"], "auc": mm["auc"],
                               "brier": mm["brier"], "r2": mm["r2"]})
        pa = preds["all8e"]; pb = preds["base_context"]
        ma = metrics_binary(ye, pa); mb = metrics_binary(ye, pb)
        sqa = [(ye[k]-pa[k])**2 for k in range(len(ye))]
        sqb = [(ye[k]-pb[k])**2 for k in range(len(ye))]
        dm = cluster_dm(sqa, sqb, cl)
        rec = {"split": split, "comparison": "all8e_vs_base_context",
               "n": len(ye), "auc_a": ma["auc"], "auc_b": mb["auc"],
               "delta_auc": ma["auc"]-mb["auc"], "brier_a": ma["brier"],
               "brier_b": mb["brier"], "delta_brier": mb["brier"]-ma["brier"],
               **dm}
        if split in ("val", "legacy"):
            rec["wild_p"] = wild_cluster_sign_p(
                [sqb[k]-sqa[k] for k in range(len(ye))], cl,
                reps=args.wild_reps, seed=4000 + (0 if split == "val" else 10))
        comp_rows.append(rec)
    # WF 2022-2026 for both models (target M1), all8e primary comparison
    wf_year_rows = []; pooled = {m: [] for m in ("base_context", "all8e")}
    pooled_y = []; pooled_cl = []
    for yr in range(2022, 2027):
        tr = [i for i in range(N) if year[i] < yr]
        te = [i for i in range(N) if year[i] == yr]
        if len(tr) < 500 or len(te) < 100:
            continue
        yte = [y[i] for i in te]
        for mname, feats in (("base_context", BASE_CONTEXT), ("all8e", ALL8E)):
            means, sds, coef = fit_ols_cols(cols, feats, y, tr)
            p = predict_ols_cols(cols, feats, means, sds, coef, te)
            mm = metrics_binary(yte, p)
            wf_year_rows.append({"year": yr, "model": mname, "n": len(te), **mm})
            if mname == "base_context":
                pooled_y.extend(yte); pooled_cl.extend(clusters[i] for i in te)
            pooled[mname].extend(p)
        print(f"WF {yr} train={len(tr)} test={len(te)} elapsed={time.time()-t0:.1f}s",
              flush=True)
    wf_comp = []
    if pooled_y:
        ma = metrics_binary(pooled_y, pooled["all8e"])
        mb = metrics_binary(pooled_y, pooled["base_context"])
        sqa = [(pooled_y[k]-pooled["all8e"][k])**2 for k in range(len(pooled_y))]
        sqb = [(pooled_y[k]-pooled["base_context"][k])**2 for k in range(len(pooled_y))]
        dm = cluster_dm(sqa, sqb, pooled_cl)
        wf_comp = [{"comparison": "all8e_vs_base_context", "n": len(pooled_y),
                    "auc_a": ma["auc"], "auc_b": mb["auc"],
                    "delta_auc": ma["auc"]-mb["auc"], "brier_a": ma["brier"],
                    "brier_b": mb["brier"], "delta_brier": mb["brier"]-ma["brier"],
                    **dm}]
    CM.write_csv(d / "fut1_level2_models.csv", model_rows)
    CM.write_csv(d / "fut1_level2_comparisons.csv", comp_rows)
    CM.write_csv(d / "fut1_level2_wf_yearly.csv", wf_year_rows)
    CM.write_csv(d / "fut1_level2_wf_comparisons.csv", wf_comp)
    # probabilities + masks for L3 signals (all8e fixed dev-fit and yearly WF)
    prob_fixed = models["all8e"]["prob"]
    dev_probs = sorted(prob_fixed[i] for i in idx_dev)
    cut80 = quantile_cut(dev_probs, 0.80); cut90 = quantile_cut(dev_probs, 0.90)
    prob_wf = [float("nan")] * N
    for yr in range(2022, 2027):
        tr = [i for i in range(N) if year[i] < yr]
        te = [i for i in range(N) if year[i] == yr]
        if not tr or not te:
            continue
        means, sds, coef = fit_ols_cols(cols, ALL8E, y, tr)
        p = predict_ols_cols(cols, ALL8E, means, sds, coef, te)
        for i, v in zip(te, p):
            prob_wf[i] = v

    def mask_of(p):
        m = 1
        if p >= cut80: m |= 2
        if p >= cut90: m |= 4
        if p >= 0.70: m |= 8
        if p >= 0.80: m |= 16
        return m

    thr = {"dev_p80": cut80, "dev_p90": cut90, "n_dev": len(idx_dev)}
    (d / "fut1_signals_thresholds.json").write_text(
        __import__("json").dumps(thr, indent=2), encoding="utf-8")
    sig_path = d / "fut1_signals_NQ.csv.gz"
    sig_fields = ["event_id", "event_key", "side", "period", "year",
                  "r60_bps", "depth_bps", "level_type", "level_family",
                  "prob_fixed", "prob_wf", "mask_fixed", "mask_wf"]
    with gzip.open(sig_path, "wt", newline="", encoding="utf-8", compresslevel=6) as f:
        w = csv.DictWriter(f, fieldnames=sig_fields)
        w.writeheader()
        for i, row in enumerate(valid_rows):
            pf = prob_fixed[i]; pw = prob_wf[i]
            rec = {
                "event_id": row["event_id"], "event_key": row["event_key"],
                "side": row["side"], "period": row["period"],
                "year": row["event_year"], "r60_bps": row["r60_bps"],
                "depth_bps": row["depth_bps"], "level_type": row["level_type"],
                "level_family": row["level_family"],
                "prob_fixed": round(pf, 8),
                "prob_wf": round(pw, 8) if math.isfinite(pw) else "",
                "mask_fixed": mask_of(pf),
                "mask_wf": (mask_of(pw) if 2022 <= year[i] <= 2026 and
                            math.isfinite(pw) else 0),
            }
            w.writerow(rec)
    print(f"Wrote signals rows={N} thresholds={thr} elapsed={time.time()-t0:.1f}s",
          flush=True)
    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v):
                return ""
            return f"{v:.{nd}f}"
        return str(v)
    rep = [
        "# FUT-1 — NQ/GC futures Level 1 event study & NQ CE-2 Level 2 model",
        "",
        "- NQ primary futures 1m continuous 2016-2026; GC recent 2025-09..2026-10 external only; dev 2020-2023, val 2024-2025, legacy 2026; expanding WF 2022-2026.",
        "",
        "## 1. Level 1 h60 event minus matched control",
        "",
        "| symbol | metric | n ev | n ct | event | control | diff | SE | z | p | q |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rl_rows:
        if r["metric"] not in METRICS:
            continue
        rep.append(f"| {r['symbol']} | {r['metric']} | {r.get('n_ev','')} | {r.get('n_ct','')} "
                   f"| {fn(r.get('ev_mean'))} | {fn(r.get('ct_mean'))} | {fn(r.get('diff'))} "
                   f"| {fn(r.get('se'))} | {fn(r.get('z'),2)} | {fn(r.get('p'))} | {fn(r.get('q'))} |")
    rep.extend([
        "",
        "## 2. Level 2 NQ CE-2 target rev240_M1 performance",
        "",
        "| split | model | n | base rate | AUC | Brier | R2 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in model_rows:
        rep.append(f"| {r['split']} | {r['model']} | {r['n']} | {fn(r['base_rate'])} "
                   f"| {fn(r['auc'])} | {fn(r['brier'])} | {fn(r['r2'])} |")
    rep.extend([
        "",
        "| split | comparison | n | AUC A | AUC B | dAUC | Brier A | Brier B | dBrier | DM t | p | wild p |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in comp_rows:
        rep.append(f"| {r['split']} | {r['comparison']} | {r['n']} | {fn(r['auc_a'])} "
                   f"| {fn(r['auc_b'])} | {fn(r['delta_auc'])} | {fn(r['brier_a'])} "
                   f"| {fn(r['brier_b'])} | {fn(r['delta_brier'])} | {fn(r['dm_t'],2)} "
                   f"| {fn(r['dm_p'])} | {fn(r.get('wild_p'))} |")
    if wf_comp:
        r = wf_comp[0]
        rep.append(f"\nWF pooled 2022-2026 ({r['n']}): all8e AUC {fn(r['auc_a'])} vs base_context "
                   f"{fn(r['auc_b'])} (dAUC {fn(r['delta_auc'])}), Brier {fn(r['brier_a'])} vs "
                   f"{fn(r['brier_b'])}, DM t {fn(r['dm_t'],2)} p {fn(r['dm_p'])}")
    rep.extend(["", f"- Signals thresholds: dev p80={thr['dev_p80']:.5f}, dev p90={thr['dev_p90']:.5f}; n_dev={thr['n_dev']}.",
                "", "Limitations: continuous vendor futures data (roll adjustment unverified), no historical bid/ask; costs modelled separately in FUT-1 L3 with tick-round-trip scenarios; no PnL claim here.", ""])
    (d / "fut1_report_rl_ce.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote FUT1 RL/CE report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
