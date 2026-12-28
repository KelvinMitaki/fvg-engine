#!/usr/bin/env python3
"""PV-1 — overlap-aware inference calibration on frozen RL-1 primary results.

Compares naive iid SE, pair-day cluster-robust SE, joint pair-day cluster
bootstrap, wild cluster-sign permutation, circular moving-block bootstrap over
chronological calendar-day clusters (L=1/5/10 days), and stationary bootstrap
(mean block 5 days) for RL-1 h60 primary and h120 secondary event-control
metrics. 2000 bootstrap/permutation reps.

Outputs: data/research/pv/pv1/ (pv1_calibration.csv, pv1_calibration_report.md)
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
from operator import mul
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

METRICS = ["fret", "mfe", "mae", "retin", "peff", "cons"]
HORIZONS = [60, 120]
SKIP_NEG = {"retin"}
BOOT_REPS = 2000
BLOCK_LENGTHS = [1, 5, 10]
STATIONARY_MEAN = 5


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


def load_data(path):
    n = 0
    is_ct = bytearray()
    pair_names = []; pair_map = {}
    pair_arr = array("h")
    cluster_map = {}; clusters = array("i")
    day_map = {}; days = array("i")
    vals = {}
    for m in METRICS:
        for h in HORIZONS:
            vals[(m, h)] = array("d")
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            n += 1
            is_ct.append(1 if row["is_control"] == "1" else 0)
            pair = row["pair"]
            pi = pair_map.get(pair)
            if pi is None:
                pi = len(pair_names); pair_map[pair] = pi; pair_names.append(pair)
            pair_arr.append(pi)
            day = int(float(row["day_ord"]))
            di = day_map.get(day)
            if di is None:
                di = len(day_map); day_map[day] = di
            days.append(di)
            ck = (pair, day)
            cid = cluster_map.get(ck)
            if cid is None:
                cid = len(cluster_map); cluster_map[ck] = cid
            clusters.append(cid)
            for m in METRICS:
                for h in HORIZONS:
                    v = row.get(f"{m}_{h}", "")
                    try:
                        vals[(m, h)].append(float(v) if v not in ("", None) else float("nan"))
                    except ValueError:
                        vals[(m, h)].append(float("nan"))
    # chronological calendar-day order: day_map built in file order; reorder by day ordinal
    unique_days = sorted(day_map.keys())
    day_remap = {day_map[d]: i for i, d in enumerate(unique_days)}
    days = array("i", (day_remap[x] for x in days))
    return {
        "n": n, "is_ct": is_ct, "pair_arr": pair_arr,
        "pair_names": pair_names, "clusters": clusters,
        "cluster_count": len(cluster_map), "days": days,
        "day_count": len(unique_days), "vals": vals,
    }


def paired_cluster_boot(sev, nev, sct, nct, reps, seed):
    m = len(sev)
    rng = random.Random(seed)
    diffs = []
    get_sev = sev.__getitem__; get_nev = nev.__getitem__
    get_sct = sct.__getitem__; get_nct = nct.__getitem__
    pop = range(m)
    for _ in range(reps):
        idx = random.choices(pop, k=m)
        a = sum(map(get_sev, idx)); ac = sum(map(get_nev, idx))
        b = sum(map(get_sct, idx)); bc = sum(map(get_nct, idx))
        if ac > 0 and bc > 0:
            diffs.append(a / ac - b / bc)
    return diffs


def wild_cluster_perm(h, obs, reps, seed):
    m = len(h)
    rng = random.Random(seed)
    count = 0
    abs_obs = abs(obs)
    pop = range(m)
    # generate signs as +/-1 list via getrandbits
    for _ in range(reps):
        w = [1 if rng.getrandbits(1) else -1 for _ in range(m)]
        stat = sum(map(mul, w, h))
        if abs(stat) >= abs_obs:
            count += 1
    return (count + 1) / (reps + 1)


def moving_block_boot(sev, nev, sct, nct, L, reps, seed):
    D = len(sev)
    if D == 0:
        return []
    m = (D + L - 1) // L
    bsev = [0.0] * D; bnev = [0] * D; bsct = [0.0] * D; bnct = [0] * D
    for s in range(D):
        a = 0.0; ac = 0; b = 0.0; bc = 0
        for j in range(L):
            k = (s + j) % D
            a += sev[k]; ac += nev[k]; b += sct[k]; bc += nct[k]
        bsev[s] = a; bnev[s] = ac; bsct[s] = b; bnct[s] = bc
    rng = random.Random(seed)
    pop = range(D)
    get_a = bsev.__getitem__; get_ac = bnev.__getitem__
    get_b = bsct.__getitem__; get_bc = bnct.__getitem__
    diffs = []
    for _ in range(reps):
        idx = random.choices(pop, k=m)
        a = sum(map(get_a, idx)); ac = sum(map(get_ac, idx))
        b = sum(map(get_b, idx)); bc = sum(map(get_bc, idx))
        if ac > 0 and bc > 0:
            diffs.append(a / ac - b / bc)
    return diffs


def stationary_boot(sev, nev, sct, nct, mean_len, reps, seed):
    D = len(sev)
    if D == 0:
        return []
    rng = random.Random(seed)
    p_cont = 1.0 - 1.0 / mean_len
    diffs = []
    for _ in range(reps):
        idx = rng.randrange(D)
        a = 0.0; ac = 0; b = 0.0; bc = 0
        for _ in range(D):
            a += sev[idx]; ac += nev[idx]; b += sct[idx]; bc += nct[idx]
            if rng.random() < p_cont:
                idx = (idx + 1) % D
            else:
                idx = rng.randrange(D)
        if ac > 0 and bc > 0:
            diffs.append(a / ac - b / bc)
    return diffs


def boot_summary(diffs, obs):
    if not diffs:
        return {"se": float("nan"), "ci_lo": float("nan"), "ci_hi": float("nan"),
                "p": float("nan")}
    n = len(diffs)
    mean = sum(diffs) / n
    var = sum((x - mean) ** 2 for x in diffs) / (n - 1) if n > 1 else 0.0
    se = math.sqrt(max(0.0, var))
    sd = sorted(diffs)
    z = obs / se if se > 0 else 0.0
    p = math.erfc(abs(z) / math.sqrt(2.0))
    return {"se": se, "ci_lo": quantile(sd, 0.025), "ci_hi": quantile(sd, 0.975),
            "p": p, "mean": mean}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rl1", type=Path, default=CM.OUT_ROOT / "rl/rl1/events.csv.gz")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "pv/pv1")
    ap.add_argument("--reps", type=int, default=BOOT_REPS)
    args = ap.parse_args()
    out = args.out_dir; out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    D = load_data(args.rl1)
    print(f"loaded rows={D['n']} pair-day clusters={D['cluster_count']} "
          f"calendar days={D['day_count']} in {time.time()-t0:.1f}s", flush=True)
    n = D["n"]; is_ct = D["is_ct"]
    rows = []
    for hi, h in enumerate(HORIZONS):
        for mi, m in enumerate(METRICS):
            arr = D["vals"][(m, h)]
            ev_idx = []; ct_idx = []
            for i in range(n):
                v = arr[i]
                if not math.isfinite(v):
                    continue
                if m in SKIP_NEG and v < 0:
                    continue
                if is_ct[i] == 0:
                    ev_idx.append(i)
                else:
                    ct_idx.append(i)
            n_ev = len(ev_idx); n_ct = len(ct_idx)
            sum_ev = sum(arr[i] for i in ev_idx); sum_ct = sum(arr[i] for i in ct_idx)
            mean_ev = sum_ev / n_ev; mean_ct = sum_ct / n_ct
            obs = mean_ev - mean_ct
            var_ev = sum((arr[i] - mean_ev) ** 2 for i in ev_idx) / (n_ev - 1)
            var_ct = sum((arr[i] - mean_ct) ** 2 for i in ct_idx) / (n_ct - 1)
            se_naive = math.sqrt(var_ev / n_ev + var_ct / n_ct)
            z_naive = obs / se_naive if se_naive > 0 else 0.0
            p_naive = math.erfc(abs(z_naive) / math.sqrt(2.0))
            K = D["cluster_count"]; DD = D["day_count"]
            s_ev = [0.0] * K; c_ev = [0] * K
            s_ct = [0.0] * K; c_ct = [0] * K
            for i in ev_idx:
                c = D["clusters"][i]; s_ev[c] += arr[i]; c_ev[c] += 1
            for i in ct_idx:
                c = D["clusters"][i]; s_ct[c] += arr[i]; c_ct[c] += 1
            # cluster-robust SE (RL-1 formula: group cluster sums / n)
            var_c_ev = sum((s_ev[c] - mean_ev * c_ev[c]) ** 2 for c in range(K))
            var_c_ct = sum((s_ct[c] - mean_ct * c_ct[c]) ** 2 for c in range(K))
            se_ev = math.sqrt(var_c_ev) / n_ev
            se_ct = math.sqrt(var_c_ct) / n_ct
            se_cluster = math.sqrt(se_ev ** 2 + se_ct ** 2)
            z_cluster = obs / se_cluster if se_cluster > 0 else 0.0
            p_cluster = math.erfc(abs(z_cluster) / math.sqrt(2.0))
            # active cluster arrays for resampling / wild
            active = [c for c in range(K) if c_ev[c] + c_ct[c] > 0]
            sev_a = [s_ev[c] for c in active]; nev_a = [c_ev[c] for c in active]
            sct_a = [s_ct[c] for c in active]; nct_a = [c_ct[c] for c in active]
            M = len(active)
            # joint pair-day cluster bootstrap
            diffs_cb = paired_cluster_boot(sev_a, nev_a, sct_a, nct_a,
                                           args.reps, 1000 + hi * 100 + mi)
            cb = boot_summary(diffs_cb, obs)
            # wild cluster-sign permutation on pair-day clusters
            mu_pool = (sum_ev + sum_ct) / (n_ev + n_ct)
            h_cl = []
            for c in active:
                u_ev = s_ev[c] - mu_pool * c_ev[c]
                u_ct = s_ct[c] - mu_pool * c_ct[c]
                h_cl.append(u_ev / n_ev - u_ct / n_ct)
            p_wild = wild_cluster_perm(h_cl, obs, args.reps, 3000 + hi * 100 + mi)
            # calendar-day cluster arrays
            ds_ev = [0.0] * DD; dn_ev = [0] * DD
            ds_ct = [0.0] * DD; dn_ct = [0] * DD
            for i in ev_idx:
                d = D["days"][i]; ds_ev[d] += arr[i]; dn_ev[d] += 1
            for i in ct_idx:
                d = D["days"][i]; ds_ct[d] += arr[i]; dn_ct[d] += 1
            block_res = {}
            for L in BLOCK_LENGTHS:
                db = moving_block_boot(ds_ev, dn_ev, ds_ct, dn_ct, L,
                                       args.reps, 5000 + hi * 1000 + L * 10 + mi)
                block_res[L] = boot_summary(db, obs)
            dsb = stationary_boot(ds_ev, dn_ev, ds_ct, dn_ct,
                                  STATIONARY_MEAN, args.reps, 7000 + hi * 100 + mi)
            sb = boot_summary(dsb, obs)
            row = {
                "horizon": h, "metric": m, "n_ev": n_ev, "n_ct": n_ct,
                "clusters": M, "days": DD,
                "event_mean": mean_ev, "control_mean": mean_ct, "diff": obs,
                "naive_se": se_naive, "naive_z": z_naive, "naive_p": p_naive,
                "cluster_se": se_cluster, "cluster_z": z_cluster,
                "cluster_p": p_cluster,
                "se_ratio_cluster_naive": se_cluster / se_naive if se_naive > 0 else float("nan"),
                "cluster_boot_se": cb["se"], "cluster_boot_ci_lo": cb["ci_lo"],
                "cluster_boot_ci_hi": cb["ci_hi"], "cluster_boot_p": cb["p"],
                "wild_cluster_p": p_wild,
            }
            for L in BLOCK_LENGTHS:
                br = block_res[L]
                row[f"block{L}_se"] = br["se"]
                row[f"block{L}_ci_lo"] = br["ci_lo"]
                row[f"block{L}_ci_hi"] = br["ci_hi"]
                row[f"block{L}_p"] = br["p"]
            row.update({
                "stationary_se": sb["se"], "stationary_ci_lo": sb["ci_lo"],
                "stationary_ci_hi": sb["ci_hi"], "stationary_p": sb["p"],
            })
            rows.append(row)
            print(f"[h{h} {m}] n={n_ev}/{n_ct} diff={obs:.6f} "
                  f"se_naive={se_naive:.5f} se_cl={se_cluster:.5f} "
                  f"wild_p={p_wild:.3g} elapsed={time.time()-t0:.1f}s", flush=True)
    # BH-FDR across 6 primary h60 metrics for each p column
    h60 = [r for r in rows if r["horizon"] == 60]
    pcols = ["naive_p", "cluster_p", "cluster_boot_p", "wild_cluster_p",
             "block1_p", "block5_p", "block10_p", "stationary_p"]
    def bh(vals):
        m = len(vals)
        order = sorted(range(m), key=lambda i: vals[i])
        q = [1.0] * m; prev = 1.0
        for rank in range(m, 0, -1):
            i = order[rank - 1]
            v = min(prev, vals[i] * m / rank)
            q[i] = v; prev = v
        return q
    for pc in pcols:
        qs = bh([r[pc] for r in h60])
        for r, q in zip(h60, qs):
            r["q_" + pc[:-2]] = q
    field_order = list(rows[0].keys())
    for r in rows:
        for k in r:
            if k not in field_order:
                field_order.append(k)
    CM.write_csv(out / "pv1_calibration.csv", rows, fieldnames=field_order)
    # report
    def fn(x, nd=5):
        if x is None or (isinstance(x, float) and not math.isfinite(x)):
            return ""
        return f"{x:.{nd}f}"
    rep = [
        "# PV-1 — Overlap-aware inference calibration on RL-1 primary results",
        "",
        f"- Frozen RL-1 events/controls rows={n}; pair-day clusters={D['cluster_count']}; calendar-day clusters={D['day_count']}; bootstrap/permutation reps={args.reps}.",
        "- Naive iid SE vs pair-day cluster-robust SE; joint pair-day cluster bootstrap; wild cluster-sign permutation (Rademacher on pair-day clusters); circular moving-block bootstrap over chronological calendar-day clusters (L=1/5/10 days); stationary bootstrap (calendar-day clusters, mean block 5 days).",
        "- RL-1 primary h60 metrics plus overlapping h120 secondary; p-values and q-values across h60 primary six metrics in `pv1_calibration.csv`.",
        "",
        "## 1. h60 primary calibration",
        "",
        "| metric | diff | naive SE | cluster SE | SE ratio | naive p | cluster p | cluster boot p (CI) | wild p | block5 p | stationary p |",
        "|---|---:|---:|---:|---:|---:|---:|---|---:|---:|---:|",
    ]
    for r in h60:
        rep.append(f"| {r['metric']} | {fn(r['diff'],4)} | {fn(r['naive_se'],5)} "
                   f"| {fn(r['cluster_se'],5)} | {fn(r['se_ratio_cluster_naive'],2)} "
                   f"| {fn(r['naive_p'],4)} | {fn(r['cluster_p'],4)} "
                   f"| {fn(r['cluster_boot_p'],4)} ({fn(r['cluster_boot_ci_lo'],4)}..{fn(r['cluster_boot_ci_hi'],4)}) "
                   f"| {fn(r['wild_cluster_p'],4)} | {fn(r['block5_p'],4)} "
                   f"| {fn(r['stationary_p'],4)} |")
    rep.extend([
        "",
        "## 2. h120 overlapping-horizon calibration",
        "",
        "| metric | diff | naive SE | cluster SE | SE ratio | naive p | cluster p | cluster boot p | wild p | block5 p | stationary p |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in rows:
        if r["horizon"] != 120:
            continue
        rep.append(f"| {r['metric']} | {fn(r['diff'],4)} | {fn(r['naive_se'],5)} "
                   f"| {fn(r['cluster_se'],5)} | {fn(r['se_ratio_cluster_naive'],2)} "
                   f"| {fn(r['naive_p'],4)} | {fn(r['cluster_p'],4)} "
                   f"| {fn(r['cluster_boot_p'],4)} | {fn(r['wild_cluster_p'],4)} "
                   f"| {fn(r['block5_p'],4)} | {fn(r['stationary_p'],4)} |")
    # consistency summary
    sig_cols = ["naive_p", "cluster_p", "cluster_boot_p", "wild_cluster_p",
                "block1_p", "block5_p", "block10_p", "stationary_p"]
    rep.extend([
        "",
        "## 3. Significance agreement summary (p<0.05)",
        "",
    ])
    for label, subset in (("h60 primary", h60), ("h120 secondary", [r for r in rows if r["horizon"] == 120])):
        parts = []
        for pc in sig_cols:
            cnt = sum(1 for r in subset if math.isfinite(r[pc]) and r[pc] < 0.05)
            parts.append(f"{pc}={cnt}/{len(subset)}")
        rep.append(f"- {label}: " + ", ".join(parts))
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- Calibration is retrospective on already-exploratory 2020-2026 RL-1 data; it tests inference procedures, not new discovery. Pair-day cluster-robust SE is the existing RL-1 method; block/stationary/wild procedures are overlap-aware alternatives.",
        "- Calendar-day blocks pool all pairs by NY day; circular blocks preserve serial dependence across days and within-day clustering; block bootstrap with L=1 is day-cluster bootstrap.",
        "- Bootstrap percentile CIs and bootstrap-SE z p-values are reported; wild cluster-sign permutation p is two-sided. BH-FDR applied within h60 primary six metrics for each method column.",
        "- Lockbox protocol and manifest are in `docs/PV1_LOCKBOX_PROTOCOL.md` and `research/pv/PV1_LOCKBOX_MANIFEST.csv`.",
        "",
    ])
    (out / "pv1_calibration_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote PV1 report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
