#!/usr/bin/env python3
"""OS-1 — build forward overshoot/MFE targets from M1 highs/lows.

For FX frozen CE-2 events (valid_8e) and NQ FUT-1 events (valid_8e), compute
future favourable excursion beyond decision close over h=15/30/60/120/240
observed M1 bars in R60 units, plus total level overshoot = depth_r60 + MFE_R60.
Event bar excluded; gap>240m invalidates affected horizons.
Outputs data/research/overshoot/os1_targets_{FX,NQ}.csv.gz
"""
from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import math
import sys
import time
from array import array
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import pp2_build_metrics as P2
import futures_events as FE

HORIZONS = [15, 30, 60, 120, 240]


def compute_targets(i, p0, side, r60_bps, depth_r60, keys, highs, lows, closes):
    n = len(keys)
    max_r60 = {h: float("nan") for h in HORIZONS}
    max_bps = {h: float("nan") for h in HORIZONS}
    max_ext = 0.0
    r60_price = r60_bps / 1e4 * p0
    hset = set(HORIZONS)
    reached = 0
    for k in range(1, max(HORIZONS) + 1):
        j = i + k
        if j >= n:
            break
        if keys[j] - keys[j - 1] > 240:
            break
        ext = highs[j] if side == 1 else lows[j]
        fav = side * (ext - p0)
        if fav > max_ext:
            max_ext = fav
        reached = k
        if k in hset:
            bps = max_ext / p0 * 1e4
            max_bps[k] = bps
            max_r60[k] = bps / r60_bps if r60_bps > 0 else float("nan")
    return max_r60, max_bps, reached


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "overshoot")
    args = ap.parse_args()
    out_dir = args.out_dir; out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    fields = ["event_id", "market", "pair", "event_key", "side", "period",
              "year", "level_type", "level_family", "r60_bps", "depth_r60"] + \
        [f"mfe_{h}_r60" for h in HORIZONS] + [f"mfe_{h}_bps" for h in HORIZONS] + \
        [f"overshoot_{h}_level_r60" for h in HORIZONS] + ["reached_bars"]
    # ---- FX ----
    fx_events = defaultdict(list)
    with gzip.open(CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz", "rt", newline="",
                   encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if row.get("valid_8e") != "1":
                continue
            if row.get("period") not in ("dev", "val", "legacy"):
                continue
            try:
                if int(float(row.get("avail_m1", "0"))) < 240:
                    continue
            except ValueError:
                continue
            fx_events[row["pair"]].append({
                "event_id": row["event_id"], "pair": row["pair"],
                "event_key": int(row["event_key"]), "side": int(float(row["side"])),
                "period": row["period"],
                "year": date.fromordinal(int(row["event_key"]) // 1440).year,
                "level_type": row["level_type"],
                "level_family": row.get("level_family", ""),
                "r60_bps": math.exp(float(row["log_r60"])),
                "depth_r60": float(row["depth_r60"]),
            })
    fx_path = out_dir / "os1_targets_FX.csv.gz"
    n_fx = 0
    with gzip.open(fx_path, "wt", newline="", encoding="utf-8", compresslevel=6) as fout:
        w = csv.DictWriter(fout, fieldnames=fields); w.writeheader()
        for pair in sorted(fx_events):
            keys, highs, lows, closes, ve = P2.load_pair_bars(pair)
            for ev in fx_events[pair]:
                key = ev["event_key"]
                i = bisect.bisect_left(keys, key)
                if i >= len(keys) or keys[i] != key:
                    continue
                p0 = closes[i]
                if not (p0 > 0 and ev["r60_bps"] > 0):
                    continue
                mfe_r60, mfe_bps, reached = compute_targets(
                    i, p0, ev["side"], ev["r60_bps"], ev["depth_r60"],
                    keys, highs, lows, closes)
                rec = {k: ev[k] for k in ("event_id", "pair", "event_key",
                                          "side", "period", "year",
                                          "level_type", "level_family",
                                          "r60_bps", "depth_r60")}
                rec["market"] = "FX"
                for h in HORIZONS:
                    rec[f"mfe_{h}_r60"] = (round(mfe_r60[h], 6)
                                           if math.isfinite(mfe_r60[h]) else "")
                    rec[f"mfe_{h}_bps"] = (round(mfe_bps[h], 6)
                                           if math.isfinite(mfe_bps[h]) else "")
                    rec[f"overshoot_{h}_level_r60"] = (
                        round(ev["depth_r60"] + mfe_r60[h], 6)
                        if math.isfinite(mfe_r60[h]) else "")
                rec["reached_bars"] = reached
                w.writerow(rec); n_fx += 1
            print(f"[FX {pair}] done n={n_fx} elapsed={time.time()-t0:.1f}s",
                  flush=True)
            del keys, highs, lows, closes
    print(f"Wrote {fx_path} rows={n_fx} elapsed={time.time()-t0:.1f}s", flush=True)
    # ---- NQ ----
    nq_events = []
    with gzip.open(CM.OUT_ROOT / "futures/events_ce2_NQ.csv.gz", "rt",
                   newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if row.get("is_control") != "0":
                continue
            if row.get("valid_8e") != "1":
                continue
            if row.get("period") not in ("dev", "val", "legacy"):
                continue
            try:
                if int(float(row.get("avail_m1", "0"))) < 240:
                    continue
            except ValueError:
                continue
            nq_events.append(row)
    nq_keys, nq_opens, nq_highs, nq_lows, nq_closes, nq_vols = FE.load_bars(
        CM.OUT_ROOT / "futures_hf/csv/NQ_1m.csv.gz")
    nq_path = out_dir / "os1_targets_NQ.csv.gz"
    n_nq = 0
    with gzip.open(nq_path, "wt", newline="", encoding="utf-8", compresslevel=6) as fout:
        w = csv.DictWriter(fout, fieldnames=fields); w.writeheader()
        for row in nq_events:
            key = int(float(row["event_key"]))
            i = bisect.bisect_left(nq_keys, key)
            if i >= len(nq_keys) or nq_keys[i] != key:
                continue
            p0 = nq_closes[i]
            side = int(float(row["side"]))
            r60 = float(row["r60_bps"])
            if not (p0 > 0 and r60 > 0):
                continue
            depth_r60 = float(row["depth_r60"])
            mfe_r60, mfe_bps, reached = compute_targets(
                i, p0, side, r60, depth_r60, nq_keys, nq_highs, nq_lows, nq_closes)
            rec = {
                "event_id": row["event_id"], "market": "NQ",
                "pair": "NQ", "event_key": key, "side": side,
                "period": row["period"], "year": int(float(row["event_year"])),
                "level_type": row["level_type"],
                "level_family": row.get("level_family", ""),
                "r60_bps": r60, "depth_r60": depth_r60,
            }
            for h in HORIZONS:
                rec[f"mfe_{h}_r60"] = (round(mfe_r60[h], 6)
                                       if math.isfinite(mfe_r60[h]) else "")
                rec[f"mfe_{h}_bps"] = (round(mfe_bps[h], 6)
                                       if math.isfinite(mfe_bps[h]) else "")
                rec[f"overshoot_{h}_level_r60"] = (
                    round(depth_r60 + mfe_r60[h], 6)
                    if math.isfinite(mfe_r60[h]) else "")
            rec["reached_bars"] = reached
            w.writerow(rec); n_nq += 1
    print(f"Wrote {nq_path} rows={n_nq} elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
