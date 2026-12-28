#!/usr/bin/env python3
"""CE-2 (Section 8E) — build event-time wavelet/quadratic/HMM features for CE-1 events.

Joins frozen CE-1 events to causal 15m trading-time panel features (MR-3/5b):
  latest completed 15m interval with close <= event decision close (event_key+1);
  HAR4 log-vol, 10 causal db4 MODWT log wavelet energies (J=10, W=96, same
  warmup as MR-3/5b), 10 quadratic HAR-vol terms, 2 HMM posteriors fit on dev
  pooled stride-8 grid rows (multi_vol K2 + single_1d K2, MR-5b specs).
Events before causal wavelet warmup are marked valid_8e=0 and excluded from all
CE-2 models.

Output: data/research/ce/ce2/ce2_events.csv.gz
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
import time
from array import array
from bisect import bisect_right
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_hmm as HMM
import multi_resolution_wavelet as WV

EPS = WV.EPS
J = 10
WINDOW = 96
STRIDE = 8
HAR_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d"]
WAVE_FEATS = [f"lw{j}" for j in range(1, J + 1)]
QUAD_FEATS = [
    "quad_sq_lrv1", "quad_sq_lrv15", "quad_sq_lrv1h", "quad_sq_lrv1d",
    "quad_lrv1_lrv15", "quad_lrv1_lrv1h", "quad_lrv1_lrv1d",
    "quad_lrv15_lrv1h", "quad_lrv15_lrv1d", "quad_lrv1h_lrv1d",
]
HMM_FEATS = ["p_multi_vol", "p_single_1d"]
ALL_8E_FEATS = HAR_FEATS + WAVE_FEATS + QUAD_FEATS + HMM_FEATS


def quad_values(lrv1, lrv15, lrv1h, lrv1d):
    return [
        lrv1 * lrv1, lrv15 * lrv15, lrv1h * lrv1h, lrv1d * lrv1d,
        lrv1 * lrv15, lrv1 * lrv1h, lrv1 * lrv1d,
        lrv15 * lrv1h, lrv15 * lrv1d, lrv1h * lrv1d,
    ]


def read_ce1_meta(path):
    events_by_pair = {}
    fields = None
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        fields = list(r.fieldnames)
        for row in r:
            events_by_pair.setdefault(row["pair"], []).append(
                (row["event_id"], int(row["event_key"])))
    return fields, events_by_pair


def process_panel_symbol(sym, events, wave_cache):
    """Read panel rows for one symbol, compute event features/grid arrays."""
    keys = array("q"); days = array("i")
    ret1 = array("d"); rv1 = array("d"); ret15 = array("d"); rv15 = array("d")
    dord_cache = {}
    with gzip.open(wave_cache["panel"], "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if row["symbol"] != sym:
                continue
            ds = row["day"]
            do = dord_cache.get(ds)
            if do is None:
                do = date(int(ds[:4]), int(ds[4:6]), int(ds[6:8])).toordinal()
                dord_cache[ds] = do
            keys.append(do * 1440 + int(row["minute"]))
            days.append(int(ds))
            ret1.append(float(row["ret1"])); rv1.append(float(row["rv1"]))
            ret15.append(float(row["ret15"])); rv15.append(float(row["rv15"]))
    n = len(keys)
    wpref, max_lag = WV.causal_modwt_prefix_sq(rv15, J)
    warmup = min(max_lag + WINDOW + max(0, WINDOW - 1), n - 10)
    # prefix sums of rv15^2
    prv2 = [0.0] * (n + 1)
    acc = 0.0
    for i in range(n):
        v = rv15[i]
        acc += v * v
        prv2[i + 1] = acc
    # grid rows for HMM (stride 8 from warmup)
    grid_t = list(range(warmup, n, STRIDE))
    ng = len(grid_t)
    g = {
        "t": grid_t,
        "lrv1": array("d"), "lrv15": array("d"),
        "lrv1h": array("d"), "lrv1d": array("d"),
        "day": array("i"),
    }
    for t in grid_t:
        rv1h = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 4]))
        rv1d = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - WINDOW]))
        g["lrv1"].append(math.log(rv1[t] + EPS))
        g["lrv15"].append(math.log(rv15[t] + EPS))
        g["lrv1h"].append(math.log(rv1h + EPS))
        g["lrv1d"].append(math.log(rv1d + EPS))
        g["day"].append(days[t])
    # event features
    feats = {}
    lim_keys = keys
    for eid, evkey in events:
        limit = ((evkey + 1) // 15) * 15 - 15
        p = bisect_right(lim_keys, limit) - 1
        if p < warmup:
            feats[eid] = (0, () )  # invalid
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
        if grid_r >= ng:
            grid_r = ng - 1
        vals = [lrv1, lrv15, lrv1h, lrv1d] + lw + quad
        feats[eid] = (grid_r, tuple(round(v, 8) for v in vals))
    return feats, g


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ce1", type=Path,
                    default=CM.OUT_ROOT / "ce/ce1/ce1_events.csv.gz")
    ap.add_argument("--panel", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    ap.add_argument("--out", type=Path,
                    default=CM.OUT_ROOT / "ce/ce2/ce2_events.csv.gz")
    args = ap.parse_args()
    t0 = time.time()
    fields, events_by_pair = read_ce1_meta(args.ce1)
    print(f"CE1 events={sum(len(v) for v in events_by_pair.values())} "
          f"pairs={sorted(events_by_pair)} in {time.time()-t0:.1f}s", flush=True)
    # First pass panel symbols (we need symbols in panel order; use union of pairs)
    symbols = sorted(events_by_pair.keys())
    # panel file order: process symbol by scanning full panel per symbol is slow;
    # instead we load panel grouped symbol chunks in one pass below.
    # Group panel rows by symbol once.
    panel_groups = {}
    dord_cache = {}
    with gzip.open(args.panel, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        cur_sym = None
        chunk = []
        for row in r:
            s = row["symbol"]
            if s != cur_sym:
                if cur_sym is not None:
                    panel_groups[cur_sym] = chunk
                cur_sym = s; chunk = []
            chunk.append((
                row["day"], int(row["minute"]),
                float(row["ret1"]), float(row["rv1"]),
                float(row["ret15"]), float(row["rv15"]),
            ))
        if cur_sym is not None:
            panel_groups[cur_sym] = chunk
    print(f"loaded panel groups={ {k: len(v) for k, v in panel_groups.items()} } "
          f"in {time.time()-t0:.1f}s", flush=True)

    event_feats = {}
    grid_data = {}
    for sym in sorted(panel_groups.keys()):
        if sym not in events_by_pair:
            continue
        raw = panel_groups[sym]
        keys = array("q"); days = array("i")
        ret1 = array("d"); rv1 = array("d"); ret15 = array("d"); rv15 = array("d")
        dc = {}
        for ds, minute, a, b, c, d in raw:
            do = dc.get(ds)
            if do is None:
                do = date(int(ds[:4]), int(ds[4:6]), int(ds[6:8])).toordinal()
                dc[ds] = do
            keys.append(do * 1440 + minute)
            days.append(int(ds))
            ret1.append(a); rv1.append(b); ret15.append(c); rv15.append(d)
        del panel_groups[sym]
        n = len(keys)
        wpref, max_lag = WV.causal_modwt_prefix_sq(rv15, J)
        warmup = min(max_lag + WINDOW + max(0, WINDOW - 1), n - 10)
        prv2 = [0.0] * (n + 1)
        acc = 0.0
        for i in range(n):
            v = rv15[i]; acc += v * v; prv2[i + 1] = acc
        grid_t = list(range(warmup, n, STRIDE))
        glrv = {f: array("d") for f in HAR_FEATS}
        gday = array("i")
        for t in grid_t:
            rv1h = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 4]))
            rv1d = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - WINDOW]))
            glrv["lrv1"].append(math.log(rv1[t] + EPS))
            glrv["lrv15"].append(math.log(rv15[t] + EPS))
            glrv["lrv1h"].append(math.log(rv1h + EPS))
            glrv["lrv1d"].append(math.log(rv1d + EPS))
            gday.append(days[t])
        grid_data[sym] = {"lrv": glrv, "day": gday}
        for eid, evkey in events_by_pair[sym]:
            limit = ((evkey + 1) // 15) * 15 - 15
            p = bisect_right(keys, limit) - 1
            if p < warmup:
                event_feats[eid] = (0, ())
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
            if grid_r >= len(grid_t):
                grid_r = len(grid_t) - 1
            vals = [lrv1, lrv15, lrv1h, lrv1d] + lw + quad
            event_feats[eid] = (grid_r, tuple(round(v, 8) for v in vals))
        print(f"[panel {sym}] intervals={n} warmup={warmup} grid={len(grid_t)} "
              f"events={len(events_by_pair[sym])} elapsed={time.time()-t0:.1f}s",
              flush=True)

    # HMM fit pooled on dev grid rows (per-symbol dev z-score) + causal filter all grid rows
    zdata = {}
    for sym, gd in grid_data.items():
        glrv = gd["lrv"]; day = gd["day"]
        nrow = len(day)
        dev_idx = [i for i in range(nrow) if day[i] < 20240101]
        stats = {}
        for f in HAR_FEATS:
            vals = [glrv[f][i] for i in dev_idx]
            mu = sum(vals) / len(vals)
            sd = (sum((v - mu) ** 2 for v in vals) / len(vals)) ** 0.5
            if sd <= 1e-12:
                sd = 1.0
            stats[f] = (mu, sd)
        z = {f: [(glrv[f][i] - stats[f][0]) / stats[f][1] for i in range(nrow)]
             for f in HAR_FEATS}
        zdata[sym] = z
    specs = {
        "multi_vol": (["lrv1", "lrv15", "lrv1h", "lrv1d"], 2),
        "single_1d": (["lrv1d"], 2),
    }
    hmm_posts = {}
    for name, (hfields, K) in specs.items():
        t1 = time.time()
        dev_seqs = []
        for sym in sorted(zdata):
            z = zdata[sym]
            day = grid_data[sym]["day"]
            seq = [tuple(z[f][i] for f in hfields)
                   for i in range(len(day)) if day[i] < 20240101]
            dev_seqs.append(seq)
        params = HMM.hmm_em_fit(dev_seqs, K, len(hfields), max_iter=20, tol=1e-5,
                                verbose=False)
        post_by_sym = {}
        for sym in sorted(zdata):
            z = zdata[sym]
            nrow = len(grid_data[sym]["day"])
            seq = [tuple(z[f][i] for f in hfields) for i in range(nrow)]
            posts = HMM.hmm_filter(seq, params)
            post_by_sym[sym] = [p[K - 1] for p in posts]
        hmm_posts[name] = post_by_sym
        print(f"[HMM {name}] fit+filter {time.time()-t1:.1f}s "
              f"diagA={[round(params['A'][k][k],4) for k in range(K)]}", flush=True)

    # Determine symbol per event_id
    event_sym = {}
    for sym, evs in events_by_pair.items():
        for eid, _ in evs:
            event_sym[eid] = sym
    # Assemble 26 features including HMM
    full_feats = {}
    n_valid = 0
    for eid, (grid_r, vals) in event_feats.items():
        if not vals:
            full_feats[eid] = (0, ())
            continue
        sym = event_sym[eid]
        pm = hmm_posts["multi_vol"][sym][grid_r]
        ps = hmm_posts["single_1d"][sym][grid_r]
        fv = list(vals) + [pm, ps]
        full_feats[eid] = (1, tuple(round(x, 8) for x in fv))
        n_valid += 1
    print(f"events valid_8e={n_valid}/{len(full_feats)} elapsed={time.time()-t0:.1f}s",
          flush=True)

    # Stream CE1 and write CE2 with joined features
    out_fields = fields + ALL_8E_FEATS + ["valid_8e"]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    n_written = 0
    with gzip.open(args.ce1, "rt", newline="", encoding="utf-8") as fin, \
         gzip.open(args.out, "wt", newline="", encoding="utf-8", compresslevel=6) as fout:
        r = csv.DictReader(fin)
        w = csv.DictWriter(fout, fieldnames=out_fields, extrasaction="ignore", restval="")
        w.writeheader()
        for row in r:
            eid = row["event_id"]
            valid, vals = full_feats.get(eid, (0, ()))
            row["valid_8e"] = valid
            if valid and vals:
                for k, v in zip(ALL_8E_FEATS, vals):
                    row[k] = v
            else:
                for k in ALL_8E_FEATS:
                    row[k] = 0.0
            w.writerow(row)
            n_written += 1
    print(f"Wrote {args.out} rows={n_written} elapsed={time.time()-t0:.1f}s",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
