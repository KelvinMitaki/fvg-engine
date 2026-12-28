#!/usr/bin/env python3
"""Discovery baseline D1.1 + D2.1 on existing MT5 M5/D1 data (no strategy).

D1.1: intraday minute/hour/day-of-week seasonality of return, absolute return,
      range and volume; period-profile stability.
D2.1: multi-scale variance scaling (variance ratio / Hurst-like slope) and
      short-lag autocorrelation of M5 returns across aggregation scales.

This is descriptive discovery, not a trading strategy. Uses FX7 M5 data from
the early (2020-2021) and main (2022-2026) exports. No costs/PnL yet.

Usage:
  python3 scripts/research/discovery_baseline.py
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

SCALES = [1, 2, 3, 4, 6, 12, 24, 36, 48, 84, 132, 288]  # x 5 minutes


def load_m5_multi(symbol: str, dirs: list[Path]):
    bars = []
    for d in dirs:
        p = d / f"research_bars_{symbol}_M5.csv"
        if not p.exists():
            continue
        bars.extend(CM.load_intraday_bars(p))
    # dedupe by (day, minute), keep last
    seen = {}
    for b in bars:
        seen[(b[0], b[1])] = b
    out = [seen[k] for k in sorted(seen)]
    return out


def year_of(day: int) -> int:
    return day // 10000


def period_of(day: int) -> str:
    y = year_of(day)
    if y <= 2021:
        return "2020-21"
    if y <= 2023:
        return "2022-23"
    if y <= 2025:
        return "2024-25"
    return "2026"


def corr(xs, ys):
    n = min(len(xs), len(ys))
    if n < 2:
        return 0.0
    mx = sum(xs[:n]) / n
    my = sum(ys[:n]) / n
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    dx = math.sqrt(sum((xs[i] - mx) ** 2 for i in range(n)))
    dy = math.sqrt(sum((ys[i] - my) ** 2 for i in range(n)))
    return num / (dx * dy) if dx and dy else 0.0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--bars-dirs", default="data/research/bars_early,data/research/bars")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "discovery_baseline")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    dirs = [CM.ROOT / d.strip() for d in args.bars_dirs.split(",") if d.strip()]
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # Aggregators
    minute_bins = 288
    prof_abs = defaultdict(lambda: [0.0, 0])        # minute -> sum absret, n
    prof_abs_period = defaultdict(lambda: [0.0, 0]) # (period, minute)
    prof_abs_sym = {s: [0.0] * minute_bins for s in symbols}
    prof_abs_sym_n = {s: [0] * minute_bins for s in symbols}
    prof_period_sym = {s: defaultdict(lambda: [0.0, 0]) for s in symbols}
    prof_signed = defaultdict(lambda: [0.0, 0, 0.0])  # minute -> sum ret, n, sum ret2
    hour_prof = defaultdict(lambda: {"abs": [], "ret": [], "range": [], "vol": []})
    dow_prof = defaultdict(lambda: {"abs": [], "ret": [], "range": [], "vol": []})
    dow_cache = {}

    scale_returns = {h: [] for h in SCALES}
    scale_returns_period = {h: defaultdict(list) for h in SCALES}
    acf_pairs = []  # (symbol, lag) -> corr etc

    for sym in symbols:
        bars = load_m5_multi(sym, dirs)
        if len(bars) < 1000:
            print(f"[skip] {sym}: {len(bars)} bars", file=sys.stderr)
            continue
        pip = CM.PIP_SIZE.get(sym, 0.0001)
        prev_key = None
        prev_close = None
        ret_series = []
        # For scale aggregation: group valid consecutive returns by NY day.
        day_rets = defaultdict(list)  # day -> list of 5m returns (consecutive)
        for day, minute, o, h, l, c, vol in bars:
            if prev_close is not None and prev_key is not None:
                gap = (day - prev_key[0]) * 1440 + (minute - prev_key[1])
                if gap == 5 and c > 0 and prev_close > 0:
                    r = math.log(c / prev_close)
                    ret = r * 1e4
                    rng = (h - l) / c * 1e4
                    m = minute // 5
                    prof_abs[m][0] += abs(ret); prof_abs[m][1] += 1
                    per = period_of(day)
                    prof_abs_period[(per, m)][0] += abs(ret)
                    prof_abs_period[(per, m)][1] += 1
                    prof_abs_sym[sym][m] += abs(ret)
                    prof_abs_sym_n[sym][m] += 1
                    prof_period_sym[sym][(per, m)][0] += abs(ret)
                    prof_period_sym[sym][(per, m)][1] += 1
                    prof_signed[m][0] += ret; prof_signed[m][1] += 1; prof_signed[m][2] += ret * ret
                    hour = minute // 60
                    dow = dow_cache.get(day)
                    if dow is None:
                        dow = CM.day_to_date(day).weekday()
                        dow_cache[day] = dow
                    hour_prof[hour]["abs"].append(abs(ret))
                    hour_prof[hour]["ret"].append(ret)
                    hour_prof[hour]["range"].append(rng)
                    hour_prof[hour]["vol"].append(vol)
                    dow_prof[dow]["abs"].append(abs(ret))
                    dow_prof[dow]["ret"].append(ret)
                    dow_prof[dow]["range"].append(rng)
                    dow_prof[dow]["vol"].append(vol)
                    ret_series.append((day, r))
                    day_rets[day].append(r)
            prev_key = (day, minute)
            prev_close = c

        # Scale returns within each NY day (non-overlapping chunks of h bars).
        for day, rs in day_rets.items():
            per = period_of(day)
            n = len(rs)
            for h in SCALES:
                if n < h:
                    continue
                for i in range(0, n - h + 1, h):
                    chunk = rs[i:i + h]
                    r = sum(chunk)
                    scale_returns[h].append(r)
                    scale_returns_period[h][per].append(r)

        # Short-lag ACF of 5m log returns (valid consecutive returns only
        # within the same day; simple approximation ignoring cross-day gaps).
        if len(ret_series) > 100:
            vals = [r for d, r in ret_series]
            m = sum(vals) / len(vals)
            var = sum((x - m) ** 2 for x in vals)
            if var > 0:
                for lag in (1, 2, 3, 5, 10, 20):
                    if len(vals) <= lag:
                        continue
                    num = sum((vals[i] - m) * (vals[i - lag] - m)
                              for i in range(lag, len(vals)))
                    acf_pairs.append((sym, lag, num / var, len(vals)))
        print(f"[{sym}] bars={len(bars)} valid_returns={len(ret_series)}", flush=True)

    # Build profiles
    minute_abs = [prof_abs[m][0] / prof_abs[m][1] if prof_abs[m][1] else 0.0
                  for m in range(minute_bins)]
    minute_signed = [prof_signed[m][0] / prof_signed[m][1] if prof_signed[m][1] else 0.0
                     for m in range(minute_bins)]
    period_profiles = {}
    for per in ("2020-21", "2022-23", "2024-25", "2026"):
        vals = []
        for m in range(minute_bins):
            s, n = prof_abs_period[(per, m)]
            vals.append(s / n if n else 0.0)
        period_profiles[per] = vals
    # Cross-period correlation of intraday abs-return profile.
    profile_corrs = {}
    for a, b in [("2020-21", "2022-23"), ("2022-23", "2024-25"),
                 ("2024-25", "2026"), ("2020-21", "2024-25")]:
        profile_corrs[f"{a} vs {b}"] = corr(period_profiles[a], period_profiles[b])
    # Per-symbol profile correlation between early and recent halves.
    sym_corrs = {}
    for sym in symbols:
        p1 = [0.0] * minute_bins
        p2 = [0.0] * minute_bins
        for m in range(minute_bins):
            a1, n1 = prof_period_sym[sym].get(("2020-21", m), (0.0, 0))
            a2, n2 = prof_period_sym[sym].get(("2022-23", m), (0.0, 0))
            a3, n3 = prof_period_sym[sym].get(("2024-25", m), (0.0, 0))
            a4, n4 = prof_period_sym[sym].get(("2026", m), (0.0, 0))
            p1[m] = (a1 + a2) / (n1 + n2) if (n1 + n2) else 0.0
            p2[m] = (a3 + a4) / (n3 + n4) if (n3 + n4) else 0.0
        sym_corrs[sym] = corr(p1, p2)

    # Hour summary
    hour_rows = []
    for hour in range(24):
        d = hour_prof.get(hour)
        if not d or not d["abs"]:
            continue
        rets = d["ret"]
        mean_ret = sum(rets) / len(rets)
        sd = statistics.stdev(rets) if len(rets) > 1 else 0.0
        t = mean_ret / (sd / math.sqrt(len(rets))) if sd > 0 else 0.0
        hour_rows.append({
            "hour_ny": hour,
            "n": len(rets),
            "abs_ret_bps": sum(d["abs"]) / len(d["abs"]),
            "mean_ret_bps": mean_ret,
            "t_stat": t,
            "range_bps": sum(d["range"]) / len(d["range"]),
            "avg_volume": sum(d["vol"]) / len(d["vol"]),
        })

    # Scale variance / Hurst-like slope
    scale_rows = []
    base_var = statistics.pvariance(scale_returns[1]) if len(scale_returns[1]) > 10 else 0.0
    for h in SCALES:
        vals = scale_returns[h]
        if len(vals) < 30 or base_var <= 0:
            continue
        var = statistics.pvariance(vals)
        std = math.sqrt(var)
        vr = var / (h * base_var)
        scale_rows.append({
            "h_bars": h, "minutes": h * 5, "n": len(vals),
            "std_bps": std * 1e4, "variance_ratio": vr,
        })
    # log-log slope of std vs h (Hurst-like)
    hurst_slope = 0.0
    if len(scale_rows) >= 3:
        xs = [math.log(r["h_bars"]) for r in scale_rows]
        ys = [math.log(r["std_bps"]) for r in scale_rows]
        mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
        den = sum((x - mx) ** 2 for x in xs)
        if den:
            hurst_slope = sum((xs[i] - mx) * (ys[i] - my) for i in range(len(xs))) / den

    # ACF summary
    acf_summary = defaultdict(list)
    for sym, lag, c, n in acf_pairs:
        acf_summary[lag].append(c)

    imin = min(range(len(minute_abs)), key=lambda i: minute_abs[i])
    imax = max(range(len(minute_abs)), key=lambda i: minute_abs[i])
    report = [
        "# Discovery baseline — D1.1 intraday seasonality & D2.1 multi-scale (FX7 M5)",
        "",
        f"- Symbols: {', '.join(symbols)}",
        f"- Data: MT5 M5 bars from {', '.join(str(d) for d in dirs)} (2020-2026, NY time)",
        "- Descriptive only: no strategy/PnL; returns are log returns in bps unless noted.",
        "",
        "## D1.1 Intraday abs-return profile (5-minute bins, NY)",
        "",
        f"- Minute-of-day abs-return profile range: min {minute_abs[imin]:.2f} bps at {imin*5//60:02d}:{imin*5%60:02d} "
        f"→ max {minute_abs[imax]:.2f} bps at {imax*5//60:02d}:{imax*5%60:02d}",
        "- Cross-period profile correlations (288 bins):",
    ]
    for k, v in profile_corrs.items():
        report.append(f"  - {k}: {v:.3f}")
    report.append("- Per-symbol early-vs-recent profile correlation:")
    for s, v in sym_corrs.items():
        report.append(f"  - {s}: {v:.3f}")
    report.extend(["", "### Hourly summary (pooled FX7)", "",
                   "| NY hour | n | mean abs ret bps | mean ret bps | t | range bps | avg volume |",
                   "|---:|---:|---:|---:|---:|---:|---:|"])
    for r in hour_rows:
        report.append(f"| {r['hour_ny']:02d} | {r['n']} | {r['abs_ret_bps']:.2f} "
                      f"| {r['mean_ret_bps']:.2f} | {r['t_stat']:.2f} "
                      f"| {r['range_bps']:.1f} | {r['avg_volume']:.0f} |")
    report.extend(["", "## Day-of-week summary", "",
                   "| weekday | n | mean abs ret bps | mean ret bps | range bps | avg volume |",
                   "|---|---:|---:|---:|---:|---:|"])
    for dow in range(5):
        d = dow_prof.get(dow)
        if not d or not d["abs"]:
            continue
        report.append(f"| {dow} | {len(d['abs'])} | {sum(d['abs'])/len(d['abs']):.2f} "
                      f"| {sum(d['ret'])/len(d['ret']):.2f} "
                      f"| {sum(d['range'])/len(d['range']):.1f} "
                      f"| {sum(d['vol'])/len(d['vol']):.0f} |")
    report.extend(["", "## D2.1 Multi-scale variance scaling (5m to 1 day, non-overlapping within NY day)", "",
                   "| bars h | minutes | n | std bps | variance ratio vs h=1 |",
                   "|---:|---:|---:|---:|---:|"])
    for r in scale_rows:
        report.append(f"| {r['h_bars']} | {r['minutes']} | {r['n']} | {r['std_bps']:.2f} "
                      f"| {r['variance_ratio']:.2f} |")
    report.extend(["", f"- Log-log std slope (Hurst-like; 0.5 = Brownian): **{hurst_slope:.3f}**", "",
                   "## Short-lag autocorrelation of 5m returns (pooled per-symbol estimates)", "",
                   "| lag (5m bars) | mean ACF | n symbols |", "|---:|---:|---:|"])
    for lag in sorted(acf_summary):
        v = acf_summary[lag]
        report.append(f"| {lag} | {sum(v)/len(v):.4f} | {len(v)} |")
    report.append("")

    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "hourly_profile.csv", hour_rows)
    CM.write_csv(out_dir / "scale_profile.csv", scale_rows)
    CM.write_csv(out_dir / "minute_profile.csv",
                 [{"minute_ny": m * 5, "abs_ret_bps": minute_abs[m], "mean_ret_bps": minute_signed[m]}
                  for m in range(minute_bins)])
    print(f"Wrote {out_dir / 'report.md'} and profile CSVs")
    print(f"Profile corr 2020-21 vs 2022-23: {profile_corrs['2020-21 vs 2022-23']:.3f}; "
          f"2022-23 vs 2024-25: {profile_corrs['2022-23 vs 2024-25']:.3f}; "
          f"2024-25 vs 2026: {profile_corrs['2024-25 vs 2026']:.3f}")
    print(f"Hurst-like slope: {hurst_slope:.3f}; VR(12=1h)={next((r['variance_ratio'] for r in scale_rows if r['h_bars']==12),0):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
