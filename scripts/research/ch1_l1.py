#!/usr/bin/env python3
"""CH-1 Level 1 — chaos/nonlinear dynamics diagnostic with IAAFT surrogates.

FX7 (M15 trading-time panel) + NQ (15m built from 1m) returns at 15m and 1h;
fixed blocks N=256; RQA RR/DET/LAM, correlation dimension D2 (radii fixed),
Rosenstein LLE; 19 IAAFT surrogates per block (20 iterations, exact marginal
distribution + Fourier amplitudes). Vol-standardized returns r_t/sigma_t
(trailing 60 excluding current) to separate volatility clustering.
Primary 40-test family: 2 market groups x 2 timeframes x 2 series types x
5 metrics; combined block-z mean with 2000 random surrogate draws two-sided p;
BH-FDR; split/symbol consistency gate for volstd.

Pre-registration: research/chaos/2026-12-28-CH-1-protocol.md.
Outputs: data/research/chaos/ch1_*. Stdlib only.
"""
from __future__ import annotations

from array import array
import bisect
import csv
import gzip
import math
import random
import statistics
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import futures_ce2_features as FC
from multi_resolution_multifractal import fft

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/research/chaos"
FX_SYMS = CM.FX_SYMBOLS
TIME_FRAMES = ["15m", "1h"]
SERIES_TYPES = ["raw", "volstd"]
METRICS = ["RR", "DET", "LAM", "D2", "LLE"]
SPLITS = [("dev", date(2020, 1, 1).toordinal(), date(2023, 12, 31).toordinal()),
          ("val", date(2024, 1, 1).toordinal(), date(2025, 12, 31).toordinal()),
          ("legacy", date(2026, 1, 1).toordinal(), date(2026, 12, 24).toordinal())]
N = 256
K_BLOCKS = 4
R_SURR = 19
IAAFT_ITER = 20
M_EMB = 3
THEILER = 10
EPS = 1.0
KMAX = 20
RADII = [0.5, 0.75, 1.0, 1.5, 2.0, 3.0]
SEED = 20261228


def load_fx_series():
    groups = defaultdict(lambda: {"ret": array("d"), "day": array("i")})
    path = CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz"
    cache = {}
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            sym = row["symbol"]
            ds = row["day"]
            do = cache.get(ds)
            if do is None:
                do = date(int(ds[:4]), int(ds[4:6]), int(ds[6:8])).toordinal()
                cache[ds] = do
            groups[sym]["ret"].append(float(row["ret15"]))
            groups[sym]["day"].append(do)
    return groups


def build_nq_series():
    keys, closes = FC.load_bars_nq(CM.OUT_ROOT / "futures_hf/csv/NQ_1m.csv.gz")
    pkeys, ret1, rv1, ret15, rv15 = FC.build_panel(keys, closes)
    d0 = date(2020, 1, 1).toordinal(); d1 = date(2026, 12, 24).toordinal()
    ret = array("d"); days = array("i")
    for k, v in zip(pkeys, ret15):
        do = k // 1440
        if d0 <= do <= d1:
            ret.append(float(v)); days.append(do)
    return {"ret": ret, "day": days}


def make_h1(ret, day):
    r1 = []
    d1 = []
    n = len(ret)
    for i in range(0, n - 3, 4):
        r1.append(ret[i] + ret[i + 1] + ret[i + 2] + ret[i + 3])
        d1.append(day[i + 3])
    return r1, d1


def make_volstd(ret):
    n = len(ret)
    out = [float("nan")] * n
    if n <= 60:
        return out
    win = list(ret[:60])
    s = sum(win)
    ss = sum(v * v for v in win)
    for t in range(60, n):
        var = (ss - s * s / 60.0) / 59.0
        sd = math.sqrt(var) if var > 0 else 0.0
        out[t] = (ret[t] / sd) if sd > 1e-9 else float("nan")
        old = ret[t - 60]; new = ret[t]
        s += new - old
        ss += new * new - old * old
    return out


def embed_normalize(block):
    n = len(block)
    m = sum(block) / n
    sd = math.sqrt(sum((v - m) ** 2 for v in block) / n)
    if not (sd > 1e-12):
        return None
    x = [(v - m) / sd for v in block]
    Ne = n - (M_EMB - 1)
    x0 = x[:Ne]; x1 = x[1:Ne + 1]; x2 = x[2:Ne + 2]
    return x0, x1, x2, Ne


def compute_metrics(block):
    emb = embed_normalize(block)
    if emb is None:
        return None
    x0, x1, x2, Ne = emb
    rows = [bytearray(Ne) for _ in range(Ne)]
    rec = 0
    count_pairs = 0
    nn_idx = [-1] * Ne
    nn_d2 = [1e300] * Ne
    dists = []
    eps2 = EPS * EPS
    for i in range(Ne):
        xi0 = x0[i]; xi1 = x1[i]; xi2 = x2[i]
        row = rows[i]
        start = i + THEILER + 1
        for j in range(start, Ne):
            d0 = xi0 - x0[j]; d1 = xi1 - x1[j]; d2 = xi2 - x2[j]
            dd = d0 * d0 + d1 * d1 + d2 * d2
            dists.append(dd)
            if dd <= eps2:
                row[j] = 1; rows[j][i] = 1; rec += 1
            if dd < nn_d2[i]:
                nn_d2[i] = dd; nn_idx[i] = j
            if dd < nn_d2[j]:
                nn_d2[j] = dd; nn_idx[j] = i
        count_pairs += max(0, Ne - start)
    if count_pairs == 0:
        return None
    rr = rec / count_pairs
    # DET diagonal lines (upper diagonals, symmetric duplicates cancel)
    det_sum = 0
    for d in range(THEILER + 1, Ne):
        run = 0
        lim = Ne - d
        for i in range(lim):
            if rows[i][i + d]:
                run += 1
            else:
                if run >= 2:
                    det_sum += run
                run = 0
        if run >= 2:
            det_sum += run
    det = det_sum / rec if rec > 0 else float("nan")
    # LAM vertical lines via symmetry = upper horizontal runs
    lam_sum = 0
    for i in range(Ne):
        row = rows[i]
        run = 0
        for j in range(i + THEILER + 1, Ne):
            if row[j]:
                run += 1
            else:
                if run >= 2:
                    lam_sum += run
                run = 0
        if run >= 2:
            lam_sum += run
    lam = lam_sum / rec if rec > 0 else float("nan")
    # D2 correlation dimension
    dists.sort()
    nd = len(dists)
    pts = []
    for r in RADII:
        cnt = bisect.bisect_right(dists, r * r)
        if cnt > 0:
            pts.append((math.log(r), math.log(cnt / nd)))
    if len(pts) >= 3:
        mx = sum(p[0] for p in pts) / len(pts)
        my = sum(p[1] for p in pts) / len(pts)
        num = sum((p[0] - mx) * (p[1] - my) for p in pts)
        den = sum((p[0] - mx) ** 2 for p in pts)
        d2 = num / den if den > 0 else float("nan")
    else:
        d2 = float("nan")
    # Rosenstein LLE
    logs = []
    for k in range(1, KMAX + 1):
        s = 0.0; cnt = 0
        for i in range(Ne - k):
            j = nn_idx[i]
            if j < 0 or j + k >= Ne:
                continue
            d0 = x0[i + k] - x0[j + k]
            d1 = x1[i + k] - x1[j + k]
            d2v = x2[i + k] - x2[j + k]
            dd = d0 * d0 + d1 * d1 + d2v * d2v
            if dd > 1e-30:
                s += 0.5 * math.log(dd); cnt += 1
        if cnt > 0:
            logs.append((k, s / cnt))
    if len(logs) >= 3:
        mx = sum(k for k, _ in logs) / len(logs)
        my = sum(v for _, v in logs) / len(logs)
        num = sum((k - mx) * (v - my) for k, v in logs)
        den = sum((k - mx) ** 2 for k, _ in logs)
        lle = num / den if den > 0 else float("nan")
    else:
        lle = float("nan")
    return {"RR": rr, "DET": det, "LAM": lam, "D2": d2, "LLE": lle}


def iaaft(x, rng, n_iter=IAAFT_ITER):
    n = len(x)
    xs = sorted(x)
    X = fft([complex(v, 0.0) for v in x])
    targ = [abs(v) for v in X]
    y = list(x)
    rng.shuffle(y)
    for _ in range(n_iter):
        Z = fft([complex(v, 0.0) for v in y])
        Z2 = [0j] * n
        Z2[0] = complex(targ[0], 0.0)
        if n % 2 == 0:
            Z2[n // 2] = complex(targ[n // 2], 0.0)
        for k in range(1, (n + 1) // 2):
            ang = math.atan2(Z[k].imag, Z[k].real)
            zz = complex(targ[k] * math.cos(ang), targ[k] * math.sin(ang))
            Z2[k] = zz; Z2[n - k] = zz.conjugate()
        zt = fft(Z2, invert=True)
        order = sorted(range(n), key=lambda i: zt[i].real)
        y = [0.0] * n
        for rank, idx in enumerate(order):
            y[idx] = xs[rank]
    return y


def block_starts(days, raw, vstd, d0, d1):
    n = len(days)
    run = []; best = []
    prev = -2
    for i in range(n):
        if not (d0 <= days[i] <= d1):
            continue
        if not (math.isfinite(raw[i]) and math.isfinite(vstd[i])):
            continue
        if i != prev + 1:
            if len(run) > len(best):
                best = run
            run = []
        run.append(i)
        prev = i
    if len(run) > len(best):
        best = run
    L = len(best)
    starts = []
    if L < N:
        return starts
    for k in range(K_BLOCKS):
        seg_a = best[(k * L) // K_BLOCKS]
        seg_b = best[((k + 1) * L) // K_BLOCKS - 1] if k < K_BLOCKS - 1 else best[-1]
        S = seg_b - seg_a + 1
        if S < N:
            continue
        starts.append(seg_a + (S - N) // 2)
    return starts


def aggregate_cell(blocks, reps=2000, seed=123):
    # blocks: list of dicts with obs, surrs, symbol, split
    zb = []; szb = []; delta_b = []
    valid = []
    for b in blocks:
        obs = b["obs"]
        surrs = [s for s in b["surrs"] if s is not None and math.isfinite(s)]
        if obs is None or not math.isfinite(obs) or len(surrs) < 5:
            continue
        mu = sum(surrs) / len(surrs)
        sd = statistics.stdev(surrs) if len(surrs) >= 2 else 0.0
        if sd <= 1e-12:
            sd = 1e-12
        z = (obs - mu) / sd
        sz = [(s - mu) / sd for s in surrs]
        zb.append(z); szb.append(sz); delta_b.append(obs - mu)
        valid.append(b)
    k = len(zb)
    if k == 0:
        return {"n_blocks": 0, "mean_z": float("nan"), "mean_delta": float("nan"),
                "p": float("nan"), "frac_obs_gt": float("nan")}
    obs_mean = sum(zb) / k
    delta_mean = sum(delta_b) / k
    frac_gt = 0
    for b in valid:
        sv = [s for s in b["surrs"] if s is not None and math.isfinite(s)]
        if b["obs"] > sum(sv) / len(sv):
            frac_gt += 1
    frac_gt /= k
    rng = random.Random(seed)
    ge = 0
    for _ in range(reps):
        tot = 0.0
        for sz in szb:
            tot += sz[rng.randrange(len(sz))]
        if abs(tot / k) >= abs(obs_mean):
            ge += 1
    p = (ge + 1.0) / (reps + 1.0)
    return {"n_blocks": k, "mean_z": obs_mean, "mean_delta": delta_mean,
            "p": p, "frac_obs_gt": frac_gt}


def bh_fdr(ps):
    m = len(ps)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: ps[i])
    q = [1.0] * m; prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        val = min(prev, ps[i] * m / rank)
        q[i] = val; prev = val
    return q


def write_rows(path, rows, gz=False):
    if not rows:
        return
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    cm = (gzip.open(path, "wt", newline="", encoding="utf-8", compresslevel=6)
          if gz else path.open("w", newline="", encoding="utf-8"))
    with cm as f:
        w = csv.DictWriter(f, fieldnames=keys, restval="")
        w.writeheader()
        for r in rows:
            out = {}
            for k in keys:
                v = r.get(k, "")
                if isinstance(v, float):
                    if math.isnan(v): out[k] = ""
                    elif math.isinf(v): out[k] = "inf"
                    else: out[k] = round(v, 8)
                else: out[k] = v
            w.writerow(out)


def main() -> int:
    t0 = time.time(); OUT.mkdir(parents=True, exist_ok=True)
    # Load series
    fx15 = load_fx_series()
    nq15 = build_nq_series()
    series = {}
    for sym in FX_SYMS:
        g = fx15[sym]
        ret = list(g["ret"]); days = list(g["day"])
        r1, d1 = make_h1(ret, days)
        series[("FX", sym, "15m")] = (days, ret)
        series[("FX", sym, "1h")] = (d1, r1)
    ret = list(nq15["ret"]); days = list(nq15["day"])
    r1, d1 = make_h1(ret, days)
    series[("NQ", "NQ", "15m")] = (days, ret)
    series[("NQ", "NQ", "1h")] = (d1, r1)
    print(f"series loaded elapsed={time.time()-t0:.1f}s", flush=True)
    # Build block tasks deterministic
    tasks = []
    block_info = []
    for (grp, sym, tf), (days, raw) in sorted(series.items()):
        vstd = make_volstd(raw)
        for spname, d0, d1 in SPLITS:
            starts = block_starts(days, raw, vstd, d0, d1)
            for k, st in enumerate(starts):
                for stype in SERIES_TYPES:
                    arr = raw if stype == "raw" else vstd
                    block = arr[st:st + N]
                    if any(not math.isfinite(x) for x in block):
                        continue
                    tasks.append({"grp": grp, "symbol": sym, "tf": tf,
                                  "split": spname, "k": k, "series": stype,
                                  "block": block})
        print(f"[{grp} {sym} {tf}] len={len(raw)} blocks_total_so_far={len(tasks)} "
              f"elapsed={time.time()-t0:.1f}s", flush=True)
    results = []  # each: grp,symbol,tf,split,k,series,metric,obs,surrs list
    for bi, t in enumerate(tasks):
        rng = random.Random(SEED + bi)
        block = t["block"]
        obs = compute_metrics(block)
        if obs is None:
            continue
        surr_metrics = {m: [] for m in METRICS}
        for r_i in range(R_SURR):
            sx = iaaft(block, rng)
            mm = compute_metrics(sx)
            if mm is None:
                continue
            for m in METRICS:
                surr_metrics[m].append(mm[m])
        for m in METRICS:
            results.append({
                "grp": t["grp"], "symbol": t["symbol"], "tf": t["tf"],
                "split": t["split"], "k": t["k"], "series": t["series"],
                "metric": m, "obs": obs[m],
                "surrs": surr_metrics[m],
            })
        if (bi + 1) % 16 == 0:
            print(f"block {bi+1}/{len(tasks)} elapsed={time.time()-t0:.1f}s",
                  flush=True)
    # Aggregate primary 40 cells
    by_cell = defaultdict(list)
    for r in results:
        key = (r["grp"], r["tf"], r["series"], r["metric"])
        by_cell[key].append({
            "obs": r["obs"], "surrs": r["surrs"],
            "symbol": r["symbol"], "split": r["split"],
        })
    agg_rows = []
    for grp in ("FX", "NQ"):
        for tf in TIME_FRAMES:
            for se in SERIES_TYPES:
                for met in METRICS:
                    blocks = by_cell.get((grp, tf, se, met), [])
                    a = aggregate_cell(blocks)
                    a.update({"market_group": grp, "timeframe": tf,
                              "series": se, "metric": met})
                    agg_rows.append(a)
    qs = bh_fdr([r["p"] if math.isfinite(r["p"]) else 1.0 for r in agg_rows])
    for r, q in zip(agg_rows, qs):
        r["q_primary"] = q
    # Split/symbol aggregates
    split_rows = []
    sym_rows = []
    for grp in ("FX", "NQ"):
        for tf in TIME_FRAMES:
            for se in SERIES_TYPES:
                for met in METRICS:
                    blocks = by_cell.get((grp, tf, se, met), [])
                    for sp in ("dev", "val", "legacy"):
                        sub = [b for b in blocks if b["split"] == sp]
                        a = aggregate_cell(sub, reps=500,
                                           seed=abs(sum(ord(ch) * (i + 1) for i, ch in enumerate(f'{grp}|{tf}|{se}|{met}|{sp}'))) % 100000)
                        a.update({"market_group": grp, "timeframe": tf,
                                  "series": se, "metric": met, "split": sp})
                        split_rows.append(a)
                    syms = sorted(set(b["symbol"] for b in blocks))
                    for sym in syms:
                        sub = [b for b in blocks if b["symbol"] == sym]
                        a = aggregate_cell(sub, reps=500,
                                           seed=abs(sum(ord(ch) * (i + 1) for i, ch in enumerate(f'{grp}|{tf}|{se}|{met}|{sym}'))) % 100000)
                        a.update({"market_group": grp, "timeframe": tf,
                                  "series": se, "metric": met, "symbol": sym})
                        sym_rows.append(a)
    # Gate
    gate_cells = []
    for r in agg_rows:
        if r["series"] != "volstd" or not (r["q_primary"] < 0.05):
            continue
        sign = 1 if r["mean_z"] > 0 else (-1 if r["mean_z"] < 0 else 0)
        if sign == 0:
            continue
        sps = [x for x in split_rows if x["market_group"] == r["market_group"]
               and x["timeframe"] == r["timeframe"] and x["series"] == r["series"]
               and x["metric"] == r["metric"]]
        split_ok = len(sps) >= 3 and all((x["mean_z"] > 0) == (sign > 0) for x in sps if math.isfinite(x["mean_z"]))
        if r["market_group"] == "FX":
            syms = [x for x in sym_rows if x["market_group"] == "FX"
                    and x["timeframe"] == r["timeframe"] and x["series"] == r["series"]
                    and x["metric"] == r["metric"]]
            same = sum(1 for x in syms if (x["mean_z"] > 0) == (sign > 0))
            sym_ok = same >= 6
        else:
            sym_ok = True
        if split_ok and sym_ok:
            gate_cells.append({"market_group": r["market_group"],
                               "timeframe": r["timeframe"],
                               "series": r["series"], "metric": r["metric"],
                               "q": r["q_primary"], "mean_z": r["mean_z"]})
    gate_passed = len(gate_cells) > 0
    # write outputs
    write_rows(OUT / "ch1_aggregate.csv", agg_rows)
    write_rows(OUT / "ch1_splits.csv", split_rows)
    write_rows(OUT / "ch1_symbols.csv", sym_rows)
    write_rows(OUT / "ch1_blocks.csv.gz", [
        {"market_group": r["grp"], "symbol": r["symbol"], "timeframe": r["tf"],
         "split": r["split"], "block": r["k"], "series": r["series"],
         "metric": r["metric"], "obs": r["obs"],
         "surr_mean": (sum(r["surrs"]) / len(r["surrs"])) if r["surrs"] else float("nan"),
         "surr_sd": (statistics.stdev(r["surrs"]) if len(r["surrs"]) >= 2 else float("nan")),
         "n_surr": len(r["surrs"])}
        for r in results], gz=True)
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v): return ""
            return f"{v:.{nd}f}"
        return str(v)
    rep = [
        "# CH-1 Level 1 — Chaos / nonlinear dynamics diagnostic (FX7 + NQ)",
        "",
        "Pre-registered protocol: research/chaos/2026-12-28-CH-1-protocol.md. Fixed blocks N=256 returns, K=4 per symbol/timeframe/split; 19 IAAFT surrogates/block; RQA RR/DET/LAM, D2, Rosenstein LLE. Primary 40-test family (2 groups × 2 tf × 2 series × 5 metrics), combined block z with 2000 random surrogate draws, BH-FDR.",
        f"- Blocks processed (block-series): {len(tasks)}; elapsed={time.time()-t0:.1f}s",
        "",
        "## Primary aggregate (all splits; block mean z vs IAAFT surrogates)",
        "",
        "| group | tf | series | metric | n_blocks | mean_z | mean_delta | frac obs>surr | p | q |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in agg_rows:
        rep.append(f"| {r['market_group']} | {r['timeframe']} | {r['series']} "
                   f"| {r['metric']} | {r['n_blocks']} | {fn(r['mean_z'])} "
                   f"| {fn(r['mean_delta'])} | {fn(r['frac_obs_gt'])} "
                   f"| {fn(r['p'])} | {fn(r['q_primary'])} |")
    rep += ["", "## Gate", "",
            f"- CH-1 L1 volstd gate: **{'PASSED' if gate_passed else 'FAILED'}** "
            f"({len(gate_cells)} surviving volstd cells)"]
    if gate_cells:
        for g in gate_cells:
            rep.append(f"  - {g['market_group']} {g['timeframe']} {g['metric']} "
                       f"q={fn(g['q'])} mean_z={fn(g['mean_z'])}")
    # raw significant cells note
    raw_sig = [r for r in agg_rows if r["series"] == "raw" and
               math.isfinite(r["q_primary"]) and r["q_primary"] < 0.05]
    rep.append(f"- Raw-series FDR-significant cells (reported; not validation): {len(raw_sig)}")
    for r in raw_sig:
        rep.append(f"  - {r['market_group']} {r['timeframe']} {r['metric']} "
                   f"q={fn(r['q_primary'])} mean_z={fn(r['mean_z'])}")
    rep += ["", "## Outputs", "- `ch1_aggregate.csv`, `ch1_splits.csv`, `ch1_symbols.csv`, `ch1_blocks.csv.gz`.", ""]
    (OUT / "ch1_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    import json
    with (OUT / "ch1_gate.json").open("w", encoding="utf-8") as f:
        json.dump({"gate_passed": gate_passed, "cells": gate_cells}, f, indent=2)
    print(f"Wrote CH-1 outputs elapsed={time.time()-t0:.1f}s gate={gate_passed}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
