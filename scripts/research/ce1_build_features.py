#!/usr/bin/env python3
"""CE-1 feature builder — conditional event context families.

Joins frozen RL-1 event metadata/penetration fields and PP-2C pre-event context
features, existing economic-calendar timing windows, seasonal features, market
condition distances (from FX7 M1), and penetration/confluence counts.

Outputs data/research/ce/ce1/ce1_events.csv.gz with baseline context_all (27)
plus four pre-registered CE families:
  seasonal (10): weekday dummies Mon-Thu, day/month/week-of-month sin/cos
  econ (7): high-impact or relevant-currency calendar flags/windows/count
      (existing calendar has timing/importance/kind only; no actual/consensus/surprise)
  market (6): volatility expansion ratios, position in 60/240 range, and
      directional distance to the favourable 60/240 extreme (normalized by range)
  penetration (7): delay, penetration bar range/volume, depth/range, same-bar
      multi-level count, 15m event clustering (confluence proxies)
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
import time
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import pp2_build_metrics as P2
import pp2c_build_features as B

BASELINE_FEATS = B.BASE_FEATS + B.FINE_FEATS + B.COARSE_FEATS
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
META_COLS = ["event_id", "pair", "event_key", "level_type", "period",
             "avail_m1", "tt_M1", "tt_H1", "tt_H4",
             "retin_60", "mae_60", "fret_60"]
FIELDNAMES = META_COLS + BASELINE_FEATS + SEASONAL_FEATS + ECON_FEATS + \
    MARKET_FEATS + PEN_FEATS


def parse_ny_key(s):
    # "YYYY.MM.DD HH:MM:SS"
    try:
        y = int(s[0:4]); mo = int(s[5:7]); d = int(s[8:10])
        hh = int(s[11:13]); mm = int(s[14:16])
        return date(y, mo, d).toordinal() * 1440 + hh * 60 + mm
    except Exception:
        return None


def load_news():
    high_times = []
    by_cur = defaultdict(list)
    med_times = []  # unused keep separation
    for path in (CM.NEWS_FILE.parent / "fvg_news_early.csv", CM.NEWS_FILE):
        if not path.exists():
            continue
        with open(path, newline="", encoding="utf-8") as f:
            r = csv.DictReader(f)
            for row in r:
                k = parse_ny_key(row.get("ny_time", ""))
                if k is None:
                    continue
                try:
                    imp = int(row.get("importance", "0"))
                except ValueError:
                    continue
                if imp == 3:
                    high_times.append(k)
                    cur = (row.get("currency") or "").strip().upper()
                    if cur:
                        by_cur[cur].append(k)
    high_times.sort()
    for cur in by_cur:
        by_cur[cur].sort()
    return high_times, by_cur


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pp2c-dir", type=Path, default=CM.OUT_ROOT / "pp/pp2c")
    ap.add_argument("--rl1-events", type=Path,
                    default=CM.OUT_ROOT / "rl/rl1/events.csv.gz")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "ce/ce1")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # RL-1 event fields and per-pair event-key lists for confluence/clustering
    rl1_meta = {}
    pair_keys = defaultdict(list)
    with gzip.open(args.rl1_events, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if row["is_control"] != "0":
                continue
            eid = f"{row['pair']}|{row['event_key']}|{row['level_type']}|{row['side']}"
            def ff(k):
                v = row.get(k, "")
                try:
                    return float(v) if v not in ("", None) else float("nan")
                except ValueError:
                    return float("nan")
            rl1_meta[eid] = {
                "delay_min": ff("delay_min"),
                "pen_bar_range_atr": ff("pen_bar_range_atr"),
                "pen_vol_ratio": ff("pen_vol_ratio"),
                "depth_atr": ff("depth_atr"),
                "retin_60": ff("retin_60"),
                "mae_60": ff("mae_60"),
                "fret_60": ff("fret_60"),
            }
            pair_keys[row["pair"]].append(int(row["event_key"]))
    for pr in pair_keys:
        pair_keys[pr].sort()
    print(f"loaded RL1 events={len(rl1_meta)} in {time.time()-t0:.1f}s", flush=True)
    high_times, high_by_cur = load_news()
    print(f"high-impact news={len(high_times)} in {time.time()-t0:.1f}s", flush=True)

    # stream PP2C snap30 in pair blocks; load M1 bars when pair changes
    snap_path = args.pp2c_dir / "pp2c_snap30.csv.gz"
    out_path = out_dir / "ce1_events.csv.gz"
    cur_pair = None
    keys = highs = lows = closes = None
    dist_cache = {}
    pair_rel_times = {}
    total = 0
    with gzip.open(snap_path, "rt", newline="", encoding="utf-8") as fin, \
         gzip.open(out_path, "wt", newline="", encoding="utf-8", compresslevel=6) as fout:
        r = csv.DictReader(fin)
        w = csv.DictWriter(fout, fieldnames=FIELDNAMES, extrasaction="ignore", restval="")
        w.writeheader()
        for row in r:
            pair = row["pair"]
            if pair != cur_pair:
                cur_pair = pair
                keys, highs, lows, closes, _ = P2.load_pair_bars(pair)
                dist_cache = {}
                base_cur, quote_cur = pair[:3], pair[3:]
                rel = list(high_by_cur.get(base_cur, []))
                if quote_cur != base_cur:
                    rel.extend(high_by_cur.get(quote_cur, []))
                rel.sort()
                pair_rel_times = rel
                print(f"loaded bars for {pair} n={len(keys)} elapsed={time.time()-t0:.1f}s",
                      flush=True)
            eid = row["event_id"]
            meta = rl1_meta.get(eid)
            if meta is None:
                continue
            key = int(row["event_key"])
            i = bisect_left(keys, key)
            if i >= len(keys) or keys[i] != key:
                continue
            p0 = closes[i]
            d0 = 1 if float(row["side"]) > 0 else -1
            r60_eff = math.exp(float(row["log_r60"])) if float(row["log_r60"]) > -20 else 0.5
            # market condition features (cached by event_key + side)
            dkey = (key, d0)
            dc = dist_cache.get(dkey)
            if dc is None:
                if i < 240:
                    dc = (0.5, 0.5, 0.5, 0.5)
                else:
                    hi60 = max(highs[i - 59:i + 1]); lo60 = min(lows[i - 59:i + 1])
                    hi240 = max(highs[i - 239:i + 1]); lo240 = min(lows[i - 239:i + 1])
                    rng60 = hi60 - lo60; rng240 = hi240 - lo240
                    pos60 = (p0 - lo60) / rng60 if rng60 > 0 else 0.5
                    pos240 = (p0 - lo240) / rng240 if rng240 > 0 else 0.5
                    fav60 = ((hi60 - p0) / rng60 if d0 > 0 else (p0 - lo60) / rng60) \
                        if rng60 > 0 else 0.5
                    fav240 = ((hi240 - p0) / rng240 if d0 > 0 else (p0 - lo240) / rng240) \
                        if rng240 > 0 else 0.5
                    dc = (pos60, pos240, fav60, fav240)
                dist_cache[dkey] = dc
            # seasonal
            dord = key // 1440
            dt = date.fromordinal(dord)
            wd = dt.weekday()
            dom = dt.day; month = dt.month
            wom = (dom - 1) // 7 + 1
            seasonal = {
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
            }
            # economic windows around decision time = bar close (key+1)
            tdec = key + 1
            def cnt(lst, a, b):
                if not lst:
                    return 0
                return bisect_right(lst, b) - bisect_left(lst, a)
            econ = {
                "ev_high_pre30": 1.0 if cnt(high_times, tdec - 30, tdec) > 0 else 0.0,
                "ev_high_post30": 1.0 if cnt(high_times, tdec + 1, tdec + 30) > 0 else 0.0,
                "ev_high_pre60": 1.0 if cnt(high_times, tdec - 60, tdec) > 0 else 0.0,
                "ev_high_post60": 1.0 if cnt(high_times, tdec + 1, tdec + 60) > 0 else 0.0,
                "ev_rel_high_pre60": 1.0 if cnt(pair_rel_times, tdec - 60, tdec) > 0 else 0.0,
                "ev_rel_high_post60": 1.0 if cnt(pair_rel_times, tdec + 1, tdec + 60) > 0 else 0.0,
                "ev_high_count_60": float(cnt(high_times, tdec - 60, tdec + 60)),
            }
            # market condition features
            r5 = float(row["ctx_range_5_r60"]); r15 = float(row["ctx_range_15_r60"])
            r60 = float(row["ctx_range_60_r60"]); r240 = float(row["ctx_range_240_r60"])
            market = {
                "vol_expand_5_60": r5 / r60 if r60 > 1e-6 else 0.0,
                "vol_expand_15_240": r15 / r240 if r240 > 1e-6 else 0.0,
                "range_pos_60": dc[0], "range_pos_240": dc[1],
                "dist_fav_60_frac": dc[2], "dist_fav_240_frac": dc[3],
            }
            # penetration / confluence
            plist = pair_keys.get(pair, [])
            same = bisect_right(plist, key) - bisect_left(plist, key)
            # causal trailing 15m window: events known up to this bar close
            win15 = bisect_right(plist, key) - bisect_left(plist, key - 15)
            delay = meta["delay_min"]
            pen = {
                "log_delay_min": math.log1p(max(0.0, delay)) if math.isfinite(delay) else 0.0,
                "pen_bar_range_atr": meta["pen_bar_range_atr"] if math.isfinite(meta["pen_bar_range_atr"]) else 0.0,
                "pen_vol_ratio": meta["pen_vol_ratio"] if math.isfinite(meta["pen_vol_ratio"]) else 0.0,
                "depth_atr1m": meta["depth_atr"] if math.isfinite(meta["depth_atr"]) else 0.0,
                "depth_to_bar_range": ((meta["depth_atr"] / meta["pen_bar_range_atr"])
                                       if (math.isfinite(meta["depth_atr"]) and
                                           math.isfinite(meta["pen_bar_range_atr"]) and
                                           meta["pen_bar_range_atr"] > 1e-9) else 0.0),
                "log_same_bar_levels": math.log1p(max(0, same - 1)),
                "log_events_15m": math.log1p(max(0, win15 - 1)),
            }
            out = {
                "event_id": eid, "pair": pair, "event_key": key,
                "level_type": row["level_type"],
                "period": row["period"], "avail_m1": row["avail_m1"],
                "tt_M1": row["tt_M1"], "tt_H1": row["tt_H1"], "tt_H4": row["tt_H4"],
                "retin_60": meta["retin_60"] if math.isfinite(meta["retin_60"]) else "",
                "mae_60": meta["mae_60"] if math.isfinite(meta["mae_60"]) else "",
                "fret_60": meta["fret_60"] if math.isfinite(meta["fret_60"]) else "",
            }
            for f in BASELINE_FEATS:
                out[f] = float(row[f]) if row[f] != "" else 0.0
            out.update(seasonal); out.update(econ); out.update(market); out.update(pen)
            for k, v in list(out.items()):
                if isinstance(v, float):
                    if not math.isfinite(v):
                        out[k] = 0.0
                    else:
                        out[k] = round(v, 6)
            w.writerow(out)
            total += 1
    print(f"Wrote {out_path} rows={total} elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
