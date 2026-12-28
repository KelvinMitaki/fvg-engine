#!/usr/bin/env python3
"""Multi-Resolution Research MR-3A — causal MODWT wavelet scale-energy forecasts.

Data: complete 15m trading-time panel built by `mr3_build_panel.py` from FX7 M1.

Method:
  - Causal MODWT pyramid of the 15m return series using db4 (8 taps, L=8),
    J=10 dyadic detail levels (approx periods: D1 30-60m, D2 1-2h, D3 2-4h,
    D4 4-8h, D5 8-16h, D6 16-32h, D7 1.3-2.7d, D8 2.7-5.3d, D9 5.3-10.7d,
    D10 10.7-21.3d). Filters are applied causally on past values only (no
    lookahead); the first `(L-1)*(2^J-1)+W` bars are discarded as warmup.
  - Wavelet energy features: log mean squared detail coefficient over the
    trailing W=96 intervals (~1 day) at each scale -> lw1..lw10.
  - HAR baseline on the same continuous trading-time panel: log rv1 (mean |1m|
    inside interval), log rv15, log rv1h (sum last 4 interval variances),
    log rv1d (sum last 96 interval variances).
  - Rows sampled every `stride`=4 intervals (1h cadence) after warmup.
  - Targets: next-15m RV (log), next-1h RV (log, next 4 intervals), next-15m
    return (bps).
  - Models fit OLS on dev 2020-2023; evaluated on val 2024-2025, holdout 2026;
    expanding yearly walk-forward 2022-2026 for vol targets.
  - Incremental tests: HAR vs HAR+wave (and wave-only) with day-clustered DM.

Usage:
  python3 scripts/research/multi_resolution_wavelet.py
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR

EPS = 1e-8
DB4_H = [
    0.2303778133088964, 0.7148465705529154, 0.6308807679298587,
    -0.0279837694168599, -0.1870348117190931, 0.0308413818355607,
    0.0328830116668852, -0.0105974017849973,
]
L = len(DB4_H)
RT2 = math.sqrt(2.0)
HT = [v / RT2 for v in DB4_H]
GT = [((-1) ** n) * DB4_H[L - 1 - n] / RT2 for n in range(L)]


def causal_modwt_prefix_sq(x, J):
    """Causal MODWT (db4) pyramid; returns prefix sums of squared details.

    At each level j=1..J: filter V_{j-1} with upsampled high-pass g_j for W_j
    and low-pass h_j for V_j. All filters use past lags t - k*2^(j-1), k>=0,
    zero-padded before t=0. No future data enters W_j[t].
    """
    n = len(x)
    V = list(x)
    max_lag_total = (L - 1) * ((1 << J) - 1)
    prefixes = []
    for j in range(1, J + 1):
        step = 1 << (j - 1)
        maxlag = (L - 1) * step
        W = [0.0] * n
        Vn = [0.0] * n
        h0, h1, h2, h3, h4, h5, h6, h7 = HT
        g0, g1, g2, g3, g4, g5, g6, g7 = GT
        # boundary region (some negative lags)
        lim = min(maxlag, n)
        for t in range(lim):
            sw = 0.0
            sv = 0.0
            for k in range(L):
                idx = t - k * step
                if idx < 0:
                    break
                vv = V[idx]
                sw += GT[k] * vv
                sv += HT[k] * vv
            W[t] = sw
            Vn[t] = sv
        # interior: all taps valid (unrolled)
        for t in range(maxlag, n):
            i0 = t
            i1 = t - step
            i2 = t - 2 * step
            i3 = t - 3 * step
            i4 = t - 4 * step
            i5 = t - 5 * step
            i6 = t - 6 * step
            i7 = t - 7 * step
            v0 = V[i0]; v1 = V[i1]; v2 = V[i2]; v3 = V[i3]
            v4 = V[i4]; v5 = V[i5]; v6 = V[i6]; v7 = V[i7]
            W[t] = (g0 * v0 + g1 * v1 + g2 * v2 + g3 * v3
                    + g4 * v4 + g5 * v5 + g6 * v6 + g7 * v7)
            Vn[t] = (h0 * v0 + h1 * v1 + h2 * v2 + h3 * v3
                     + h4 * v4 + h5 * v5 + h6 * v6 + h7 * v7)
        P = [0.0] * (n + 1)
        acc = 0.0
        for t in range(n):
            acc += W[t] * W[t]
            P[t + 1] = acc
        prefixes.append(P)
        V = Vn
    return prefixes, max_lag_total


def load_panel(path):
    by_sym = defaultdict(list)
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            by_sym[row["symbol"]].append((
                int(row["day"]), int(row["minute"]),
                float(row["ret1"]), float(row["rv1"]),
                float(row["ret15"]), float(row["rv15"]),
            ))
    return by_sym


def build_rows(by_sym, J, window, stride):
    rows = []
    n_sym = len(by_sym)
    for si, sym in enumerate(sorted(by_sym), 1):
        t0 = time.time()
        raw = by_sym[sym]
        days = [r[0] for r in raw]
        mins = [r[1] for r in raw]
        ret1 = [r[2] for r in raw]
        rv1 = [r[3] for r in raw]
        ret15 = [r[4] for r in raw]
        rv15 = [r[5] for r in raw]
        n = len(raw)
        # causal Wavelet prefixes
        wpref, max_lag = causal_modwt_prefix_sq(ret15, J)
        warmup = max_lag + window + max(0, window - 1)
        warmup = min(warmup, n - 10)
        # prefix sums for HAR/features/targets
        prv2 = [0.0] * (n + 1)
        pret = [0.0] * (n + 1)
        acc2 = 0.0
        acct = 0.0
        for i in range(n):
            v = rv15[i]
            acc2 += v * v
            acct += ret15[i]
            prv2[i + 1] = acc2
            pret[i + 1] = acct
        cnt = 0
        for t in range(warmup, n - 4, stride):
            rv1h2 = prv2[t + 1] - prv2[t + 1 - 4]
            rv1d2 = prv2[t + 1] - prv2[t + 1 - window]
            rv1h = math.sqrt(max(0.0, rv1h2))
            rv1d = math.sqrt(max(0.0, rv1d2))
            ret1h = pret[t + 1] - pret[t + 1 - 4]
            ret1d = pret[t + 1] - pret[t + 1 - window]
            wfeat = []
            for j in range(J):
                P = wpref[j]
                e = (P[t + 1] - P[t + 1 - window]) / window
                wfeat.append(math.log(e + EPS))
            tgt_rv15 = rv15[t + 1]
            tgt_rv1h = math.sqrt(max(0.0, prv2[t + 5] - prv2[t + 1]))
            tgt_ret15 = ret15[t + 1]
            day = days[t]
            rows.append({
                "symbol": sym, "day": day, "minute": mins[t],
                "split": "dev" if day < 20240101 else ("val" if day < 20260101 else "holdout"),
                "lrv1": math.log(rv1[t] + EPS),
                "lrv15": math.log(rv15[t] + EPS),
                "lrv1h": math.log(rv1h + EPS),
                "lrv1d": math.log(rv1d + EPS),
                "ret1": ret1[t], "ret15": ret15[t],
                "ret1h": ret1h, "ret1d": ret1d,
                "w": wfeat,
                "y_lrv15": math.log(tgt_rv15 + EPS),
                "y_lrv1h": math.log(tgt_rv1h + EPS),
                "y_ret15": tgt_ret15,
            })
            cnt += 1
        print(f"[{sym}] rows={cnt} warmup={warmup} n={n} ({time.time()-t0:.1f}s)",
              flush=True)
    print(f"total rows={len(rows)}", flush=True)
    return rows


def eval_models(rows, target, model_defs):
    """Fit on dev, evaluate val/holdout; return list of result dicts."""
    dev = [r for r in rows if r["split"] == "dev"]
    ydev = [r[target] for r in dev]
    const_mean = sum(ydev) / len(ydev)
    results = []
    fitted = {}
    for mname, fn in model_defs.items():
        if mname == "const":
            fitted[mname] = None
        else:
            X = [[v for v in fn(r)] for r in dev]
            fitted[mname] = HAR.fit_ols(X, ydev)
    for split in ("val", "holdout"):
        ev = [r for r in rows if r["split"] == split]
        if not ev:
            continue
        yev = [r[target] for r in ev]
        sse_const = sum((y - const_mean) ** 2 for y in yev)
        mse_const = sse_const / len(ev)
        res_split = {}
        for mname, fn in model_defs.items():
            if mname == "const":
                preds = [const_mean] * len(ev)
            else:
                means, sds, coef = fitted[mname]
                preds = [HAR.predict_ols(fn(r), means, sds, coef) for r in ev]
            sq = [(yev[i] - preds[i]) ** 2 for i in range(len(ev))]
            mse = sum(sq) / len(ev)
            mae = sum(abs(yev[i] - preds[i]) for i in range(len(ev))) / len(ev)
            r2 = 1.0 - mse / mse_const if mse_const > 0 else 0.0
            day_sq = defaultdict(list)
            for i, r in enumerate(ev):
                day_sq[r["day"]].append(sq[i])
            day_mse = {d: sum(v) / len(v) for d, v in day_sq.items()}
            res_split[mname] = {"mse": mse, "mae": mae, "r2": r2, "n": len(ev),
                                "day_mse": day_mse}
        # DM vs the designated baseline (second model key after const)
        for mname in model_defs:
            res = dict(res_split[mname])
            res.update({"target": target, "split": split, "model": mname})
            if mname not in ("const",) and "baseline" in model_defs:
                pass
            results.append(res)
        # incremental test for models prefixed inc_ vs baseline model
        base_name = "HAR" if "HAR" in model_defs else "HAR_ret"
        if base_name in res_split:
            db = res_split[base_name]["day_mse"]
            for mname in model_defs:
                if mname == base_name or mname == "const":
                    continue
                dm = res_split[mname]["day_mse"]
                common_days = [d for d in db if d in dm]
                if len(common_days) < 5:
                    continue
                diffs = [db[d] - dm[d] for d in common_days]
                md = sum(diffs) / len(diffs)
                sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
                tstat = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
                pval = math.erfc(abs(tstat) / math.sqrt(2.0))
                # attach to matching result
                for res in results:
                    if (res["target"] == target and res["split"] == split
                            and res["model"] == mname):
                        res["base_model"] = base_name
                        res["dm_t"] = tstat
                        res["dm_p"] = pval
                        res["dm_days"] = len(common_days)
                        res["mse_improve"] = res_split[base_name]["mse"] - res_split[mname]["mse"]
    return results


def walk_forward(rows, targets, model_defs, baseline="HAR"):
    """Expanding yearly WF: train rows before year y, predict year y."""
    out = []
    years = sorted({r["day"] // 10000 for r in rows})
    for target in targets:
        for y in years:
            if y < 2022:
                continue
            tr = [r for r in rows if (r["day"] // 10000) < y]
            ev = [r for r in rows if (r["day"] // 10000) == y]
            if len(tr) < 1000 or not ev:
                continue
            ytr = [r[target] for r in tr]
            cmean = sum(ytr) / len(ytr)
            mse_const = sum((r[target] - cmean) ** 2 for r in ev) / len(ev)
            for mname in (baseline, "HAR_wave") if target != "y_ret15" else (baseline, "HAR_ret_wave"):
                fn = model_defs[mname]
                Xtr = [fn(r) for r in tr]
                means, sds, coef = HAR.fit_ols(Xtr, ytr)
                sq = [(r[target] - HAR.predict_ols(fn(r), means, sds, coef)) ** 2
                      for r in ev]
                mse = sum(sq) / len(sq)
                out.append({"target": target, "year": y, "model": mname,
                            "n": len(ev), "r2": 1.0 - mse / mse_const if mse_const > 0 else 0.0,
                            "mse": mse, "mse_const": mse_const})
    return out


def eval_per_symbol(rows, target, base_name, combo_name, defs):
    out = []
    for sym in sorted({r["symbol"] for r in rows}):
        rs = [r for r in rows if r["symbol"] == sym]
        dev = [r for r in rs if r["split"] == "dev"]
        if len(dev) < 100:
            continue
        ydev = [r[target] for r in dev]
        const_mean = sum(ydev) / len(ydev)
        fitted = {}
        for mname in (base_name, combo_name):
            fn = defs[mname]
            fitted[mname] = HAR.fit_ols([fn(r) for r in dev], ydev)
        for split in ("val", "holdout"):
            ev = [r for r in rs if r["split"] == split]
            if len(ev) < 100:
                continue
            yev = [r[target] for r in ev]
            mse_const = sum((y - const_mean) ** 2 for y in yev) / len(ev)
            res_split = {}
            for mname in (base_name, combo_name):
                fn = defs[mname]
                means, sds, coef = fitted[mname]
                sq = [(r[target] - HAR.predict_ols(fn(r), means, sds, coef)) ** 2
                      for r in ev]
                mse = sum(sq) / len(sq)
                r2 = 1.0 - mse / mse_const if mse_const > 0 else 0.0
                day_sq = defaultdict(list)
                for i, r in enumerate(ev):
                    day_sq[r["day"]].append(sq[i])
                res_split[mname] = {
                    "mse": mse, "r2": r2,
                    "day_mse": {d: sum(v) / len(v) for d, v in day_sq.items()},
                }
            db = res_split[base_name]["day_mse"]
            dm = res_split[combo_name]["day_mse"]
            common_days = [d for d in db if d in dm]
            tstat = 0.0
            pval = 1.0
            if len(common_days) >= 5:
                diffs = [db[d] - dm[d] for d in common_days]
                md = sum(diffs) / len(diffs)
                sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
                tstat = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
                pval = math.erfc(abs(tstat) / math.sqrt(2.0))
            out.append({
                "symbol": sym, "target": target, "split": split,
                "base_model": base_name, "combo_model": combo_name,
                "n": len(ev),
                "base_r2": res_split[base_name]["r2"],
                "combo_r2": res_split[combo_name]["r2"],
                "delta_r2": res_split[combo_name]["r2"] - res_split[base_name]["r2"],
                "mse_improve": res_split[base_name]["mse"] - res_split[combo_name]["mse"],
                "dm_t": tstat, "dm_p": pval, "dm_days": len(common_days),
            })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/wavelet")
    ap.add_argument("--J", type=int, default=10)
    ap.add_argument("--window", type=int, default=96)
    ap.add_argument("--stride", type=int, default=4)
    ap.add_argument("--no-wf", action="store_true")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    by_sym = load_panel(args.panel)
    rows = build_rows(by_sym, args.J, args.window, args.stride)
    print(f"panel rows ready in {time.time()-t0:.1f}s", flush=True)
    split_counts = defaultdict(int)
    for r in rows:
        split_counts[r["split"]] += 1
    print("splits", dict(split_counts), flush=True)

    vol_defs = {
        "const": None,
        "HAR": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"]),
        "wave": lambda r: tuple(r["w"]),
        "HAR_wave": lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"]) + tuple(r["w"]),
    }
    ret_defs = {
        "const": None,
        "HAR_ret": lambda r: (r["ret1"], r["ret15"], r["ret1h"], r["ret1d"]),
        "wave": lambda r: tuple(r["w"]),
        "HAR_ret_wave": lambda r: (r["ret1"], r["ret15"], r["ret1h"], r["ret1d"]) + tuple(r["w"]),
    }
    all_res = []
    target_defs = [
        ("y_lrv15", "rv_next15", vol_defs),
        ("y_lrv1h", "rv_next1h", vol_defs),
        ("y_ret15", "ret_next15", ret_defs),
    ]
    per_symbol_res = []
    for tkey, label, defs in target_defs:
        t1 = time.time()
        res = eval_models(rows, tkey, defs)
        for x in res:
            x["label"] = label
        all_res.extend(res)
        base = "HAR" if tkey != "y_ret15" else "HAR_ret"
        combo = "HAR_wave" if tkey != "y_ret15" else "HAR_ret_wave"
        ps = eval_per_symbol(rows, tkey, base, combo, defs)
        for x in ps:
            x["label"] = label
        per_symbol_res.extend(ps)
        print(f"target {label} done in {time.time()-t1:.1f}s", flush=True)

    wf_res = []
    if not args.no_wf:
        t1 = time.time()
        # WF vol targets with vol_defs and return target with ret_defs
        for tkey, label, defs in target_defs:
            if tkey == "y_ret15":
                wf_res.extend(walk_forward(rows, [tkey], ret_defs, baseline="HAR_ret"))
                for x in wf_res:
                    if "label" not in x:
                        x["label"] = label
            else:
                wf_res.extend(walk_forward(rows, [tkey], vol_defs, baseline="HAR"))
                for x in wf_res:
                    if "label" not in x:
                        x["label"] = label
        print(f"walk-forward done in {time.time()-t1:.1f}s", flush=True)

    # Write summary CSV (drop day_mse)
    csv_rows = [{k: v for k, v in r.items() if k != "day_mse"} for r in all_res]
    CM.write_csv(out_dir / "wavelet_results.csv", csv_rows)
    CM.write_csv(out_dir / "wavelet_walkforward.csv", wf_res)
    CM.write_csv(out_dir / "wavelet_by_symbol.csv", per_symbol_res)

    report = [
        "# Multi-Resolution Research MR-3A — causal MODWT wavelet scale-energy forecasts",
        "",
        f"- Data: FX7 complete 15m trading-time panel from M1 (2020-2026); rows sampled every {args.stride} intervals after {args.J}-level db4 causal MODWT warmup; "
        f"panel rows={len(rows)} splits={dict(split_counts)}.",
        f"- Wavelet features: log trailing-{args.window}-bar (1 day) mean squared detail energy at {args.J} dyadic scales.",
        f"- HAR baseline: log rv1, log rv15, log rv1h (last 4 intervals), log rv1d (last {args.window} intervals).",
        "- Targets: next-15m RV (log), next-1h RV (log, next 4 intervals), next-15m return (bps).",
        "- Fit OLS on dev 2020-2023; val 2024-2025; holdout 2026. OOS R2 vs dev-mean constant.",
        "- DM t: paired day-level squared-error difference model minus HAR baseline (positive = model better; p normal approx).",
        "",
        "| target | split | model | n | MAE | MSE | R2 | vs | MSE improve | DM t | p | DM days |",
        "|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|",
    ]
    for r in all_res:
        imp = r.get("mse_improve")
        dmt = r.get("dm_t")
        p = r.get("dm_p")
        report.append(
            f"| {r['label']} | {r['split']} | {r['model']} | {r['n']} | {r['mae']:.4f} "
            f"| {r['mse']:.5f} | {r['r2']:.5f} | {r.get('base_model','')} "
            f"| {'' if imp is None else f'{imp:.6f}'} "
            f"| {'' if dmt is None else f'{dmt:.2f}'} "
            f"| {'' if p is None else f'{p:.4g}'} "
            f"| {r.get('dm_days','')} |"
        )
    # family key summary
    by = {(r["target"], r["split"], r["model"]): r for r in all_res}
    report.extend([
        "",
        "## Key incremental tests (HAR vs HAR+wave)",
        "",
        "| target | split | HAR R2 | HAR+wave R2 | wave-only R2 | ΔMSE | DM t | p |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for tkey, label, defs in target_defs:
        base = "HAR" if tkey != "y_ret15" else "HAR_ret"
        combo = "HAR_wave" if tkey != "y_ret15" else "HAR_ret_wave"
        for split in ("val", "holdout"):
            b = by.get((tkey, split, base)); c = by.get((tkey, split, combo)); w = by.get((tkey, split, "wave"))
            if b and c:
                report.append(
                    f"| {label} | {split} | {b['r2']:.5f} | {c['r2']:.5f} "
                    f"| {w['r2'] if w else float('nan'):.5f} "
                    f"| {c.get('mse_improve', float('nan')):.6f} "
                    f"| {c.get('dm_t', float('nan')):.2f} | {c.get('dm_p', float('nan')):.4g} |"
                )
    report.extend([
        "",
        "## Per-symbol incremental gain (HAR+wave vs HAR)",
        "",
        "| target | split | symbols ΔR2>0 | ΔR2 min | ΔR2 median | ΔR2 max | DM t >0 |",
        "|---|---|---:|---:|---:|---:|---:|",
    ])
    for tkey, label, defs in target_defs:
        for split in ("val", "holdout"):
            xs = [x for x in per_symbol_res
                  if x["target"] == tkey and x["split"] == split]
            if not xs:
                continue
            dr = sorted(x["delta_r2"] for x in xs)
            pos = sum(1 for v in dr if v > 0)
            tpos = sum(1 for x in xs if x["dm_t"] > 0)
            report.append(
                f"| {label} | {split} | {pos}/{len(xs)} | {dr[0]:.5f} "
                f"| {dr[len(dr)//2]:.5f} | {dr[-1]:.5f} | {tpos}/{len(xs)} |"
            )
    if wf_res:
        report.extend([
            "",
            "## Expanding yearly walk-forward R2 (train all prior years, predict year)",
            "",
            "| target | year | n | baseline R2 | +wave R2 |",
            "|---|---|---:|---:|---:|",
        ])
        wby = {(r["target"], r["year"], r["model"]): r for r in wf_res}
        for tkey, label, defs in target_defs:
            base = "HAR" if tkey != "y_ret15" else "HAR_ret"
            combo = "HAR_wave" if tkey != "y_ret15" else "HAR_ret_wave"
            years = sorted({r["year"] for r in wf_res if r["target"] == tkey})
            for y in years:
                a = wby.get((tkey, y, base)); b = wby.get((tkey, y, combo))
                if a and b:
                    report.append(f"| {label} | {y} | {a['n']} | {a['r2']:.5f} | {b['r2']:.5f} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'report.md'}, wavelet_results.csv, wavelet_walkforward.csv; elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
