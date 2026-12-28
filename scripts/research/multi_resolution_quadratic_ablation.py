#!/usr/bin/env python3
"""MR-5 follow-up — quadratic-term ablation + combination with wavelet/HMM.

Questions:
  1. Which squares / pairwise products of HAR log-vol features drive the robust
     quadratic OOS volatility gain?
  2. Does the gain survive per-symbol / inner-dev selection / walk-forward?
  3. Does adding causal wavelet energies (MR-3) and/or HMM regime posteriors
     (MR-4) improve further, or are they redundant with quadratic HAR?

Protocol:
  - FX7 complete 15m panel sampled stride=8 (~2h), after causal 10-level db4
    MODWT warmup (same wavelet energies as MR-3A). Rows include HAR vol/return
    features, 10 wavelet energies lw1..lw10, and two HMM posteriors
    (multi_vol K2 + single_1d K2 fit on dev rows of this panel, causal filter).
  - Baselines/targets: HAR linear vs HAR+quadratic (4 linear + 4 squares +
    6 products = 14 terms); targets next-1h RV (primary), next-15m RV,
    next-1d RV. Dev 2020-2023; val 2024-2025; holdout 2026.
  - Term ablation: HAR+each single quadratic term (10) and leave-one-out from
    full quadratic on dev; OOS val/holdout with day-clustered DM vs HAR.
  - Inner-dev selection: forward selection up to 4 terms using inner train
    2020-2022 and inner val 2023; frozen parsimonious model evaluated val+holdout.
  - Combination models: HAR; +quad; +wave; +HMM; +quad+wave; +quad+HMM;
    +quad+wave+HMM; plus parsimonious quad variants. Nested additions tested
    with paired day-clustered DM.
  - Per-symbol stability for key models on primary target (dev-fit val/holdout).
  - Expanding WF 2022-2026 for non-HMM combination models (wavelet features are
    causal fixed transforms; coefficients refit yearly).
  - No PnL/cost claim.

Usage:
  python3 scripts/research/multi_resolution_quadratic_ablation.py
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR
import multi_resolution_hmm as HMM
import multi_resolution_wavelet as WV

EPS = WV.EPS
VOL_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d"]
RET_FEATS = ["ret1", "ret15", "ret1h", "ret1d"]

# Quadratic terms over (lrv1=A, lrv15=B, lrv1h=C, lrv1d=D)
QUAD_TERMS = [
    ("sq_lrv1", lambda r: r["lrv1"] * r["lrv1"]),
    ("sq_lrv15", lambda r: r["lrv15"] * r["lrv15"]),
    ("sq_lrv1h", lambda r: r["lrv1h"] * r["lrv1h"]),
    ("sq_lrv1d", lambda r: r["lrv1d"] * r["lrv1d"]),
    ("lrv1*lrv15", lambda r: r["lrv1"] * r["lrv15"]),
    ("lrv1*lrv1h", lambda r: r["lrv1"] * r["lrv1h"]),
    ("lrv1*lrv1d", lambda r: r["lrv1"] * r["lrv1d"]),
    ("lrv15*lrv1h", lambda r: r["lrv15"] * r["lrv1h"]),
    ("lrv15*lrv1d", lambda r: r["lrv15"] * r["lrv1d"]),
    ("lrv1h*lrv1d", lambda r: r["lrv1h"] * r["lrv1d"]),
]
QUAD_NAMES = [n for n, _ in QUAD_TERMS]


# ---------------------------------------------------------------------------
# Data build: combined panel with wavelet + HMM features
# ---------------------------------------------------------------------------

def load_panel(path):
    by_sym = defaultdict(list)
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            by_sym[row["symbol"]].append((
                int(row["day"]), int(row["minute"]),
                float(row["ret1"]), float(row["rv1"]),
                float(row["ret15"]), float(row["rv15"]),
            ))
    return by_sym


def build_combined_rows(by_sym, stride=8, J=10, window=96):
    rows_by_sym = {}
    for sym in sorted(by_sym):
        raw = by_sym[sym]
        days = [r[0] for r in raw]
        mins = [r[1] for r in raw]
        ret1 = [r[2] for r in raw]
        rv1 = [r[3] for r in raw]
        ret15 = [r[4] for r in raw]
        rv15 = [r[5] for r in raw]
        n = len(raw)
        wpref, max_lag = WV.causal_modwt_prefix_sq(ret15, J)
        warmup = min(max_lag + window + max(0, window - 1), n - 10)
        prv2 = [0.0] * (n + 1)
        pret = [0.0] * (n + 1)
        a2 = 0.0
        at = 0.0
        for i in range(n):
            v = rv15[i]
            a2 += v * v
            at += ret15[i]
            prv2[i + 1] = a2
            pret[i + 1] = at
        rows = []
        for t in range(warmup, n - 96, stride):
            rv1h = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 4]))
            rv1d = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - window]))
            ret1h = pret[t + 1] - pret[t + 1 - 4]
            ret1d = pret[t + 1] - pret[t + 1 - window]
            tgt_rv15 = rv15[t + 1]
            tgt_rv1h = math.sqrt(max(0.0, prv2[t + 5] - prv2[t + 1]))
            tgt_rv1d = math.sqrt(max(0.0, prv2[t + 97] - prv2[t + 1]))
            tgt_ret15 = ret15[t + 1]
            day = days[t]
            row = {
                "symbol": sym, "day": day, "minute": mins[t],
                "split": "dev" if day < 20240101 else ("val" if day < 20260101 else "holdout"),
                "lrv1": math.log(rv1[t] + EPS),
                "lrv15": math.log(rv15[t] + EPS),
                "lrv1h": math.log(rv1h + EPS),
                "lrv1d": math.log(rv1d + EPS),
                "ret1": ret1[t], "ret15": ret15[t],
                "ret1h": ret1h, "ret1d": ret1d,
                "y_lrv15": math.log(tgt_rv15 + EPS),
                "y_lrv1h": math.log(tgt_rv1h + EPS),
                "y_lrv1d": math.log(tgt_rv1d + EPS),
                "y_ret15": tgt_ret15,
            }
            for j in range(J):
                P = wpref[j]
                e = (P[t + 1] - P[t + 1 - window]) / window
                row[f"lw{j+1}"] = math.log(e + EPS)
            rows.append(row)
        rows_by_sym[sym] = rows
        print(f"[build {sym}] rows={len(rows)} n={n} warmup={warmup}", flush=True)
    return rows_by_sym


def attach_hmm_features(rows_by_sym):
    """Fit multi_vol K=2 and single_1d K=2 HMMs on dev, causal filter all rows."""
    # z-score vol features per symbol on dev
    for sym, rows in rows_by_sym.items():
        dev = [r for r in rows if r["split"] == "dev"]
        stats = {}
        for f in VOL_FEATS:
            vals = [r[f] for r in dev]
            mu = sum(vals) / len(vals)
            sd = (sum((v - mu) ** 2 for v in vals) / len(vals)) ** 0.5
            if sd <= 1e-12:
                sd = 1.0
            stats[f] = (mu, sd)
        for r in rows:
            for f in VOL_FEATS:
                mu, sd = stats[f]
                r["z_" + f] = (r[f] - mu) / sd
    specs = {
        "multi_vol": (["lrv1", "lrv15", "lrv1h", "lrv1d"], 2),
        "single_1d": (["lrv1d"], 2),
    }
    for name, (fields, K) in specs.items():
        t1 = time.time()
        dev_seqs = []
        for sym in sorted(rows_by_sym):
            seq = [tuple(r["z_" + f] for f in fields)
                   for r in rows_by_sym[sym] if r["split"] == "dev"]
            dev_seqs.append(seq)
        params = HMM.hmm_em_fit(dev_seqs, K, len(fields), max_iter=20, tol=1e-5,
                                verbose=False)
        for sym in sorted(rows_by_sym):
            rows = rows_by_sym[sym]
            seq = [tuple(r["z_" + f] for f in fields) for r in rows]
            posts = HMM.hmm_filter(seq, params)
            for i, r in enumerate(rows):
                r[f"p_{name}"] = posts[i][K - 1]
        print(f"[HMM {name}] fit+filter {time.time()-t1:.1f}s "
              f"diagA={[round(params['A'][k][k],4) for k in range(K)]}", flush=True)
    return rows_by_sym


# ---------------------------------------------------------------------------
# OLS helpers
# ---------------------------------------------------------------------------

def feats_har(r):
    return (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"])


def make_feats(term_names=(), wave=False, hmm=False, base=feats_har):
    term_fns = [fn for n, fn in QUAD_TERMS if n in term_names]

    def fn(r):
        out = list(base(r))
        out.extend(f(r) for f in term_fns)
        if wave:
            out.extend(r[f"lw{j}"] for j in range(1, 11))
        if hmm:
            out.append(r["p_multi_vol"])
            out.append(r["p_single_1d"])
        return tuple(out)
    return fn


def fit_predict(train_rows, test_rows, target, fn):
    ytr = [r[target] for r in train_rows]
    Xtr = [fn(r) for r in train_rows]
    means, sds, coef = HAR.fit_ols(Xtr, ytr)
    const_mean = sum(ytr) / len(ytr)
    pred = [HAR.predict_ols(fn(r), means, sds, coef) for r in test_rows]
    return pred, const_mean


def metrics(rows, target, pred, const_mean):
    y = [r[target] for r in rows]
    sq = [(y[i] - pred[i]) ** 2 for i in range(len(rows))]
    mse = sum(sq) / len(sq)
    mae = sum(abs(y[i] - pred[i]) for i in range(len(rows))) / len(rows)
    mse_const = sum((v - const_mean) ** 2 for v in y) / len(y)
    r2 = 1.0 - mse / mse_const if mse_const > 0 else 0.0
    day_sq = defaultdict(list)
    for i, r in enumerate(rows):
        day_sq[r["day"]].append(sq[i])
    return {"n": len(rows), "mae": mae, "mse": mse, "r2": r2,
            "day_sq": day_sq}


def day_dm(a, b):
    """DM for model a vs b: positive t means a better (lower day-level MSE)."""
    common = [d for d in a if d in b]
    if len(common) < 5:
        return None
    diffs = []
    for d in common:
        ma = sum(a[d]) / len(a[d])
        mb = sum(b[d]) / len(b[d])
        diffs.append(mb - ma)
    md = sum(diffs) / len(diffs)
    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
    t = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
    return {"dm_t": t, "dm_p": math.erfc(abs(t) / math.sqrt(2.0)),
            "dm_days": len(common), "mean_improve_day_mse": md}


def fit_eval_models(rows, target, models, splits=("val", "holdout")):
    """Fit each model on dev; evaluate on splits. Return nested dict metrics."""
    dev = [r for r in rows if r["split"] == "dev"]
    out = {}
    for split in splits:
        ev = [r for r in rows if r["split"] == split]
        out[split] = {}
        for mname, fn in models.items():
            pred, cm = fit_predict(dev, ev, target, fn)
            out[split][mname] = metrics(ev, target, pred, cm)
    return out


def cmp_row(target, split, a_name, b_name, eval_out):
    ma = eval_out[split][a_name]
    mb = eval_out[split][b_name]
    dm = day_dm(ma["day_sq"], mb["day_sq"])
    return {
        "target": target, "split": split,
        "model_a": a_name, "model_b": b_name,
        "r2_a": ma["r2"], "r2_b": mb["r2"],
        "mse_a": ma["mse"], "mse_b": mb["mse"],
        "mse_improve": mb["mse"] - ma["mse"],
        "dm_t": dm["dm_t"] if dm else 0.0,
        "dm_p": dm["dm_p"] if dm else 1.0,
        "dm_days": dm["dm_days"] if dm else 0,
    }


def inner_forward_select(all_rows, target, max_terms=4):
    """Forward selection on inner train 2020-2022, inner val 2023."""
    inner_train = [r for r in all_rows if (r["day"] // 10000) < 2023]
    inner_val = [r for r in all_rows if (r["day"] // 10000) == 2023]
    ytr = [r[target] for r in inner_train]
    yva = [r[target] for r in inner_val]
    cmean = sum(ytr) / len(ytr)

    def score(terms):
        fn = make_feats(term_names=terms)
        Xtr = [fn(r) for r in inner_train]
        means, sds, coef = HAR.fit_ols(Xtr, ytr)
        sq = [(yva[i] - HAR.predict_ols(fn(inner_val[i]), means, sds, coef)) ** 2
              for i in range(len(yva))]
        return sum(sq) / len(sq)

    selected = []
    cur_mse = score(selected)
    history = [{"step": 0, "term": "HAR", "inner_val_mse": cur_mse}]
    for step in range(max_terms):
        best_term = None
        best_mse = cur_mse
        for tname, _ in QUAD_TERMS:
            if tname in selected:
                continue
            mse = score(selected + [tname])
            if mse < best_mse - 1e-12:
                best_mse = mse
                best_term = tname
        if best_term is None:
            break
        selected.append(best_term)
        cur_mse = best_mse
        history.append({"step": step + 1, "term": best_term,
                        "inner_val_mse": cur_mse})
    return selected, history


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr5/ablation")
    ap.add_argument("--stride", type=int, default=8)
    ap.add_argument("--skip-wf", action="store_true")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    by_sym = load_panel(args.panel)
    rows_by_sym = build_combined_rows(by_sym, args.stride)
    rows_by_sym = attach_hmm_features(rows_by_sym)
    all_rows = [r for s in sorted(rows_by_sym) for r in rows_by_sym[s]]
    split_counts = defaultdict(int)
    for r in all_rows:
        split_counts[r["split"]] += 1
    print(f"combined rows={len(all_rows)} splits={dict(split_counts)} "
          f"prep={time.time()-t0:.1f}s", flush=True)
    dev_rows = [r for r in all_rows if r["split"] == "dev"]
    val_rows = [r for r in all_rows if r["split"] == "val"]
    hold_rows = [r for r in all_rows if r["split"] == "holdout"]

    # ------------------------------------------------------------------
    # 1) Quadratic term ablation (single term + leave-one-out)
    # ------------------------------------------------------------------
    ablation_rows = []
    for target in ("y_lrv1h", "y_lrv15"):
        models = {"HAR": make_feats()}
        for tname, _ in QUAD_TERMS:
            models["HAR+" + tname] = make_feats(term_names=(tname,))
        models["HAR+quad"] = make_feats(term_names=tuple(QUAD_NAMES))
        ev = fit_eval_models(all_rows, target, models)
        for split in ("val", "holdout"):
            for tname in QUAD_NAMES:
                cr = cmp_row(target, split, "HAR+" + tname, "HAR", ev)
                ablation_rows.append({**cr, "kind": "single_term"})
            cr = cmp_row(target, split, "HAR+quad", "HAR", ev)
            ablation_rows.append({**cr, "kind": "full_quad"})
        print(f"[ablation single {target}] done {time.time()-t0:.1f}s", flush=True)
    CM.write_csv(out_dir / "quad_ablation_single.csv", ablation_rows)

    loo_rows = []
    for target in ("y_lrv1h", "y_lrv15"):
        models = {"HAR+quad": make_feats(term_names=tuple(QUAD_NAMES))}
        for tname in QUAD_NAMES:
            keep = tuple(n for n in QUAD_NAMES if n != tname)
            models["HAR+quad_minus_" + tname] = make_feats(term_names=keep)
        ev = fit_eval_models(all_rows, target, models)
        for split in ("val", "holdout"):
            for tname in QUAD_NAMES:
                cr = cmp_row(target, split,
                             "HAR+quad", "HAR+quad_minus_" + tname, ev)
                loo_rows.append({**cr, "removed_term": tname})
        print(f"[ablation LOO {target}] done {time.time()-t0:.1f}s", flush=True)
    CM.write_csv(out_dir / "quad_ablation_loo.csv", loo_rows)

    # Inner-dev forward selection per target
    selected_terms = {}
    sel_hist_rows = []
    for target in ("y_lrv1h", "y_lrv15", "y_lrv1d"):
        terms, hist = inner_forward_select(all_rows, target, max_terms=4)
        selected_terms[target] = terms
        for h in hist:
            sel_hist_rows.append({"target": target, **h})
        print(f"[forward-select {target}] {terms} hist={hist}", flush=True)
    CM.write_csv(out_dir / "quad_forward_selection.csv", sel_hist_rows)

    # ------------------------------------------------------------------
    # 2) Combination models (wavelet + HMM)
    # ------------------------------------------------------------------
    combo_rows = []
    compare_rows = []
    for target in ("y_lrv1h", "y_lrv15", "y_lrv1d"):
        pars = selected_terms[target]
        models = {
            "HAR": make_feats(),
            "HAR+quad": make_feats(term_names=tuple(QUAD_NAMES)),
            "HAR+wave": make_feats(wave=True),
            "HAR+HMM": make_feats(hmm=True),
            "HAR+quad+wave": make_feats(term_names=tuple(QUAD_NAMES), wave=True),
            "HAR+quad+HMM": make_feats(term_names=tuple(QUAD_NAMES), hmm=True),
            "HAR+quad+wave+HMM": make_feats(term_names=tuple(QUAD_NAMES), wave=True, hmm=True),
            "HAR+pars_quad": make_feats(term_names=tuple(pars)),
            "HAR+pars+wave": make_feats(term_names=tuple(pars), wave=True),
            "HAR+pars+HMM": make_feats(term_names=tuple(pars), hmm=True),
            "HAR+pars+wave+HMM": make_feats(term_names=tuple(pars), wave=True, hmm=True),
        }
        ev = fit_eval_models(all_rows, target, models)
        for split in ("val", "holdout"):
            for mname in models:
                m = ev[split][mname]
                cr = cmp_row(target, split, mname, "HAR", ev)
                combo_rows.append({
                    "target": target, "split": split, "model": mname,
                    "n": m["n"], "mae": m["mae"], "mse": m["mse"], "r2": m["r2"],
                    "mse_improve_vs_HAR": cr["mse_improve"],
                    "dm_t_vs_HAR": cr["dm_t"], "dm_p_vs_HAR": cr["dm_p"],
                    "pars_terms": "|".join(pars),
                })
            pairs = [
                ("HAR+quad", "HAR"),
                ("HAR+wave", "HAR"),
                ("HAR+HMM", "HAR"),
                ("HAR+quad+wave", "HAR+quad"),
                ("HAR+quad+wave", "HAR+wave"),
                ("HAR+quad+HMM", "HAR+quad"),
                ("HAR+quad+wave+HMM", "HAR+quad+wave"),
                ("HAR+quad+wave+HMM", "HAR+quad"),
                ("HAR+quad+wave+HMM", "HAR"),
                ("HAR+pars_quad", "HAR"),
                ("HAR+pars+wave", "HAR+pars_quad"),
                ("HAR+pars+HMM", "HAR+pars_quad"),
                ("HAR+pars+wave+HMM", "HAR+pars+wave"),
                ("HAR+pars+wave+HMM", "HAR+pars_quad"),
                ("HAR+pars+wave+HMM", "HAR+quad"),
            ]
            for a, b in pairs:
                compare_rows.append(cmp_row(target, split, a, b, ev))
        print(f"[combo {target}] done {time.time()-t0:.1f}s", flush=True)
    CM.write_csv(out_dir / "combo_models.csv", combo_rows)
    CM.write_csv(out_dir / "combo_comparisons.csv", compare_rows)

    # ------------------------------------------------------------------
    # 3) Per-symbol stability for primary target y_lrv1h
    # ------------------------------------------------------------------
    bysym_rows = []
    key_models = {
        "HAR": make_feats(),
        "HAR+quad": make_feats(term_names=tuple(QUAD_NAMES)),
        "HAR+wave": make_feats(wave=True),
        "HAR+quad+wave": make_feats(term_names=tuple(QUAD_NAMES), wave=True),
        "HAR+quad+wave+HMM": make_feats(term_names=tuple(QUAD_NAMES), wave=True, hmm=True),
    }
    for sym in sorted(rows_by_sym):
        rs = rows_by_sym[sym]
        d = [r for r in rs if r["split"] == "dev"]
        for split in ("val", "holdout"):
            te = [r for r in rs if r["split"] == split]
            if not te:
                continue
            r2s = {}
            for mn, fn in key_models.items():
                pred, cm = fit_predict(d, te, "y_lrv1h", fn)
                r2s[mn] = metrics(te, "y_lrv1h", pred, cm)["r2"]
            bysym_rows.append({
                "symbol": sym, "split": split,
                "har_r2": r2s["HAR"], "quad_r2": r2s["HAR+quad"],
                "wave_r2": r2s["HAR+wave"],
                "quad_wave_r2": r2s["HAR+quad+wave"],
                "quad_wave_hmm_r2": r2s["HAR+quad+wave+HMM"],
                "delta_quad": r2s["HAR+quad"] - r2s["HAR"],
                "delta_quad_wave": r2s["HAR+quad+wave"] - r2s["HAR"],
                "delta_quad_wave_hmm": r2s["HAR+quad+wave+HMM"] - r2s["HAR"],
                "delta_quad_wave_vs_quad": r2s["HAR+quad+wave"] - r2s["HAR+quad"],
                "delta_quad_wave_hmm_vs_quad": r2s["HAR+quad+wave+HMM"] - r2s["HAR+quad"],
            })
    CM.write_csv(out_dir / "combo_bysym.csv", bysym_rows)

    # ------------------------------------------------------------------
    # 4) Expanding walk-forward 2022-2026 for non-HMM combination models
    # ------------------------------------------------------------------
    wf_rows = []
    wf_compare = []
    wf_day_sq = defaultdict(lambda: defaultdict(list))
    if not args.skip_wf:
        wf_models = {
            "HAR": make_feats(),
            "HAR+quad": make_feats(term_names=tuple(QUAD_NAMES)),
            "HAR+wave": make_feats(wave=True),
            "HAR+quad+wave": make_feats(term_names=tuple(QUAD_NAMES), wave=True),
        }
        for target in ("y_lrv1h", "y_lrv15"):
            for y in range(2022, 2027):
                train = [r for r in all_rows if (r["day"] // 10000) < y]
                test = [r for r in all_rows if (r["day"] // 10000) == y]
                if not test:
                    continue
                for mn, fn in wf_models.items():
                    pred, cm = fit_predict(train, test, target, fn)
                    m = metrics(test, target, pred, cm)
                    wf_rows.append({
                        "target": target, "year": y, "model": mn,
                        "n": len(test), "mae": m["mae"], "mse": m["mse"],
                        "r2": m["r2"],
                    })
                    for d, vals in m["day_sq"].items():
                        wf_day_sq[(target, mn)][d].extend(vals)
                print(f"[WF {target} {y}] done {time.time()-t0:.1f}s", flush=True)
        for target in ("y_lrv1h", "y_lrv15"):
            for split in ("val", "holdout"):
                pass
            pairs = [
                ("HAR+quad", "HAR"),
                ("HAR+wave", "HAR"),
                ("HAR+quad+wave", "HAR+quad"),
                ("HAR+quad+wave", "HAR+wave"),
                ("HAR+quad+wave", "HAR"),
            ]
            for a, b in pairs:
                dm = day_dm(wf_day_sq[(target, a)], wf_day_sq[(target, b)])
                if dm:
                    wf_compare.append({"target": target, **dm,
                                       "model_a": a, "model_b": b})
        CM.write_csv(out_dir / "combo_walkforward_yearly.csv", wf_rows)
        CM.write_csv(out_dir / "combo_walkforward_compare.csv", wf_compare)

    # ------------------------------------------------------------------
    # Report
    # ------------------------------------------------------------------
    rep = [
        "# MR-5 follow-up — quadratic-term ablation & wavelet/HMM combination",
        "",
        f"- Data: FX7 15m panel stride={args.stride} after causal J10 db4 MODWT warmup; rows={len(all_rows)} splits={dict(split_counts)}.",
        "- Features: HAR 4 log-vol; 10 quadratic terms (4 squares + 6 products); 10 causal wavelet energies lw1..lw10; 2 HMM posteriors (multi_vol K2, single_1d K2 fit on dev, causal filter).",
        "- Dev 2020-2023 fit; val 2024-2025; holdout 2026. DM positive = model A better (paired day MSE).",
        "",
        "## Forward-selected parsimonious quadratic terms (inner dev 2020-22 -> 2023)",
        "",
        "| target | selected terms (in order) | steps |",
        "|---|---|---:|",
    ]
    for t in ("y_lrv1h", "y_lrv15", "y_lrv1d"):
        rep.append(f"| {t} | {', '.join(selected_terms[t]) if selected_terms[t] else '(none)'} "
                   f"| {len(selected_terms[t])} |")
    rep.extend([
        "",
        "## Quadratic single-term ablation (dev-fit OOS, DM vs HAR)",
        "",
        "| target | split | term | HAR R2 | model R2 | ΔMSE vs HAR | DM t | p |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in ablation_rows:
        if r["kind"] != "single_term":
            continue
        rep.append(
            f"| {r['target']} | {r['split']} | {r['model_a'].replace('HAR+','')} "
            f"| {r['r2_b']:.5f} | {r['r2_a']:.5f} | {r['mse_improve']:.6f} "
            f"| {r['dm_t']:.2f} | {r['dm_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Leave-one-out from full quadratic (DM: full quad vs full-minus-term; positive = term helps)",
        "",
        "| target | split | removed term | full R2 | minus-term R2 | ΔMSE | DM t | p |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in loo_rows:
        rep.append(
            f"| {r['target']} | {r['split']} | {r['removed_term']} "
            f"| {r['r2_a']:.5f} | {r['r2_b']:.5f} | {r['mse_improve']:.6f} "
            f"| {r['dm_t']:.2f} | {r['dm_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Combined models OOS",
        "",
        "| target | split | model | n | MAE | MSE | R2 | ΔMSE vs HAR | DM t vs HAR | p |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in combo_rows:
        rep.append(
            f"| {r['target']} | {r['split']} | {r['model']} | {r['n']} | {r['mae']:.4f} "
            f"| {r['mse']:.5f} | {r['r2']:.5f} | {r['mse_improve_vs_HAR']:.6f} "
            f"| {r['dm_t_vs_HAR']:.2f} | {r['dm_p_vs_HAR']:.4g} |"
        )
    rep.extend([
        "",
        "## Nested combination comparisons (A vs B; positive DM t = A better)",
        "",
        "| target | split | model A | model B | R2 A | R2 B | ΔMSE | DM t | p |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in compare_rows:
        rep.append(
            f"| {r['target']} | {r['split']} | {r['model_a']} | {r['model_b']} "
            f"| {r['r2_a']:.5f} | {r['r2_b']:.5f} | {r['mse_improve']:.6f} "
            f"| {r['dm_t']:.2f} | {r['dm_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Per-symbol stability (target y_lrv1h, dev-fit val/holdout)",
        "",
        "| split | metric | symbols >0 | min | median | max |",
        "|---|---|---:|---:|---:|---:|",
    ])
    for split in ("val", "holdout"):
        for col in ("delta_quad", "delta_quad_wave", "delta_quad_wave_hmm",
                    "delta_quad_wave_vs_quad", "delta_quad_wave_hmm_vs_quad"):
            vals = sorted(r[col] for r in bysym_rows if r["split"] == split)
            if not vals:
                continue
            pos = sum(1 for v in vals if v > 0)
            rep.append(
                f"| {split} | {col} | {pos}/{len(vals)} | {vals[0]:.5f} "
                f"| {vals[len(vals)//2]:.5f} | {vals[-1]:.5f} |"
            )
    if wf_compare:
        rep.extend([
            "",
            "## Expanding walk-forward 2022-2026 pooled (positive DM t = model A better)",
            "",
            "| target | model A | model B | DM t | p | days |",
            "|---|---|---|---:|---:|---:|",
        ])
        for r in wf_compare:
            rep.append(
                f"| {r['target']} | {r['model_a']} | {r['model_b']} "
                f"| {r['dm_t']:.2f} | {r['dm_p']:.4g} | {r['dm_days']} |"
            )
    rep.append("")
    (out_dir / "ablation_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'ablation_report.md'} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
