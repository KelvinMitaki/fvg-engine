#!/usr/bin/env python3
"""Cheap research screen: Daily/Weekly FVG + LTF continuation (dwfvg-v0).

HTF: fresh/reclaimed D1 or W1 FVG (strict tap), no opposing FVG, no DOL.
LTF: M15/M15 or M5/M5 MSS + FVG entry, OB-body stop + ADR planned SL +
     retracement wait, TP 1:3 or 1:5, BE at 2R.
Variants: W1>D1 / D1>W1 / newest priority; Asian session blocked/allowed.

This is a fast bar-level screen for signal/edge exploration, NOT an
execution-faithful EA backtest. It does not model daily loss/win limits,
account-wide one-position slot, risk-percent equity scaling, exact news
pre-close/post-news rules, or real-tick intrabar ordering. News gating here is
an approximate conservative entry blackout; the EA Strategy Tester profile
must implement the exact rulebook rules. See research/specs/dwfvg_v0.md.

Usage:
  python3 scripts/research/study_dwfvg.py --symbols EURUSD --triggers M15 --rrs 3
  python3 scripts/research/study_dwfvg.py
"""
from __future__ import annotations

import argparse
import bisect
import csv
import heapq
import math
import statistics
import sys
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

# bar tuple: (ts_srv, ts_ny, ny_day, ny_min, o, h, l, c)
S, NY, NYD, NYM, O, H, L, C = 0, 1, 2, 3, 4, 5, 6, 7

TF_SEC = {"M5": 300, "M15": 900, "D1": 86400, "W1": 604800}
TF_MIN = {"M5": 5, "M15": 15}
FX_PAIRS = CM.FX_SYMBOLS

_date_cache: dict[str, int] = {}


def date_ord(s: str) -> int:
    d = _date_cache.get(s)
    if d is None:
        d = date(int(s[0:4]), int(s[5:7]), int(s[8:10])).toordinal()
        _date_cache[s] = d
    return d


def ts_sec(s: str) -> int:
    return (date_ord(s[0:10]) * 86400 + int(s[11:13]) * 3600 +
            int(s[14:16]) * 60 + int(s[17:19]))


def load_bars(path: Path) -> list[tuple[int, int, int, int, float, float, float, float]]:
    out = []
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ss = r["time_server"]
            ns = r["time_ny"]
            out.append((
                ts_sec(ss), ts_sec(ns),
                int(ns[0:4] + ns[5:7] + ns[8:10]),
                int(ns[11:13]) * 60 + int(ns[14:16]),
                float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]),
            ))
    return out


def fmt_day(ordinal: int) -> str:
    d = date.fromordinal(ordinal)
    return f"{d.year:04d}{d.month:02d}{d.day:02d}"


# ---------------------------------------------------------------------------
# HTF / LTF FVG detection
# ---------------------------------------------------------------------------

def detect_fvg_at(bars, i: int, period: int, exclude_gap: bool):
    if i < 2:
        return []
    if exclude_gap:
        if bars[i][S] - bars[i - 1][S] > period or bars[i - 1][S] - bars[i - 2][S] > period:
            return []
    c1h, c1l = bars[i - 2][H], bars[i - 2][L]
    c3h, c3l = bars[i][H], bars[i][L]
    out = []
    if c3l > c1h:
        out.append((1, c3l, c1h))  # dir, top, bottom
    if c3h < c1l:
        out.append((-1, c1l, c3h))
    return out


def build_htf_zones(bars, tf_name: str, period: int, m5_bars, exclude_gap: bool = True):
    """Return HTF FVG zones with first tap, invalidation and purge metadata."""
    n = len(bars)
    m5_ts = [b[S] for b in m5_bars]
    htf_opens = [b[S] for b in bars]
    zones = []
    for i in range(2, n):
        for direction, top, bottom in detect_fvg_at(bars, i, period, exclude_gap):
            if top <= bottom:
                continue
            first_tap_idx = -1
            purge_map = {}
            invalid_ts = 0
            invalid_idx = -1
            for j in range(i + 1, n):
                b = bars[j]
                touching = (b[L] < top) if direction == 1 else (b[H] > bottom)
                if touching:
                    if first_tap_idx < 0:
                        first_tap_idx = j
                    if j > first_tap_idx:
                        prev = bars[j - 1]
                        purge = (b[L] < prev[L]) if direction == 1 else (b[H] > prev[H])
                        if purge:
                            purge_map[j] = True
                if (direction == 1 and b[C] < bottom) or (direction == -1 and b[C] > top):
                    invalid_ts = b[S] + period
                    invalid_idx = j
                    break
            if first_tap_idx < 0:
                continue
            # Refine tap time to first M5 bar inside the first tap HTF bar.
            tap_bar_ts = bars[first_tap_idx][S]
            tap_bar_close = tap_bar_ts + period
            tap_time = tap_bar_ts
            k = bisect.bisect_left(m5_ts, tap_bar_ts)
            while k < len(m5_ts) and m5_ts[k] < tap_bar_close:
                mb = m5_bars[k]
                touched = (mb[L] < top) if direction == 1 else (mb[H] > bottom)
                if touched:
                    tap_time = mb[S]
                    break
                k += 1
            zones.append({
                "id": len(zones),
                "tf": tf_name,
                "period": period,
                "dir": direction,
                "top": top,
                "bottom": bottom,
                "form_idx": i,
                "form_ts": bars[i][S],
                "confirm_ts": bars[i][S] + period,
                "first_tap_idx": first_tap_idx,
                "first_tap_ts": tap_time,
                "first_tap_bar_ts": tap_bar_ts,
                "first_tap_bar_close": tap_bar_close,
                "invalid_ts": invalid_ts,
                "invalid_idx": invalid_idx,
                "purge_map": purge_map,
                "htf_opens": htf_opens,
            })
    return zones


def build_ltf_fvgs(bars, period: int, exclude_gap: bool = True):
    zones = []
    by_confirm: dict[int, dict[int, list[dict]]] = {1: defaultdict(list), -1: defaultdict(list)}
    n = len(bars)
    for i in range(2, n):
        for direction, top, bottom in detect_fvg_at(bars, i, period, exclude_gap):
            if top <= bottom:
                continue
            invalid_ts = 0
            for j in range(i + 1, n):
                b = bars[j]
                if (direction == 1 and b[C] < bottom) or (direction == -1 and b[C] > top):
                    invalid_ts = b[S] + period
                    break
            z = {
                "dir": direction, "top": top, "bottom": bottom,
                "form_ts": bars[i][S], "confirm_ts": bars[i][S] + period,
                "invalid_ts": invalid_ts,
            }
            zones.append(z)
            by_confirm[direction][z["confirm_ts"]].append(z)
    return zones, by_confirm


def build_mss_events(bars, period: int):
    """Return dict dir -> sorted list of MSS events (confirm_ts, confirm_idx, swing_ts, swing_price)."""
    n = len(bars)
    events = {1: [], -1: []}
    active_high = []  # min-heap (level, seq, swing_ts)
    active_low = []   # max-heap via (-level, seq, swing_ts)
    seq = 0
    for j in range(n):
        b = bars[j]
        if j >= 2:
            p = j - 1
            hp = bars[p][H]
            if hp > bars[p - 1][H] and hp > bars[j][H]:
                heapq.heappush(active_high, (hp, seq, bars[p][S]))
                seq += 1
            lp = bars[p][L]
            if lp < bars[p - 1][L] and lp < bars[j][L]:
                heapq.heappush(active_low, (-lp, seq, bars[p][S]))
                seq += 1
        close = b[C]
        broken = []
        while active_high and active_high[0][0] < close:
            lvl, _, sw_ts = heapq.heappop(active_high)
            broken.append((lvl, sw_ts))
        if broken:
            sw_ts = max(x[1] for x in broken)
            lvl = max(x[0] for x in broken)
            events[1].append({
                "confirm_ts": b[S] + period, "confirm_idx": j,
                "swing_ts": sw_ts, "swing_price": lvl,
            })
        broken = []
        while active_low and -active_low[0][0] > close:
            neg, _, sw_ts = heapq.heappop(active_low)
            broken.append((-neg, sw_ts))
        if broken:
            sw_ts = max(x[1] for x in broken)
            lvl = min(x[0] for x in broken)
            events[-1].append({
                "confirm_ts": b[S] + period, "confirm_idx": j,
                "swing_ts": sw_ts, "swing_price": lvl,
            })
    return events


# ---------------------------------------------------------------------------
# Setup selection timeline (priority)
# ---------------------------------------------------------------------------

def choose_zone(active: set[int], zones: list[dict], priority: str):
    if not active:
        return None
    cand = [zones[i] for i in active]
    if priority == "w1_first":
        w1 = [z for z in cand if z["tf"] == "W1"]
        pool = w1 if w1 else cand
    elif priority == "d1_first":
        d1 = [z for z in cand if z["tf"] == "D1"]
        pool = d1 if d1 else cand
    else:
        pool = cand
    return max(pool, key=lambda z: (z["first_tap_ts"], 1 if z["tf"] == "W1" else 0,
                                    z["form_ts"], -z["id"]))["id"]


def build_timeline(zones: list[dict], priority: str):
    events = []
    for z in zones:
        events.append((z["first_tap_ts"], 1, z["id"]))  # add
        if z["invalid_ts"] > 0:
            events.append((z["invalid_ts"], 0, z["id"]))  # remove
    events.sort(key=lambda e: (e[0], e[1]))
    intervals = []
    active: set[int] = set()
    prev_t = None
    cur = None
    i = 0
    while i < len(events):
        t = events[i][0]
        if prev_t is not None and t > prev_t:
            intervals.append((prev_t, t, cur))
        while i < len(events) and events[i][0] == t:
            typ, zid = events[i][1], events[i][2]
            if typ == 0:
                active.discard(zid)
            else:
                active.add(zid)
            i += 1
        cur = choose_zone(active, zones, priority)
        prev_t = t
    if prev_t is not None:
        intervals.append((prev_t, 10**18, cur))
    return intervals


def selected_zone(intervals, t: int):
    if not intervals or t < intervals[0][0]:
        return None
    lo, hi = 0, len(intervals) - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        s, e, zid = intervals[mid]
        if t < s:
            hi = mid - 1
        elif t >= e:
            lo = mid + 1
        else:
            return zid
    return None


# ---------------------------------------------------------------------------
# News / sessions
# ---------------------------------------------------------------------------

def load_news_blackouts(news_file: Path):
    by_sym: dict[str, list[tuple[int, str]]] = defaultdict(list)
    if not news_file.exists():
        return by_sym
    cur_to_syms = {
        "USD": [s for s in FX_PAIRS],
        "EUR": ["EURUSD"], "GBP": ["GBPUSD"], "CAD": ["USDCAD"],
        "JPY": ["USDJPY"], "CHF": ["USDCHF"], "NZD": ["NZDUSD"], "AUD": ["AUDUSD"],
    }
    with news_file.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            kind = r["kind"].strip().upper()
            if kind not in ("FOMC_DECISION", "FOMC_PRESSER", "NFP", "CPI", "PPI"):
                continue
            cur = r["currency"].strip().upper()
            ts = ts_sec(r["ny_time"])
            for sym in cur_to_syms.get(cur, []):
                by_sym[sym].append((ts, kind))
    for sym in by_sym:
        by_sym[sym].sort()
    return by_sym


def news_blocked(news_events: list[tuple[int, str]], t_ny: int) -> bool:
    """Approximate conservative entry blackout around high-impact releases."""
    # Events ever ~30-90 min before/after t; scan backwards/forwards locally.
    if not news_events:
        return False
    mins = [e[0] for e in news_events]
    lo = bisect.bisect_left(mins, t_ny - 7200)
    hi = bisect.bisect_right(mins, t_ny + 3600)
    for ts, kind in news_events[lo:hi]:
        if kind in ("FOMC_DECISION",):
            if ts - 3600 <= t_ny <= ts + 1800:
                return True
        elif kind == "FOMC_PRESSER":
            if ts - 300 <= t_ny <= ts + 1800:
                return True
        elif kind in ("NFP", "CPI"):
            if ts - 1800 <= t_ny <= ts + 300:
                return True
        elif kind == "PPI":
            if ts - 3600 <= t_ny <= ts + 300:
                return True
    return False


def session_allowed(t_ny: int, asian_allowed: bool) -> bool:
    minute = (t_ny % 86400) // 60
    if 60 <= minute < 780:  # 01:00-12:59 NY
        return True
    if asian_allowed and (minute >= 1020 or minute < 60):  # 17:00-00:59
        return True
    return False


# ---------------------------------------------------------------------------
# ADR / SL helpers
# ---------------------------------------------------------------------------

def build_adr(d1_bars):
    close_ts = [b[S] + TF_SEC["D1"] for b in d1_bars]
    ranges = [b[H] - b[L] for b in d1_bars]
    return close_ts, ranges


def _ema(values, period):
    out = [None] * len(values)
    if not values:
        return out
    alpha = 2.0 / (period + 1.0)
    cur = values[0]
    out[0] = cur
    for i in range(1, len(values)):
        cur = values[i] * alpha + cur * (1.0 - alpha)
        out[i] = cur
    return out


def build_d1_features(d1_bars):
    close_ts = [b[S] + TF_SEC["D1"] for b in d1_bars]
    closes = [b[C] for b in d1_bars]
    ranges = [b[H] - b[L] for b in d1_bars]
    n = len(d1_bars)
    adr5 = [None] * n
    for i in range(4, n):
        adr5[i] = sum(ranges[i - 4:i + 1]) / 5.0
    ema20 = _ema(closes, 20)
    ema50 = _ema(closes, 50)
    ema200 = _ema(closes, 200)
    vol_pct = [None] * n
    for i in range(4, n):
        if adr5[i] is None:
            continue
        lo = max(4, i - 251)
        win = [v for v in adr5[lo:i + 1] if v is not None]
        if len(win) >= 60:
            vol_pct[i] = sum(1 for v in win if v <= adr5[i]) / len(win)
    return {
        "close_ts": close_ts, "closes": closes, "adr5": adr5,
        "ema20": ema20, "ema50": ema50, "ema200": ema200, "vol_pct": vol_pct,
    }


def d1_feature_at(feat, t: int):
    k = bisect.bisect_right(feat["close_ts"], t) - 1
    if k < 0:
        return None
    close = feat["closes"][k]
    e50 = feat["ema50"][k]
    e200 = feat["ema200"][k]
    e20 = feat["ema20"][k]
    stack = 0
    if e50 and e200:
        if close > e50 > e200:
            stack = 1
        elif close < e50 < e200:
            stack = -1
    prev50 = feat["ema50"][k - 20] if k >= 20 and feat["ema50"][k - 20] else None
    slope50 = (e50 / prev50 - 1.0) if (e50 and prev50) else 0.0
    return {
        "adr": feat["adr5"][k] or 0.0,
        "close": close,
        "ema20": e20 or 0.0,
        "ema50": e50 or 0.0,
        "ema200": e200 or 0.0,
        "dist50": (close / e50 - 1.0) if e50 else 0.0,
        "dist200": (close / e200 - 1.0) if e200 else 0.0,
        "slope50": slope50,
        "stack": stack,
        "vol_pct": feat["vol_pct"][k],
    }


def session_label(minute: int) -> str:
    if minute >= 1020 or minute < 60:
        return "asia"
    if minute < 120:
        return "prelondon"
    if minute < 300:
        return "london"
    if minute < 420:
        return "lunch"
    if minute < 660:
        return "ny"
    if minute < 780:
        return "late_london"
    return "after"


def compute_adr(close_ts, ranges, t: int, n_days: int = 5):
    idx = bisect.bisect_right(close_ts, t) - 1
    if idx < n_days - 1:
        return None
    return sum(ranges[idx - n_days + 1:idx + 1]) / n_days


def find_sl_ob(bars, bar_times, start_ts: int, end_idx: int, direction: int):
    best = None
    last = min(end_idx, len(bars) - 1)
    i0 = bisect.bisect_left(bar_times, start_ts)
    for i in range(i0, last + 1):
        b = bars[i]
        is_ob = (b[C] < b[O]) if direction == 1 else (b[C] > b[O])
        if not is_ob:
            continue
        metric = b[C]
        if best is None or (direction == 1 and metric < best) or (direction == -1 and metric > best):
            best = metric
    return best


# ---------------------------------------------------------------------------
# Trade simulation
# ---------------------------------------------------------------------------

def sim_pass(symbol: str, zones: list[dict], timeline, tf_name: str,
             tf_bars, mss: dict, fvg_by_confirm, adr_pack, d1_feat,
             priority: str, asian_allowed: bool, rr: float,
             news_events, spread_pips: float, slippage_pips: float,
             m5_bars, htf_bars_map,
             adr_mult: float = 0.16, adr_days: int = 5, tol_pips: float = 1.0):
    period = TF_SEC[tf_name]
    pip = CM.PIP_SIZE.get(symbol, 0.0001)
    close_ts, adr_ranges = adr_pack
    cost_price = (spread_pips + slippage_pips) * pip
    mss_times = {1: [e["confirm_ts"] for e in mss[1]],
                 -1: [e["confirm_ts"] for e in mss[-1]]}
    bar_times = [b[S] for b in tf_bars]
    m5_ts = [b[S] for b in m5_bars]
    trades = []

    selected_id = None
    active_heap = []  # (invalid_key, form_ts, confirm_ts)
    position = None
    pending = None
    last_stopout_ts = 0
    tp_stop_day = None

    def classify(zone, entry_srv_ts):
        opens = zone["htf_opens"]
        k = bisect.bisect_right(opens, entry_srv_ts) - 1
        if k < 0:
            k = zone["first_tap_idx"]
        if k == zone["first_tap_idx"]:
            return "fresh", 0, zone["first_tap_idx"] - zone["form_idx"]
        # Purge classification must use only information known by entry time:
        # inspect M5 bars from the current HTF bar open up to entry timestamp.
        htf_bars = htf_bars_map[zone["tf"]]
        bar_open = opens[k]
        i0 = bisect.bisect_left(m5_ts, bar_open)
        min_low = float("inf")
        max_high = -float("inf")
        idx = i0
        while idx < len(m5_ts) and m5_ts[idx] < entry_srv_ts:
            b = m5_bars[idx]
            if b[L] < min_low:
                min_low = b[L]
            if b[H] > max_high:
                max_high = b[H]
            idx += 1
        d = zone["dir"]
        touched = (min_low < zone["top"]) if d == 1 else (max_high > zone["bottom"])
        purge = False
        if touched and k > 0:
            prev = htf_bars[k - 1]
            purge = (min_low < prev[L]) if d == 1 else (max_high > prev[H])
        return ("reclaimed_purge" if purge else "reclaimed_no_purge",
                k - zone["first_tap_idx"],
                zone["first_tap_idx"] - zone["form_idx"])

    def record_trade(pos, exit_price, exit_reason, exit_bar, exit_ts):
        zone = zones[pos["zone_id"]]
        setup_state, tap_to_entry_bars, form_to_tap_bars = classify(zone, pos["entry_ts"])
        risk = pos["risk"]
        gross_r = ((exit_price - pos["entry"]) * pos["dir"]) / risk
        net_r = gross_r - cost_price / risk
        exit_ny = exit_bar[NY] + period
        feat = d1_feature_at(d1_feat, pos["entry_ts"])
        entry_ny = pos.get("entry_ny_ts", exit_ny)
        minute = (entry_ny % 86400) // 60
        weekday = date.fromordinal(entry_ny // 86400).weekday()
        adr_val = feat["adr"] if feat else 0.0
        zone_size = zone["top"] - zone["bottom"]
        stack = feat["stack"] if feat else 0
        trend_align = 1 if stack == pos["dir"] and stack != 0 else 0
        trades.append({
            "symbol": symbol,
            "trigger_tf": tf_name,
            "rr": rr,
            "priority": priority,
            "asian": int(asian_allowed),
            "setup_tf": zone["tf"],
            "direction": pos["dir"],
            "state": setup_state,
            "purge": int(setup_state == "reclaimed_purge"),
            "form_to_tap_bars": form_to_tap_bars,
            "tap_to_entry_bars": tap_to_entry_bars,
            "entry_day": fmt_day(pos["entry_ts"] // 86400),
            "exit_day": fmt_day(exit_ts // 86400),
            "entry_ts": pos["entry_ts"],
            "exit_ts": exit_ts,
            "trigger_ts": pos["trigger_ts"],
            "entry": pos["entry"],
            "sl": pos["sl"],
            "risk": risk,
            "risk_pips": risk / pip,
            "exit_price": exit_price,
            "exit_reason": exit_reason,
            "be_done": int(pos["be_done"]),
            "gross_r": gross_r,
            "net_r": net_r,
            "setup_form_ts": zone["form_ts"],
            "setup_tap_ts": zone["first_tap_ts"],
            "sl_width_planned_r": pos.get("planned", 0.0) / risk if risk else 0.0,
            # feature diagnostics
            "entry_ny_ts": entry_ny,
            "entry_minute": minute,
            "entry_hour": minute // 60,
            "entry_weekday": weekday,
            "entry_session": session_label(minute),
            "adr_pips": adr_val / pip if pip else 0.0,
            "fvg_size_pips": zone_size / pip if pip else 0.0,
            "fvg_size_adr": zone_size / adr_val if adr_val else 0.0,
            "displacement_pips": pos.get("displacement_pips", 0.0),
            "displacement_adr": pos.get("displacement_adr", 0.0),
            "vol_pct": feat["vol_pct"] if feat else None,
            "trend_dist50": feat["dist50"] if feat else 0.0,
            "trend_dist200": feat["dist200"] if feat else 0.0,
            "trend_slope50": feat["slope50"] if feat else 0.0,
            "trend_stack": stack,
            "trend_align": trend_align,
            "sl_to_adr": risk / adr_val if adr_val else 0.0,
        })

    for j, bar in enumerate(tf_bars):
        t = bar[S] + period
        zid = selected_zone(timeline, t)
        if zid != selected_id:
            selected_id = zid
            active_heap = []
            last_stopout_ts = 0
            pending = None
        zone = zones[selected_id] if selected_id is not None else None

        # Manage open position on this bar.
        if position is not None:
            d = position["dir"]
            hi, lo = bar[H], bar[L]
            entry, sl, tp = position["entry"], position["sl"], position["tp"]
            exit_price = None
            reason = ""
            if d == 1:
                hit_sl = lo <= sl
                hit_tp = hi >= tp
                hit_be = hi >= position["be_trigger"]
                if not position["be_done"]:
                    if hit_sl and hit_tp:
                        exit_price, reason = sl, "SL"
                    elif hit_sl:
                        exit_price, reason = sl, "SL"
                    elif hit_tp:
                        exit_price, reason = tp, "TP"
                    elif hit_be:
                        position["sl"] = entry
                        position["be_done"] = True
                else:
                    hit_be_stop = lo <= entry
                    if hit_be_stop and hit_tp:
                        exit_price, reason = entry, "BE"
                    elif hit_be_stop:
                        exit_price, reason = entry, "BE"
                    elif hit_tp:
                        exit_price, reason = tp, "TP"
            else:
                hit_sl = hi >= sl
                hit_tp = lo <= tp
                hit_be = lo <= position["be_trigger"]
                if not position["be_done"]:
                    if hit_sl and hit_tp:
                        exit_price, reason = sl, "SL"
                    elif hit_sl:
                        exit_price, reason = sl, "SL"
                    elif hit_tp:
                        exit_price, reason = tp, "TP"
                    elif hit_be:
                        position["sl"] = entry
                        position["be_done"] = True
                else:
                    hit_be_stop = hi >= entry
                    if hit_be_stop and hit_tp:
                        exit_price, reason = entry, "BE"
                    elif hit_be_stop:
                        exit_price, reason = entry, "BE"
                    elif hit_tp:
                        exit_price, reason = tp, "TP"
            if exit_price is not None:
                exit_ts = t
                record_trade(position, exit_price, reason, bar, exit_ts)
                if reason == "TP":
                    tp_stop_day = (bar[NY] + period) // 86400
                last_stopout_ts = exit_ts
                active_heap = []
                position = None
            continue

        # Pending retracement limit order.
        if pending is not None:
            ny_close_p = bar[NY] + period
            if (not session_allowed(ny_close_p, asian_allowed)
                    or news_blocked(news_events, ny_close_p)):
                pending = None
                continue
            d = pending["dir"]
            filled = (bar[L] <= pending["limit"]) if d == 1 else (bar[H] >= pending["limit"])
            if filled:
                entry = pending["limit"]
                risk = abs(entry - pending["sl"])
                if risk <= 0:
                    pending = None
                else:
                    position = {
                        "dir": d, "entry": entry, "sl": pending["sl"],
                        "risk": risk, "tp": entry + d * rr * risk,
                        "be_trigger": entry + d * 2.0 * risk, "be_done": False,
                        "entry_ts": t, "entry_ny_ts": ny_close_p,
                        "trigger_ts": pending["trigger_ts"],
                        "zone_id": pending["zone_id"], "planned": pending["planned"],
                        "displacement_pips": pending.get("displacement_pips", 0.0),
                        "displacement_adr": pending.get("displacement_adr", 0.0),
                    }
                    pending = None
                    continue
            else:
                if zone is None or (zone["invalid_ts"] > 0 and t >= zone["invalid_ts"]):
                    pending = None
                continue

        # Flat: evaluate new triggers.
        if zone is None:
            continue
        if zone["first_tap_ts"] > t:
            continue
        if zone["invalid_ts"] > 0 and t >= zone["invalid_ts"]:
            continue
        ny_close = bar[NY] + period
        day_key = ny_close // 86400
        if tp_stop_day is not None and day_key == tp_stop_day:
            continue
        d = zone["dir"]
        # Add qualifying entry FVGs confirmed at this bar close.
        new_valid = 0
        for fz in fvg_by_confirm[d].get(t, []):
            if fz["form_ts"] < zone["first_tap_ts"]:
                continue
            if fz["confirm_ts"] <= zone["first_tap_ts"]:
                continue
            if fz["confirm_ts"] <= last_stopout_ts:
                continue
            if fz["invalid_ts"] > 0 and fz["invalid_ts"] <= t:
                continue
            heapq.heappush(active_heap, (
                fz["invalid_ts"] if fz["invalid_ts"] > 0 else 10**18,
                fz["form_ts"], fz["confirm_ts"]))
            new_valid += 1
        while active_heap and active_heap[0][0] <= t:
            heapq.heappop(active_heap)

        idx_m = bisect.bisect_right(mss_times[d], t) - 1
        mss_ev = mss[d][idx_m] if idx_m >= 0 and mss_times[d][idx_m] > zone["first_tap_ts"] else None
        trigger = False
        if mss_ev is not None:
            if mss_ev["confirm_ts"] == t:
                trigger = len(active_heap) > 0
            elif mss_ev["confirm_ts"] < t:
                trigger = new_valid > 0
        if not trigger:
            continue
        # Session / news gates.
        if not session_allowed(ny_close, asian_allowed):
            continue
        if news_blocked(news_events, ny_close):
            continue
        # OB stop from first tap/re-entry to MSS confirm bar.
        ob_from = zone["first_tap_ts"]
        if last_stopout_ts > ob_from:
            ob_from = last_stopout_ts
        sl = find_sl_ob(tf_bars, bar_times, ob_from, mss_ev["confirm_idx"], d)
        if sl is None:
            continue
        ref_close = bar[C]
        sl_dist = (ref_close - sl) if d == 1 else (sl - ref_close)
        if sl_dist <= 0:
            continue
        adr = compute_adr(close_ts, adr_ranges, t, adr_days)
        if adr is None or adr <= 0:
            continue
        planned = adr_mult * adr
        displacement_pips = abs(ref_close - mss_ev["swing_price"]) / pip
        displacement_adr = abs(ref_close - mss_ev["swing_price"]) / adr
        if sl_dist <= planned + tol_pips * pip:
            risk = sl_dist
            position = {
                "dir": d, "entry": ref_close, "sl": sl, "risk": risk,
                "tp": ref_close + d * rr * risk,
                "be_trigger": ref_close + d * 2.0 * risk, "be_done": False,
                "entry_ts": t, "entry_ny_ts": ny_close, "trigger_ts": t,
                "zone_id": selected_id, "planned": planned,
                "displacement_pips": displacement_pips,
                "displacement_adr": displacement_adr,
            }
        else:
            limit = (sl + planned) if d == 1 else (sl - planned)
            pending = {
                "dir": d, "sl": sl, "limit": limit, "planned": planned,
                "trigger_ts": t, "zone_id": selected_id,
                "displacement_pips": displacement_pips,
                "displacement_adr": displacement_adr,
            }

    return trades


# ---------------------------------------------------------------------------
# Main / reporting
# ---------------------------------------------------------------------------

def stats(rows: list[dict], label: str) -> dict:
    if not rows:
        return {"label": label, "n": 0}
    rs = [r["net_r"] for r in rows]
    gross = [r["gross_r"] for r in rows]
    return {
        "label": label,
        "n": len(rs),
        "win_rate": sum(1 for r in rs if r > 0) / len(rs),
        "expectancy_r": CM.mean(rs),
        "gross_r": CM.mean(gross),
        "total_r": sum(rs),
        "profit_factor": CM.profit_factor(rs),
        "max_dd_r": CM.cumulative_max_drawdown(rs),
        "t_stat": CM.t_stat(rs),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(FX_PAIRS))
    ap.add_argument("--priorities", default="newest,w1_first,d1_first")
    ap.add_argument("--sessions", default="blocked,asian")
    ap.add_argument("--triggers", default="M15,M5")
    ap.add_argument("--rrs", default="3,5")
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--slippage-pips", type=float, default=0.2)
    ap.add_argument("--bars-dir", type=Path, default=CM.BARS_DIR)
    ap.add_argument("--news-file", type=Path, default=CM.NEWS_FILE)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--no-news", action="store_true")
    ap.add_argument("--split-set", default="main", choices=["main", "early"])
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    priorities = [x.strip() for x in args.priorities.split(",") if x.strip()]
    sessions = [x.strip() for x in args.sessions.split(",") if x.strip()]
    triggers = [x.strip().upper() for x in args.triggers.split(",") if x.strip()]
    rrs = [float(x) for x in args.rrs.split(",") if x.strip()]
    out_dir = args.out_dir or (CM.OUT_ROOT / "dwfvg")
    out_dir.mkdir(parents=True, exist_ok=True)
    news = {} if args.no_news else load_news_blackouts(args.news_file)
    all_trades = []

    for symbol in symbols:
        paths = {tf: CM.bar_path(symbol, tf, args.bars_dir) for tf in ("D1", "W1", "M15", "M5")}
        missing = [str(p) for p in paths.values() if not p.exists()]
        if missing:
            print(f"[skip] {symbol}: missing {missing}", file=sys.stderr)
            continue
        m5_bars = load_bars(paths["M5"])
        m15_bars = load_bars(paths["M15"])
        d1_bars = load_bars(paths["D1"])
        w1_bars = load_bars(paths["W1"])
        print(f"[{symbol}] loaded D1={len(d1_bars)} W1={len(w1_bars)} M15={len(m15_bars)} M5={len(m5_bars)}",
              flush=True)

        d1_zones = build_htf_zones(d1_bars, "D1", TF_SEC["D1"], m5_bars)
        w1_zones = build_htf_zones(w1_bars, "W1", TF_SEC["W1"], m5_bars)
        zones = d1_zones + w1_zones
        # IDs unique across D1+W1
        for i, z in enumerate(zones):
            z["id"] = i
        timelines = {p: build_timeline(zones, p) for p in priorities}
        ltf = {}
        for tf_name in triggers:
            bars_tf = m15_bars if tf_name == "M15" else m5_bars
            _, fvg_by_confirm = build_ltf_fvgs(bars_tf, TF_SEC[tf_name])
            mss = build_mss_events(bars_tf, TF_SEC[tf_name])
            ltf[tf_name] = (bars_tf, mss, fvg_by_confirm)
        adr_pack = build_adr(d1_bars)
        d1_feat = build_d1_features(d1_bars)
        news_events = news.get(symbol, [])

        for priority in priorities:
            for session in sessions:
                asian_allowed = (session == "asian")
                for tf_name in triggers:
                    bars_tf, mss, fvg_by = ltf[tf_name]
                    for rr in rrs:
                        trades = sim_pass(
                            symbol, zones, timelines[priority], tf_name, bars_tf,
                            mss, fvg_by, adr_pack, d1_feat, priority, asian_allowed, rr,
                            news_events, args.spread_pips, args.slippage_pips,
                            m5_bars, {"D1": d1_bars, "W1": w1_bars},
                        )
                        all_trades.extend(trades)
        del m5_bars, m15_bars, d1_bars, w1_bars, zones, d1_zones, w1_zones, ltf

    report = ["# Daily/Weekly FVG + LTF continuation screen — dwfvg-v0", "",
              f"- Symbols: {', '.join(symbols)}",
              f"- Priorities: {priorities}; sessions: {sessions}; triggers: {triggers}; RR: {rrs}",
              f"- Costs: spread {args.spread_pips} + slippage {args.slippage_pips} pips round trip",
              "- Screen caveats: no daily limits, account slot, exact news pre-close/post-news, or risk scaling",
              ("- Splits: dev 2022-2023, val 2024-2025, holdout 2026"
               if args.split_set == "main" else
               "- Splits: early 2020, early 2021"), ""]
    used_splits = CM.SPLITS if args.split_set == "main" else [
        ("2020", 20200101, 20210101), ("2021", 20210101, 20220101)]
    if not all_trades:
        report.append("No trades generated.")
        (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
        print("No trades generated.")
        return 1

    # Overall grouped by full combination and split.
    summary_rows = []
    report.extend(["## Full matrix (all splits)", "",
                   "| trigger | RR | priority | asian | split | n | win% | exp R | gross R | PF | max DD R | t |",
                   "|---|---:|---|---:|---|---:|---:|---:|---:|---:|---:|---:|"])
    for trig in triggers:
        for rr in rrs:
            for pri in priorities:
                for sess in sessions:
                    asian = int(sess == "asian")
                    cell = [t for t in all_trades if t["trigger_tf"] == trig and t["rr"] == rr
                            and t["priority"] == pri and t["asian"] == asian]
                    splits = [("all", None, None)]
                    for sname, sd0, sd1 in used_splits:
                        splits.append((sname, str(sd0), str(sd1)))
                    for sname, sd0, sd1 in splits:
                        if sname == "all":
                            rows = cell
                        else:
                            lo, hi = int(sd0), int(sd1)
                            rows = [t for t in cell if lo <= int(t["entry_day"]) < hi]
                        st = stats(rows, sname)
                        if not st["n"]:
                            continue
                        summary_rows.append({
                            "trigger": trig, "rr": rr, "priority": pri,
                            "session": sess, "split": sname, **st,
                        })
                        report.append(
                            f"| {trig} | {rr:g} | {pri} | {asian} | {sname} | {st['n']} "
                            f"| {CM.fmt(st['win_rate']*100,1)}% | {CM.fmt(st['expectancy_r'],3)} "
                            f"| {CM.fmt(st['gross_r'],3)} | {CM.fmt(st['profit_factor'],2)} "
                            f"| {CM.fmt(st['max_dd_r'],1)} | {CM.fmt(st['t_stat'],2)} |"
                        )
    report.append("")

    # State breakdown (pooled across dimensions; and primary newest/blocked/M15/3R)
    report.extend(["## State breakdown — pooled across all matrix cells", "",
                   "| state | n | win% | exp R | PF | t |", "|---|---:|---:|---:|---:|---:|"])
    for state in ("fresh", "reclaimed_no_purge", "reclaimed_purge"):
        rows = [t for t in all_trades if t["state"] == state]
        st = stats(rows, state)
        if st["n"]:
            report.append(f"| {state} | {st['n']} | {CM.fmt(st['win_rate']*100,1)}% "
                          f"| {CM.fmt(st['expectancy_r'],3)} | {CM.fmt(st['profit_factor'],2)} "
                          f"| {CM.fmt(st['t_stat'],2)} |")
    report.append("")
    report.extend(["## State breakdown — primary config (M15, RR3, newest, Asian blocked)", "",
                   "| state | n | win% | exp R | PF | t |", "|---|---:|---:|---:|---:|---:|"])
    prim = [t for t in all_trades if t["trigger_tf"] == "M15" and t["rr"] == 3.0
            and t["priority"] == "newest" and t["asian"] == 0]
    for state in ("fresh", "reclaimed_no_purge", "reclaimed_purge"):
        rows = [t for t in prim if t["state"] == state]
        st = stats(rows, state)
        if st["n"]:
            report.append(f"| {state} | {st['n']} | {CM.fmt(st['win_rate']*100,1)}% "
                          f"| {CM.fmt(st['expectancy_r'],3)} | {CM.fmt(st['profit_factor'],2)} "
                          f"| {CM.fmt(st['t_stat'],2)} |")
    report.append("")

    # Formation to first tap bucket (pooled).
    def bucket_days(d: int) -> str:
        if d <= 1:
            return "1"
        if d == 2:
            return "2"
        if d <= 5:
            return "3-5"
        if d <= 10:
            return "6-10"
        return "11+"
    report.extend(["## Formation → first tap delay (HTF bars, pooled)", "",
                   "| bucket | n | win% | exp R | PF | t |", "|---|---:|---:|---:|---:|---:|"])
    for b in ("1", "2", "3-5", "6-10", "11+"):
        rows = [t for t in all_trades if bucket_days(int(t["form_to_tap_bars"])) == b]
        st = stats(rows, b)
        if st["n"]:
            report.append(f"| {b} | {st['n']} | {CM.fmt(st['win_rate']*100,1)}% "
                          f"| {CM.fmt(st['expectancy_r'],3)} | {CM.fmt(st['profit_factor'],2)} "
                          f"| {CM.fmt(st['t_stat'],2)} |")
    report.append("")

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "trades.csv", all_trades)
    CM.write_csv(out_dir / "summary.csv", summary_rows)
    print(f"Wrote {report_path}, trades.csv ({len(all_trades)} trades), summary.csv")
    # Console quick summary: all-sample cells
    for pri in priorities:
        for sess in sessions:
            for trig in triggers:
                for rr in rrs:
                    rows = [t for t in all_trades if t["priority"] == pri and t["asian"] == int(sess == "asian")
                            and t["trigger_tf"] == trig and t["rr"] == rr]
                    st = stats(rows, "all")
                    if st["n"]:
                        print(f"{pri:>8} asian={int(sess=='asian')} {trig} RR{rr:g}: "
                              f"n={st['n']} exp={st['expectancy_r']:.3f}R PF={st['profit_factor']:.2f} "
                              f"t={st['t_stat']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
