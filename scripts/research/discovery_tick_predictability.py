#!/usr/bin/env python3
"""Discovery D4.2b — spread-adjusted tick momentum predictability (HistData).

At sampled tick indices (step ticks), compute past k-tick mid return sign and
measure the next H-tick mid return in that direction:
    gross_bps = sign(mid[i]/mid[i-k]-1) * (mid[i+H]/mid[i]-1) * 1e4
    net_bps   = gross_bps - spread_bps_at_entry  (full round-trip spread approx)

If |gross| does not exceed spread, the tick ACF/VR persistence is not tradable
at retail bid/ask costs. Uses HistData monthly tick zips.

Usage:
  python3 scripts/research/discovery_tick_predictability.py --symbols EURUSD,GBPUSD \
      --months 2025-09,2025-10,2025-11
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
import histdata_ticks as HD

MS_DAY = 86_400_000


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="EURUSD,GBPUSD")
    ap.add_argument("--months", default="2025-09,2025-10,2025-11")
    ap.add_argument("--k", type=int, default=10)
    ap.add_argument("--horizons", default="10,50,100")
    ap.add_argument("--step", type=int, default=50)
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "discovery_tick_predict")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    months = [m.strip() for m in args.months.split(",") if m.strip()]
    hs = [int(x) for x in args.horizons.split(",") if x.strip()]

    # sample stats: (sym,h) -> list of gross_bps, spread_bps, sign, forward
    gross = defaultdict(list)
    spreads = defaultdict(list)
    signs = defaultdict(list)
    n_samples = defaultdict(int)
    for sym in syms:
        pip = 0.01 if "JPY" in sym else 0.0001
        for ym in months:
            if not HD.zip_path(sym, ym).exists():
                continue
            # stream days
            day_mids = []
            day_ts = []
            day_sp = []
            cur_day = None

            def process_day(ts_list, mids, sps):
                n = len(mids)
                if n < args.k + max(hs) + 2:
                    return
                i = args.k
                while i + max(hs) < n:
                    if mids[i] > 0 and mids[i - args.k] > 0:
                        past = mids[i] / mids[i - args.k] - 1.0
                        sgn = 1 if past > 0 else (-1 if past < 0 else 0)
                        if sgn != 0:
                            sp_bps = (sps[i] / mids[i]) * 1e4 if mids[i] > 0 else 0.0
                            for h in hs:
                                if i + h < n and mids[i + h] > 0:
                                    fwd = (mids[i + h] / mids[i] - 1.0) * 1e4
                                    gross[(sym, h)].append(sgn * fwd)
                                    spreads[(sym, h)].append(sp_bps)
                    i += args.step
                n_samples[(sym, "days")] += 1

            for ts_ms, bid, ask in HD.iter_ticks(sym, ym):
                if bid <= 0 or ask <= 0 or ask < bid:
                    continue
                d = ts_ms // MS_DAY
                if cur_day is None:
                    cur_day = d
                if d != cur_day:
                    process_day(day_ts, day_mids, day_sp)
                    day_ts, day_mids, day_sp = [], [], []
                    cur_day = d
                day_ts.append(ts_ms)
                day_mids.append((bid + ask) / 2.0)
                day_sp.append(ask - bid)
            if day_mids:
                process_day(day_ts, day_mids, day_sp)
            print(f"[{sym} {ym}] days={n_samples[(sym, 'days')]}", flush=True)

    report = ["# Discovery D4.2b — tick momentum gross vs spread (HistData)",
              "",
              f"- Sample: {', '.join(syms)}; months: {', '.join(months)}; k={args.k} ticks; step={args.step} ticks",
              "- gross_bps = sign(past k-tick mid return) × next H-tick mid return (bps).",
              "- spread_bps = entry bid-ask spread in bps; net_bps ≈ gross_bps − spread_bps (round-trip approx).",
              "- No volume/order-flow sizing here; quote ticks only.",
              "",
              "| symbol | H ticks | n | gross bps | t | win% | mean spread bps | net bps |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    summary_rows = []
    for sym in syms:
        for h in hs:
            vals = gross.get((sym, h), [])
            spr = spreads.get((sym, h), [])
            if not vals:
                continue
            m = statistics.mean(vals)
            sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
            t = m / (sd / math.sqrt(len(vals))) if sd > 0 else 0.0
            win = sum(1 for x in vals if x > 0) / len(vals) * 100
            ms = statistics.mean(spr)
            row = {"symbol": sym, "H": h, "n": len(vals), "gross_bps": m, "t": t,
                   "win_pct": win, "spread_bps": ms, "net_bps": m - ms}
            summary_rows.append(row)
            report.append(f"| {sym} | {h} | {len(vals)} | {m:.4f} | {t:.2f} | {win:.1f}% "
                          f"| {ms:.3f} | {m - ms:.4f} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "summary.csv", summary_rows)
    print(f"Wrote {out_dir / 'report.md'}, summary.csv")
    for r in summary_rows:
        print(f"{r['symbol']} H={r['H']}: n={r['n']} gross={r['gross_bps']:.4f}bps "
              f"spread={r['spread_bps']:.3f}bps net={r['net_bps']:.4f}bps t={r['t']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
