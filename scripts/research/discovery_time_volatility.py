#!/usr/bin/env python3
"""Discovery D1.2 — time-of-day volatility timing & execution conditions (FX7 M5).

1. Estimate 288-bin (5-minute NY) volatility profile on dev 2020-2023:
   mean |5m return|, mean range, tick volume, per pair.
2. Out-of-sample check on val 2024-2025 / holdout 2026: profile correlation,
   forecast error vs constant, cost-to-expected-move ratio.
3. Conditional directional rule check: at every 3rd M5 bar (non-overlapping),
   sign of prior 15m return predicts next 15m return (momentum or fade);
   net of 1.2-pip round-trip cost; split by high-vol vs low-vol time-of-day
   quartile from dev profile.

This tests whether time-of-day seasonality is useful for execution/volatility
timing and whether it creates a standalone directional edge.

Usage:
  python3 scripts/research/discovery_time_volatility.py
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

BINS = 288


def year_period(day: int) -> str:
    y = day // 10000
    if y <= 2023:
        return "dev"
    if y <= 2025:
        return "val"
    return "holdout"


def load_m5_multi(sym: str, dirs: list[Path]):
    seen = {}
    for d in dirs:
        p = d / f"research_bars_{sym}_M5.csv"
        if not p.exists():
            continue
        for b in CM.load_intraday_bars(p):
            seen[(b[0], b[1])] = b
    return [seen[k] for k in sorted(seen)]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--slippage-pips", type=float, default=0.2)
    ap.add_argument("--bars-dirs", default="data/research/bars_early,data/research/bars")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "discovery_time_volatility")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    dirs = [CM.ROOT / d.strip() for d in args.bars_dirs.split(",") if d.strip()]
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    # profile aggregators: abs return bps, range bps, volume; per period
    sum_abs = {p: [0.0] * BINS for p in ("dev", "val", "holdout")}
    cnt = {p: [0] * BINS for p in ("dev", "val", "holdout")}
    sum_range = {p: [0.0] * BINS for p in ("dev", "val", "holdout")}
    sum_vol = {p: [0.0] * BINS for p in ("dev", "val", "holdout")}
    cost_vals = []
    # rule accumulators: mode, volbucket, period -> gross sums/count/squares
    rule = defaultdict(lambda: {"n": 0, "sum_mom": 0.0, "sum2_mom": 0.0, "sum_rev": 0.0,
                                "sum2_rev": 0.0, "sum_cost": 0.0})

    for sym in symbols:
        bars = load_m5_multi(sym, dirs)
        if len(bars) < 10000:
            continue
        pip = CM.PIP_SIZE.get(sym, 0.0001)
        # average price for cost in bps
        avg_price = sum(b[5] for b in bars[::100]) / len(bars[::100])
        cost_bps = (args.spread_pips + args.slippage_pips) * pip / avg_price * 1e4
        cost_vals.append(cost_bps)
        rets = [None] * len(bars)
        for i in range(1, len(bars)):
            pd, pm, po, ph, pl, pc, pv = bars[i - 1]
            d, mn, o, h, l, c, v = bars[i]
            if d == pd and mn - pm == 5 and pc > 0 and c > 0:
                r = math.log(c / pc)
                ret = r * 1e4
                rets[i] = ret
                per = year_period(d)
                b = mn // 5
                sum_abs[per][b] += abs(ret)
                cnt[per][b] += 1
                sum_range[per][b] += (h - l) / c * 1e4
                sum_vol[per][b] += v

    # The rule needs dev profile thresholds before bucketing; do a second lightweight pass.
    dev_abs = [sum_abs["dev"][b] / cnt["dev"][b] if cnt["dev"][b] else 0.0 for b in range(BINS)]
    valid_bins = [b for b in range(BINS) if cnt["dev"][b] > 0]
    dev_valid = sorted(dev_abs[b] for b in valid_bins)
    q25 = dev_valid[int(len(dev_valid) * 0.25)]
    q75 = dev_valid[int(len(dev_valid) * 0.75)]
    def vbucket(b):
        v = dev_abs[b]
        if v >= q75: return "high"
        if v <= q25: return "low"
        return "mid"
    # second pass for rule
    for sym in symbols:
        bars = load_m5_multi(sym, dirs)
        if len(bars) < 10000:
            continue
        pip = CM.PIP_SIZE.get(sym, 0.0001)
        avg_price = sum(b[5] for b in bars[::100]) / len(bars[::100])
        cost_bps = (args.spread_pips + args.slippage_pips) * pip / avg_price * 1e4
        rets = [None] * len(bars)
        for i in range(1, len(bars)):
            pd, pm, po, ph, pl, pc, pv = bars[i - 1]
            d, mn, o, h, l, c, v = bars[i]
            if d == pd and mn - pm == 5 and pc > 0 and c > 0:
                rets[i] = math.log(c / pc) * 1e4
        for i in range(2, len(bars) - 4, 3):
            vals = rets[i - 2:i + 4]
            if any(x is None for x in vals):
                continue
            d, mn, o, h, l, c, v = bars[i]
            past = sum(vals[0:3]); fwd = sum(vals[3:6])
            sgn = 1 if past > 0 else (-1 if past < 0 else 0)
            if sgn == 0:
                continue
            per = year_period(d)
            vb = vbucket(mn // 5)
            for bucket in (vb, "all"):
                for mode in ("momentum", "fade"):
                    key = (mode, bucket, per)
                    f = sgn if mode == "momentum" else -sgn
                    g = f * fwd
                    rule[key]["n"] += 1
                    rule[key]["sum_mom"] += g
                    rule[key]["sum2_mom"] += g * g
                    rule[key]["sum_cost"] += cost_bps

    # Profile evaluation
    def profile(per):
        return [sum_abs[per][b] / cnt[per][b] if cnt[per][b] else 0.0 for b in range(BINS)]

    dev = profile("dev"); val = profile("val"); hold = profile("holdout")
    def corr(a, b):
        n = min(len(a), len(b)); ma = sum(a[:n]) / n; mb = sum(b[:n]) / n
        cov = sum((a[i] - ma) * (b[i] - mb) for i in range(n))
        va = sum((a[i] - ma) ** 2 for i in range(n)); vb = sum((b[i] - mb) ** 2 for i in range(n))
        return cov / math.sqrt(va * vb) if va > 0 and vb > 0 else 0.0
    def mae(a, b):
        return sum(abs(a[i] - b[i]) for i in range(len(a))) / len(a)
    dev_const = sum(dev) / BINS
    avg_cost_bps = sum(cost_vals) / len(cost_vals)

    hourly = []
    for hr in range(24):
        lo, hi = hr * 12, (hr + 1) * 12
        a = sum(dev[lo:hi]) / 12
        r = sum(sum_range["dev"][b] / cnt["dev"][b] if cnt["dev"][b] else 0 for b in range(lo, hi)) / 12
        v = sum(sum_vol["dev"][b] / cnt["dev"][b] if cnt["dev"][b] else 0 for b in range(lo, hi)) / 12
        hourly.append({"hour": hr, "abs_bps": a, "range_bps": r, "volume": v,
                       "ratio_cost": a / avg_cost_bps if avg_cost_bps else 0.0})

    report = [
        "# Discovery D1.2 — time-of-day volatility timing & execution conditions",
        "",
        f"- FX7 M5 2020-2026; 288 5-min bins in NY time; dev=2020-2023, val=2024-2025, holdout=2026.",
        f"- Cost estimate: {args.spread_pips}+{args.slippage_pips} pips round trip, mean across pairs ~{avg_cost_bps:.2f} bps.",
        "",
        "## Seasonality forecast out of sample",
        "",
        f"- 288-bin abs-return profile correlation: dev vs val **{corr(dev, val):.3f}**, dev vs holdout **{corr(dev, hold):.3f}**",
        f"- MAE of dev-profile forecast vs constant: val {mae(dev, val):.3f} vs {mae([dev_const]*BINS, val):.3f} bps; "
        f"holdout {mae(dev, hold):.3f} vs {mae([dev_const]*BINS, hold):.3f} bps",
        f"- Dev profile min/max: {min(dev_valid):.2f}/{max(dev_valid):.2f} bps (ratio {max(dev_valid)/min(dev_valid):.1f}x); "
        f"quiet bins vs cost ratio: {min(dev_valid)/avg_cost_bps:.2f}x, peak: {max(dev_valid)/avg_cost_bps:.2f}x",
        f"- Dev profile quartiles: Q25={q25:.2f}, Q75={q75:.2f} bps; fraction of bins with abs return > cost: "
        f"{sum(1 for b in valid_bins if dev_abs[b] > avg_cost_bps)/len(valid_bins)*100:.1f}%",
        "",
        "## Hourly NY volatility / cost-to-move ratio (dev profile)",
        "",
        "| hour | mean abs 5m bps | mean range bps | avg volume | ratio to cost |",
        "|---:|---:|---:|---:|---:|",
    ]
    for h in hourly:
        report.append(f"| {h['hour']:02d} | {h['abs_bps']:.2f} | {h['range_bps']:.2f} "
                      f"| {h['volume']:.0f} | {h['ratio_cost']:.2f} |")
    report.extend(["", "## Directional rule test (non-overlapping 15m windows, net of cost)", "",
                   "Prior 15m return sign -> next 15m return; gross bps and net bps; high/low buckets from dev 5m profile.", "",
                   "| mode | bucket | period | n | gross bps | net bps | t |", "|---|---|---|---:|---:|---:|---:|"])
    for mode in ("momentum", "fade"):
        for bucket in ("high", "mid", "low", "all"):
            for per in ("dev", "val", "holdout"):
                d = rule.get((mode, bucket, per))
                if not d or d["n"] == 0:
                    continue
                n = d["n"]; mean_g = d["sum_mom"] / n
                cost = d["sum_cost"] / n
                sd = math.sqrt(max(0.0, d["sum2_mom"] / n - mean_g * mean_g))
                t = mean_g / (sd / math.sqrt(n)) if sd > 0 else 0.0
                report.append(f"| {mode} | {bucket} | {per} | {n} | {mean_g:.3f} | {mean_g - cost:.3f} | {t:.2f} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "hourly_profile.csv", hourly)
    print(f"Wrote {out_dir / 'report.md'}; profile corr dev-val={corr(dev,val):.3f}, dev-hold={corr(dev,hold):.3f}; "
          f"avg cost={avg_cost_bps:.2f}bps; Q25/75={q25:.2f}/{q75:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
