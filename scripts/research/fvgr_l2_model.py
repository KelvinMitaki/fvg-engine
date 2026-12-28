#!/usr/bin/env python3
"""FVG-R1 Level 2 — causal tap-time model for Respected vs Disrespected.

Loads FVG-R1 L1 valid events (data/research/fvg_respect/fvgr_events_all.csv.gz),
attaches causal 15m HAR4/wavelet features at tap close, fits OLS linear
probability models M0 (structural) and M1 (M0+HAR4+wavelets) on dev 2020-2023,
evaluates val 2024-2025 and legacy 2026 (plus 2025H1-excluded val sensitivity),
and evaluates the pre-registered L2 gate for L3.
"""
from __future__ import annotations

import bisect
import csv
import gzip
import json
import math
import sys
import time
from array import array
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_wavelet as WV
from os1_analyze import quantile_cut
from pp2c_analyze import fit_ols_cols, predict_ols_cols, metrics_binary, cluster_dm
from rl1_analyze import bh_fdr

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/research/fvg_respect"
EPS = WV.EPS
WINDOW = 96
J = 10
HAR_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d", "wave_short", "wave_long"]


def load_panel():
    groups = defaultdict(lambda: {
        "keys": array("q"), "ret15": array("d"),
        "rv15": array("d"), "rv1": array("d")})
    path = CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz"
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        cur = None; g = None; dord_cache = {}
        for row in r:
            sym = row["symbol"]
            if sym != cur:
                cur = sym; g = groups[sym]
            ds = row["day"]
            do = dord_cache.get(ds)
            if do is None:
                do = date(int(ds[:4]), int(ds[4:6]), int(ds[6:8])).toordinal()
                dord_cache[ds] = do
            g["keys"].append(do * 1440 + int(row["minute"]))
            g["ret15"].append(float(row["ret15"]))
            g["rv15"].append(float(row["rv15"]))
            g["rv1"].append(float(row["rv1"]))
    return groups


def attach_har(rows, panel):
    by_sym = defaultdict(list)
    for i, r in enumerate(rows):
        by_sym[r["pair"]].append(i)
    out = {}
    for sym, idxs in sorted(by_sym.items()):
        g = panel.get(sym)
        if g is None:
            continue
        keys = g["keys"]; ret15 = g["ret15"]; rv15 = g["rv15"]; rv1 = g["rv1"]
        n = len(keys)
        prv2 = [0.0] * (n + 1)
        acc = 0.0
        for i in range(n):
            v = rv15[i]; acc += v * v; prv2[i + 1] = acc
        wpref, max_lag = WV.causal_modwt_prefix_sq(list(rv15), J)
        warmup = min(max_lag + WINDOW + max(0, WINDOW - 1), n - 10)
        n_in = 0
        for i in idxs:
            ev = rows[i]
            boundary = int(float(ev["tap_key"])) + 1
            limit = ((boundary) // 15) * 15 - 15
            p = bisect.bisect_right(keys, limit) - 1
            if p < warmup or p < WINDOW:
                continue
            rv1v = rv1[p]; rv15v = rv15[p]
            lrv1 = math.log(rv1v + EPS); lrv15 = math.log(rv15v + EPS)
            rv1h = math.sqrt(max(0.0, prv2[p + 1] - prv2[p + 1 - 4]))
            rv1d = math.sqrt(max(0.0, prv2[p + 1] - prv2[p + 1 - WINDOW]))
            lrv1h = math.log(rv1h + EPS); lrv1d = math.log(rv1d + EPS)
            lw = []
            for j in range(J):
                P = wpref[j]
                e = (P[p + 1] - P[p + 1 - WINDOW]) / WINDOW
                lw.append(math.log(e + EPS))
            out[ev["event_id"]] = {
                "lrv1": lrv1, "lrv15": lrv15, "lrv1h": lrv1h, "lrv1d": lrv1d,
                "wave_short": (lw[0] + lw[1] + lw[2]) / 3.0,
                "wave_long": (lw[7] + lw[8] + lw[9]) / 3.0,
            }
            n_in += 1
        print(f"[har {sym}] events={len(idxs)} valid={n_in} warmup={warmup}",
              flush=True)
    return out


def build_features(rows, har_map):
    # returns feature cols dict + sample row indices + names
    N = len(rows)
    cols = {k: array("d") for k in ["log_width_bps", "log_gap_adr",
                                    "log_disp_adr", "log_age_min", "fresh",
                                    "dir_bull", "log_r60_bps"] + HAR_FEATS}
    for i, r in enumerate(rows):
        def fl(k):
            try:
                return float(r[k])
            except Exception:
                return float("nan")
        wb = fl("width_bps"); ga = fl("gap_adr"); da = fl("disp_adr")
        ag = fl("age_min"); r6 = fl("r60_bps")
        cols["log_width_bps"].append(math.log(wb) if wb > 0 and math.isfinite(wb) else float("nan"))
        cols["log_gap_adr"].append(math.log(ga) if ga > 0 and math.isfinite(ga) else float("nan"))
        cols["log_disp_adr"].append(math.log(max(da, 1e-9)) if math.isfinite(da) and da >= 0 else float("nan"))
        cols["log_age_min"].append(math.log1p(max(0.0, ag)) if math.isfinite(ag) else float("nan"))
        cols["fresh"].append(float(r.get("fresh", "nan")) if r.get("fresh", "") != "" else float("nan"))
        cols["dir_bull"].append(1.0 if fl("direction") > 0 else 0.0)
        cols["log_r60_bps"].append(math.log(r6) if r6 > 0 and math.isfinite(r6) else float("nan"))
        hf = har_map.get(r["event_id"])
        for f in HAR_FEATS:
            cols[f].append(float(hf[f]) if hf else float("nan"))
    # categorical dummies: timeframe, pair, session
    dev_mask = [r["split"] == "dev" for r in rows]
    def add_dummies(vals, name, drop_first=True):
        present = sorted(set(vals[i] for i in range(N)
                             if dev_mask[i] and vals[i] not in ("", None)))
        names = []
        for j, cat in enumerate(present):
            if drop_first and j == 0:
                continue
            cn = f"{name}_{cat}"
            cols[cn] = array("d", (1.0 if vals[i] == cat else 0.0 for i in range(N)))
            names.append(cn)
        return names
    tf_names = add_dummies([r.get("timeframe", "") for r in rows], "tf")
    pair_names = add_dummies([r.get("pair", "") for r in rows], "pair")
    sess_names = add_dummies([r.get("session", "") for r in rows], "sess")
    return cols, tf_names + pair_names + sess_names


def eval_model(y, pred, idx):
    ys = [y[i] for i in idx]
    ps = [pred[i] for i in idx]
    mb = metrics_binary(ys, ps)
    return mb, [ys, ps]


def main() -> int:
    t0 = time.time()
    rows = []
    path = OUT / "fvgr_events_all.csv.gz"
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("respected_240", "") in ("", None):
                continue
            rows.append(r)
    print(f"loaded events={len(rows)} elapsed={time.time()-t0:.1f}s", flush=True)
    panel = load_panel()
    har = attach_har(rows, panel)
    cols, cat_names = build_features(rows, har)
    base_names = ["log_width_bps", "log_gap_adr", "log_disp_adr",
                  "log_age_min", "fresh", "dir_bull", "log_r60_bps"] + cat_names
    m0_names = base_names
    m1_names = base_names + HAR_FEATS
    # sample requires all features finite and target/vals present
    needed = list(dict.fromkeys(m1_names))
    fidx = []
    for i, r in enumerate(rows):
        if r["split"] not in ("dev", "val", "legacy"):
            continue
        ok = True
        for f in needed:
            if not math.isfinite(cols[f][i]):
                ok = False; break
        if ok and r.get("respected_240", "") not in ("", None):
            fidx.append(i)
    idx_dev = [i for i in fidx if rows[i]["split"] == "dev"]
    idx_val = [i for i in fidx if rows[i]["split"] == "val"]
    idx_leg = [i for i in fidx if rows[i]["split"] == "legacy"]
    idx_val_clean = [i for i in idx_val if str(rows[i].get("is_2025H1", "0")) != "1"]
    print(f"sample rows={len(fidx)} dev/val/legacy={len(idx_dev)}/{len(idx_val)}/{len(idx_leg)} "
          f"val_clean={len(idx_val_clean)} elapsed={time.time()-t0:.1f}s", flush=True)
    y240 = [int(float(r["respected_240"])) if r.get("respected_240", "") != "" else 0
            for r in rows]
    targets = [("respected_240", y240)]
    for extra in ("respected_60", "respected_eod"):
        yy = [int(float(r[extra])) if r.get(extra, "") != "" else 0 for r in rows]
        targets.append((extra, yy))
    result_rows = []
    comp_rows = []
    primary_info = {}
    frozen_model = None
    frozen_scores = None
    for tgt, y in targets:
        ydev = [y[i] for i in idx_dev]
        base_rate = sum(ydev) / len(ydev) if ydev else float("nan")
        const_val = [base_rate] * len(idx_val)
        const_leg = [base_rate] * len(idx_leg)
        preds = {}
        for mname, feats in (("M0", m0_names), ("M1", m1_names)):
            means, sds, coef = fit_ols_cols(cols, feats, y, idx_dev)
            pv = predict_ols_cols(cols, feats, means, sds, coef, idx_val)
            pl = predict_ols_cols(cols, feats, means, sds, coef, idx_leg)
            pv = [min(1.0, max(0.0, v)) for v in pv]
            pl = [min(1.0, max(0.0, v)) for v in pl]
            # clean val prediction requires indices mapping
            all_x = list(range(len(rows)))
            pclean_all = predict_ols_cols(cols, feats, means, sds, coef, all_x)
            pclean = [min(1.0, max(0.0, pclean_all[i])) for i in idx_val_clean]
            preds[mname] = {"val": pv, "leg": pl, "val_clean": pclean}
            if tgt == "respected_240" and mname == "M1":
                frozen_model = {
                    "target": "respected_240", "model": "M1",
                    "features": list(feats), "means": means, "sds": sds,
                    "coef": coef, "base_rate": base_rate,
                    "n_train": len(idx_dev),
                }
                frozen_scores = [min(1.0, max(0.0, pclean_all[i])) for i in range(len(rows))]
        for split_name, idx, getp in (
            ("val", idx_val, lambda m: preds[m]["val"]),
            ("legacy", idx_leg, lambda m: preds[m]["leg"]),
            ("val_ex2025H1", idx_val_clean, lambda m: preds[m]["val_clean"]),
        ):
            pconst = [base_rate] * len(idx)
            for mname, p in (("const", pconst), ("M0", getp("M0")),
                             ("M1", getp("M1"))):
                mb = metrics_binary([y[i] for i in idx], p)
                result_rows.append({
                    "target": tgt, "split": split_name, "model": mname,
                    "n": len(idx), "auc": mb["auc"], "brier": mb["brier"],
                    "base_rate": mb["base_rate"],
                })
            # comparisons M1 vs const and M1 vs M0
            cl = [(rows[i]["pair"], int(float(rows[i]["tap_key"])) // 1440)
                  for i in idx]
            yv = [y[i] for i in idx]
            for cname, pa, pb in (
                ("M1_vs_const", getp("M1"), pconst),
                ("M1_vs_M0", getp("M1"), getp("M0")),
                ("M0_vs_const", getp("M0"), pconst),
            ):
                sqa = [(yv[k] - pa[k]) ** 2 for k in range(len(idx))]
                sqb = [(yv[k] - pb[k]) ** 2 for k in range(len(idx))]
                dm = cluster_dm(sqa, sqb, cl)
                comp_rows.append({
                    "target": tgt, "split": split_name, "comparison": cname,
                    "n": len(idx),
                    "mse_a": sum(sqa) / len(sqa), "mse_b": sum(sqb) / len(sqb),
                    "mse_improve": sum(sqb) / len(sqb) - sum(sqa) / len(sqa),
                    **dm,
                })
                if tgt == "respected_240" and split_name in ("val", "val_ex2025H1"):
                    primary_info[(split_name, cname)] = {
                        "p": dm["dm_p"], "improve": sum(sqb) / len(sqb) - sum(sqa) / len(sqa),
                        "t": dm["dm_t"], "n": len(idx)}
        if tgt == "respected_240":
            for split_name, idx, key in (("val", idx_val, "val"),
                                         ("legacy", idx_leg, "legacy"),
                                         ("val_ex2025H1", idx_val_clean, "val_clean")):
                for mname in ("const", "M0", "M1"):
                    p = ([base_rate] * len(idx) if mname == "const" else
                         preds[mname]["val"] if split_name == "val" else
                         preds[mname]["leg"] if split_name == "legacy" else
                         preds[mname]["val_clean"])
                    mb = metrics_binary([y[i] for i in idx], p)
                    primary_info[(split_name, f"metrics_{mname}")] = {
                        "auc": mb["auc"], "brier": mb["brier"], "n": len(idx),
                        "base_rate": mb["base_rate"]}
    # write CSVs
    def wr(path, rows_):
        if not rows_: return
        keys=[]
        for r in rows_:
            for k in r:
                if k not in keys: keys.append(k)
        with path.open("w", newline="", encoding="utf-8") as f:
            w=csv.DictWriter(f, fieldnames=keys, restval="")
            w.writeheader()
            for r in rows_:
                out={}
                for k in keys:
                    v=r.get(k,"")
                    if isinstance(v,float):
                        out[k]="" if math.isnan(v) else (round(v,8) if math.isfinite(v) else "inf")
                    else: out[k]=v
                w.writerow(out)
    wr(OUT/"fvgr_l2_results.csv", result_rows)
    wr(OUT/"fvgr_l2_comparisons.csv", comp_rows)
    # BH-FDR primary val family: M1 vs const and M1 vs M0 on respected_240
    pvals = []
    for cname in ("M1_vs_const", "M1_vs_M0"):
        pvals.append(primary_info.get(("val", cname), {}).get("p", 1.0))
    qs = bh_fdr(pvals)
    qmap = {"M1_vs_const": qs[0], "M1_vs_M0": qs[1]}
    val_auc_m1 = primary_info[("val", "metrics_M1")]
    leg_auc_m1 = primary_info[("legacy", "metrics_M1")]
    clean_auc_m1 = primary_info[("val_ex2025H1", "metrics_M1")]
    val_imp = primary_info[("val", "M1_vs_const")]["improve"]
    leg_imp = next((r["mse_improve"] for r in comp_rows
                    if r["target"] == "respected_240" and r["split"] == "legacy"
                    and r["comparison"] == "M1_vs_const"), float("nan"))
    clean_imp = primary_info[("val_ex2025H1", "M1_vs_const")]["improve"]
    gate_checks = {
        "val_brier_improve_pos": val_imp > 0,
        "val_q_lt_05": qmap["M1_vs_const"] < 0.05,
        "val_auc_ge_055": val_auc_m1["auc"] >= 0.55,
        "legacy_auc_ge_055": leg_auc_m1["auc"] >= 0.55,
        "legacy_brier_improve_pos": leg_imp > 0,
        "clean_val_auc_ge_055": clean_auc_m1["auc"] >= 0.55,
        "clean_val_improve_pos": clean_imp > 0,
    }
    gate_passed = all(gate_checks.values())
    if frozen_model is not None:
        with (OUT/"fvgr_l2_model.json").open("w", encoding="utf-8") as f:
            json.dump(frozen_model, f)
        with gzip.open(OUT/"fvgr_l2_predictions.csv.gz", "wt", newline="", encoding="utf-8", compresslevel=6) as f:
            w = csv.DictWriter(f, fieldnames=["event_id","pair","timeframe","direction",
                                              "tap_key","tap_date","split","is_2025H1",
                                              "score"])
            w.writeheader()
            for i in fidx:
                r = rows[i]
                w.writerow({
                    "event_id": r["event_id"], "pair": r["pair"],
                    "timeframe": r["timeframe"], "direction": r["direction"],
                    "tap_key": r["tap_key"], "tap_date": r["tap_date"],
                    "split": r["split"], "is_2025H1": r.get("is_2025H1",""),
                    "score": round(frozen_scores[i], 8),
                })
    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v): return ""
            return f"{v:.{nd}f}"
        return str(v)
    rep = [
        "# FVG-R1 Level 2 — causal tap-time prediction of Respected vs Disrespected",
        "",
        "Pre-registered L2 protocol: research/fvg_respect/2026-12-28-FVG-R1-protocol.md. Events from FVG-R1 L1 valid sample; features at tap close; OLS linear probability M0 structural vs M1=M0+HAR4+wavelets; train dev 2020-2023; val 2024-2025 (+ clean val excluding 2025H1); legacy 2026.",
        "",
        f"- Sample after feature/ADR/warmup filters: n={len(fidx)}; dev/val/legacy={len(idx_dev)}/{len(idx_val)}/{len(idx_leg)}; val_ex2025H1={len(idx_val_clean)}.",
        "",
        "## Primary target respected_240",
        "",
        "| split | model | n | AUC | Brier | base rate |",
        "|---|---|---:|---:|---:|---:|",
    ]
    for r in result_rows:
        if r["target"] == "respected_240":
            rep.append(f"| {r['split']} | {r['model']} | {r['n']} | {fn(r['auc'])} "
                       f"| {fn(r['brier'])} | {fn(r['base_rate'])} |")
    rep += ["", "## Primary comparisons (val targeted; cluster DM on squared errors)", "",
            "| target | split | comparison | n | MSE improve | DM t | p | q |",
            "|---|---|---|---:|---:|---:|---:|---:|"]
    for r in comp_rows:
        if r["target"] == "respected_240" and r["split"] in ("val", "legacy", "val_ex2025H1"):
            q = qmap.get(r["comparison"], "") if r["split"] == "val" else ""
            rep.append(f"| {r['target']} | {r['split']} | {r['comparison']} | {r['n']} "
                       f"| {fn(r['mse_improve'],6)} | {fn(r['dm_t'],2)} | {fn(r['dm_p'])} "
                       f"| {fn(q)} |")
    rep += ["", "## L2 support gate for L3", "",
            f"- Gate passed: **{gate_passed}**"]
    for k, v in gate_checks.items():
        rep.append(f"- {k}: {v}")
    rep += ["", "## Secondary horizons (exploratory)", "",
            "| target | split | model | n | AUC | Brier |", "|---|---|---|---:|---:|---:|"]
    for r in result_rows:
        if r["target"] != "respected_240" and r["split"] in ("val", "legacy"):
            rep.append(f"| {r['target']} | {r['split']} | {r['model']} | {r['n']} "
                       f"| {fn(r['auc'])} | {fn(r['brier'])} |")
    rep += ["", "Limitations: linear probability OLS, pooled timeframes with dummies; events overlap and cluster by pair-day; no PnL/trading claim; 2025H1 sensitivity shown; L3 blocked if gate fails.", ""]
    (OUT/"fvgr_l2_report.md").write_text("\n".join(rep)+"\n", encoding="utf-8")
    with (OUT/"fvgr_l2_gate.json").open("w", encoding="utf-8") as f:
        json.dump({"gate_passed": gate_passed, "checks": gate_checks,
                   "q": qmap, "primary_info": {str(k): v for k, v in primary_info.items()}},
                  f, indent=2, default=str)
    print(f"Wrote L2 outputs gate={gate_passed} elapsed={time.time()-t0:.1f}s",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
