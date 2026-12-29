"""Own-history reversal-risk calibration for non-FX symbols.

Replays the same RL-1-style reference-level crossing definitions over the
broker's MT5 M1 history, extracts causal CE-1/CE-2-style features, labels
primary reversal R60_1.0 within 240 M1 bars, and fits a standardized OLS
linear-probability model (ridge) per symbol. Used for NAS100, US30, US500,
US2000, SpotCrude, XAUUSD, XAGUSD, XPTUSD.
"""
from __future__ import annotations

import math
from array import array
from bisect import bisect_left, bisect_right
from datetime import date
from typing import Any

from . import wavelet as WV
from .bars import build_m15_from_arrays, detect_swings
from .features import OWN_HISTORY_FEATS, build_event_features, feature_vector
from .mathstats import (
    apply_platt,
    auc_score,
    brier,
    clip,
    fit_ols,
    fit_platt,
    logloss,
    predict_ols,
)
from .mr5b import feature_row_at

BLOCK = 64


def _stats_update(st, h, l, o, c, idx, key):
    if st is None:
        return [h, l, o, c, 1, idx, idx, key, key]
    if h > st[0]:
        st[0] = h
    if l < st[1]:
        st[1] = l
    st[3] = c
    st[4] += 1
    st[6] = idx
    st[8] = key
    return st


def _find_first_cross(level, side, start_idx, end_idx, keys, closes, bmax, bmin):
    if start_idx >= end_idx:
        return None
    n = len(keys)
    if side == 1:
        b = start_idx // BLOCK
        lastb = (end_idx - 1) // BLOCK
        while b <= lastb:
            if bmax[b] > level:
                lo = max(start_idx, b * BLOCK)
                hi = min(end_idx, (b + 1) * BLOCK)
                prev = closes[lo - 1] if lo > 0 else -1e300
                for j in range(lo, hi):
                    cj = closes[j]
                    if cj > level and prev <= level:
                        return j
                    prev = cj
            b += 1
    else:
        b = start_idx // BLOCK
        lastb = (end_idx - 1) // BLOCK
        while b <= lastb:
            if bmin[b] < level:
                lo = max(start_idx, b * BLOCK)
                hi = min(end_idx, (b + 1) * BLOCK)
                prev = closes[lo - 1] if lo > 0 else 1e300
                for j in range(lo, hi):
                    cj = closes[j]
                    if cj < level and prev >= level:
                        return j
                    prev = cj
            b += 1
    return None


def generate_historical_events(m1, symbol_class: str, levels_cfg: dict[str, Any]):
    """Generate RL-1-style first-crossing events over full M1 history."""
    keys = m1.keys
    highs = m1.h
    lows = m1.l
    opens = m1.o
    closes = m1.c
    vols = m1.vol
    n = len(keys)
    if n < 1000:
        return [], {}
    # stats maps
    sess_stats: dict[tuple[str, int], list] = {}
    day_stats: dict[int, list] = {}
    week_stats: dict[int, list] = {}
    month_stats: dict[tuple[int, int], list] = {}
    rth_stats: dict[int, list] = {}
    rth_start = 570
    rth_end = 960
    wd_cache: dict[int, int] = {}
    ym_cache: dict[int, tuple[int, int]] = {}
    is_index = symbol_class == "index"
    for i in range(n):
        key = int(keys[i])
        day_ord = key // 1440
        minute = key % 1440
        h = highs[i]; l = lows[i]; o = opens[i]; c = closes[i]
        if minute >= 1020:
            sdate = day_ord + 1
            sess = "asia"
        elif minute < 60:
            sdate = day_ord
            sess = "asia"
        elif minute < 480:
            sdate = day_ord
            sess = "london"
        else:
            sdate = day_ord
            sess = "ny"
        wk = wd_cache.get(sdate)
        if wk is None:
            wk = date.fromordinal(sdate).weekday()
            wd_cache[sdate] = wk
        wstart = sdate - wk
        ym = ym_cache.get(sdate)
        if ym is None:
            dt = date.fromordinal(sdate)
            ym = (dt.year, dt.month)
            ym_cache[sdate] = ym
        sk = (sess, sdate)
        sess_stats[sk] = _stats_update(sess_stats.get(sk), h, l, o, c, i, key)
        day_stats[sdate] = _stats_update(day_stats.get(sdate), h, l, o, c, i, key)
        week_stats[wstart] = _stats_update(week_stats.get(wstart), h, l, o, c, i, key)
        month_stats[ym] = _stats_update(month_stats.get(ym), h, l, o, c, i, key)
        if is_index and rth_start <= minute < rth_end:
            rth_stats[day_ord] = _stats_update(rth_stats.get(day_ord), h, l, o, c, i, key)

    # block extrema of closes
    nb = (n + BLOCK - 1) // BLOCK
    bmax = [-1e300] * nb
    bmin = [1e300] * nb
    for i in range(n):
        b = i // BLOCK
        c = closes[i]
        if c > bmax[b]:
            bmax[b] = c
        if c < bmin[b]:
            bmin[b] = c

    events: list[dict[str, Any]] = []
    seq = 0

    def add_event(level_type, value, side, start_key, end_key, avail_key):
        nonlocal seq
        if value is None or not (value > 0):
            return
        si = bisect_left(keys, start_key)
        ei = bisect_left(keys, end_key)
        if si >= ei:
            return
        j = _find_first_cross(value, side, si, ei, keys, closes, bmax, bmin)
        if j is None or j < 300:
            return
        seq += 1
        events.append({
            "id": seq,
            "level_type": level_type,
            "side": side,
            "price": float(value),
            "avail_key": int(avail_key),
            "key": int(keys[j]),
            "idx": int(j),
        })

    min_sess = int(levels_cfg.get("min_session_bars", 30))
    min_day = int(levels_cfg.get("min_day_bars", 200))
    min_week = int(levels_cfg.get("min_week_bars", 500))
    min_month = int(levels_cfg.get("min_month_bars", 1000))

    # session levels
    for (sess, sdate), st in sess_stats.items():
        if st[4] < min_sess:
            continue
        hi, lo, op, cl, cnt, fi, li, fk, lk = st
        if sess == "asia":
            start_key = sdate * 1440 + 60
            end_key = sdate * 1440 + 1020
            avail = start_key
        elif sess == "london":
            start_key = sdate * 1440 + 480
            end_key = (sdate + 1) * 1440 + 60
            avail = start_key
        else:
            start_key = sdate * 1440 + 1020
            end_key = (sdate + 1) * 1440 + 480
            avail = start_key
        add_event(f"{sess}_high", hi, 1, start_key, end_key, avail)
        add_event(f"{sess}_low", lo, -1, start_key, end_key, avail)

    # daily levels
    day_keys = sorted(day_stats)
    for di, D in enumerate(day_keys):
        st = day_stats[D]
        if st[4] < min_day:
            continue
        hi, lo, op, cl, cnt, fi, li, fk, lk = st
        start_key = (D - 1) * 1440 + 1020
        end_key = D * 1440 + 1020
        if di > 0:
            pD = day_keys[di - 1]
            pst = day_stats[pD]
            if pst[4] >= min_day and D - pD <= 7:
                p_hi, p_lo, p_op, p_cl = pst[0], pst[1], pst[2], pst[3]
                add_event("prev_day_high", p_hi, 1, start_key, end_key, start_key)
                add_event("prev_day_low", p_lo, -1, start_key, end_key, start_key)
                add_event("prev_day_open", p_op, 1, start_key, end_key, start_key)
                add_event("prev_day_open", p_op, -1, start_key, end_key, start_key)
                add_event("prev_day_close", p_cl, 1, start_key, end_key, start_key)
                add_event("prev_day_close", p_cl, -1, start_key, end_key, start_key)
        add_event("day_open", op, 1, fk + 1, end_key, fk)
        add_event("day_open", op, -1, fk + 1, end_key, fk)

    # weekly levels
    for wstart, st in week_stats.items():
        if st[4] < min_week:
            continue
        hi, lo, op, cl, cnt, fi, li, fk, lk = st
        start_key = (wstart - 1) * 1440 + 1020
        end_key = (wstart + 4) * 1440 + 1020
        prev = week_stats.get(wstart - 7)
        if prev is not None and prev[4] >= min_week:
            p_hi, p_lo, p_cl = prev[0], prev[1], prev[3]
            add_event("prev_week_high", p_hi, 1, start_key, end_key, start_key)
            add_event("prev_week_low", p_lo, -1, start_key, end_key, start_key)
            add_event("prev_week_close", p_cl, 1, start_key, end_key, start_key)
            add_event("prev_week_close", p_cl, -1, start_key, end_key, start_key)
        add_event("week_open", op, 1, fk + 1, end_key, fk)
        add_event("week_open", op, -1, fk + 1, end_key, fk)

    # monthly levels
    for (yy, mm), st in month_stats.items():
        if st[4] < min_month:
            continue
        hi, lo, op, cl, cnt, fi, li, fk, lk = st
        start_key = fk
        end_key = lk + 1
        py, pm = (yy - 1, 12) if mm == 1 else (yy, mm - 1)
        prev = month_stats.get((py, pm))
        if prev is not None and prev[4] >= min_month:
            p_hi, p_lo, p_cl = prev[0], prev[1], prev[3]
            add_event("prev_month_high", p_hi, 1, start_key, end_key, start_key)
            add_event("prev_month_low", p_lo, -1, start_key, end_key, start_key)
            add_event("prev_month_close", p_cl, 1, start_key, end_key, start_key)
            add_event("prev_month_close", p_cl, -1, start_key, end_key, start_key)
        add_event("month_open", op, 1, fk + 1, end_key, fk)
        add_event("month_open", op, -1, fk + 1, end_key, fk)

    # index RTH open levels
    if is_index:
        for D, st in rth_stats.items():
            if st[4] < 30:
                continue
            op = st[2]
            fk = st[7]
            start_key = fk + 1
            end_key = D * 1440 + 1020
            add_event("rth_open", op, 1, start_key, end_key, fk)
            add_event("rth_open", op, -1, start_key, end_key, fk)

    events.sort(key=lambda e: (e["key"], e["id"]))
    return events, {
        "sess_stats": len(sess_stats),
        "day_stats": len(day_stats),
        "week_stats": len(week_stats),
        "month_stats": len(month_stats),
        "rth_stats": len(rth_stats),
    }


def build_event_dataset(m1, panel, wpref, prv2, warmup: int, events: list[dict],
                        J: int, W: int, min_panel_index: int | None = None):
    """Compute feature rows + reversal labels for historical events."""
    keys = m1.keys
    highs = m1.h
    lows = m1.l
    closes = m1.c
    vols = m1.vol
    n = len(keys)
    if min_panel_index is None:
        min_panel_index = warmup
    # valid path endpoint before >240m gap
    valid_end = array("i", [0]) * n
    if n > 0:
        valid_end[n - 1] = n - 1
        for i in range(n - 2, -1, -1):
            if int(keys[i + 1]) - int(keys[i]) > 240:
                valid_end[i] = i
            else:
                valid_end[i] = valid_end[i + 1]
    # prefix arrays
    pr = [0.0] * (n + 1)
    pv = [0.0] * (n + 1)
    pab = [0.0] * n
    ar = 0.0
    av = 0.0
    for i in range(n):
        ar += highs[i] - lows[i]
        av += vols[i]
        pr[i + 1] = ar
        pv[i + 1] = av
        if i > 0:
            pab[i] = pab[i - 1] + abs(closes[i] - closes[i - 1])
    prefixes = {"pr": pr, "pab": pab, "pv": pv}
    event_keys = sorted(int(e["key"]) for e in events)
    X = []
    y = []
    meta = []
    for ev in events:
        j = int(ev["idx"])
        if j < 300:
            continue
        if valid_end[j] - j < 240:
            continue
        key = int(keys[j])
        # panel interval lookup (latest completed 15m close <= event close)
        limit = ((key + 1) // 15) * 15 - 15
        p = bisect_right(panel.key, limit) - 1
        if p < min_panel_index or p < W:
            continue
        pf = feature_row_at(panel, wpref, prv2, p, J, W)
        pf["p_multi_vol"] = 0.5
        pf["p_single_1d"] = 0.5
        same = bisect_right(event_keys, key) - bisect_left(event_keys, key)
        win15 = bisect_right(event_keys, key) - bisect_left(event_keys, key - 15)
        feats = build_event_features(
            keys, highs, lows, closes, vols, j,
            ev["level_type"], int(ev["side"]), float(ev["price"]),
            int(ev["avail_key"]), pf, news_index=None, currencies=[],
            same_count=same, win15_count=win15, prefixes=prefixes,
        )
        xrow = feature_vector(feats, OWN_HISTORY_FEATS)
        # label primary reversal R60_1.0 within 240m
        p0 = float(closes[j])
        if not (p0 > 0):
            continue
        hi60, lo60 = 0.0, 0.0
        # r60 from context helper; recompute directly
        hi = highs[j]
        lo = lows[j]
        for t in range(j - 59, j + 1):
            hv = highs[t]
            if hv > hi:
                hi = hv
            lv = lows[t]
            if lv < lo:
                lo = lv
        hi60, lo60 = hi, lo
        r60 = (hi60 - lo60) / p0 * 1e4
        r60_eff = max(r60, 0.5)
        d0 = 1 if int(ev["side"]) > 0 else -1
        ext = p0
        yy = 0
        for k in range(1, 241):
            c = closes[j + k]
            if d0 * (c - ext) > 0:
                ext = c
            else:
                adv = -d0 * (c - ext) / p0 * 1e4
                if adv >= r60_eff:
                    yy = 1
                    break
        X.append(xrow)
        y.append(yy)
        meta.append({"key": key, "level_type": ev["level_type"]})
    return X, y, meta


def fit_own_history_model(X: list[list[float]], y: list[int],
                          cfg: dict[str, Any], symbol: str,
                          date_range: tuple[str, str]) -> dict[str, Any]:
    ridge = float(cfg.get("ridge", 0.02))
    min_events = int(cfg.get("min_events", 300))
    min_train = int(cfg.get("min_train_events", 150))
    val_frac = float(cfg.get("val_fraction", 0.30))
    n = len(X)
    if n < min_events:
        return {"ok": False, "reason": f"insufficient events n={n} min={min_events}",
                "n_events": n, "features": list(OWN_HISTORY_FEATS)}
    n_val = max(1, int(n * val_frac))
    n_train = n - n_val
    if n_train < min_train:
        return {"ok": False, "reason": f"insufficient train events n_train={n_train}",
                "n_events": n, "features": list(OWN_HISTORY_FEATS)}
    Xtr, ytr = X[:n_train], y[:n_train]
    Xva, yva = X[n_train:], y[n_train:]
    means, sds, coef = fit_ols(Xtr, ytr, ridge=ridge)
    preds_va_raw = [predict_ols(row, means, sds, coef) for row in Xva]
    preds_va = [clip(v, 0.0, 1.0) for v in preds_va_raw]
    auc = auc_score(yva, preds_va)
    brier_val = brier(yva, preds_va)
    base_va = sum(yva) / max(1, len(yva))
    # chronological out-of-fold raw scores for honest Platt probability calibration
    n_folds = 4
    oof_s: list[float] = []
    oof_y: list[int] = []
    for k in range(1, n_folds):
        tr_end = int(n * k / n_folds)
        te_end = int(n * (k + 1) / n_folds)
        if tr_end < 100 or te_end <= tr_end:
            continue
        mk, sk, ck = fit_ols(X[:tr_end], y[:tr_end], ridge=ridge)
        for i in range(tr_end, te_end):
            oof_s.append(predict_ols(X[i], mk, sk, ck))
            oof_y.append(y[i])
    calibration = None
    oof_metrics: dict[str, Any] = {}
    if len(oof_s) >= 100:
        a_cal, b_cal = fit_platt(oof_s, oof_y)
        if math.isfinite(a_cal) and math.isfinite(b_cal) and b_cal > 0:
            raw_oof = [clip(v, 0.0, 1.0) for v in oof_s]
            cal_oof = [apply_platt(v, a_cal, b_cal) for v in oof_s]
            calibration = {
                "method": "platt",
                "scheme": "chronological_oof_4fold",
                "a": round(a_cal, 8),
                "b": round(b_cal, 8),
                "n_oof": len(oof_s),
            }
            oof_metrics = {
                "auc_oof": round(auc_score(oof_y, raw_oof), 6),
                "brier_oof_raw": round(brier(oof_y, raw_oof), 6),
                "brier_oof_calibrated": round(brier(oof_y, cal_oof), 6),
                "logloss_oof_raw": round(logloss(oof_y, raw_oof), 6),
                "logloss_oof_calibrated": round(logloss(oof_y, cal_oof), 6),
                "oof_base_rate": round(sum(oof_y) / len(oof_y), 6),
                "oof_mean_calibrated": round(sum(cal_oof) / len(cal_oof), 6),
            }
    # final fit on all events
    means2, sds2, coef2 = fit_ols(X, y, ridge=ridge)
    base = sum(y) / n
    preds_train = [clip(predict_ols(row, means2, sds2, coef2), 0.0, 1.0) for row in X]
    train_auc = auc_score(y, preds_train)
    model = {
        "ok": True,
        "version": 2,
        "symbol": symbol,
        "method": "OLS linear-probability (standardized, ridge) + Platt calibration",
        "features": list(OWN_HISTORY_FEATS),
        "means": [round(v, 10) for v in means2],
        "sds": [round(v, 10) for v in sds2],
        "coef": [round(v, 10) for v in coef2],
        "intercept": round(coef2[-1], 10) if coef2 else 0.0,
        "ridge": ridge,
        "n_events": n,
        "n_train_val_split": n_train,
        "n_val": n_val,
        "base_rate": round(base, 6),
        "val_base_rate": round(base_va, 6),
        "auc_val": round(auc, 6),
        "brier_val": round(brier_val, 6),
        "auc_train": round(train_auc, 6),
        "calibration": calibration,
        "calibration_metrics": oof_metrics,
        "train_period": list(date_range),
        "provenance": "own-history MT5 M1 calibration (RL-1 level definitions, 240m R60_1.0 reversal; Platt-calibrated probabilities)",
    }
    return model


def calibrate_own_history(m1, panel, wpref, prv2, warmup: int, cfg: dict[str, Any],
                          levels_cfg: dict[str, Any], symbol: str,
                          symbol_class: str, date_range: tuple[str, str],
                          J: int = 10, W: int = 96) -> dict[str, Any]:
    events, stats = generate_historical_events(m1, symbol_class, levels_cfg)
    min_panel_index = int(cfg.get("min_panel_index", warmup))
    X, y, meta = build_event_dataset(m1, panel, wpref, prv2, warmup, events,
                                     J, W, min_panel_index=min_panel_index)
    model = fit_own_history_model(X, y, cfg, symbol, date_range)
    model["event_gen_stats"] = stats
    model["n_events_total"] = len(events)
    model["n_events_used"] = len(X)
    return model
