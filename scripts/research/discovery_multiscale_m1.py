#!/usr/bin/env python3
"""Discovery D2.1 extended + rollover audit on MT5 M1 data (FX7, 2020-2026).

Reads M1 files exported as m1_bars_<SYM>_M1.csv (2020-01-01..2026-12-26),
computes:
  - variance scaling / Hurst-like slope at arbitrary minute horizons
    (1,2,3,5,7,11,13,17,23,30,45,60,90,120,180,240,420,660 minutes);
  - short-lag ACF of 1-minute returns;
  - 1440-bin minute-of-day abs return profile and period stability;
  - signed minute profile top t-stat bins (rollover anomaly audit).

Usage:
  python3 scripts/research/discovery_multiscale_m1.py
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

HORIZONS = [1, 2, 3, 5, 7, 11, 13, 17, 23, 30, 45, 60, 90, 120,
            180, 240, 420, 660]
PERIODS = ["2020-21", "2022-23", "2024-25", "2026"]


def period_of(day: int) -> str:
    y = day // 10000
    if y <= 2021:
        return "2020-21"
    if y <= 2023:
        return "2022-23"
    if y <= 2025:
        return "2024-25"
    return "2026"


def corr(a, b):
    n = min(len(a), len(b))
    if n < 2:
        return 0.0
    ma = sum(a[:n]) / n
    mb = sum(b[:n]) / n
    num = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
    da = math.sqrt(sum((a[i] - ma) ** 2 for i in range(n)))
    db = math.sqrt(sum((b[i] - mb) ** 2 for i in range(n)))
    return num / (da * db) if da and db else 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "discovery_multiscale_m1")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # global online sums by horizon
    glob_n = {h: 0 for h in HORIZONS}
    glob_sum = {h: 0.0 for h in HORIZONS}
    glob_sumsq = {h: 0.0 for h in HORIZONS}
    per_sym_slope = {}
    per_sym_stats = {}

    minute_n = [0] * 1440
    minute_abs_sum = [0.0] * 1440
    minute_ret_sum = [0.0] * 1440
    minute_ret_sumsq = [0.0] * 1440
    profile_period = {p: [0.0] * 1440 for p in PERIODS}
    profile_period_n = {p: [0] * 1440 for p in PERIODS}
    acf_vals = defaultdict(list)

    for sym in symbols:
        path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
        if not path.exists():
            print(f"[skip] missing {path}", file=sys.stderr)
            continue
        bars = CM.load_intraday_bars(path)
        if len(bars) < 10000:
            print(f"[skip] {sym}: {len(bars)} bars", file=sys.stderr)
            continue
        # Build valid 1m return list per NY day.
        day_rets = defaultdict(list)
        ret_list = []
        prev_day = prev_min = None
        prev_close = None
        for day, minute, o, h, l, c, vol in bars:
            if prev_close is not None and c > 0 and prev_close > 0:
                gap = (day - prev_day) * 1440 + (minute - prev_min)
                if gap == 1:
                    r = math.log(c / prev_close)
                    ret_bps = r * 1e4
                    day_rets[day].append(r)
                    ret_list.append(r)
                    m = minute
                    minute_n[m] += 1
                    minute_abs_sum[m] += abs(ret_bps)
                    minute_ret_sum[m] += ret_bps
                    minute_ret_sumsq[m] += ret_bps * ret_bps
                    p = period_of(day)
                    profile_period[p][m] += abs(ret_bps)
                    profile_period_n[p][m] += 1
            prev_day, prev_min, prev_close = day, minute, c
        # scale returns for each horizon
        sym_sum = defaultdict(float)
        sym_n = defaultdict(int)
        for day, rs in day_rets.items():
            n = len(rs)
            for h in HORIZONS:
                if n < h:
                    continue
                for i in range(0, n - h + 1, h):
                    x = sum(rs[i:i + h])
                    glob_n[h] += 1
                    glob_sum[h] += x
                    glob_sumsq[h] += x * x
                    sym_sum[h] += x
                    sym_n[h] += 1
        # per-symbol Hurst slope
        pts = []
        if sym_n.get(1, 0) > 10:
            var1 = sym_sum[1] ** 2  # placeholder
            # compute variance from second pass? use global approximate; store sumsq per symbol quickly
        # compute ACF on 1m returns (within-day validity; approximate ignoring day boundary)
        if len(ret_list) > 100:
            m = sum(ret_list) / len(ret_list)
            var = sum((x - m) ** 2 for x in ret_list)
            if var > 0:
                for lag in (1, 2, 3, 5, 10, 20):
                    if len(ret_list) <= lag:
                        continue
                    num = sum((ret_list[i] - m) * (ret_list[i - lag] - m)
                              for i in range(lag, len(ret_list)))
                    acf_vals[lag].append(num / var)
        print(f"[{sym}] bars={len(bars)} valid_1m_returns={len(ret_list)}", flush=True)

    minute_abs = [minute_abs_sum[i] / minute_n[i] if minute_n[i] else 0.0
                  for i in range(1440)]
    minute_mean = [minute_ret_sum[i] / minute_n[i] if minute_n[i] else 0.0
                   for i in range(1440)]
    minute_t = []
    for i in range(1440):
        if minute_n[i] > 10:
            mean = minute_mean[i]
            var = minute_ret_sumsq[i] / minute_n[i] - mean * mean
            sd = math.sqrt(var) if var > 0 else 0.0
            minute_t.append((mean / (sd / math.sqrt(minute_n[i])) if sd else 0.0, i, mean, minute_n[i]))
    minute_t.sort(key=lambda x: abs(x[0]), reverse=True)

    profs = {}
    for p in PERIODS:
        profs[p] = [profile_period[p][i] / profile_period_n[p][i]
                    if profile_period_n[p][i] else 0.0 for i in range(1440)]
    prof_corrs = {}
    for a, b in [("2020-21", "2022-23"), ("2022-23", "2024-25"),
                 ("2024-25", "2026"), ("2020-21", "2024-25")]:
        prof_corrs[f"{a} vs {b}"] = corr(profs[a], profs[b])

    scale_rows = []
    base_var = (glob_sumsq[1] - glob_sum[1] ** 2 / glob_n[1]) / (glob_n[1] - 1) if glob_n[1] > 10 else 0.0
    base_mean = glob_sum[1] / glob_n[1] if glob_n[1] else 0.0
    for h in HORIZONS:
        n = glob_n[h]
        if n < 10:
            continue
        mean = glob_sum[h] / n
        var = (glob_sumsq[h] - glob_sum[h] ** 2 / n) / (n - 1) if n > 1 else 0.0
        # subtract constant mean contribution? Variance ratio normally uses zero-mean; close enough with mean tiny.
        vr = var / (h * base_var) if base_var > 0 else 0.0
        scale_rows.append({"h_minutes": h, "n": n, "std_bps": math.sqrt(var) * 1e4,
                           "variance_ratio": vr})
    hurst = 0.0
    if len(scale_rows) >= 3:
        xs = [math.log(r["h_minutes"]) for r in scale_rows]
        ys = [math.log(r["std_bps"]) for r in scale_rows]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        den = sum((x - mx) ** 2 for x in xs)
        if den:
            hurst = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs))) / den

    report = [
        "# Discovery D2.1 extended — M1 multi-scale + rollover audit (FX7, 2020-2026)",
        "",
        f"- Symbols: {', '.join(symbols)}",
        "- Data: MT5 M1 bars (`m1_bars_*_M1.csv`), 2020-2026, NY time; log returns in bps.",
        "- Non-overlapping within-NY-day horizon returns; valid consecutive 1m returns only.",
        "",
        "## Variance scaling across arbitrary minute horizons",
        "",
        "| minutes | n | std bps | variance ratio vs 1m |",
        "|---:|---:|---:|---:|",
    ]
    for r in scale_rows:
        report.append(f"| {r['h_minutes']} | {r['n']} | {r['std_bps']:.2f} | {r['variance_ratio']:.3f} |")
    report.extend(["", f"- Log-log std slope (Hurst-like; 0.5 = Brownian): **{hurst:.4f}**", "",
                   "## 1-minute return autocorrelation (pooled per-symbol)", "",
                   "| lag (1m bars) | mean ACF | n symbols |", "|---:|---:|---:|"])
    for lag in sorted(acf_vals):
        v = acf_vals[lag]
        report.append(f"| {lag} | {sum(v)/len(v):.4f} | {len(v)} |")
    imin = min(range(1440), key=lambda i: minute_abs[i])
    imax = max(range(1440), key=lambda i: minute_abs[i])
    report.extend(["", "## 1440-bin intraday abs-return profile", "",
                   f"- min {minute_abs[imin]:.2f} bps at {imin//60:02d}:{imin%60:02d} NY; "
                   f"max {minute_abs[imax]:.2f} bps at {imax//60:02d}:{imax%60:02d} NY",
                   "- Cross-period 1440-bin profile correlations:"])
    for k, v in prof_corrs.items():
        report.append(f"  - {k}: {v:.3f}")
    report.extend(["", "### Top signed-return minute bins by |t| (anomaly audit)", "",
                   "| NY time | mean bps | t | n |", "|---|---:|---:|---:|"])
    for t, i, mean, n in minute_t[:15]:
        report.append(f"| {i//60:02d}:{i%60:02d} | {mean:.3f} | {t:.2f} | {n} |")
    report.extend(["", "### Hourly summary from 1m data", "",
                   "| hour | mean abs bps | mean ret bps |", "|---:|---:|---:|"])
    for hr in range(24):
        sabs = sum(minute_abs_sum[hr*60:(hr+1)*60])
        n = sum(minute_n[hr*60:(hr+1)*60])
        sret = sum(minute_ret_sum[hr*60:(hr+1)*60])
        if n:
            report.append(f"| {hr:02d} | {sabs/n:.2f} | {sret/n:.3f} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "scale_profile_m1.csv", scale_rows)
    CM.write_csv(out_dir / "minute_profile_m1.csv",
                 [{"minute_ny": i, "n": minute_n[i], "abs_ret_bps": minute_abs[i],
                   "mean_ret_bps": minute_mean[i]} for i in range(1440)])
    print(f"Wrote {out_dir / 'report.md'}; Hurst={hurst:.4f}; "
          f"corr 2020-21 vs 2022-23={prof_corrs['2020-21 vs 2022-23']:.3f}; "
          f"2022-23 vs 2024-25={prof_corrs['2022-23 vs 2024-25']:.3f}")
    print("Top signed minute bins:", [(f"{i//60:02d}:{i%60:02d}", round(mean,3), round(t,2)) for t,i,mean,n in minute_t[:5]])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
