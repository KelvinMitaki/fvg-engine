#!/usr/bin/env python3
"""Multi-Resolution Research MR-2 — information-theoretic cross-scale dependence.

Uses the MR-1 feature panel (data/research/multi_resolution_mr1/features.csv.gz):
  - Seasonally adjusts log volatility features/targets and returns by symbol x
    hour using dev (2020-2023) means.
  - Quantizes each variable into 3 bins using per-symbol dev tertiles.
  - On val+holdout (2024-2026):
      * MI(single vol scale; next-15m RV state) and MI(all 4 vol scales; target)
      * MI(single return scale; next-15m return state) and joint return MI
      * CMI(feature; target | rv1h state) for 1m/15m/1d/joint3
      * Transfer entropy: CMI(source_t; rv1h_{t+1} | rv1h_t) for 1m/15m/1d/ret15
  - Null distributions from circular row-shift permutations per symbol
    (preserves source autocorrelation/within-day order, breaks alignment with
    target/condition), with resolution 1/(perms+1).
  - Reports pooled, val/holdout actuals and per-symbol stability.

Usage:
  python3 scripts/research/multi_resolution_info.py --perms 999
"""
from __future__ import annotations

import argparse
import csv
import gzip
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

EPS = 1e-9
VOL_VARS = ["rv1", "rv15", "rv1h", "rv1d", "target_rv15"]
RET_VARS = ["ret1", "ret15", "ret1h", "ret1d", "target_ret15"]
STAT_ORDER = [
    "MI_vol_1m", "MI_vol_15m", "MI_vol_1h", "MI_vol_1d", "MI_vol_joint4",
    "CMI_vol_1m_given_1h", "CMI_vol_15m_given_1h",
    "CMI_vol_1d_given_1h", "CMI_vol_joint3_given_1h",
    "MI_ret_1m", "MI_ret_15m", "MI_ret_1h", "MI_ret_1d", "MI_ret_joint4",
    "TE_rv1_to_rv1h_next|rv1h", "TE_rv15_to_rv1h_next|rv1h",
    "TE_rv1d_to_rv1h_next|rv1h", "TE_ret15_to_rv1h_next|rv1h",
]


def log_vol(x: float) -> float:
    return math.log(max(0.0, x) + EPS)


def entropy_from_counts(counts):
    n = sum(counts)
    if n <= 0:
        return 0.0
    h = 0.0
    for c in counts:
        if c:
            p = c / n
            h -= p * math.log(p)
    return h


def mi_from_counts(counts, ky: int) -> float:
    """counts flat indexed x*ky + y."""
    n = sum(counts)
    if n <= 0:
        return 0.0
    kx = len(counts) // ky
    px = [0] * kx
    py = [0] * ky
    for x in range(kx):
        base = x * ky
        for y in range(ky):
            c = counts[base + y]
            if c:
                px[x] += c
                py[y] += c
    h = entropy_from_counts(px) + entropy_from_counts(py) - entropy_from_counts(counts)
    return max(0.0, h)


def cmi_from_counts(counts, kx: int, ky: int, kz: int) -> float:
    """counts indexed ((x*ky+y)*kz+z)."""
    n = sum(counts)
    if n <= 0:
        return 0.0
    cxz = [0] * (kx * kz)
    cyz = [0] * (ky * kz)
    cz = [0] * kz
    for x in range(kx):
        for y in range(ky):
            base = (x * ky + y) * kz
            for z in range(kz):
                c = counts[base + z]
                if c:
                    cxz[x * kz + z] += c
                    cyz[y * kz + z] += c
                    cz[z] += c
    h = (entropy_from_counts(cxz) + entropy_from_counts(cyz)
         - entropy_from_counts(counts) - entropy_from_counts(cz))
    return max(0.0, h)


def tertile_cuts(values):
    s = sorted(values)
    if len(s) < 10:
        return (0.0, 0.0)
    return (s[int(len(s) / 3)], s[int(2 * len(s) / 3)])


def state_of(v: float, cuts) -> int:
    if v <= cuts[0]:
        return 0
    if v <= cuts[1]:
        return 1
    return 2


# ---------------------------------------------------------------------------
# Table encoders / stat derivation
# ---------------------------------------------------------------------------

def fill_tables(vc, rc, tv, tr, ts, td, tc):
    vt = [0] * 243
    rt = [0] * 243
    tt = [0] * 729
    for a, t in zip(vc, tv):
        vt[a * 3 + t] += 1
    for a, t in zip(rc, tr):
        rt[a * 3 + t] += 1
    for a, d, c in zip(ts, td, tc):
        tt[(a * 3 + d) * 3 + c] += 1
    return vt, rt, tt


def vol_table_stats(tab) -> dict:
    """tab index = vol_code*3 + target; vol_code=((rv1*3+rv15)*3+rv1h)*3+rv1d."""
    m1 = [0] * 9
    m15 = [0] * 9
    m1h = [0] * 9
    m1d = [0] * 9
    c1 = [0] * 27
    c15 = [0] * 27
    c1d = [0] * 27
    cj = [0] * 243
    for idx, cnt in enumerate(tab):
        if not cnt:
            continue
        t = idx % 3
        code = idx // 3
        s1d = code % 3
        q = code // 3
        s1h = q % 3
        q //= 3
        s15 = q % 3
        s1 = q // 3
        m1[s1 * 3 + t] += cnt
        m15[s15 * 3 + t] += cnt
        m1h[s1h * 3 + t] += cnt
        m1d[s1d * 3 + t] += cnt
        c1[(s1 * 3 + t) * 3 + s1h] += cnt
        c15[(s15 * 3 + t) * 3 + s1h] += cnt
        c1d[(s1d * 3 + t) * 3 + s1h] += cnt
        j = (s1 * 3 + s15) * 3 + s1d
        cj[(j * 3 + t) * 3 + s1h] += cnt
    return {
        "MI_vol_1m": mi_from_counts(m1, 3),
        "MI_vol_15m": mi_from_counts(m15, 3),
        "MI_vol_1h": mi_from_counts(m1h, 3),
        "MI_vol_1d": mi_from_counts(m1d, 3),
        "MI_vol_joint4": mi_from_counts(tab, 3),
        "CMI_vol_1m_given_1h": cmi_from_counts(c1, 3, 3, 3),
        "CMI_vol_15m_given_1h": cmi_from_counts(c15, 3, 3, 3),
        "CMI_vol_1d_given_1h": cmi_from_counts(c1d, 3, 3, 3),
        "CMI_vol_joint3_given_1h": cmi_from_counts(cj, 27, 3, 3),
    }


def ret_table_stats(tab) -> dict:
    """tab index = ret_code*3 + target; ret_code=((ret1*3+ret15)*3+ret1h)*3+ret1d."""
    m1 = [0] * 9
    m15 = [0] * 9
    m1h = [0] * 9
    m1d = [0] * 9
    for idx, cnt in enumerate(tab):
        if not cnt:
            continue
        t = idx % 3
        code = idx // 3
        s1d = code % 3
        q = code // 3
        s1h = q % 3
        q //= 3
        s15 = q % 3
        s1 = q // 3
        m1[s1 * 3 + t] += cnt
        m15[s15 * 3 + t] += cnt
        m1h[s1h * 3 + t] += cnt
        m1d[s1d * 3 + t] += cnt
    return {
        "MI_ret_1m": mi_from_counts(m1, 3),
        "MI_ret_15m": mi_from_counts(m15, 3),
        "MI_ret_1h": mi_from_counts(m1h, 3),
        "MI_ret_1d": mi_from_counts(m1d, 3),
        "MI_ret_joint4": mi_from_counts(tab, 3),
    }


def te_table_stats(tab) -> dict:
    """tab index = ((src*3+dest)*3+cond); src=((rv1*3+rv15)*3+rv1d)*3+ret15."""
    t_rv1 = [0] * 27
    t_rv15 = [0] * 27
    t_rv1d = [0] * 27
    t_ret15 = [0] * 27
    for idx, cnt in enumerate(tab):
        if not cnt:
            continue
        cond = idx % 3
        q = idx // 3
        dest = q % 3
        src = q // 3
        s_ret15 = src % 3
        q2 = src // 3
        s_rv1d = q2 % 3
        q2 //= 3
        s_rv15 = q2 % 3
        s_rv1 = q2 // 3
        t_rv1[(s_rv1 * 3 + dest) * 3 + cond] += cnt
        t_rv15[(s_rv15 * 3 + dest) * 3 + cond] += cnt
        t_rv1d[(s_rv1d * 3 + dest) * 3 + cond] += cnt
        t_ret15[(s_ret15 * 3 + dest) * 3 + cond] += cnt
    return {
        "TE_rv1_to_rv1h_next|rv1h": cmi_from_counts(t_rv1, 3, 3, 3),
        "TE_rv15_to_rv1h_next|rv1h": cmi_from_counts(t_rv15, 3, 3, 3),
        "TE_rv1d_to_rv1h_next|rv1h": cmi_from_counts(t_rv1d, 3, 3, 3),
        "TE_ret15_to_rv1h_next|rv1h": cmi_from_counts(t_ret15, 3, 3, 3),
    }


def all_stats(vt, rt, tt) -> dict:
    out = {}
    out.update(vol_table_stats(vt))
    out.update(te_table_stats(tt))
    out.update(ret_table_stats(rt))
    return {k: out[k] for k in STAT_ORDER}


def target_entropy(tab) -> float:
    marg = [0, 0, 0]
    for idx, cnt in enumerate(tab):
        marg[idx % 3] += cnt
    return entropy_from_counts(marg)


def bh_fdr(pvals):
    m = len(pvals)
    order = sorted(range(m), key=lambda i: pvals[i])
    q = [1.0] * m
    prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        val = min(prev, pvals[i] * m / rank)
        q[i] = val
        prev = val
    return q


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--features", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr1/features.csv.gz")
    ap.add_argument("--perms", type=int, default=999)
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "multi_resolution_mr2")
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    if not args.features.exists():
        print(f"missing {args.features}; run multi_resolution_har.py --save-features",
              file=sys.stderr)
        return 2

    # Load compact rows grouped by symbol.
    # row = (day, minute, rv1, rv15, rv1h, rv1d, ret1, ret15, ret1h, ret1d,
    #        target_rv15, target_ret15)
    by_sym = defaultdict(list)
    with gzip.open(args.features, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            by_sym[row["symbol"]].append((
                int(row["day"]), int(row["minute"]),
                float(row["rv1"]), float(row["rv15"]), float(row["rv1h"]), float(row["rv1d"]),
                float(row["ret1"]), float(row["ret15"]), float(row["ret1h"]), float(row["ret1d"]),
                float(row["target_rv15"]), float(row["target_ret15"]),
            ))
    print(f"loaded symbols={len(by_sym)} rows={sum(len(v) for v in by_sym.values())}",
          flush=True)

    names = VOL_VARS + RET_VARS
    sym_data = {}
    sym_tables = {}
    total_eval = 0
    total_te = 0
    for sym, rows in by_sym.items():
        rows.sort(key=lambda r: (r[0], r[1]))

        def vals_of(row):
            return [
                log_vol(row[2]), log_vol(row[3]), log_vol(row[4]), log_vol(row[5]),
                log_vol(row[10]),
                row[6], row[7], row[8], row[9], row[11],
            ]

        sums = defaultdict(float)
        counts = defaultdict(int)
        for row in rows:
            if row[0] >= 20240101:
                continue
            hour = row[1] // 60
            for nm, v in zip(names, vals_of(row)):
                sums[(nm, hour)] += v
                counts[(nm, hour)] += 1
        dev_adj = defaultdict(list)
        for row in rows:
            if row[0] >= 20240101:
                continue
            hour = row[1] // 60
            for nm, v in zip(names, vals_of(row)):
                c = counts.get((nm, hour), 0)
                mean = sums[(nm, hour)] / c if c else 0.0
                dev_adj[nm].append(v - mean)
        cuts = {nm: tertile_cuts(dev_adj[nm]) for nm in names}

        eval_rows = []
        for row in rows:
            if row[0] < 20240101:
                continue
            hour = row[1] // 60
            st = []
            for nm, v in zip(names, vals_of(row)):
                c = counts.get((nm, hour), 0)
                mean = sums[(nm, hour)] / c if c else 0.0
                st.append(state_of(v - mean, cuts[nm]))
            eval_rows.append((row[0], row[1], tuple(st)))
        del rows

        parts = {0: {"vc": [], "rc": [], "tv": [], "tr": [], "ts": [], "td": [], "tc": []},
                 1: {"vc": [], "rc": [], "tv": [], "tr": [], "ts": [], "td": [], "tc": []}}
        for day, minute, st in eval_rows:
            sp = 0 if day < 20260101 else 1
            p = parts[sp]
            p["vc"].append(((st[0] * 3 + st[1]) * 3 + st[2]) * 3 + st[3])
            p["rc"].append(((st[5] * 3 + st[6]) * 3 + st[7]) * 3 + st[8])
            p["tv"].append(st[4])
            p["tr"].append(st[9])
        for i in range(len(eval_rows) - 1):
            d0, m0, s0 = eval_rows[i]
            d1, m1, s1 = eval_rows[i + 1]
            if d0 == d1 and m1 - m0 == 15:
                sp = 0 if d0 < 20260101 else 1
                p = parts[sp]
                p["ts"].append(((s0[0] * 3 + s0[1]) * 3 + s0[3]) * 3 + s0[6])
                p["td"].append(s1[2])
                p["tc"].append(s0[2])

        # full (pooled val+holdout) arrays for permutation passes
        full = {k: parts[0][k] + parts[1][k] for k in parts[0]}
        sym_data[sym] = full
        sym_tables[sym] = {0: fill_tables(**parts[0]), 1: fill_tables(**parts[1])}
        n_eval = len(full["vc"])
        n_te = len(full["ts"])
        total_eval += n_eval
        total_te += n_te
        print(f"[{sym}] eval_rows={n_eval} te_pairs={n_te}", flush=True)

    symbols = sorted(sym_data)
    print(f"total eval rows={total_eval} te pairs={total_te}", flush=True)

    # ---- Actual pooled / split / per-symbol stats ----
    def sum_tables(sym_list, split):
        vt = [0] * 243
        rt = [0] * 243
        tt = [0] * 729
        for s in sym_list:
            sv, sr, st = sym_tables[s][split]
            for i, v in enumerate(sv):
                vt[i] += v
            for i, v in enumerate(sr):
                rt[i] += v
            for i, v in enumerate(st):
                tt[i] += v
        return vt, rt, tt

    def merge_two(a, b):
        return ([x + y for x, y in zip(a[0], b[0])],
                [x + y for x, y in zip(a[1], b[1])],
                [x + y for x, y in zip(a[2], b[2])])

    pooled_val = sum_tables(symbols, 0)
    pooled_hold = sum_tables(symbols, 1)
    pooled_all = merge_two(pooled_val, pooled_hold)
    actual_all = all_stats(*pooled_all)
    actual_val = all_stats(*pooled_val)
    actual_hold = all_stats(*pooled_hold)
    h_target_vol = target_entropy(pooled_all[0])
    h_target_ret = target_entropy(pooled_all[1])

    per_symbol_stats = {}
    for sym in symbols:
        sv, sr, st = sym_tables[sym][0]
        hv, hr, ht = sym_tables[sym][1]
        tab = ([a + b for a, b in zip(sv, hv)],
               [a + b for a, b in zip(sr, hr)],
               [a + b for a, b in zip(st, ht)])
        per_symbol_stats[sym] = all_stats(*tab)

    # ---- Permutation null ----
    rng = random.Random(args.seed)
    null = {k: [] for k in STAT_ORDER}
    for p in range(args.perms):
        shifts_eval = {s: rng.randrange(len(sym_data[s]["vc"])) for s in symbols}
        shifts_te = {s: (rng.randrange(len(sym_data[s]["ts"])) if sym_data[s]["ts"] else 0)
                     for s in symbols}
        vt = [0] * 243
        rt = [0] * 243
        tt = [0] * 729
        for sym in symbols:
            d = sym_data[sym]
            n = len(d["vc"])
            off = shifts_eval[sym]
            if off:
                vc = d["vc"][off:] + d["vc"][:off]
                rc = d["rc"][off:] + d["rc"][:off]
            else:
                vc = d["vc"]
                rc = d["rc"]
            for a, t in zip(vc, d["tv"]):
                vt[a * 3 + t] += 1
            for a, t in zip(rc, d["tr"]):
                rt[a * 3 + t] += 1
            nt = len(d["ts"])
            if nt:
                off_t = shifts_te[sym]
                if off_t:
                    ts = d["ts"][off_t:] + d["ts"][:off_t]
                else:
                    ts = d["ts"]
                for a, de, co in zip(ts, d["td"], d["tc"]):
                    tt[(a * 3 + de) * 3 + co] += 1
        stats = all_stats(vt, rt, tt)
        for k, v in stats.items():
            null[k].append(v)
        if (p + 1) % 100 == 0:
            print(f"perms {p + 1}/{args.perms}", flush=True)

    # ---- Summarize ----
    pvals = []
    raw_rows = []
    for k in STAT_ORDER:
        val = actual_all[k]
        nl = null[k]
        nperm = len(nl)
        nm = sum(nl) / nperm if nperm else 0.0
        nsd = (math.sqrt(sum((x - nm) ** 2 for x in nl) / (nperm - 1))
               if nperm > 1 else 0.0)
        pval = (1 + sum(1 for x in nl if x >= val)) / (1 + nperm) if nperm else 1.0
        pvals.append(pval)
        sym_vals = [per_symbol_stats[s][k] for s in symbols]
        sym_vals_sorted = sorted(sym_vals)
        raw_rows.append({
            "stat": k,
            "actual": val,
            "null_mean": nm,
            "null_sd": nsd,
            "excess": val - nm,
            "z_vs_null": (val - nm) / nsd if nsd > 0 else 0.0,
            "p_value": pval,
            "val_actual": actual_val[k],
            "holdout_actual": actual_hold[k],
            "symbol_min": sym_vals_sorted[0],
            "symbol_median": sym_vals_sorted[len(sym_vals_sorted) // 2],
            "symbol_max": sym_vals_sorted[-1],
            "symbols_positive": sum(1 for x in sym_vals if x > 0),
        })
    qvals = bh_fdr(pvals)
    for row, q in zip(raw_rows, qvals):
        row["q_bh"] = q
    n_tests = len(raw_rows)
    bonf = 0.05 / max(1, n_tests)

    report = [
        "# Multi-Resolution Research MR-2 — information-theoretic & transfer-entropy cross-scale dependence",
        "",
        f"- Features: MR-1 panel, val+holdout 2024-2026; eval rows={total_eval}; TE pairs={total_te}.",
        f"- 3-bin states from per-symbol dev tertiles after dev hour-of-day mean adjustment; "
        f"{args.perms} circular row-shift permutations per symbol (seed {args.seed}).",
        f"- Tests: {n_tests}; permutation p resolution 1/{args.perms + 1}={1/(args.perms+1):.5f}; "
        f"Bonferroni threshold {bonf:.5f}; q = BH-FDR.",
        "- MI = mutual information; CMI = conditional MI; TE = CMI(source_t; rv1h_{t+1} | rv1h_t).",
        "- `excess` = actual − permutation-null mean (null captures finite-sample bias + autocorrelation).",
        f"- Target state entropies: H(rv_next15)={h_target_vol:.4f} nats, "
        f"H(ret_next15)={h_target_ret:.4f} nats.",
        "- Natural-log units (nats). Dependence/statistical detectability only, not PnL/cost.",
        "",
        "| stat | actual | null mean | excess | p | q | val | holdout |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in raw_rows:
        report.append(
            f"| {r['stat']} | {r['actual']:.6f} | {r['null_mean']:.6f} "
            f"| {r['excess']:.6f} | {r['p_value']:.4f} | {r['q_bh']:.4f} "
            f"| {r['val_actual']:.6f} | {r['holdout_actual']:.6f} |"
        )
    report.extend([
        "",
        "## Interpretation aid",
        "",
        f"- MI_vol_joint4 as fraction of H(rv_next15): "
        f"{actual_all['MI_vol_joint4'] / h_target_vol:.1%}; "
        f"CMI_vol_joint3_given_1h: {actual_all['CMI_vol_joint3_given_1h'] / h_target_vol:.1%}.",
        f"- MI_ret_joint4 as fraction of H(ret_next15): "
        f"{actual_all['MI_ret_joint4'] / h_target_ret:.1%}.",
        "",
    ])
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "info_stats.csv", raw_rows)

    # per-symbol detailed CSV
    sym_rows = []
    for sym in symbols:
        for k in STAT_ORDER:
            sym_rows.append({"symbol": sym, "stat": k,
                             "value": per_symbol_stats[sym][k]})
    CM.write_csv(out_dir / "info_stats_by_symbol.csv", sym_rows)

    print(f"Wrote {out_dir / 'report.md'}, info_stats.csv, info_stats_by_symbol.csv; "
          f"tests={n_tests}; bonf={bonf:.5f}")
    for r in raw_rows:
        print(f"{r['stat']}: actual={r['actual']:.6f} null={r['null_mean']:.6f} "
              f"excess={r['excess']:.6f} p={r['p_value']:.4f} q={r['q_bh']:.4f} "
              f"z={r['z_vs_null']:.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
