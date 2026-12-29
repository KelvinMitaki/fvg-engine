"""Practical extras: cost/range, exhaustion, confluence, USD strength, sizing."""
from __future__ import annotations

import math
from bisect import bisect_left
from typing import Any

from .mathstats import safe_div


def _num(v, default=0.0):
    try:
        x = float(v)
        return x if math.isfinite(x) else default
    except Exception:
        return default


def guard_spec(sym_cfg, spec: dict[str, Any] | None,
               quote: dict[str, Any] | None, cfg) -> dict[str, Any]:
    warnings: list[str] = []
    critical: list[str] = []
    found = bool(spec and spec.get("found"))
    if not found:
        critical.append("symbol not found in feed")
        spec = spec or {}
    broker = str(spec.get("broker_symbol") or sym_cfg.broker)
    aliases_lower = {a.lower() for a in sym_cfg.aliases}
    if broker.lower() not in aliases_lower and spec.get("found"):
        warnings.append(f"broker symbol '{broker}' not in configured alias list")
    digits = int(spec.get("digits") or 0)
    point = _num(spec.get("point"))
    tick_size = _num(spec.get("tick_size"))
    tick_value = _num(spec.get("tick_value"))
    vol_min = _num(spec.get("volume_min"))
    vol_step = _num(spec.get("volume_step"))
    trade_mode = int(spec.get("trade_mode") if spec.get("trade_mode") is not None else -1)
    if point <= 0:
        critical.append("point <= 0")
    if tick_size <= 0:
        critical.append("tick_size <= 0")
    if tick_value <= 0:
        critical.append("tick_value <= 0 (cannot size risk)")
    if vol_min <= 0:
        critical.append("volume_min <= 0")
    if vol_step <= 0:
        warnings.append("volume_step <= 0")
    if trade_mode != 4 and spec.get("found"):
        warnings.append(f"trade_mode={trade_mode} (not FULL=4)")
    if sym_cfg.cls == "fx" and point > 0.01:
        warnings.append(f"FX point unexpectedly large ({point})")
    bid = _num((quote or {}).get("bid"))
    ask = _num((quote or {}).get("ask"))
    if bid <= 0 or ask <= 0 or ask < bid:
        warnings.append("quote missing/invalid bid/ask")
    elif ask - bid <= 0:
        warnings.append("zero live spread")
    return {
        "ok": len(critical) == 0,
        "critical": critical,
        "warnings": warnings,
        "broker_symbol": broker,
        "logical": sym_cfg.logical,
        "class": sym_cfg.cls,
        "digits": digits,
        "point": point,
        "tick_size": tick_size,
        "tick_value": tick_value,
        "tick_value_profit": _num(spec.get("tick_value_profit")),
        "contract_size": _num(spec.get("contract_size")),
        "volume_min": vol_min,
        "volume_max": _num(spec.get("volume_max")),
        "volume_step": vol_step,
        "stops_level": int(_num(spec.get("stops_level"))),
        "freeze_level": int(_num(spec.get("freeze_level"))),
        "trade_mode": trade_mode,
        "currency_base": spec.get("currency_base", ""),
        "currency_profit": spec.get("currency_profit", ""),
        "currency_margin": spec.get("currency_margin", ""),
        "bid": bid,
        "ask": ask,
        "spread_price": max(0.0, ask - bid) if bid > 0 and ask >= bid else 0.0,
        "spread_points": safe_div(ask - bid, point, 0.0) if point > 0 else 0.0,
    }


def calc_sizing(spec_guard: dict[str, Any], sl_price_distance: float,
                risk_usd: float) -> dict[str, Any]:
    out = {
        "ok": False, "risk_usd": risk_usd, "lot": 0.0,
        "risk_per_lot": 0.0, "actual_risk": 0.0,
        "warnings": [], "error": "",
    }
    tick_size = spec_guard.get("tick_size", 0.0)
    tick_value = spec_guard.get("tick_value", 0.0)
    vol_min = spec_guard.get("volume_min", 0.0)
    vol_max = spec_guard.get("volume_max", 0.0)
    vol_step = spec_guard.get("volume_step", 0.0)
    if not spec_guard.get("ok") and spec_guard.get("critical"):
        out["error"] = "; ".join(spec_guard["critical"])
        return out
    if sl_price_distance <= 0 or tick_size <= 0 or tick_value <= 0:
        out["error"] = "invalid SL distance or tick spec"
        return out
    if vol_step <= 0:
        out["error"] = "invalid volume_step"
        return out
    risk_per_lot = (sl_price_distance / tick_size) * tick_value
    out["risk_per_lot"] = risk_per_lot
    raw = risk_usd / risk_per_lot if risk_per_lot > 0 else 0.0
    steps = math.floor(raw / vol_step + 1e-9)
    lot = steps * vol_step
    if lot < vol_min:
        lot = vol_min
        out["warnings"].append(
            f"minimum lot {vol_min:g} risks ${lot * risk_per_lot:.2f} (target ${risk_usd:.2f})")
    if vol_max > 0 and lot > vol_max:
        lot = vol_max
        out["warnings"].append(f"lot clamped to volume_max {vol_max:g}")
    # round to avoid float dust
    lot = round(lot, 8)
    out["lot"] = lot
    out["actual_risk"] = lot * risk_per_lot
    out["ok"] = lot > 0
    return out


def compute_exhaustion(bars, idx: int | None, level_price: float,
                       lcfg: dict[str, Any]) -> dict[str, Any] | None:
    n = len(bars.keys)
    if n == 0 or level_price <= 0:
        return None
    if idx is None:
        idx = n - 1
    idx = min(max(idx, 0), n - 1)
    closes = bars.c
    highs = bars.h
    lows = bars.l
    p0 = float(closes[idx])
    if p0 <= 0:
        return None
    approach = 1 if level_price > p0 else (-1 if level_price < p0 else 0)
    if approach == 0:
        return {"state": "at_level", "label": "at level",
                "approach": 0, "travel_r60": 0.0}
    lo_i = max(0, idx - 59)
    hi60 = max(float(highs[j]) for j in range(lo_i, idx + 1))
    lo60 = min(float(lows[j]) for j in range(lo_i, idx + 1))
    rng60 = hi60 - lo60
    r60_bps = rng60 / p0 * 1e4
    r60_eff = max(r60_bps, 0.5)
    if idx >= 60:
        c_ago = float(closes[idx - 60])
        travel_bps = approach * (p0 - c_ago) / p0 * 1e4
        ps = 0.0
        prev = c_ago
        for j in range(idx - 59, idx + 1):
            cj = float(closes[j])
            ps += abs(cj - prev)
            prev = cj
        pe = safe_div(abs(p0 - c_ago), ps, 0.0)
    elif idx >= 5:
        c_ago = float(closes[0])
        travel_bps = approach * (p0 - c_ago) / p0 * 1e4
        ps = 0.0
        prev = c_ago
        for j in range(1, idx + 1):
            cj = float(closes[j])
            ps += abs(cj - prev)
            prev = cj
        pe = safe_div(abs(p0 - c_ago), ps, 0.0)
    else:
        travel_bps = 0.0
        pe = 0.0
    travel_r60 = travel_bps / r60_eff
    if rng60 > 0:
        if approach > 0:
            room_frac = (hi60 - p0) / rng60
            range_pos = (p0 - lo60) / rng60
        else:
            room_frac = (p0 - lo60) / rng60
            range_pos = (p0 - lo60) / rng60
    else:
        room_frac = 0.5
        range_pos = 0.5
    base_thr = float(lcfg.get("exhaustion_travel_r60", 0.75))
    strong_thr = float(lcfg.get("exhaustion_strong_r60", 1.25))
    if travel_r60 >= strong_thr or (travel_r60 >= base_thr and room_frac <= 0.12 and pe >= 0.6):
        state = "exhausted"
    elif travel_r60 >= base_thr:
        state = "extended"
    elif travel_r60 < 0.35:
        state = "fresh"
    else:
        state = "normal"
    label = {
        "exhausted": f"EXHAUSTED pre-break ({travel_r60:+.2f} R60, path {pe:.2f})",
        "extended": f"extended pre-break ({travel_r60:+.2f} R60)",
        "fresh": f"fresh approach ({travel_r60:+.2f} R60)",
        "normal": f"normal approach ({travel_r60:+.2f} R60)",
    }[state]
    return {
        "state": state, "label": label, "approach": approach,
        "travel_r60": travel_r60, "travel_bps": travel_bps,
        "path_eff60": pe, "room_frac": room_frac,
        "range_pos_60": range_pos,
    }


def apply_confluence(level_views: list[dict[str, Any]], band_price: float) -> None:
    for lv in level_views:
        p = lv["price"]
        nearby = []
        for other in level_views:
            if abs(other["price"] - p) <= band_price:
                nearby.append(other)
        lv["confluence_count"] = len(nearby)
        lv["confluence_types"] = sorted({o["level_type"] for o in nearby})[:6]
        lv["confluent"] = len(nearby) >= 2


def usd_strength(bars_by_symbol: dict[str, Any], sym_cfg_by_logical: dict[str, Any],
                 horizons_min: list[int], neutral_bps: float = 0.5) -> dict[str, Any]:
    pairs = ["EURUSD", "GBPUSD", "USDJPY", "USDCAD", "USDCHF", "AUDUSD", "NZDUSD"]
    out_h: dict[str, Any] = {}
    for h in horizons_min:
        contrib = {}
        vals = []
        for pr in pairs:
            bars = bars_by_symbol.get(pr)
            sc = sym_cfg_by_logical.get(pr)
            if bars is None or sc is None or len(bars.keys) == 0:
                continue
            keys = bars.keys
            last_key = int(keys[-1])
            target = last_key - int(h)
            i = bisect_left(keys, target)
            if i >= len(keys):
                i = len(keys) - 1
            # require enough distance (avoid using current bar if no history)
            if i == len(keys) - 1 and last_key - int(keys[i]) < int(h) * 0.5:
                continue
            p_now = float(bars.c[-1])
            p_old = float(bars.c[i])
            if p_old <= 0 or p_now <= 0 or i == len(keys) - 1 and target > int(keys[i]):
                continue
            pair_ret_bps = (p_now - p_old) / p_old * 1e4
            if sc.currencies and sc.currencies[0] == "USD":
                usd_bps = pair_ret_bps
            else:
                usd_bps = -pair_ret_bps
            contrib[pr] = {"pair_return_bps": pair_ret_bps,
                           "usd_contribution_bps": usd_bps}
            vals.append(usd_bps)
        avg = sum(vals) / len(vals) if vals else 0.0
        breadth = sum(1 for v in vals if v > 0)
        thr = neutral_bps * math.sqrt(max(1.0, h / 60.0))
        label = "strong" if avg > thr else ("weak" if avg < -thr else "neutral")
        out_h[str(h)] = {
            "horizon_min": int(h),
            "usd_bps": avg,
            "breadth_positive": breadth,
            "n_pairs": len(vals),
            "label": label,
            "threshold_bps": thr,
            "contributions": contrib,
        }
    summary = "n/a"
    if "60" in out_h:
        summary = out_h["60"]["label"]
    return {"summary_label": summary, "horizons": out_h}


def make_trade_plan(side: str, entry: float, sl_distance: float,
                    spec_guard: dict[str, Any], cfg: dict[str, Any],
                    warnings: list[str] | None = None,
                    level_price: float | None = None,
                    level_type: str = "", risk_label: str | None = None) -> dict[str, Any]:
    risk_usd = float(cfg.get("risk_usd", 100.0))
    mults = cfg.get("tp_r_multiples", [1.0, 2.0])
    sign = 1 if side == "long" else -1
    point = spec_guard.get("point", 0.0)
    digits = int(spec_guard.get("digits", 5))
    spread_price = spec_guard.get("spread_price", 0.0)
    stops = int(spec_guard.get("stops_level", 0))
    min_stop = max((stops * point if point > 0 else 0.0), 2.0 * spread_price)
    sl_dist = max(sl_distance, min_stop)
    sizing = calc_sizing(spec_guard, sl_dist, risk_usd)
    sl = entry - sign * sl_dist
    tps = []
    for m in mults:
        tps.append({
            "r": float(m),
            "price": entry + sign * sl_dist * float(m),
        })
    warns = list(warnings or [])
    if not sizing.get("ok"):
        warns.append("sizing unavailable: " + str(sizing.get("error", "")))
    if stops > 0 and point > 0 and sl_dist / point < stops:
        warns.append(f"SL distance below broker stops_level {stops} points")
    sl_pts = sl_dist / point if point > 0 else 0.0
    if tps:
        formatted = (
            f"{side.upper()} {spec_guard.get('logical','')} @ {entry:.{digits}f} | "
            f"SL {sl:.{digits}f} ({sl_pts:.1f} pts) | "
            f"TP1 {tps[0]['price']:.{digits}f} | TP2 {tps[1]['price']:.{digits}f} | "
            f"lot {sizing.get('lot', 0.0):g} | risk ${sizing.get('actual_risk', 0.0):.2f}"
        )
    else:
        formatted = (
            f"{side.upper()} {spec_guard.get('logical','')} @ {entry:.{digits}f} | "
            f"SL {sl:.{digits}f} | lot {sizing.get('lot', 0.0):g}"
        )
    return {
        "read_only": True,
        "side": side,
        "level_type": level_type,
        "level_price": level_price if level_price is not None else entry,
        "entry": entry,
        "sl": sl,
        "sl_distance_price": sl_dist,
        "sl_distance_points": sl_pts,
        "tp1": tps[0] if tps else None,
        "tp2": tps[1] if len(tps) > 1 else None,
        "tp_levels": tps,
        "lot": sizing.get("lot", 0.0),
        "risk_usd_target": risk_usd,
        "actual_risk_usd": sizing.get("actual_risk", 0.0),
        "risk_per_lot": sizing.get("risk_per_lot", 0.0),
        "sizing_ok": sizing.get("ok", False),
        "risk_label": risk_label,
        "warnings": warns,
        "formatted": formatted,
    }
