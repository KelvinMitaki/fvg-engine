#!/usr/bin/env python3
"""Discovery D4.2 — multi-day persistence on HistData FX tick zips.

Processes monthly HistData tick zips (EURUSD/GBPUSD Sep-Nov 2025) day by day
using the same per-day statistics as the MT5 tick persistence check.

HistData timestamps are local NY market clock in the file (see HistData FAQ;
no-DST caveat to verify before session-level analysis); here we group by the
file date/time day for day-level persistence checks.

Usage:
  python3 scripts/research/discovery_tick_histdata.py --symbols EURUSD,GBPUSD \
      --months 2025-09,2025-10,2025-11
"""
from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import histdata_ticks as HD
from discovery_tick_persistence import day_stats, summ

MS_DAY = 86_400_000


def process_month(sym: str, ym: str, rows: list[dict]):
    pip = 0.01 if "JPY" in sym else 0.0001
    day_buf = defaultdict(list)
    cur_day = None
    cur_list = []
    for ts_ms, bid, ask in HD.iter_ticks(sym, ym):
        d = ts_ms // MS_DAY
        if cur_day is None:
            cur_day = d
        if d != cur_day:
            day_buf[cur_day] = cur_list
            cur_list = []
            cur_day = d
        cur_list.append((ts_ms, bid, ask))
    if cur_day is not None:
        day_buf[cur_day] = cur_list
    for d, ticks in day_buf.items():
        key = int((dt.date(1970, 1, 1) + dt.timedelta(days=d)).strftime("%Y%m%d"))
        st = day_stats(key, ticks, pip)
        if st:
            st["symbol"] = sym
            st["month"] = ym
            rows.append(st)
    return len(day_buf)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="EURUSD,GBPUSD")
    ap.add_argument("--months", default="2025-09,2025-10,2025-11")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "discovery_tick_histdata")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    months = [m.strip() for m in args.months.split(",") if m.strip()]
    rows = []
    for sym in syms:
        for ym in months:
            p = HD.zip_path(sym, ym)
            if not p.exists():
                print(f"[skip] missing {p}", file=sys.stderr)
                continue
            nd = process_month(sym, ym, rows)
            print(f"[{sym} {ym}] days={nd}", flush=True)

    report = ["# Discovery D4.2 — HistData multi-day tick persistence", "",
              f"- Symbols: {', '.join(syms)}; months: {', '.join(months)}",
              "- HistData time-phase: file local NY market clock (no-DST caveat); day-level grouping.",
              "- Metrics computed per day from quote ticks (bid/ask); spread in pips.", "",
              "## Per-day statistics", "",
              "| symbol | NY day | ticks | med spread p | tick ACF1 | tick ACF2 | sign ACF1 | VR10 | VR50 | VR100 | 1s ACF1 | 1m ACF1 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        def fmtv(v, nd=3):
            return f"{v:.{nd}f}" if v is not None else "-"
        report.append(
            f"| {r['symbol']} | {r['day']} | {r['n_ticks']} | {r['median_spread']:.2f} "
            f"| {r['tick_acf1']:.4f} | {r['tick_acf2']:.4f} | {r['sign_acf1']:.4f} "
            f"| {fmtv(r['vr10'],2)} | {fmtv(r['vr50'],2)} | {fmtv(r['vr100'],2)} "
            f"| {r['s_acf1']:.4f} | {r['m_acf1']:.4f} |")
    report.extend(["", "## Across-day summary by symbol and month", "",
                   "| symbol | month | metric | mean | median | % days > 0 | days |",
                   "|---|---|---|---:|---:|---:|---:|"])
    groups = [(sym, ym) for sym in syms for ym in months]
    for sym, ym in groups:
        sub = [r for r in rows if r["symbol"] == sym and r["month"] == ym]
        if not sub:
            continue
        for key in ("median_spread", "tick_acf1", "tick_acf2", "sign_acf1",
                    "vr10", "vr50", "vr100", "s_acf1", "m_acf1"):
            vals = [r[key] for r in sub if r[key] is not None]
            if not vals:
                continue
            mean, med, pct = summ(vals)
            report.append(f"| {sym} | {ym} | {key} | {mean:.4f} | {med:.4f} | {pct:.1f}% | {len(vals)} |")
    # overall by symbol
    report.extend(["", "## Overall by symbol (all months)", "",
                   "| symbol | metric | mean | median | % days > 0 | days |",
                   "|---|---|---:|---:|---:|---:|"])
    for sym in syms:
        sub = [r for r in rows if r["symbol"] == sym]
        if not sub:
            continue
        for key in ("median_spread", "tick_acf1", "tick_acf2", "sign_acf1",
                    "vr10", "vr50", "vr100", "s_acf1", "m_acf1"):
            vals = [r[key] for r in sub if r[key] is not None]
            if not vals:
                continue
            mean, med, pct = summ(vals)
            report.append(f"| {sym} | {key} | {mean:.4f} | {med:.4f} | {pct:.1f}% | {len(vals)} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "daily_stats.csv", rows)
    print(f"Wrote {out_dir / 'report.md'}, daily_stats.csv; days={len(rows)}")
    for sym in syms:
        sub = [r for r in rows if r["symbol"] == sym]
        if sub:
            print(f"{sym}: days={len(sub)} ticks_mean={sum(r['n_ticks'] for r in sub)/len(sub):.0f} "
                  f"spread_med={sum(r['median_spread'] for r in sub)/len(sub):.2f}p "
                  f"tickACF1={sum(r['tick_acf1'] for r in sub)/len(sub):.4f} "
                  f"signACF1={sum(r['sign_acf1'] for r in sub)/len(sub):.4f} "
                  f"VR10={sum(r['vr10'] for r in sub if r['vr10'] is not None)/max(1,len([r for r in sub if r['vr10'] is not None])):.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
