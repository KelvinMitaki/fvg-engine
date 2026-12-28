#!/usr/bin/env python3
"""RL-2B analysis — local swing and swing-cluster reference-level event study.

Reads data/research/rl/rl2b/events.csv.gz. Primary h60 family: local_swing
level events vs matched controls for fret_60, mfe_60, mae_60, retin_60
(BH-FDR). Secondary: local_swing_cluster, peff/cons, horizons, level-type
splits, period/pair stability.
"""
from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
from rl1_analyze import bh_fdr, diff_stats, load_data, quantile

PRIMARY = ["fret_60", "mfe_60", "mae_60", "retin_60"]
OTHER = ["peff_60", "cons_60"]
HORIZONS = [1, 5, 15, 30, 60, 120]
CORE = ["fret", "mfe", "mae", "retin", "peff", "cons"]
SKIP_NEG = {"retin", "ropp"}


def fnum(x, nd=4):
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return ""
    return f"{x:.{nd}f}"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", type=Path,
                    default=CM.OUT_ROOT / "rl/rl2b/events.csv.gz")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "rl/rl2b")
    args = ap.parse_args()
    out_dir = args.out_dir
    t0 = time.time()
    D = load_data(args.data)
    print(f"loaded rows={D['n']} clusters={D['cluster_count']} in {time.time()-t0:.1f}s",
          flush=True)
    fams = D["cat_names"]["level_family"]
    fam_arr = D["cat_arr"]["level_family"]
    lt_names = D["cat_names"]["level_type"]
    lt_arr = D["cat_arr"]["level_type"]
    lvl_names = D["cat_names"]["level_type"]
    is_ct = D["is_control"]
    clusters = D["clusters"]
    # family subsets
    def subset(fam_name):
        fi = fams.index(fam_name) if fam_name in fams else -1
        ev = [i for i in range(D["n"]) if is_ct[i] == 0 and fam_arr[i] == fi]
        ct = [i for i in range(D["n"]) if is_ct[i] == 1 and fam_arr[i] == fi]
        return ev, ct

    ev_sw, ct_sw = subset("local_swing")
    ev_cl, ct_cl = subset("local_swing_cluster")
    results = []
    for fam, ev, ct in (("local_swing", ev_sw, ct_sw),
                        ("local_swing_cluster", ev_cl, ct_cl)):
        for m in PRIMARY + OTHER:
            st = diff_stats(D["out"][(m.replace("_60", ""), 60)], ev, ct,
                            clusters, skip_negative=(m.replace("_60", "") in SKIP_NEG))
            results.append({
                "family": fam, "metric": m,
                "n_ev": st.get("n_ev", 0), "n_ct": st.get("n_ct", 0),
                "ev_mean": st.get("ev_mean", float("nan")),
                "ct_mean": st.get("ct_mean", float("nan")),
                "diff": st.get("diff", float("nan")),
                "se": st.get("se", float("nan")),
                "z": st.get("z", float("nan")),
                "p": st.get("p", float("nan")),
                "ci_lo": st.get("ci_lo", float("nan")),
                "ci_hi": st.get("ci_hi", float("nan")),
            })
    prim = [r for r in results if r["family"] == "local_swing" and r["metric"] in PRIMARY]
    qp = bh_fdr([r["p"] for r in prim])
    for r, q in zip(prim, qp):
        r["q_primary"] = q
    sec = [r for r in results if not (r["family"] == "local_swing" and r["metric"] in PRIMARY)]
    qs = bh_fdr([r["p"] for r in sec])
    for r, q in zip(sec, qs):
        r["q_exploratory"] = q
    fields = ["family", "metric", "n_ev", "n_ct", "ev_mean", "ct_mean", "diff",
              "se", "z", "p", "q_primary", "q_exploratory", "ci_lo", "ci_hi"]
    CM.write_csv(out_dir / "rl2b_results_h60.csv", results, fieldnames=fields)

    # level-type splits (local_swing high/low, cluster high/low)
    split_rows = []
    for lname in lvl_names:
        li = lvl_names.index(lname)
        ev = [i for i in range(D["n"]) if is_ct[i] == 0 and lt_arr[i] == li]
        ct = [i for i in range(D["n"]) if is_ct[i] == 1 and lt_arr[i] == li]
        if not ev or not ct:
            continue
        for m in PRIMARY:
            st = diff_stats(D["out"][(m.replace("_60", ""), 60)], ev, ct, clusters,
                            skip_negative=(m.replace("_60", "") in SKIP_NEG))
            split_rows.append({
                "level_type": lname, "metric": m, "n_ev": st.get("n_ev", 0),
                "n_ct": st.get("n_ct", 0), "ev_mean": st.get("ev_mean", float("nan")),
                "ct_mean": st.get("ct_mean", float("nan")),
                "diff": st.get("diff", float("nan")), "se": st.get("se", float("nan")),
                "z": st.get("z", float("nan")), "p": st.get("p", float("nan")),
            })
    qlt = bh_fdr([r["p"] for r in split_rows])
    for r, q in zip(split_rows, qlt):
        r["q"] = q
    CM.write_csv(out_dir / "rl2b_level_type_splits.csv", split_rows,
                 fieldnames=["level_type", "metric", "n_ev", "n_ct", "ev_mean", "ct_mean",
                             "diff", "se", "z", "p", "q"])

    # horizon profile (local_swing + cluster)
    horiz_rows = []
    for fam, ev, ct in (("local_swing", ev_sw, ct_sw),
                        ("local_swing_cluster", ev_cl, ct_cl)):
        for h in HORIZONS:
            for m in CORE:
                st = diff_stats(D["out"][(m, h)], ev, ct, clusters,
                                skip_negative=(m in SKIP_NEG))
                horiz_rows.append({
                    "family": fam, "horizon": h, "metric": m,
                    "n_ev": st.get("n_ev", 0), "n_ct": st.get("n_ct", 0),
                    "ev_mean": st.get("ev_mean", float("nan")),
                    "ct_mean": st.get("ct_mean", float("nan")),
                    "diff": st.get("diff", float("nan")),
                    "se": st.get("se", float("nan")),
                    "z": st.get("z", float("nan")), "p": st.get("p", float("nan")),
                })
    CM.write_csv(out_dir / "rl2b_horizon_profile.csv", horiz_rows,
                 fieldnames=["family", "horizon", "metric", "n_ev", "n_ct", "ev_mean",
                             "ct_mean", "diff", "se", "z", "p"])

    # period/pair stability primary
    stab_rows = []
    for split_kind in ("period", "pair"):
        names = D["cat_names"][split_kind]
        arr = D["cat_arr"][split_kind]
        for si, sname in enumerate(names):
            ev = [i for i in ev_sw if arr[i] == si]
            ct = [i for i in ct_sw if arr[i] == si]
            if not ev or not ct:
                continue
            for m in PRIMARY:
                st = diff_stats(D["out"][(m.replace("_60", ""), 60)], ev, ct, clusters,
                                skip_negative=(m.replace("_60", "") in SKIP_NEG))
                stab_rows.append({
                    "split": split_kind, "group": sname, "metric": m,
                    "n_ev": st.get("n_ev", 0), "n_ct": st.get("n_ct", 0),
                    "diff": st.get("diff", float("nan")), "se": st.get("se", float("nan")),
                    "z": st.get("z", float("nan")), "p": st.get("p", float("nan")),
                })
    CM.write_csv(out_dir / "rl2b_stability.csv", stab_rows,
                 fieldnames=["split", "group", "metric", "n_ev", "n_ct", "diff",
                             "se", "z", "p"])

    # count summary
    cnt_rows = []
    for lname in lvl_names:
        li = lvl_names.index(lname)
        cnt_rows.append({"level_type": lname,
                         "events": sum(1 for i in range(D["n"]) if is_ct[i] == 0 and lt_arr[i] == li),
                         "controls": sum(1 for i in range(D["n"]) if is_ct[i] == 1 and lt_arr[i] == li)})
    CM.write_csv(out_dir / "rl2b_counts.csv", cnt_rows,
                 fieldnames=["level_type", "events", "controls"])

    rtab = {(r["family"], r["metric"]): r for r in results}
    rep = [
        "# RL-2B — Local swing and swing-cluster reference-level event study",
        "",
        f"- Data: causal M15 swing pivots (K=5; NY-aligned M15 buckets from M1), active 1440m, first M1 close crossing (threshold 0); matched controls via RL-1 protocol; rows={D['n']}, pair-day clusters={D['cluster_count']}.",
        "- Primary BH family: local_swing h60 {fret, mfe, mae, retin} (4 tests); local_swing_cluster and other metrics/horizons/splits exploratory with q.",
        "",
        "## 1. Event counts by level type",
        "",
        "| level_type | events | controls |",
        "|---|---:|---:|",
    ]
    for r in cnt_rows:
        rep.append(f"| {r['level_type']} | {r['events']} | {r['controls']} |")
    rep.extend([
        "",
        "## 2. h60 event-minus-control effects",
        "",
        "| family | metric | n ev | n ct | event | control | diff | SE | z | p | q (primary/exploratory) | 95% CI |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    for fam in ("local_swing", "local_swing_cluster"):
        for m in PRIMARY + OTHER:
            r = rtab.get((fam, m))
            if not r:
                continue
            q = r.get("q_primary", r.get("q_exploratory"))
            rep.append(f"| {fam} | {m} | {r['n_ev']} | {r['n_ct']} | {fnum(r['ev_mean'])} "
                       f"| {fnum(r['ct_mean'])} | {fnum(r['diff'])} | {fnum(r['se'])} "
                       f"| {fnum(r['z'],2)} | {fnum(r['p'],4)} | {fnum(q,4)} "
                       f"| {fnum(r['ci_lo'])} to {fnum(r['ci_hi'])} |")
    rep.extend([
        "",
        "## 3. Level-type splits at h60 (primary metrics; exploratory q)",
        "",
        "| level_type | metric | n ev | n ct | diff | SE | z | p | q |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in split_rows:
        rep.append(f"| {r['level_type']} | {r['metric']} | {r['n_ev']} | {r['n_ct']} "
                   f"| {fnum(r['diff'])} | {fnum(r['se'])} | {fnum(r['z'],2)} "
                   f"| {fnum(r['p'],4)} | {fnum(r['q'],4)} |")
    rep.extend([
        "",
        "## 4. Stability summary (local_swing primary h60, period+pair groups)",
        "",
        "| metric | groups | positive | negative | significant positive | significant negative |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for m in PRIMARY:
        sub = [r for r in stab_rows if r["metric"] == m]
        rep.append(f"| {m} | {len(sub)} | {sum(1 for r in sub if r['diff'] > 0)} "
                   f"| {sum(1 for r in sub if r['diff'] < 0)} "
                   f"| {sum(1 for r in sub if r['diff'] > 0 and r['p'] < 0.05)} "
                   f"| {sum(1 for r in sub if r['diff'] < 0 and r['p'] < 0.05)} |")
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- All levels causal: M15 pivots confirmed at completion of right-side K=5 bars; active windows start at confirmation; no same-bar confirmation lookahead.",
        "- Controls matched via RL-1 protocol (pair, 30m time-of-day, ATR60 quintile, period, ±5 bars around events, depth-matched virtual controls); overlapping events/horizons handled by pair-day cluster-robust SE, not full overlap bootstrap.",
        "- Local swing/cluster levels have active windows capped at 24h and K/tolerance parameters pre-specified; sensitivity to these parameters deferred.",
        "- Level1 descriptive only; 2026 legacy only; 2020-2026 exploratory under PV-0; no predictive/PnL/cost/strategy claim.",
        "",
    ])
    (out_dir / "rl2b_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote RL2B report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
