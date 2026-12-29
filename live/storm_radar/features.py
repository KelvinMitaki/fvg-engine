"""CE-1/CE-2 causal event feature construction (live + calibration).

Matches scripts/research/ce1_build_features.py and ce2_build_features.py
definitions; includes an extra fam_swing indicator for own-history models.
"""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right
from datetime import date

from .mathstats import safe_div

EPS = 1e-8
WINDOWS = (5, 15, 60, 240)

BASELINE_FEATS = [
    "fam_daily", "fam_weekly", "fam_monthly",
    "kind_high", "kind_low", "kind_open", "kind_close",
    "side", "sess_london", "sess_ny", "tod_sin", "tod_cos",
    "log_r60", "depth_r60", "atr60_r60",
]
FINE_FEATS = []
COARSE_FEATS = []
for W in WINDOWS:
    names = [f"ctx_ret_{W}_r60", f"ctx_range_{W}_r60", f"ctx_pe_{W}"]
    if W in (5, 15):
        FINE_FEATS.extend(names)
    else:
        COARSE_FEATS.extend(names)
SEASONAL_FEATS = [
    "dow_mon", "dow_tue", "dow_wed", "dow_thu",
    "dom_sin", "dom_cos", "month_sin", "month_cos",
    "wom_sin", "wom_cos",
]
ECON_FEATS = [
    "ev_high_pre30", "ev_high_post30", "ev_high_pre60", "ev_high_post60",
    "ev_rel_high_pre60", "ev_rel_high_post60", "ev_high_count_60",
]
MARKET_FEATS = [
    "vol_expand_5_60", "vol_expand_15_240",
    "range_pos_60", "range_pos_240",
    "dist_fav_60_frac", "dist_fav_240_frac",
]
PEN_FEATS = [
    "log_delay_min", "pen_bar_range_atr", "pen_vol_ratio", "depth_atr1m",
    "depth_to_bar_range", "log_same_bar_levels", "log_events_15m",
]
CE1_FEATS = BASELINE_FEATS + SEASONAL_FEATS + ECON_FEATS + MARKET_FEATS + PEN_FEATS
CE2_ALL8E_FEATS = CE1_FEATS + [
    "lrv1", "lrv15", "lrv1h", "lrv1d",
    *[f"lw{j}" for j in range(1, 11)],
    "quad_sq_lrv1", "quad_sq_lrv15", "quad_sq_lrv1h", "quad_sq_lrv1d",
    "quad_lrv1_lrv15", "quad_lrv1_lrv1h", "quad_lrv1_lrv1d",
    "quad_lrv15_lrv1h", "quad_lrv15_lrv1d", "quad_lrv1h_lrv1d",
    "p_multi_vol", "p_single_1d",
]
# Own-history feature subset: CE-1 context without historical-calendar econ
# (EA only exports recent news) plus fam_swing and HAR4 + wavelet10.
OWN_HISTORY_FEATS = [
    "fam_daily", "fam_weekly", "fam_monthly", "fam_swing",
    "kind_high", "kind_low", "kind_open", "kind_close",
    "side", "sess_london", "sess_ny", "tod_sin", "tod_cos",
    "log_r60", "depth_r60", "atr60_r60",
    *FINE_FEATS, *COARSE_FEATS,
    *MARKET_FEATS, *PEN_FEATS,
    "lrv1", "lrv15", "lrv1h", "lrv1d",
    *[f"lw{j}" for j in range(1, 11)],
]


def level_family_flags(level_type: str) -> dict[str, float]:
    lt = level_type
    return {
        "fam_daily": 1.0 if ("day" in lt or lt.startswith("rth_")) else 0.0,
        "fam_weekly": 1.0 if "week" in lt else 0.0,
        "fam_monthly": 1.0 if "month" in lt else 0.0,
        "fam_swing": 1.0 if "swing" in lt else 0.0,
        "kind_high": 1.0 if lt.endswith("_high") else 0.0,
        "kind_low": 1.0 if lt.endswith("_low") else 0.0,
        "kind_open": 1.0 if "open" in lt else 0.0,
        "kind_close": 1.0 if "close" in lt else 0.0,
    }


def _range_hl(highs, lows, a: int, b: int) -> tuple[float, float]:
    if b <= a:
        return 0.0, 0.0
    hi = highs[a]
    lo = lows[a]
    for j in range(a + 1, b):
        v = highs[j]
        if v > hi:
            hi = v
        v = lows[j]
        if v < lo:
            lo = v
    return hi, lo


def build_event_features(keys, highs, lows, closes, vols, idx: int,
                         level_type: str, side: int, level_price: float,
                         avail_key: int, panel_feat: dict | None,
                         news_index=None, currencies: list[str] | None = None,
                         same_count: int = 1, win15_count: int = 1,
                         prefixes: dict | None = None) -> dict[str, float]:
    """Build all CE-1/CE-2/own-history features at event bar index `idx`."""
    i = int(idx)
    key = int(keys[i])
    p0 = float(closes[i])
    d0 = 1 if side > 0 else -1
    lt = level_type
    flags = level_family_flags(lt)
    minute = key % 1440
    if minute >= 1020 or minute < 60:
        sess = "asia"
    elif minute < 480:
        sess = "london"
    else:
        sess = "ny"
    tod_ang = 2.0 * math.pi * minute / 1440.0

    # R60 pre-event 60-minute high-low range in bps
    r60 = 0.0
    a60_price = 0.0
    hi60 = lo60 = p0
    if i >= 60:
        hi60, lo60 = _range_hl(highs, lows, i - 59, i + 1)
        r60 = safe_div((hi60 - lo60) / p0 * 1e4, 1.0, 0.0)
        if prefixes is not None and "pr" in prefixes:
            pr = prefixes["pr"]
            a60_price = (pr[i + 1] - pr[i + 1 - 60]) / 60.0
        else:
            s = 0.0
            for j in range(i - 59, i + 1):
                s += highs[j] - lows[j]
            a60_price = s / 60.0
    r60_eff = max(r60, 0.5)
    atr60_bps = safe_div(a60_price / p0 * 1e4, 1.0, 0.0)
    depth_price = d0 * (p0 - level_price)
    depth_bps = depth_price / p0 * 1e4 if p0 > 0 else 0.0
    depth_atr = safe_div(depth_price, a60_price, 0.0)

    feats: dict[str, float] = dict(flags)
    feats.update({
        "side": float(d0),
        "sess_london": 1.0 if sess == "london" else 0.0,
        "sess_ny": 1.0 if sess == "ny" else 0.0,
        "tod_sin": math.sin(tod_ang), "tod_cos": math.cos(tod_ang),
        "log_r60": math.log(r60_eff),
        "depth_r60": depth_bps / r60_eff,
        "atr60_r60": atr60_bps / r60_eff,
    })

    # context windows
    ctx_ranges: dict[int, float] = {}
    for W in WINDOWS:
        if i < W:
            feats[f"ctx_ret_{W}_r60"] = 0.0
            feats[f"ctx_range_{W}_r60"] = 0.0
            feats[f"ctx_pe_{W}"] = 0.0
            ctx_ranges[W] = 0.0
            continue
        raw_ret = (p0 - closes[i - W]) / p0 * 1e4
        hiW, loW = _range_hl(highs, lows, i - W + 1, i + 1)
        rng = (hiW - loW) / p0 * 1e4
        if prefixes is not None and "pab" in prefixes:
            pab = prefixes["pab"]
            ps = pab[i] - pab[i - W]
        else:
            ps = 0.0
            prev = closes[i - W]
            for j in range(i - W + 1, i + 1):
                cj = closes[j]
                ps += abs(cj - prev)
                prev = cj
        pe = safe_div(abs(p0 - closes[i - W]), ps, 0.0)
        cr = rng / r60_eff
        feats[f"ctx_ret_{W}_r60"] = d0 * raw_ret / r60_eff
        feats[f"ctx_range_{W}_r60"] = cr
        feats[f"ctx_pe_{W}"] = pe
        ctx_ranges[W] = cr

    # seasonal
    dord = key // 1440
    dt = date.fromordinal(dord)
    wd = dt.weekday()
    dom = dt.day
    month = dt.month
    wom = (dom - 1) // 7 + 1
    feats.update({
        "dow_mon": 1.0 if wd == 0 else 0.0,
        "dow_tue": 1.0 if wd == 1 else 0.0,
        "dow_wed": 1.0 if wd == 2 else 0.0,
        "dow_thu": 1.0 if wd == 3 else 0.0,
        "dom_sin": math.sin(2 * math.pi * (dom - 1) / 31.0),
        "dom_cos": math.cos(2 * math.pi * (dom - 1) / 31.0),
        "month_sin": math.sin(2 * math.pi * (month - 1) / 12.0),
        "month_cos": math.cos(2 * math.pi * (month - 1) / 12.0),
        "wom_sin": math.sin(2 * math.pi * (wom - 1) / 5.0),
        "wom_cos": math.cos(2 * math.pi * (wom - 1) / 5.0),
    })

    # economic calendar windows around decision close (event_key + 1)
    tdec = key + 1
    if news_index is not None:
        feats.update(news_index.econ_features(tdec, currencies or []))
    else:
        for f in ECON_FEATS:
            feats[f] = 0.0

    # market condition features
    r60r = ctx_ranges.get(60, 0.0)
    r240r = ctx_ranges.get(240, 0.0)
    feats["vol_expand_5_60"] = safe_div(ctx_ranges.get(5, 0.0), r60r, 0.0) if r60r > 1e-6 else 0.0
    feats["vol_expand_15_240"] = safe_div(ctx_ranges.get(15, 0.0), r240r, 0.0) if r240r > 1e-6 else 0.0
    if i >= 240:
        hi60_2, lo60_2 = _range_hl(highs, lows, i - 59, i + 1)
        hi240, lo240 = _range_hl(highs, lows, i - 239, i + 1)
        rng60 = hi60_2 - lo60_2
        rng240 = hi240 - lo240
        feats["range_pos_60"] = (p0 - lo60_2) / rng60 if rng60 > 0 else 0.5
        feats["range_pos_240"] = (p0 - lo240) / rng240 if rng240 > 0 else 0.5
        feats["dist_fav_60_frac"] = ((hi60_2 - p0) / rng60 if d0 > 0 else (p0 - lo60_2) / rng60) if rng60 > 0 else 0.5
        feats["dist_fav_240_frac"] = ((hi240 - p0) / rng240 if d0 > 0 else (p0 - lo240) / rng240) if rng240 > 0 else 0.5
    else:
        feats["range_pos_60"] = 0.5
        feats["range_pos_240"] = 0.5
        feats["dist_fav_60_frac"] = 0.5
        feats["dist_fav_240_frac"] = 0.5

    # penetration / confluence
    delay = max(0, key - int(avail_key))
    pen_range_atr = safe_div(highs[i] - lows[i], a60_price, 0.0)
    if i >= 60:
        if prefixes is not None and "pv" in prefixes:
            pv = prefixes["pv"]
            vol_mean = (pv[i + 1] - pv[i + 1 - 60]) / 60.0
        else:
            vol_mean = sum(vols[j] for j in range(i - 59, i + 1)) / 60.0
        pen_vol_ratio = vols[i] / (vol_mean + 1e-9)
    else:
        pen_vol_ratio = 0.0
    feats.update({
        "log_delay_min": math.log1p(max(0, delay)),
        "pen_bar_range_atr": pen_range_atr,
        "pen_vol_ratio": pen_vol_ratio,
        "depth_atr1m": depth_atr,
        "depth_to_bar_range": safe_div(depth_atr, pen_range_atr, 0.0) if pen_range_atr > 1e-9 else 0.0,
        "log_same_bar_levels": math.log1p(max(0, int(same_count) - 1)),
        "log_events_15m": math.log1p(max(0, int(win15_count) - 1)),
    })

    # volatility panel features (HAR4 + wavelet + quad + optional HMM)
    if panel_feat:
        for f in ("lrv1", "lrv15", "lrv1h", "lrv1d",
                  *[f"lw{j}" for j in range(1, 11)],
                  "quad_sq_lrv1", "quad_sq_lrv15", "quad_sq_lrv1h", "quad_sq_lrv1d",
                  "quad_lrv1_lrv15", "quad_lrv1_lrv1h", "quad_lrv1_lrv1d",
                  "quad_lrv15_lrv1h", "quad_lrv15_lrv1d", "quad_lrv1h_lrv1d",
                  "p_multi_vol", "p_single_1d"):
            feats[f] = float(panel_feat.get(f, 0.0))
    else:
        for f in ("lrv1", "lrv15", "lrv1h", "lrv1d",
                  *[f"lw{j}" for j in range(1, 11)],
                  "quad_sq_lrv1", "quad_sq_lrv15", "quad_sq_lrv1h", "quad_sq_lrv1d",
                  "quad_lrv1_lrv15", "quad_lrv1_lrv1h", "quad_lrv1_lrv1d",
                  "quad_lrv15_lrv1h", "quad_lrv15_lrv1d", "quad_lrv1h_lrv1d",
                  "p_multi_vol", "p_single_1d"):
            feats[f] = 0.0

    for k, v in list(feats.items()):
        if not math.isfinite(v):
            feats[k] = 0.0
    return feats


def feature_vector(feats: dict[str, float], names: list[str]) -> list[float]:
    return [float(feats.get(n, 0.0)) for n in names]
