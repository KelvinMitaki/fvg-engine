#!/usr/bin/env python3
"""RL-2A analysis — penetration threshold sensitivity on RL-1 reference levels.

Compares event-vs-control h60 effects across definitions:
  close_0 (frozen RL-1 primary; also close_0 RL-2A build used for prior-wick audit)
  close_2bps, close_5bps, close_1atr.
Primary BH family: 4 definitions x {mae_60, retin_60} = 8 tests.
Secondary: fret_60, mfe_60, peff_60, cons_60, prior-wick sweep audit, period/pair.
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
from rl1_analyze import bh_fdr, diff_stats, group_stats, quantile

METRICS = ["fret_60", "mfe_60", "mae_60", "retin_60", "peff_60", "cons_60"]
PRIMARY_METRICS = ["mae_60", "retin_60"]
SKIP_NEG = {"retin_60"}


def load_file(path, want_wick=False):
    n = 0
    is_ct = bytearray()
    pair_names = []; pair_map = {}
    period_names = []; period_map = {}
    pair_arr = array("h"); per_arr = array("h")
    level_names = []; level_map = {}
    level_arr = array("h")
    side_arr = array("b")
    clusters = array("i"); cmap = {}
    mets = {m: array("d") for m in METRICS}
    depth = array("d")
    wick_sweep = bytearray() if want_wick else None
    wick_touches = array("h") if want_wick else None
    day_arr = array("i")
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            n += 1
            is_ct.append(1 if row["is_control"] == "1" else 0)
            side_arr.append(int(float(row["side"])))
            for v, mp, names, arr in (
                (row["pair"], pair_map, pair_names, pair_arr),
                (row["period"], period_map, period_names, per_arr),
                (row["level_type"], level_map, level_names, level_arr),
            ):
                idx = mp.get(v)
                if idx is None:
                    idx = len(names); mp[v] = idx; names.append(v)
                arr.append(idx)
            pair = row["pair"]
            day = int(float(row.get("day_ord") or int(row["event_key"]) // 1440))
            day_arr.append(day)
            ck = (pair, day)
            cid = cmap.get(ck)
            if cid is None:
                cid = len(cmap); cmap[ck] = cid
            clusters.append(cid)
            for m in METRICS:
                v = row.get(m, "")
                try:
                    mets[m].append(float(v) if v not in ("", None) else float("nan"))
                except ValueError:
                    mets[m].append(float("nan"))
            try:
                depth.append(float(row["depth_bps"]) if row["depth_bps"] != "" else float("nan"))
            except ValueError:
                depth.append(float("nan"))
            if want_wick:
                try:
                    wick_sweep.append(1 if int(float(row.get("prior_wick_sweep", "0"))) else 0)
                except ValueError:
                    wick_sweep.append(0)
                try:
                    wick_touches.append(int(float(row.get("prior_wick_touches", "0"))))
                except ValueError:
                    wick_touches.append(0)
    ev_idx = [i for i in range(n) if is_ct[i] == 0]
    ct_idx = [i for i in range(n) if is_ct[i] == 1]
    return {
        "n": n, "is_ct": is_ct, "ev_idx": ev_idx, "ct_idx": ct_idx,
        "pair_names": pair_names, "pair_arr": pair_arr,
        "period_names": period_names, "per_arr": per_arr,
        "level_names": level_names, "level_arr": level_arr,
        "side": side_arr, "clusters": clusters, "mets": mets, "depth": depth,
        "wick_sweep": wick_sweep, "wick_touches": wick_touches,
        "day_arr": day_arr, "cluster_count": len(cmap),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rl1", type=Path, default=CM.OUT_ROOT / "rl/rl1/events.csv.gz")
    ap.add_argument("--rl2a-dir", type=Path, default=CM.OUT_ROOT / "rl/rl2a")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "rl/rl2a")
    args = ap.parse_args()
    out_dir = args.out_dir
    t0 = time.time()
    defs = [
        ("close_0", args.rl1, False),
        ("close_0_build", args.rl2a_dir / "events_close_0.csv.gz", True),
        ("close_2bps", args.rl2a_dir / "events_close_2bps.csv.gz", True),
        ("close_5bps", args.rl2a_dir / "events_close_5bps.csv.gz", True),
        ("close_1atr", args.rl2a_dir / "events_close_1atr.csv.gz", True),
    ]
    D = {}
    for name, path, want_wick in defs:
        if not Path(path).exists():
            print(f"missing {name}: {path}", flush=True)
            continue
        D[name] = load_file(path, want_wick=want_wick)
        print(f"loaded {name} rows={D[name]['n']} ev={len(D[name]['ev_idx'])} "
              f"ct={len(D[name]['ct_idx'])} in {time.time()-t0:.1f}s", flush=True)

    rows = []
    # baseline definitions to report: close_0 from frozen RL-1, plus D1-D3
    def_list = [d for d in ("close_0", "close_2bps", "close_5bps", "close_1atr") if d in D]
    for dname in def_list:
        dd = D[dname]
        ev = dd["ev_idx"]; ct = dd["ct_idx"]
        for m in METRICS:
            st = diff_stats(dd["mets"][m], ev, ct, dd["clusters"],
                            skip_negative=(m in SKIP_NEG))
            rows.append({
                "definition": dname, "metric": m,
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
    # BH primary family 4 definitions x {mae_60, retin_60}
    prim_rows = [r for r in rows if r["metric"] in PRIMARY_METRICS and r["definition"] in def_list]
    qp = bh_fdr([r["p"] for r in prim_rows])
    for r, q in zip(prim_rows, qp):
        r["q"] = q
    sec_rows = [r for r in rows if r not in prim_rows]
    qs = bh_fdr([r["p"] for r in sec_rows])
    for r, q in zip(sec_rows, qs):
        r["q"] = q
    # write full results
    fields = ["definition", "metric", "n_ev", "n_ct", "ev_mean", "ct_mean",
              "diff", "se", "z", "p", "q", "ci_lo", "ci_hi"]
    CM.write_csv(out_dir / "rl2a_results.csv", rows, fieldnames=fields)

    # event counts / depth / prior wick audit (use close_0_build when present for wick)
    count_rows = []
    for dname in [d for d in ("close_0", "close_0_build", "close_2bps", "close_5bps", "close_1atr") if d in D]:
        dd = D[dname]
        depths = sorted(dd["depth"][i] for i in dd["ev_idx"] if math.isfinite(dd["depth"][i]))
        rec = {
            "definition": dname, "n_events": len(dd["ev_idx"]),
            "n_controls": len(dd["ct_idx"]),
            "depth_bps_med": quantile(depths, 0.5),
            "depth_bps_mean": sum(depths) / len(depths) if depths else float("nan"),
        }
        if dd["wick_sweep"] is not None:
            sw = [dd["wick_sweep"][i] for i in dd["ev_idx"]]
            touches = [dd["wick_touches"][i] for i in dd["ev_idx"]]
            full_sw = array("d", (float(dd["wick_sweep"][i]) if dd["is_ct"][i] == 0
                                  else float("nan") for i in range(dd["n"])))
            st_sw = group_stats(full_sw, dd["ev_idx"], dd["clusters"])
            rec["prior_wick_sweep_rate"] = sum(sw) / max(1, len(sw))
            rec["prior_wick_sweep_se"] = st_sw["se"]
            rec["prior_wick_touches_med"] = quantile(sorted(touches), 0.5)
        count_rows.append(rec)
    write_fields = []
    for r in count_rows:
        for k in r:
            if k not in write_fields:
                write_fields.append(k)
    CM.write_csv(out_dir / "rl2a_event_counts.csv", count_rows, fieldnames=write_fields)

    # prior wick sweep split on close_0_build (or close_0 if wick present)
    wick_rows = []
    dw = D.get("close_0_build") or D.get("close_0")
    if dw is not None and dw["wick_sweep"] is not None:
        ev = dw["ev_idx"]
        sw_idx = [i for i in ev if dw["wick_sweep"][i] == 1]
        cl_idx = [i for i in ev if dw["wick_sweep"][i] == 0]
        for m in METRICS:
            # event-only swept vs clean (descriptive) and each vs all controls
            a = group_stats(dw["mets"][m], sw_idx, dw["clusters"], skip_negative=(m in SKIP_NEG))
            b = group_stats(dw["mets"][m], cl_idx, dw["clusters"], skip_negative=(m in SKIP_NEG))
            diff = a["mean"] - b["mean"]
            se = math.sqrt(a["se"] ** 2 + b["se"] ** 2)
            z = diff / se if se > 0 else 0.0
            p = math.erfc(abs(z) / math.sqrt(2.0))
            wick_rows.append({
                "metric": m, "n_swept": a["n"], "n_clean": b["n"],
                "swept_mean": a["mean"], "clean_mean": b["mean"],
                "diff_swept_clean": diff, "se": se, "z": z, "p": p,
                "ci_lo": diff - 1.96 * se, "ci_hi": diff + 1.96 * se,
            })
        qw = bh_fdr([r["p"] for r in wick_rows])
        for r, q in zip(wick_rows, qw):
            r["q"] = q
        CM.write_csv(out_dir / "rl2a_wick_split.csv", wick_rows,
                     fieldnames=["metric", "n_swept", "n_clean", "swept_mean",
                                 "clean_mean", "diff_swept_clean", "se", "z", "p",
                                 "q", "ci_lo", "ci_hi"])

    # period / pair stability for primary metrics across definitions
    stab_rows = []
    for dname in def_list:
        dd = D[dname]
        for split_kind in ("period", "pair"):
            names = dd["period_names"] if split_kind == "period" else dd["pair_names"]
            arr = dd["per_arr"] if split_kind == "period" else dd["pair_arr"]
            for si, sname in enumerate(names):
                ev_s = [i for i in dd["ev_idx"] if arr[i] == si]
                ct_s = [i for i in dd["ct_idx"] if arr[i] == si]
                if not ev_s or not ct_s:
                    continue
                for m in PRIMARY_METRICS:
                    st = diff_stats(dd["mets"][m], ev_s, ct_s, dd["clusters"],
                                    skip_negative=(m in SKIP_NEG))
                    stab_rows.append({
                        "definition": dname, "split": split_kind, "group": sname,
                        "metric": m, "n_ev": st.get("n_ev", 0), "n_ct": st.get("n_ct", 0),
                        "diff": st.get("diff", float("nan")), "se": st.get("se", float("nan")),
                        "z": st.get("z", float("nan")), "p": st.get("p", float("nan")),
                    })
    CM.write_csv(out_dir / "rl2a_stability.csv", stab_rows,
                 fieldnames=["definition", "split", "group", "metric", "n_ev", "n_ct",
                             "diff", "se", "z", "p"])

    def fnum(x, nd=4):
        if x is None or (isinstance(x, float) and not math.isfinite(x)):
            return ""
        return f"{x:.{nd}f}"
    rtab = {(r["definition"], r["metric"]): r for r in rows}
    rep = [
        "# RL-2A — Penetration threshold sensitivity on RL-1 reference levels",
        "",
        "- Frozen RL-1 reference-level universe, active windows, outcomes and matched-control protocol; definitions D0 close_0, D1 close_2bps, D2 close_5bps, D3 close_1atr (1.0*ATR60 at active-window start).",
        "- Event depth/outcomes measured relative to original level; primary BH family = 4 definitions x {mae_60, retin_60} (8 tests); other metrics/splits/prior-wick audit exploratory with q in CSVs.",
        "",
        "## 1. Event counts, depth, prior wick audit",
        "",
        "| definition | events | controls | depth median bps | prior wick-sweep event rate | prior wick touches median |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for r in count_rows:
        rep.append(f"| {r['definition']} | {r['n_events']} | {r['n_controls']} "
                   f"| {fnum(r.get('depth_bps_med'),3)} | {fnum(r.get('prior_wick_sweep_rate'),4)} "
                   f"| {fnum(r.get('prior_wick_touches_med'),2)} |")
    rep.extend([
        "",
        "## 2. h60 event-minus-control effects by definition (primary + secondary)",
        "",
        "| definition | metric | n ev | n ct | event | control | diff | SE | z | p | q | 95% CI |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ])
    order = {m: i for i, m in enumerate(METRICS)}
    for dname in def_list:
        for m in sorted(METRICS, key=lambda x: order[x]):
            r = rtab.get((dname, m))
            if not r:
                continue
            rep.append(f"| {dname} | {m} | {r['n_ev']} | {r['n_ct']} | {fnum(r['ev_mean'],4)} "
                       f"| {fnum(r['ct_mean'],4)} | {fnum(r['diff'],4)} | {fnum(r['se'],4)} "
                       f"| {fnum(r['z'],2)} | {fnum(r['p'],4)} | {fnum(r['q'],4)} "
                       f"| {fnum(r['ci_lo'],4)} to {fnum(r['ci_hi'],4)} |")
    if wick_rows:
        rep.extend([
            "",
            "## 3. Prior wick-only sweep split (D0 events; swept vs clean, event-only descriptive)",
            "",
            "| metric | n swept | n clean | swept | clean | diff | SE | z | p | q |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for r in wick_rows:
            rep.append(f"| {r['metric']} | {r['n_swept']} | {r['n_clean']} "
                       f"| {fnum(r['swept_mean'],4)} | {fnum(r['clean_mean'],4)} "
                       f"| {fnum(r['diff_swept_clean'],4)} | {fnum(r['se'],4)} "
                       f"| {fnum(r['z'],2)} | {fnum(r['p'],4)} | {fnum(r['q'],4)} |")
    rep.extend([
        "",
        "## 4. Stability summary (primary metrics, sign counts across period/pair)",
        "",
        "| definition | metric | groups | positive | negative | significant positive | significant negative |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for dname in def_list:
        for m in PRIMARY_METRICS:
            sub = [r for r in stab_rows if r["definition"] == dname and r["metric"] == m]
            pos = sum(1 for r in sub if r["diff"] > 0)
            neg = sum(1 for r in sub if r["diff"] < 0)
            sp = sum(1 for r in sub if r["diff"] > 0 and r["p"] < 0.05)
            sn = sum(1 for r in sub if r["diff"] < 0 and r["p"] < 0.05)
            rep.append(f"| {dname} | {m} | {len(sub)} | {pos} | {neg} | {sp} | {sn} |")
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- D0 uses frozen RL-1 events/controls; D1-D3 use identical RL-1 level universe/matching/outcomes with thresholded first-close crossing. ATR threshold uses ATR60 at active-window start (point-in-time).",
        "- Prior wick-only touches are bars before the close event with high>level (up) / low<level (down) while close stays inside; descriptive split is event-only (not re-matched controls).",
        "- Level1 descriptive only; pair-day cluster-robust SE; overlapping horizons; 2026 legacy only; 2020-2026 exploratory under PV-0; no PnL/cost/strategy claim.",
        "",
    ])
    (out_dir / "rl2a_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote RL2A report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
