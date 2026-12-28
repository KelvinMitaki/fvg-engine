#!/usr/bin/env python3
"""Multi-Resolution Research MR-1 — multi-scale HAR volatility/return forecasts.

Builds 15-minute intervals from FX7 M1 bars (2020-2026) with features at
1m / 15m / 1h / 1d scales:
  rv1m   = mean |1m return| inside interval (bps)
  rv15m  = realized vol sqrt(sum 1m r^2) inside interval (bps)
  rv1h   = realized vol over last 4 intervals (bps)
  rv1d   = previous NY day's realized vol (same definition, bps)
  ret1m/ret15m/ret1h/ret1d = returns at those scales (bps)

Targets: next-15m RV, next-1h RV (log), next-15m return (bps).
Models: constant; single-scale (1m,15m,1h,1d); combined vol; combined vol+ret.
Fits OLS on dev 2020-2023, evaluates val 2024-2025 + holdout 2026; also
expanding-year walk-forward; reports OOS R2/MAE, incremental MSE vs best
single-scale and day-clustered significance.

Usage:
  python3 scripts/research/multi_resolution_har.py
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

EPS = 1e-8


def solve_linear(A, b):
    """Gaussian elimination for small dense systems."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[piv][col]) < 1e-14:
            continue
        if piv != col:
            M[col], M[piv] = M[piv], M[col]
        pv = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= pv
        for r in range(n):
            if r == col:
                continue
            f = M[r][col]
            if f == 0:
                continue
            for j in range(col, n + 1):
                M[r][j] -= f * M[col][j]
    return [M[i][n] for i in range(n)]


def fit_ols(X, y):
    """Return (means, sds, coefs) with intercept on standardized features."""
    n = len(X)
    if n == 0 or not X[0]:
        return [], [], []
    p = len(X[0])
    means = [sum(row[j] for row in X) / n for j in range(p)]
    sds = []
    for j in range(p):
        v = sum((row[j] - means[j]) ** 2 for row in X) / n
        sds.append(math.sqrt(v) if v > 0 else 1.0)
    Z = [[(row[j] - means[j]) / sds[j] for j in range(p)] + [1.0] for row in X]
    dim = p + 1
    A = [[0.0] * dim for _ in range(dim)]
    b = [0.0] * dim
    for i in range(n):
        zi = Z[i]
        yi = y[i]
        for r in range(dim):
            zr = zi[r]
            b[r] += zr * yi
            for c in range(r, dim):
                A[r][c] += zr * zi[c]
    for r in range(dim):
        for c in range(r):
            A[r][c] = A[c][r]
    coef = solve_linear(A, b)
    return means, sds, coef


def predict_ols(row, means, sds, coef):
    s = coef[-1]
    for j in range(len(row)):
        s += coef[j] * (row[j] - means[j]) / sds[j]
    return s


def eval_model(rows, idxs, means_sds_coef, y_index, is_log_target=False):
    """Returns dict mse/mae by day and overall."""
    mse = 0.0
    mae = 0.0
    n = 0
    sq_by_day = defaultdict(list)
    for r in rows:
        if r["split"] not in idxs:
            continue
        y = math.log(r["target_rv15"] + EPS) if is_log_target else r[y_index]
        # callers handle target-specific logic separately
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "multi_resolution_mr1")
    ap.add_argument("--min-rows", type=int, default=1000)
    ap.add_argument("--save-features", type=Path, default=None)
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    rows = []
    for sym in symbols:
        path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
        if not path.exists():
            continue
        bars = CM.load_intraday_bars(path)
        by_day = defaultdict(list)
        for day, minute, o, h, l, c, vol in bars:
            by_day[day].append((minute, o, h, l, c))
        prev_day_rv = None
        prev_day_ret = None
        sym_rows = 0
        for day in sorted(by_day):
            raw = sorted(by_day[day])
            # build 15m buckets with all 15 one-minute bars present
            buckets = defaultdict(list)
            for b in raw:
                buckets[b[0] // 15].append(b)
            intervals = []
            prev_close = None
            last_min = None
            for bi in sorted(buckets):
                bs = buckets[bi]
                if len(bs) != 15:
                    prev_close = bs[-1][4] if bs else prev_close
                    last_min = bs[-1][0] if bs else last_min
                    continue
                # check consecutive minutes and start minute = bi*15
                if bs[0][0] != bi * 15 or any(bs[j][0] - bs[j - 1][0] != 1 for j in range(1, 15)):
                    prev_close = bs[-1][4]
                    last_min = bs[-1][0]
                    continue
                if prev_close is None:
                    prev_close = bs[-1][4]
                    last_min = bs[-1][0]
                    continue
                r1 = []
                prev = prev_close
                for b in bs:
                    c = b[4]
                    if prev > 0 and c > 0:
                        r1.append(math.log(c / prev))
                    else:
                        r1.append(0.0)
                    prev = c
                if len(r1) < 15:
                    prev_close = prev
                    last_min = bs[-1][0]
                    continue
                rv15 = math.sqrt(sum(x * x for x in r1)) * 1e4
                ret15 = sum(r1) * 1e4
                mean_abs1 = sum(abs(x) for x in r1) / len(r1) * 1e4
                intervals.append({
                    "minute": bi * 15, "ret15": ret15, "rv15": rv15,
                    "rv1m": mean_abs1, "last_ret1m": r1[-1] * 1e4,
                    "close": bs[-1][4],
                })
                prev_close = bs[-1][4]
                last_min = bs[-1][0]
            if len(intervals) < 30:
                # update day stats if possible
                if intervals:
                    prev_day_rv = math.sqrt(sum(x["rv15"] ** 2 for x in intervals)) if len(intervals) >= 80 else None
                    prev_day_ret = math.log(intervals[-1]["close"] / intervals[0]["close"]) * 1e4 if intervals[0]["close"] > 0 else None
                continue
            # day RV/return
            day_rv = math.sqrt(sum(x["rv15"] ** 2 for x in intervals)) if len(intervals) >= 80 else None
            day_ret = math.log(intervals[-1]["close"] / intervals[0]["close"]) * 1e4 if intervals[0]["close"] > 0 else None
            for k, it in enumerate(intervals):
                # 1h features from last 4 intervals (same day consecutive)
                if k >= 3 and all(intervals[j]["minute"] - intervals[j - 1]["minute"] == 15 for j in range(k - 2, k + 1)):
                    rv1h = math.sqrt(sum(intervals[j]["rv15"] ** 2 for j in range(k - 3, k + 1)))
                    ret1h = sum(intervals[j]["ret15"] for j in range(k - 3, k + 1))
                else:
                    rv1h = None; ret1h = None
                if k + 1 >= len(intervals):
                    continue
                nxt = intervals[k + 1]
                tgt_rv15 = nxt["rv15"]
                tgt_ret15 = nxt["ret15"]
                if k + 4 < len(intervals) and all(intervals[j]["minute"] - intervals[j - 1]["minute"] == 15 for j in range(k + 2, k + 5)):
                    tgt_rv1h = math.sqrt(sum(intervals[j]["rv15"] ** 2 for j in range(k + 1, k + 5)))
                else:
                    tgt_rv1h = None
                if rv1h is None or prev_day_rv is None or prev_day_ret is None:
                    continue
                rows.append({
                    "symbol": sym, "day": day, "minute": it["minute"],
                    "split": "dev" if day < 20240101 else ("val" if day < 20260101 else "holdout"),
                    "rv1": it["rv1m"], "rv15": it["rv15"], "rv1h": rv1h, "rv1d": prev_day_rv,
                    "ret1": it["last_ret1m"], "ret15": it["ret15"], "ret1h": ret1h, "ret1d": prev_day_ret,
                    "target_rv15": tgt_rv15, "target_rv1h": tgt_rv1h, "target_ret15": tgt_ret15,
                })
                sym_rows += 1
            prev_day_rv = day_rv
            prev_day_ret = day_ret
        print(f"[{sym}] rows={sym_rows}", flush=True)
        del bars, by_day

    print(f"total rows={len(rows)}", flush=True)
    if len(rows) < args.min_rows:
        print("too few rows", file=sys.stderr)
        return 2
    if args.save_features:
        args.save_features.parent.mkdir(parents=True, exist_ok=True)
        fields = list(rows[0].keys())
        with gzip.open(args.save_features, "wt", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
        print(f"saved features -> {args.save_features}", flush=True)

    def run_target(target_key, model_features, log_target, label):
        use_rows = [r for r in rows if r.get(target_key) is not None]
        dev = [r for r in use_rows if r["split"] == "dev"]
        if len(dev) < 100:
            return []
        # prepare target transformation
        def yval(r):
            y = r[target_key]
            return math.log(y + EPS) if log_target else y
        ydev = [yval(r) for r in dev]
        results = []
        fitted = {}
        Xdev_by_model = {}
        for mname, feats in model_features.items():
            X = [[fn(r) for fn in feats] for r in dev]
            Xdev_by_model[mname] = X
            if mname == "const":
                fitted[mname] = None
            else:
                fitted[mname] = fit_ols(X, ydev)
        const_mean = sum(ydev) / len(ydev)
        single_names = [m for m in model_features if m not in ("const", "combined_vol", "combined_vol_ret", "combined_ret")]
        split_res = {}
        # eval sets
        for split in ("val", "holdout", "all"):
            if split == "all":
                ev = [r for r in use_rows if r["split"] in ("val", "holdout")]
            else:
                ev = [r for r in use_rows if r["split"] == split]
            if not ev:
                continue
            # constant baseline
            sse_const = sum((yval(r) - const_mean) ** 2 for r in ev)
            mse_const = sse_const / len(ev)
            res_for_split = {}
            for mname, feats in model_features.items():
                if mname == "const":
                    preds = [const_mean] * len(ev)
                else:
                    means, sds, coef = fitted[mname]
                    preds = [predict_ols([fn(r) for fn in feats], means, sds, coef) for r in ev]
                sq = [(yval(ev[i]) - preds[i]) ** 2 for i in range(len(ev))]
                mse = sum(sq) / len(sq)
                mae = sum(abs(yval(ev[i]) - preds[i]) for i in range(len(ev))) / len(ev)
                r2 = 1.0 - mse / mse_const if mse_const > 0 else 0.0
                day_sq = defaultdict(list)
                for i, r in enumerate(ev):
                    day_sq[r["day"]].append(sq[i])
                day_mse = [sum(v) / len(v) for v in day_sq.values()]
                res_for_split[mname] = {"mse": mse, "mae": mae, "r2": r2, "n": len(ev),
                                         "day_mse": day_mse, "mse_const": mse_const,
                                         "ev": ev}
            split_res[split] = res_for_split
        # Best single-scale chosen on validation only, applied to holdout/all.
        best_single = None
        if "val" in split_res and single_names:
            best_single = min(single_names, key=lambda m: split_res["val"][m]["mse"])
        for split, res_for_split in split_res.items():
            for mname in model_features:
                res = dict(res_for_split[mname])
                res.pop("ev", None)
                res.update({"target": label, "split": split, "model": mname,
                            "best_single": best_single})
                if (mname in ("combined_vol", "combined_vol_ret", "combined_ret")
                        and best_single in res_for_split):
                    dm = res["day_mse"]; db = res_for_split[best_single]["day_mse"]
                    n_days = min(len(dm), len(db))
                    if n_days > 5:
                        # positive = combined improves (lower MSE) vs best single
                        diff = [db[i] - dm[i] for i in range(n_days)]
                        md = sum(diff) / n_days
                        sd = statistics.stdev(diff) if n_days > 1 else 0.0
                        res["mse_improve_vs_best"] = res_for_split[best_single]["mse"] - res["mse"]
                        res["dm_t"] = md / (sd / math.sqrt(n_days)) if sd > 0 else 0.0
                        res["dm_days"] = n_days
                results.append(res)
        # Expanding walk-forward by year: train on all prior years, predict year y.
        if target_key in ("target_rv15", "target_rv1h"):
            for y in range(2022, 2027):
                tr = [r for r in use_rows if (r["day"] // 10000) < y]
                ev = [r for r in use_rows if (r["day"] // 10000) == y]
                if len(tr) < 1000 or not ev:
                    continue
                ytr = [yval(r) for r in tr]
                cmean = sum(ytr) / len(ytr)
                mse_const = sum((yval(r) - cmean) ** 2 for r in ev) / len(ev)
                for mname in ("1h", "combined_vol"):
                    feats = model_features[mname]
                    Xtr = [[fn(r) for fn in feats] for r in tr]
                    means, sds, coef = fit_ols(Xtr, ytr)
                    sq = [(yval(r) - predict_ols([fn(r) for fn in feats], means, sds, coef)) ** 2
                          for r in ev]
                    mse = sum(sq) / len(sq)
                    results.append({"target": label, "split": f"wf_{y}", "model": mname,
                                    "n": len(ev), "mae": 0.0, "mse": mse,
                                    "r2": 1.0 - mse / mse_const if mse_const > 0 else 0.0,
                                    "best_single": "1h", "mse_const": mse_const})
        return results

    # Feature definitions: volatility features log-transformed
    def lv(r, key):
        return math.log(r[key] + EPS)

    vol_models = {
        "const": [],
        "1m": [lambda r: lv(r, "rv1")],
        "15m": [lambda r: lv(r, "rv15")],
        "1h": [lambda r: lv(r, "rv1h")],
        "1d": [lambda r: lv(r, "rv1d")],
        "combined_vol": [lambda r: lv(r, "rv1"), lambda r: lv(r, "rv15"),
                         lambda r: lv(r, "rv1h"), lambda r: lv(r, "rv1d")],
        "combined_vol_ret": [lambda r: lv(r, "rv1"), lambda r: lv(r, "rv15"),
                             lambda r: lv(r, "rv1h"), lambda r: lv(r, "rv1d"),
                             lambda r: r["ret1"], lambda r: r["ret15"],
                             lambda r: r["ret1h"], lambda r: r["ret1d"]],
    }
    ret_models = {
        "const": [],
        "1m": [lambda r: r["ret1"]],
        "15m": [lambda r: r["ret15"]],
        "1h": [lambda r: r["ret1h"]],
        "1d": [lambda r: r["ret1d"]],
        "combined_ret": [lambda r: r["ret1"], lambda r: r["ret15"],
                         lambda r: r["ret1h"], lambda r: r["ret1d"]],
    }
    all_res = []
    all_res += run_target("target_rv15", vol_models, True, "rv_next15")
    all_res += run_target("target_rv1h", vol_models, True, "rv_next1h")
    all_res += run_target("target_ret15", ret_models, False, "ret_next15")

    report = [
        "# Multi-Resolution Research MR-1 — HAR-style multi-scale forecast test",
        "",
        "- Data: FX7 M1 2020-2026 aggregated to 15m intervals (need 15 complete 1m bars per bucket).",
        "- Features: log volatility at 1m (mean |1m ret|), 15m (RV), 1h (4-interval RV), 1d (prev NY day RV); returns at 1m/15m/1h/1d.",
        "- Targets: next-15m RV (log), next-1h RV (log), next-15m return (bps).",
        "- Fit OLS on dev 2020-2023; val 2024-2025; holdout 2026. OOS R2 vs dev-mean constant.",
        "- `dm_t` = t-stat of day-level squared-error difference combined vs best single scale.",
        "",
        "| target | split | model | n | MAE | MSE | R2 vs const | best single | MSE improve vs best | DM t |",
        "|---|---|---|---:|---:|---:|---:|---|---:|---:|",
    ]
    for res in all_res:
        if res["split"] == "const":
            continue
        imp = res.get("mse_improve_vs_best")
        dmt = res.get("dm_t")
        report.append(
            f"| {res['target']} | {res['split']} | {res['model']} | {res['n']} | {res['mae']:.4f} "
            f"| {res['mse']:.4f} | {res['r2']:.4f} | {res.get('best_single', '')} "
            f"| {'' if imp is None else f'{imp:.5f}'} | {'' if dmt is None else f'{dmt:.2f}'} |"
        )
    # summary table for combined on val/holdout
    report.extend(["", "## Key comparison: combined vs best single-scale (best single chosen on val)", "",
                   "| target | split | best single | best single R2 | combined_vol R2 | combined_vol+ret R2 | ΔMSE vs best (vol) | DM t (positive = better) |",
                   "|---|---|---|---:|---:|---:|---:|---:|"])
    by = {(r["target"], r["split"], r["model"]): r for r in all_res}
    targets = ["rv_next15", "rv_next1h", "ret_next15"]
    for t in targets:
        for split in ("val", "holdout"):
            base = by.get((t, split, "combined_vol")) or by.get((t, split, "combined_ret"))
            if not base:
                continue
            bs = base.get("best_single")
            cvol = by.get((t, split, "combined_vol"))
            cret = by.get((t, split, "combined_vol_ret"))
            bsingle = by.get((t, split, bs)) if bs else None
            report.append(
                f"| {t} | {split} | {bs} | {bsingle['r2'] if bsingle else 0:.4f} "
                f"| {cvol['r2'] if cvol else float('nan'):.4f} "
                f"| {cret['r2'] if cret else float('nan'):.4f} "
                f"| {cvol.get('mse_improve_vs_best', float('nan')) if cvol else float('nan'):.5f} "
                f"| {cvol.get('dm_t', float('nan')) if cvol else float('nan'):.2f} |"
            )
    # Walk-forward table
    report.extend(["", "## Expanding yearly walk-forward (train prior years, predict y)", "",
                   "| target | year | n | 1h R2 | combined_vol R2 |", "|---|---|---:|---:|---:|"])
    for t in ("rv_next15", "rv_next1h"):
        for y in range(2022, 2027):
            sp = f"wf_{y}"
            a = by.get((t, sp, "1h")); b = by.get((t, sp, "combined_vol"))
            if a and b:
                report.append(f"| {t} | {y} | {a['n']} | {a['r2']:.4f} | {b['r2']:.4f} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "summary.csv", all_res)
    print(f"Wrote {out_dir / 'report.md'}, summary.csv")
    for t in targets:
        for split in ("val", "holdout"):
            c = by.get((t, split, "combined_vol")) or by.get((t, split, "combined_ret"))
            if not c: continue
            bs = c.get("best_single")
            b = by.get((t, split, bs)) if bs else None
            print(f"{t} {split}: best={bs} R2={b['r2'] if b else 0:.4f} "
                  f"combined R2={c['r2']:.4f} DMt={c.get('dm_t', float('nan')):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
