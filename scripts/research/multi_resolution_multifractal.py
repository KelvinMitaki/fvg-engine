#!/usr/bin/env python3
"""Multi-Resolution Research MR-3B — DFA / multifractal spectrum & surrogates.

Data: FX7 complete 15m trading-time panel from `mr3_build_panel.py`.

Part 1 — Block MF-DFA vs surrogates:
  - Non-overlapping blocks of 4096 15m returns per symbol.
  - MF-DFA (q = -4, 2, 4; scales 8..512) gives H(2) and multifractal width
    ΔH = H(-4) - H(4).
  - Each block is compared with (a) Fourier phase-randomised surrogates
    (preserve power spectrum / linear autocorrelation) and (b) shuffled
    surrogates (preserve amplitude distribution, destroy ordering).
  - Tests whether observed multifractality / Hurst differs from these nulls.

Part 2 — Rolling DFA/multifractal predictive test:
  - Rolling window W=2048 bars (~24 trading days); features H(2) and ΔH
    computed every 96 bars (~1 day).
  - Targets: next-1h RV (log), next-1d RV (log), next-1d return (bps).
  - Baseline HAR features (lrv1/lrv15/lrv1h/lrv1d or ret1/ret15/ret1h/ret1d).
  - Models: const, HAR baseline, DFA-only (H2, ΔH), HAR+DFA; OLS fit on dev
    2020-2023, eval val 2024-2025 and holdout 2026; expanding yearly WF.

Usage:
  python3 scripts/research/multi_resolution_multifractal.py
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import random
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR

EPS = 1e-8


# ---------------------------------------------------------------------------
# FFT / phase randomisation
# ---------------------------------------------------------------------------

def fft(a, invert=False):
    n = len(a)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    length = 2
    sign = 1.0 if invert else -1.0
    while length <= n:
        ang = sign * 2.0 * math.pi / length
        wlen = complex(math.cos(ang), math.sin(ang))
        half = length // 2
        for i in range(0, n, length):
            w = 1.0 + 0.0j
            end = i + half
            for k in range(i, end):
                u = a[k]
                v = a[k + half] * w
                a[k] = u + v
                a[k + half] = u - v
                w *= wlen
        length <<= 1
    if invert:
        inv = 1.0 / n
        for i in range(n):
            a[i] *= inv
    return a


def phase_randomize(x, rng):
    n = len(x)
    X = fft([complex(v, 0.0) for v in x], invert=False)
    out = [0j] * n
    out[0] = complex(X[0].real, 0.0)
    if n % 2 == 0:
        out[n // 2] = complex(X[n // 2].real, 0.0)
    for k in range(1, (n + 1) // 2):
        mag = abs(X[k])
        phi = rng.uniform(0.0, 2.0 * math.pi)
        z = complex(mag * math.cos(phi), mag * math.sin(phi))
        out[k] = z
        out[n - k] = z.conjugate()
    y = fft(out, invert=True)
    return [z.real for z in y]


# ---------------------------------------------------------------------------
# DFA / MF-DFA (O(1) segment detrending via prefix sums)
# ---------------------------------------------------------------------------

def mfdfa_h(x, scales, qs):
    n = len(x)
    mean = sum(x) / n
    Y = [0.0] * n
    acc = 0.0
    for i in range(n):
        acc += x[i] - mean
        Y[i] = acc
    pY = [0.0] * (n + 1)
    pY2 = [0.0] * (n + 1)
    pTY = [0.0] * (n + 1)
    sy = 0.0
    sy2 = 0.0
    sty = 0.0
    for i in range(n):
        yv = Y[i]
        sy += yv
        sy2 += yv * yv
        sty += i * yv
        pY[i + 1] = sy
        pY2[i + 1] = sy2
        pTY[i + 1] = sty
    logF = {q: [] for q in qs}
    used = []
    for s in scales:
        ns = n // s
        if ns < 2:
            continue
        tbar = (s - 1) * 0.5
        Sxx = s * (s * s - 1) / 12.0
        vars_ = [0.0] * ns
        for seg in range(ns):
            l = seg * s
            r = l + s
            Sy = pY[r] - pY[l]
            Sy2 = pY2[r] - pY2[l]
            Sxy = (pTY[r] - pTY[l]) - l * Sy
            num = Sxy - tbar * Sy
            sse = Sy2 - Sy * Sy / s - num * num / Sxx
            if sse < 0.0:
                sse = 0.0
            vars_[seg] = sse / s + 1e-18
        used.append(s)
        for q in qs:
            if q == 0:
                val = math.exp(0.5 * sum(math.log(v) for v in vars_) / ns)
            else:
                ssum = sum(v ** (q * 0.5) for v in vars_)
                val = (ssum / ns) ** (1.0 / q)
            logF[q].append(math.log(val))
    xs = [math.log(s) for s in used]
    mx = sum(xs) / len(xs)
    den = sum((a - mx) ** 2 for a in xs)
    H = {}
    for q in qs:
        ys = logF[q]
        my = sum(ys) / len(ys)
        num = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs)))
        H[q] = num / den if den > 0 else 0.0
    return H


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


# ---------------------------------------------------------------------------
# Part 1: block MF-DFA + surrogate comparison
# ---------------------------------------------------------------------------

def block_surrogate_study(by_sym, out_dir, nsur=19, block=4096, seed=123):
    rng = random.Random(seed)
    scales = [8, 16, 32, 64, 128, 256, 512]
    qs = [-4, 4, 2]
    rows = []
    t0 = time.time()
    syms = sorted(by_sym)
    for si, sym in enumerate(syms, 1):
        ret15 = [r[4] for r in by_sym[sym]]
        days = [r[0] for r in by_sym[sym]]
        n = len(ret15)
        nb = n // block
        for bi in range(nb):
            l = bi * block
            x = ret15[l:l + block]
            day0 = days[l]
            split = "dev" if day0 < 20240101 else ("val" if day0 < 20260101 else "holdout")
            H = mfdfa_h(x, scales, qs)
            obs_h2 = H[2]
            obs_w = H[-4] - H[4]
            ph_h2 = []
            ph_w = []
            sh_h2 = []
            sh_w = []
            for _ in range(nsur):
                xp = phase_randomize(x, rng)
                Hp = mfdfa_h(xp, scales, qs)
                ph_h2.append(Hp[2])
                ph_w.append(Hp[-4] - Hp[4])
                xs = x[:]
                rng.shuffle(xs)
                Hs = mfdfa_h(xs, scales, qs)
                sh_h2.append(Hs[2])
                sh_w.append(Hs[-4] - Hs[4])
            row = {
                "symbol": sym, "block": bi, "day": day0, "split": split,
                "obs_h2": obs_h2, "obs_width": obs_w,
                "phase_h2_mean": sum(ph_h2) / nsur,
                "phase_width_mean": sum(ph_w) / nsur,
                "phase_width_max": max(ph_w),
                "shuffle_h2_mean": sum(sh_h2) / nsur,
                "shuffle_width_mean": sum(sh_w) / nsur,
                "shuffle_width_max": max(sh_w),
                "n_phase_lt_obs": sum(1 for v in ph_w if v < obs_w),
                "n_shuffle_lt_obs": sum(1 for v in sh_w if v < obs_w),
                "nsur": nsur,
            }
            rows.append(row)
        if si % 1 == 0:
            print(f"[block {sym}] blocks={nb} elapsed={time.time()-t0:.1f}s", flush=True)
    CM.write_csv(out_dir / "mfdfa_blocks.csv", rows)
    return rows


def summarize_block(rows):
    def stats(vals):
        n = len(vals)
        if n < 2:
            return 0.0, 0.0, 0.0, 0.0
        m = sum(vals) / n
        sd = (sum((v - m) ** 2 for v in vals) / (n - 1)) ** 0.5
        t = m / (sd / math.sqrt(n)) if sd > 0 else 0.0
        p = math.erfc(abs(t) / math.sqrt(2.0))
        frac = sum(1 for v in vals if v > 0) / n
        return m, sd, t, p, frac
    out = {}
    groups = [("all", rows)]
    syms = sorted({r["symbol"] for r in rows})
    for s in syms:
        groups.append((s, [r for r in rows if r["symbol"] == s]))
    for sp in ("dev", "val", "holdout"):
        groups.append((sp, [r for r in rows if r["split"] == sp]))
    for name, grp in groups:
        if not grp:
            continue
        obs_w = [r["obs_width"] for r in grp]
        ph_w = [r["phase_width_mean"] for r in grp]
        sh_w = [r["shuffle_width_mean"] for r in grp]
        obs_h2 = [r["obs_h2"] for r in grp]
        ph_h2 = [r["phase_h2_mean"] for r in grp]
        sh_h2 = [r["shuffle_h2_mean"] for r in grp]
        d_ph = [a - b for a, b in zip(obs_w, ph_w)]
        d_sh = [a - b for a, b in zip(obs_w, sh_w)]
        d_ph_h2 = [a - b for a, b in zip(obs_h2, ph_h2)]
        d_sh_h2 = [a - b for a, b in zip(obs_h2, sh_h2)]
        m, sd, t, p, frac = stats(d_ph)
        m2, sd2, t2, p2, frac2 = stats(d_sh)
        out[name] = {
            "n_blocks": len(grp),
            "obs_width_mean": sum(obs_w) / len(grp),
            "phase_width_mean": sum(ph_w) / len(grp),
            "shuffle_width_mean": sum(sh_w) / len(grp),
            "width_diff_phase": m, "width_diff_phase_t": t, "width_diff_phase_p": p,
            "width_frac_above_phase": frac,
            "width_diff_shuffle": m2, "width_diff_shuffle_t": t2, "width_diff_shuffle_p": p2,
            "width_frac_above_shuffle": frac2,
            "obs_h2_mean": sum(obs_h2) / len(grp),
            "phase_h2_mean": sum(ph_h2) / len(grp),
            "shuffle_h2_mean": sum(sh_h2) / len(grp),
            "h2_diff_phase": stats(d_ph_h2)[0],
            "h2_diff_phase_t": stats(d_ph_h2)[2],
            "h2_diff_shuffle": stats(d_sh_h2)[0],
            "h2_diff_shuffle_t": stats(d_sh_h2)[2],
        }
    return out


# ---------------------------------------------------------------------------
# Part 2: rolling DFA features + predictive OLS
# ---------------------------------------------------------------------------

def build_rolling_rows(by_sym, window=2048, stride=96):
    scales = [8, 16, 32, 64, 128, 256]
    qs = [-4, 4, 2]
    rows = []
    t0 = time.time()
    for sym in sorted(by_sym):
        raw = by_sym[sym]
        days = [r[0] for r in raw]
        mins = [r[1] for r in raw]
        ret1 = [r[2] for r in raw]
        rv1 = [r[3] for r in raw]
        ret15 = [r[4] for r in raw]
        rv15 = [r[5] for r in raw]
        n = len(raw)
        prv2 = [0.0] * (n + 1)
        pret = [0.0] * (n + 1)
        a2 = 0.0
        at = 0.0
        for i in range(n):
            v = rv15[i]
            a2 += v * v
            at += ret15[i]
            prv2[i + 1] = a2
            pret[i + 1] = at
        cnt = 0
        for t in range(window - 1, n - 96, stride):
            x = ret15[t - window + 1:t + 1]
            H = mfdfa_h(x, scales, qs)
            h2 = H[2]
            width = H[-4] - H[4]
            rv1h = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 4]))
            rv1d = math.sqrt(max(0.0, prv2[t + 1] - prv2[t + 1 - 96]))
            ret1h = pret[t + 1] - pret[t + 1 - 4]
            ret1d = pret[t + 1] - pret[t + 1 - 96]
            tgt_rv1h = math.sqrt(max(0.0, prv2[t + 5] - prv2[t + 1]))
            tgt_rv1d = math.sqrt(max(0.0, prv2[t + 97] - prv2[t + 1]))
            tgt_ret1d = pret[t + 97] - pret[t + 1]
            day = days[t]
            rows.append({
                "symbol": sym, "day": day, "minute": mins[t],
                "split": "dev" if day < 20240101 else ("val" if day < 20260101 else "holdout"),
                "h2": h2, "mwidth": width,
                "lrv1": math.log(rv1[t] + EPS),
                "lrv15": math.log(rv15[t] + EPS),
                "lrv1h": math.log(rv1h + EPS),
                "lrv1d": math.log(rv1d + EPS),
                "ret1": ret1[t], "ret15": ret15[t],
                "ret1h": ret1h, "ret1d": ret1d,
                "y_lrv1h": math.log(tgt_rv1h + EPS),
                "y_lrv1d": math.log(tgt_rv1d + EPS),
                "y_ret1d": tgt_ret1d,
            })
            cnt += 1
        print(f"[roll {sym}] rows={cnt} elapsed={time.time()-t0:.1f}s", flush=True)
    print(f"roll total rows={len(rows)}", flush=True)
    return rows


def eval_models(rows, target, model_defs, base_name):
    dev = [r for r in rows if r["split"] == "dev"]
    ydev = [r[target] for r in dev]
    const_mean = sum(ydev) / len(ydev)
    results = []
    fitted = {}
    for mname, fn in model_defs.items():
        if mname == "const":
            fitted[mname] = None
        else:
            fitted[mname] = HAR.fit_ols([fn(r) for r in dev], ydev)
    for split in ("val", "holdout"):
        ev = [r for r in rows if r["split"] == split]
        if not ev:
            continue
        yev = [r[target] for r in ev]
        mse_const = sum((y - const_mean) ** 2 for y in yev) / len(ev)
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
        for mname in model_defs:
            res = dict(res_split[mname])
            res.update({"target": target, "split": split, "model": mname})
            if mname not in ("const", base_name) and base_name in res_split:
                db = res_split[base_name]["day_mse"]
                dm = res_split[mname]["day_mse"]
                common_days = [d for d in db if d in dm]
                if len(common_days) >= 5:
                    diffs = [db[d] - dm[d] for d in common_days]
                    md = sum(diffs) / len(diffs)
                    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
                    tstat = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
                    pval = math.erfc(abs(tstat) / math.sqrt(2.0))
                    res.update({
                        "base_model": base_name,
                        "mse_improve": res_split[base_name]["mse"] - res_split[mname]["mse"],
                        "dm_t": tstat, "dm_p": pval, "dm_days": len(common_days),
                    })
            results.append(res)
    return results


def walk_forward(rows, target, model_defs, base_name, combo_name):
    out = []
    years = sorted({r["day"] // 10000 for r in rows})
    for y in years:
        if y < 2022:
            continue
        tr = [r for r in rows if (r["day"] // 10000) < y]
        ev = [r for r in rows if (r["day"] // 10000) == y]
        if len(tr) < 500 or not ev:
            continue
        ytr = [r[target] for r in tr]
        cmean = sum(ytr) / len(ytr)
        mse_const = sum((r[target] - cmean) ** 2 for r in ev) / len(ev)
        for mname in (base_name, combo_name):
            fn = model_defs[mname]
            means, sds, coef = HAR.fit_ols([fn(r) for r in tr], ytr)
            sq = [(r[target] - HAR.predict_ols(fn(r), means, sds, coef)) ** 2 for r in ev]
            mse = sum(sq) / len(sq)
            out.append({"target": target, "year": y, "model": mname, "n": len(ev),
                        "r2": 1.0 - mse / mse_const if mse_const > 0 else 0.0})
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--panel", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    ap.add_argument("--out-dir", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/multifractal")
    ap.add_argument("--block", type=int, default=4096)
    ap.add_argument("--nsur", type=int, default=19)
    ap.add_argument("--window", type=int, default=2048)
    ap.add_argument("--stride", type=int, default=96)
    ap.add_argument("--skip-blocks", action="store_true")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    by_sym = load_panel(args.panel)

    block_rows = []
    block_summary = {}
    if not args.skip_blocks:
        block_rows = block_surrogate_study(by_sym, out_dir, args.nsur, args.block)
        block_summary = summarize_block(block_rows)
        CM.write_csv(out_dir / "mfdfa_block_summary.csv",
                     [{"group": k, "metric": mk, "value": mv}
                      for k, d in block_summary.items() for mk, mv in d.items()])
        print(f"block surrogate study done in {time.time()-t0:.1f}s", flush=True)

    rows = build_rolling_rows(by_sym, args.window, args.stride)
    print(f"rolling rows done in {time.time()-t0:.1f}s", flush=True)

    all_res = []
    wf_res = []
    specs = [
        ("y_lrv1h", "rv_next1h", "HAR", "HAR_dfa", "vol"),
        ("y_lrv1d", "rv_next1d", "HAR", "HAR_dfa", "vol"),
        ("y_ret1d", "ret_next1d", "HAR_ret", "HAR_ret_dfa", "ret"),
    ]
    for tkey, label, base, combo, kind in specs:
        if kind == "vol":
            defs = {
                "const": None,
                base: lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"]),
                "DFA": lambda r: (r["h2"], r["mwidth"]),
                combo: lambda r: (r["lrv1"], r["lrv15"], r["lrv1h"], r["lrv1d"],
                                  r["h2"], r["mwidth"]),
            }
        else:
            defs = {
                "const": None,
                base: lambda r: (r["ret1"], r["ret15"], r["ret1h"], r["ret1d"]),
                "DFA": lambda r: (r["h2"], r["mwidth"]),
                combo: lambda r: (r["ret1"], r["ret15"], r["ret1h"], r["ret1d"],
                                  r["h2"], r["mwidth"]),
            }
        res = eval_models(rows, tkey, defs, base)
        for x in res:
            x["label"] = label
        all_res.extend(res)
        wf = walk_forward(rows, tkey, defs, base, combo)
        for x in wf:
            x["label"] = label
        wf_res.extend(wf)

    csv_rows = [{k: v for k, v in r.items() if k != "day_mse"} for r in all_res]
    CM.write_csv(out_dir / "dfa_results.csv", csv_rows)
    CM.write_csv(out_dir / "dfa_walkforward.csv", wf_res)

    report = [
        "# Multi-Resolution Research MR-3B — DFA / multifractal spectrum with surrogates",
        "",
        f"- Data: FX7 complete 15m trading-time panel; rolling window={args.window} bars, stride={args.stride} bars; rolling rows={len(rows)}.",
        "- Part 1: non-overlapping 4096-bar blocks; MF-DFA scales 8..512; q=-4,2,4; width=H(-4)-H(4).",
        f"- Surrogates per block: {args.nsur} Fourier phase-randomised (preserve power spectrum) and {args.nsur} shuffled (preserve amplitude distribution).",
        "- Part 2: OLS on dev 2020-2023; val 2024-2025; holdout 2026; targets next-1h RV, next-1d RV, next-1d return; day-clustered DM vs HAR baseline.",
        "",
    ]
    if block_summary:
        report.extend([
            "## Block MF-DFA vs surrogates",
            "",
            "| group | blocks | obs width | phase width | shuffle width | obs-phase | t | frac>phase | obs-shuffle | t | frac>shuffle | obs H2 | phase H2 | shuffle H2 |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for g in ["all", "dev", "val", "holdout"] + sorted({r["symbol"] for r in block_rows}):
            d = block_summary.get(g)
            if not d:
                continue
            report.append(
                f"| {g} | {d['n_blocks']} | {d['obs_width_mean']:.4f} | {d['phase_width_mean']:.4f} "
                f"| {d['shuffle_width_mean']:.4f} | {d['width_diff_phase']:.4f} "
                f"| {d['width_diff_phase_t']:.2f} | {d['width_frac_above_phase']:.2f} "
                f"| {d['width_diff_shuffle']:.4f} | {d['width_diff_shuffle_t']:.2f} "
                f"| {d['width_frac_above_shuffle']:.2f} | {d['obs_h2_mean']:.4f} "
                f"| {d['phase_h2_mean']:.4f} | {d['shuffle_h2_mean']:.4f} |"
            )
        report.extend([
            "",
            "## Rolling DFA predictive models",
            "",
            "| target | split | model | n | MAE | MSE | R2 | vs | MSE improve | DM t | p | days |",
            "|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|",
        ])
    else:
        report.extend([
            "## Rolling DFA predictive models",
            "",
            "| target | split | model | n | MAE | MSE | R2 | vs | MSE improve | DM t | p | days |",
            "|---|---|---|---:|---:|---:|---:|---|---:|---:|---:|---:|",
        ])
    for r in all_res:
        imp = r.get("mse_improve")
        dmt = r.get("dm_t")
        p = r.get("dm_p")
        report.append(
            f"| {r['label']} | {r['split']} | {r['model']} | {r['n']} | {r['mae']:.4f} "
            f"| {r['mse']:.5f} | {r['r2']:.5f} | {r.get('base_model','')} "
            f"| {'' if imp is None else f'{imp:.6f}'} "
            f"| {'' if dmt is None else f'{dmt:.2f}'} "
            f"| {'' if p is None else f'{p:.4g}'} | {r.get('dm_days','')} |"
        )
    if wf_res:
        report.extend([
            "",
            "## Expanding yearly walk-forward R2",
            "",
            "| target | year | n | baseline R2 | +DFA R2 |",
            "|---|---|---:|---:|---:|",
        ])
        wby = {(r["target"], r["year"], r["model"]): r for r in wf_res}
        for tkey, label, base, combo, kind in specs:
            years = sorted({r["year"] for r in wf_res if r["target"] == tkey})
            for y in years:
                a = wby.get((tkey, y, base)); b = wby.get((tkey, y, combo))
                if a and b:
                    report.append(f"| {label} | {y} | {a['n']} | {a['r2']:.5f} | {b['r2']:.5f} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir}/report.md; elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
