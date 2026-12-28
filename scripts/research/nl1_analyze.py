#!/usr/bin/env python3
"""NL-1 — constrained nonlinear/interaction models on CE-2 features.

Markets: FX7 CE-2 events (valid_8e) and NQ FUT-1 events (valid_8e) joined to
OS-1 targets. Primary target rev240_M1; secondary OS-1 log1p(MFE_60_R60).

Models (per market, dev fit):
  L-ALL8E  : linear OLS on 53 all8e features (baseline)
  NL-GAM   : all8e + additive dev-quartile bin dummies for depth_r60, log_r60,
             lrv1/lrv15/lrv1h/lrv1d, ctx_pe_60, wave_short, wave_long
             + level_group one-hot + session_bucket one-hot (ridge lam=.01*n)
  NL-INTER : baseline linear prediction + shrunk residual coarse-cell means
             cells = level_group x session_bucket x depth_tercile x
             har_regime(lrv1d tercile) x wave_regime(wave_long tercile);
             delta=sum_resid_dev/(n_dev+50)
  NL-GBM   : 40 gradient-boosted stumps, lr .08, min_leaf 50, 16 dev quantile
             bins per feature, 21 compact features.
All dev bins/categories frozen for val/legacy/WF; WF model coefficients refit
on prior years only. Binary predictions clipped [0,1] for all models in NL
comparison. Outputs in data/research/nonlinear/.
"""
from __future__ import annotations

import argparse
import bisect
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
import multi_resolution_har as HAR
from os1_analyze import (
    FX_FEATS, NQ_FEATS, load_targets, load_features, quantile_cut, spearman,
)
from pp2c_analyze import (
    fit_ols_cols, predict_ols_cols, metrics_binary, cluster_dm,
)
from rl1_analyze import bh_fdr

GROUPS = ["open", "prev_day", "prev_week", "prev_month", "session_hl", "other"]
SESSION_BUCKETS = [("0-6", 0, 7), ("7-11", 7, 12), ("12-15", 12, 16),
                   ("16-23", 16, 24)]
GAM_VARS = ["depth_r60", "log_r60", "lrv1", "lrv15", "lrv1h", "lrv1d",
            "ctx_pe_60", "wave_short", "wave_long"]
GBM_NUM = ["depth_r60", "log_r60", "atr60_r60", "lrv1", "lrv15", "lrv1h",
           "lrv1d", "lw1", "lw3", "lw5", "lw8", "lw10", "ctx_ret_15_r60",
           "ctx_range_60_r60", "ctx_pe_60", "ctx_range_240_r60",
           "p_multi_vol", "p_single_1d"]
GBM_CAT = ["level_group_code", "session_bucket_code", "side_code"]
GBM_FEATS = GBM_NUM + GBM_CAT
K_SHRINK = 50.0
N_TREES = 40
LR_GBM = 0.08
MIN_LEAF = 50
N_GBM_BINS = 16


def level_group(lt):
    s = (lt or "").lower()
    if "open" in s:
        return "open"
    if s.startswith("prev_day"):
        return "prev_day"
    if s.startswith("prev_week"):
        return "prev_week"
    if s.startswith("prev_month"):
        return "prev_month"
    if any(x in s for x in ("asia", "london", "ny_", "rth", "overnight")):
        return "session_hl"
    return "other"


def session_bucket(evkey):
    h = ((evkey % 1440) // 60)
    for name, lo, hi in SESSION_BUCKETS:
        if lo <= h < hi:
            return name
    return "16-23"


def fit_ridge_cols(cols, feats, y, idxs, lam_frac=0.01):
    p = len(feats)
    n = len(idxs)
    means = [0.0] * p; sds = [1.0] * p
    for j, f in enumerate(feats):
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
    fcols = [cols[f] for f in feats]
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
    lam = lam_frac * n
    for j in range(p):
        A[j][j] += lam
    for r in range(dim):
        for c in range(r):
            A[r][c] = A[c][r]
    coef = HAR.solve_linear(A, b)
    return means, sds, coef


def make_bin_dummies(vals, dev_idx, qs=(0.25, 0.5, 0.75)):
    dev_sorted = sorted(vals[i] for i in dev_idx)
    edges = []
    for q in qs:
        e = quantile_cut(dev_sorted, q)
        if not edges or e > edges[-1] + 1e-12:
            edges.append(e)
    bins = array("B", (bisect.bisect_right(edges, v) for v in vals))
    ncols = len(edges) + 1
    cols = {}
    for b in range(1, ncols):
        cols[f"b{b}"] = array("d", (1.0 if x == b else 0.0 for x in bins))
    return cols, edges, ncols


def make_dummies(codes, dev_idx, ncat, prefix, drop=0):
    present = sorted(set(codes[i] for i in dev_idx))
    cols = {}
    for c in present:
        if c == drop:
            continue
        cols[f"{prefix}{c}"] = array("d", (1.0 if x == c else 0.0 for x in codes))
    return cols


def code_tercile(vals, dev_idx):
    ds = sorted(vals[i] for i in dev_idx)
    e1 = quantile_cut(ds, 1.0 / 3.0)
    e2 = quantile_cut(ds, 2.0 / 3.0)
    if e2 <= e1:
        e2 = e1 + 1e-12
    out = array("b", (2 if v > e2 else (1 if v > e1 else 0) for v in vals))
    return out, (e1, e2)


def fit_gbm(bin_cols, nbins, train_idx, y, n_trees=N_TREES, lr=LR_GBM,
            min_leaf=MIN_LEAF):
    n = len(train_idx)
    d = len(bin_cols)
    ytr = [y[i] for i in train_idx]
    init = sum(ytr) / n
    pred = [init] * n
    tb = []
    counts = []
    for f in range(d):
        arr = bin_cols[f]
        tf = [arr[i] for i in train_idx]
        tb.append(tf)
        cnt = [0] * nbins[f]
        for b in tf:
            cnt[b] += 1
        counts.append(cnt)
    trees = []
    for it in range(n_trees):
        res = [ytr[i] - pred[i] for i in range(n)]
        best = None
        for f in range(d):
            tf = tb[f]
            nb = nbins[f]
            if nb < 2:
                continue
            sums = [0.0] * nb
            for pos in range(n):
                sums[tf[pos]] += res[pos]
            cnt = counts[f]
            total_c = n
            total_s = sum(sums)
            lc = 0; ls = 0.0
            for t in range(nb - 1):
                lc += cnt[t]; ls += sums[t]
                rc = total_c - lc
                if lc < min_leaf or rc < min_leaf:
                    continue
                rs = total_s - ls
                gain = ls * ls / lc + rs * rs / rc
                if best is None or gain > best[0]:
                    best = (gain, f, t, ls / lc, rs / rc)
        if best is None:
            break
        gain, f, t, lval, rval = best
        lval *= lr; rval *= lr
        trees.append((f, t, lval, rval))
        tf = tb[f]
        for pos in range(n):
            pred[pos] += lval if tf[pos] <= t else rval
    return {"init": init, "trees": trees}


def predict_gbm(model, bin_cols, idxs, clip=False):
    init = model["init"]; trees = model["trees"]
    out = []
    for i in idxs:
        v = init
        for f, t, lval, rval in trees:
            v += lval if bin_cols[f][i] <= t else rval
        if clip:
            if v < 0.0:
                v = 0.0
            elif v > 1.0:
                v = 1.0
        out.append(v)
    return out


def clip_preds(p):
    return [0.0 if v < 0.0 else (1.0 if v > 1.0 else v) for v in p]


def eval_binary_rows(market, target, split, model, idx, y, preds, clusters):
    mb = metrics_binary([y[i] for i in idx], preds)
    return {
        "market": market, "target": target, "split": split, "model": model,
        "n": len(idx), "auc": mb["auc"], "brier": mb["brier"],
        "base_rate": mb["base_rate"],
    }


def eval_cont_rows(market, target, split, model, idx, y, preds):
    n = len(idx)
    yt = [y[i] for i in idx]
    mse = sum((yt[k] - preds[k]) ** 2 for k in range(n)) / n
    mae = sum(abs(yt[k] - preds[k]) for k in range(n)) / n
    my = sum(yt) / n
    var = sum((v - my) ** 2 for v in yt) / n
    r2 = 1.0 - mse / var if var > 0 else 0.0
    ic = spearman(preds, yt)
    return {
        "market": market, "target": target, "split": split, "model": model,
        "n": n, "mse": mse, "mae": mae, "r2": r2, "spearman_ic": ic,
    }


def load_market(market):
    d = CM.OUT_ROOT / "overshoot"
    if market == "FX":
        tpath = d / "os1_targets_FX.csv.gz"
        epath = CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz"
        feats = FX_FEATS
    else:
        tpath = d / "os1_targets_NQ.csv.gz"
        epath = CM.OUT_ROOT / "futures/events_ce2_NQ.csv.gz"
        feats = NQ_FEATS
    rows = load_targets(tpath)
    N = len(rows)
    cols, seen = load_features(epath, feats, [r["event_id"] for r in rows])
    ybin = array("b")
    with gzip.open(epath, "rt", newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        bmap = {}
        for row in rd:
            if row.get("is_control", "0") != "0":
                continue
            if row.get("valid_8e") != "1":
                continue
            if market == "FX":
                try:
                    tt = float(row["tt_M1"]) if row.get("tt_M1") not in ("", None) else -1.0
                except ValueError:
                    tt = -1.0
                bmap[row["event_id"]] = 1 if 0 < tt <= 240 else 0
            else:
                bmap[row["event_id"]] = int(float(row.get("rev240_M1", "0") or 0))
    for r in rows:
        ybin.append(bmap.get(r["event_id"], 0))
    ycont = [math.log1p(max(0.0, float(r["mfe_60_r60"]))) for r in rows]
    periods = [r["period"] for r in rows]
    years = array("h", (int(float(r["year"])) for r in rows))
    event_key = array("q", (int(float(r["event_key"])) for r in rows))
    pair_names = sorted(set(r.get("pair", market) for r in rows))
    pid = {p: i for i, p in enumerate(pair_names)}
    pair_arr = array("b", (pid[r.get("pair", market)] for r in rows))
    lg_codes = array("b", (GROUPS.index(level_group(r["level_type"])) for r in rows))
    sb_names = [x[0] for x in SESSION_BUCKETS]
    sb_map = {n: i for i, n in enumerate(sb_names)}
    sb_codes = array("b", (sb_map[session_bucket(int(float(r["event_key"])))]
                           for r in rows))
    sides = array("b", (0 if int(float(r["side"])) < 0 else 1 for r in rows))
    # derived numeric arrays
    extra = {
        "wave_short": array("d"),
        "wave_long": array("d"),
    }
    for i in range(N):
        extra["wave_short"].append((cols["lw1"][i] + cols["lw2"][i] +
                                    cols["lw3"][i]) / 3.0)
        extra["wave_long"].append((cols["lw8"][i] + cols["lw9"][i] +
                                   cols["lw10"][i]) / 3.0)
    for f in extra:
        cols[f] = extra[f]
    # codes as cols arrays for GBM
    cols["level_group_code"] = array("d", (float(x) for x in lg_codes))
    cols["session_bucket_code"] = array("d", (float(x) for x in sb_codes))
    cols["side_code"] = array("d", (float(x) for x in sides))
    return {
        "market": market, "N": N, "rows": rows, "cols": cols,
        "feats": feats, "ybin": ybin, "ycont": ycont,
        "periods": periods, "years": years, "event_key": event_key,
        "pair_arr": pair_arr, "pair_names": pair_names,
        "lg_codes": lg_codes, "sb_codes": sb_codes,
    }


def build_designs(D):
    cols = D["cols"]; N = D["N"]
    periods = D["periods"]; years = D["years"]
    dev_idx = [i for i in range(N) if periods[i] == "dev"]
    # NL-GAM design
    gam_cols = dict(cols)  # references to existing arrays
    gam_names = list(D["feats"])
    for var in GAM_VARS:
        bcols, edges, nb = make_bin_dummies(cols[var], dev_idx)
        for k, arr in bcols.items():
            name = f"gam_{var}_{k}"
            gam_cols[name] = arr
            gam_names.append(name)
        print(f"  GAM bins {D['market']} {var}: edges={[round(e,4) for e in edges]} "
              f"bins={nb}", flush=True)
    dcols = make_dummies(D["lg_codes"], dev_idx, len(GROUPS), "gam_lg_", drop=0)
    for name, arr in dcols.items():
        gam_cols[name] = arr; gam_names.append(name)
    dcols = make_dummies(D["sb_codes"], dev_idx, len(SESSION_BUCKETS),
                         "gam_sb_", drop=0)
    for name, arr in dcols.items():
        gam_cols[name] = arr; gam_names.append(name)
    # NL-INTER cell codes
    depth_c, depth_edges = code_tercile(cols["depth_r60"], dev_idx)
    har_c, har_edges = code_tercile(cols["lrv1d"], dev_idx)
    wave_c, wave_edges = code_tercile(cols["wave_long"], dev_idx)
    cell_id = array("H")
    for i in range(N):
        c = ((((int(D["lg_codes"][i]) * 4 + int(D["sb_codes"][i])) * 3 +
               int(depth_c[i])) * 3 + int(har_c[i])) * 3 + int(wave_c[i]))
        cell_id.append(c)
    print(f"  INTER {D['market']} tercile edges depth={[round(x,4) for x in depth_edges]} "
          f"har={[round(x,4) for x in har_edges]} wave={[round(x,4) for x in wave_edges]}",
          flush=True)
    # NL-GBM bins (dev quantile edges, frozen)
    gbm_bin_cols = []
    gbm_nbins = []
    for f in GBM_FEATS:
        vals = cols[f]
        dev_s = sorted(vals[i] for i in dev_idx)
        if f in GBM_CAT:
            uniq = sorted(set(dev_s))
            edges = [uniq[k] for k in range(len(uniq) - 1)] if len(uniq) > 1 else []
        else:
            edges = []
            for q in [k / N_GBM_BINS for k in range(1, N_GBM_BINS)]:
                e = quantile_cut(dev_s, q)
                if not edges or e > edges[-1] + 1e-12:
                    edges.append(e)
        b = array("H", (bisect.bisect_right(edges, v) for v in vals))
        gbm_bin_cols.append(b)
        gbm_nbins.append(len(edges) + 1)
    print(f"  GBM bins {D['market']}: " +
          ",".join(f"{f}:{nb}" for f, nb in zip(GBM_FEATS, gbm_nbins)), flush=True)
    return {
        "dev_idx": dev_idx, "gam_cols": gam_cols, "gam_names": gam_names,
        "cell_id": cell_id, "gbm_bin_cols": gbm_bin_cols,
        "gbm_nbins": gbm_nbins, "depth_edges": depth_edges,
        "har_edges": har_edges, "wave_edges": wave_edges,
    }


def fit_predict_linear(cols, feats, y, tr, ev, clip=False):
    means, sds, coef = fit_ols_cols(cols, feats, y, tr)
    ptr = predict_ols_cols(cols, feats, means, sds, coef, tr)
    pev = predict_ols_cols(cols, feats, means, sds, coef, ev)
    if clip:
        ptr = clip_preds(ptr); pev = clip_preds(pev)
    return ptr, pev


def inter_delta(cell_id, y, base_tr, tr):
    sums = defaultdict(float); cnt = defaultdict(int)
    for k, i in enumerate(tr):
        c = cell_id[i]
        sums[c] += y[i] - base_tr[k]
        cnt[c] += 1
    return {c: sums[c] / (cnt[c] + K_SHRINK) for c in sums}


def predict_inter(cell_id, ev, base_ev, delta, clip=False):
    out = [base_ev[k] + delta.get(cell_id[i], 0.0) for k, i in enumerate(ev)]
    return clip_preds(out) if clip else out


def analyze_market(market, d, t0):
    print(f"[{market}] loading...", flush=True)
    D = load_market(market)
    N = D["N"]; cols = D["cols"]; feats = D["feats"]
    periods = D["periods"]; years = D["years"]
    yb = D["ybin"]; yc = D["ycont"]
    print(f"[{market}] N={N} dev/val/legacy="
          f"{sum(1 for p in periods if p=='dev')}/"
          f"{sum(1 for p in periods if p=='val')}/"
          f"{sum(1 for p in periods if p=='legacy')} elapsed={time.time()-t0:.1f}s",
          flush=True)
    des = build_designs(D)
    dev_idx = des["dev_idx"]
    gam_cols = des["gam_cols"]; gam_names = des["gam_names"]
    cell_id = des["cell_id"]
    gbm_bins = des["gbm_bin_cols"]; gbm_nbins = des["gbm_nbins"]
    val_idx = [i for i in range(N) if periods[i] == "val"]
    leg_idx = [i for i in range(N) if periods[i] == "legacy"]
    cmap = {}
    clusters = array("i")
    for i in range(N):
        ck = (int(D["pair_arr"][i]), int(D["event_key"][i]) // 1440)
        cid = cmap.get(ck)
        if cid is None:
            cid = len(cmap); cmap[ck] = cid
        clusters.append(cid)
    target_specs = [
        ("rev240_M1", yb, True),
        ("log_mfe60", yc, False),
    ]
    results = []
    comparisons = []
    wf_results = []
    wf_comparisons = []
    models = ["L-ALL8E", "NL-GAM", "NL-INTER", "NL-GBM"]
    for tgt, y, is_bin in target_specs:
        print(f"[{market}] target={tgt} fitting dev models...", flush=True)
        y_dev = [y[i] for i in dev_idx]
        # baseline linear
        base_tr_raw, base_val_raw = None, None
        means, sds, coef = fit_ols_cols(cols, feats, y, dev_idx)
        base_all = predict_ols_cols(cols, feats, means, sds, coef,
                                    list(range(N)))
        base_tr_pred = [base_all[i] for i in dev_idx]
        # baseline eval clipped for binary
        base_val = [base_all[i] for i in val_idx]
        base_leg = [base_all[i] for i in leg_idx]
        if is_bin:
            base_val = clip_preds(base_val); base_leg = clip_preds(base_leg)
            base_all_use = clip_preds(base_all)
        else:
            base_all_use = base_all
        preds_val = {"L-ALL8E": base_val}
        preds_leg = {"L-ALL8E": base_leg}
        # GAM
        gm, gs, gc = fit_ridge_cols(gam_cols, gam_names, y, dev_idx)
        gv = predict_ols_cols(gam_cols, gam_names, gm, gs, gc, val_idx)
        gl = predict_ols_cols(gam_cols, gam_names, gm, gs, gc, leg_idx)
        if is_bin:
            gv = clip_preds(gv); gl = clip_preds(gl)
        preds_val["NL-GAM"] = gv; preds_leg["NL-GAM"] = gl
        # INTER
        delta = inter_delta(cell_id, y, base_tr_pred, dev_idx)
        iv = predict_inter(cell_id, val_idx, base_val, delta, clip=is_bin)
        il = predict_inter(cell_id, leg_idx, base_leg, delta, clip=is_bin)
        preds_val["NL-INTER"] = iv; preds_leg["NL-INTER"] = il
        # GBM
        gbm = fit_gbm(gbm_bins, gbm_nbins, dev_idx, y)
        bv = predict_gbm(gbm, gbm_bins, val_idx, clip=is_bin)
        bl = predict_gbm(gbm, gbm_bins, leg_idx, clip=is_bin)
        preds_val["NL-GBM"] = bv; preds_leg["NL-GBM"] = bl
        print(f"[{market}] target={tgt} dev fits done elapsed={time.time()-t0:.1f}s",
              flush=True)
        for split, idx, pv in (("val", val_idx, preds_val),
                               ("legacy", leg_idx, preds_leg)):
            for mname in models:
                p = pv[mname]
                if is_bin:
                    row = eval_binary_rows(market, tgt, split, mname, idx, y, p,
                                           clusters)
                else:
                    row = eval_cont_rows(market, tgt, split, mname, idx, y, p)
                results.append(row)
            # DM comparisons vs L-ALL8E
            yt = [y[i] for i in idx]
            sq_base = [(yt[k] - pv["L-ALL8E"][k]) ** 2 for k in range(len(idx))]
            cl = [clusters[i] for i in idx]
            for mname in models[1:]:
                sq_m = [(yt[k] - pv[mname][k]) ** 2 for k in range(len(idx))]
                dm = cluster_dm(sq_m, sq_base, cl)
                comparisons.append({
                    "market": market, "target": tgt, "split": split,
                    "model": mname, "baseline": "L-ALL8E",
                    "n": len(idx),
                    "mse_a": sum(sq_m) / len(sq_m),
                    "mse_b": sum(sq_base) / len(sq_base),
                    "mse_improve": sum(sq_base) / len(sq_base) - sum(sq_m) / len(sq_m),
                    **dm,
                })
        # expanding WF 2022-2026 for this target
        print(f"[{market}] target={tgt} WF 2022-2026...", flush=True)
        pooled_idx = []
        pooled_preds = {m: [] for m in models}
        yearly_cache = {}
        for yr in range(2022, 2027):
            tr = [i for i in range(N) if years[i] < yr]
            ev = [i for i in range(N) if years[i] == yr]
            if len(tr) < 500 or len(ev) < 100:
                continue
            ytr = [y[i] for i in tr]
            # baseline
            mb_, sb_, cb_ = fit_ols_cols(cols, feats, y, tr)
            btr = predict_ols_cols(cols, feats, mb_, sb_, cb_, tr)
            bv_ = predict_ols_cols(cols, feats, mb_, sb_, cb_, ev)
            # gam
            gm_, gs_, gc_ = fit_ridge_cols(gam_cols, gam_names, y, tr)
            gv_ = predict_ols_cols(gam_cols, gam_names, gm_, gs_, gc_, ev)
            # inter
            delta_ = inter_delta(cell_id, y, btr, tr)
            iv_ = predict_inter(cell_id, ev, bv_, delta_, clip=is_bin)
            # gbm
            gbm_ = fit_gbm(gbm_bins, gbm_nbins, tr, y)
            bv_g = predict_gbm(gbm_, gbm_bins, ev, clip=is_bin)
            pv_yr = {"L-ALL8E": bv_, "NL-GAM": gv_, "NL-INTER": iv_,
                     "NL-GBM": bv_g}
            if is_bin:
                pv_yr = {m: clip_preds(p) for m, p in pv_yr.items()}
            for mname in models:
                p = pv_yr[mname]
                if is_bin:
                    row = eval_binary_rows(market, tgt, f"wf{yr}", mname,
                                           ev, y, p, clusters)
                else:
                    row = eval_cont_rows(market, tgt, f"wf{yr}", mname,
                                         ev, y, p)
                wf_results.append(row)
                pooled_preds[mname].extend(p)
            pooled_idx.extend(ev)
            yt = [y[i] for i in ev]
            sq_base = [(yt[k] - pv_yr["L-ALL8E"][k]) ** 2 for k in range(len(ev))]
            cl = [clusters[i] for i in ev]
            for mname in models[1:]:
                sq_m = [(yt[k] - pv_yr[mname][k]) ** 2 for k in range(len(ev))]
                dm = cluster_dm(sq_m, sq_base, cl)
                wf_comparisons.append({
                    "market": market, "target": tgt, "split": f"wf{yr}",
                    "model": mname, "baseline": "L-ALL8E", "n": len(ev),
                    "mse_a": sum(sq_m) / len(sq_m),
                    "mse_b": sum(sq_base) / len(sq_base),
                    "mse_improve": sum(sq_base) / len(sq_base) - sum(sq_m) / len(sq_m),
                    **dm,
                })
            print(f"[{market}] target={tgt} WF {yr} train={len(tr)} "
                  f"test={len(ev)} elapsed={time.time()-t0:.1f}s", flush=True)
        if pooled_idx:
            for mname in models:
                p = pooled_preds[mname]
                if is_bin:
                    row = eval_binary_rows(market, tgt, "wf_pooled", mname,
                                           pooled_idx, y, p, clusters)
                else:
                    row = eval_cont_rows(market, tgt, "wf_pooled", mname,
                                         pooled_idx, y, p)
                wf_results.append(row)
            yt = [y[i] for i in pooled_idx]
            sq_base = [(yt[k] - pooled_preds["L-ALL8E"][k]) ** 2
                       for k in range(len(pooled_idx))]
            cl = [clusters[i] for i in pooled_idx]
            for mname in models[1:]:
                sq_m = [(yt[k] - pooled_preds[mname][k]) ** 2
                        for k in range(len(pooled_idx))]
                dm = cluster_dm(sq_m, sq_base, cl)
                wf_comparisons.append({
                    "market": market, "target": tgt, "split": "wf_pooled",
                    "model": mname, "baseline": "L-ALL8E", "n": len(pooled_idx),
                    "mse_a": sum(sq_m) / len(sq_m),
                    "mse_b": sum(sq_base) / len(sq_base),
                    "mse_improve": sum(sq_base) / len(sq_base) - sum(sq_m) / len(sq_m),
                    **dm,
                })
        # pocket cell table (binary primary only) using fixed dev baseline
        if is_bin:
            cellrows = build_cell_table(D, des, y, base_all_use, val_idx,
                                        leg_idx, clusters)
            write_rows(d / f"nl1_cells_{market}.csv", cellrows)
            print(f"[{market}] cell table rows={len(cellrows)} "
                  f"elapsed={time.time()-t0:.1f}s", flush=True)
    write_rows(d / f"nl1_results_{market}.csv", results)
    write_rows(d / f"nl1_comparisons_{market}.csv", comparisons)
    write_rows(d / f"nl1_wf_results_{market}.csv", wf_results)
    write_rows(d / f"nl1_wf_comparisons_{market}.csv", wf_comparisons)
    print(f"[{market}] done elapsed={time.time()-t0:.1f}s", flush=True)
    return {"market": market, "N": N, "results": results,
            "comparisons": comparisons, "wf_results": wf_results,
            "wf_comparisons": wf_comparisons}


def build_cell_table(D, des, y, base_pred, val_idx, leg_idx, clusters):
    N = D["N"]; periods = D["periods"]
    cell_id = des["cell_id"]
    lg = D["lg_codes"]; sb = D["sb_codes"]
    cols = D["cols"]
    dev_idx = des["dev_idx"]
    # reconstruct tercile codes from edges
    depth_edges = des["depth_edges"]; har_edges = des["har_edges"]
    wave_edges = des["wave_edges"]
    groups = defaultdict(list)
    for i in range(N):
        groups[cell_id[i]].append(i)
    out = []
    for c, idxs in sorted(groups.items()):
        i0 = idxs[0]
        def split_stats(pred):
            arr = [i for i in idxs if periods[i] == pred]
            if not arr:
                return 0, float("nan"), float("nan")
            ym = sum(y[i] for i in arr) / len(arr)
            pm = sum(base_pred[i] for i in arr) / len(arr)
            return len(arr), ym, pm
        nd, yd, pd = split_stats("dev")
        nv, yv, pv = split_stats("val")
        nl, yl, pl = split_stats("legacy")
        # decode cell
        t = c
        wv = t % 3; t //= 3
        hr = t % 3; t //= 3
        dt = t % 3; t //= 3
        s = t % 4; t //= 4
        l = t
        out.append({
            "cell_id": c,
            "level_group": GROUPS[l] if l < len(GROUPS) else str(l),
            "session_bucket": [x[0] for x in SESSION_BUCKETS][s],
            "depth_tercile": dt, "har_tercile": hr, "wave_tercile": wv,
            "n_dev": nd, "y_dev": yd, "base_dev": pd,
            "resid_dev": (yd - pd) if nd else float("nan"),
            "n_val": nv, "y_val": yv, "base_val": pv,
            "resid_val": (yv - pv) if nv else float("nan"),
            "n_legacy": nl, "y_legacy": yl, "base_legacy": pl,
            "resid_legacy": (yl - pl) if nl else float("nan"),
        })
    return out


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
        w.writeheader()
        for r in rows:
            out = {}
            for k in keys:
                v = r.get(k, "")
                if isinstance(v, float):
                    if math.isnan(v):
                        out[k] = ""
                    elif math.isinf(v):
                        out[k] = "inf"
                    else:
                        out[k] = round(v, 8)
                else:
                    out[k] = v
            w.writerow(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path,
                    default=CM.OUT_ROOT / "nonlinear")
    args = ap.parse_args()
    d = args.data_dir; d.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    all_res = {}
    for market in ("FX", "NQ"):
        all_res[market] = analyze_market(market, d, t0)
    # primary BH family: val rev240_M1 Brier DM (squared error) for 3 models x 2 markets
    fam = []
    for m in ("FX", "NQ"):
        for r in all_res[m]["comparisons"]:
            if r["target"] == "rev240_M1" and r["split"] == "val":
                fam.append((m, r))
    qvals = bh_fdr([r["dm_p"] for _, r in fam])
    qmap = {(m, r["model"]): q for (m, r), q in zip(fam, qvals)}
    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v):
                return ""
            return f"{v:.{nd}f}"
        return str(v)

    def rget(rows, market, target, split, model):
        for r in rows:
            if (r["market"] == market and r["target"] == target and
                    r["split"] == split and r["model"] == model):
                return r
        return {}

    rep = [
        "# NL-1 — Constrained nonlinear/interaction models on CE-2 features",
        "",
        "Pre-registered NL-1 (research/nonlinear/registry.csv). Markets FX and NQ; primary target rev240_M1; secondary OS-1 log1p(MFE_60_R60). Models: linear all8e baseline, NL-GAM additive binned ridge, NL-INTER residual coarse-cell shrinkage (level_group x session_bucket x depth_tercile x har_tercile x wave_tercile), NL-GBM 40 boosted stumps. Dev 2020-2023 fit; val 2024-25; legacy 2026; expanding WF 2022-26. Binary predictions clipped [0,1] for all models in NL comparison. No PnL/trading claim.",
        "",
        "## Primary target rev240_M1 — val and legacy metrics",
        "",
        "| market | split | model | n | AUC | Brier | ΔBrier vs L | DM t | p | q (val family) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in ("FX", "NQ"):
        for split in ("val", "legacy"):
            base = rget(all_res[m]["results"], m, "rev240_M1", split, "L-ALL8E")
            for model in ("L-ALL8E", "NL-GAM", "NL-INTER", "NL-GBM"):
                r = rget(all_res[m]["results"], m, "rev240_M1", split, model)
                if not r:
                    continue
                comp = rget(all_res[m]["comparisons"], m, "rev240_M1", split, model)
                db = (base.get("brier", float("nan")) - r["brier"]
                      if model != "L-ALL8E" else 0.0)
                rep.append(f"| {m} | {split} | {model} | {r['n']} "
                           f"| {fn(r.get('auc'))} | {fn(r.get('brier'))} "
                           f"| {fn(db,5)} | {fn(comp.get('dm_t'),2)} "
                           f"| {fn(comp.get('dm_p'))} "
                           f"| {fn(qmap.get((m, model))) if split=='val' else ''} |")
    rep.extend([
        "",
        "## Primary target rev240_M1 — WF pooled 2022-2026",
        "",
        "| market | model | n | AUC | Brier | ΔBrier vs L | DM t | p |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for m in ("FX", "NQ"):
        base = rget(all_res[m]["wf_results"], m, "rev240_M1", "wf_pooled", "L-ALL8E")
        for model in ("L-ALL8E", "NL-GAM", "NL-INTER", "NL-GBM"):
            r = rget(all_res[m]["wf_results"], m, "rev240_M1", "wf_pooled", model)
            comp = rget(all_res[m]["wf_comparisons"], m, "rev240_M1", "wf_pooled", model)
            if not r:
                continue
            db = (base.get("brier", float("nan")) - r["brier"]
                  if model != "L-ALL8E" else 0.0)
            rep.append(f"| {m} | {model} | {r['n']} | {fn(r.get('auc'))} "
                       f"| {fn(r.get('brier'))} | {fn(db,5)} "
                       f"| {fn(comp.get('dm_t'),2)} | {fn(comp.get('dm_p'))} |")
    rep.extend([
        "",
        "## Secondary target log1p(MFE_60_R60) — val/legacy and WF pooled (exploratory)",
        "",
        "| market | split | model | n | R2 | IC | MSE improve vs L | DM t | p |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for m in ("FX", "NQ"):
        for split in ("val", "legacy"):
            for model in ("L-ALL8E", "NL-GAM", "NL-INTER", "NL-GBM"):
                r = rget(all_res[m]["results"], m, "log_mfe60", split, model)
                comp = rget(all_res[m]["comparisons"], m, "log_mfe60", split, model)
                if not r:
                    continue
                rep.append(f"| {m} | {split} | {model} | {r['n']} "
                           f"| {fn(r.get('r2'))} | {fn(r.get('spearman_ic'))} "
                           f"| {fn(comp.get('mse_improve'),6)} "
                           f"| {fn(comp.get('dm_t'),2)} | {fn(comp.get('dm_p'))} |")
        r = rget(all_res[m]["wf_results"], m, "log_mfe60", "wf_pooled", "L-ALL8E")
        for model in ("L-ALL8E", "NL-GAM", "NL-INTER", "NL-GBM"):
            rr = rget(all_res[m]["wf_results"], m, "log_mfe60", "wf_pooled", model)
            comp = rget(all_res[m]["wf_comparisons"], m, "log_mfe60", "wf_pooled", model)
            if not rr:
                continue
            rep.append(f"| {m} | wf_pooled | {model} | {rr['n']} "
                       f"| {fn(rr.get('r2'))} | {fn(rr.get('spearman_ic'))} "
                       f"| {fn(comp.get('mse_improve'),6)} "
                       f"| {fn(comp.get('dm_t'),2)} | {fn(comp.get('dm_p'))} |")
    rep.extend([
        "",
        "## Pocket cell table (descriptive)",
        "",
        "- `nl1_cells_{FX,NQ}.csv` reports every observed coarse cell (level_group x session_bucket x depth_tercile x har_tercile x wave_tercile) with dev/val/legacy n, observed target rate, baseline mean and residual. These are descriptive; no pocket is promoted. Use cell n and split stability before interpretation.",
        "",
        "## Decision notes",
        "",
        "- Primary support requires a nonlinear model to show positive val Brier improvement (DM) surviving BH-FDR across the 6-test family, AUC not worse, and consistent legacy/WF direction. Model results are reported regardless of outcome.",
        "- PDE/GBM/GAM are stdlib-only constrained models; no hyperparameter sweep and no PnL/trading claim. Bin edges/cells/categories frozen from dev; WF refits models only.",
        "- Full CSVs: `nl1_results_{FX,NQ}.csv`, `nl1_comparisons_{FX,NQ}.csv`, `nl1_wf_results_{FX,NQ}.csv`, `nl1_wf_comparisons_{FX,NQ}.csv`, `nl1_cells_{FX,NQ}.csv`.",
        "",
    ])
    (d / "nl1_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote NL-1 report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
