#!/usr/bin/env python3
"""PP-2 — Multi-resolution event-path decomposition (preserves RL-1 event identities).

Frozen RL-1 FX7 M1 events (is_control=0). For every event, follow the forward
M1 close path up to 480 observed M1 bars (stop at >240m gap), and build
event-anchored paths at M1, M5, M15, M30, H1, H4. Event-anchored bar closes are
the M1 closes at boundaries k = m*R after the event bar close; no pre-event
partial bar is used.

Definitions (pre-registered in research/pp/registry.csv):
  R60 = pre-event 60-min high-low range (M1 bars ending at event bar) / P0 bps (floor 0.5).
  Primary reversal: first boundary close retracing from running d0 extreme by
     1.0 * R60 (d0 = penetration direction). Sensitivity: 0.5 and 1.5 R60,
     fixed 5 and 10 bps, impulse-relative max(0.5*|pre_move_60|,0.25*R60),
     persistence inside level 5/15 consecutive closes, structural pivot
     sequence (higher-low+higher-high for d0=-1; lower-high+lower-low for d0=+1).
  DC leg decomposition threshold theta_leg = 0.25 * R60.
  Metrics: reversal times per definition, leg counts/magnitudes, continuation
  weakening, pullback deepening, horizon path metrics at 240/480m, hidden M1
  opposing moves/legs inside resolution bars, internal path efficiency.

Output: one CSV.gz per resolution in data/research/pp/pp2/.

Usage:
  python3 scripts/research/pp2_build_metrics.py --max-events 1000 --tag test
  python3 scripts/research/pp2_build_metrics.py
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
import time
from bisect import bisect_left
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

RESOLUTIONS = [("M1", 1), ("M5", 5), ("M15", 15), ("M30", 30), ("H1", 60), ("H4", 240)]
MAX_BARS = 480
HORIZONS = (240, 480)

CORE_FIELDS = [
    "event_id", "pair", "event_key", "level_type", "side", "period",
    "resolution", "bar_minutes", "avail_m1", "n_bars", "window_min",
    "r60_bps", "pre_move_60_bps", "pre_move_60_abs_bps", "pre_path_eff60",
    "depth_bps", "atr60_bps",
]
METRIC_FIELDS = [
    "tt_rev_r60_05", "tt_rev_r60_10", "tt_rev_r60_15",
    "tt_rev_fixed5", "tt_rev_fixed10", "tt_rev_imp50",
    "tt_persist5", "tt_persist15", "tt_struct",
    "max_retracement_bps",
    "n_legs", "n_counter_legs", "n_cont_legs", "n_new_extremes",
    "first_counter_time_min", "first_counter_confirm_min",
    "counter_mag_first_bps", "counter_mag_max_bps", "counter_mag_last_bps",
    "cont_mag_first_bps", "cont_mag_max_bps", "cont_mag_last_bps",
    "counter_deepening", "cont_weakening",
    "n_counter_legs_pre_rev",
    "frac_m1_opposite", "mean_internal_eff", "n_opposing_m1_legs",
    "frac_bars_opposing_m1_leg",
    "fret_240", "fret_480", "max_adv_240", "max_adv_480",
    "max_fav_240", "max_fav_480", "peff_240", "peff_480",
    "max_retr_240", "max_retr_480", "range_r60_240", "range_r60_480",
]
FIELDNAMES = CORE_FIELDS + METRIC_FIELDS


def load_pair_bars(sym):
    path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
    bars = CM.load_intraday_bars(path)
    keys = []
    highs = []
    lows = []
    closes = []
    day_cache = {}
    prev_key = None
    from datetime import date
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
            continue
        prev_key = key
        keys.append(key)
        highs.append(h)
        lows.append(l)
        closes.append(c)
    del bars
    n = len(keys)
    # valid_end[i]: last index reachable without gap >240m
    valid_end = [0] * n
    valid_end[n - 1] = n - 1
    for i in range(n - 2, -1, -1):
        if keys[i + 1] - keys[i] > 240:
            valid_end[i] = i
        else:
            valid_end[i] = valid_end[i + 1]
    return keys, highs, lows, closes, valid_end


def empty_metrics():
    d = {}
    for f in METRIC_FIELDS:
        if f in ("tt_rev_r60_05", "tt_rev_r60_10", "tt_rev_r60_15",
                 "tt_rev_fixed5", "tt_rev_fixed10", "tt_rev_imp50",
                 "tt_persist5", "tt_persist15", "tt_struct",
                 "first_counter_time_min", "first_counter_confirm_min"):
            d[f] = -1
        elif f in ("n_legs", "n_counter_legs", "n_cont_legs", "n_new_extremes",
                   "counter_deepening", "cont_weakening", "n_counter_legs_pre_rev",
                   "n_opposing_m1_legs"):
            d[f] = 0
        else:
            d[f] = float("nan")
    return d


def structural_time(legs, d0):
    """Causal structural reversal from alternating legs (confirm times)."""
    last_low = None
    last_high = None
    higher_low = False
    lower_high = False
    for (leg_dir, start_k, end_k, confirm_k, start_p, end_p) in legs:
        if leg_dir == -1:
            # down leg ends at pivot low
            if d0 == -1:
                if last_low is not None and end_p > last_low:
                    higher_low = True
                last_low = end_p
            else:  # d0==+1 bearish: lower low after lower high
                if last_low is not None and end_p < last_low and lower_high:
                    return confirm_k
                last_low = end_p
        else:
            # up leg ends at pivot high
            if d0 == -1:
                if last_high is not None and end_p > last_high and higher_low:
                    return confirm_k
                last_high = end_p
            else:
                if last_high is not None and end_p < last_high:
                    lower_high = True
                last_high = end_p
    return -1


def process_resolution(bcloses, times, p0, d0, level, r60, thresholds, theta_leg_price,
                       pab_path=None, ppos_path=None, pneg_path=None):
    m = empty_metrics()
    n = len(bcloses)
    if n == 0:
        return m, [], (pab_path, ppos_path, pneg_path)
    if pab_path is None:
        # M1 path: build prefix path/positive/negative arrays in this pass
        pab_path = [0.0] * (n + 1)
        ppos_path = [0] * (n + 1)
        pneg_path = [0] * (n + 1)
        prev_c = p0
        for idx in range(n):
            c = bcloses[idx]
            diff = c - prev_c
            pab_path[idx + 1] = pab_path[idx] + abs(diff)
            ppos_path[idx + 1] = ppos_path[idx] + (1 if diff > 0 else 0)
            pneg_path[idx + 1] = pneg_path[idx] + (1 if diff < 0 else 0)
            prev_c = c
    # horizon cumulative states
    max_c = p0
    min_c = p0
    max_adv0 = 0.0
    max_fav0 = 0.0
    # d0-running extreme and primary retracement thresholds
    ext = p0
    max_retr = 0.0
    # thresholds list of (field, thr_bps)
    tt_vals = {name: -1 for name, _ in thresholds}
    # persistence inside level
    inside_run = 0
    tt_p5 = -1
    tt_p15 = -1
    # DC legs
    leg_dir = 0
    leg_start_p = p0
    leg_start_k = 0
    leg_ext = p0
    leg_ext_k = 0
    legs = []

    for idx in range(n):
        c = bcloses[idx]
        k = times[idx]
        # retracement from running d0 extreme
        if d0 * (c - ext) > 0:
            ext = c
        else:
            adv = -d0 * (c - ext) / p0 * 1e4
            if adv > max_retr:
                max_retr = adv
            for name, thr in thresholds:
                if tt_vals[name] == -1 and adv >= thr:
                    tt_vals[name] = k
        # persistence inside level
        if d0 * (c - level) <= 0:
            inside_run += 1
            if inside_run >= 5 and tt_p5 == -1:
                tt_p5 = k
            if inside_run >= 15 and tt_p15 == -1:
                tt_p15 = k
        else:
            inside_run = 0
        # horizon path metrics
        if c > max_c:
            max_c = c
        if c < min_c:
            min_c = c
        dd = d0 * (c - p0) / p0 * 1e4
        if dd < 0 and -dd > max_adv0:
            max_adv0 = -dd
        if dd > max_fav0:
            max_fav0 = dd
        if k in HORIZONS:
            path_sum = pab_path[k] if k < len(pab_path) else 0.0
            m[f"fret_{k}"] = dd
            m[f"max_adv_{k}"] = max_adv0
            m[f"max_fav_{k}"] = max_fav0
            m[f"peff_{k}"] = abs(c - p0) / path_sum if path_sum > 0 else 0.0
            m[f"max_retr_{k}"] = max_retr
            m[f"range_r60_{k}"] = ((max_c - min_c) / p0 * 1e4 / r60) if r60 > 0 else float("nan")
        # DC leg state
        if leg_dir == 0:
            if c > p0:
                leg_dir = 1
                leg_start_p = p0
                leg_start_k = 0
                leg_ext = c
                leg_ext_k = k
            elif c < p0:
                leg_dir = -1
                leg_start_p = p0
                leg_start_k = 0
                leg_ext = c
                leg_ext_k = k
        elif leg_dir == 1:
            if c > leg_ext:
                leg_ext = c
                leg_ext_k = k
            elif leg_ext - c >= theta_leg_price:
                legs.append((1, leg_start_k, leg_ext_k, k, leg_start_p, leg_ext))
                leg_start_p = leg_ext
                leg_start_k = leg_ext_k
                leg_dir = -1
                leg_ext = c
                leg_ext_k = k
        else:
            if c < leg_ext:
                leg_ext = c
                leg_ext_k = k
            elif c - leg_ext >= theta_leg_price:
                legs.append((-1, leg_start_k, leg_ext_k, k, leg_start_p, leg_ext))
                leg_start_p = leg_ext
                leg_start_k = leg_ext_k
                leg_dir = 1
                leg_ext = c
                leg_ext_k = k

    for name, val in tt_vals.items():
        m[name] = val
    m["tt_persist5"] = tt_p5
    m["tt_persist15"] = tt_p15
    m["max_retracement_bps"] = max_retr
    m["tt_struct"] = structural_time(legs, d0)
    m["n_legs"] = len(legs)
    counter = []
    cont = []
    new_ext = 0
    run_ext = p0
    first_counter_time = -1
    first_counter_confirm = -1
    for leg in legs:
        leg_dir_i, start_k, end_k, confirm_k, start_p, end_p = leg
        mag = abs(end_p - start_p) / p0 * 1e4
        if leg_dir_i != d0:
            counter.append((leg, mag))
            if first_counter_time == -1:
                first_counter_time = end_k
                first_counter_confirm = confirm_k
        else:
            cont.append((leg, mag))
            if d0 * (end_p - run_ext) > 0:
                new_ext += 1
                run_ext = end_p
    m["n_counter_legs"] = len(counter)
    m["n_cont_legs"] = len(cont)
    m["n_new_extremes"] = new_ext
    m["first_counter_time_min"] = first_counter_time
    m["first_counter_confirm_min"] = first_counter_confirm
    if counter:
        cmags = [x[1] for x in counter]
        m["counter_mag_first_bps"] = cmags[0]
        m["counter_mag_max_bps"] = max(cmags)
        m["counter_mag_last_bps"] = cmags[-1]
        m["counter_deepening"] = 1 if len(cmags) >= 2 and cmags[-1] > cmags[0] else 0
    if cont:
        ctags = [x[1] for x in cont]
        m["cont_mag_first_bps"] = ctags[0]
        m["cont_mag_max_bps"] = max(ctags)
        m["cont_mag_last_bps"] = ctags[-1]
        m["cont_weakening"] = 1 if len(ctags) >= 2 and ctags[-1] < ctags[0] else 0
    # counter legs started before primary reversal (or all if no reversal)
    tt_prim = m["tt_rev_r60_10"]
    if tt_prim > 0:
        m["n_counter_legs_pre_rev"] = sum(1 for (leg, _) in counter if leg[1] < tt_prim)
    else:
        m["n_counter_legs_pre_rev"] = len(counter)
    return m, legs, (pab_path, ppos_path, pneg_path)


def round_metrics(row):
    # leave numeric values but round floats to reduce CSV size
    for k, v in list(row.items()):
        if isinstance(v, float):
            if not math.isfinite(v):
                row[k] = ""
            else:
                row[k] = round(v, 6)
    return row


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--events", type=Path,
                    default=CM.OUT_ROOT / "rl/rl1/events.csv.gz")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "pp/pp2")
    ap.add_argument("--tag", default="")
    ap.add_argument("--max-events", type=int, default=0,
                    help="debug cap per pair (0=all)")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"_{args.tag}" if args.tag else ""
    t0 = time.time()

    # Load frozen RL-1 events only, grouped by pair
    events_by_pair = defaultdict(list)
    with gzip.open(args.events, "rt", newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["is_control"] != "0":
                continue
            pair = row["pair"]
            ev = {
                "pair": pair,
                "event_key": int(row["event_key"]),
                "level_type": row["level_type"],
                "side": int(row["side"]),
                "period": row["period"],
                "depth_bps": float(row["depth_bps"]) if row["depth_bps"] != "" else float("nan"),
                "atr60_bps": float(row["atr60_bps"]) if row["atr60_bps"] != "" else float("nan"),
                "pre_move_60_bps": float(row["pre_move_60_bps"]) if row["pre_move_60_bps"] != "" else float("nan"),
                "pre_path_eff60": float(row["pre_path_eff60"]) if row["pre_path_eff60"] != "" else float("nan"),
            }
            ev["event_id"] = f"{pair}|{ev['event_key']}|{ev['level_type']}|{ev['side']}"
            events_by_pair[pair].append(ev)
    print("loaded events by pair:", {k: len(v) for k, v in events_by_pair.items()},
          flush=True)

    writers = {}
    handles = {}
    for rname, _ in RESOLUTIONS:
        p = out_dir / f"pp2_{rname}{suffix}.csv.gz"
        h = gzip.open(p, "wt", newline="", encoding="utf-8", compresslevel=6)
        w = csv.DictWriter(h, fieldnames=FIELDNAMES, extrasaction="ignore", restval="")
        w.writeheader()
        handles[rname] = h
        writers[rname] = w

    total_rows = 0
    for pair in sorted(events_by_pair):
        tp = time.time()
        keys, highs, lows, closes, valid_end = load_pair_bars(pair)
        n = len(keys)
        evs = events_by_pair[pair]
        if args.max_events and len(evs) > args.max_events:
            # deterministic stride sample for debug
            step = max(1, len(evs) // args.max_events)
            evs = evs[::step][:args.max_events]
        pair_rows = 0
        for ev in evs:
            key = ev["event_key"]
            i = bisect_left(keys, key)
            if i >= n or keys[i] != key:
                continue
            p0 = closes[i]
            if not (p0 > 0):
                continue
            d0 = ev["side"]
            depth_price = abs(ev["depth_bps"]) / 1e4 * p0
            if not math.isfinite(depth_price) or depth_price <= 0:
                continue
            level = p0 - d0 * depth_price
            # pre-event R60 range
            if i < 60:
                continue
            hi60 = -1e300
            lo60 = 1e300
            for j in range(i - 59, i + 1):
                hj = highs[j]; lj = lows[j]
                if hj > hi60:
                    hi60 = hj
                if lj < lo60:
                    lo60 = lj
            r60 = (hi60 - lo60) / p0 * 1e4
            if not math.isfinite(r60) or r60 <= 0:
                continue
            r60_eff = max(r60, 0.5)
            # pre-move 60 magnitude
            if i >= 60:
                pre_abs = abs(closes[i] - closes[i - 60]) / p0 * 1e4
            else:
                pre_abs = abs(ev["pre_move_60_bps"]) if math.isfinite(ev["pre_move_60_bps"]) else 0.0
            avail = min(MAX_BARS, valid_end[i] - i)
            if avail < 1:
                continue
            thresholds = [
                ("tt_rev_r60_05", 0.5 * r60_eff),
                ("tt_rev_r60_10", 1.0 * r60_eff),
                ("tt_rev_r60_15", 1.5 * r60_eff),
                ("tt_rev_fixed5", 5.0),
                ("tt_rev_fixed10", 10.0),
                ("tt_rev_imp50", max(0.5 * pre_abs, 0.25 * r60_eff)),
            ]
            theta_leg_price = 0.25 * r60_eff / 1e4 * p0
            m1_legs = None
            m1_prefix = None
            res_outputs = {}
            for rname, R in RESOLUTIONS:
                nb = avail // R
                if nb <= 0:
                    res_outputs[rname] = (R, 0, empty_metrics(), [])
                    continue
                bcloses = [closes[i + m * R] for m in range(1, nb + 1)]
                times = [m * R for m in range(1, nb + 1)]
                if R == 1:
                    res_metrics, legs, m1_prefix = process_resolution(
                        bcloses, times, p0, d0, level, r60_eff, thresholds,
                        theta_leg_price, None, None, None)
                    m1_legs = legs
                else:
                    pab, ppos, pneg = m1_prefix
                    res_metrics, legs, _ = process_resolution(
                        bcloses, times, p0, d0, level, r60_eff, thresholds,
                        theta_leg_price, pab, ppos, pneg)
                res_outputs[rname] = (R, nb, res_metrics, bcloses)
            # write rows for all resolutions, including hidden M1 structure
            for rname, R in RESOLUTIONS:
                nb_avail = avail // R
                if nb_avail > 0:
                    R_, nb, mets, bcloses = res_outputs[rname]
                else:
                    R_, nb, mets, bcloses = R, 0, empty_metrics(), []
                # hidden structure for R>1 (independent of whether any M1 leg exists)
                if R > 1 and nb > 0:
                    bar_dirs = []
                    prev_c = p0
                    for c in bcloses:
                        bar_dirs.append(1 if c > prev_c else (-1 if c < prev_c else 0))
                        prev_c = c
                    opposing = 0
                    bars_with = set()
                    if m1_legs:
                        for leg in m1_legs:
                            end_k = leg[2]
                            if end_k <= 0:
                                continue
                            bm = (end_k - 1) // R + 1
                            if 1 <= bm <= nb:
                                bdir = bar_dirs[bm - 1]
                                if bdir != 0 and leg[0] != bdir:
                                    opposing += 1
                                    bars_with.add(bm)
                    mets["n_opposing_m1_legs"] = opposing
                    mets["frac_bars_opposing_m1_leg"] = len(bars_with) / nb
                    pab, ppos, pneg = m1_prefix
                    opp_total = 0
                    total_nz = 0
                    eff_sum = 0.0
                    prev_c = p0
                    for bm in range(1, nb + 1):
                        k1 = bm * R
                        k0 = k1 - R
                        c_end = bcloses[bm - 1]
                        net = c_end - prev_c
                        pcount = ppos[k1] - ppos[k0]
                        ncount = pneg[k1] - pneg[k0]
                        nz = pcount + ncount
                        if net > 0:
                            opp_total += ncount
                        elif net < 0:
                            opp_total += pcount
                        total_nz += nz
                        seg_abs = pab[k1] - pab[k0]
                        eff_sum += abs(net) / seg_abs if seg_abs > 0 else 1.0
                        prev_c = c_end
                    mets["frac_m1_opposite"] = opp_total / total_nz if total_nz > 0 else 0.0
                    mets["mean_internal_eff"] = eff_sum / nb
                row = {
                    "event_id": ev["event_id"], "pair": pair,
                    "event_key": key, "level_type": ev["level_type"],
                    "side": d0, "period": ev["period"],
                    "resolution": rname, "bar_minutes": R,
                    "avail_m1": avail, "n_bars": nb, "window_min": nb * R,
                    "r60_bps": round(r60, 6),
                    "pre_move_60_bps": round(ev["pre_move_60_bps"], 6) if math.isfinite(ev["pre_move_60_bps"]) else "",
                    "pre_move_60_abs_bps": round(pre_abs, 6),
                    "pre_path_eff60": round(ev["pre_path_eff60"], 6) if math.isfinite(ev["pre_path_eff60"]) else "",
                    "depth_bps": round(ev["depth_bps"], 6) if math.isfinite(ev["depth_bps"]) else "",
                    "atr60_bps": round(ev["atr60_bps"], 6) if math.isfinite(ev["atr60_bps"]) else "",
                }
                row.update(mets)
                writers[rname].writerow(round_metrics(row))
                total_rows += 1
            pair_rows += 1
        for h in handles.values():
            h.flush()
        del keys, highs, lows, closes, valid_end
        print(f"[{pair}] events={pair_rows} elapsed={time.time()-tp:.1f}s total={time.time()-t0:.1f}s",
              flush=True)
    for h in handles.values():
        h.close()
    print(f"Wrote pp2 resolution files in {out_dir} rows={total_rows} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
