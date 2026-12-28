#!/usr/bin/env python3
"""PP-2D analysis — tick vs M1-close path pilot and tick event-control path.

Reads data/research/pp/pp2d/pp2d_rows.csv.gz.
Primary family A (tick vs frozen PP-2 M1, 240m, tick_valid_240 events):
  reversal probability, detection lag among dual reversals, max_fav, max_adv.
Primary family B (tick events vs matched controls, 60m, tick_valid_240 sample):
  fret, MFE, MAE, returned-inside.
Secondary: horizons 60/480, definition sensitivity, conservative adverse quote,
gap sensitivity, month/pair stability, event-control 240m, spread/basis QA.
Cluster-robust pair-day SE and cluster bootstrap 95% CI; BH-FDR.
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


def fnum(v, nd=4):
    if v is None or (isinstance(v, float) and not math.isfinite(v)):
        return ""
    return f"{v:.{nd}f}"


def write_rows(path, rows):
    if not rows:
        return
    fields = []
    for r in rows:
        for k in r:
            if k not in fields:
                fields.append(k)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, restval="")
        w.writeheader()
        w.writerows(rows)


def fl(row, k):
    v = row.get(k, "")
    if v in ("", None):
        return float("nan")
    try:
        return float(v)
    except ValueError:
        return float("nan")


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


def quantile(sorted_vals, q):
    n = len(sorted_vals)
    if n == 0:
        return float("nan")
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos)); hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def cluster_paired_stats(vals, clusters, n_boot=2000, seed=42,
                         want_median=False):
    """Paired mean difference = mean(vals) with pair-day cluster SE + bootstrap CI."""
    n = len(vals)
    if n == 0:
        return {"n": 0}
    mean = sum(vals) / n
    csum = {}; ccnt = {}
    for i, v in enumerate(vals):
        c = clusters[i]
        csum[c] = csum.get(c, 0.0) + v
        ccnt[c] = ccnt.get(c, 0) + 1
    var = 0.0
    for c, s in csum.items():
        d = s - mean * ccnt[c]
        var += d * d
    se = math.sqrt(max(0.0, var)) / n
    z = mean / se if se > 0 else 0.0
    p = math.erfc(abs(z) / math.sqrt(2.0))
    res = {
        "n": n, "mean": mean, "se": se, "z": z, "p": p,
        "ci_lo": mean - 1.96 * se, "ci_hi": mean + 1.96 * se,
        "clusters": len(csum),
    }
    # cluster bootstrap: resample cluster totals/counts
    clist = list(csum.keys())
    k = len(clist)
    rng = random.Random(seed)
    boots = []
    if k > 0:
        for _ in range(n_boot):
            st = 0.0; ct = 0
            for _j in range(k):
                c = clist[rng.randrange(k)]
                st += csum[c]; ct += ccnt[c]
            boots.append(st / ct)
        boots.sort()
        res["boot_ci_lo"] = quantile(boots, 0.025)
        res["boot_ci_hi"] = quantile(boots, 0.975)
    if want_median:
        by_cluster = defaultdict(list)
        for i, v in enumerate(vals):
            by_cluster[clusters[i]].append(v)
        allv = sorted(vals)
        res["median"] = quantile(allv, 0.5)
        meds = []
        for _ in range(n_boot):
            vals_b = []
            for _j in range(k):
                vals_b.extend(by_cluster[clist[rng.randrange(k)]])
            vals_b.sort()
            meds.append(quantile(vals_b, 0.5))
        meds.sort()
        res["median_boot_ci_lo"] = quantile(meds, 0.025)
        res["median_boot_ci_hi"] = quantile(meds, 0.975)
    return res


def group_stats(vals, clusters):
    n = len(vals)
    if n == 0:
        return {"n": 0, "mean": float("nan"), "se": float("nan")}
    mean = sum(vals) / n
    csum = {}; ccnt = {}
    for i, v in enumerate(vals):
        c = clusters[i]
        csum[c] = csum.get(c, 0.0) + v
        ccnt[c] = ccnt.get(c, 0) + 1
    var = 0.0
    for c, s in csum.items():
        d = s - mean * ccnt[c]
        var += d * d
    return {"n": n, "mean": mean, "se": math.sqrt(max(0.0, var)) / n,
            "csum": csum, "ccnt": ccnt}


def diff_group_stats(vals_e, cl_e, vals_c, cl_c, n_boot=2000, seed=42):
    a = group_stats(vals_e, cl_e)
    b = group_stats(vals_c, cl_c)
    if a["n"] == 0 or b["n"] == 0:
        return {"n_ev": a["n"], "n_ct": b["n"], "diff": float("nan"),
                "se": float("nan"), "z": float("nan"), "p": float("nan")}
    diff = a["mean"] - b["mean"]
    se = math.sqrt(a["se"] ** 2 + b["se"] ** 2)
    z = diff / se if se > 0 else 0.0
    p = math.erfc(abs(z) / math.sqrt(2.0))
    res = {
        "n_ev": a["n"], "n_ct": b["n"], "ev_mean": a["mean"],
        "ct_mean": b["mean"], "diff": diff, "se": se, "z": z, "p": p,
        "ci_lo": diff - 1.96 * se, "ci_hi": diff + 1.96 * se,
    }
    # independent cluster bootstrap within each group
    rng = random.Random(seed)
    ae_c = list(a["csum"].keys()); ac_c = list(b["csum"].keys())
    boots = []
    if ae_c and ac_c:
        for _ in range(n_boot):
            st = 0.0; ct = 0
            for _j in range(len(ae_c)):
                c = ae_c[rng.randrange(len(ae_c))]
                st += a["csum"][c]; ct += a["ccnt"][c]
            me = st / ct
            st = 0.0; ct = 0
            for _j in range(len(ac_c)):
                c = ac_c[rng.randrange(len(ac_c))]
                st += b["csum"][c]; ct += b["ccnt"][c]
            boots.append(me - st / ct)
        boots.sort()
        res["boot_ci_lo"] = quantile(boots, 0.025)
        res["boot_ci_hi"] = quantile(boots, 0.975)
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path,
                    default=CM.OUT_ROOT / "pp/pp2d/pp2d_rows.csv.gz")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "pp/pp2d")
    args = ap.parse_args()
    out_dir = args.out_dir
    t0 = time.time()
    rows = []
    with gzip.open(args.data, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            rows.append(row)
    print(f"loaded rows={len(rows)} in {time.time()-t0:.1f}s", flush=True)
    events = [r for r in rows if r["is_control"] == "0"]
    controls = [r for r in rows if r["is_control"] == "1"]
    ev_primary = [r for r in events if fl(r, "valid_240") == 1 and
                  fl(r, "m1_avail_m1") >= 240]
    ct_primary = [r for r in controls if fl(r, "valid_240") == 1]
    print(f"events={len(events)} controls={len(controls)} "
          f"primary events={len(ev_primary)} controls={len(ct_primary)}", flush=True)

    def clusters_of(rows_):
        return [(r["pair"], int(r["event_key"]) // 1440) for r in rows_]

    def make_cluster_ids(rows_):
        # shared cluster index across all rows for paired/group analyses
        cmap = {}
        ids = []
        for r in rows_:
            ck = (r["pair"], int(r["event_key"]) // 1440)
            cid = cmap.get(ck)
            if cid is None:
                cid = len(cmap); cmap[ck] = cid
            ids.append(cid)
        return ids, len(cmap)

    # QA summary
    qa_rows = []
    for grp, rs in (("events", events), ("controls", controls)):
        for flag in ("valid_tick", "valid_60", "valid_240", "valid_480"):
            qa_rows.append({"group": grp, "metric": flag,
                            "n": len(rs),
                            "count": sum(1 for r in rs if fl(r, flag) == 1),
                            "rate": sum(1 for r in rs if fl(r, flag) == 1) / max(1, len(rs))})
    spreads = sorted(fl(r, "anchor_spread_bps") for r in ev_primary + ct_primary
                     if math.isfinite(fl(r, "anchor_spread_bps")))
    spreads_r60 = sorted(fl(r, "anchor_spread_bps") / fl(r, "r60_eff")
                         for r in ev_primary + ct_primary
                         if math.isfinite(fl(r, "anchor_spread_bps")) and fl(r, "r60_eff") > 0)
    basis = sorted(fl(r, "anchor_basis_bps") for r in ev_primary + ct_primary
                   if math.isfinite(fl(r, "anchor_basis_bps")))
    basis_abs = sorted(abs(x) for x in basis)
    gaps = sorted(fl(r, "max_gap_240") for r in ev_primary + ct_primary
                  if math.isfinite(fl(r, "max_gap_240")))
    r60_ev = [fl(r, "r60_eff") for r in ev_primary]
    r60_ct = [fl(r, "r60_eff") for r in ct_primary]
    qa = {
        "spread_med": quantile(spreads, 0.5),
        "spread_p90": quantile(spreads, 0.9),
        "spread_r60_med": quantile(spreads_r60, 0.5),
        "basis_med": quantile(basis, 0.5),
        "basis_abs_med": quantile(basis_abs, 0.5),
        "basis_abs_p90": quantile(basis_abs, 0.9),
        "gap_med_min": quantile(gaps, 0.5),
        "gap_p90_min": quantile(gaps, 0.9),
        "gap_max_min": max(gaps) if gaps else float("nan"),
        "r60_ev_mean": sum(x for x in r60_ev if math.isfinite(x)) / len(r60_ev),
        "r60_ct_mean": sum(x for x in r60_ct if math.isfinite(x)) / len(r60_ct),
        "n_spread": len(spreads),
    }
    print("QA", {k: round(v, 4) if isinstance(v, float) else v for k, v in qa.items()}, flush=True)

    # ---------------- Primary family A: tick vs M1 at 240m ----------------
    cl_ev, _ = make_cluster_ids(ev_primary)
    tick_rev = [1.0 if (fl(r, "tick_tt_r60_10") >= 0 and fl(r, "tick_tt_r60_10") <= 240) else 0.0
                for r in ev_primary]
    tick_cons_rev = [1.0 if (fl(r, "tick_cons_tt_r60_10") >= 0 and
                             fl(r, "tick_cons_tt_r60_10") <= 240) else 0.0
                     for r in ev_primary]
    m1_tt = [fl(r, "m1_tt_rev_r60_10") for r in ev_primary]
    m1_rev = [1.0 if (0 < t <= 240) else 0.0 for t in m1_tt]
    rev_diff = [tick_rev[i] - m1_rev[i] for i in range(len(ev_primary))]
    st_rev = cluster_paired_stats(rev_diff, cl_ev)
    st_rev_tick = cluster_paired_stats(tick_rev, cl_ev)
    st_rev_m1 = cluster_paired_stats(m1_rev, cl_ev)
    # dual reversals
    dual_idx = [i for i in range(len(ev_primary))
                if tick_rev[i] > 0 and m1_rev[i] > 0]
    lags = [fl(ev_primary[i], "tick_tt_r60_10") - m1_tt[i] for i in dual_idx]
    cl_dual = [cl_ev[i] for i in dual_idx]
    st_lag = cluster_paired_stats(lags, cl_dual, want_median=True)
    frac_earlier = (sum(1 for x in lags if x < 0) / len(lags)) if lags else float("nan")
    # max fav / adv at 240 (bps)
    tfav = [fl(r, "tick_max_fav_240") for r in ev_primary]
    mfav = [fl(r, "m1_max_fav_240") for r in ev_primary]
    tadv = [fl(r, "tick_max_adv_240") for r in ev_primary]
    madv = [fl(r, "m1_max_adv_240") for r in ev_primary]
    st_fav = cluster_paired_stats([tfav[i] - mfav[i] for i in range(len(ev_primary))],
                                  cl_ev)
    st_fav_tick = cluster_paired_stats(tfav, cl_ev)
    st_fav_m1 = cluster_paired_stats(mfav, cl_ev)
    st_adv = cluster_paired_stats([tadv[i] - madv[i] for i in range(len(ev_primary))],
                                  cl_ev)
    st_adv_tick = cluster_paired_stats(tadv, cl_ev)
    st_adv_m1 = cluster_paired_stats(madv, cl_ev)
    # transient tick-only and M1-only
    transient = [1.0 if (tick_rev[i] > 0 and m1_rev[i] == 0) else 0.0
                 for i in range(len(ev_primary))]
    m1only = [1.0 if (tick_rev[i] == 0 and m1_rev[i] > 0) else 0.0
              for i in range(len(ev_primary))]
    st_trans = cluster_paired_stats(transient, cl_ev)
    st_m1only = cluster_paired_stats(m1only, cl_ev)

    primA = [
        {"endpoint": "rev_prob_240", "n": st_rev["n"],
         "tick_mean": st_rev_tick["mean"], "m1_mean": st_rev_m1["mean"],
         "diff": st_rev["mean"], "se": st_rev["se"], "z": st_rev["z"],
         "p": st_rev["p"], "ci_lo": st_rev["ci_lo"], "ci_hi": st_rev["ci_hi"],
         "boot_ci_lo": st_rev.get("boot_ci_lo"), "boot_ci_hi": st_rev.get("boot_ci_hi"),
         "clusters": st_rev["clusters"]},
        {"endpoint": "detection_lag_min_dual", "n": st_lag["n"],
         "tick_mean": sum(m1_tt[i] + l for i, l in zip(dual_idx, lags)) / max(1, len(dual_idx)),
         "m1_mean": sum(m1_tt[i] for i in dual_idx) / max(1, len(dual_idx)),
         "diff": st_lag["mean"], "se": st_lag["se"], "z": st_lag["z"],
         "p": st_lag["p"], "ci_lo": st_lag["ci_lo"], "ci_hi": st_lag["ci_hi"],
         "boot_ci_lo": st_lag.get("median_boot_ci_lo"),
         "boot_ci_hi": st_lag.get("median_boot_ci_hi"),
         "clusters": st_lag["clusters"],
         "median": st_lag.get("median"), "frac_tick_earlier": frac_earlier},
        {"endpoint": "max_fav_240_bps", "n": st_fav["n"],
         "tick_mean": st_fav_tick["mean"], "m1_mean": st_fav_m1["mean"],
         "diff": st_fav["mean"], "se": st_fav["se"], "z": st_fav["z"],
         "p": st_fav["p"], "ci_lo": st_fav["ci_lo"], "ci_hi": st_fav["ci_hi"],
         "boot_ci_lo": st_fav.get("boot_ci_lo"), "boot_ci_hi": st_fav.get("boot_ci_hi"),
         "clusters": st_fav["clusters"]},
        {"endpoint": "max_adv_240_bps", "n": st_adv["n"],
         "tick_mean": st_adv_tick["mean"], "m1_mean": st_adv_m1["mean"],
         "diff": st_adv["mean"], "se": st_adv["se"], "z": st_adv["z"],
         "p": st_adv["p"], "ci_lo": st_adv["ci_lo"], "ci_hi": st_adv["ci_hi"],
         "boot_ci_lo": st_adv.get("boot_ci_lo"), "boot_ci_hi": st_adv.get("boot_ci_hi"),
         "clusters": st_adv["clusters"]},
    ]
    qA = bh_fdr([r["p"] for r in primA])
    for r, q in zip(primA, qA):
        r["q"] = q
    st_cons_rev = cluster_paired_stats(tick_cons_rev, cl_ev)
    extraA = [
        {"endpoint": "tick_only_transient_frac", "n": st_trans["n"],
         "mean": st_trans["mean"], "se": st_trans["se"], "z": st_trans["z"],
         "p": st_trans["p"], "ci_lo": st_trans["ci_lo"], "ci_hi": st_trans["ci_hi"],
         "boot_ci_lo": st_trans.get("boot_ci_lo"), "boot_ci_hi": st_trans.get("boot_ci_hi")},
        {"endpoint": "m1_only_frac", "n": st_m1only["n"],
         "mean": st_m1only["mean"], "se": st_m1only["se"], "z": st_m1only["z"],
         "p": st_m1only["p"], "ci_lo": st_m1only["ci_lo"], "ci_hi": st_m1only["ci_hi"],
         "boot_ci_lo": st_m1only.get("boot_ci_lo"), "boot_ci_hi": st_m1only.get("boot_ci_hi")},
        {"endpoint": "tick_cons_rev_prob_240", "n": st_cons_rev["n"],
         "mean": st_cons_rev["mean"], "se": st_cons_rev["se"],
         "z": st_cons_rev["z"], "p": st_cons_rev["p"],
         "ci_lo": st_cons_rev["ci_lo"], "ci_hi": st_cons_rev["ci_hi"],
         "boot_ci_lo": st_cons_rev.get("boot_ci_lo"),
         "boot_ci_hi": st_cons_rev.get("boot_ci_hi")},
    ]
    write_rows(out_dir / "pp2d_primary_A_tick_vs_m1.csv", primA)
    write_rows(out_dir / "pp2d_primary_A_extra.csv", extraA)

    # ---------------- Primary family B: event vs control at tick 60m ----------------
    def vals_flag(rs, k):
        return [fl(r, k) for r in rs]
    def vals_ti60(rs):
        return [1.0 if fl(r, "tick_ti_60") >= 0 else 0.0 for r in rs]
    cl_ct, _ = make_cluster_ids(ct_primary)
    # cluster ids separately for event and control groups (same method)
    B_metrics = [
        ("fret_60_bps", vals_flag(ev_primary, "tick_fret_60"),
         vals_flag(ct_primary, "tick_fret_60")),
        ("mfe_60_bps", vals_flag(ev_primary, "tick_max_fav_60"),
         vals_flag(ct_primary, "tick_max_fav_60")),
        ("mae_60_bps", vals_flag(ev_primary, "tick_max_adv_60"),
         vals_flag(ct_primary, "tick_max_adv_60")),
        ("retin_60_prob", vals_ti60(ev_primary), vals_ti60(ct_primary)),
    ]
    primB = []
    for name, ve, vc in B_metrics:
        st = diff_group_stats(ve, cl_ev, vc, cl_ct)
        primB.append({"metric": name, **st})
    qB = bh_fdr([r["p"] for r in primB])
    for r, q in zip(primB, qB):
        r["q"] = q
    write_rows(out_dir / "pp2d_primary_B_event_control_60.csv", primB)

    # ---------------- Secondary ----------------
    sec = []
    def add_sec(family, endpoint, stats, extra=None):
        row = {"family": family, "endpoint": endpoint}
        for k, v in stats.items():
            row[k] = v
        if extra:
            row.update(extra)
        sec.append(row)

    # horizon 60 / 480
    for h in (60, 480):
        if h == 60:
            rs = ev_primary
            clh = cl_ev
        else:
            rs = [r for r in events if fl(r, "valid_480") == 1 and fl(r, "m1_avail_m1") >= 480]
            clh, _ = make_cluster_ids(rs)
        trev = [1.0 if (fl(r, "tick_tt_r60_10") >= 0 and fl(r, "tick_tt_r60_10") <= h) else 0.0 for r in rs]
        mtt = [fl(r, "m1_tt_rev_r60_10") for r in rs]
        mrev = [1.0 if (0 < t <= h) else 0.0 for t in mtt]
        st = cluster_paired_stats([trev[i] - mrev[i] for i in range(len(rs))], clh)
        add_sec(f"horizon_{h}", "rev_prob_diff", st,
                {"tick_mean": sum(trev) / max(1, len(trev)),
                 "m1_mean": sum(mrev) / max(1, len(mrev))})
        didx = [i for i in range(len(rs)) if trev[i] > 0 and mrev[i] > 0]
        if didx:
            lags_h = [fl(rs[i], "tick_tt_r60_10") - mtt[i] for i in didx]
            stl = cluster_paired_stats(lags_h, [clh[i] for i in didx], want_median=True)
            add_sec(f"horizon_{h}", "lag_dual", stl,
                    {"median": stl.get("median"),
                     "frac_tick_earlier": sum(1 for x in lags_h if x < 0) / len(lags_h)})
        if h == 480:
            for nm, tk, mk in (("max_fav_480_bps", "tick_max_fav_480", "m1_max_fav_480"),
                               ("max_adv_480_bps", "tick_max_adv_480", "m1_max_adv_480")):
                tv = [fl(r, tk) for r in rs]; mv = [fl(r, mk) for r in rs]
                stx = cluster_paired_stats([tv[i] - mv[i] for i in range(len(rs))], clh)
                add_sec(f"horizon_{h}", nm, stx)
    # definition sensitivity at 240
    defs = [("r60_05", "tick_tt_r60_05", "m1_tt_rev_r60_05"),
            ("r60_10", "tick_tt_r60_10", "m1_tt_rev_r60_10"),
            ("r60_15", "tick_tt_r60_15", "m1_tt_rev_r60_15"),
            ("fixed5", "tick_tt_fixed5", "m1_tt_rev_fixed5"),
            ("fixed10", "tick_tt_fixed10", "m1_tt_rev_fixed10")]
    for name, tk, mk in defs:
        trev = [1.0 if (0 <= fl(r, tk) <= 240) else 0.0 for r in ev_primary]
        mrev = [1.0 if (0 < fl(r, mk) <= 240) else 0.0 for r in ev_primary]
        st = cluster_paired_stats([trev[i] - mrev[i] for i in range(len(ev_primary))], cl_ev)
        add_sec("definition_240", name, st,
                {"tick_mean": sum(trev) / len(trev), "m1_mean": sum(mrev) / len(mrev)})
    # conservative adverse-side quote path vs mid at 240
    st_cons = cluster_paired_stats([tick_cons_rev[i] - tick_rev[i]
                                    for i in range(len(ev_primary))], cl_ev)
    add_sec("conservative_240", "cons_minus_mid_rev_prob", st_cons,
            {"cons_mean": sum(tick_cons_rev) / len(tick_cons_rev),
             "mid_mean": sum(tick_rev) / len(tick_rev)})
    dual_c = [i for i in range(len(ev_primary)) if tick_cons_rev[i] > 0 and tick_rev[i] > 0]
    if dual_c:
        lagc = [fl(ev_primary[i], "tick_cons_tt_r60_10") - fl(ev_primary[i], "tick_tt_r60_10")
                for i in dual_c]
        st_lc = cluster_paired_stats(lagc, [cl_ev[i] for i in dual_c], want_median=True)
        add_sec("conservative_240", "cons_minus_mid_lag_min", st_lc,
                {"median": st_lc.get("median"),
                 "frac_cons_earlier": sum(1 for x in lagc if x < 0) / len(lagc)})
    # gap sensitivity max_gap <=30
    gap30 = [r for r in ev_primary if math.isfinite(fl(r, "max_gap_240")) and
             fl(r, "max_gap_240") <= 30.0]
    cl30, _ = make_cluster_ids(gap30)
    trev30 = [1.0 if (0 <= fl(r, "tick_tt_r60_10") <= 240) else 0.0 for r in gap30]
    mrev30 = [1.0 if (0 < fl(r, "m1_tt_rev_r60_10") <= 240) else 0.0 for r in gap30]
    st30 = cluster_paired_stats([trev30[i] - mrev30[i] for i in range(len(gap30))], cl30)
    add_sec("gap30_240", "rev_prob_diff", st30,
            {"n_gap30": len(gap30),
             "tick_mean": sum(trev30) / max(1, len(trev30)),
             "m1_mean": sum(mrev30) / max(1, len(mrev30))})
    fav30 = [fl(r, "tick_max_fav_240") - fl(r, "m1_max_fav_240") for r in gap30]
    adv30 = [fl(r, "tick_max_adv_240") - fl(r, "m1_max_adv_240") for r in gap30]
    add_sec("gap30_240", "max_fav_diff_bps", cluster_paired_stats(fav30, cl30))
    add_sec("gap30_240", "max_adv_diff_bps", cluster_paired_stats(adv30, cl30))
    # monthly / pair stability for primary A endpoints
    for dim, keyfn in (("month", lambda r: r["month"]),
                       ("pair", lambda r: r["pair"])):
        groups = sorted({keyfn(r) for r in ev_primary})
        for g in groups:
            sub = [i for i, r in enumerate(ev_primary) if keyfn(r) == g]
            clg, _ = make_cluster_ids([ev_primary[i] for i in sub])
            trev_g = [tick_rev[i] for i in sub]
            mrev_g = [m1_rev[i] for i in sub]
            stg = cluster_paired_stats([trev_g[k] - mrev_g[k] for k in range(len(sub))], clg)
            add_sec(f"stability_{dim}", f"{g}_rev_prob_diff", stg,
                    {"group": g, "tick_mean": sum(trev_g) / max(1, len(trev_g)),
                     "m1_mean": sum(mrev_g) / max(1, len(mrev_g))})
            didx_g = [k for k, i in enumerate(sub) if tick_rev[i] > 0 and m1_rev[i] > 0]
            if didx_g:
                lg = [fl(ev_primary[sub[k]], "tick_tt_r60_10") - m1_tt[sub[k]] for k in didx_g]
                stlg = cluster_paired_stats(lg, [clg[k] for k in didx_g], want_median=True)
                add_sec(f"stability_{dim}", f"{g}_lag_dual", stlg,
                        {"group": g, "median": stlg.get("median")})
            fg = [tfav[i] - mfav[i] for i in sub]
            ag = [tadv[i] - madv[i] for i in sub]
            add_sec(f"stability_{dim}", f"{g}_max_fav_diff_bps",
                    cluster_paired_stats(fg, clg), {"group": g})
            add_sec(f"stability_{dim}", f"{g}_max_adv_diff_bps",
                    cluster_paired_stats(ag, clg), {"group": g})
    sec_q_idx = [i for i, r in enumerate(sec)
                 if isinstance(r.get("p"), float) and math.isfinite(r["p"])]
    qsec = bh_fdr([sec[i]["p"] for i in sec_q_idx])
    for i, q in zip(sec_q_idx, qsec):
        sec[i]["q"] = q
    write_rows(out_dir / "pp2d_secondary.csv", sec)

    # event-control 240m secondary
    ec240 = []
    for name, fe, fc in (
        ("fret_240_bps", "tick_fret_240", "tick_fret_240"),
        ("mfe_240_bps", "tick_max_fav_240", "tick_max_fav_240"),
        ("mae_240_bps", "tick_max_adv_240", "tick_max_adv_240"),
        ("retin_240_prob", None, None),
    ):
        if name == "retin_240_prob":
            ve = [1.0 if fl(r, "tick_ti_240") >= 0 else 0.0 for r in ev_primary]
            vc = [1.0 if fl(r, "tick_ti_240") >= 0 else 0.0 for r in ct_primary]
        else:
            ve = [fl(r, fe) for r in ev_primary]
            vc = [fl(r, fc) for r in ct_primary]
        st = diff_group_stats(ve, cl_ev, vc, cl_ct)
        ec240.append({"metric": name, **st})
    # tick primary reversal R60_1.0 by 240 for event vs control
    ve_rev = [1.0 if (0 <= fl(r, "tick_tt_r60_10") <= 240) else 0.0 for r in ev_primary]
    vc_rev = [1.0 if (0 <= fl(r, "tick_tt_r60_10") <= 240) else 0.0 for r in ct_primary]
    ec240.append({"metric": "tick_rev_r60_10_240_prob",
                  **diff_group_stats(ve_rev, cl_ev, vc_rev, cl_ct)})
    q240 = bh_fdr([r["p"] for r in ec240])
    for r, q in zip(ec240, q240):
        r["q"] = q
    write_rows(out_dir / "pp2d_event_control_240.csv", ec240)

    # report
    rep = [
        "# PP-2D — Tick-resolution forward-path pilot (EURUSD/GBPUSD Sep–Nov 2025)",
        "",
        f"- Data: HistData bid/ask quote ticks 2025-09..2025-11; frozen RL-1 events "
        f"({len(events)}) + matched controls ({len(controls)}); primary valid-240 sample "
        f"events={len(ev_primary)}, controls={len(ct_primary)}.",
        f"- Clusters (pair-day) events={st_rev['clusters']}; paired cluster-robust SE / "
        f"cluster bootstrap 95% CI (2000 reps); BH-FDR primary families; secondary exploratory.",
        f"- QA: median spread={qa['spread_med']:.3f} bps (p90 {qa['spread_p90']:.3f}); "
        f"spread/R60 median={qa['spread_r60_med']:.4f}; anchor basis median={qa['basis_med']:.3f} bps, "
        f"median |basis|={qa['basis_abs_med']:.3f} bps; max inter-tick gap 240 median={qa['gap_med_min']:.1f} min, "
        f"p90={qa['gap_p90_min']:.1f}, max={qa['gap_max_min']:.2f}; R60 mean event={qa['r60_ev_mean']:.2f} bps vs control={qa['r60_ct_mean']:.2f} bps.",
        "",
        "## 1. Primary family A — tick vs frozen M1-close path (240m, events)",
        "",
        "| endpoint | n | tick | M1 | diff (tick−M1) | SE | z | p | q | 95% CI | boot/median CI |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for r in primA:
        if r["endpoint"] == "detection_lag_min_dual":
            tickv = fnum(r["tick_mean"], 2); m1v = fnum(r["m1_mean"], 2)
            ci = f"{fnum(r['ci_lo'],2)} to {fnum(r['ci_hi'],2)}"
            bci = f"median {fnum(r.get('median'),2)} ({fnum(r.get('boot_ci_lo'),2)} to {fnum(r.get('boot_ci_hi'),2)}); earlier {fnum(r.get('frac_tick_earlier'),3)}"
        else:
            tickv = fnum(r["tick_mean"], 4); m1v = fnum(r["m1_mean"], 4)
            ci = f"{fnum(r['ci_lo'],4)} to {fnum(r['ci_hi'],4)}"
            bci = f"{fnum(r.get('boot_ci_lo'),4)} to {fnum(r.get('boot_ci_hi'),4)}"
        rep.append(f"| {r['endpoint']} | {r['n']} | {tickv} | {m1v} | {fnum(r['diff'],4)} "
                   f"| {fnum(r['se'],4)} | {fnum(r['z'],2)} | {fnum(r['p'],4)} | {fnum(r['q'],4)} "
                   f"| {ci} | {bci} |")
    rep.extend([
        "",
        "Extra descriptive (not in primary BH family):",
        f"- tick-only transient reversal fraction (tick rev, M1 not rev): "
        f"{fnum(extraA[0]['mean'],4)} (CI {fnum(extraA[0]['ci_lo'],4)} to {fnum(extraA[0]['ci_hi'],4)}); "
        f"M1-only fraction: {fnum(extraA[1]['mean'],4)}; conservative adverse-side tick reversal prob at 240: "
        f"{fnum(extraA[2]['mean'],4)} vs mid {fnum(primA[0]['tick_mean'],4)}.",
        "",
        "## 2. Primary family B — tick event vs matched control (60m, tick_valid_240)",
        "",
        "| metric | n ev | n ct | event | control | diff (ev−ct) | SE | z | p | q | 95% CI | boot 95% CI |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ])
    for r in primB:
        rep.append(f"| {r['metric']} | {r['n_ev']} | {r['n_ct']} | {fnum(r['ev_mean'],4)} "
                   f"| {fnum(r['ct_mean'],4)} | {fnum(r['diff'],4)} | {fnum(r['se'],4)} "
                   f"| {fnum(r['z'],2)} | {fnum(r['p'],4)} | {fnum(r['q'],4)} "
                   f"| {fnum(r['ci_lo'],4)} to {fnum(r['ci_hi'],4)} "
                   f"| {fnum(r.get('boot_ci_lo'),4)} to {fnum(r.get('boot_ci_hi'),4)} |")
    rep.extend([
        "",
        "## 3. Secondary sensitivity and stability",
        "",
        "| family | endpoint | n | mean/diff | SE | z | p | q | note |",
        "|---|---|---:|---:|---:|---:|---:|---:|---|",
    ])
    for r in sec:
        val = r.get("diff", r.get("mean"))
        note_parts = []
        for k in ("tick_mean", "m1_mean", "threshold", "group", "median",
                  "frac_tick_earlier", "frac_cons_earlier", "cons_mean",
                  "mid_mean", "n_gap30"):
            if r.get(k) not in (None, ""):
                v = r[k]
                note_parts.append(f"{k}={fnum(v,4) if isinstance(v, float) else v}")
        if r.get("boot_ci_lo") is not None:
            note_parts.append(f"bootCI {fnum(r['boot_ci_lo'],3)}..{fnum(r['boot_ci_hi'],3)}")
        rep.append(f"| {r['family']} | {r['endpoint']} | {r.get('n', '')} "
                   f"| {fnum(val,4)} | {fnum(r.get('se'),4)} | {fnum(r.get('z'),2)} "
                   f"| {fnum(r.get('p'),4)} | {fnum(r.get('q'),4)} | {'; '.join(note_parts)} |")
    rep.extend([
        "",
        "## 4. Event vs matched control at 240m (secondary)",
        "",
        "| metric | n ev | n ct | event | control | diff | SE | z | p | q |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in ec240:
        rep.append(f"| {r['metric']} | {r['n_ev']} | {r['n_ct']} | {fnum(r['ev_mean'],4)} "
                   f"| {fnum(r['ct_mean'],4)} | {fnum(r['diff'],4)} | {fnum(r['se'],4)} "
                   f"| {fnum(r['z'],2)} | {fnum(r['p'],4)} | {fnum(r['q'],4)} |")
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- Limited exploratory Level 1 tick pilot: EURUSD/GBPUSD only, Sep–Nov 2025 only (2025 already used in prior val; no dev/legacy/OOS/WF).",
        "- HistData quote ticks (bid/ask, no trade volume or depth); timestamp alignment NY local verified against MT5 time_ny; cross-source anchor basis reported.",
        "- Tick path anchored on last valid quote at/before decision close; R60 frozen floor 0.5 bps; mid primary; conservative adverse quote secondary; validity requires dense tick window (first/last 5m, max gap <=60m; <=30m sensitivity).",
        "- Tick-only reversals/moves are path-geometry measurements, not tradable signals; spread and execution/market impact not modeled; no PnL/cost/strategy claim.",
        "- Event population conditional on RL-1 reference-level penetrations; matched controls as in RL-1; pair-day cluster inference but overlapping forward windows and tick path clusters remain limitations; results not generalizable beyond this short sample.",
        "- Matched controls are matched on pair/time/ATR/depth, not exactly R60; in this sample event R60 is larger than control R60 (13.8 vs 11.1 bps), so the secondary event-control tick reversal R60_1.0 comparison is partly a threshold-scaling artifact and should not be read as a clean level effect.",
        "",
    ])
    (out_dir / "pp2d_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    write_rows(out_dir / "pp2d_qa.csv", qa_rows)
    print(f"Wrote PP2D report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
