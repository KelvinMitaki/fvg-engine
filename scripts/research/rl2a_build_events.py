#!/usr/bin/env python3
"""RL-2A — penetration threshold sensitivity on frozen RL-1 reference levels.

Same point-in-time reference-level universe, active windows, outcomes and
matched-control protocol as RL-1, but event detection uses a pre-registered
penetration threshold:
  D1 close_2bps  : first M1 close beyond level by >= 2 bps
  D2 close_5bps  : first M1 close beyond level by >= 5 bps
  D3 close_1atr  : first M1 close beyond level by >= 1.0*ATR60 (ATR60 at
                   active-window start, fixed threshold)
Event depth/outcomes are measured relative to the original level value.
Also records prior intrabar wick-only touches of the level before the close
event (bars with high>level / low<level while close remains inside).

Output: data/research/rl/rl2a/events_<def-name>.csv.gz

Usage:
  python3 scripts/research/rl2a_build_events.py --def-name close_2bps --thresh-bps 2
  python3 scripts/research/rl2a_build_events.py --def-name close_5bps --thresh-bps 5
  python3 scripts/research/rl2a_build_events.py --def-name close_1atr --thresh-atr 1
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import random
import sys
import time
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

HORIZONS = [1, 5, 15, 30, 60, 120]
HMAX = max(HORIZONS)
BLOCK = 64
NAN = float("nan")

CORE_FIELDS = [
    "definition", "pair", "is_control", "level_type", "level_family", "side", "period",
    "event_key", "day_ord", "event_year", "weekday", "hour", "minute",
    "tod30", "session_pen", "depth_bps", "depth_atr", "width_atr",
    "delay_min", "level_age_min", "atr60_bps", "atr300_bps", "vol_ratio",
    "pre_move_60_bps", "pre_move_240_bps", "pre_path_eff60",
    "pen_bar_range_atr", "pen_vol_ratio",
    "level_value", "prior_wick_touches", "prior_wick_sweep",
]
METRIC_NAMES = ["fret", "mfe", "mae", "retin", "tret", "peff", "cons", "ropp"]
OUT_FIELDS = [f"{m}_{h}" for h in HORIZONS for m in METRIC_NAMES]
FIELDNAMES = CORE_FIELDS + OUT_FIELDS


def load_pair(sym):
    path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
    bars = CM.load_intraday_bars(path)
    keys = []
    highs = []
    lows = []
    closes = []
    vols = []
    day_cache = {}
    weekday_cache = {}
    ym_cache = {}

    sess_stats = {}
    day_stats = {}
    week_stats = {}
    month_stats = {}

    prev_key = None
    for day, minute, o, h, l, c, vol in bars:
        dord = day_cache.get(day)
        if dord is None:
            y = day // 10000
            mo = (day // 100) % 100
            da = day % 100
            dord = date(y, mo, da).toordinal()
            day_cache[day] = dord
        key = dord * 1440 + minute
        if prev_key is not None and key <= prev_key:
            continue  # skip duplicate/out-of-order minute
        prev_key = key
        idx = len(keys)
        keys.append(key)
        highs.append(h)
        lows.append(l)
        closes.append(c)
        vols.append(vol)
        # session classification
        if minute >= 1020:
            sdate = dord + 1
            sess = "asia"
        elif minute < 60:
            sdate = dord
            sess = "asia"
        elif minute < 480:
            sdate = dord
            sess = "london"
        else:
            sdate = dord
            sess = "ny"
        wk = weekday_cache.get(sdate)
        if wk is None:
            wk = date.fromordinal(sdate).weekday()
            weekday_cache[sdate] = wk
        wstart = sdate - wk
        ym = ym_cache.get(sdate)
        if ym is None:
            dt = date.fromordinal(sdate)
            ym = (dt.year, dt.month)
            ym_cache[sdate] = ym
        for stats, k in ((sess_stats, (sess, sdate)),
                         (day_stats, sdate),
                         (week_stats, wstart),
                         (month_stats, ym)):
            st = stats.get(k)
            if st is None:
                # [hi, lo, open, close, count, first_idx, last_idx, first_key, last_key]
                stats[k] = [h, l, o, c, 1, idx, idx, key, key]
            else:
                if h > st[0]:
                    st[0] = h
                if l < st[1]:
                    st[1] = l
                st[3] = c
                st[4] += 1
                st[6] = idx
                st[8] = key
    del bars
    return keys, highs, lows, closes, vols, sess_stats, day_stats, week_stats, month_stats


def period_from_ym(y, m):
    if y <= 2023:
        return "dev"
    if y <= 2025:
        return "val"
    return "legacy"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--tag", default="")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "rl/rl2a")
    ap.add_argument("--seed", type=int, default=20261227)
    ap.add_argument("--max-events-per-pair", type=int, default=0,
                    help="debug cap (0=no cap)")
    ap.add_argument("--def-name", required=True)
    ap.add_argument("--thresh-bps", type=float, default=0.0)
    ap.add_argument("--thresh-atr", type=float, default=0.0)
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    fname = f"events_{args.def_name}.csv.gz" if not args.tag else f"events_{args.def_name}_{args.tag}.csv.gz"
    out_path = out_dir / fname
    t0 = time.time()
    total_events = 0
    total_controls = 0
    stats_by_type = defaultdict(lambda: [0, 0])  # actual, control
    with gzip.open(out_path, "wt", newline="", encoding="utf-8", compresslevel=6) as gz:
        writer = csv.DictWriter(gz, fieldnames=FIELDNAMES, extrasaction="ignore",
                                restval="")
        writer.writeheader()
        for sym in symbols:
            tp = time.time()
            (keys, highs, lows, closes, vols, sess_stats, day_stats,
             week_stats, month_stats) = load_pair(sym)
            n = len(keys)
            if n < 1000:
                print(f"[{sym}] too few bars {n}", flush=True)
                continue
            # prefix sums: range, volume, abs close change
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
            # block max/min of closes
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

            def find_first_cross(level, side, start_idx, end_idx):
                if start_idx >= end_idx:
                    return None
                if side == 1:
                    b = start_idx // BLOCK
                    lastb = (end_idx - 1) // BLOCK
                    while b <= lastb:
                        if bmax[b] > level:
                            lo = max(start_idx, b * BLOCK)
                            hi = min(end_idx, (b + 1) * BLOCK)
                            prev_close = closes[lo - 1] if lo > 0 else -1e300
                            for j in range(lo, hi):
                                cj = closes[j]
                                if cj > level and prev_close <= level:
                                    return j
                                prev_close = cj
                        b += 1
                else:
                    b = start_idx // BLOCK
                    lastb = (end_idx - 1) // BLOCK
                    while b <= lastb:
                        if bmin[b] < level:
                            lo = max(start_idx, b * BLOCK)
                            hi = min(end_idx, (b + 1) * BLOCK)
                            prev_close = closes[lo - 1] if lo > 0 else 1e300
                            for j in range(lo, hi):
                                cj = closes[j]
                                if cj < level and prev_close >= level:
                                    return j
                                prev_close = cj
                        b += 1
                return None

            def atr_at(i, window):
                if i + 1 - window < 0:
                    return NAN
                return (pr[i + 1] - pr[i + 1 - window]) / window

            def period_of_key(key):
                do = key // 1440
                dt = date.fromordinal(do)
                return period_from_ym(dt.year, dt.month)

            def session_of_key(key):
                m = key % 1440
                if m >= 1020 or m < 60:
                    return "asia"
                if m < 480:
                    return "london"
                return "ny"

            def make_outcomes(i, p0, level, side, width_price, atr60):
                out = {}
                for h in HORIZONS:
                    out[f"fret_{h}"] = NAN
                    out[f"mfe_{h}"] = NAN
                    out[f"mae_{h}"] = NAN
                    out[f"retin_{h}"] = -1
                    out[f"tret_{h}"] = -1
                    out[f"peff_{h}"] = NAN
                    out[f"cons_{h}"] = NAN
                    out[f"ropp_{h}"] = -1
                max_fav = 0.0
                max_adv = 0.0
                path_abs = 0.0
                cons_cnt = 0
                ret_found = None
                opp_found = None
                opp_level = None
                if width_price is not None and width_price >= 0:
                    opp_level = level - side * width_price
                prev_c = closes[i]
                for k in range(1, HMAX + 1):
                    j = i + k
                    if j >= n:
                        break
                    if keys[j] - keys[j - 1] > 240:
                        break
                    c = closes[j]
                    hi = highs[j]
                    lo = lows[j]
                    if side == 1:
                        fav = hi - p0
                        adv = p0 - lo
                        if ret_found is None and c <= level:
                            ret_found = k
                        if opp_level is not None and opp_found is None and c <= opp_level:
                            opp_found = k
                    else:
                        fav = p0 - lo
                        adv = hi - p0
                        if ret_found is None and c >= level:
                            ret_found = k
                        if opp_level is not None and opp_found is None and c >= opp_level:
                            opp_found = k
                    if fav > max_fav:
                        max_fav = fav
                    if adv > max_adv:
                        max_adv = adv
                    path_abs += abs(c - prev_c)
                    prev_c = c
                    if abs(c - p0) <= 0.25 * atr60:
                        cons_cnt += 1
                    if k in HORIZONS:
                        out[f"fret_{k}"] = side * (c - p0) / p0 * 1e4
                        out[f"mfe_{k}"] = max_fav / p0 * 1e4
                        out[f"mae_{k}"] = max_adv / p0 * 1e4
                        out[f"retin_{k}"] = 1 if ret_found is not None else 0
                        out[f"tret_{k}"] = ret_found if ret_found is not None else -1
                        out[f"peff_{k}"] = abs(c - p0) / path_abs if path_abs > 0 else 0.0
                        out[f"cons_{k}"] = cons_cnt / k
                        out[f"ropp_{k}"] = (1 if opp_found is not None else 0
                                            if opp_level is not None else -1)
                return out

            def context(i, side, level_value, avail_key, width_price, is_control):
                c0 = closes[i]
                a60 = atr_at(i, 60)
                a300 = atr_at(i, 300)
                depth_price = side * (c0 - level_value)
                depth_bps = depth_price / c0 * 1e4
                depth_atr = depth_price / a60 if a60 and a60 > 0 else NAN
                width_atr = (width_price / a60
                             if (width_price is not None and a60 and a60 > 0) else -1)
                delay = keys[i] - avail_key if (avail_key is not None and not is_control) else -1
                pre60 = (side * (c0 - closes[i - 60]) / c0 * 1e4) if i >= 60 else NAN
                pre240 = (side * (c0 - closes[i - 240]) / c0 * 1e4) if i >= 240 else NAN
                if i >= 60:
                    path_sum = pab[i] - pab[i - 60]
                    pre_pe = abs(c0 - closes[i - 60]) / path_sum if path_sum > 0 else 0.0
                else:
                    pre_pe = NAN
                vol_mean = (pv[i + 1] - pv[i + 1 - 60]) / 60 if i >= 60 else NAN
                pen_vol_ratio = (vols[i] / (vol_mean + 1e-9)) if i >= 60 else NAN
                key = keys[i]
                do = key // 1440
                minute = key % 1440
                dt = date.fromordinal(do)
                base = {
                    "pair": sym, "is_control": 1 if is_control else 0,
                    "side": side, "event_key": key, "day_ord": do,
                    "event_year": dt.year, "weekday": dt.weekday(),
                    "hour": minute // 60, "minute": minute,
                    "tod30": minute // 30,
                    "session_pen": session_of_key(key),
                    "period": period_from_ym(dt.year, dt.month),
                    "depth_bps": depth_bps, "depth_atr": depth_atr,
                    "width_atr": width_atr,
                    "delay_min": delay if delay >= 0 else -1,
                    "level_age_min": delay if delay >= 0 else -1,
                    "atr60_bps": (a60 / c0 * 1e4) if a60 and a60 > 0 else NAN,
                    "atr300_bps": (a300 / c0 * 1e4) if a300 and a300 > 0 else NAN,
                    "vol_ratio": (a60 / a300 if (a60 and a300 and a300 > 0) else NAN),
                    "pre_move_60_bps": pre60,
                    "pre_move_240_bps": pre240,
                    "pre_path_eff60": pre_pe,
                    "pen_bar_range_atr": ((highs[i] - lows[i]) / a60
                                          if a60 and a60 > 0 else NAN),
                    "pen_vol_ratio": pen_vol_ratio,
                }
                return base, depth_price

            events = []
            pair_levels = 0

            def process_level(level_type, family, value, side, start_key, end_key,
                              avail_key, width_price):
                nonlocal pair_levels
                if value is None or not (value > 0):
                    return
                si = bisect_left(keys, start_key)
                ei = bisect_left(keys, end_key)
                if si >= ei:
                    return
                if args.thresh_bps > 0:
                    cross_level = value * (1.0 + side * args.thresh_bps / 1e4)
                elif args.thresh_atr > 0:
                    if si < 60:
                        return
                    a_start = atr_at(si, 60)
                    if not (a_start and math.isfinite(a_start) and a_start > 0):
                        return
                    cross_level = value + side * args.thresh_atr * a_start
                else:
                    cross_level = value
                j = find_first_cross(cross_level, side, si, ei)
                if j is None or j < 300:
                    return
                pair_levels += 1
                a60 = atr_at(j, 60)
                if not (a60 and a60 > 0):
                    return
                base, depth_price = context(j, side, value, avail_key if avail_key is not None else start_key,
                                            width_price, False)
                if not (depth_price > 0) or not math.isfinite(base["depth_atr"]):
                    return
                # prior intrabar wick-only touches before the close event
                wick_touches = 0
                if side == 1:
                    for t in range(si, j):
                        if closes[t] <= value and highs[t] > value:
                            wick_touches += 1
                else:
                    for t in range(si, j):
                        if closes[t] >= value and lows[t] < value:
                            wick_touches += 1
                base["definition"] = args.def_name
                base["level_value"] = value
                base["prior_wick_touches"] = wick_touches
                base["prior_wick_sweep"] = 1 if wick_touches > 0 else 0
                base["level_type"] = level_type
                base["level_family"] = family
                base.update(make_outcomes(j, closes[j], value, side, width_price, a60))
                base["_idx"] = j
                base["_depth_price"] = depth_price
                base["_width_price"] = width_price if width_price is not None else None
                base["_key"] = keys[j]
                events.append(base)

            # ---- session levels ----
            for (sess, sdate), st in sess_stats.items():
                if st[4] < 30:
                    continue
                hi, lo, op, cl, cnt, fi, li, fk, lk = st
                width = hi - lo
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
                process_level(f"{sess}_high", "session", hi, 1, start_key, end_key, avail, width)
                process_level(f"{sess}_low", "session", lo, -1, start_key, end_key, avail, width)

            # ---- daily levels ----
            day_keys = sorted(day_stats)
            for di, D in enumerate(day_keys):
                st = day_stats[D]
                if st[4] < 200:
                    continue
                hi, lo, op, cl, cnt, fi, li, fk, lk = st
                start_key = (D - 1) * 1440 + 1020
                end_key = D * 1440 + 1020
                prev = day_stats.get(day_keys[di - 1]) if di > 0 else None
                if (prev is not None and prev[4] >= 200
                        and D - day_keys[di - 1] <= 7):
                    p_hi, p_lo, p_op, p_cl, p_cnt, p_fi, p_li, p_fk, p_lk = prev
                    width = p_hi - p_lo
                    process_level("prev_day_high", "daily", p_hi, 1, start_key, end_key, start_key, width)
                    process_level("prev_day_low", "daily", p_lo, -1, start_key, end_key, start_key, width)
                    process_level("prev_day_open", "daily", p_op, 1, start_key, end_key, start_key, None)
                    process_level("prev_day_open", "daily", p_op, -1, start_key, end_key, start_key, None)
                    process_level("prev_day_close", "daily", p_cl, 1, start_key, end_key, start_key, None)
                    process_level("prev_day_close", "daily", p_cl, -1, start_key, end_key, start_key, None)
                # current FX day open (known after first bar)
                process_level("day_open", "daily", op, 1, fk + 1, end_key, fk, None)
                process_level("day_open", "daily", op, -1, fk + 1, end_key, fk, None)

            # ---- weekly levels ----
            for wstart, st in week_stats.items():
                if st[4] < 500:
                    continue
                hi, lo, op, cl, cnt, fi, li, fk, lk = st
                start_key = (wstart - 1) * 1440 + 1020
                end_key = (wstart + 4) * 1440 + 1020
                prev = week_stats.get(wstart - 7)
                if prev is not None and prev[4] >= 500:
                    p_hi, p_lo, p_op, p_cl, p_cnt, p_fi, p_li, p_fk, p_lk = prev
                    width = p_hi - p_lo
                    process_level("prev_week_high", "weekly", p_hi, 1, start_key, end_key, start_key, width)
                    process_level("prev_week_low", "weekly", p_lo, -1, start_key, end_key, start_key, width)
                    process_level("prev_week_close", "weekly", p_cl, 1, start_key, end_key, start_key, None)
                    process_level("prev_week_close", "weekly", p_cl, -1, start_key, end_key, start_key, None)
                process_level("week_open", "weekly", op, 1, fk + 1, end_key, fk, None)
                process_level("week_open", "weekly", op, -1, fk + 1, end_key, fk, None)

            # ---- monthly levels ----
            for (yy, mm), st in month_stats.items():
                if st[4] < 1000:
                    continue
                hi, lo, op, cl, cnt, fi, li, fk, lk = st
                start_key = fk
                end_key = lk + 1
                py, pm = (yy - 1, 12) if mm == 1 else (yy, mm - 1)
                prev = month_stats.get((py, pm))
                if prev is not None and prev[4] >= 1000:
                    p_hi, p_lo, p_op, p_cl, p_cnt, p_fi, p_li, p_fk, p_lk = prev
                    width = p_hi - p_lo
                    process_level("prev_month_high", "monthly", p_hi, 1, start_key, end_key, start_key, width)
                    process_level("prev_month_low", "monthly", p_lo, -1, start_key, end_key, start_key, width)
                    process_level("prev_month_close", "monthly", p_cl, 1, start_key, end_key, start_key, None)
                    process_level("prev_month_close", "monthly", p_cl, -1, start_key, end_key, start_key, None)
                process_level("month_open", "monthly", op, 1, fk + 1, end_key, fk, None)
                process_level("month_open", "monthly", op, -1, fk + 1, end_key, fk, None)

            if args.max_events_per_pair and len(events) > args.max_events_per_pair:
                rng_cap = random.Random(args.seed)
                events = rng_cap.sample(events, args.max_events_per_pair)

            # ---- matched controls ----
            mask = bytearray(n)
            for ev in events:
                idx = ev["_idx"]
                lo = max(0, idx - 5)
                hi = min(n, idx + 6)
                mask[lo:hi] = b"\x01" * (hi - lo)
            # ATR60 quintile cuts from sampled bars
            sample_atr = []
            step = max(1, (n - 400) // 400000)
            for i in range(300, n - 120, step):
                a = atr_at(i, 60)
                if a and a > 0 and math.isfinite(a):
                    sample_atr.append(a)
            sample_atr.sort()
            if sample_atr:
                cuts = [sample_atr[int(len(sample_atr) * q / 5)] for q in (1, 2, 3, 4)]
            else:
                cuts = [0.0, 0.0, 0.0, 0.0]
            pools = defaultdict(list)
            # Precompute day/year period cache per day ordinal
            period_cache = {}
            week_cache = {}
            for i in range(300, n):
                if mask[i]:
                    continue
                a = atr_at(i, 60)
                if not (a and a > 0 and math.isfinite(a)):
                    continue
                vq = bisect_right(cuts, a)
                key = keys[i]
                do = key // 1440
                per = period_cache.get(do)
                if per is None:
                    dt = date.fromordinal(do)
                    per = period_from_ym(dt.year, dt.month)
                    period_cache[do] = per
                pools[(key % 1440 // 30, vq, per)].append(i)
            rng = random.Random(args.seed + sum(ord(ch) for ch in sym))
            # event period/vq helper
            control_rows = []
            fallback = 0
            for ev in events:
                ev_atr = atr_at(ev["_idx"], 60)
                ev_vq = bisect_right(cuts, ev_atr)
                ev_tod = (ev["_key"] % 1440) // 30
                ev_per = ev["period"]
                pool = pools.get((ev_tod, ev_vq, ev_per))
                if not pool:
                    # fallback: same vq/period any tod; then any pool same period
                    cand = []
                    for (t, v, p), lst in pools.items():
                        if p == ev_per and v == ev_vq:
                            cand = lst
                            break
                    if not cand:
                        for (t, v, p), lst in pools.items():
                            if p == ev_per:
                                cand = lst
                                break
                    pool = cand
                    fallback += 1
                if not pool:
                    continue
                ci = rng.choice(pool)
                side = ev["side"]
                p0 = closes[ci]
                depth_price = ev["_depth_price"]
                lc = p0 - side * depth_price
                a60 = atr_at(ci, 60)
                if not (a60 and a60 > 0):
                    continue
                width_price = ev["_width_price"]
                base, _ = context(ci, side, lc, None, width_price, True)
                if abs(base["depth_bps"]) <= 0:
                    continue
                base["definition"] = args.def_name
                base["level_type"] = ev["level_type"]
                base["level_family"] = ev["level_family"]
                base["level_value"] = lc
                base["prior_wick_touches"] = 0
                base["prior_wick_sweep"] = 0
                # store event depth/width in control row as matched values
                base["depth_bps"] = ev["depth_bps"]
                base["depth_atr"] = ev["depth_atr"]
                base["width_atr"] = ev["width_atr"]
                base.update(make_outcomes(ci, p0, lc, side, width_price, a60))
                control_rows.append(base)

            # write rows
            for ev in events:
                row = {k: v for k, v in ev.items() if not k.startswith("_")}
                writer.writerow(row)
                stats_by_type[(ev["level_type"], ev["side"])][0] += 1
            for cr in control_rows:
                writer.writerow(cr)
                stats_by_type[(cr["level_type"], cr["side"])][1] += 1
            total_events += len(events)
            total_controls += len(control_rows)
            print(f"[{sym}] bars={n} levels_triggered={pair_levels} events={len(events)} "
                  f"controls={len(control_rows)} fallback_controls={fallback} "
                  f"elapsed={time.time()-tp:.1f}s total={time.time()-t0:.1f}s",
                  flush=True)
            # free big objects
            del keys, highs, lows, closes, vols, pr, pv, pab, bmax, bmin
            del sess_stats, day_stats, week_stats, month_stats, events, control_rows, pools, mask
    print(f"Wrote {out_path} events={total_events} controls={total_controls} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
