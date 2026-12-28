#!/usr/bin/env python3
"""OS-1 secondary arm B2 — local causal DFA / multifractal features.

Pre-registered secondary/exploratory arm: all8e + h2 + mwidth vs all8e alone,
where h2 = H(2) and mwidth = H(-4) - H(4) from the MR-3B MF-DFA estimator on
a trailing window of 2048 completed 15m intervals (~21-24 trading days),
computed on a stride-96 grid (1 day) and mapped causally to the latest grid
value at or before the event decision close.

Market panels:
  FX: data/research/multi_resolution_mr3/panel15m.csv.gz (FX7 15m trading-time)
  NQ: 15m panel built from data/research/futures_hf/csv/NQ_1m.csv.gz with the
      same FUT-1 bucket logic (15 consecutive 1m bars).

Targets/models reuse OS-1 (log1p(MFE_60_R60) continuous; top-quartile binary
using the frozen OS-1 dev p75 cutoff per market). Only rows with valid causal
DFA features enter the B2 comparison; base/all8e are refit on that same subset
for a like-for-like comparison.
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
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import futures_ce2_features as FC
from multi_resolution_multifractal import mfdfa_h
from os1_analyze import (
    HORIZONS, FX_FEATS, FX_BASE, NQ_FEATS, NQ_BASE,
    load_targets, load_features, quantile_cut, spearman,
    cluster_spearman_boot,
)
from pp2c_analyze import (
    fit_ols_cols, predict_ols_cols, metrics_binary, cluster_dm,
)
from rl1_analyze import bh_fdr

WINDOW = 2048
STRIDE = 96
SCALES = [8, 16, 32, 64, 128, 256]
QS = [-4, 4, 2]
DFA_FEATS = ["dfa_h2", "dfa_mwidth"]


def rolling_dfa(ret15):
    base = WINDOW - 1
    n = len(ret15)
    g_h2 = []
    g_w = []
    for t in range(base, n, STRIDE):
        H = mfdfa_h(ret15[t - WINDOW + 1:t + 1], SCALES, QS)
        g_h2.append(H[2])
        g_w.append(H[-4] - H[4])
    return g_h2, g_w


def map_grid_value(keys, evkey):
    limit = ((evkey + 1) // 15) * 15 - 15
    p = bisect.bisect_right(keys, limit) - 1
    if p < WINDOW - 1:
        return None
    j = (p - (WINDOW - 1)) // STRIDE
    return j


def build_fx_dfa(rows):
    """Return event_id -> (h2, mwidth) for FX targets."""
    by_pair = defaultdict(list)
    for r in rows:
        by_pair[r["pair"]].append(r)
    out = {}
    t0 = time.time()
    with gzip.open(CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz",
                   "rt", newline="", encoding="utf-8") as f:
        rd = csv.DictReader(f)
        cur_sym = None
        keys = None
        ret15 = None
        dord_cache = {}

        def flush(sym, keys, ret15):
            if sym is None or sym not in by_pair:
                return
            g_h2, g_w = rolling_dfa(ret15)
            if not g_h2:
                return
            n_mapped = 0
            for r in by_pair[sym]:
                j = map_grid_value(keys, int(r["event_key"]))
                if j is None:
                    continue
                if j >= len(g_h2):
                    j = len(g_h2) - 1
                out[r["event_id"]] = (g_h2[j], g_w[j])
                n_mapped += 1
            print(f"[FX DFA {sym}] grid={len(g_h2)} mapped={n_mapped}/"
                  f"{len(by_pair[sym])} elapsed={time.time()-t0:.1f}s",
                  flush=True)

        for row in rd:
            sym = row["symbol"]
            if sym != cur_sym:
                if cur_sym is not None:
                    flush(cur_sym, keys, ret15)
                cur_sym = sym
                keys = []
                ret15 = []
            ds = row["day"]
            do = dord_cache.get(ds)
            if do is None:
                do = date(int(ds[:4]), int(ds[4:6]), int(ds[6:8])).toordinal()
                dord_cache[ds] = do
            keys.append(do * 1440 + int(row["minute"]))
            ret15.append(float(row["ret15"]))
        flush(cur_sym, keys, ret15)
    return out


def build_nq_dfa(rows):
    keys1, closes = FC.load_bars_nq(
        CM.OUT_ROOT / "futures_hf/csv/NQ_1m.csv.gz")
    pkeys, ret1, rv1, ret15, rv15 = FC.build_panel(keys1, closes)
    del keys1, closes
    g_h2, g_w = rolling_dfa(ret15)
    out = {}
    n_mapped = 0
    for r in rows:
        j = map_grid_value(pkeys, int(float(r["event_key"])))
        if j is None:
            continue
        if j >= len(g_h2):
            j = len(g_h2) - 1
        out[r["event_id"]] = (g_h2[j], g_w[j])
        n_mapped += 1
    print(f"[NQ DFA] grid={len(g_h2)} mapped={n_mapped}/{len(rows)}",
          flush=True)
    return out


def add_dfa_cols(rows, feat_map, N):
    cols = {f: array("d", [0.0]) * N for f in DFA_FEATS}
    valid = bytearray(N)
    for i, r in enumerate(rows):
        v = feat_map.get(r["event_id"])
        if v is None:
            continue
        cols["dfa_h2"][i] = v[0]
        cols["dfa_mwidth"][i] = v[1]
        valid[i] = 1
    return cols, valid


def fit_eval(cols, feats, y, idx_tr, idx_te):
    means, sds, coef = fit_ols_cols(cols, feats, y, idx_tr)
    return predict_ols_cols(cols, feats, means, sds, coef, idx_te)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path,
                    default=CM.OUT_ROOT / "overshoot")
    ap.add_argument("--boot-reps", type=int, default=200)
    args = ap.parse_args()
    d = args.data_dir
    t0 = time.time()
    print(f"FX_BASE={len(FX_BASE)} FX_FEATS={len(FX_FEATS)} "
          f"NQ_BASE={len(NQ_BASE)} NQ_FEATS={len(NQ_FEATS)}", flush=True)

    fx_rows = load_targets(d / "os1_targets_FX.csv.gz")
    nq_rows = load_targets(d / "os1_targets_NQ.csv.gz")

    fx_map = build_fx_dfa(fx_rows)
    nq_map = build_nq_dfa(nq_rows)
    print(f"DFA features built in {time.time()-t0:.1f}s; "
          f"FX valid={len(fx_map)}/{len(fx_rows)} "
          f"NQ valid={len(nq_map)}/{len(nq_rows)}", flush=True)

    out_rows = []
    wf_rows = []
    comp_rows = []
    summaries = []
    specs = {
        "FX": (fx_rows, fx_map, CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz",
               FX_BASE, FX_FEATS),
        "NQ": (nq_rows, nq_map, CM.OUT_ROOT / "futures/events_ce2_NQ.csv.gz",
               NQ_BASE, NQ_FEATS),
    }
    for market, (rows, fmap, ev_path, base_feats, all_feats) in specs.items():
        N = len(rows)
        cols, _ = load_features(ev_path, all_feats, [r["event_id"] for r in rows])
        dcols, valid = add_dfa_cols(rows, fmap, N)
        for f in DFA_FEATS:
            cols[f] = dcols[f]
        all_dfa = list(all_feats) + DFA_FEATS
        periods = [r["period"] for r in rows]
        years = array("h", (int(float(r["year"])) for r in rows))
        mfe60 = [float(r["mfe_60_r60"]) if r["mfe_60_r60"] != "" else float("nan")
                 for r in rows]
        # frozen OS-1 dev p75 cutoff computed on all OS-1 dev rows (same as os1_analyze)
        dev_all = [i for i in range(N) if periods[i] == "dev"]
        dev_vals = sorted(mfe60[i] for i in dev_all)
        cut_p75 = quantile_cut(dev_vals, 0.75)
        y_log = [math.log1p(max(0.0, mfe60[i])) for i in range(N)]
        y_bin = [1 if mfe60[i] >= cut_p75 else 0 for i in range(N)]
        idx_dev = [i for i in range(N) if periods[i] == "dev" and valid[i]]
        idx_val = [i for i in range(N) if periods[i] == "val" and valid[i]]
        idx_leg = [i for i in range(N) if periods[i] == "legacy" and valid[i]]
        cmap = {}; clusters = array("i")
        for i, r in enumerate(rows):
            day = int(float(r["event_key"])) // 1440
            ck = (r.get("pair", market), day)
            cid = cmap.get(ck)
            if cid is None:
                cid = len(cmap); cmap[ck] = cid
            clusters.append(cid)
        print(f"[{market}] N={N} valid_dfa={sum(valid)} dev/val/legacy="
              f"{len(idx_dev)}/{len(idx_val)}/{len(idx_leg)} "
              f"cut_p75={cut_p75:.4f} elapsed={time.time()-t0:.1f}s",
              flush=True)
        # feature summary + collinearity with all8e features on dev
        h2v = [dcols["dfa_h2"][i] for i in idx_dev]
        wv = [dcols["dfa_mwidth"][i] for i in idx_dev]

        def mean_sd(v):
            m = sum(v) / len(v)
            sd = math.sqrt(sum((x - m) ** 2 for x in v) / len(v))
            return m, sd

        def pearson(x, y):
            mx = sum(x) / len(x); my = sum(y) / len(y)
            num = sum((x[k] - mx) * (y[k] - my) for k in range(len(x)))
            dx = math.sqrt(sum((x[k] - mx) ** 2 for k in range(len(x))))
            dy = math.sqrt(sum((y[k] - my) ** 2 for k in range(len(y))))
            return num / (dx * dy) if dx > 0 and dy > 0 else 0.0

        h2m, h2s = mean_sd(h2v)
        wm, ws = mean_sd(wv)
        max_corr = {}
        for f in all_feats:
            fv = [cols[f][i] for i in idx_dev]
            if max(abs(v) for v in fv) == 0 and min(fv) == 0:
                continue
            c1 = abs(pearson(h2v, fv))
            c2 = abs(pearson(wv, fv))
            if c1 > max_corr.get("h2", (0, ""))[0]:
                max_corr["h2"] = (c1, f)
            if c2 > max_corr.get("mwidth", (0, ""))[0]:
                max_corr["mwidth"] = (c2, f)
        summaries.append({
            "market": market, "n_valid": sum(valid),
            "n_dev": len(idx_dev), "n_val": len(idx_val),
            "n_legacy": len(idx_leg),
            "h2_mean": h2m, "h2_sd": h2s,
            "mwidth_mean": wm, "mwidth_sd": ws,
            "h2_max_abs_corr": max_corr.get("h2", (0, ""))[0],
            "h2_max_corr_feat": max_corr.get("h2", (0, ""))[1],
            "mwidth_max_abs_corr": max_corr.get("mwidth", (0, ""))[0],
            "mwidth_max_corr_feat": max_corr.get("mwidth", (0, ""))[1],
        })
        # models
        models = {
            "base_context": base_feats,
            "all8e": all_feats,
            "all8e_dfa": all_dfa,
        }
        preds = {}
        for split, idx in (("val", idx_val), ("legacy", idx_leg)):
            pcont = {}
            pbin = {}
            for mname, feats in models.items():
                pcont[mname] = fit_eval(cols, feats, y_log, idx_dev, idx)
                pbin[mname] = fit_eval(cols, feats, y_bin, idx_dev, idx)
            yt = [y_log[i] for i in idx]
            yr = [mfe60[i] for i in idx]
            yb = [y_bin[i] for i in idx]
            cl = [clusters[i] for i in idx]
            for mname in models:
                p = pcont[mname]
                mse = sum((yt[k] - p[k]) ** 2 for k in range(len(idx))) / len(idx)
                mae = sum(abs(yt[k] - p[k]) for k in range(len(idx))) / len(idx)
                my = sum(yt) / len(yt)
                var = sum((v - my) ** 2 for v in yt) / len(yt)
                r2 = 1 - mse / var if var > 0 else 0.0
                row = {
                    "market": market, "split": split, "model": mname,
                    "target_type": "continuous_log_mfe_60", "n": len(idx),
                    "mse": mse, "mae": mae, "r2": r2,
                    "spearman_ic": spearman(p, yr),
                }
                if split == "val" and mname in ("all8e", "all8e_dfa"):
                    lo, hi = cluster_spearman_boot(
                        p, yr, cl, reps=args.boot_reps,
                        seed=(200 if market == "FX" else 250) +
                             (0 if mname == "all8e" else 1))
                    row["ic_ci_lo"] = lo
                    row["ic_ci_hi"] = hi
                out_rows.append(row)
                mb = metrics_binary(yb, pbin[mname])
                out_rows.append({
                    "market": market, "split": split, "model": mname,
                    "target_type": "binary_topq75_mfe_60", "n": len(idx),
                    "auc": mb["auc"], "brier": mb["brier"],
                    "base_rate": mb["base_rate"],
                })
            for target, pA, pB, yv in (
                ("continuous", pcont["all8e_dfa"], pcont["all8e"], yt),
                ("binary", pbin["all8e_dfa"], pbin["all8e"], yb),
                ("cont_all_vs_base", pcont["all8e"], pcont["base_context"], yt),
                ("bin_all_vs_base", pbin["all8e"], pbin["base_context"], yb),
            ):
                sqa = [(yv[k] - pA[k]) ** 2 for k in range(len(idx))]
                sqb = [(yv[k] - pB[k]) ** 2 for k in range(len(idx))]
                dm = cluster_dm(sqa, sqb, cl)
                comp_rows.append({
                    "market": market, "split": split, "comparison": target,
                    "n": len(idx),
                    "mse_a": sum(sqa) / len(sqa),
                    "mse_b": sum(sqb) / len(sqb),
                    "improve": sum(sqb) / len(sqb) - sum(sqa) / len(sqa),
                    **dm,
                })
        # expanding WF 2022-2026 on valid subset
        for yr in range(2022, 2027):
            tr = [i for i in range(N)
                  if valid[i] and years[i] < yr and periods[i] != "legacy"]
            te = [i for i in range(N) if valid[i] and years[i] == yr]
            if len(tr) < 500 or len(te) < 100:
                continue
            yt = [y_log[i] for i in te]
            yr_raw = [mfe60[i] for i in te]
            yb = [y_bin[i] for i in te]
            pcs = {}; pbs = {}
            for mname, feats in models.items():
                pcs[mname] = fit_eval(cols, feats, y_log, tr, te)
                pbs[mname] = fit_eval(cols, feats, y_bin, tr, te)
                p = pcs[mname]
                mse = sum((yt[k] - p[k]) ** 2 for k in range(len(te))) / len(te)
                my = sum(yt) / len(yt)
                var = sum((v - my) ** 2 for v in yt) / len(yt)
                mb = metrics_binary(yb, pbs[mname])
                wf_rows.append({
                    "market": market, "year": yr, "model": mname,
                    "n": len(te),
                    "r2_log_mfe60": 1 - mse / var if var > 0 else 0.0,
                    "spearman_ic": spearman(p, yr_raw),
                    "auc_topq75": mb["auc"],
                    "brier_topq75": mb["brier"],
                })
            cl = [clusters[i] for i in te]
            for target, pA, pB, yv in (
                ("continuous", pcs["all8e_dfa"], pcs["all8e"], yt),
                ("binary", pbs["all8e_dfa"], pbs["all8e"], yb),
            ):
                sqa = [(yv[k] - pA[k]) ** 2 for k in range(len(te))]
                sqb = [(yv[k] - pB[k]) ** 2 for k in range(len(te))]
                dm = cluster_dm(sqa, sqb, cl)
                wf_rows.append({
                    "market": market, "year": yr,
                    "model": f"all8e_dfa_vs_all8e_{target}",
                    "n": len(te),
                    "improve": sum(sqb) / len(sqb) - sum(sqa) / len(sqa),
                    **dm,
                })
    # primary arm B2 val family: 2 markets x {cont, bin} B2 vs all8e, BH-FDR
    prim = [k for k, r in enumerate(comp_rows)
            if r["split"] == "val"
            and r["comparison"] in ("continuous", "binary")]
    qs = bh_fdr([comp_rows[k]["dm_p"] for k in prim])
    for k, q in zip(prim, qs):
        comp_rows[k]["q_primary_b2"] = q
    # write CSVs
    def write_rows(path, rows):
        keys = []
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with open(path, "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=keys, restval="")
            w.writeheader(); w.writerows(rows)

    write_rows(d / "os1_fractal_models.csv", out_rows)
    write_rows(d / "os1_fractal_comparisons.csv", comp_rows)
    write_rows(d / "os1_fractal_wf.csv", wf_rows)
    write_rows(d / "os1_fractal_summary.csv", summaries)

    def fn(v, nd=4):
        if isinstance(v, float):
            return f"{v:.{nd}f}" if math.isfinite(v) else ""
        return str(v)

    rep = [
        "# OS-1 secondary arm B2 — local causal Hurst / multifractal width",
        "",
        f"- MR-3B MF-DFA estimator (scales 8..256, q=-4,2,4), trailing window {WINDOW} completed 15m intervals, stride {STRIDE}; mapped to latest grid value at/before event decision close.",
        "- Models fit dev 2020-2023 on the valid-DFA subset: base_context, all8e, all8e_dfa (+h2 +mwidth); val 2024-2025, legacy 2026, expanding WF 2022-2026; day/pair-day cluster DM; primary B2 family 2 markets x 2 endpoints BH-FDR (exploratory).",
        "",
        "## Feature summary (dev)",
        "",
        "| market | N valid | dev/val/legacy | h2 mean | h2 sd | width mean | width sd | max |corr h2| with | max |corr width| with |",
        "|---|---:|---|---:|---:|---:|---:|---|---|",
    ]
    for s in summaries:
        rep.append(
            f"| {s['market']} | {s['n_valid']} | {s['n_dev']}/{s['n_val']}/{s['n_legacy']} "
            f"| {fn(s['h2_mean'])} | {fn(s['h2_sd'])} | {fn(s['mwidth_mean'])} "
            f"| {fn(s['mwidth_sd'])} | {fn(s['h2_max_abs_corr'])} ({s['h2_max_corr_feat']}) "
            f"| {fn(s['mwidth_max_abs_corr'])} ({s['mwidth_max_corr_feat']}) |")
    rep.extend([
        "",
        "## B2 comparison — all8e_dfa vs all8e (positive improve = DFA arm better)",
        "",
        "| market | split | comparison | n | A | B | improve | DM t | p | q(B2 val) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in comp_rows:
        if r["comparison"] in ("continuous", "binary"):
            rep.append(
                f"| {r['market']} | {r['split']} | {r['comparison']} | {r['n']} "
                f"| {fn(r['mse_a'])} | {fn(r['mse_b'])} | {fn(r['improve'])} "
                f"| {fn(r['dm_t'],2)} | {fn(r['dm_p'])} | {fn(r.get('q_primary_b2'))} |")
    rep.extend([
        "",
        "## all8e vs base_context on the same valid-DFA subset (sanity)",
        "",
        "| market | split | comparison | n | improve | DM t | p |",
        "|---|---|---|---:|---:|---:|---:|",
    ])
    for r in comp_rows:
        if r["comparison"] in ("cont_all_vs_base", "bin_all_vs_base"):
            rep.append(
                f"| {r['market']} | {r['split']} | {r['comparison']} | {r['n']} "
                f"| {fn(r['improve'])} | {fn(r['dm_t'],2)} | {fn(r['dm_p'])} |")
    rep.extend([
        "",
        "## Model metrics by split",
        "",
        "| market | split | model | target | n | R2/AUC | Brier | IC |",
        "|---|---|---|---|---:|---:|---:|---:|",
    ])
    for r in out_rows:
        if r["split"] not in ("val", "legacy"):
            continue
        if r["target_type"] == "continuous_log_mfe_60":
            rep.append(
                f"| {r['market']} | {r['split']} | {r['model']} | cont | {r['n']} "
                f"| {fn(r['r2'])} | | {fn(r['spearman_ic'])} |")
        else:
            rep.append(
                f"| {r['market']} | {r['split']} | {r['model']} | bin | {r['n']} "
                f"| {fn(r['auc'])} | {fn(r['brier'])} | |")
    rep.extend([
        "",
        "## Expanding WF 2022-2026",
        "",
        "| market | year | comparison | n | improve | DM t | p |",
        "|---|---|---|---:|---:|---:|---:|",
    ])
    for r in wf_rows:
        if r["model"].startswith("all8e_dfa_vs_all8e"):
            rep.append(
                f"| {r['market']} | {r['year']} | {r['model']} | {r['n']} "
                f"| {fn(r['improve'],5)} | {fn(r['dm_t'],2)} | {fn(r['dm_p'])} |")
    rep.extend(["", "Full CSVs: `os1_fractal_models.csv`, `os1_fractal_comparisons.csv`, "
                "`os1_fractal_wf.csv`, `os1_fractal_summary.csv`.", ""])
    (d / "os1_fractal_report.md").write_text("\n".join(rep) + "\n",
                                             encoding="utf-8")
    print(f"Wrote OS-1 fractal arm report elapsed={time.time()-t0:.1f}s",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
