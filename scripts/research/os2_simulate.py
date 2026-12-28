#!/usr/bin/env python3
"""OS-2 — conservative M1-OHLC limit vs market reversal execution simulator.

Reads OS-2 signal files (frozen OS-1 all8e overshoot predictions) and FX7/NQ
M1 bars; simulates pre-registered entry anchors:
  MKT     : reversal market order at next M1 open (baseline)
  R05/R10/R15 : reversal limit at p0 + d0 * k * R60_price
  MODEL_F : reversal limit at p0 + d0 * clip(pred_mfe_fixed, 0.1, 2.0)*R60_price
  MODEL_W : same with causal expanding-WF prediction (for WF years 2022-2026)

Primary grid per anchor: SL {0.5,1.0}*R60 from entry, TP {level, rr2},
hold {120,240} minutes from fill bar inclusive; order wait expiry 60 minutes.
Secondary sensitivity: wait expiry 120 minutes for reference execution
(SL1.0, TP level, hold 240).

Conservative fill/management rules:
  - Limit order active bars e=i+1..e+W-1; fills at limit if bar high>=limit
    (up-break short reversal) or low<=limit (down-break long reversal); fill
    price is always limit (no price improvement on gap-through).
  - FX rollover bars 17:00-18:59 NY: pending order cancelled unfilled if reached;
    filled position forced out at open of first rollover bar after fill.
  - NQ maintenance/weekend key gap >=60m: pending order cancelled unfilled if
    reached; filled position forced out at close of bar before the gap.
  - Event excluded if next bar open is in FX 17:00-18:59 / NQ 17:00-17:59.
  - Same-bar entry+stop: stop-first/full stop loss; stop fill worse of open/stop.
  - No TP on limit fill bar; market entry bar TP allowed (L3/FUT1 convention).
  - Later same-bar stop+TP: stop-first. Stop gap fill worse of open/stop.
  - Hold H bars inclusive from fill bar: exit at close of fill_bar+H-1 unless
    forced barrier earlier.
  - Common eligible set requires full M1 path through i+299 and no >240m gap.
    Secondary W=120 requires path through i+359 (subset); its metrics use units
    with valid_w120=1 as the signal denominator.

Outputs: data/research/overshoot/os2_outcomes_{FX,NQ}.pkl
"""
from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import math
import pickle
import sys
import time
from array import array
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import futures_events as FE

NAN = float("nan")
ANCHORS = ["MKT", "R05", "R10", "R15", "MODEL_F", "MODEL_W"]
LIMIT_ANCHORS = ["R05", "R10", "R15", "MODEL_F", "MODEL_W"]
SL_MODES = [("0.5", 0.5), ("1.0", 1.0)]
TP_MODES = ["level", "rr2"]
HOLDS = [120, 240]
CONFIGS = [(sl_name, sl_ratio, tp, hold)
           for sl_name, sl_ratio in SL_MODES
           for tp in TP_MODES
           for hold in HOLDS]
REF_CONFIG = ("1.0", 1.0, "level", 240)
REF_IDX = CONFIGS.index(REF_CONFIG)
WAIT = 60
WAIT2 = 120
HMAX = 240
CLIP_LO = 0.1
CLIP_HI = 2.0


def load_fx_bars(sym):
    path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
    bars = CM.load_intraday_bars(path)
    keys = []; opens = []; highs = []; lows = []; closes = []
    dc = {}; prev_key = None
    for day, minute, o, h, l, c, vol in bars:
        do = dc.get(day)
        if do is None:
            do = date(day // 10000, (day // 100) % 100, day % 100).toordinal()
            dc[day] = do
        k = do * 1440 + minute
        if prev_key is not None and k <= prev_key:
            continue
        prev_key = k
        keys.append(k); opens.append(o); highs.append(h)
        lows.append(l); closes.append(c)
    return keys, opens, highs, lows, closes


def prep_arrays(keys, market):
    n = len(keys)
    gap_pref = [0] * n
    for j in range(1, n):
        gap_pref[j] = gap_pref[j - 1] + (
            1 if keys[j] - keys[j - 1] > 240 else 0)
    barrier = bytearray(n)
    if market == "FX":
        for j in range(n):
            m = keys[j] % 1440
            if 1020 <= m <= 1139:
                barrier[j] = 1
    else:
        for j in range(1, n):
            if keys[j] - keys[j - 1] >= 60:
                barrier[j] = 1
    next_barrier = [n] * (n + 1)
    for j in range(n - 1, -1, -1):
        next_barrier[j] = j if barrier[j] else next_barrier[j + 1]
    return gap_pref, barrier, next_barrier


def eval_fill(f, entry, d0, dirn, r60_price, level_price, barrier_j,
              opens, highs, lows, closes, n, market, allow_entry_tp):
    """Return list of 8 gross price PnLs matching CONFIGS order (NaN invalid)."""
    res = [NAN] * len(CONFIGS)
    # entry-bar stop for limit entries (TP ignored on fill bar)
    entry_stop = {}
    if not allow_entry_tp:
        for _, sl_ratio in SL_MODES:
            sl_dist = sl_ratio * r60_price
            stop_px = entry + d0 * sl_dist
            touched = (highs[f] >= stop_px) if d0 == 1 else (lows[f] <= stop_px)
            if touched:
                if d0 == 1:
                    fill_stop = max(opens[f], stop_px)
                else:
                    fill_stop = min(opens[f], stop_px)
                entry_stop[sl_ratio] = dirn * (fill_stop - entry)
    # running adverse/favourable arrays from start index to hold max
    start_idx = f if allow_entry_tp else f + 1
    last_idx = min(f + HMAX - 1, barrier_j - 1, n - 1)
    adv_run = []; fav_run = []
    madv = 0.0; mfav = 0.0
    for k in range(start_idx, last_idx + 1):
        hi = highs[k]; lo = lows[k]
        if d0 == 1:
            ab = hi - entry; fb = entry - lo
        else:
            ab = entry - lo; fb = hi - entry
        if ab > madv: madv = ab
        if fb > mfav: mfav = fb
        adv_run.append(madv); fav_run.append(mfav)
    Lrun = len(adv_run)
    for ci, (_, sl_ratio, tp_mode, hold) in enumerate(CONFIGS):
        sl_dist = sl_ratio * r60_price
        if not (sl_dist > 0 and math.isfinite(sl_dist)):
            continue
        if sl_ratio in entry_stop:
            res[ci] = entry_stop[sl_ratio]
            continue
        stop_px = entry + d0 * sl_dist
        if tp_mode == "level":
            tp_dist = dirn * (level_price - entry)
        else:
            tp_dist = 2.0 * sl_dist
        if not (tp_dist > 0 and math.isfinite(tp_dist)):
            continue
        tp_px = entry + dirn * tp_dist
        hold_last = f + hold - 1
        k_stop = None; k_tp = None
        if Lrun > 0:
            j = bisect.bisect_left(adv_run, sl_dist)
            if j < Lrun:
                k_stop = start_idx + j
                if k_stop > hold_last:
                    k_stop = None
            j = bisect.bisect_left(fav_run, tp_dist)
            if j < Lrun:
                k_tp = start_idx + j
                if k_tp > hold_last:
                    k_tp = None
        if k_stop is not None and (k_tp is None or k_stop <= k_tp):
            if d0 == 1:
                fill_stop = max(opens[k_stop], stop_px)
            else:
                fill_stop = min(opens[k_stop], stop_px)
            res[ci] = dirn * (fill_stop - entry)
        elif k_tp is not None:
            res[ci] = dirn * (tp_px - entry)
        else:
            if barrier_j <= hold_last and barrier_j < n:
                if market == "FX":
                    exit_px = opens[barrier_j]
                else:
                    exit_px = closes[barrier_j - 1]
            else:
                exit_px = closes[hold_last]
            res[ci] = dirn * (exit_px - entry)
    return res


def process_market(market, signals_path, out_path, t0, max_units=None):
    rows = []
    with gzip.open(signals_path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            rows.append(row)
    by_pair = defaultdict(list)
    for row in rows:
        by_pair[row["pair"]].append(row)
    # meta structures
    pair_names = sorted(by_pair.keys())
    pidx = {p: i for i, p in enumerate(pair_names)}
    M = {
        "pair": array("b"), "year": array("h"), "period": array("b"),
        "level_group": array("b"), "event_key": array("q"),
        "r60_price": array("d"), "valid_w120": bytearray(),
    }
    LEVELS = ["prev_rth", "prev_day", "overnight", "rth_open", "other"]
    lmap = {n: i for i, n in enumerate(LEVELS)}
    per_code = {"dev": 0, "val": 1, "legacy": 2}
    fill = {a: bytearray() for a in ANCHORS}
    entry_arr = {a: array("d") for a in ANCHORS}
    gross = [[array("d") for _ in CONFIGS] for _ in ANCHORS]
    sec_fill = {a: bytearray() for a in LIMIT_ANCHORS}
    sec_gross = {a: array("d") for a in LIMIT_ANCHORS}
    n_units = 0
    n_excluded = 0
    for sym in pair_names:
        tp = time.time()
        if market == "FX":
            keys, opens, highs, lows, closes = load_fx_bars(sym)
        else:
            keys, opens, highs, lows, closes, _vols = FE.load_bars(
                CM.OUT_ROOT / "futures_hf/csv/NQ_1m.csv.gz")
        n = len(keys)
        gap_pref, barrier, next_barrier = prep_arrays(keys, market)
        prows = sorted(by_pair[sym], key=lambda r: int(float(r["event_key"])))
        if max_units:
            prows = prows[:max_units]
        n_pair = 0
        for row in prows:
            evkey = int(float(row["event_key"]))
            i = bisect.bisect_left(keys, evkey)
            if i >= n or keys[i] != evkey:
                n_excluded += 1
                continue
            e = i + 1
            if e >= n or keys[e] != evkey + 1:
                n_excluded += 1
                continue
            m_e = keys[e] % 1440
            if market == "FX":
                if 1020 <= m_e <= 1139:
                    n_excluded += 1
                    continue
            else:
                if 1020 <= m_e <= 1079:
                    n_excluded += 1
                    continue
            max_idx = i + WAIT + HMAX - 1
            if max_idx >= n or gap_pref[max_idx] - gap_pref[i] != 0:
                n_excluded += 1
                continue
            p0 = closes[i]
            d0 = int(float(row["side"]))
            if d0 not in (-1, 1) or not (p0 > 0):
                n_excluded += 1
                continue
            r60_bps = float(row["r60_bps"])
            r60_price = r60_bps / 1e4 * p0
            depth_r60 = float(row["depth_r60"])
            if not (r60_price > 0 and math.isfinite(r60_price)):
                n_excluded += 1
                continue
            depth_price = depth_r60 * r60_price
            level_price = p0 - d0 * depth_price
            dirn = -d0
            valid_w120 = 1 if (i + WAIT2 + HMAX - 1 < n and
                               gap_pref[i + WAIT2 + HMAX - 1] - gap_pref[i] == 0) else 0
            M["pair"].append(pidx[sym])
            M["year"].append(int(float(row["year"])))
            M["period"].append(per_code[row["period"]])
            M["level_group"].append(lmap.get(row.get("level_family", ""), 4))
            M["event_key"].append(evkey)
            M["r60_price"].append(round(r60_price, 10))
            M["valid_w120"].append(valid_w120)
            n_units += 1; n_pair += 1
            preds = {
                "MODEL_F": float(row["pred_mfe_fixed"])
                if row.get("pred_mfe_fixed", "") != "" else NAN,
                "MODEL_W": float(row["pred_mfe_wf"])
                if row.get("pred_mfe_wf", "") != "" else NAN,
            }
            anchor_dists = {
                "R05": 0.5 * r60_price,
                "R10": 1.0 * r60_price,
                "R15": 1.5 * r60_price,
            }
            for a in ("MODEL_F", "MODEL_W"):
                v = preds[a]
                if math.isfinite(v):
                    dist = min(CLIP_HI, max(CLIP_LO, v)) * r60_price
                    anchor_dists[a] = dist
                else:
                    anchor_dists[a] = NAN
            # MKT baseline
            f = e
            entry = opens[e]
            barrier_j = next_barrier[f + 1] if f + 1 < n else n
            g = eval_fill(f, entry, d0, dirn, r60_price, level_price,
                          barrier_j, opens, highs, lows, closes, n, market, True)
            fill["MKT"].append(1)
            entry_arr["MKT"].append(round(entry, 10))
            for ci in range(len(CONFIGS)):
                gross[ANCHORS.index("MKT")][ci].append(g[ci])
            # limit anchors
            for a in LIMIT_ANCHORS:
                dist = anchor_dists.get(a, NAN)
                sec_f = 0; sec_g = NAN
                if not (dist > 0 and math.isfinite(dist)):
                    fill[a].append(0)
                    entry_arr[a].append(NAN)
                    for ci in range(len(CONFIGS)):
                        gross[ANCHORS.index(a)][ci].append(NAN)
                    sec_fill[a].append(0); sec_gross[a].append(NAN)
                    continue
                limit = p0 + d0 * dist
                # scan wait window up to W=60 (and W2=120 if valid_w120)
                f60 = None; f120 = None
                end = e + (WAIT2 if valid_w120 else WAIT)
                if end > n:
                    end = n
                for j in range(e, end):
                    if barrier[j]:
                        break
                    if d0 == 1:
                        touched = highs[j] >= limit
                    else:
                        touched = lows[j] <= limit
                    if touched:
                        if j < e + WAIT:
                            f60 = j; f120 = j
                        elif f120 is None:
                            f120 = j
                        break
                if f60 is not None:
                    entry = limit
                    barrier_j = next_barrier[f60 + 1] if f60 + 1 < n else n
                    g = eval_fill(f60, entry, d0, dirn, r60_price, level_price,
                                  barrier_j, opens, highs, lows, closes, n,
                                  market, False)
                    fill[a].append(1)
                    entry_arr[a].append(round(entry, 10))
                    for ci in range(len(CONFIGS)):
                        gross[ANCHORS.index(a)][ci].append(g[ci])
                    if valid_w120:
                        sec_f = 1
                        sec_g = g[REF_IDX]
                else:
                    fill[a].append(0)
                    entry_arr[a].append(NAN)
                    for ci in range(len(CONFIGS)):
                        gross[ANCHORS.index(a)][ci].append(NAN)
                    if valid_w120 and f120 is not None:
                        entry = limit
                        barrier_j = next_barrier[f120 + 1] if f120 + 1 < n else n
                        g2 = eval_fill(f120, entry, d0, dirn, r60_price,
                                       level_price, barrier_j, opens, highs,
                                       lows, closes, n, market, False)
                        sec_f = 1; sec_g = g2[REF_IDX]
                sec_fill[a].append(sec_f)
                sec_gross[a].append(sec_g)
        print(f"[{market} {sym}] units={n_pair} excluded={n_excluded} "
              f"bars={n} elapsed={time.time()-tp:.1f}s total_units={n_units}",
              flush=True)
        del keys, opens, highs, lows, closes, gap_pref, barrier, next_barrier
    obj = {
        "market": market, "anchors": ANCHORS, "limit_anchors": LIMIT_ANCHORS,
        "configs": CONFIGS, "ref_config": REF_CONFIG, "ref_idx": REF_IDX,
        "level_names": LEVELS, "pair_names": pair_names,
        "meta": M, "fill": fill, "entry": entry_arr, "gross": gross,
        "sec_fill": sec_fill, "sec_gross": sec_gross,
    }
    with open(out_path, "wb") as f:
        pickle.dump(obj, f, protocol=4)
    print(f"Wrote {out_path} units={n_units} excluded={n_excluded} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    for a in ANCHORS:
        fr = sum(fill[a]) / max(1, n_units)
        print(f"  {market} {a}: fill_rate={fr:.4f}", flush=True)
    return obj


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=CM.OUT_ROOT / "overshoot")
    ap.add_argument("--max-units", type=int, default=0)
    args = ap.parse_args()
    d = args.data_dir; t0 = time.time()
    process_market("FX", d / "os2_signals_FX.csv.gz",
                   d / "os2_outcomes_FX.pkl", t0, args.max_units or None)
    process_market("NQ", d / "os2_signals_NQ.csv.gz",
                   d / "os2_outcomes_NQ.pkl", t0, args.max_units or None)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
