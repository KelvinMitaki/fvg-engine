#!/usr/bin/env python3
"""Multi-Resolution Research MR-4 — hidden-state (Gaussian HMM) regime models.

Data: FX7 complete 15m trading-time panel (`mr3_build_panel.py`), sampled every
`--stride` 15m bars (default 4 = ~1h trading-time cadence). Features are
standardised per symbol using dev (2020-2023) mean/std.

Models (Gaussian HMM, diagonal covariance, Baum-Welch EM on dev):
  - single_15m : log rv15
  - single_1h  : log rv1h
  - single_1d  : log rv1d
  - multi_vol  : log rv1, rv15, rv1h, rv1d
  - multi_vol_K3 : same as multi_vol with K=3 states (sensitivity)
  - multi_vol_ret : log rv15,rv1h,rv1d + ret15,ret1h,ret1d (optional returns)

Evaluation (val 2024-2025 + untouched holdout 2026; causal filtering only):
  - Transition/state diagnostics (state means, diagonal persistence, durations).
  - Future-regime classification: next-1h and next-1d high-vol labels from
    per-symbol dev medians; AUC/Brier/logloss of p(high-vol state) vs a simple
    current-1d-vol threshold baseline and single-scale HMMs.
  - Forecast incremental information: OLS HAR baseline vs HAR + HMM posterior
    probability features for next-15m RV, next-1h RV, next-1d RV and next-15m
    return; day-clustered DM tests.
  - Yearly (2024/2025/2026) stability and (optional) expanding yearly WF.

Usage:
  python3 scripts/research/multi_resolution_hmm.py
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

EPS = 1e-8
LOG2PI = math.log(2.0 * math.pi)

HMM_MODELS = {
    "single_15m": {"fields": ["lrv15"], "K": 2},
    "single_1h": {"fields": ["lrv1h"], "K": 2},
    "single_1d": {"fields": ["lrv1d"], "K": 2},
    "multi_vol": {"fields": ["lrv1", "lrv15", "lrv1h", "lrv1d"], "K": 2},
    "multi_vol_K3": {"fields": ["lrv1", "lrv15", "lrv1h", "lrv1d"], "K": 3},
    "multi_vol_ret": {"fields": ["lrv15", "lrv1h", "lrv1d",
                                 "ret15", "ret1h", "ret1d"], "K": 2},
}
BASE_FIELDS = ["lrv1", "lrv15", "lrv1h", "lrv1d", "ret1", "ret15", "ret1h", "ret1d"]


# ---------------------------------------------------------------------------
# Data loading / rows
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


def build_rows(by_sym, stride):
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
        for t in range(96, n - 96, stride):
            rv1h = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 4]))
            rv1d = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 96]))
            ret1h = pret[t + 1] - pret[t + 1 - 4]
            ret1d = pret[t + 1] - pret[t + 1 - 96]
            tgt_rv15 = rv15[t + 1]
            tgt_rv1h = math.sqrt(max(0.0, prv2[t + 5] - prv2[t + 1]))
            tgt_rv1d = math.sqrt(max(0.0, prv2[t + 97] - prv2[t + 1]))
            tgt_ret15 = ret15[t + 1]
            day = days[t]
            rows.append({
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
            })
        rows_by_sym[sym] = rows
    return rows_by_sym


def standardize_and_labels(rows_by_sym):
    """Per-symbol dev z-scores for all base fields; dev-median regime labels."""
    for sym, rows in rows_by_sym.items():
        dev = [r for r in rows if r["split"] == "dev"]
        stats = {}
        for f in BASE_FIELDS:
            vals = [r[f] for r in dev]
            mu = sum(vals) / len(vals)
            sd = (sum((v - mu) ** 2 for v in vals) / len(vals)) ** 0.5
            if sd <= 0:
                sd = 1.0
            stats[f] = (mu, sd)
        # dev medians of future RV targets for high-vol labels and threshold
        def median(vals):
            s = sorted(vals)
            return s[len(s) // 2]
        med_y1h = median([r["y_lrv1h"] for r in dev])
        med_y1d = median([r["y_lrv1d"] for r in dev])
        med_lrv1d = median([r["lrv1d"] for r in dev])
        for r in rows:
            for f in BASE_FIELDS:
                mu, sd = stats[f]
                r["z_" + f] = (r[f] - mu) / sd
            r["thr1d"] = 1.0 if r["lrv1d"] > med_lrv1d else 0.0
            r["reg_next1h"] = 1 if r["y_lrv1h"] > med_y1h else 0
            r["reg_next1d"] = 1 if r["y_lrv1d"] > med_y1d else 0
    # Calibrate threshold baseline probabilities on dev (global across symbols)
    for label_key in ("reg_next1h", "reg_next1d"):
        for tv in (0.0, 1.0):
            sub = [r for rows in rows_by_sym.values() for r in rows
                   if r["split"] == "dev" and r["thr1d"] == tv]
            rate = sum(r[label_key] for r in sub) / len(sub) if sub else 0.5
            for rows in rows_by_sym.values():
                for r in rows:
                    if r["thr1d"] == tv:
                        r["prob_thr1d_" + label_key] = rate
    return rows_by_sym


# ---------------------------------------------------------------------------
# Gaussian HMM (Baum-Welch EM, scaled forward-backward)
# ---------------------------------------------------------------------------

def _gauss_logb(x, mu, var, d):
    """log N(x; mu_k, diag var_k) per state list."""
    K = len(mu)
    out = [0.0] * K
    for k in range(K):
        mk = mu[k]
        vk = var[k]
        s = 0.0
        for j in range(d):
            diff = x[j] - mk[j]
            s += diff * diff / vk[j]
        # -0.5 * (sum log(2pi var) + s)
        lv = 0.0
        for j in range(d):
            lv += math.log(vk[j])
        out[k] = -0.5 * (d * LOG2PI + lv + s)
    return out


def hmm_init(seqs, K, d):
    comp = []
    for seq in seqs:
        for x in seq:
            comp.append(sum(x) / d)
    comp_sorted = sorted(comp)
    n = len(comp_sorted)
    # quantile bins
    cuts = [comp_sorted[int(n * q / K)] for q in range(1, K)]
    bins = [[] for _ in range(K)]
    for seq in seqs:
        for x in seq:
            c = sum(x) / d
            k = 0
            while k < K - 1 and c > cuts[k]:
                k += 1
            bins[k].append(x)
    mu = []
    var = []
    for k in range(K):
        pts = bins[k]
        if not pts:
            pts = [list(x) for seq in seqs for x in seq[:1]]
        m = [sum(x[j] for x in pts) / len(pts) for j in range(d)]
        v = []
        for j in range(d):
            mj = m[j]
            vv = sum((x[j] - mj) ** 2 for x in pts) / len(pts)
            v.append(max(vv, 1e-3))
        mu.append(m)
        var.append(v)
    pi = [1.0 / K] * K
    A = [[0.0] * K for _ in range(K)]
    for i in range(K):
        for k in range(K):
            if i == k:
                A[i][k] = 0.94
            else:
                A[i][k] = 0.06 / (K - 1) if K > 1 else 0.0
    return pi, A, mu, var


def hmm_em_fit(seqs, K, d, max_iter=30, tol=1e-5, verbose=True):
    pi, A, mu, var = hmm_init(seqs, K, d)
    n_rows = sum(len(s) for s in seqs)
    prev_ll = -1e300
    for it in range(max_iter):
        pi_num = [0.0] * K
        A_num = [[0.0] * K for _ in range(K)]
        A_den = [0.0] * K
        gam_sum = [0.0] * K
        sum_x = [[0.0] * d for _ in range(K)]
        sum_x2 = [[0.0] * d for _ in range(K)]
        ll_total = 0.0
        for seq in seqs:
            T = len(seq)
            # emission probabilities (scaled per row) and log scaling
            bseq = []
            ms = []
            for t in range(T):
                x = seq[t]
                logb = _gauss_logb(x, mu, var, d)
                m = max(logb)
                ms.append(m)
                bseq.append([math.exp(v - m) for v in logb])
            # forward
            alphas = [None] * T
            cs = [0.0] * T
            for t in range(T):
                bt = bseq[t]
                if t == 0:
                    u = [pi[k] * bt[k] for k in range(K)]
                else:
                    ap = alphas[t - 1]
                    u = [0.0] * K
                    for k in range(K):
                        s = 0.0
                        for i in range(K):
                            s += ap[i] * A[i][k]
                        u[k] = s * bt[k]
                c = sum(u)
                if c <= 0.0:
                    c = 1e-300
                cs[t] = c
                alphas[t] = [v / c for v in u]
                ll_total += math.log(c) + ms[t]
            # backward + accumulate
            beta = [1.0] * K
            for t in range(T - 1, -1, -1):
                if t < T - 1:
                    bn = bseq[t + 1]
                    cn = cs[t + 1]
                    nb = [0.0] * K
                    for i in range(K):
                        Ai = A[i]
                        s = 0.0
                        for k in range(K):
                            s += Ai[k] * bn[k] * beta[k]
                        nb[i] = s / cn if cn > 0 else 0.0
                    beta = nb
                a = alphas[t]
                g = [a[k] * beta[k] for k in range(K)]
                gs = sum(g)
                if gs <= 0.0:
                    g = [1.0 / K] * K
                else:
                    g = [v / gs for v in g]
                x = seq[t]
                for k in range(K):
                    gk = g[k]
                    gam_sum[k] += gk
                    sx = sum_x[k]
                    sx2 = sum_x2[k]
                    for j in range(d):
                        xv = x[j]
                        sx[j] += gk * xv
                        sx2[j] += gk * xv * xv
                if t == 0:
                    for k in range(K):
                        pi_num[k] += g[k]
                if t >= 1:
                    ap = alphas[t - 1]
                    bt = bseq[t]
                    ct = cs[t]
                    for i in range(K):
                        ai = ap[i]
                        for k in range(K):
                            xi = ai * A[i][k] * bt[k] * beta[k] / ct
                            A_num[i][k] += xi
                if t <= T - 2:
                    for i in range(K):
                        A_den[i] += g[i]
        # M-step
        n_seq = len(seqs)
        pi = [max(pi_num[k] / n_seq, 1e-8) for k in range(K)]
        ps = sum(pi)
        pi = [v / ps for v in pi]
        for i in range(K):
            den = A_den[i]
            if den <= 0:
                den = 1e-8
            for k in range(K):
                A[i][k] = max(A_num[i][k] / den, 1e-8)
            rs = sum(A[i])
            A[i] = [v / rs for v in A[i]]
        for k in range(K):
            gk = gam_sum[k]
            if gk <= 0:
                gk = 1e-8
            mk = mu[k]
            vk = var[k]
            for j in range(d):
                m = sum_x[k][j] / gk
                second = sum_x2[k][j] / gk
                v = second - m * m
                if v < 1e-4:
                    v = 1e-4
                mk[j] = m
                vk[j] = v
        # Re-sort states by composite mean to keep low->high ordering
        order = sorted(range(K), key=lambda k: sum(mu[k]) / d)
        mu = [mu[k] for k in order]
        var = [var[k] for k in order]
        pi = [pi[k] for k in order]
        A = [[A[i][k] for k in order] for i in order]
        ll_per_row = ll_total / n_rows if n_rows else 0.0
        if verbose and (it == 0 or (it + 1) % 5 == 0 or it == max_iter - 1):
            print(f"  EM iter {it+1}/{max_iter} ll/row={ll_per_row:.5f}", flush=True)
        if abs(ll_total - prev_ll) < tol * n_rows:
            break
        prev_ll = ll_total
    return {"pi": pi, "A": A, "mu": mu, "var": var,
            "ll_per_row": ll_total / n_rows if n_rows else 0.0,
            "iterations": it + 1}


def hmm_filter(seq, params):
    pi = params["pi"]; A = params["A"]; mu = params["mu"]; var = params["var"]
    K = len(pi); d = len(mu[0])
    alpha = None
    out = []
    for t, x in enumerate(seq):
        logb = _gauss_logb(x, mu, var, d)
        m = max(logb)
        b = [math.exp(v - m) for v in logb]
        if t == 0:
            u = [pi[k] * b[k] for k in range(K)]
        else:
            u = [0.0] * K
            for k in range(K):
                s = 0.0
                for i in range(K):
                    s += alpha[i] * A[i][k]
                u[k] = s * b[k]
        c = sum(u)
        if c <= 0.0:
            c = 1e-300
        alpha = [v / c for v in u]
        out.append(alpha)
    return out


# ---------------------------------------------------------------------------
# Evaluation helpers
# ---------------------------------------------------------------------------

def fit_ols_eval(rows, target, model_defs, base_name):
    dev = [r for r in rows if r["split"] == "dev"]
    ydev = [r[target] for r in dev]
    const_mean = sum(ydev) / len(ydev)
    fitted = {}
    for mname, fn in model_defs.items():
        if mname == "const":
            fitted[mname] = None
        else:
            fitted[mname] = HAR.fit_ols([fn(r) for r in dev], ydev)
    results = []
    for split in ("val", "holdout"):
        ev = [r for r in rows if r["split"] == split]
        if not ev:
            continue
        yev = [r[target] for r in ev]
        mse_const = sum((y - const_mean) ** 2 for y in yev) / len(ev)
        res_split = {}
        for mname, fn in model_defs.items():
            if mname == "const":
                preds = [const_mean] * len(ev)
            else:
                means, sds, coef = fitted[mname]
                preds = [HAR.predict_ols(fn(r), means, sds, coef) for r in ev]
            sq = [(yev[i] - preds[i]) ** 2 for i in range(len(ev))]
            mse = sum(sq) / len(ev)
            mae = sum(abs(yev[i] - preds[i]) for i in range(len(ev))) / len(ev)
            r2 = 1.0 - mse / mse_const if mse_const > 0 else 0.0
            day_sq = defaultdict(list)
            for i, r in enumerate(ev):
                day_sq[r["day"]].append(sq[i])
            res_split[mname] = {
                "mse": mse, "mae": mae, "r2": r2, "n": len(ev),
                "day_mse": {d: sum(v) / len(v) for d, v in day_sq.items()},
            }
        for mname in model_defs:
            res = dict(res_split[mname])
            res.update({"target": target, "split": split, "model": mname})
            if mname not in ("const", base_name) and base_name in res_split:
                db = res_split[base_name]["day_mse"]
                dm = res_split[mname]["day_mse"]
                common = [d for d in db if d in dm]
                if len(common) >= 5:
                    diffs = [db[d] - dm[d] for d in common]
                    md = sum(diffs) / len(diffs)
                    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
                    tstat = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
                    res.update({
                        "base_model": base_name,
                        "mse_improve": res_split[base_name]["mse"] - res_split[mname]["mse"],
                        "dm_t": tstat,
                        "dm_p": math.erfc(abs(tstat) / math.sqrt(2.0)),
                        "dm_days": len(common),
                    })
            results.append(res)
    return results


def auc_score(labels, scores):
    """Rank-based AUC with tie handling."""
    pairs = sorted(zip(scores, labels), key=lambda x: x[0])
    n_pos = sum(labels)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        return 0.5
    rank_sum = 0.0
    i = 0
    n = len(pairs)
    rank = 1
    while i < n:
        j = i + 1
        while j < n and pairs[j][0] == pairs[i][0]:
            j += 1
        avg_rank = (rank + (rank + (j - i) - 1)) / 2.0
        for k in range(i, j):
            if pairs[k][1]:
                rank_sum += avg_rank
        rank += j - i
        i = j
    return (rank_sum - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)


def fit_logistic_1d(xs, ys, max_iter=20):
    """Fit y ~ sigmoid(a + b*x) by damped Newton-Raphson; returns (a, b)."""
    a = 0.0
    b = 1.0
    n = len(xs)

    def loglik(aa, bb):
        ll = 0.0
        for i in range(n):
            z = aa + bb * xs[i]
            if z > 30:
                ll += ys[i] * z - z
            elif z < -30:
                ll += ys[i] * z
            else:
                ll += ys[i] * z - math.log1p(math.exp(z))
        return ll

    cur_ll = loglik(a, b)
    for _ in range(max_iter):
        ga = 0.0
        gb = 0.0
        haa = 1e-6
        hab = 0.0
        hbb = 1e-6
        for i in range(n):
            x = xs[i]
            z = a + b * x
            if z > 30:
                p = 1.0
            elif z < -30:
                p = 0.0
            else:
                p = 1.0 / (1.0 + math.exp(-z))
            y = ys[i]
            d = y - p
            w = p * (1.0 - p)
            ga += d
            gb += d * x
            haa += w
            hab += w * x
            hbb += w * x * x
        det = haa * hbb - hab * hab
        if abs(det) < 1e-12:
            break
        # Newton for maximizing: H = -M, delta = -H^{-1} g = M^{-1} g
        da = (hbb * ga - hab * gb) / det
        db = (haa * gb - hab * ga) / det
        step = 1.0
        improved = False
        for _ in range(20):
            na = a + step * da
            nb = b + step * db
            nll = loglik(na, nb)
            if nll >= cur_ll:
                a, b, cur_ll = na, nb, nll
                improved = True
                break
            step *= 0.5
        if not improved:
            break
        if abs(step * da) + abs(step * db) < 1e-8:
            break
    return a, b


def apply_logistic(a, b, p):
    if p < 1e-6:
        p = 1e-6
    elif p > 1.0 - 1e-6:
        p = 1.0 - 1e-6
    x = math.log(p / (1.0 - p))
    z = a + b * x
    if z > 30:
        return 1.0
    if z < -30:
        return 0.0
    return 1.0 / (1.0 + math.exp(-z))


def classification_metrics(rows, label_key, score_key, split):
    ev = [r for r in rows if r["split"] == split]
    if not ev:
        return None
    ys = [r[label_key] for r in ev]
    ps = []
    for r in ev:
        p = r[score_key]
        if p < 1e-6:
            p = 1e-6
        elif p > 1 - 1e-6:
            p = 1 - 1e-6
        ps.append(p)
    n = len(ev)
    brier = sum((ps[i] - ys[i]) ** 2 for i in range(n)) / n
    logloss = -sum(ys[i] * math.log(ps[i]) + (1 - ys[i]) * math.log(1 - ps[i])
                   for i in range(n)) / n
    acc = sum(1 for i in range(n) if (ps[i] >= 0.5) == bool(ys[i])) / n
    auc = auc_score(ys, ps)
    day_brier = defaultdict(list)
    day_ll = defaultdict(list)
    for i, r in enumerate(ev):
        day_brier[r["day"]].append((ps[i] - ys[i]) ** 2)
        day_ll[r["day"]].append(
            -(ys[i] * math.log(ps[i]) + (1 - ys[i]) * math.log(1 - ps[i])))
    return {
        "n": n, "auc": auc, "brier": brier, "logloss": logloss,
        "accuracy": acc,
        "day_brier": {d: sum(v) / len(v) for d, v in day_brier.items()},
        "day_logloss": {d: sum(v) / len(v) for d, v in day_ll.items()},
    }


def compare_scores(rows, label_key, score_a, score_b, split):
    """Paired day DM for Brier difference (b - a; positive means a better)."""
    ma = classification_metrics(rows, label_key, score_a, split)
    mb = classification_metrics(rows, label_key, score_b, split)
    if ma is None or mb is None:
        return None
    days = [d for d in ma["day_brier"] if d in mb["day_brier"]]
    if len(days) < 5:
        return None
    diffs = [mb["day_brier"][d] - ma["day_brier"][d] for d in days]
    md = sum(diffs) / len(diffs)
    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
    t = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
    return {"dm_t": t, "dm_p": math.erfc(abs(t) / math.sqrt(2.0)),
            "dm_days": len(days), "brier_diff": mb["brier"] - ma["brier"]}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr4")
    ap.add_argument("--stride", type=int, default=4)
    ap.add_argument("--max-iter", type=int, default=30)
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--models", default=",".join(HMM_MODELS.keys()))
    ap.add_argument("--skip-wf", action="store_true")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    model_names = [s.strip() for s in args.models.split(",") if s.strip()]
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    by_sym = load_panel(args.panel)
    by_sym = {s: by_sym[s] for s in symbols if s in by_sym}
    rows_by_sym = build_rows(by_sym, args.stride)
    rows_by_sym = standardize_and_labels(rows_by_sym)
    all_rows = [r for s in sorted(rows_by_sym) for r in rows_by_sym[s]]
    print(f"rows built={len(all_rows)} symbols={len(rows_by_sym)} "
          f"in {time.time()-t0:.1f}s", flush=True)
    split_counts = defaultdict(int)
    for r in all_rows:
        split_counts[r["split"]] += 1
    print("splits", dict(split_counts), flush=True)

    # dev sequences per symbol
    dev_end = {}
    for sym, rows in rows_by_sym.items():
        n_dev = 0
        for r in rows:
            if r["split"] == "dev":
                n_dev += 1
            else:
                break
        dev_end[sym] = n_dev

    # fit HMMs and attach filtered probabilities to rows
    hmm_params = {}
    hmm_diag = []
    for mname in model_names:
        spec = HMM_MODELS[mname]
        fields = spec["fields"]
        K = spec["K"]
        d = len(fields)
        t1 = time.time()
        dev_seqs = []
        for sym in sorted(rows_by_sym):
            rows = rows_by_sym[sym][:dev_end[sym]]
            dev_seqs.append([tuple(r["z_" + f] for f in fields) for r in rows])
        print(f"[HMM {mname}] K={K} d={d} fitting on {sum(len(s) for s in dev_seqs)} rows...",
              flush=True)
        params = hmm_em_fit(dev_seqs, K, d, max_iter=args.max_iter, tol=1e-5)
        hmm_params[mname] = params
        # filter full sequences causally
        for sym in sorted(rows_by_sym):
            rows = rows_by_sym[sym]
            seq = [tuple(r["z_" + f] for f in fields) for r in rows]
            posts = hmm_filter(seq, params)
            for i, r in enumerate(rows):
                p = posts[i]
                for k in range(K):
                    r[f"p_{mname}_{k}"] = p[k]
                r[f"p_{mname}_high"] = p[K - 1]
        # diagnostics
        A = params["A"]
        state_means = []
        for k in range(K):
            state_means.append([round(params["mu"][k][j], 3) for j in range(d)])
        diag = {
            "model": mname, "K": K, "d": d, "features": "|".join(fields),
            "iterations": params["iterations"],
            "dev_ll_per_row": params["ll_per_row"],
            "pi": [round(v, 4) for v in params["pi"]],
            "diag_A": [round(A[k][k], 4) for k in range(K)],
            "duration_steps": [round(1.0 / max(1e-9, 1.0 - A[k][k]), 2) for k in range(K)],
            "duration_hours": [round((1.0 / max(1e-9, 1.0 - A[k][k])) * (args.stride * 15.0 / 60.0), 2)
                               for k in range(K)],
            "state_means_z": state_means,
        }
        hmm_diag.append(diag)
        print(f"[HMM {mname}] done in {time.time()-t1:.1f}s diagA={diag['diag_A']} "
              f"dur_h={diag['duration_hours']}", flush=True)

    CM.write_csv(out_dir / "hmm_diagnostics.csv", hmm_diag)

    # Logistic calibration of HMM high-state probability for each future label
    # (fit on dev only; makes Brier/logloss comparable across models).
    for label_key in ("reg_next1h", "reg_next1d"):
        for mname in model_names:
            raw_key = f"p_{mname}_high"
            dev_ev = [r for r in all_rows if r["split"] == "dev"]
            xs = []
            ys = []
            for r in dev_ev:
                p = r[raw_key]
                if p < 1e-6:
                    p = 1e-6
                elif p > 1.0 - 1e-6:
                    p = 1.0 - 1e-6
                xs.append(math.log(p / (1.0 - p)))
                ys.append(r[label_key])
            a, b = fit_logistic_1d(xs, ys)
            for r in all_rows:
                r[f"cal_{mname}_{label_key}"] = apply_logistic(a, b, r[raw_key])

    # Regression model definitions
    all_models =["const", "HAR"]
    for mname in model_names:
        K = HMM_MODELS[mname]["K"]
        all_models.append(f"HAR+{mname}")
    all_models.append("HAR+thr1d")
    vol_defs = {
        "const": None,
        "HAR": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"]),
        "HAR+thr1d": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"], r["thr1d"]),
    }
    for mname in model_names:
        K = HMM_MODELS[mname]["K"]
        def make_fn(mn=mname, kk=K):
            if kk <= 2:
                return lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"],
                                  r[f"p_{mn}_1"])
            return lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"],
                              r[f"p_{mn}_1"], r[f"p_{mn}_2"])
        vol_defs[f"HAR+{mname}"] = make_fn()
    ret_defs = {
        "const": None,
        "HAR_ret": lambda r: (r["ret1"], r["ret15"], r["ret1h"], r["ret1d"]),
    }
    for mname in model_names:
        K = HMM_MODELS[mname]["K"]
        def make_rfn(mn=mname, kk=K):
            if kk <= 2:
                return lambda r: (r["ret1"], r["ret15"], r["ret1h"], r["ret1d"],
                                  r[f"p_{mn}_1"])
            return lambda r: (r["ret1"], r["ret15"], r["ret1h"], r["ret1d"],
                              r[f"p_{mn}_1"], r[f"p_{mn}_2"])
        ret_defs[f"HAR_ret+{mname}"] = make_rfn()

    reg_results = []
    target_specs = [
        ("y_lrv15", "rv_next15", vol_defs, "HAR"),
        ("y_lrv1h", "rv_next1h", vol_defs, "HAR"),
        ("y_lrv1d", "rv_next1d", vol_defs, "HAR"),
        ("y_ret15", "ret_next15", ret_defs, "HAR_ret"),
    ]
    for tkey, label, defs, base in target_specs:
        t1 = time.time()
        res = fit_ols_eval(all_rows, tkey, defs, base)
        for r in res:
            r["label"] = label
        reg_results.extend(res)
        print(f"[reg {label}] done in {time.time()-t1:.1f}s", flush=True)
    CM.write_csv(out_dir / "hmm_regression_results.csv",
                 [{k: v for k, v in r.items() if k != "day_mse"} for r in reg_results])

    # Classification of future regime labels
    cls_rows = []
    for label_key in ("reg_next1h", "reg_next1d"):
        base_score = "prob_thr1d_" + label_key
        for split in ("val", "holdout"):
            # threshold baseline (dev-calibrated probabilities)
            mbase = classification_metrics(all_rows, label_key, base_score, split)
            cls_rows.append({
                "label": label_key, "split": split, "model": "thr1d",
                "n": mbase["n"], "auc": mbase["auc"], "brier": mbase["brier"],
                "logloss": mbase["logloss"], "accuracy": mbase["accuracy"],
            })
            for mname in model_names:
                score = f"cal_{mname}_{label_key}"
                mm = classification_metrics(all_rows, label_key, score, split)
                comp = compare_scores(all_rows, label_key, score, base_score, split)
                cls_rows.append({
                    "label": label_key, "split": split, "model": mname,
                    "n": mm["n"], "auc": mm["auc"], "brier": mm["brier"],
                    "logloss": mm["logloss"], "accuracy": mm["accuracy"],
                    "vs": "thr1d",
                    "dm_t": comp["dm_t"] if comp else None,
                    "dm_p": comp["dm_p"] if comp else None,
                })
    CM.write_csv(out_dir / "hmm_classification.csv", cls_rows)

    # Direct multi vs single comparisons
    reg_compare = []
    if "multi_vol" in model_names:
        for tkey, label, defs, base in target_specs:
            for split in ("val", "holdout"):
                a = next((r for r in reg_results
                          if r["target"] == tkey and r["split"] == split
                          and r["model"] == "HAR+multi_vol"), None)
                if not a:
                    continue
                da = a["day_mse"]
                for single_name in ("single_15m", "single_1h", "single_1d"):
                    if single_name not in model_names:
                        continue
                    b = next((r for r in reg_results
                              if r["target"] == tkey and r["split"] == split
                              and r["model"] == f"HAR+{single_name}"), None)
                    if not b:
                        continue
                    db = b["day_mse"]
                    common = [d for d in da if d in db]
                    if len(common) < 5:
                        continue
                    diffs = [db[d] - da[d] for d in common]  # positive: multi better
                    md = sum(diffs) / len(diffs)
                    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
                    tstat = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
                    reg_compare.append({
                        "target": label, "split": split,
                        "model_a": "HAR+multi_vol", "model_b": f"HAR+{single_name}",
                        "mse_a": a["mse"], "mse_b": b["mse"],
                        "delta_mse_b_minus_a": b["mse"] - a["mse"],
                        "dm_t_positive_a_better": tstat,
                        "dm_p": math.erfc(abs(tstat) / math.sqrt(2.0)),
                        "dm_days": len(common),
                    })
    CM.write_csv(out_dir / "hmm_model_comparisons.csv", reg_compare)

    cls_compare = []
    if "multi_vol" in model_names:
        for label_key in ("reg_next1h", "reg_next1d"):
            for split in ("val", "holdout"):
                for single_name in ("single_15m", "single_1h", "single_1d"):
                    if single_name not in model_names:
                        continue
                    comp = compare_scores(all_rows, label_key,
                                          f"cal_multi_vol_{label_key}",
                                          f"cal_{single_name}_{label_key}", split)
                    if comp:
                        cls_compare.append({
                            "label": label_key, "split": split,
                            "model_a": "multi_vol", "model_b": single_name,
                            "brier_diff_b_minus_a": comp["brier_diff"],
                            "dm_t_positive_a_better": comp["dm_t"],
                            "dm_p": comp["dm_p"], "dm_days": comp["dm_days"],
                        })
    CM.write_csv(out_dir / "hmm_classification_comparison.csv", cls_compare)

    # Build report
    report = [
        "# Multi-Resolution Research MR-4 — hidden-state (Gaussian HMM) regime models",
        "",
        f"- Data: FX7 complete 15m trading-time panel; stride={args.stride} intervals "
        f"({args.stride*15} min cadence); rows={len(all_rows)}; splits={dict(split_counts)}.",
        "- Features per symbol z-scored on dev; Gaussian diagonal HMMs fit by Baum-Welch EM on dev 2020-2023 only.",
        "- Filtered posteriors (forward algorithm, causal) used as features for OOS rows; val 2024-2025 and holdout 2026.",
        "- Regression baselines: HAR (vol) / HAR_ret (return); threshold baseline thr1d = current lrv1d above dev median.",
        "- DM t positive means candidate model improves over baseline (paired day MSE / Brier).",
        "",
        "## HMM diagnostics",
        "",
        "| model | K | d | iters | dev LL/row | pi | diag A | duration h | state means z |",
        "|---|---:|---:|---:|---:|---|---|---|---|",
    ]
    for d in hmm_diag:
        report.append(
            f"| {d['model']} | {d['K']} | {d['d']} | {d['iterations']} "
            f"| {d['dev_ll_per_row']:.4f} | {d['pi']} | {d['diag_A']} "
            f"| {d['duration_hours']} | {d['state_means_z']} |"
        )
    report.extend([
        "",
        "## Regression: HAR + HMM regime probabilities (OOS)",
        "",
        "| target | split | model | n | MAE | MSE | R2 | vs | MSE improve | DM t | p | days |",
        "|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|",
    ])
    for r in reg_results:
        imp = r.get("mse_improve"); dmt = r.get("dm_t"); p = r.get("dm_p")
        report.append(
            f"| {r['label']} | {r['split']} | {r['model']} | {r['n']} | {r['mae']:.4f} "
            f"| {r['mse']:.5f} | {r['r2']:.5f} | {r.get('base_model','')} "
            f"| {'' if imp is None else f'{imp:.6f}'} "
            f"| {'' if dmt is None else f'{dmt:.2f}'} "
            f"| {'' if p is None else f'{p:.4g}'} | {r.get('dm_days','')} |"
        )
    report.extend([
        "",
        "## Future-regime classification (next-1h / next-1d high-vol labels)",
        "",
        "| label | split | model | n | AUC | Brier | LogLoss | Acc | vs | DM t | p |",
        "|---|---|---|---:|---:|---:|---:|---:|---|---:|---:|",
    ])
    for r in cls_rows:
        dmt = r.get("dm_t")
        dmp = r.get("dm_p")
        report.append(
            f"| {r['label']} | {r['split']} | {r['model']} | {r['n']} | {r['auc']:.4f} "
            f"| {r['brier']:.4f} | {r['logloss']:.4f} | {r['accuracy']:.4f} "
            f"| {r.get('vs','')} | {'' if dmt is None else f'{dmt:.2f}'} "
            f"| {'' if dmp is None else f'{dmp:.4g}'} |"
        )
    # Key incremental summary: multi_vol vs single best and baseline
    report.extend([
        "",
        "## Multi vs single-scale HMM comparisons (regression, positive DM t = multi better)",
        "",
        "| target | split | model A | model B | MSE A | MSE B | ΔMSE (B-A) | DM t | p |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in reg_compare:
        report.append(
            f"| {r['target']} | {r['split']} | {r['model_a']} | {r['model_b']} "
            f"| {r['mse_a']:.5f} | {r['mse_b']:.5f} "
            f"| {r['delta_mse_b_minus_a']:.6f} "
            f"| {r['dm_t_positive_a_better']:.2f} | {r['dm_p']:.4g} |"
        )
    report.extend([
        "",
        "## Multi vs single-scale HMM comparisons (regime classification, positive DM t = multi better)",
        "",
        "| label | split | model A | model B | Brier Δ (B-A) | DM t | p |",
        "|---|---|---|---|---:|---:|---:|",
    ])
    for r in cls_compare:
        report.append(
            f"| {r['label']} | {r['split']} | {r['model_a']} | {r['model_b']} "
            f"| {r['brier_diff_b_minus_a']:.5f} "
            f"| {r['dm_t_positive_a_better']:.2f} | {r['dm_p']:.4g} |"
        )
    report.extend([
        "",
        "## Key comparisons (val / holdout)",
        "",
        "| target | split | HAR R2 | HAR+single_1d R2 | HAR+multi_vol R2 | HAR+multi_vol_K3 R2 | HAR+multi_vol_ret R2 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    by = {(r["target"], r["split"], r["model"]): r for r in reg_results}
    for tkey, label, defs, base in target_specs:
        for split in ("val", "holdout"):
            def r2(m):
                x = by.get((tkey, split, m))
                return f"{x['r2']:.5f}" if x else ""
            report.append(
                f"| {label} | {split} | {r2(base)} | {r2('HAR+single_1d')} "
                f"| {r2('HAR+multi_vol')} | {r2('HAR+multi_vol_K3')} "
                f"| {r2('HAR+multi_vol_ret')} |"
            )
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'report.md'}; elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
