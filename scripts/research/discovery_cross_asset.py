#!/usr/bin/env python3
"""Discovery D5.1 — cross-asset lead-lag / factor structure on FX7 M15.

Aligned M15 log returns from the early (2020-2021) + main (2022-2026) exports.
Computes:
  - average pairwise correlation and top eigenvalue of the correlation matrix;
  - ordered-pair lead-lag correlations for lags 1..12 M15 bars (15m-3h),
    split into dev (2020-2023) and val (2024-2026);
  - same after removing the common FX7 mean factor (residual lead-lag).

A candidate lead-lag must have the same sign and comparable magnitude in dev
and val; this screen is descriptive, not a trading strategy.

Usage:
  python3 scripts/research/discovery_cross_asset.py --timeframe M15 --lags 1,2,3,4,6,8,12
"""
from __future__ import annotations

import argparse
import math
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM


def load_m15_multi(sym: str, dirs: list[Path]):
    seen = {}
    for d in dirs:
        p = d / f"research_bars_{sym}_M15.csv"
        if not p.exists():
            continue
        for b in CM.load_intraday_bars(p):
            seen[(b[0], b[1])] = b[6]  # close
    return seen


def corr_lists(xs, ys, idxs=None):
    if idxs is None:
        n = len(xs)
        idxs = range(n)
    else:
        n = len(idxs)
    if n < 10:
        return 0.0
    # use index iterator once; compute sums
    sx = sy = sxx = syy = sxy = 0.0
    for k in idxs:
        if isinstance(k, int):
            x = xs[k]
            y = ys[k]
        else:
            x = xs[k[0]]
            y = ys[k[1]]
        sx += x; sy += y; sxx += x * x; syy += y * y; sxy += x * y
    mx = sx / n; my = sy / n
    cov = sxy / n - mx * my
    vx = sxx / n - mx * mx
    vy = syy / n - my * my
    if vx <= 0 or vy <= 0:
        return 0.0
    return cov / math.sqrt(vx * vy)


def top_eigenvalue(mat):
    n = len(mat)
    v = [1.0 / math.sqrt(n)] * n
    lam = 1.0
    for _ in range(200):
        w = [sum(mat[i][j] * v[j] for j in range(n)) for i in range(n)]
        nrm = math.sqrt(sum(x * x for x in w))
        if nrm == 0:
            return 0.0
        v = [x / nrm for x in w]
        new_lam = sum(v[i] * sum(mat[i][j] * v[j] for j in range(n)) for i in range(n))
        if abs(new_lam - lam) < 1e-12:
            lam = new_lam
            break
        lam = new_lam
    return lam


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--timeframe", default="M15", choices=["M15", "M5", "M1"])
    ap.add_argument("--lags", default="1,2,3,4,6,8,12")
    ap.add_argument("--bars-dirs", default="data/research/bars_early,data/research/bars")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "discovery_cross_asset")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    dirs = [CM.ROOT / d.strip() for d in args.bars_dirs.split(",") if d.strip()]
    lags = [int(x) for x in args.lags.split(",") if x.strip()]
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # Load closes and align common bar timestamps.
    closes = {}
    for sym in symbols:
        # rename loader file suffix based on timeframe
        m = {}
        for d in dirs:
            p = d / f"research_bars_{sym}_{args.timeframe}.csv"
            if not p.exists():
                continue
            for b in CM.load_intraday_bars(p):
                m[(b[0], b[1])] = b[5]
        if m:
            closes[sym] = m
    symbols = [s for s in symbols if s in closes]
    if len(symbols) < 2:
        print("insufficient symbols", file=sys.stderr)
        return 2
    keys = sorted(set.intersection(*(set(closes[s].keys()) for s in symbols)))
    # valid consecutive returns across aligned keys (same NY day, step = expected minutes)
    step = {"M1": 1, "M5": 5, "M15": 15}[args.timeframe]
    returns = {s: [None] * len(keys) for s in symbols}
    for s in symbols:
        c = [closes[s][k] for k in keys]
        for i in range(1, len(keys)):
            pd, pm = keys[i - 1]; d, mn = keys[i]
            if d != pd or mn - pm != step:
                continue
            if c[i - 1] > 0 and c[i] > 0:
                returns[s][i] = math.log(c[i] / c[i - 1])
    valid_idx = [i for i in range(len(keys)) if all(returns[s][i] is not None for s in symbols)]
    days = [k[0] for k in keys]
    abs_min = [k[0] * 1440 + k[1] for k in keys]
    dev_idx = [i for i in valid_idx if days[i] < 20240101]
    val_idx = [i for i in valid_idx if days[i] >= 20240101]
    all_idx = valid_idx
    print(f"aligned keys={len(keys)} valid_returns={len(all_idx)} dev={len(dev_idx)} val={len(val_idx)}", flush=True)

    # Correlation matrix (lag 0) on dev / val
    n = len(symbols)
    corr_dev = [[0.0] * n for _ in range(n)]
    corr_val = [[0.0] * n for _ in range(n)]
    for i in range(n):
        corr_dev[i][i] = corr_val[i][i] = 1.0
        for j in range(i + 1, n):
            cdev = corr_lists(returns[symbols[i]], returns[symbols[j]], dev_idx)
            cval = corr_lists(returns[symbols[i]], returns[symbols[j]], val_idx)
            corr_dev[i][j] = corr_dev[j][i] = cdev
            corr_val[i][j] = corr_val[j][i] = cval
    avg_pair_dev = sum(corr_dev[i][j] for i in range(n) for j in range(i + 1, n)) / max(1, n * (n - 1) / 2)
    avg_pair_val = sum(corr_val[i][j] for i in range(n) for j in range(i + 1, n)) / max(1, n * (n - 1) / 2)
    eig_dev = top_eigenvalue(corr_dev)
    eig_val = top_eigenvalue(corr_val)

    # Common mean factor residualization (betas estimated on dev, applied to all)
    mean_ret = [sum(returns[s][i] if returns[s][i] is not None else 0.0 for s in symbols) / n
                for i in range(len(keys))]
    betas = {}
    for s in symbols:
        xs = [returns[s][i] for i in dev_idx if returns[s][i] is not None]
        ms = [mean_ret[i] for i in dev_idx if returns[s][i] is not None]
        mx = sum(ms) / len(ms)
        my = sum(xs) / len(xs)
        cov = sum((ms[k] - mx) * (xs[k] - my) for k in range(len(xs)))
        var = sum((ms[k] - mx) ** 2 for k in range(len(xs)))
        betas[s] = cov / var if var > 0 else 0.0
    resid = {s: [None if returns[s][i] is None else returns[s][i] - betas[s] * mean_ret[i]
                 for i in range(len(keys))] for s in symbols}

    def lag_scan(series_map):
        rows = []
        for i in range(n):
            for j in range(n):
                if i == j:
                    continue
                si, sj = symbols[i], symbols[j]
                for lag in lags:
                    def aligned(t):
                        return (t >= lag and days[t] == days[t - lag]
                                and abs_min[t] - abs_min[t - lag] == lag * step)
                    di = [t for t in valid_idx if aligned(t) and days[t] < 20240101]
                    vi = [t for t in valid_idx if aligned(t) and days[t] >= 20240101]
                    # build shifted aligned values
                    xdev = [series_map[si][t] for t in di if series_map[si][t] is not None and series_map[sj][t - lag] is not None]
                    ydev = [series_map[sj][t - lag] for t in di if series_map[si][t] is not None and series_map[sj][t - lag] is not None]
                    xval = [series_map[si][t] for t in vi if series_map[si][t] is not None and series_map[sj][t - lag] is not None]
                    yval = [series_map[sj][t - lag] for t in vi if series_map[si][t] is not None and series_map[sj][t - lag] is not None]
                    cdev = corr_lists(xdev, ydev)
                    cval = corr_lists(xval, yval)
                    rows.append({
                        "leader": sj, "follower": si, "lag_bars": lag, "lag_min": lag * step,
                        "corr_dev": cdev, "corr_val": cval,
                        "same_sign": int(cdev * cval > 0),
                        "min_abs": min(abs(cdev), abs(cval)),
                    })
        rows.sort(key=lambda r: (r["same_sign"], r["min_abs"]), reverse=True)
        return rows

    raw_rows = lag_scan(returns)
    res_rows = lag_scan(resid)
    stable_raw = [r for r in raw_rows if r["same_sign"] and r["min_abs"] > 0.01]
    stable_res = [r for r in res_rows if r["same_sign"] and r["min_abs"] > 0.01]

    report = [
        "# Discovery D5.1 — cross-asset lead-lag / factor structure (FX7)",
        "",
        f"- Timeframe: {args.timeframe}; bars aligned: {len(keys)}; valid returns: {len(all_idx)} "
        f"(dev={len(dev_idx)}, val={len(val_idx)}); lags: {lags} bars ({step}m each).",
        "- Dev: 2020-2023; Val: 2024-2026. Correlations are Pearson on log returns.",
        "- Lead-lag rows report corr(ret_follower[t], ret_leader[t-lag]); positive lag = leader leads follower.",
        "",
        "## Same-time correlation structure",
        "",
        f"- Average pairwise correlation: dev **{avg_pair_dev:.3f}**, val **{avg_pair_val:.3f}**",
        f"- Top correlation-matrix eigenvalue: dev **{eig_dev:.2f}**, val **{eig_val:.2f}** (n={n})",
        "",
        "## Raw lead-lag cells stable across dev+val (|corr|>0.01 both halves)",
        "",
        f"- Count: **{len(stable_raw)}** of {len(raw_rows)} ordered pair-lag cells",
        "",
        "| follower | leader | lag (bars) | lag min | corr dev | corr val | min |corr| |",
        "|---|---|---:|---:|---:|---:|---:|",
    ]
    for r in stable_raw[:20]:
        report.append(f"| {r['follower']} | {r['leader']} | {r['lag_bars']} | {r['lag_min']} "
                      f"| {r['corr_dev']:.4f} | {r['corr_val']:.4f} | {r['min_abs']:.4f} |")
    report.extend(["", "## Residual lead-lag after common FX7 mean factor", "",
                   f"- Count stable: **{len(stable_res)}** of {len(res_rows)} ordered pair-lag cells", "",
                   "| follower | leader | lag (bars) | lag min | corr dev | corr val | min |corr| |",
                   "|---|---|---:|---:|---:|---:|---:|"])
    for r in stable_res[:20]:
        report.append(f"| {r['follower']} | {r['leader']} | {r['lag_bars']} | {r['lag_min']} "
                      f"| {r['corr_dev']:.4f} | {r['corr_val']:.4f} | {r['min_abs']:.4f} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "raw_leadlag.csv", raw_rows)
    CM.write_csv(out_dir / "residual_leadlag.csv", res_rows)
    print(f"Wrote {out_dir / 'report.md'}; raw stable={len(stable_raw)} residual stable={len(stable_res)}; "
          f"avg corr dev/val={avg_pair_dev:.3f}/{avg_pair_val:.3f}; eig={eig_dev:.2f}/{eig_val:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
