#!/usr/bin/env python3
"""RL-1 / PP-1 analysis — reference-level penetration full path distributions.

Reads data/research/rl/rl1/events.csv.gz built by rl1_build_events.py.
Pre-registered primary family: horizon 60m metrics fret, mfe, mae, retin,
peff, cons (event vs matched control), BH-FDR, cluster-robust (pair-day) SE.
All other tables are exploratory/full-report with FDR.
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

HORIZONS = [1, 5, 15, 30, 60, 120]
METRICS = ["fret", "mfe", "mae", "retin", "tret", "peff", "cons", "ropp"]
PRIMARY_METRICS = ["fret", "mfe", "mae", "retin", "peff", "cons"]
SKIP_NEG = {"retin", "ropp"}
CAT_FIELDS = ["pair", "level_type", "level_family", "period", "session_pen"]
CTX_FIELDS = ["depth_atr", "depth_bps", "width_atr", "delay_min", "level_age_min",
              "atr60_bps", "atr300_bps", "vol_ratio", "pre_move_60_bps",
              "pre_move_240_bps", "pre_path_eff60", "pen_bar_range_atr",
              "pen_vol_ratio", "day_ord"]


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


def quantile(sorted_vals, q):
    n = len(sorted_vals)
    if n == 0:
        return float("nan")
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    frac = pos - lo
    return sorted_vals[lo] * (1 - frac) + sorted_vals[hi] * frac


def load_data(path):
    cat_maps = {f: {} for f in CAT_FIELDS}
    cat_names = {f: [] for f in CAT_FIELDS}
    cat_arr = {f: array("h") for f in CAT_FIELDS}
    side_arr = array("b")
    weekday_arr = array("b")
    hour_arr = array("b")
    is_control = bytearray()
    cluster_ids = array("i")
    cluster_map = {}
    ctx = {f: array("d") for f in CTX_FIELDS}
    out = {(m, h): array("d") for m in METRICS for h in HORIZONS}
    n = 0
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            n += 1
            is_control.append(1 if row["is_control"] == "1" else 0)
            side_arr.append(int(row["side"]))
            try:
                weekday_arr.append(int(row.get("weekday", 0)))
                hour_arr.append(int(row.get("hour", 0)))
            except ValueError:
                weekday_arr.append(0); hour_arr.append(0)
            for fld in CAT_FIELDS:
                v = row[fld]
                mp = cat_maps[fld]
                idx = mp.get(v)
                if idx is None:
                    idx = len(cat_names[fld])
                    mp[v] = idx
                    cat_names[fld].append(v)
                cat_arr[fld].append(idx)
            pair = row["pair"]
            day_ord = int(float(row["day_ord"]))
            ck = (pair, day_ord)
            cid = cluster_map.get(ck)
            if cid is None:
                cid = len(cluster_map)
                cluster_map[ck] = cid
            cluster_ids.append(cid)
            for fld in CTX_FIELDS:
                v = row.get(fld, "")
                try:
                    ctx[fld].append(float(v) if v != "" else float("nan"))
                except ValueError:
                    ctx[fld].append(float("nan"))
            for m in METRICS:
                for h in HORIZONS:
                    v = row.get(f"{m}_{h}", "")
                    try:
                        out[(m, h)].append(float(v) if v != "" else float("nan"))
                    except ValueError:
                        out[(m, h)].append(float("nan"))
    return {
        "n": n, "is_control": is_control, "clusters": cluster_ids,
        "cluster_count": len(cluster_map), "cat_maps": cat_maps,
        "cat_names": cat_names, "cat_arr": cat_arr, "ctx": ctx, "out": out,
        "side": side_arr, "weekday": weekday_arr, "hour": hour_arr,
    }


def group_stats(arr, idxs, clusters, skip_negative=False):
    n = 0
    total = 0.0
    csum = {}
    ccnt = {}
    for i in idxs:
        v = arr[i]
        if not math.isfinite(v):
            continue
        if skip_negative and v < 0:
            continue
        n += 1
        total += v
        cid = clusters[i]
        csum[cid] = csum.get(cid, 0.0) + v
        ccnt[cid] = ccnt.get(cid, 0) + 1
    if n == 0:
        return {"n": 0, "mean": float("nan"), "se": float("nan")}
    mean = total / n
    var = 0.0
    for cid, s in csum.items():
        d = s - mean * ccnt[cid]
        var += d * d
    return {"n": n, "mean": mean, "se": math.sqrt(max(0.0, var)) / n}


def diff_stats(arr, ev_idx, ct_idx, clusters, skip_negative=False):
    a = group_stats(arr, ev_idx, clusters, skip_negative)
    b = group_stats(arr, ct_idx, clusters, skip_negative)
    if a["n"] == 0 or b["n"] == 0:
        return {"n_ev": a["n"], "n_ct": b["n"],
                "ev_mean": a["mean"], "ct_mean": b["mean"],
                "diff": float("nan"), "se": float("nan"), "z": float("nan"),
                "p": float("nan"), "ci_lo": float("nan"), "ci_hi": float("nan")}
    diff = a["mean"] - b["mean"]
    se = math.sqrt(a["se"] ** 2 + b["se"] ** 2)
    z = diff / se if se > 0 else 0.0
    p = math.erfc(abs(z) / math.sqrt(2.0))
    return {
        "n_ev": a["n"], "n_ct": b["n"], "ev_mean": a["mean"],
        "ct_mean": b["mean"], "ev_se": a["se"], "ct_se": b["se"],
        "diff": diff, "se": se, "z": z, "p": p,
        "ci_lo": diff - 1.96 * se, "ci_hi": diff + 1.96 * se,
    }


def summary_stats(arr, idxs, skip_negative=False):
    vals = []
    for i in idxs:
        v = arr[i]
        if not math.isfinite(v):
            continue
        if skip_negative and v < 0:
            continue
        vals.append(v)
    if not vals:
        return None
    vals.sort()
    n = len(vals)
    mean = sum(vals) / n
    return {
        "n": n, "mean": mean,
        "sd": (sum((v - mean) ** 2 for v in vals) / n) ** 0.5,
        "q10": quantile(vals, 0.10), "q25": quantile(vals, 0.25),
        "median": quantile(vals, 0.50), "q75": quantile(vals, 0.75),
        "q90": quantile(vals, 0.90),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", type=Path,
                    default=CM.OUT_ROOT / "rl/rl1/events.csv.gz")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "rl/rl1")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    D = load_data(args.events)
    n = D["n"]
    print(f"loaded rows={n} clusters={D['cluster_count']} in {time.time()-t0:.1f}s",
          flush=True)
    is_control = D["is_control"]
    clusters = D["clusters"]
    cat = D["cat_arr"]
    names = D["cat_names"]
    out = D["out"]
    ctx = D["ctx"]
    side = D["side"]

    idx_ev = [i for i in range(n) if not is_control[i]]
    idx_ct = [i for i in range(n) if is_control[i]]
    # inverted maps
    inv = {f: {v: k for k, v in D["cat_maps"][f].items()} for f in CAT_FIELDS}

    # build groups
    ev = defaultdict(list)
    ct = defaultdict(list)
    for i in range(n):
        gi = 0 if not is_control[i] else 1
        store = ev if gi == 0 else ct
        t = names["level_type"][cat["level_type"][i]]
        fam = names["level_family"][cat["level_family"][i]]
        per = names["period"][cat["period"][i]]
        pr = names["pair"][cat["pair"][i]]
        sess = names["session_pen"][cat["session_pen"][i]]
        s = int(side[i])
        store["all"].append(i)
        store[("type", t)].append(i)
        store[("type_side", t, s)].append(i)
        store[("family", fam)].append(i)
        store[("period", per)].append(i)
        store[("pair", pr)].append(i)
        store[("session", sess)].append(i)
        store[("type_session", t, sess)].append(i)
        store[("type_period", t, per)].append(i)
        store[("pair_type", pr, t)].append(i)

    # ---------- 1) Overall horizon table + primary h=60 table ----------
    horizon_rows = []
    for h in HORIZONS:
        for m in PRIMARY_METRICS + ["ropp"]:
            st = diff_stats(out[(m, h)], ev["all"], ct["all"], clusters,
                            skip_negative=(m in SKIP_NEG))
            horizon_rows.append({"metric": m, "horizon": h, **st})
    qs = bh_fdr([r["p"] for r in horizon_rows])
    for r, q in zip(horizon_rows, qs):
        r["q_bh_horizon_family"] = q
    CM.write_csv(out_dir / "overall_horizons.csv", horizon_rows)

    primary_rows = [r for r in horizon_rows if r["horizon"] == 60
                    and r["metric"] in PRIMARY_METRICS]
    qprim = bh_fdr([r["p"] for r in primary_rows])
    for r, q in zip(primary_rows, qprim):
        r["q_bh_primary"] = q
    CM.write_csv(out_dir / "primary_h60.csv", primary_rows)

    # ---------- 2) Overall distribution table (h60 + selected) ----------
    dist_rows = []
    for h in (15, 60, 120):
        for m in PRIMARY_METRICS:
            sev = summary_stats(out[(m, h)], ev["all"], skip_negative=(m in SKIP_NEG))
            sct = summary_stats(out[(m, h)], ct["all"], skip_negative=(m in SKIP_NEG))
            dist_rows.append({
                "horizon": h, "metric": m,
                "ev_n": sev["n"] if sev else 0,
                "ev_mean": sev["mean"] if sev else float("nan"),
                "ev_q10": sev["q10"] if sev else float("nan"),
                "ev_median": sev["median"] if sev else float("nan"),
                "ev_q90": sev["q90"] if sev else float("nan"),
                "ct_n": sct["n"] if sct else 0,
                "ct_mean": sct["mean"] if sct else float("nan"),
                "ct_q10": sct["q10"] if sct else float("nan"),
                "ct_median": sct["median"] if sct else float("nan"),
                "ct_q90": sct["q90"] if sct else float("nan"),
            })
    CM.write_csv(out_dir / "distribution_overall.csv", dist_rows)

    # ---------- 3) Level-type category table at h=60 ----------
    cat_rows = []
    for t in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "type"}):
        ev_i = ev[("type", t)]
        ct_i = ct[("type", t)]
        fam = next((names["level_family"][cat["level_family"][i]] for i in ev_i), "")
        ev_sides = sorted({int(side[i]) for i in ev_i})
        for m in PRIMARY_METRICS + ["ropp"]:
            st = diff_stats(out[(m, 60)], ev_i, ct_i, clusters,
                            skip_negative=(m in SKIP_NEG))
            cat_rows.append({
                "level_type": t, "level_family": fam, "sides": ",".join(map(str, ev_sides)),
                "metric": m, "horizon": 60, **st,
            })
    qc = bh_fdr([r["p"] for r in cat_rows])
    for r, q in zip(cat_rows, qc):
        r["q_bh_category"] = q
    CM.write_csv(out_dir / "category_h60.csv", cat_rows)

    # category × horizon × metrics full CSV (FDR per full grid)
    cat_all_rows = []
    for t in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "type"}):
        ev_i = ev[("type", t)]
        ct_i = ct[("type", t)]
        fam = next((names["level_family"][cat["level_family"][i]] for i in ev_i), "")
        for h in HORIZONS:
            for m in PRIMARY_METRICS + ["ropp"]:
                st = diff_stats(out[(m, h)], ev_i, ct_i, clusters,
                                skip_negative=(m in SKIP_NEG))
                cat_all_rows.append({
                    "level_type": t, "level_family": fam, "metric": m,
                    "horizon": h, **st,
                })
    qca = bh_fdr([r["p"] for r in cat_all_rows])
    for r, q in zip(cat_all_rows, qca):
        r["q_bh_full_category_horizon"] = q
    CM.write_csv(out_dir / "category_all_horizons.csv", cat_all_rows)

    # distribution quantiles by category at h=60 for fret/retin/mae
    cat_dist_rows = []
    for t in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "type"}):
        ev_i = ev[("type", t)]
        ct_i = ct[("type", t)]
        for m in ("fret", "mfe", "mae", "retin", "peff", "cons"):
            for label, idxs in (("event", ev_i), ("control", ct_i)):
                s = summary_stats(out[(m, 60)], idxs, skip_negative=(m in SKIP_NEG))
                if s is None:
                    continue
                cat_dist_rows.append({
                    "level_type": t, "metric": m, "group": label, **s,
                })
    CM.write_csv(out_dir / "category_distributions_h60.csv", cat_dist_rows)

    # ---------- 4) family table ----------
    fam_rows = []
    for fam in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "family"}):
        ev_i = ev[("family", fam)]
        ct_i = ct[("family", fam)]
        for m in PRIMARY_METRICS:
            st = diff_stats(out[(m, 60)], ev_i, ct_i, clusters,
                            skip_negative=(m in SKIP_NEG))
            fam_rows.append({"family": fam, "metric": m, "horizon": 60, **st})
    qf = bh_fdr([r["p"] for r in fam_rows])
    for r, q in zip(fam_rows, qf):
        r["q_bh_family"] = q
    CM.write_csv(out_dir / "family_h60.csv", fam_rows)

    # ---------- 5) penetration session: Asian levels London vs NY ----------
    asia_sessions = {}
    for t in ("asia_high", "asia_low"):
        for sess in ("london", "ny"):
            asia_sessions[(t, sess)] = (
                ev[("type_session", t, sess)], ct[("type_session", t, sess)]
            )
    # combined Asian high/low events by penetration session
    asia_ev = {
        "london": ev[("type_session", "asia_high", "london")] + ev[("type_session", "asia_low", "london")],
        "ny": ev[("type_session", "asia_high", "ny")] + ev[("type_session", "asia_low", "ny")],
    }
    asia_ct = {
        "london": ct[("type_session", "asia_high", "london")] + ct[("type_session", "asia_low", "london")],
        "ny": ct[("type_session", "asia_high", "ny")] + ct[("type_session", "asia_low", "ny")],
    }
    sess_rows = []
    sess_ec = {}
    for sess in ("london", "ny"):
        for m in PRIMARY_METRICS:
            st = diff_stats(out[(m, 60)], asia_ev[sess], asia_ct[sess], clusters,
                            skip_negative=(m in SKIP_NEG))
            sess_ec[(sess, m)] = st
            sess_rows.append({"comparison": f"asia_event_vs_control_{sess}",
                              "session": sess, "metric": m, "horizon": 60, **st})
    for m in PRIMARY_METRICS:
        # direct London vs NY event difference (not matched pair; independent groups)
        a = group_stats(out[(m, 60)], asia_ev["london"], clusters, skip_negative=(m in SKIP_NEG))
        b = group_stats(out[(m, 60)], asia_ev["ny"], clusters, skip_negative=(m in SKIP_NEG))
        if a["n"] and b["n"]:
            diff = a["mean"] - b["mean"]
            se = math.sqrt(a["se"] ** 2 + b["se"] ** 2)
            z = diff / se if se > 0 else 0.0
            p = math.erfc(abs(z) / math.sqrt(2.0))
            sess_rows.append({
                "comparison": "asia_event_london_vs_ny", "session": "london-ny",
                "metric": m, "horizon": 60,
                "n_ev": a["n"], "n_ct": b["n"],
                "ev_mean": a["mean"], "ct_mean": b["mean"],
                "diff": diff, "se": se, "z": z, "p": p,
                "ci_lo": diff - 1.96 * se, "ci_hi": diff + 1.96 * se,
            })
    qsess = bh_fdr([r["p"] for r in sess_rows])
    for r, q in zip(sess_rows, qsess):
        r["q_bh_session"] = q
    CM.write_csv(out_dir / "asia_session_h60.csv", sess_rows)
    # Difference-in-differences: (event-control)_London - (event-control)_NY
    did_rows = []
    for m in PRIMARY_METRICS:
        l = sess_ec[("london", m)]; ny = sess_ec[("ny", m)]
        did = l["diff"] - ny["diff"]
        se = math.sqrt(l["se"] ** 2 + ny["se"] ** 2)
        z = did / se if se > 0 else 0.0
        p = math.erfc(abs(z) / math.sqrt(2.0))
        did_rows.append({
            "metric": m, "diff_london": l["diff"], "diff_ny": ny["diff"],
            "did_london_minus_ny": did, "se": se, "z": z, "p": p,
            "ci_lo": did - 1.96 * se, "ci_hi": did + 1.96 * se,
        })
    qdid = bh_fdr([r["p"] for r in did_rows])
    for r, q in zip(did_rows, qdid):
        r["q_bh_did"] = q
    CM.write_csv(out_dir / "asia_session_did.csv", did_rows)

    # ---------- 6) period stability ----------
    period_rows = []
    for per in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "period"}):
        ev_i = ev[("period", per)]
        ct_i = ct[("period", per)]
        for m in PRIMARY_METRICS:
            st = diff_stats(out[(m, 60)], ev_i, ct_i, clusters,
                            skip_negative=(m in SKIP_NEG))
            period_rows.append({"period": per, "metric": m, "horizon": 60, **st})
    qp = bh_fdr([r["p"] for r in period_rows])
    for r, q in zip(period_rows, qp):
        r["q_bh_period"] = q
    CM.write_csv(out_dir / "period_h60.csv", period_rows)

    # ---------- 7) per-pair stability ----------
    pair_rows = []
    for pr in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "pair"}):
        ev_i = ev[("pair", pr)]
        ct_i = ct[("pair", pr)]
        for m in PRIMARY_METRICS:
            st = diff_stats(out[(m, 60)], ev_i, ct_i, clusters,
                            skip_negative=(m in SKIP_NEG))
            pair_rows.append({"pair": pr, "metric": m, "horizon": 60, **st})
    CM.write_csv(out_dir / "pair_h60.csv", pair_rows)

    # per-pair type key categories (Asia high/low combined)
    pair_cat_rows = []
    for pr in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "pair"}):
        for t in ("asia_high", "asia_low"):
            ev_i = ev.get(("pair_type", pr, t), [])
            ct_i = ct.get(("pair_type", pr, t), [])
            if not ev_i:
                continue
            for m in ("fret", "mae", "retin"):
                st = diff_stats(out[(m, 60)], ev_i, ct_i, clusters,
                                skip_negative=(m in SKIP_NEG))
                pair_cat_rows.append({"pair": pr, "level_type": t, "metric": m,
                                      "horizon": 60, **st})
    CM.write_csv(out_dir / "pair_asia_h60.csv", pair_cat_rows)

    # ---------- 8) counts & diagnostics ----------
    counts = []
    for t in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "type"}):
        ev_i = ev[("type", t)]
        ct_i = ct[("type", t)]
        fam = next((names["level_family"][cat["level_family"][i]] for i in ev_i), "")
        fam_counts = defaultdict(int)
        for i in ev_i:
            fam_counts[names["period"][cat["period"][i]]] += 1
        counts.append({
            "level_type": t, "family": fam, "n_event": len(ev_i),
            "n_control": len(ct_i),
            "dev": fam_counts.get("dev", 0), "val": fam_counts.get("val", 0),
            "legacy": fam_counts.get("legacy", 0),
        })
    CM.write_csv(out_dir / "event_counts.csv", counts)

    # median context by level type
    ctx_rows = []
    for t in sorted({k[1] for k in ev if isinstance(k, tuple) and k[0] == "type"}):
        ev_i = ev[("type", t)]
        for fld in ("depth_atr", "atr60_bps", "delay_min", "pre_move_60_bps",
                    "pre_path_eff60", "pen_vol_ratio"):
            s = summary_stats(ctx[fld], ev_i)
            if s:
                ctx_rows.append({"level_type": t, "context": fld, "group": "event", **s})
    CM.write_csv(out_dir / "event_context_h60_medians.csv", ctx_rows)

    # ---------- 9) report ----------
    def fnum(x, nd=3):
        if x is None or (isinstance(x, float) and not math.isfinite(x)):
            return ""
        return f"{x:.{nd}f}"
    rep = [
        "# RL-1 / PP-1 — Reference-level penetrations and full forward path distributions",
        "",
        "- Data: FX7 M1 2020-2026; NY sessions via MT5 time_ny (Asia 17:00 prev–00:59, London 01:00–07:59, NY 08:00–16:59); FX day/week/month conventions in docs/RESEARCH_PROGRAMME.md.",
        f"- Event rows={len(idx_ev)}; matched control rows={len(idx_ct)}; pair-day clusters={D['cluster_count']}.",
        "- Primary penetration: first completed M1 close crossing level (threshold 0) with previous close not beyond, inside pre-registered active window; matched controls same pair/tod30/ATR60 quintile/period with virtual level at matched depth/range width.",
        "- Horizons: 1/5/15/30/60/120 M1 bars; gap>240m invalidates affected horizons. Cluster-robust (pair-day) SE; BH-FDR.",
        "- Primary family: horizon 60m metrics fret, mfe, mae, retin, peff, cons. Other tables exploratory with FDR. 2026 = legacy confirmation only (not used for tuning).",
        "",
        "## Event counts by level type",
        "",
        "| level_type | family | events | controls | dev | val | legacy |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in counts:
        rep.append(f"| {r['level_type']} | {r['family']} | {r['n_event']} | {r['n_control']} "
                   f"| {r['dev']} | {r['val']} | {r['legacy']} |")
    rep.extend([
        "",
        "## Primary test — horizon 60m event vs matched controls",
        "",
        "| metric | n_ev | n_ct | event mean | control mean | diff | 95% CI | z | p | q(BH) |",
        "|---|---:|---:|---:|---:|---:|---|---:|---:|---:|",
    ])
    for r in primary_rows:
        rep.append(
            f"| {r['metric']} | {r['n_ev']} | {r['n_ct']} | {fnum(r['ev_mean'])} "
            f"| {fnum(r['ct_mean'])} | {fnum(r['diff'])} "
            f"| [{fnum(r['ci_lo'])}, {fnum(r['ci_hi'])}] | {fnum(r['z'],2)} "
            f"| {fnum(r['p'],4)} | {fnum(r['q_bh_primary'],4)} |"
        )
    rep.extend([
        "",
        "## Full forward distribution — overall h=60 (means and quantiles)",
        "",
        "| metric | event q10 | event median | event q90 | event mean | control q10 | control median | control q90 | control mean |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in dist_rows:
        if r["horizon"] != 60:
            continue
        rep.append(
            f"| {r['metric']} | {fnum(r['ev_q10'])} | {fnum(r['ev_median'])} "
            f"| {fnum(r['ev_q90'])} | {fnum(r['ev_mean'])} "
            f"| {fnum(r['ct_q10'])} | {fnum(r['ct_median'])} "
            f"| {fnum(r['ct_q90'])} | {fnum(r['ct_mean'])} |"
        )
    rep.extend([
        "",
        "## Horizon profile — event minus control (cluster-robust)",
        "",
        "| metric | 1m | 5m | 15m | 30m | 60m | 120m |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    hb = {(r["metric"], r["horizon"]): r for r in horizon_rows}
    for m in PRIMARY_METRICS + ["ropp"]:
        cells = []
        for h in HORIZONS:
            r = hb.get((m, h))
            cells.append(fnum(r["diff"]) if r else "")
        rep.append(f"| {m} | " + " | ".join(cells) + " |")
    rep.extend([
        "",
        "## Level-type category results at h=60 (event minus control; full CSV category_h60.csv)",
        "",
        "| level_type | family | events | fret Δ | fret t | mae Δ | mae t | retin Δ | retin t |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    by_cat = defaultdict(dict)
    for r in cat_rows:
        by_cat[r["level_type"]][r["metric"]] = r
    for t in sorted(by_cat):
        d = by_cat[t]
        r = d.get("fret", {})
        ra = d.get("mae", {})
        rr = d.get("retin", {})
        rep.append(
            f"| {t} | {r.get('level_family','')} | {r.get('n_ev',0)} "
            f"| {fnum(r.get('diff'))} | {fnum(r.get('z'),2)} "
            f"| {fnum(ra.get('diff'))} | {fnum(ra.get('z'),2)} "
            f"| {fnum(rr.get('diff'))} | {fnum(rr.get('z'),2)} |"
        )
    rep.extend([
        "",
        "## Asian session high/low — London vs New York penetration",
        "",
        "Event vs matched control within each session; and difference-in-differences",
        "(event−control in London) − (event−control in NY) at h=60.",
        "",
        "| metric | London event−control | t | NY event−control | t | DiD (L−NY) | t | p(DiD) | q(DiD) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    did_by = {r["metric"]: r for r in did_rows}
    for m in PRIMARY_METRICS:
        l = sess_ec[("london", m)]; ny = sess_ec[("ny", m)]; d = did_by[m]
        rep.append(
            f"| {m} | {fnum(l['diff'])} (z {fnum(l['z'],2)}) "
            f"| {fnum(l['z'],2)} | {fnum(ny['diff'])} (z {fnum(ny['z'],2)}) "
            f"| {fnum(ny['z'],2)} | {fnum(d['did_london_minus_ny'])} "
            f"| {fnum(d['z'],2)} | {fnum(d['p'],4)} | {fnum(d['q_bh_did'],4)} |"
        )
    rep.extend([
        "",
        "## Period stability (event minus control at h=60)",
        "",
        "| metric | dev 2020-23 | val 2024-25 | legacy 2026 |",
        "|---|---:|---:|---:|",
    ])
    pb = defaultdict(dict)
    for r in period_rows:
        pb[r["metric"]][r["period"]] = r
    for m in PRIMARY_METRICS:
        d = pb[m]
        cells = []
        for per in ("dev", "val", "legacy"):
            r = d.get(per)
            cells.append(f"{fnum(r['diff'])} (t {fnum(r['z'],2)})" if r else "")
        rep.append(f"| {m} | " + " | ".join(cells) + " |")
    rep.extend([
        "",
        "## Per-pair stability at h=60 (event minus control; full CSV pair_h60.csv)",
        "",
        "| pair | fret Δ | fret t | mae Δ | mae t | retin Δ | retin t |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ])
    bypair = defaultdict(dict)
    for r in pair_rows:
        bypair[r["pair"]][r["metric"]] = r
    for pr in sorted(bypair):
        d = bypair[pr]
        r = d.get("fret", {}); ra = d.get("mae", {}); rr = d.get("retin", {})
        rep.append(
            f"| {pr} | {fnum(r.get('diff'))} | {fnum(r.get('z'),2)} "
            f"| {fnum(ra.get('diff'))} | {fnum(ra.get('z'),2)} "
            f"| {fnum(rr.get('diff'))} | {fnum(rr.get('z'),2)} |"
        )
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- All effects are descriptive (no strategy/PnL/cost test). Level events and matched controls share market regimes; pair-day cluster-robust SE accounts for within-day clustering but overlapping forward horizons remain a limitation.",
        "- Controls are pooled matched pseudo-events (same pair, 30-min time-of-day bucket, ATR60 quintile, period, direction, depth/range width); they are not individually paired to events.",
        "- 2026 is legacy confirmation only; all 2020-2026 results are exploratory for the new programme until prospective 2027+ lockbox.",
        "- Local swing highs/lows and additional price-structure levels are deferred to RL-2.",
        "",
    ])
    (out_dir / "report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'report.md'} etc; elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
