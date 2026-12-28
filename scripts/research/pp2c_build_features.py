#!/usr/bin/env python3
"""PP-2C feature builder — causal event context + early multi-resolution structure.

Frozen RL-1 events / PP-2 labels. Builds causal features at event time and at
early post-event snapshots 15/30/60 minutes (decision at snapshot bar close):
  - Base event context: level family/kind flags, side, session dummies,
    time-of-day sin/cos, log R60, depth/R60, ATR60/R60.
  - Pre-event multi-scale context W=5,15,60,240 M1 bars: directional return/R60,
    high-low range/R60, path efficiency (pre-event).
  - Early snapshot price path: return, max favourable/adverse, path efficiency,
    range, inside-level fraction/flags.
  - Early snapshot DC-leg structure (theta_leg=0.25*R60): counter/continuation
    legs, new extremes, deepening/weakening, has-counter, first counter confirm
    time, max retracement/R60, structural-reversal flag.
Targets (from frozen PP-2 primary definition R60_1.0):
  future primary reversal after snapshot and by 240 minutes, for M1, H1 and H4
  resolutions; y=-1 if already reversed by snapshot or path <240m (ineligible).
Output: pp2c_snap15.csv.gz, pp2c_snap30.csv.gz, pp2c_snap60.csv.gz.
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
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import pp2_build_metrics as P2

SNAPSHOTS = [15, 30, 60]
WINDOWS = [5, 15, 60, 240]
HORIZON = 240
MAX_SNAP = max(SNAPSHOTS)

BASE_FEATS = [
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
EARLY_PRICE_FEATS = [
    "ep_ret_r60", "ep_maxfav_r60", "ep_maxadv_r60", "ep_peff",
    "ep_range_r60", "ep_inside_frac", "ep_retin_flag", "ep_cur_inside",
]
EARLY_STRUCT_FEATS = [
    "es_n_counter_legs", "es_n_cont_legs", "es_n_new_extremes",
    "es_counter_deepening", "es_cont_weakening", "es_has_counter",
    "es_first_counter_confirm_norm", "es_max_retr_r60", "es_struct_flag",
]
META_COLS = ["event_id", "pair", "event_key", "level_type", "side", "period",
             "avail_m1", "tt_M1", "tt_H1", "tt_H4", "y_M1", "y_H1", "y_H4"]
FIELDNAMES = META_COLS + BASE_FEATS + FINE_FEATS + COARSE_FEATS + \
    EARLY_PRICE_FEATS + EARLY_STRUCT_FEATS


def structural_time(legs, d0):
    last_low = None; last_high = None; higher_low = False; lower_high = False
    for (ldir, sk, ek, ck, sp, ep) in legs:
        if ldir == -1:
            if d0 == -1:
                if last_low is not None and ep > last_low:
                    higher_low = True
                last_low = ep
            else:
                if last_low is not None and ep < last_low and lower_high:
                    return ck
                last_low = ep
        else:
            if d0 == -1:
                if last_high is not None and ep > last_high and higher_low:
                    return ck
                last_high = ep
            else:
                if last_high is not None and ep < last_high:
                    lower_high = True
                last_high = ep
    return -1


def early_structure_summary(legs, d0, p0, r60, snap, max_retr):
    n_counter = 0; n_cont = 0; n_new = 0
    counter_mags = []; cont_mags = []
    first_confirm = -1; first_time = -1; has_counter = 0
    run_ext = p0
    for (ldir, sk, ek, ck, sp, ep) in legs:
        mag = abs(ep - sp) / p0 * 1e4 / r60
        if ldir != d0:
            n_counter += 1; counter_mags.append(mag)
            if first_confirm == -1:
                first_confirm = ck; first_time = ek
                has_counter = 1
        else:
            n_cont += 1; cont_mags.append(mag)
            if d0 * (ep - run_ext) > 0:
                n_new += 1; run_ext = ep
    counter_deep = 1 if len(counter_mags) >= 2 and counter_mags[-1] > counter_mags[0] else 0
    cont_weak = 1 if len(cont_mags) >= 2 and cont_mags[-1] < cont_mags[0] else 0
    first_norm = (first_confirm / snap) if first_confirm > 0 else 0.0
    struct_flag = 1 if structural_time(legs, d0) > 0 else 0
    return {
        "es_n_counter_legs": n_counter,
        "es_n_cont_legs": n_cont,
        "es_n_new_extremes": n_new,
        "es_counter_deepening": counter_deep,
        "es_cont_weakening": cont_weak,
        "es_has_counter": has_counter,
        "es_first_counter_confirm_norm": first_norm,
        "es_max_retr_r60": max_retr / r60,
        "es_struct_flag": struct_flag,
    }


def label_for(tt, snap):
    if tt <= 0:
        return 0
    if tt <= snap:
        return -1
    if tt <= HORIZON:
        return 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pp2-dir", type=Path, default=CM.OUT_ROOT / "pp/pp2")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "pp/pp2c")
    ap.add_argument("--max-events", type=int, default=0)
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # Load aligned PP2 M1/H1/H4 rows by event order; verify event_id alignment.
    events_by_pair = defaultdict(list)
    n_seen = 0
    with gzip.open(args.pp2_dir / "pp2_M1.csv.gz", "rt", newline="", encoding="utf-8") as f1, \
         gzip.open(args.pp2_dir / "pp2_H1.csv.gz", "rt", newline="", encoding="utf-8") as fh1, \
         gzip.open(args.pp2_dir / "pp2_H4.csv.gz", "rt", newline="", encoding="utf-8") as fh4:
        r1 = csv.DictReader(f1); rh1 = csv.DictReader(fh1); rh4 = csv.DictReader(fh4)
        for a, b, c in zip(r1, rh1, rh4):
            if a["event_id"] != b["event_id"] or a["event_id"] != c["event_id"]:
                raise RuntimeError("PP2 resolution row alignment mismatch")
            n_seen += 1
            avail = float(a["avail_m1"])
            if not math.isfinite(avail) or avail < HORIZON:
                continue
            try:
                tt1 = float(a["tt_rev_r60_10"])
                tth1 = float(b["tt_rev_r60_10"])
                tth4 = float(c["tt_rev_r60_10"])
                r60 = float(a["r60_bps"])
                depth = float(a["depth_bps"])
                atr60 = float(a["atr60_bps"])
                pre_pe = float(a["pre_path_eff60"])
            except ValueError:
                continue
            if not (math.isfinite(r60) and math.isfinite(depth) and depth > 0):
                continue
            ev = {
                "event_id": a["event_id"], "pair": a["pair"],
                "event_key": int(a["event_key"]),
                "level_type": a["level_type"], "side": int(a["side"]),
                "period": a["period"], "avail_m1": int(avail),
                "tt_M1": tt1 if math.isfinite(tt1) else -1.0,
                "tt_H1": tth1 if math.isfinite(tth1) else -1.0,
                "tt_H4": tth4 if math.isfinite(tth4) else -1.0,
                "r60": r60, "depth_bps": depth,
                "atr60_bps": atr60 if math.isfinite(atr60) else 0.0,
                "pre_path_eff60": pre_pe if math.isfinite(pre_pe) else 0.0,
            }
            events_by_pair[ev["pair"]].append(ev)
    print(f"loaded PP2-aligned candidates={n_seen} eligible_path>=240="
          f"{sum(len(v) for v in events_by_pair.values())} in {time.time()-t0:.1f}s",
          flush=True)

    writers = {}; handles = {}
    for snap in SNAPSHOTS:
        path = out_dir / f"pp2c_snap{snap}.csv.gz"
        h = gzip.open(path, "wt", newline="", encoding="utf-8", compresslevel=6)
        w = csv.DictWriter(h, fieldnames=FIELDNAMES, extrasaction="ignore", restval="")
        w.writeheader()
        handles[snap] = h; writers[snap] = w

    total_rows = 0
    for pair in sorted(events_by_pair):
        tp = time.time()
        keys, highs, lows, closes, _ = P2.load_pair_bars(pair)
        n = len(keys)
        pab = [0.0] * n
        for k in range(1, n):
            pab[k] = pab[k - 1] + abs(closes[k] - closes[k - 1])
        evs = events_by_pair[pair]
        if args.max_events and len(evs) > args.max_events:
            step = max(1, len(evs) // args.max_events)
            evs = evs[::step][:args.max_events]
        ctx_cache = {}
        pair_rows = 0
        for ev in evs:
            key = ev["event_key"]
            i = bisect_left(keys, key)
            if i >= n or keys[i] != key or i < 240:
                continue
            p0 = closes[i]
            if not (p0 > 0):
                continue
            d0 = ev["side"]
            r60_eff = max(ev["r60"], 0.5)
            depth_price = ev["depth_bps"] / 1e4 * p0
            level = p0 - d0 * depth_price
            # cached pre-event context (W=5,15,60,240)
            ctx_cache_key = key
            cached = ctx_cache.get(ctx_cache_key)
            if cached is None:
                raw = {}
                for W in WINDOWS:
                    if i < W:
                        raw[W] = (float("nan"), float("nan"), float("nan"))
                        continue
                    ret = (p0 - closes[i - W]) / p0 * 1e4
                    hi = max(highs[i - W + 1:i + 1])
                    lo = min(lows[i - W + 1:i + 1])
                    rng = (hi - lo) / p0 * 1e4
                    ps = pab[i] - pab[i - W]
                    pe = abs(closes[i] - closes[i - W]) / ps if ps > 0 else 0.0
                    raw[W] = (ret, rng, pe)
                ctx_cache[ctx_cache_key] = raw
                cached = raw
            # base/context feature dict
            lt = ev["level_type"]
            m = key % 1440
            if m >= 1020 or m < 60:
                sess = "asia"
            elif m < 480:
                sess = "london"
            else:
                sess = "ny"
            tod_ang = 2.0 * math.pi * m / 1440.0
            base = {
                "fam_daily": 1.0 if ("day" in lt) else 0.0,
                "fam_weekly": 1.0 if ("week" in lt) else 0.0,
                "fam_monthly": 1.0 if ("month" in lt) else 0.0,
                "kind_high": 1.0 if lt.endswith("_high") else 0.0,
                "kind_low": 1.0 if lt.endswith("_low") else 0.0,
                "kind_open": 1.0 if ("open" in lt) else 0.0,
                "kind_close": 1.0 if ("close" in lt) else 0.0,
                "side": float(d0),
                "sess_london": 1.0 if sess == "london" else 0.0,
                "sess_ny": 1.0 if sess == "ny" else 0.0,
                "tod_sin": math.sin(tod_ang), "tod_cos": math.cos(tod_ang),
                "log_r60": math.log(r60_eff),
                "depth_r60": ev["depth_bps"] / r60_eff,
                "atr60_r60": ev["atr60_bps"] / r60_eff,
            }
            for W in WINDOWS:
                raw_ret, rng, pe = cached[W]
                base[f"ctx_ret_{W}_r60"] = d0 * raw_ret / r60_eff if math.isfinite(raw_ret) else 0.0
                base[f"ctx_range_{W}_r60"] = rng / r60_eff if math.isfinite(rng) else 0.0
                base[f"ctx_pe_{W}"] = pe if math.isfinite(pe) else 0.0
            for col in ["pre_path_eff60"]:
                pass
            # early path/DC tracking up to MAX_SNAP
            theta_leg_price = 0.25 * r60_eff / 1e4 * p0
            max_c = p0; min_c = p0
            max_fav = 0.0; max_adv = 0.0
            path_abs = 0.0
            inside_count = 0; retin_flag = 0; cur_inside = 0
            ext = p0; max_retr = 0.0
            # DC leg state
            leg_dir = 0; lsp = p0; lsk = 0; lex = p0; lexk = 0
            legs = []
            snap_feats = {}
            avail = ev["avail_m1"]
            kmax = min(MAX_SNAP, avail)
            for k in range(1, kmax + 1):
                c = closes[i + k]
                diff = c - closes[i + k - 1]
                path_abs += abs(diff)
                if c > max_c:
                    max_c = c
                if c < min_c:
                    min_c = c
                dd = d0 * (c - p0) / p0 * 1e4
                if dd > 0 and dd > max_fav:
                    max_fav = dd
                if dd < 0 and -dd > max_adv:
                    max_adv = -dd
                if d0 * (c - level) <= 0:
                    inside_count += 1; retin_flag = 1; cur_inside = 1
                else:
                    cur_inside = 0
                if d0 * (c - ext) > 0:
                    ext = c
                else:
                    adv = -d0 * (c - ext) / p0 * 1e4
                    if adv > max_retr:
                        max_retr = adv
                # DC leg update
                if leg_dir == 0:
                    if c > p0:
                        leg_dir = 1; lsp = p0; lsk = 0; lex = c; lexk = k
                    elif c < p0:
                        leg_dir = -1; lsp = p0; lsk = 0; lex = c; lexk = k
                elif leg_dir == 1:
                    if c > lex:
                        lex = c; lexk = k
                    elif lex - c >= theta_leg_price:
                        legs.append((1, lsk, lexk, k, lsp, lex))
                        lsp = lex; lsk = lexk; leg_dir = -1; lex = c; lexk = k
                else:
                    if c < lex:
                        lex = c; lexk = k
                    elif c - lex >= theta_leg_price:
                        legs.append((-1, lsk, lexk, k, lsp, lex))
                        lsp = lex; lsk = lexk; leg_dir = 1; lex = c; lexk = k
                if k in SNAPSHOTS:
                    ep = {
                        "ep_ret_r60": d0 * (c - p0) / p0 * 1e4 / r60_eff,
                        "ep_maxfav_r60": max_fav / r60_eff,
                        "ep_maxadv_r60": max_adv / r60_eff,
                        "ep_peff": abs(c - p0) / path_abs if path_abs > 0 else 0.0,
                        "ep_range_r60": (max_c - min_c) / p0 * 1e4 / r60_eff,
                        "ep_inside_frac": inside_count / k,
                        "ep_retin_flag": float(retin_flag),
                        "ep_cur_inside": float(cur_inside),
                    }
                    es = early_structure_summary(legs, d0, p0, r60_eff, k, max_retr)
                    snap_feats[k] = {**ep, **es}
            for snap in SNAPSHOTS:
                if snap not in snap_feats:
                    continue
                row = {
                    "event_id": ev["event_id"], "pair": pair,
                    "event_key": key, "level_type": lt,
                    "side": d0, "period": ev["period"],
                    "avail_m1": avail,
                    "tt_M1": round(ev["tt_M1"], 3),
                    "tt_H1": round(ev["tt_H1"], 3),
                    "tt_H4": round(ev["tt_H4"], 3),
                    "y_M1": label_for(ev["tt_M1"], snap),
                    "y_H1": label_for(ev["tt_H1"], snap),
                    "y_H4": label_for(ev["tt_H4"], snap),
                }
                row.update(base)
                row.update(snap_feats[snap])
                for k, v in list(row.items()):
                    if isinstance(v, float):
                        if math.isnan(v):
                            row[k] = 0.0
                        else:
                            row[k] = round(v, 6)
                writers[snap].writerow(row)
                total_rows += 1
            pair_rows += 1
        for h in handles.values():
            h.flush()
        del keys, highs, lows, closes, pab, ctx_cache
        print(f"[{pair}] events={pair_rows} elapsed={time.time()-tp:.1f}s total={time.time()-t0:.1f}s",
              flush=True)
    for h in handles.values():
        h.close()
    print(f"Wrote PP2C feature files in {out_dir} rows={total_rows} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
