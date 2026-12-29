"""Frozen FX CE-2 reversal-risk scoring and HMM feature helpers."""
from __future__ import annotations

import json
import math
from bisect import bisect_right
from pathlib import Path
from typing import Any

from . import hmm as HMM
from .mathstats import apply_platt, predict_ols, sigmoid
from .mr5b import feature_row_at, quad_values


def load_frozen_ce2(path: Path, model_name: str = "CE2_M1_ce1_all8e") -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        m = obj.get("models", {}).get(model_name)
        if not isinstance(m, dict):
            return None
        n = len(m["features"])
        coef = list(m["coef"])
        m = dict(m)
        m["coef_features"] = coef[:n]
        m["intercept"] = float(m.get("intercept", coef[n] if len(coef) > n else 0.0))
        m["model_name"] = model_name
        return m
    except Exception:
        return None


def raw_frozen_ce2_score(model: dict[str, Any], feats: dict[str, float]) -> float:
    """Raw (unclipped) linear-probability score from the frozen FX CE-2 model."""
    names = model["features"]
    means = model["means"]
    sds = model["sds"]
    coef = model["coef_features"]
    s = float(model.get("intercept", 0.0))
    for j, f in enumerate(names):
        v = float(feats.get(f, 0.0))
        if not math.isfinite(v):
            v = 0.0
        sd = sds[j] if j < len(sds) and sds[j] else 1.0
        s += coef[j] * (v - means[j]) / sd
    return s


def _calibrate_prob(raw: float, cal: dict[str, Any] | None) -> float:
    if isinstance(cal, dict) and cal.get("method") == "platt":
        a = float(cal.get("a", 0.0))
        b = float(cal.get("b", 1.0))
        return apply_platt(raw, a, b)
    return max(0.0, min(1.0, raw))


def score_frozen_ce2(model: dict[str, Any], feats: dict[str, float]) -> float:
    raw = raw_frozen_ce2_score(model, feats)
    return _calibrate_prob(raw, model.get("calibration"))


def score_own_history(model: dict[str, Any], feats: dict[str, float]) -> float:
    names = model["features"]
    vec = [float(feats.get(f, 0.0)) for f in names]
    raw = predict_ols(vec, model["means"], model["sds"], model["coef"])
    return _calibrate_prob(raw, model.get("calibration"))


def risk_label(p: float, base_rate: float | None = None, band: float | None = None,
               low: float = 0.40, high: float = 0.78) -> dict[str, Any]:
    lo = max(0.0, min(1.0, float(low)))
    hi = max(lo + 1e-6, min(1.0, float(high)))
    if p < lo:
        label = "Low"
    elif p >= hi:
        label = "High"
    else:
        label = "Medium"
    return {"label": label, "low_threshold": round(lo, 4),
            "high_threshold": round(hi, 4)}


def load_hmm_artifact(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _hhmm_posts_from_grid(x_by_field: dict[str, list[float]], fields: list[str],
                          params: dict[str, Any], scaling: dict[str, list[float]],
                          seq_z: list[list[float]]) -> list[list[float]]:
    return HMM.hmm_filter(seq_z, params)


def compute_hmm_on_slice(panel_slice, wpref, prv2, first_global_index: int,
                         warmup: int, stride: int, artifact: dict[str, Any] | None,
                         symbol: str, J: int = 10, W: int = 96):
    """Return (per_interval_posters, grid_debug_info).

    per_interval_posters: two lists (p_multi_vol, p_single_1d) aligned with
    panel_slice indices; defaults 0.5 where a grid row has not occurred yet.
    """
    n = len(panel_slice.key)
    p_multi = [0.5] * n
    p_single = [0.5] * n
    if not artifact:
        return p_multi, p_single, {"ok": False, "reason": "hmm artifact missing"}
    scaling = artifact.get("feature_scaling", {}).get(symbol)
    if not scaling:
        return p_multi, p_single, {"ok": False, "reason": f"no scaling for {symbol}"}
    grid_indices = []
    feats_at_grid = []
    for i in range(n):
        gt = first_global_index + i
        if gt >= warmup and (gt - warmup) % stride == 0:
            f = feature_row_at(panel_slice, wpref, prv2, i, J, W)
            grid_indices.append(i)
            feats_at_grid.append(f)
    models = artifact.get("models", {})
    posts_by_model: dict[str, list[list[float]]] = {}
    for mname in ("multi_vol", "single_1d"):
        params = models.get(mname)
        if not params:
            continue
        fields = params["fields"]
        seq = []
        for f in feats_at_grid:
            zrow = []
            for field in fields:
                mu, sd = scaling.get(field, [0.0, 1.0])
                zrow.append((f.get(field, 0.0) - mu) / (sd if sd else 1.0))
            seq.append(zrow)
        posts = HMM.hmm_filter(seq, params) if seq else []
        posts_by_model[mname] = posts
    # forward-fill posteriors to every interval by latest grid row <= i
    if grid_indices:
        gi = 0
        cur_multi = 0.5
        cur_single = 0.5
        for i in range(n):
            while gi < len(grid_indices) and grid_indices[gi] <= i:
                pm = posts_by_model.get("multi_vol")
                ps = posts_by_model.get("single_1d")
                if pm and gi < len(pm):
                    cur_multi = pm[gi][1]
                if ps and gi < len(ps):
                    cur_single = ps[gi][1]
                gi += 1
            p_multi[i] = cur_multi
            p_single[i] = cur_single
    return p_multi, p_single, {"ok": True, "grid_rows": len(grid_indices)}


def panel_feature_for_event(panel, wpref, prv2, p_multi, p_single, idx: int,
                            J: int = 10, W: int = 96) -> dict[str, float]:
    f = feature_row_at(panel, wpref, prv2, idx, J, W)
    f["p_multi_vol"] = float(p_multi[idx]) if idx < len(p_multi) else 0.5
    f["p_single_1d"] = float(p_single[idx]) if idx < len(p_single) else 0.5
    return f
