#!/usr/bin/env python3
"""L3 Economic & Execution Test — build model signals for frozen event inputs.

Reads frozen CE-2 events and PP-2C snap30 read-only; fits:
  CE-2 ce1+all8e OLS on dev 2020-2023 valid_8e -> fixed-dev probabilities;
  CE-2 expanding yearly WF 2022-2026 probabilities;
  PP-2C context_all+early_price OLS on dev 2020-2023 y_M1>=0 -> fixed-dev probs;
  PP-2C expanding yearly WF 2022-2026 probs.
Thresholds: TOP20/TOP10 cutoffs from dev-fit dev predictions (80th/90th
percentiles, fixed for all splits/WF); absolute P>=0.70/P>=0.80.
Writes data/research/l3/l3_signals.csv.gz and l3_thresholds.json.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import json
import math
import sys
import time
from array import array
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import ce1_build_features as C1
import ce2_build_features as C2
import pp2c_build_features as P2C
from pp2c_analyze import fit_ols_cols, predict_ols_cols

CE1_BASE = C1.BASELINE_FEATS + C1.SEASONAL_FEATS + C1.ECON_FEATS + \
    C1.MARKET_FEATS + C1.PEN_FEATS
CE2_FEATS = CE1_BASE + C2.ALL_8E_FEATS
PP2C_FEATS = P2C.BASE_FEATS + P2C.FINE_FEATS + P2C.COARSE_FEATS + \
    P2C.EARLY_PRICE_FEATS


def quantile(sorted_vals, q):
    n = len(sorted_vals)
    if n == 0:
        return float("nan")
    if n == 1:
        return sorted_vals[0]
    pos = q * (n - 1)
    lo = int(math.floor(pos)); hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_vals[lo]
    f = pos - lo
    return sorted_vals[lo] * (1 - f) + sorted_vals[hi] * f


def masks(prob, cut_hi, cut_lo):
    m = 1  # bit0 ALL
    if prob >= cut_hi:
        m |= 2  # TOP20 bit1
    if prob >= cut_lo:
        m |= 4  # TOP10 bit2
    if prob >= 0.70:
        m |= 8  # P70 bit3
    if prob >= 0.80:
        m |= 16  # P80 bit4
    return m


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ce2", type=Path,
                    default=CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz")
    ap.add_argument("--pp2c", type=Path,
                    default=CM.OUT_ROOT / "pp/pp2c/pp2c_snap30.csv.gz")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "l3")
    args = ap.parse_args()
    out_dir = args.out_dir; out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    # ---- load CE2 metadata + features ----
    ce_cols = {f: array("d") for f in CE2_FEATS}
    meta = {
        "event_id": [], "pair": [], "event_key": array("q"),
        "level_type": [], "period": [], "side": array("b"),
        "log_r60": array("d"), "depth_r60": array("d"),
        "valid_8e": bytearray(), "year": array("h"),
    }
    y_m1 = array("b")
    dord_cache = {}
    with gzip.open(args.ce2, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            eid = row["event_id"]
            meta["event_id"].append(eid)
            meta["pair"].append(row["pair"])
            key = int(row["event_key"]); meta["event_key"].append(key)
            meta["level_type"].append(row["level_type"])
            meta["period"].append(row["period"])
            meta["side"].append(int(float(row["side"])))
            meta["log_r60"].append(float(row["log_r60"]))
            meta["depth_r60"].append(float(row["depth_r60"]))
            valid = 1 if int(float(row.get("valid_8e", "0"))) == 1 else 0
            meta["valid_8e"].append(valid)
            do = key // 1440
            yr = dord_cache.get(do)
            if yr is None:
                yr = date.fromordinal(do).year; dord_cache[do] = yr
            meta["year"].append(yr)
            tt = float(row["tt_M1"]) if row["tt_M1"] not in ("", None) else -1.0
            y_m1.append(1 if 0 < tt <= 240 else 0)
            for ft in CE2_FEATS:
                v = row.get(ft, "")
                ce_cols[ft].append(float(v) if valid and v not in ("", None) else 0.0)
    n = len(meta["event_id"])
    eid_to_i = {eid: i for i, eid in enumerate(meta["event_id"])}
    print(f"loaded CE2 rows={n} valid_8e={sum(meta['valid_8e'])} in {time.time()-t0:.1f}s",
          flush=True)
    # ---- CE2 fits ----
    def fit_predict(cols, feats, y, idx_train, idx_test):
        means, sds, coef = fit_ols_cols(cols, feats, y, idx_train)
        return predict_ols_cols(cols, feats, means, sds, coef, idx_test)
    valid_idx = [i for i in range(n) if meta["valid_8e"][i]]
    dev_valid = [i for i in valid_idx if meta["period"][i] == "dev"]
    prob_ce2_fixed = [float("nan")] * n
    p = fit_predict(ce_cols, CE2_FEATS, y_m1, dev_valid, valid_idx)
    for i, v in zip(valid_idx, p):
        prob_ce2_fixed[i] = v
    print(f"CE2 fixed dev fit done in {time.time()-t0:.1f}s", flush=True)
    prob_ce2_wf = [float("nan")] * n
    for yr in range(2022, 2027):
        tr = [i for i in valid_idx if meta["year"][i] < yr]
        te = [i for i in valid_idx if meta["year"][i] == yr]
        if not tr or not te:
            continue
        p = fit_predict(ce_cols, CE2_FEATS, y_m1, tr, te)
        for i, v in zip(te, p):
            prob_ce2_wf[i] = v
        print(f"CE2 WF {yr} train={len(tr)} test={len(te)} elapsed={time.time()-t0:.1f}s",
              flush=True)
    # ---- load PP2C snap30 and fit ----
    pc_cols = {f: array("d") for f in PP2C_FEATS}
    pc_event_id = []
    pc_y = array("b")
    pc_period = []
    pc_year = array("h")
    with gzip.open(args.pp2c, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            pc_event_id.append(row["event_id"])
            pc_y.append(int(float(row["y_M1"])))
            pc_period.append(row["period"])
            key = int(row["event_key"])
            do = key // 1440
            yr = dord_cache.get(do)
            if yr is None:
                yr = date.fromordinal(do).year; dord_cache[do] = yr
            pc_year.append(yr)
            for ft in PP2C_FEATS:
                v = row.get(ft, "")
                pc_cols[ft].append(float(v) if v not in ("", None) else 0.0)
    m = len(pc_event_id)
    print(f"loaded PP2C rows={m} y>=0={sum(1 for x in pc_y if x>=0)} "
          f"in {time.time()-t0:.1f}s", flush=True)
    pc_elig = [i for i in range(m) if pc_y[i] >= 0]
    pc_dev = [i for i in pc_elig if pc_period[i] == "dev"]
    prob_pc_fixed = [float("nan")] * m
    p = fit_predict(pc_cols, PP2C_FEATS, pc_y, pc_dev, pc_elig)
    for i, v in zip(pc_elig, p):
        prob_pc_fixed[i] = v
    print(f"PP2C fixed dev fit done in {time.time()-t0:.1f}s", flush=True)
    prob_pc_wf = [float("nan")] * m
    for yr in range(2022, 2027):
        tr = [i for i in pc_elig if pc_year[i] < yr]
        te = [i for i in pc_elig if pc_year[i] == yr]
        if not tr or not te:
            continue
        p = fit_predict(pc_cols, PP2C_FEATS, pc_y, tr, te)
        for i, v in zip(te, p):
            prob_pc_wf[i] = v
        print(f"PP2C WF {yr} train={len(tr)} test={len(te)} elapsed={time.time()-t0:.1f}s",
              flush=True)
    # thresholds from dev-fit dev predictions
    ce2_dev_probs = sorted(prob_ce2_fixed[i] for i in dev_valid)
    pc_dev_probs = sorted(prob_pc_fixed[i] for i in pc_dev)
    cut_ce2_hi = quantile(ce2_dev_probs, 0.80); cut_ce2_lo = quantile(ce2_dev_probs, 0.90)
    cut_pc_hi = quantile(pc_dev_probs, 0.80); cut_pc_lo = quantile(pc_dev_probs, 0.90)
    thresholds = {
        "ce2_dev_p80": cut_ce2_hi, "ce2_dev_p90": cut_ce2_lo,
        "pp2c_dev_p80": cut_pc_hi, "pp2c_dev_p90": cut_pc_lo,
        "n_ce2_dev": len(dev_valid), "n_pp2c_dev": len(pc_dev),
        "note": "TOP20 uses >= p80 cutoff; TOP10 uses >= p90 cutoff; fixed dev cutoffs applied to all splits/WF",
    }
    (out_dir / "l3_thresholds.json").write_text(json.dumps(thresholds, indent=2),
                                                encoding="utf-8")
    print("thresholds", {k: round(v, 5) if isinstance(v, float) else v
                         for k, v in thresholds.items()}, flush=True)
    # map PP2C to CE2 events
    pc_by_eid = {}
    for j, eid in enumerate(pc_event_id):
        pc_by_eid[eid] = j
    out_path = out_dir / "l3_signals.csv.gz"
    fields = ["event_id", "pair", "event_key", "level_type", "period", "year",
              "side", "log_r60", "depth_r60", "valid_8e", "pp2c_elig",
              "prob_ce2_fixed", "prob_ce2_wf", "prob_pp2c_fixed", "prob_pp2c_wf",
              "mask_ce2_fixed", "mask_ce2_wf", "mask_pp2c_fixed", "mask_pp2c_wf"]
    with gzip.open(out_path, "wt", newline="", encoding="utf-8", compresslevel=6) as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for i in range(n):
            eid = meta["event_id"][i]
            pj = pc_by_eid.get(eid)
            pp2c_elig = 1 if (pj is not None and pc_y[pj] >= 0) else 0
            rec = {
                "event_id": eid, "pair": meta["pair"][i],
                "event_key": meta["event_key"][i],
                "level_type": meta["level_type"][i],
                "period": meta["period"][i], "year": meta["year"][i],
                "side": meta["side"][i],
                "log_r60": round(meta["log_r60"][i], 6),
                "depth_r60": round(meta["depth_r60"][i], 6),
                "valid_8e": meta["valid_8e"][i],
                "pp2c_elig": pp2c_elig,
                "prob_ce2_fixed": (round(prob_ce2_fixed[i], 8)
                                   if math.isfinite(prob_ce2_fixed[i]) else ""),
                "prob_ce2_wf": (round(prob_ce2_wf[i], 8)
                                if math.isfinite(prob_ce2_wf[i]) else ""),
                "prob_pp2c_fixed": (round(prob_pc_fixed[pj], 8)
                                    if (pj is not None and math.isfinite(prob_pc_fixed[pj]))
                                    else ""),
                "prob_pp2c_wf": (round(prob_pc_wf[pj], 8)
                                 if (pj is not None and math.isfinite(prob_pc_wf[pj]))
                                 else ""),
                "mask_ce2_fixed": 0, "mask_ce2_wf": 0,
                "mask_pp2c_fixed": 0, "mask_pp2c_wf": 0,
            }
            if meta["valid_8e"][i]:
                rec["mask_ce2_fixed"] = masks(prob_ce2_fixed[i], cut_ce2_hi, cut_ce2_lo)
                if 2022 <= meta["year"][i] <= 2026 and math.isfinite(prob_ce2_wf[i]):
                    rec["mask_ce2_wf"] = masks(prob_ce2_wf[i], cut_ce2_hi, cut_ce2_lo)
            if pp2c_elig:
                rec["mask_pp2c_fixed"] = masks(prob_pc_fixed[pj], cut_pc_hi, cut_pc_lo)
                if 2022 <= meta["year"][i] <= 2026 and math.isfinite(prob_pc_wf[pj]):
                    rec["mask_pp2c_wf"] = masks(prob_pc_wf[pj], cut_pc_hi, cut_pc_lo)
            w.writerow(rec)
    print(f"Wrote {out_path} rows={n} elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
