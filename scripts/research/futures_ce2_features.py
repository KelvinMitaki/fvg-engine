#!/usr/bin/env python3
"""FUT-1 — NQ futures CE-2 harmonic/wavelet/quadratic/HMM event features.

Builds causal 15m panel from NQ 1m futures bars (NY-aligned buckets with 15
consecutive bars), causal db4 MODWT J=10 W=96 energies, HAR4 log-vol,
quadratic HAR terms, and 2-state Gaussian HMM posteriors fit on dev 2020-2023
stride-8 panel rows, mapped to event times. Joins onto events_NQ.csv.gz.

Output: data/research/futures/events_ce2_NQ.csv.gz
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
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_hmm as HMM
import multi_resolution_wavelet as WV

NY = ZoneInfo("America/New_York")
EPOCH_ORD = date(1970, 1, 1).toordinal()
EPS = WV.EPS
J = 10; WINDOW = 96; STRIDE = 8
HAR_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d"]
WAVE_FEATS = [f"lw{j}" for j in range(1, J + 1)]
QUAD_FEATS = [
    "quad_sq_lrv1", "quad_sq_lrv15", "quad_sq_lrv1h", "quad_sq_lrv1d",
    "quad_lrv1_lrv15", "quad_lrv1_lrv1h", "quad_lrv1_lrv1d",
    "quad_lrv15_lrv1h", "quad_lrv15_lrv1d", "quad_lrv1h_lrv1d",
]
HMM_FEATS = ["p_multi_vol", "p_single_1d"]
ALL_8E_FEATS = HAR_FEATS + WAVE_FEATS + QUAD_FEATS + HMM_FEATS


def quad_values(a, b, c, d):
    return [a*a, b*b, c*c, d*d, a*b, a*c, a*d, b*c, b*d, c*d]


def load_bars_nq(path):
    keys = array("q"); closes = array("d")
    off_cache = {}; prev_key = None
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            ts = int(row["ts_utc"])
            hi = ts // 3600
            off = off_cache.get(hi)
            if off is None:
                off = datetime.fromtimestamp(hi * 3600, timezone.utc).astimezone(NY).utcoffset().total_seconds()
                off_cache[hi] = off
            local = ts + off
            de = local // 86400; mod = local % 86400
            minute = int(mod // 60)
            key = (EPOCH_ORD + int(de)) * 1440 + minute
            if prev_key is not None and key <= prev_key:
                continue
            prev_key = key
            keys.append(key); closes.append(float(row["close"]))
    return keys, closes


def build_panel(keys, closes):
    pkeys = []; ret1 = []; rv1 = []; ret15 = []; rv15 = []
    prev_close = None
    cur_b = None; bucket = []
    def flush(b, bs):
        nonlocal prev_close
        if len(bs) != 15:
            return
        start_key = b * 15
        if any(keys[idx] != start_key + q for q, idx in enumerate(bs)):
            return
        if prev_close is None:
            prev_close = closes[bs[-1]]
            return
        prev = prev_close
        r1 = []
        for idx in bs:
            c = closes[idx]
            r1.append(math.log(c / prev) if prev > 0 and c > 0 else 0.0)
            prev = c
        rv15v = math.sqrt(sum(x*x for x in r1)) * 1e4
        ret15v = sum(r1) * 1e4
        rv1v = sum(abs(x) for x in r1) / 15.0 * 1e4
        ret1v = r1[-1] * 1e4
        pkeys.append(start_key); ret1.append(ret1v); rv1.append(rv1v)
        ret15.append(ret15v); rv15.append(rv15v)
        prev_close = bs and closes[bs[-1]] or prev_close
    for i in range(len(keys)):
        b = keys[i] // 15
        if b != cur_b:
            if cur_b is not None:
                flush(cur_b, bucket)
            cur_b = b; bucket = [i]
        else:
            bucket.append(i)
    if cur_b is not None:
        flush(cur_b, bucket)
    return pkeys, ret1, rv1, ret15, rv15


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="NQ")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "futures")
    args = ap.parse_args()
    t0 = time.time()
    sym = args.symbol
    ev_path = args.out_dir / f"events_{sym}.csv.gz"
    # load events rows
    rows = []
    with gzip.open(ev_path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        fields = list(r.fieldnames)
        for row in r:
            if row["is_control"] == "0":
                rows.append(row)
    print(f"loaded events={len(rows)} in {time.time()-t0:.1f}s", flush=True)
    bars_path = args.out_dir.parent / "futures_hf/csv" / f"{sym}_1m.csv.gz"
    keys, closes = load_bars_nq(bars_path)
    print(f"loaded NQ bars={len(keys)} in {time.time()-t0:.1f}s", flush=True)
    pkeys, ret1, rv1, ret15, rv15 = build_panel(keys, closes)
    n = len(pkeys)
    del keys, closes
    print(f"panel intervals={n} in {time.time()-t0:.1f}s", flush=True)
    wpref, max_lag = WV.causal_modwt_prefix_sq(rv15, J)
    warmup = min(max_lag + WINDOW + max(0, WINDOW - 1), n - 10)
    prv2 = [0.0] * (n + 1)
    acc = 0.0
    for i in range(n):
        v = rv15[i]; acc += v*v; prv2[i + 1] = acc
    grid_t = list(range(warmup, n, STRIDE))
    gl = {f: array("d") for f in HAR_FEATS}
    gyear = array("h")
    yd_cache = {}
    for t in grid_t:
        rv1h = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 4]))
        rv1d = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - WINDOW]))
        gl["lrv1"].append(math.log(rv1[t] + EPS))
        gl["lrv15"].append(math.log(rv15[t] + EPS))
        gl["lrv1h"].append(math.log(rv1h + EPS))
        gl["lrv1d"].append(math.log(rv1d + EPS))
        do = pkeys[t] // 1440
        yr = yd_cache.get(do)
        if yr is None:
            yr = date.fromordinal(do).year; yd_cache[do] = yr
        gyear.append(yr)
    # HMM z-score + fit on dev 2020-2023 pooled sequence
    ng = len(grid_t)
    dev_idx = [i for i in range(ng) if 2020 <= gyear[i] <= 2023]
    stats = {}
    for f in HAR_FEATS:
        vals = [gl[f][i] for i in dev_idx]
        mu = sum(vals) / len(vals)
        sd = (sum((v - mu) ** 2 for v in vals) / len(vals)) ** 0.5
        if sd <= 1e-12: sd = 1.0
        stats[f] = (mu, sd)
    z = {f: [(gl[f][i] - stats[f][0]) / stats[f][1] for i in range(ng)]
         for f in HAR_FEATS}
    specs = {
        "multi_vol": (["lrv1", "lrv15", "lrv1h", "lrv1d"], 2),
        "single_1d": (["lrv1d"], 2),
    }
    hmm_post = {}
    for name, (hfields, K) in specs.items():
        t1 = time.time()
        seq_dev = [tuple(z[f][i] for f in hfields) for i in dev_idx]
        params = HMM.hmm_em_fit([seq_dev], K, len(hfields), max_iter=20,
                                tol=1e-5, verbose=False)
        seq_all = [tuple(z[f][i] for f in hfields) for i in range(ng)]
        posts = HMM.hmm_filter(seq_all, params)
        hmm_post[name] = [p[K - 1] for p in posts]
        print(f"[HMM {name}] fit+filter {time.time()-t1:.1f}s "
              f"diagA={[round(params['A'][k][k],4) for k in range(K)]}", flush=True)
    # build features per event
    feat_map = {}
    valid_count = 0
    for row in rows:
        evkey = int(float(row["event_key"]))
        limit = ((evkey + 1) // 15) * 15 - 15
        p = bisect.bisect_right(pkeys, limit) - 1
        if p < warmup:
            feat_map[row["event_id"]] = (0, ())
            continue
        rv1h = math.sqrt(max(0.0, prv2[p + 1] - prv2[p + 1 - 4]))
        rv1d = math.sqrt(max(0.0, prv2[p + 1] - prv2[p + 1 - WINDOW]))
        lrv1 = math.log(rv1[p] + EPS)
        lrv15 = math.log(rv15[p] + EPS)
        lrv1h = math.log(rv1h + EPS)
        lrv1d = math.log(rv1d + EPS)
        lw = []
        for j in range(J):
            P = wpref[j]
            e = (P[p + 1] - P[p + 1 - WINDOW]) / WINDOW
            lw.append(math.log(e + EPS))
        quad = quad_values(lrv1, lrv15, lrv1h, lrv1d)
        grid_r = (p - warmup) // STRIDE
        if grid_r >= ng: grid_r = ng - 1
        vals = [lrv1, lrv15, lrv1h, lrv1d] + lw + quad + [
            hmm_post["multi_vol"][grid_r], hmm_post["single_1d"][grid_r]]
        feat_map[row["event_id"]] = (1, tuple(round(x, 8) for x in vals))
        valid_count += 1
    print(f"valid_8e={valid_count}/{len(rows)} in {time.time()-t0:.1f}s", flush=True)
    # write joined event file (events only; controls not needed for CE model)
    out_path = args.out_dir / f"events_ce2_{sym}.csv.gz"
    out_fields = fields + ALL_8E_FEATS + ["valid_8e"]
    with gzip.open(out_path, "wt", newline="", encoding="utf-8", compresslevel=6) as f:
        w = csv.DictWriter(f, fieldnames=out_fields, extrasaction="ignore", restval="")
        w.writeheader()
        for row in rows:
            eid = row["event_id"]
            valid, vals = feat_map.get(eid, (0, ()))
            row["valid_8e"] = valid
            if valid:
                for k, v in zip(ALL_8E_FEATS, vals):
                    row[k] = v
            else:
                for k in ALL_8E_FEATS:
                    row[k] = 0.0
            w.writerow(row)
    print(f"Wrote {out_path} rows={len(rows)} elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
