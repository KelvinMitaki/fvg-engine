#!/usr/bin/env python3
"""Multi-Resolution Research MR-5 — constrained symbolic/evolutionary search.

Question: can an evolutionary expression-tree search discover an interpretable
nonlinear cross-scale correction that adds OOS forecast information beyond HAR?

Protocol:
  - Data: FX7 complete 15m trading-time panel sampled every 8 intervals (~2h):
    features lrv1,lrv15,lrv1h,lrv1d,ret1,ret15,ret1h,ret1d, z-scored per symbol
    on the relevant training window only.
  - Targets: primary y_lrv1h (log next-1h RV); secondary y_lrv15 (log next-15m
    RV); negative control y_ret15 (next-15m return).
  - Search: genetic programming of expression trees over 8 standardized
    features with ops +,-,*,protected /,square,abs; depth<=4, <=10 nodes.
    Fitness = validation MSE improvement of OLS(HAR + alpha+beta*expr) over
    HAR on a capped temporal-fold subsample; residual-regression shortcut is
    exact by Frisch-Waugh-Lovell.
  - Nested walk-forward: for outer year y=2022..2026, formula search uses
    inner-train years < y-1 and inner-val year y-1; formula frozen; OLS
    baseline+formula refit on all years < y; tested on year y.
  - Primary dev search: outer fold y=2024 (inner train 2020-2022, inner val
    2023) frozen formula evaluated on val 2024-2025 and untouched holdout 2026.
  - Multiple-testing/trial control: every unique expression evaluated is
    counted; trial-adjusted Bonferroni p reported; search-level null runs with
    permuted residuals (same search budget/features) to calibrate best-of-N
    selection; a HAR+quadratic (squares + pairwise products) baseline and a
    return-target negative control are reported.
  - No PnL/cost claim; forecast/statistical information only.

Usage:
  python3 scripts/research/multi_resolution_symbolic.py
"""
from __future__ import annotations

import argparse
import math
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR
import multi_resolution_hmm as H

FEAT_NAMES = ["lrv1", "lrv15", "lrv1h", "lrv1d", "ret1", "ret15", "ret1h", "ret1d"]
D = len(FEAT_NAMES)
VOL_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d"]
RET_FEATS = ["ret1", "ret15", "ret1h", "ret1d"]
OPS_BIN = ["add", "sub", "mul", "div"]


# ---------------------------------------------------------------------------
# Expression tree utilities
# ---------------------------------------------------------------------------

def tree_nodes(t):
    op = t[0]
    if op == "x":
        return 1
    if op in ("sq", "abs"):
        return 1 + tree_nodes(t[1])
    return 1 + tree_nodes(t[1]) + tree_nodes(t[2])


def tree_depth(t):
    op = t[0]
    if op == "x":
        return 0
    if op in ("sq", "abs"):
        return 1 + tree_depth(t[1])
    return 1 + max(tree_depth(t[1]), tree_depth(t[2]))


def canon_tree(t):
    op = t[0]
    if op == "x":
        return t
    if op in ("sq", "abs"):
        return (op, canon_tree(t[1]))
    a = canon_tree(t[1])
    b = canon_tree(t[2])
    if op in ("add", "mul") and repr(a) > repr(b):
        a, b = b, a
    return (op, a, b)


def random_tree_raw(rng, depth, max_depth):
    if depth >= max_depth or (depth > 0 and rng.random() < 0.30):
        return ("x", rng.randrange(D))
    if rng.random() < 0.18:
        op = "sq" if rng.random() < 0.65 else "abs"
        return (op, random_tree_raw(rng, depth + 1, max_depth))
    op = rng.choice(OPS_BIN)
    return (op, random_tree_raw(rng, depth + 1, max_depth),
            random_tree_raw(rng, depth + 1, max_depth))


def random_tree(rng, max_depth=4, max_nodes=10):
    for _ in range(50):
        t = canon_tree(random_tree_raw(rng, 0, max_depth))
        if tree_nodes(t) <= max_nodes:
            return t
    return ("x", rng.randrange(D))


def pick_subtree(t, idx):
    op = t[0]
    if idx == 0:
        return t
    idx -= 1
    if op in ("sq", "abs"):
        return pick_subtree(t[1], idx)
    if op == "x":
        return t
    nleft = tree_nodes(t[1])
    if idx < nleft:
        return pick_subtree(t[1], idx)
    return pick_subtree(t[2], idx - nleft)


def replace_subtree(t, idx, new_sub):
    if idx == 0:
        return new_sub
    idx -= 1
    op = t[0]
    if op in ("sq", "abs"):
        return (op, replace_subtree(t[1], idx, new_sub))
    if op == "x":
        return t
    nleft = tree_nodes(t[1])
    if idx < nleft:
        return (op, replace_subtree(t[1], idx, new_sub), t[2])
    return (op, t[1], replace_subtree(t[2], idx - nleft, new_sub))


def tree_str(t):
    op = t[0]
    if op == "x":
        return FEAT_NAMES[t[1]]
    if op == "sq":
        return f"sq({tree_str(t[1])})"
    if op == "abs":
        return f"abs({tree_str(t[1])})"
    sym = {"add": "+", "sub": "-", "mul": "*", "div": "/"}[op]
    return f"({tree_str(t[1])} {sym} {tree_str(t[2])})"


# ---------------------------------------------------------------------------
# Fast list-vector evaluation
# ---------------------------------------------------------------------------

def _div(a, b):
    return [x / (y if abs(y) > 0.05 else (0.05 if y >= 0.0 else -0.05))
            for x, y in zip(a, b)]


def eval_tree(t, F):
    op = t[0]
    if op == "x":
        return F[t[1]]
    if op == "add":
        a = eval_tree(t[1], F); b = eval_tree(t[2], F)
        return [x + y for x, y in zip(a, b)]
    if op == "sub":
        a = eval_tree(t[1], F); b = eval_tree(t[2], F)
        return [x - y for x, y in zip(a, b)]
    if op == "mul":
        a = eval_tree(t[1], F); b = eval_tree(t[2], F)
        return [x * y for x, y in zip(a, b)]
    if op == "div":
        a = eval_tree(t[1], F); b = eval_tree(t[2], F)
        return _div(a, b)
    if op == "sq":
        a = eval_tree(t[1], F)
        return [x * x for x in a]
    if op == "abs":
        a = eval_tree(t[1], F)
        return [abs(x) for x in a]
    raise ValueError(op)


# ---------------------------------------------------------------------------
# Feature standardization / baseline helpers
# ---------------------------------------------------------------------------

def compute_z_stats(rows, feat_names=FEAT_NAMES):
    agg = defaultdict(lambda: [[0.0] * len(feat_names), [0.0] * len(feat_names),
                               [0] * len(feat_names)])
    for r in rows:
        sym = r["symbol"]
        a = agg[sym]
        for j, f in enumerate(feat_names):
            v = r[f]
            a[0][j] += v
            a[1][j] += v * v
            a[2][j] += 1
    stats = {}
    for sym, a in agg.items():
        n = a[2][0]
        mu = [a[0][j] / n for j in range(len(feat_names))]
        sd = []
        for j in range(len(feat_names)):
            v = a[1][j] / n - mu[j] * mu[j]
            sd.append(math.sqrt(v) if v > 1e-12 else 1.0)
        stats[sym] = list(zip(mu, sd))
    return stats


def z_feature_lists(rows, stats, feat_names=FEAT_NAMES, fields=FEAT_NAMES):
    lists = [[0.0] * len(rows) for _ in feat_names]
    for i, r in enumerate(rows):
        st = stats[r["symbol"]]
        for j, f in enumerate(feat_names):
            mu, sd = st[j]
            lists[j][i] = (r[fields[j]] - mu) / sd
    return lists


def base_tuple(r, feats):
    return tuple(r[f] for f in feats)


def baseline_fit(train_rows, target, base_feats):
    y = [r[target] for r in train_rows]
    X = [base_tuple(r, base_feats) for r in train_rows]
    params = HAR.fit_ols(X, y)
    mean_y = sum(y) / len(y)
    return params, mean_y


def baseline_predict(rows, base_feats, params):
    means, sds, coef = params
    out = []
    for r in rows:
        out.append(HAR.predict_ols(base_tuple(r, base_feats), means, sds, coef))
    return out


def fit_resid_corr(e, f):
    n = len(e)
    me = sum(e) / n
    mf = sum(f) / n
    var = sum((v - mf) * (v - mf) for v in f)
    if var < 1e-12:
        return 0.0, 0.0, var
    cov = sum((f[i] - mf) * (e[i] - me) for i in range(n))
    b = cov / var
    a = me - b * mf
    return a, b, var


def pred_with_corr(base_pred, f, a, b):
    return [base_pred[i] + a + b * f[i] for i in range(len(base_pred))]


def quad_features(row, base_feats):
    xs = [row[f] for f in base_feats]
    out = list(xs)
    out.extend([x * x for x in xs])
    for i in range(len(xs)):
        for j in range(i + 1, len(xs)):
            out.append(xs[i] * xs[j])
    return tuple(out)


def day_dm_sq(day_sq_a, day_sq_b):
    common = [d for d in day_sq_a if d in day_sq_b]
    if len(common) < 5:
        return None
    diffs = []
    for d in common:
        ma = sum(day_sq_a[d]) / len(day_sq_a[d])
        mb = sum(day_sq_b[d]) / len(day_sq_b[d])
        diffs.append(mb - ma)
    md = sum(diffs) / len(diffs)
    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
    t = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
    return {"dm_t": t, "dm_p": math.erfc(abs(t) / math.sqrt(2.0)),
            "dm_days": len(common), "mean_improve_day_mse": md}


def day_sq_from_sq(rows, sq):
    d = defaultdict(list)
    for i, r in enumerate(rows):
        d[r["day"]].append(sq[i])
    return d


def metrics_from_preds(rows, y, pred, const_mean):
    sq = [(y[i] - pred[i]) ** 2 for i in range(len(rows))]
    mse = sum(sq) / len(sq)
    mae = sum(abs(y[i] - pred[i]) for i in range(len(rows))) / len(rows)
    mse_const = sum((v - const_mean) ** 2 for v in y) / len(y)
    r2 = 1.0 - mse / mse_const if mse_const > 0 else 0.0
    return {"n": len(rows), "mae": mae, "mse": mse, "r2": r2,
            "day_sq": day_sq_from_sq(rows, sq)}


# ---------------------------------------------------------------------------
# Genetic programming search
# ---------------------------------------------------------------------------

def gp_search(Ftr, Fval, etr, eval_, seed=1, pop_size=72, gens=20,
              max_depth=4, max_nodes=10):
    rng = random.Random(seed)
    ntr = len(etr)
    nval = len(eval_)
    me = sum(etr) / ntr
    etc = [v - me for v in etr]
    base_mse_val = sum(v * v for v in eval_) / nval
    cache = {}

    def evaluate_gain(tree):
        key = canon_tree(tree)
        if key in cache:
            return key, cache[key]
        try:
            ftr = eval_tree(key, Ftr)
        except Exception:
            cache[key] = -1e18
            return key, -1e18
        # finite / variance check
        mf = sum(ftr) / ntr
        var = sum((v - mf) * (v - mf) for v in ftr)
        if var < 1e-9 or not math.isfinite(var):
            cache[key] = -1e18
            return key, -1e18
        cov = sum((ftr[i] - mf) * etc[i] for i in range(ntr))
        b = cov / var
        a = me - b * mf
        if not math.isfinite(b) or abs(b) > 1e5:
            cache[key] = -1e18
            return key, -1e18
        try:
            fval = eval_tree(key, Fval)
        except Exception:
            cache[key] = -1e18
            return key, -1e18
        se = 0.0
        for i in range(nval):
            v = fval[i]
            if not math.isfinite(v):
                cache[key] = -1e18
                return key, -1e18
            d = eval_[i] - (a + b * v)
            se += d * d
        gain = base_mse_val - se / nval
        if not math.isfinite(gain):
            gain = -1e18
        cache[key] = gain
        return key, gain

    # seeds: simple squares / products / ratios / abs features
    seeds = []
    for i in range(D):
        seeds.append(canon_tree(("sq", ("x", i))))
        seeds.append(canon_tree(("abs", ("x", i))))
    for i in range(4):
        for j in range(i + 1, 4):
            seeds.append(canon_tree(("mul", ("x", i), ("x", j))))
    for i in range(4):
        seeds.append(canon_tree(("div", ("x", i), ("x", (i + 1) % 4))))
    pop = seeds[:pop_size]
    while len(pop) < pop_size:
        pop.append(random_tree(rng, max_depth, max_nodes))
    scores = [evaluate_gain(t)[1] for t in pop]
    elite_n = max(4, pop_size // 10)
    for gen in range(gens):
        order = sorted(range(len(pop)), key=lambda i: scores[i], reverse=True)
        new_pop = [pop[i] for i in order[:elite_n]]
        new_scores = [scores[i] for i in order[:elite_n]]
        while len(new_pop) < pop_size:
            if rng.random() < 0.08:
                child = random_tree(rng, max_depth, max_nodes)
            else:
                # tournament selection
                def tourn():
                    best_i = None; best_s = -1e30
                    for _ in range(3):
                        idx = rng.randrange(len(pop))
                        if scores[idx] > best_s:
                            best_s = scores[idx]; best_i = idx
                    return pop[best_i]
                p1 = tourn()
                if rng.random() < 0.35:
                    p2 = tourn()
                    sub = pick_subtree(p2, rng.randrange(tree_nodes(p2)))
                    child = replace_subtree(p1, rng.randrange(tree_nodes(p1)), sub)
                    child = canon_tree(child)
                else:
                    nsub = random_tree(rng, 2, 5)
                    child = replace_subtree(p1, rng.randrange(tree_nodes(p1)), nsub)
                    child = canon_tree(child)
                if tree_nodes(child) > max_nodes or tree_depth(child) > max_depth:
                    child = p1
            key, gain = evaluate_gain(child)
            new_pop.append(key)
            new_scores.append(gain)
        pop = new_pop
        scores = new_scores
    top = sorted(cache.items(), key=lambda kv: kv[1], reverse=True)
    return {
        "best_tree": top[0][0],
        "best_gain_sub": top[0][1],
        "top": top[:20],
        "trials": len(cache),
    }


# ---------------------------------------------------------------------------
# Search context / evaluation
# ---------------------------------------------------------------------------

def prepare_search_context(rows_by_sym, inner_train_rows, inner_val_rows,
                           target, base_feats, max_train=10000, max_val=6000,
                           seed=7):
    # baseline on full inner_train
    base_params, const_mean = baseline_fit(inner_train_rows, target, base_feats)
    pred_tr = baseline_predict(inner_train_rows, base_feats, base_params)
    pred_va = baseline_predict(inner_val_rows, base_feats, base_params)
    ytr = [r[target] for r in inner_train_rows]
    yva = [r[target] for r in inner_val_rows]
    e_tr_full = [ytr[i] - pred_tr[i] for i in range(len(ytr))]
    e_va_full = [yva[i] - pred_va[i] for i in range(len(yva))]
    # subsample rows for evolution (deterministic random sample)
    rng = random.Random(seed)
    if len(inner_train_rows) > max_train:
        tr_idx = sorted(rng.sample(range(len(inner_train_rows)), max_train))
    else:
        tr_idx = list(range(len(inner_train_rows)))
    if len(inner_val_rows) > max_val:
        va_idx = sorted(rng.sample(range(len(inner_val_rows)), max_val))
    else:
        va_idx = list(range(len(inner_val_rows)))
    tr_sub = [inner_train_rows[i] for i in tr_idx]
    va_sub = [inner_val_rows[i] for i in va_idx]
    stats = compute_z_stats(inner_train_rows, FEAT_NAMES)
    Ftr_sub = z_feature_lists(tr_sub, stats, FEAT_NAMES)
    Fva_sub = z_feature_lists(va_sub, stats, FEAT_NAMES)
    Ftr_full = z_feature_lists(inner_train_rows, stats, FEAT_NAMES)
    Fva_full = z_feature_lists(inner_val_rows, stats, FEAT_NAMES)
    e_tr_sub = [e_tr_full[i] for i in tr_idx]
    e_va_sub = [e_va_full[i] for i in va_idx]
    return {
        "base_params": base_params, "const_mean": const_mean,
        "e_tr_full": e_tr_full, "e_va_full": e_va_full,
        "Ftr_sub": Ftr_sub, "Fva_sub": Fva_sub,
        "Ftr_full": Ftr_full, "Fva_full": Fva_full,
        "e_tr_sub": e_tr_sub, "e_va_sub": e_va_sub,
        "pred_tr": pred_tr, "pred_va": pred_va,
        "inner_train_rows": inner_train_rows,
        "inner_val_rows": inner_val_rows,
    }


def evaluate_tree_inner_full(tree, ctx):
    """Evaluate tree on full inner train/val (residual correction)."""
    Ftr = ctx["Ftr_full"]; Fva = ctx["Fva_full"]
    ftr = eval_tree(tree, Ftr)
    fva = eval_tree(tree, Fva)
    a, b, var = fit_resid_corr(ctx["e_tr_full"], ftr)
    if var < 1e-12 or not math.isfinite(a) or not math.isfinite(b):
        return None
    # residuals on val after correction
    e_va = ctx["e_va_full"]
    sq_base = [v * v for v in e_va]
    sq_model = [(e_va[i] - (a + b * fva[i])) ** 2 for i in range(len(e_va))]
    mse_base = sum(sq_base) / len(sq_base)
    mse_model = sum(sq_model) / len(sq_model)
    d_base = day_sq_from_sq(ctx["inner_val_rows"], sq_base)
    d_model = day_sq_from_sq(ctx["inner_val_rows"], sq_model)
    dm = day_dm_sq(d_model, d_base)  # positive = model better
    return {
        "a": a, "b": b,
        "mse_base": mse_base, "mse_model": mse_model,
        "gain": mse_base - mse_model,
        "dm_t": dm["dm_t"] if dm else 0.0,
        "dm_p": dm["dm_p"] if dm else 1.0,
        "dm_days": dm["dm_days"] if dm else 0,
    }


# ---------------------------------------------------------------------------
# Outer evaluation
# ---------------------------------------------------------------------------

def evaluate_outer(train_rows, test_sets, target, base_feats, tree, quad=False):
    """Fit baseline, quadratic and symbolic correction on train rows;
    test_sets: list of (label, rows)."""
    base_params, const_mean = baseline_fit(train_rows, target, base_feats)
    pred_tr = baseline_predict(train_rows, base_feats, base_params)
    ytr = [r[target] for r in train_rows]
    e_tr = [ytr[i] - pred_tr[i] for i in range(len(ytr))]
    stats = compute_z_stats(train_rows, FEAT_NAMES)
    Ftr = z_feature_lists(train_rows, stats, FEAT_NAMES)
    ftr = eval_tree(tree, Ftr)
    a, b, var = fit_resid_corr(e_tr, ftr)
    quad_params = None
    if quad:
        Xtr_q = [quad_features(r, base_feats) for r in train_rows]
        quad_params = HAR.fit_ols(Xtr_q, ytr)
    out = {}
    for label, rows in test_sets:
        y = [r[target] for r in rows]
        pred_base = baseline_predict(rows, base_feats, base_params)
        Fte = z_feature_lists(rows, stats, FEAT_NAMES)
        fte = eval_tree(tree, Fte)
        pred_sym = pred_with_corr(pred_base, fte, a, b)
        mb = metrics_from_preds(rows, y, pred_base, const_mean)
        ms = metrics_from_preds(rows, y, pred_sym, const_mean)
        res = {
            "label": label, "n": len(rows),
            "base_r2": mb["r2"], "base_mse": mb["mse"], "base_mae": mb["mae"],
            "sym_r2": ms["r2"], "sym_mse": ms["mse"], "sym_mae": ms["mae"],
            "mse_improve": mb["mse"] - ms["mse"],
        }
        dm = day_dm_sq(ms["day_sq"], mb["day_sq"])
        if dm:
            res.update({"dm_t": dm["dm_t"], "dm_p": dm["dm_p"],
                        "dm_days": dm["dm_days"]})
        if quad_params is not None:
            means, sds, coef = quad_params
            pred_q = [HAR.predict_ols(quad_features(r, base_feats), means, sds, coef)
                      for r in rows]
            mq = metrics_from_preds(rows, y, pred_q, const_mean)
            res.update({"quad_r2": mq["r2"], "quad_mse": mq["mse"],
                        "quad_mae": mq["mae"],
                        "quad_improve": mb["mse"] - mq["mse"]})
            dmq = day_dm_sq(ms["day_sq"], mq["day_sq"])
            if dmq:
                res.update({"dm_vs_quad_t": dmq["dm_t"],
                            "dm_vs_quad_p": dmq["dm_p"]})
        out[label] = res
    return out


def select_formula_and_evaluate(ctx, gp_res, target, feat_names=FEAT_NAMES):
    """Take GP top candidates, re-rank on full inner-val, evaluate full inner."""
    top = gp_res["top"][:12]
    best = None
    for tree, gain_sub in top:
        ev = evaluate_tree_inner_full(tree, ctx)
        if ev is None:
            continue
        if best is None or ev["gain"] > best["full"]["gain"]:
            best = {"tree": tree, "sub_gain": gain_sub, "full": ev}
    return best


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr5")
    ap.add_argument("--stride", type=int, default=8)
    ap.add_argument("--pop", type=int, default=72)
    ap.add_argument("--gens", type=int, default=20)
    ap.add_argument("--max-train", type=int, default=10000)
    ap.add_argument("--max-val", type=int, default=6000)
    ap.add_argument("--null-perms", type=int, default=3)
    ap.add_argument("--seed", type=int, default=11)
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    by_sym = H.load_panel(args.panel)
    rows_by_sym = H.build_rows(by_sym, args.stride)
    all_rows = [r for s in sorted(rows_by_sym) for r in rows_by_sym[s]]
    print(f"rows={len(all_rows)} stride={args.stride} ready {time.time()-t0:.1f}s",
          flush=True)

    def rows_between(y0, y1):
        return [r for r in all_rows if y0 <= (r["day"] // 10000) < y1]

    def year_rows(y):
        return [r for r in all_rows if (r["day"] // 10000) == y]

    summary_rows = []
    primary_rows = []
    wf_rows = []
    null_rows = []

    def run_fold(target, outer_year, eval_extra=None, quad=False, seed=11):
        """Nested WF fold for outer_year using inner_train<y-1, inner_val=y-1."""
        t1 = time.time()
        if target in ("y_lrv15", "y_lrv1h", "y_lrv1d"):
            base_feats = VOL_FEATS
        else:
            base_feats = RET_FEATS
        train_outer = [r for r in all_rows if (r["day"] // 10000) < outer_year]
        inner_train = [r for r in all_rows if (r["day"] // 10000) < outer_year - 1]
        inner_val = [r for r in all_rows if (r["day"] // 10000) == outer_year - 1]
        test_rows = year_rows(outer_year)
        if not inner_train or not inner_val or not test_rows:
            return None
        ctx = prepare_search_context(rows_by_sym, inner_train, inner_val,
                                     target, base_feats,
                                     args.max_train, args.max_val, seed=seed)
        gp = gp_search(ctx["Ftr_sub"], ctx["Fva_sub"], ctx["e_tr_sub"],
                       ctx["e_va_sub"], seed=seed, pop_size=args.pop,
                       gens=args.gens)
        best = select_formula_and_evaluate(ctx, gp, target)
        tree = best["tree"]
        # outer evaluation on outer_year test (plus extras for primary fold)
        test_sets = [("holdout" if outer_year == 2026 else f"year_{outer_year}", test_rows)]
        if eval_extra:
            test_sets.extend(eval_extra)
        outer = evaluate_outer(train_outer, test_sets, target, base_feats, tree, quad=quad)
        row = {
            "target": target, "outer_year": outer_year,
            "formula": tree_str(tree), "nodes": tree_nodes(tree),
            "gp_trials": gp["trials"],
            "best_sub_gain": best["sub_gain"],
            "inner_full_gain": best["full"]["gain"],
            "inner_dm_t": best["full"]["dm_t"],
            "inner_dm_p": best["full"]["dm_p"],
            "inner_dm_days": best["full"]["dm_days"],
            "chosen_test": test_sets[0][0],
            "chosen_improve": outer[test_sets[0][0]]["mse_improve"],
            "chosen_dm_t": outer[test_sets[0][0]].get("dm_t", 0.0),
            "chosen_dm_p": outer[test_sets[0][0]].get("dm_p", 1.0),
            "chosen_base_r2": outer[test_sets[0][0]]["base_r2"],
            "chosen_sym_r2": outer[test_sets[0][0]]["sym_r2"],
            "elapsed_s": time.time() - t1,
        }
        print(f"[fold {target} y={outer_year}] trials={gp['trials']} "
              f"inner_gain={best['full']['gain']:.6f} outer_improve={row['chosen_improve']:.6f} "
              f"t={row['chosen_dm_t']:.2f} formula={row['formula']} "
              f"({row['elapsed_s']:.1f}s)", flush=True)
        return {"row": row, "outer": outer, "tree": tree, "ctx": ctx,
                "gp": gp, "best": best, "test_sets": test_sets,
                "base_feats": base_feats}

    # ------------------------------------------------------------------
    # Primary dev search (outer fold 2024): formulas frozen from inner
    # 2020-2022 / inner-val 2023; evaluate val 2024-25 + holdout 2026.
    # ------------------------------------------------------------------
    primary_targets = ["y_lrv1h", "y_lrv15", "y_ret15"]
    for target in primary_targets:
        fit = run_fold(target, 2024, eval_extra=[
            ("val_2024_2025", [r for r in all_rows
                               if 2024 <= (r["day"] // 10000) <= 2025]),
            ("holdout_2026", year_rows(2026)),
        ], quad=True, seed=args.seed)
        if fit is None:
            continue
        row = fit["row"]
        for lbl, res in fit["outer"].items():
            primary_rows.append({
                "target": target, "split": lbl,
                "formula": row["formula"], "nodes": row["nodes"],
                "gp_trials": row["gp_trials"],
                "n": res["n"],
                "base_r2": res["base_r2"], "base_mse": res["base_mse"],
                "sym_r2": res["sym_r2"], "sym_mse": res["sym_mse"],
                "mse_improve": res["mse_improve"],
                "dm_t": res.get("dm_t"), "dm_p": res.get("dm_p"),
                "quad_r2": res.get("quad_r2"),
                "quad_mse": res.get("quad_mse"),
                "quad_improve": res.get("quad_improve"),
                "dm_vs_quad_t": res.get("dm_vs_quad_t"),
                "dm_vs_quad_p": res.get("dm_vs_quad_p"),
                "inner_full_gain": row["inner_full_gain"],
                "inner_dm_t": row["inner_dm_t"],
                "inner_dm_p": row["inner_dm_p"],
            })
        summary_rows.append(row)

        # Null calibration on the same dev-fold search context (permuted residuals)
        if target == "y_lrv1h":
            ctx = fit["ctx"]
            for p in range(args.null_perms):
                rng = random.Random(args.seed + 1000 + p)
                etr = ctx["e_tr_sub"][:]
                eva = ctx["e_va_sub"][:]
                rng.shuffle(etr)
                rng.shuffle(eva)
                gp_null = gp_search(ctx["Ftr_sub"], ctx["Fva_sub"], etr, eva,
                                    seed=args.seed, pop_size=args.pop,
                                    gens=args.gens)
                null_rows.append({
                    "perm": p + 1, "gp_trials": gp_null["trials"],
                    "best_null_gain": gp_null["best_gain_sub"],
                    "actual_best_gain": fit["gp"]["best_gain_sub"],
                })
                print(f"[null perm {p+1}] best={gp_null['best_gain_sub']:.6f} "
                      f"actual={fit['gp']['best_gain_sub']:.6f}", flush=True)

    # ------------------------------------------------------------------
    # Nested WF 2022-2026 for primary target y_lrv1h (fold 2024 reused)
    # ------------------------------------------------------------------
    wf_folds = {}
    for y in (2022, 2023, 2024, 2025, 2026):
        if y == 2024:
            # rerun not needed if we have tree/outer from primary y_lrv1h;
            # we stored in summary_rows but not tree; simplest rerun is costly;
            # cache primary fit objects during primary loop.
            pass
    # Re-run/collect WF folds cleanly: reuse primary y_lrv1h fit via cache
    # (we store fit objects in dict during primary loop).
    fit_cache = {}
    # Primary y_lrv1h fit was consumed above; we need tree/outer to reuse.
    # To avoid duplicate computation, primary loop stores y_lrv1h fit.
    # (Implemented by rerunning only missing fold objects below.)
    # NOTE: we saved y_lrv1h tree in summary_rows formula, but outer eval values
    # for year 2024 are in primary_rows. For WF reuse we reconstruct from the
    # primary fit data if present.
    # Build WF rows for all years; for 2024 use primary's year_2024 outer.
    for y in (2022, 2023, 2024, 2025, 2026):
        if y == 2024:
            # find primary y_lrv1h year_2024 result
            pr = [r for r in primary_rows if r["target"] == "y_lrv1h"
                  and r["split"] == "year_2024"]
            sr = next((s for s in summary_rows if s["target"] == "y_lrv1h"
                       and s["outer_year"] == 2024), None)
            if pr and sr:
                wf_rows.append({
                    "target": "y_lrv1h", "outer_year": 2024,
                    "formula": sr["formula"], "nodes": sr["nodes"],
                    "gp_trials": sr["gp_trials"],
                    "inner_full_gain": sr["inner_full_gain"],
                    "base_r2": pr[0]["base_r2"], "sym_r2": pr[0]["sym_r2"],
                    "mse_improve": pr[0]["mse_improve"],
                    "dm_t": pr[0]["dm_t"], "dm_p": pr[0]["dm_p"],
                    "base_mse": pr[0]["base_mse"], "sym_mse": pr[0]["sym_mse"],
                    "quad_r2": pr[0]["quad_r2"],
                    "quad_improve": pr[0]["quad_improve"],
                })
            continue
        fit = run_fold("y_lrv1h", y, quad=False, seed=args.seed)
        if fit is None:
            continue
        row = fit["row"]
        out = fit["outer"][fit["test_sets"][0][0]]
        wf_rows.append({
            "target": "y_lrv1h", "outer_year": y,
            "formula": row["formula"], "nodes": row["nodes"],
            "gp_trials": row["gp_trials"],
            "inner_full_gain": row["inner_full_gain"],
            "base_r2": out["base_r2"], "sym_r2": out["sym_r2"],
            "mse_improve": out["mse_improve"],
            "dm_t": out.get("dm_t"), "dm_p": out.get("dm_p"),
            "base_mse": out["base_mse"], "sym_mse": out["sym_mse"],
        })

    # Null p-value for best search gain
    null_vals = [r["best_null_gain"] for r in null_rows]
    actual_best = next((s["best_sub_gain"] for s in summary_rows
                        if s["target"] == "y_lrv1h" and s["outer_year"] == 2024), 0.0)
    p_null = ((1 + sum(1 for v in null_vals if v >= actual_best))
              / (1 + len(null_vals))) if null_vals else None

    CM.write_csv(out_dir / "symbolic_primary.csv", primary_rows)
    CM.write_csv(out_dir / "symbolic_walkforward.csv", wf_rows)
    CM.write_csv(out_dir / "symbolic_summary.csv", summary_rows)
    CM.write_csv(out_dir / "symbolic_null.csv", null_rows)

    report = [
        "# Multi-Resolution Research MR-5 — constrained symbolic/evolutionary search",
        "",
        f"- Data: FX7 complete 15m panel sampled stride={args.stride} (~2h): rows={len(all_rows)}.",
        "- Features z-scored per symbol on inner-train window only; expression search uses +,-,*,protected /,sq,abs; depth<=4, nodes<=10.",
        f"- GP budget: pop={args.pop}, gens={args.gens}; unique trials counted per search.",
        "- Nested walk-forward: outer year y search uses inner-train<y-1 and inner-val=y-1; frozen formula refit on train<y; tested year y.",
        "- Primary dev search: outer fold 2024 (inner 2020-22 / inner-val 2023), evaluated val 2024-25 + holdout 2026.",
        "- Baselines: HAR OLS; HAR+quadratic (squares + pairwise products) baseline; return target is negative control.",
        "",
        "## Primary dev search (formula frozen from 2023 inner validation)",
        "",
        "| target | split | n | HAR R2 | HAR+quad R2 | HAR+sym R2 | sym ΔMSE | DM t vs HAR | p | DM t vs quad | p | formula | trials |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---:|",
    ]
    for r in primary_rows:
        def fmt(x, nd=5):
            return "" if x is None else f"{x:.{nd}f}"
        report.append(
            f"| {r['target']} | {r['split']} | {r['n']} | {r['base_r2']:.5f} "
            f"| {fmt(r.get('quad_r2'))} | {r['sym_r2']:.5f} | {r['mse_improve']:.6f} "
            f"| {fmt(r.get('dm_t'),2)} | {fmt(r.get('dm_p'),4)} "
            f"| {fmt(r.get('dm_vs_quad_t'),2)} | {fmt(r.get('dm_vs_quad_p'),4)} "
            f"| `{r['formula']}` | {r['gp_trials']} |"
        )
    report.extend([
        "",
        "## Search-level null calibration (permuted residuals, dev fold y=2024, y_lrv1h)",
        "",
        "| perm | trials | best null val-sub gain | actual best val-sub gain |",
        "|---|---:|---:|---:|",
    ])
    for r in null_rows:
        report.append(f"| {r['perm']} | {r['gp_trials']} | {r['best_null_gain']:.6f} "
                      f"| {r['actual_best_gain']:.6f} |")
    if p_null is not None:
        report.append("")
        report.append(f"- Permutation search-level p = {p_null:.4f} ({len(null_vals)} null searches).")
    report.extend([
        "",
        "## Nested walk-forward 2022-2026 (target y_lrv1h)",
        "",
        "| year | formula | nodes | trials | inner full gain | HAR R2 | HAR+sym R2 | ΔMSE | DM t | p |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for r in wf_rows:
        dmt = r.get("dm_t")
        dmp = r.get("dm_p")
        report.append(
            f"| {r['outer_year']} | `{r['formula']}` | {r['nodes']} | {r['gp_trials']} "
            f"| {r['inner_full_gain']:.6f} | {r['base_r2']:.5f} | {r['sym_r2']:.5f} "
            f"| {r['mse_improve']:.6f} | "
            f"{'' if dmt is None else f'{dmt:.2f}'} "
            f"| {'' if dmp is None else f'{dmp:.4g}'} |"
        )
    # trial-adjusted inner p for primary rows
    report.extend([
        "",
        "## Trial-adjusted inner-validation significance (primary dev folds)",
        "",
        "| target | inner full gain | inner DM t | inner p | trials | Bonferroni p (p*trials) |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    for r in primary_rows:
        if r["split"] != "year_2024":
            continue
        p = r.get("inner_dm_p") or 1.0
        trials = r["gp_trials"]
        report.append(
            f"| {r['target']} | {r['inner_full_gain']:.6f} | {r['inner_dm_t']:.2f} "
            f"| {p:.4g} | {trials} | {min(1.0, p * trials):.4g} |"
        )
    report.extend([
        "",
        "Note: every formula is searched on inner validation only; holdout 2026 is never used for search/selection. No PnL/cost test.",
        "",
    ])
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'report.md'} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
