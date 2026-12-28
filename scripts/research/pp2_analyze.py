#!/usr/bin/env python3
"""PP-2 analysis — multi-resolution event-path decomposition and definitions.

Reads pp2_<RES>.csv.gz produced by pp2_build_metrics.py and produces:
 - definition comparison at M1 across horizons + agreement
 - resolution comparison for primary reversal definition + full definition grid
 - internal leg structure of reversals
 - hidden M1 structure inside coarser bars / apparent H4 reversal check
 - detection-time lag by resolution
 - period and pair stability
 - report.md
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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

RESOLUTIONS = [("M1", 1), ("M5", 5), ("M15", 15), ("M30", 30), ("H1", 60), ("H4", 240)]
HORIZONS = [60, 120, 240, 480]
DEFS = [
    ("R60_0.5", "tt_rev_r60_05"),
    ("R60_1.0_primary", "tt_rev_r60_10"),
    ("R60_1.5", "tt_rev_r60_15"),
    ("fixed_5bps", "tt_rev_fixed5"),
    ("fixed_10bps", "tt_rev_fixed10"),
    ("impulse_50", "tt_rev_imp50"),
    ("persist_5", "tt_persist5"),
    ("persist_15", "tt_persist15"),
    ("structural", "tt_struct"),
]
NUM_COLS = [
    "avail_m1", "n_bars", "window_min", "r60_bps", "pre_move_60_bps",
    "pre_move_60_abs_bps", "pre_path_eff60", "depth_bps", "atr60_bps",
    "tt_rev_r60_05", "tt_rev_r60_10", "tt_rev_r60_15",
    "tt_rev_fixed5", "tt_rev_fixed10", "tt_rev_imp50",
    "tt_persist5", "tt_persist15", "tt_struct", "max_retracement_bps",
    "n_legs", "n_counter_legs", "n_cont_legs", "n_new_extremes",
    "first_counter_time_min", "first_counter_confirm_min",
    "counter_mag_first_bps", "counter_mag_max_bps", "counter_mag_last_bps",
    "cont_mag_first_bps", "cont_mag_max_bps", "cont_mag_last_bps",
    "counter_deepening", "cont_weakening", "n_counter_legs_pre_rev",
    "frac_m1_opposite", "mean_internal_eff", "n_opposing_m1_legs",
    "frac_bars_opposing_m1_leg",
    "fret_240", "fret_480", "max_adv_240", "max_adv_480",
    "max_fav_240", "max_fav_480", "peff_240", "peff_480",
    "max_retr_240", "max_retr_480", "range_r60_240", "range_r60_480",
]


def parse_float(s):
    if s == "" or s == "nan":
        return float("nan")
    try:
        return float(s)
    except ValueError:
        return float("nan")


def bh_fdr(pvals):
    m = len(pvals)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvals[i])
    q = [1.0] * m
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        val = min(prev, pvals[i] * m / rank)
        q[i] = val
        prev = val
    return q


def load_all(out_dir, suffix=""):
    data = {}
    meta = None
    N = None
    for rname, R in RESOLUTIONS:
        path = out_dir / f"pp2_{rname}{suffix}.csv.gz"
        arrs = {c: array("d") for c in NUM_COLS}
        pair_map = {}; pair_names = []
        type_map = {}; type_names = []
        per_map = {}; per_names = []
        keys = array("q")
        is_m1 = (rname == "M1")
        if is_m1:
            meta = {"pair": array("h"), "level_type": array("h"),
                    "period": array("h"), "event_key": array("q"),
                    "pair_names": pair_names, "type_names": type_names,
                    "period_names": per_names}
        n = 0
        with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
            r = csv.DictReader(f)
            for row in r:
                n += 1
                if is_m1:
                    for fld, mp, names, arr in (
                        ("pair", pair_map, pair_names, meta["pair"]),
                        ("level_type", type_map, type_names, meta["level_type"]),
                        ("period", per_map, per_names, meta["period"]),
                    ):
                        v = row[fld]
                        idx = mp.get(v)
                        if idx is None:
                            idx = len(names); mp[v] = idx; names.append(v)
                        arr.append(idx)
                    meta["event_key"].append(int(row["event_key"]))
                for c in NUM_COLS:
                    arrs[c].append(parse_float(row.get(c, "")))
        data[rname] = arrs
        if N is None:
            N = n
        elif n != N:
            raise RuntimeError(f"row count mismatch {rname}: {n} vs {N}")
    # cluster ids by pair + local day ordinal (event_key // 1440) from M1
    cluster_map = {}
    clusters = array("i")
    for i in range(N):
        pk = (meta["pair"][i], int(meta["event_key"][i]) // 1440)
        cid = cluster_map.get(pk)
        if cid is None:
            cid = len(cluster_map); cluster_map[pk] = cid
        clusters.append(cid)
    return data, meta, clusters, N


def stats_prob(tt, avail, R, H, clusters, row_mask=None):
    times = []
    n = 0; total = 0
    csum = {}; ccnt = {}
    for i in range(len(tt)):
        if row_mask is not None and not row_mask[i]:
            continue
        if H < R or H % R != 0:
            continue
        if avail[i] < H:
            continue
        v = 1 if (tt[i] > 0 and tt[i] <= H) else 0
        n += 1; total += v
        if v:
            times.append(tt[i])
        c = clusters[i]
        csum[c] = csum.get(c, 0.0) + v
        ccnt[c] = ccnt.get(c, 0) + 1
    if n == 0:
        return None
    p = total / n
    var = 0.0
    for c, s in csum.items():
        d = s - p * ccnt[c]
        var += d * d
    se = math.sqrt(var) / n
    times.sort()
    return {
        "n": n, "prob": p, "se": se, "ci_lo": p - 1.96 * se,
        "ci_hi": p + 1.96 * se,
        "median_time": statistics.median(times) if times else float("nan"),
        "mean_time": sum(times) / len(times) if times else float("nan"),
    }


def group_summary(arr, idxs, no_nan=True):
    vals = []
    for i in idxs:
        v = arr[i]
        if not math.isfinite(v):
            continue
        vals.append(v)
    if not vals:
        return None
    vals.sort()
    n = len(vals)
    return {
        "n": n, "mean": sum(vals) / n,
        "median": vals[n // 2] if n % 2 else 0.5 * (vals[n // 2 - 1] + vals[n // 2]),
        "q10": vals[int(0.1 * (n - 1))], "q90": vals[int(0.9 * (n - 1))],
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "pp/pp2")
    ap.add_argument("--suffix", default="")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    data, meta, clusters, N = load_all(out_dir, args.suffix)
    print(f"loaded N={N} clusters={max(clusters)+1} in {time.time()-t0:.1f}s", flush=True)
    m1 = data["M1"]

    # valid index sets by resolution/horizon (avail>=H, H%R==0)
    valid = {}
    for rname, R in RESOLUTIONS:
        av = data[rname]["avail_m1"]
        for H in HORIZONS:
            if H < R or H % R != 0:
                valid[(rname, H)] = []
            else:
                valid[(rname, H)] = [i for i in range(N) if av[i] >= H]

    # ---------- 1) M1 definition comparison ----------
    def_rows = []
    for H in HORIZONS:
        for dname, col in DEFS:
            st = stats_prob(m1[col], m1["avail_m1"], 1, H, clusters)
            def_rows.append({"resolution": "M1", "horizon": H,
                             "definition": dname, **(st or {})})
    CM.write_csv(out_dir / "definition_m1.csv", def_rows)

    # ---------- 2) resolution primary definition (R60_1.0) ----------
    res_primary = []
    for rname, R in RESOLUTIONS:
        for H in HORIZONS:
            st = stats_prob(data[rname]["tt_rev_r60_10"],
                            data[rname]["avail_m1"], R, H, clusters)
            idxs = valid[(rname, H)]
            extra = {}
            for metric in ("n_legs", "n_counter_legs", "n_cont_legs",
                           "n_new_extremes", "counter_deepening",
                           "cont_weakening", "frac_m1_opposite",
                           "mean_internal_eff", "frac_bars_opposing_m1_leg",
                           "n_opposing_m1_legs"):
                gs = group_summary(data[rname][metric], idxs)
                extra[metric + "_mean"] = gs["mean"] if gs else float("nan")
            # structural reversal probability at horizon
            st_struct = stats_prob(data[rname]["tt_struct"],
                                   data[rname]["avail_m1"], R, H, clusters)
            row = {"resolution": rname, "bar_minutes": R, "horizon": H,
                   "n_valid": len(idxs), **(st or {}),
                   "prob_struct": st_struct["prob"] if st_struct else float("nan")}
            row.update(extra)
            res_primary.append(row)
    CM.write_csv(out_dir / "resolution_primary.csv", res_primary)

    # ---------- 3) definition x resolution matrix at H=240/480 ----------
    def_res = []
    for H in (240, 480):
        for rname, R in RESOLUTIONS:
            idxs = valid[(rname, H)]
            for dname, col in DEFS:
                st = stats_prob(data[rname][col], data[rname]["avail_m1"], R, H, clusters)
                def_res.append({
                    "horizon": H, "resolution": rname, "bar_minutes": R,
                    "definition": dname, "n": len(idxs),
                    "prob": st["prob"] if st else float("nan"),
                    "median_time": st["median_time"] if st else float("nan"),
                    "mean_time": st["mean_time"] if st else float("nan"),
                })
    CM.write_csv(out_dir / "definition_resolution_matrix.csv", def_res)

    # ---------- 4) definition agreement at M1 H=240/480 ----------
    agree_rows = []
    for H in (240, 480):
        idxs = valid[("M1", H)]
        # precompute boolean dict
        bools = {}
        for dname, col in DEFS:
            arr = m1[col]
            bools[dname] = [1 if (arr[i] > 0 and arr[i] <= H) else 0 for i in idxs]
        n = len(idxs)
        for ai in range(len(DEFS)):
            dn1, _ = DEFS[ai]
            for bi in range(ai + 1, len(DEFS)):
                dn2, _ = DEFS[bi]
                a = bools[dn1]; b = bools[dn2]
                agree = sum(1 for x, y in zip(a, b) if x == y) / n if n else float("nan")
                pa = sum(a) / n if n else 0.0
                pb = sum(b) / n if n else 0.0
                # Cohen kappa
                pe = pa * pb + (1 - pa) * (1 - pb)
                kappa = (agree - pe) / (1 - pe) if pe < 1 else float("nan")
                agree_rows.append({"horizon": H, "def_a": dn1, "def_b": dn2,
                                   "n": n, "agree": agree, "kappa": kappa,
                                   "prob_a": pa, "prob_b": pb})
    CM.write_csv(out_dir / "definition_agreement_m1.csv", agree_rows)

    # ---------- 5) internal structure of reversals (M1, H=480) ----------
    idx480 = valid[("M1", 480)]
    rev480 = [i for i in idx480 if m1["tt_rev_r60_10"][i] > 0 and m1["tt_rev_r60_10"][i] <= 480]
    norev480 = [i for i in idx480 if not (m1["tt_rev_r60_10"][i] > 0 and m1["tt_rev_r60_10"][i] <= 480)]
    struct_cols = [
        "n_legs", "n_counter_legs", "n_cont_legs", "n_new_extremes",
        "n_counter_legs_pre_rev", "counter_deepening", "cont_weakening",
        "counter_mag_first_bps", "counter_mag_max_bps", "counter_mag_last_bps",
        "cont_mag_first_bps", "cont_mag_max_bps", "cont_mag_last_bps",
        "max_retracement_bps", "first_counter_time_min",
        "first_counter_confirm_min", "fret_480", "max_adv_480",
        "max_fav_480", "peff_480", "range_r60_480", "tt_rev_r60_10",
    ]
    internal_rows = []
    for col in struct_cols:
        for label, idxs in (("reversed", rev480), ("not_reversed", norev480)):
            gs = group_summary(m1[col], idxs)
            if gs:
                internal_rows.append({"metric": col, "group": label, **gs})
    CM.write_csv(out_dir / "internal_structure_m1_h480.csv", internal_rows)

    # ---------- 6) hidden structure inside coarse bars ----------
    hidden_rows = []
    for rname, R in RESOLUTIONS:
        if R == 1:
            continue
        idxs = valid[(rname, 480)]
        for col in ("frac_bars_opposing_m1_leg", "frac_m1_opposite",
                    "mean_internal_eff", "n_opposing_m1_legs"):
            gs = group_summary(data[rname][col], idxs)
            if gs:
                hidden_rows.append({"resolution": rname, "metric": col, **gs})
    CM.write_csv(out_dir / "hidden_structure_by_resolution.csv", hidden_rows)

    # H4 apparent first-bar counter-direction check (fret_240 from H4/M1 boundary)
    h4_idx = valid[("H4", 480)]
    h4_counter = [i for i in h4_idx if math.isfinite(data["H4"]["fret_240"][i])
                  and data["H4"]["fret_240"][i] < 0]
    h4_same = [i for i in h4_idx if math.isfinite(data["H4"]["fret_240"][i])
               and data["H4"]["fret_240"][i] >= 0]
    h4_rows = []
    for label, idxs in (("h4_first_bar_counter", h4_counter),
                        ("h4_first_bar_same", h4_same)):
        for col in ("frac_bars_opposing_m1_leg", "n_opposing_m1_legs",
                    "frac_m1_opposite", "mean_internal_eff"):
            gs = group_summary(data["H4"][col], idxs)
            if gs:
                h4_rows.append({"group": label, "metric": col, **gs})
    # also M1 reversal probability among these groups
    for label, idxs in (("h4_first_bar_counter", h4_counter),
                        ("h4_first_bar_same", h4_same)):
        mask = bytearray(N)
        for i in idxs:
            mask[i] = 1
        st = stats_prob(m1["tt_rev_r60_10"], m1["avail_m1"], 1, 480, clusters,
                        row_mask=mask)
        if st:
            h4_rows.append({"group": label, "metric": "m1_rev_r60_10_480",
                            **st})
    CM.write_csv(out_dir / "h4_apparent_reversal_structure.csv", h4_rows)

    # ---------- 7) detection lag by resolution ----------
    lag_rows = []
    idx480_m1 = valid[("M1", 480)]
    for rname, R in RESOLUTIONS:
        if R == 1:
            continue
        idxs = valid[(rname, 480)]
        diffs = []
        n_both = 0; n_r_only = 0; n_m1_only = 0
        for i in idxs:
            tm = m1["tt_rev_r60_10"][i]
            tr = data[rname]["tt_rev_r60_10"][i]
            mrev = tm > 0 and tm <= 480
            rrev = tr > 0 and tr <= 480
            if mrev and rrev:
                n_both += 1
                diffs.append(tr - tm)
            elif rrev and not mrev:
                n_r_only += 1
            elif mrev and not rrev:
                n_m1_only += 1
        diffs.sort()
        lag_rows.append({
            "resolution": rname, "horizon": 480, "n_both": n_both,
            "n_res_only": n_r_only, "n_m1_only": n_m1_only,
            "median_lag_min": statistics.median(diffs) if diffs else float("nan"),
            "mean_lag_min": sum(diffs) / len(diffs) if diffs else float("nan"),
            "q10_lag_min": diffs[int(0.1 * (len(diffs) - 1))] if diffs else float("nan"),
            "q90_lag_min": diffs[int(0.9 * (len(diffs) - 1))] if diffs else float("nan"),
        })
    CM.write_csv(out_dir / "detection_lag_by_resolution.csv", lag_rows)

    # ---------- 8) period / pair stability ----------
    stability_rows = []
    pnames = meta["pair_names"]
    pernames = meta["period_names"]
    for rname in ("M1", "H1", "H4"):
        R = dict(RESOLUTIONS)[rname]
        idxs = valid[(rname, 480)]
        # by period
        for pid, pname in enumerate(pernames):
            sub = [i for i in idxs if meta["period"][i] == pid]
            if not sub:
                continue
            mask = bytearray(N)
            for i in sub:
                mask[i] = 1
            st = stats_prob(data[rname]["tt_rev_r60_10"], data[rname]["avail_m1"],
                            R, 480, clusters, row_mask=mask)
            if st:
                stability_rows.append({"scope": "period", "resolution": rname,
                                       "group": pname, **st})
        for pid, pname in enumerate(pnames):
            sub = [i for i in idxs if meta["pair"][i] == pid]
            if not sub:
                continue
            mask = bytearray(N)
            for i in sub:
                mask[i] = 1
            st = stats_prob(data[rname]["tt_rev_r60_10"], data[rname]["avail_m1"],
                            R, 480, clusters, row_mask=mask)
            if st:
                stability_rows.append({"scope": "pair", "resolution": rname,
                                       "group": pname, **st})
    CM.write_csv(out_dir / "stability_resolution.csv", stability_rows)

    # ---------- report ----------
    def fnum(x, nd=3):
        if x is None or (isinstance(x, float) and not math.isfinite(x)):
            return ""
        return f"{x:.{nd}f}"

    by_def = {(r["horizon"], r["definition"]): r for r in def_rows}
    rep = [
        "# PP-2 — Multi-resolution event-path decomposition & reversal definitions",
        "",
        f"- Frozen RL-1 events: {N} events × 6 resolutions (event-anchored M1/M5/M15/M30/H1/H4; forward 480 M1 bars).",
        "- Definitions: R60 = pre-event 60m range (floor .5 bps); theta_leg=0.25*R60 for DC legs; primary reversal=R60_1.0; sensitivity R60_0.5/1.5, fixed 5/10bps, impulse50, persist 5/15 closes, structural pivot sequence.",
        "- All definitions & resolutions reported; no selection on results; 2026 legacy only; no PnL/cost/strategy claim.",
        "",
        "## 1. Reversal-definition comparison on M1 (probability by horizon)",
        "",
        "| definition | 60m | 120m | 240m | 480m | median time 480m |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for dname, _ in DEFS:
        vals = []
        for H in HORIZONS:
            r = by_def.get((H, dname))
            vals.append(fnum(r["prob"]) if r else "")
        r480 = by_def.get((480, dname))
        rep.append(f"| {dname} | " + " | ".join(vals) + f" | {fnum(r480['median_time']) if r480 else ''} |")
    rep.extend([
        "",
        "Primary-definition validation by horizon (cluster-robust 95% CI in CSV `definition_m1.csv`):",
        "",
        "| horizon | R60_1.0 prob | 95% CI | n |",
        "|---:|---:|---|---:|",
    ])
    for H in HORIZONS:
        r = by_def.get((H, "R60_1.0_primary"))
        if r:
            rep.append(f"| {H} | {fnum(r['prob'])} | [{fnum(r['ci_lo'])},{fnum(r['ci_hi'])}] | {r['n']} |")
    rep.extend([
        "",
        "## 2. Resolution comparison — primary reversal definition (R60_1.0)",
        "",
        "| resolution | prob 60m | prob 120m | prob 240m | prob 480m | median time 480 | median legs 480 | median counter legs 480 | hidden opposing-bar frac 480 | mean internal eff 480 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    rp = {(r["resolution"], r["horizon"]): r for r in res_primary}
    for rname, R in RESOLUTIONS:
        vals = []
        for H in HORIZONS:
            r = rp.get((rname, H))
            vals.append(fnum(r["prob"]) if r and r.get("n") else "")
        r480 = rp.get((rname, 480), {})
        rep.append(
            f"| {rname} | " + " | ".join(vals) +
            f" | {fnum(r480.get('median_time'))} | {fnum(r480.get('n_legs_mean'),2)} "
            f"| {fnum(r480.get('n_counter_legs_mean'),2)} "
            f"| {fnum(r480.get('frac_bars_opposing_m1_leg_mean'))} "
            f"| {fnum(r480.get('mean_internal_eff_mean'))} |"
        )
    rep.extend([
        "",
        "## 3. Definition × resolution reversal probability at 480m",
        "",
        "| definition | M1 | M5 | M15 | M30 | H1 | H4 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    drm = {(r["horizon"], r["resolution"], r["definition"]): r for r in def_res}
    for dname, _ in DEFS:
        cells = []
        for rname, _ in RESOLUTIONS:
            r = drm.get((480, rname, dname))
            cells.append(fnum(r["prob"]) if r else "")
        rep.append(f"| {dname} | " + " | ".join(cells) + " |")
    rep.extend([
        "",
        "## 4. Internal structure (M1, 480m path; reversed vs not reversed by primary R60_1.0)",
        "",
        "| metric | reversed mean | reversed median | not-reversed mean | not-reversed median |",
        "|---|---:|---:|---:|---:|",
    ])
    isum = defaultdict(dict)
    for r in internal_rows:
        isum[r["metric"]][r["group"]] = r
    for col in struct_cols:
        a = isum[col].get("reversed", {}); b = isum[col].get("not_reversed", {})
        rep.append(f"| {col} | {fnum(a.get('mean'))} | {fnum(a.get('median'))} "
                   f"| {fnum(b.get('mean'))} | {fnum(b.get('median'))} |")
    rep.extend([
        "",
        "## 5. Hidden M1 structure inside coarser bars (valid 480m paths)",
        "",
        "| resolution | frac bars with opposing M1 leg | frac M1 moves opposite bar | internal path eff | median opposing M1 legs |",
        "|---|---:|---:|---:|---:|",
    ])
    hsum = defaultdict(dict)
    for r in hidden_rows:
        hsum[r["resolution"]][r["metric"]] = r
    for rname, R in RESOLUTIONS:
        if R == 1:
            continue
        d = hsum.get(rname, {})
        rep.append(
            f"| {rname} | {fnum(d.get('frac_bars_opposing_m1_leg', {}).get('mean'))} "
            f"| {fnum(d.get('frac_m1_opposite', {}).get('mean'))} "
            f"| {fnum(d.get('mean_internal_eff', {}).get('mean'))} "
            f"| {fnum(d.get('n_opposing_m1_legs', {}).get('median'),2)} |"
        )
    rep.extend([
        "",
        "## 6. H4 first-bar apparent reversal contains M1 structure",
        "",
        "| group | metric | n | mean | median |",
        "|---|---|---:|---:|---:|",
    ])
    for r in h4_rows:
        if "mean" in r:
            rep.append(f"| {r['group']} | {r['metric']} | {r.get('n',0)} "
                       f"| {fnum(r.get('mean'))} | {fnum(r.get('median'))} |")
        else:
            rep.append(f"| {r['group']} | {r['metric']} | {r.get('n',0)} "
                       f"| {fnum(r.get('prob'))} | {fnum(r.get('median_time'))} |")
    rep.extend([
        "",
        "## 7. Detection lag by resolution (events reversed on both M1 and R by 480m)",
        "",
        "| resolution | n both | median lag min | mean lag min | q10 | q90 | res-only | m1-only |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in lag_rows:
        rep.append(
            f"| {r['resolution']} | {r['n_both']} | {fnum(r['median_lag_min'],1)} "
            f"| {fnum(r['mean_lag_min'],1)} | {fnum(r['q10_lag_min'],1)} "
            f"| {fnum(r['q90_lag_min'],1)} | {r['n_res_only']} | {r['n_m1_only']} |"
        )
    rep.extend([
        "",
        "## 8. Period/pair stability (primary R60_1.0 at 480m; full CSV stability_resolution.csv)",
        "",
        "| resolution | scope | group | n | prob | median time |",
        "|---|---|---|---:|---:|---:|",
    ])
    for r in stability_rows:
        rep.append(f"| {r['resolution']} | {r['scope']} | {r['group']} | {r['n']} "
                   f"| {fnum(r['prob'])} | {fnum(r['median_time'],1)} |")
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- Event identity preserved from RL-1; event-anchored aggregated bars use only post-event M1 closes; boundary closes exactly match M1 closes at k=m*R.",
        "- Close-path based decomposition (no intrabar highs/lows/ticks); tick/sub-minute pilot PP-2D deferred to limited HistData EURUSD/GBPUSD Sep-Nov 2025 subset.",
        "- Definitions differ strongly; reversal conclusion depends jointly on definition and resolution. Internal structure metrics over full 480m path are descriptive, not a causal predictor; PP-2C would test incremental predictive value.",
        "- Detection lag is descriptive for events detected on both; higher resolution can miss short-lived transitions or require more bars.",
        "- Overlapping observations/dependence handled only descriptively here (cluster-robust CI for primary probabilities); no PnL/cost or strategy claim; 2026 legacy only.",
        "",
    ])
    (out_dir / "pp2_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'pp2_report.md'} etc elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
