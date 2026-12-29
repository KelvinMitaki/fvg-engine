"""MR-5b per-symbol HAR4 + quadratic + causal wavelet volatility calibration.

Targets are next-1h and next-1d realized volatility (RV) in bps, defined
exactly as in scripts/research/multi_resolution_quadratic_ablation.py:
  rv1h[t] = sqrt(sum rv15^2 over intervals t+1..t+4)
  rv1d[t] = sqrt(sum rv15^2 over intervals t+1..t+96)
Features: HAR4 log-vol + 10 quadratic HAR terms + 10 causal db4 MODWT log
energies (J=10, trailing W=96, stride=8 training rows after 7352 warmup).
"""
from __future__ import annotations

import math
from typing import Any

from .mathstats import fit_ols, mean, percentile, predict_ols, stdev, variance
from . import wavelet as WV

EPS = WV.EPS
J_DEFAULT = 10
W_DEFAULT = 96
STRIDE_DEFAULT = 8

HAR_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d"]
QUAD_NAMES = [
    "quad_sq_lrv1", "quad_sq_lrv15", "quad_sq_lrv1h", "quad_sq_lrv1d",
    "quad_lrv1_lrv15", "quad_lrv1_lrv1h", "quad_lrv1_lrv1d",
    "quad_lrv15_lrv1h", "quad_lrv15_lrv1d", "quad_lrv1h_lrv1d",
]
WAVE_FEATS = [f"lw{j}" for j in range(1, 11)]
MR5B_FEATS = HAR_FEATS + QUAD_NAMES + WAVE_FEATS


def quad_values(lrv1: float, lrv15: float, lrv1h: float, lrv1d: float) -> list[float]:
    return [
        lrv1 * lrv1, lrv15 * lrv15, lrv1h * lrv1h, lrv1d * lrv1d,
        lrv1 * lrv15, lrv1 * lrv1h, lrv1 * lrv1d,
        lrv15 * lrv1h, lrv15 * lrv1d, lrv1h * lrv1d,
    ]


def feature_row_at(panel, wpref, prv2, t: int, J: int = 10,
                   W: int = 96) -> dict[str, float]:
    """Compute MR-5b/CE-2 volatility feature dict at panel index t."""
    rv1 = panel.rv1[t]
    rv15 = panel.rv15[t]
    rv1h = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 4])) if t >= 3 else 0.0
    rv1d = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - W])) if t >= W - 1 else 0.0
    lrv1 = math.log(rv1 + EPS)
    lrv15 = math.log(rv15 + EPS)
    lrv1h = math.log(rv1h + EPS)
    lrv1d = math.log(rv1d + EPS)
    feats: dict[str, float] = {
        "lrv1": lrv1, "lrv15": lrv15, "lrv1h": lrv1h, "lrv1d": lrv1d,
    }
    # quadratics named to match CE-2
    q = quad_values(lrv1, lrv15, lrv1h, lrv1d)
    for name, val in zip(QUAD_NAMES, q):
        feats[name] = val
    for j, P in enumerate(wpref):
        if t + 1 < W:
            e = 0.0
        else:
            e = (P[t + 1] - P[t + 1 - W]) / W
        feats[f"lw{j + 1}"] = math.log(e + EPS)
    return feats


def feature_vector(feat: dict[str, float], names: list[str]) -> list[float]:
    out = []
    for f in names:
        v = feat.get(f, 0.0)
        if not math.isfinite(v):
            v = 0.0
        out.append(float(v))
    return out


def fit_target(X: list[list[float]], y: list[float], names: list[str],
               mood_quantiles=(0.33, 0.75)) -> dict[str, Any]:
    means, sds, coef = fit_ols(X, y)
    preds = [predict_ols(row, means, sds, coef) for row in X]
    resids = [y[i] - preds[i] for i in range(len(y))]
    smear = mean([math.exp(max(-50.0, min(50.0, r))) for r in resids])
    if not (smear > 0 and math.isfinite(smear)):
        smear = 1.0
    ymean = mean(y)
    sse = sum(r * r for r in resids)
    sst = sum((v - ymean) ** 2 for v in y)
    r2 = 1.0 - sse / sst if sst > 0 else 0.0
    exp_pred = sorted(math.exp(max(-50.0, min(50.0, p))) * smear for p in preds)
    qs = list(mood_quantiles) if mood_quantiles else [0.33, 0.75]
    qlo = percentile(exp_pred, float(qs[0]))
    qhi = percentile(exp_pred, float(qs[1]) if len(qs) > 1 else 0.75)
    median = percentile(exp_pred, 0.5)
    return {
        "features": list(names),
        "means": [round(v, 10) for v in means],
        "sds": [round(v, 10) for v in sds],
        "coef": [round(v, 10) for v in coef],
        "intercept": round(coef[-1], 10) if coef else 0.0,
        "smear": round(smear, 10),
        "resid_var": round(variance(resids), 10),
        "resid_sd": round(stdev(resids), 10),
        "r2_train": round(r2, 8),
        "n_train": len(y),
        "mood_p_low_bps": round(qlo, 8),
        "mood_p_high_bps": round(qhi, 8),
        "pred_median_bps": round(median, 8),
    }


def fit_mr5b_precomputed(panel, wpref, prv2, warmup: int, max_lag: int,
                         mr_cfg: dict[str, Any], mood_quantiles=(0.33, 0.75),
                         keep_panel_intervals: int = 7600) -> dict[str, Any]:
    n = len(panel.key)
    J = int(mr_cfg.get("wavelet_levels", J_DEFAULT))
    W = int(mr_cfg.get("wavelet_window", W_DEFAULT))
    stride = int(mr_cfg.get("stride", STRIDE_DEFAULT))
    rows_X: list[list[float]] = []
    y1h: list[float] = []
    y1d: list[float] = []
    for t in range(warmup, n - 96, stride):
        feat = feature_row_at(panel, wpref, prv2, t, J, W)
        rows_X.append(feature_vector(feat, MR5B_FEATS))
        tgt1h = math.sqrt(max(0.0, prv2[t + 5] - prv2[t + 1]))
        tgt1d = math.sqrt(max(0.0, prv2[t + 97] - prv2[t + 1]))
        y1h.append(math.log(tgt1h + EPS))
        y1d.append(math.log(tgt1d + EPS))
    min_rows = int(mr_cfg.get("min_rows", 250))
    if len(rows_X) < min_rows:
        return {
            "ok": False,
            "error": f"insufficient rows after warmup: n_panel={n} warmup={warmup} rows={len(rows_X)} min={min_rows}",
            "n_panel": n, "warmup": warmup,
        }
    return {
        "ok": True,
        "version": 1,
        "features": list(MR5B_FEATS),
        "wavelet_levels": J,
        "wavelet_window": W,
        "stride": stride,
        "warmup": warmup,
        "max_lag": max_lag,
        "n_panel": n,
        "n_rows": len(rows_X),
        "targets": {
            "1h": fit_target(rows_X, y1h, MR5B_FEATS, mood_quantiles),
            "1d": fit_target(rows_X, y1d, MR5B_FEATS, mood_quantiles),
        },
        "recent_panel_keep": int(keep_panel_intervals),
    }


def calibrate_mr5b(panel, mr_cfg: dict[str, Any], mood_quantiles=(0.33, 0.75),
                   keep_panel_intervals: int = 7600) -> dict[str, Any]:
    n = len(panel.key)
    J = int(mr_cfg.get("wavelet_levels", J_DEFAULT))
    W = int(mr_cfg.get("wavelet_window", W_DEFAULT))
    if n < 200:
        return {"ok": False, "error": f"panel too short ({n} intervals)"}
    wpref, max_lag = WV.causal_modwt_prefix_sq(panel.ret15, J)
    warmup = min(max_lag + W + max(0, W - 1), n - 10)
    prv2 = [0.0] * (n + 1)
    acc = 0.0
    for i in range(n):
        v = panel.rv15[i]
        acc += v * v
        prv2[i + 1] = acc
    return fit_mr5b_precomputed(panel, wpref, prv2, warmup, max_lag,
                                mr_cfg, mood_quantiles, keep_panel_intervals)


def predict_expected_rv(model: dict[str, Any], feat: dict[str, float],
                        target: str = "1h") -> float:
    """Expected realized volatility (bps) for target '1h' or '1d'."""
    if not model or not model.get("ok"):
        return float("nan")
    tgt = model["targets"][target]
    row = feature_vector(feat, tgt["features"])
    pred_log = predict_ols(row, tgt["means"], tgt["sds"], tgt["coef"])
    val = math.exp(max(-50.0, min(50.0, pred_log))) * float(tgt.get("smear", 1.0))
    return val if math.isfinite(val) else float("nan")


def classify_mood(model: dict[str, Any], expected_1h_bps: float) -> str:
    if not model or not model.get("ok") or not math.isfinite(expected_1h_bps):
        return "N/A"
    tgt = model["targets"]["1h"]
    lo = float(tgt.get("mood_p_low_bps", 0.0))
    hi = float(tgt.get("mood_p_high_bps", 0.0))
    if expected_1h_bps <= lo:
        return "Calm"
    if expected_1h_bps >= hi:
        return "Stormy"
    return "Normal"
