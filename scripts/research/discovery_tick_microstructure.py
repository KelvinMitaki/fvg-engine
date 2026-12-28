#!/usr/bin/env python3
"""Discovery D4.2 prototype — tick/event-time microstructure baseline.

Reads cached Dukascopy .bi5 raw files via dukascopy_ticks.iter_ticks. This is a
pipeline/method validation on whatever tick sample is currently downloaded;
do not treat a short sample as a validated edge.

Computes:
  - tick counts, spread distribution, inter-arrival stats
  - mid-price tick return ACF, sign ACF, variance ratios
  - N-tick bars (10/50/100 ticks) variance scaling
  - 1-second and 1-minute bar return ACF / variance ratios
  - hourly tick counts/spread

Usage:
  python3 scripts/research/discovery_tick_microstructure.py --symbol EURUSD \
      --start 2025-01-02 --end 2025-01-02
"""
from __future__ import annotations

import argparse
import datetime as dt
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import dukascopy_ticks as DT

try:
    from zoneinfo import ZoneInfo
    NY = ZoneInfo("America/New_York")
except Exception:
    NY = None


def corr_lag(vals, lag):
    n = len(vals)
    if n <= lag + 2:
        return 0.0
    m = sum(vals) / n
    var = sum((x - m) ** 2 for x in vals)
    if var <= 0:
        return 0.0
    return sum((vals[i] - m) * (vals[i - lag] - m) for i in range(lag, n)) / var


def variance_ratio_from_blocks(rets, h):
    """VR using non-overlapping h-length sums from a 1-period return list."""
    n = len(rets)
    if n < h * 5:
        return None
    blocks = [sum(rets[i:i + h]) for i in range(0, n - h + 1, h)]
    if len(blocks) < 5:
        return None
    v1 = statistics.pvariance(rets)
    vb = statistics.pvariance(blocks)
    return vb / (h * v1) if v1 > 0 else None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbol", default="EURUSD")
    ap.add_argument("--start", default="2025-01-02")
    ap.add_argument("--end", default="2025-01-02")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "discovery_tick_sample")
    args = ap.parse_args()
    sym = args.symbol.upper()
    start = dt.date.fromisoformat(args.start)
    end = dt.date.fromisoformat(args.end)
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    pip = 0.0001 if "JPY" not in sym else 0.01

    ticks = []
    for ts_ms, ask, bid, av, bv in DT.iter_ticks(sym, start, end):
        if ask <= 0 or bid <= 0 or ask < bid:
            continue
        ticks.append((ts_ms, bid, ask, av, bv, (bid + ask) / 2.0))
    if len(ticks) < 1000:
        print(f"too few ticks: {len(ticks)}; download Dukascopy sample first", file=sys.stderr)
        return 2

    n = len(ticks)
    spreads = [(t[2] - t[1]) / pip for t in ticks]
    inter = [ticks[i][0] - ticks[i - 1][0] for i in range(1, n) if ticks[i][0] >= ticks[i - 1][0]]
    mids = [t[5] for t in ticks]
    rets = [math.log(mids[i] / mids[i - 1]) for i in range(1, n) if mids[i - 1] > 0 and mids[i] > 0]
    signs = [1 if ticks[i][5] > ticks[i - 1][5] else (-1 if ticks[i][5] < ticks[i - 1][5] else 0)
             for i in range(1, n)]

    # Hourly stats (NY)
    hourly = defaultdict(lambda: {"n": 0, "spread": [], "first": None, "last": None})
    for t in ticks:
        ts, bid, ask, av, bv, mid = t
        d = dt.datetime.fromtimestamp(ts / 1000, tz=dt.timezone.utc)
        dny = d.astimezone(NY) if NY else d
        key = dny.strftime("%Y-%m-%d %H")
        h = hourly[key]
        h["n"] += 1
        h["spread"].append((ask - bid) / pip)
        if h["first"] is None:
            h["first"] = mid
        h["last"] = mid

    # N-tick bars (mid close every N ticks, non-overlapping)
    tickbar_rows = []
    base_tick_var = statistics.pvariance(rets) if len(rets) > 10 else 0.0
    for N in (1, 2, 5, 10, 25, 50, 100):
        closes = [mids[i] for i in range(N - 1, n, N)]
        br = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
        if len(br) < 10:
            continue
        vr = statistics.pvariance(br) / (N * base_tick_var) if base_tick_var > 0 else 0.0
        tickbar_rows.append({"N_ticks": N, "n_bars": len(br), "std_bps": statistics.stdev(br) * 1e4 if len(br) > 1 else 0.0,
                             "vr_vs_1tick": vr})

    # 1-second bars
    sec_map = {}
    for t in ticks:
        s = t[0] // 1000
        if s not in sec_map:
            sec_map[s] = [t[5], t[5], t[5], t[5]]  # o,h,l,c
        else:
            b = sec_map[s]
            b[1] = max(b[1], t[5]); b[2] = min(b[2], t[5]); b[3] = t[5]
    sec_keys = sorted(sec_map)
    sec_rets = []
    for i in range(1, len(sec_keys)):
        if sec_keys[i] - sec_keys[i - 1] == 1:
            c0 = sec_map[sec_keys[i - 1]][3]; c1 = sec_map[sec_keys[i]][3]
            if c0 > 0:
                sec_rets.append(math.log(c1 / c0))
    # 1-minute bars
    min_map = {}
    for t in ticks:
        m = t[0] // 60000
        min_map[m] = t[5]  # last mid in minute
    min_keys = sorted(min_map)
    min_rets = [math.log(min_map[min_keys[i]] / min_map[min_keys[i - 1]])
                for i in range(1, len(min_keys)) if min_map[min_keys[i - 1]] > 0]

    report = [
        f"# Discovery D4.2 prototype — tick/event-time baseline ({sym})",
        "",
        f"- Period: {args.start}..{args.end} (UTC; NY conversion {'on' if NY else 'fallback UTC'})",
        f"- Ticks: {n}; spread median {statistics.median(spreads):.3f} pips, p90 {sorted(spreads)[int(len(spreads)*0.9)]:.3f}, max {max(spreads):.2f}",
        f"- Tick price scale: 1e5 (5 digits) / 1e3 for JPY; volumes are Dukascopy quote volumes.",
        "- Sample is small; this validates the pipeline and produces first descriptive numbers only.",
        "",
        "## Tick arrival / quoting",
        "",
        f"- Inter-arrival ms: median {statistics.median(inter):.0f}, mean {statistics.mean(inter):.1f}, p90 {sorted(inter)[int(len(inter)*0.9)]:.0f}",
        f"- Mid tick returns: n={len(rets)}, std {statistics.stdev(rets)*1e4 if len(rets)>1 else 0:.3f} bps, zero-return fraction {sum(1 for r in rets if r==0)/len(rets)*100:.1f}%",
        f"- Tick return ACF lag1 {corr_lag(rets,1):.4f}, lag2 {corr_lag(rets,2):.4f}, lag5 {corr_lag(rets,5):.4f}, lag10 {corr_lag(rets,10):.4f}, lag50 {corr_lag(rets,50):.4f}",
        f"- Sign ACF lag1 {corr_lag(signs,1):.4f}, lag2 {corr_lag(signs,2):.4f}, lag5 {corr_lag(signs,5):.4f}, lag10 {corr_lag(signs,10):.4f}",
        "",
        "## Event-time N-tick bars",
        "",
        "| N ticks | bars | std bps | VR vs 1-tick |",
        "|---:|---:|---:|---:|",
    ]
    for r in tickbar_rows:
        report.append(f"| {r['N_ticks']} | {r['n_bars']} | {r['std_bps']:.3f} | {r['vr_vs_1tick']:.3f} |")
    report.extend(["", "## 1-second and 1-minute bars", "",
                   f"- 1s bars: {len(sec_rets)} returns; std {statistics.stdev(sec_rets)*1e4 if len(sec_rets)>1 else 0:.3f} bps; ACF1 {corr_lag(sec_rets,1):.4f}, ACF5 {corr_lag(sec_rets,5):.4f}",
                   f"- 1m bars: {len(min_rets)} returns; std {statistics.stdev(min_rets)*1e4 if len(min_rets)>1 else 0:.3f} bps; ACF1 {corr_lag(min_rets,1):.4f}, ACF5 {corr_lag(min_rets,5):.4f}",
                   "", "## Hourly summary (NY)", "",
                   "| NY hour | ticks | median spread pips |", "|---|---:|---:|"])
    for key in sorted(hourly):
        h = hourly[key]
        report.append(f"| {key} | {h['n']} | {statistics.median(h['spread']):.3f} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "tickbar_scale.csv", tickbar_rows)
    hourly_rows = [{"ny_hour": k, "ticks": v["n"],
                    "median_spread_pips": statistics.median(v["spread"]),
                    "first_mid": v["first"], "last_mid": v["last"]}
                   for k, v in sorted(hourly.items())]
    CM.write_csv(out_dir / "hourly_ticks.csv", hourly_rows)
    print(f"Wrote {out_dir / 'report.md'}; ticks={n}; median_spread={statistics.median(spreads):.3f}p; "
          f"ACF1_tick={corr_lag(rets,1):.4f}; ACF1_1s={corr_lag(sec_rets,1):.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
