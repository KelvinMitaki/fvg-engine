#!/usr/bin/env python3
"""Discovery D4.2 — multi-day tick persistence on MT5 tick sample.

Reads MT5 tick CSVs exported by ResearchTickExport.mq5
(ts_server_ms,bid,ask,last,volume,flags), groups overlapping ticks by NY day,
and computes per-day and pooled statistics:
  spread, tick-mid ACF, sign ACF, N-tick variance ratios, 1s/1m ACF.

Usage:
  python3 scripts/research/discovery_tick_persistence.py --symbols EURUSD,GBPUSD
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

MS_DAY = 86400_000
MS_MIN = 60_000


def last_sunday(year: int, month: int) -> dt.date:
    d = dt.date(year, month, 28)
    while d.month == month:
        d += dt.timedelta(days=1)
    d -= dt.timedelta(days=1)
    while d.weekday() != 6:
        d -= dt.timedelta(days=1)
    return d


def nth_sunday(year: int, month: int, n: int) -> dt.date:
    d = dt.date(year, month, 1)
    while d.weekday() != 6:
        d += dt.timedelta(days=1)
    return d + dt.timedelta(days=7 * (n - 1))


def offsets_for_date(d: dt.date) -> tuple[int, int]:
    """Return (server UTC offset minutes, NY UTC offset minutes) for a date."""
    # EU DST: last Sunday March - last Sunday October
    eu_start = last_sunday(d.year, 3)
    eu_end = last_sunday(d.year, 10)
    srv = 180 if eu_start <= d < eu_end else 120
    # US DST: 2nd Sunday March - 1st Sunday November
    us_start = nth_sunday(d.year, 3, 2)
    us_end = nth_sunday(d.year, 11, 1)
    ny = -240 if us_start <= d < us_end else -300
    return srv, ny


def acf(vals: list[float], lag: int) -> float:
    n = len(vals)
    if n <= lag + 2:
        return 0.0
    m = sum(vals) / n
    var = sum((x - m) ** 2 for x in vals)
    if var <= 0:
        return 0.0
    return sum((vals[i] - m) * (vals[i - lag] - m) for i in range(lag, n)) / var


def vr_n_tick(mids: list[float], rets: list[float], n_ticks: int):
    if len(mids) < n_ticks * 10 or len(rets) < 10:
        return None
    closes = mids[::n_ticks]
    br = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes)) if closes[i - 1] > 0]
    if len(br) < 10:
        return None
    v1 = statistics.pvariance(rets)
    vb = statistics.pvariance(br)
    return vb / (n_ticks * v1) if v1 > 0 else None


def day_stats(day_key: int, ticks: list[tuple[int, float, float]], pip: float):
    """ticks: (ny_ms, bid, ask)."""
    if not ticks:
        return None
    mids = []
    spreads = []
    for ts, bid, ask in ticks:
        if bid <= 0 or ask <= 0 or ask < bid:
            continue
        mids.append((bid + ask) / 2.0)
        spreads.append((ask - bid) / pip)
    if len(mids) < 200:
        return None
    rets = [math.log(mids[i] / mids[i - 1]) for i in range(1, len(mids)) if mids[i - 1] > 0 and mids[i] > 0]
    signs = [1 if mids[i] > mids[i - 1] else (-1 if mids[i] < mids[i - 1] else 0)
             for i in range(1, len(mids))]
    # 1s bars
    sec = {}
    for (ts, _, _), mid in zip(ticks, mids):
        s = ts // 1000
        sec[s] = mid
    skeys = sorted(sec)
    srets = []
    for i in range(1, len(skeys)):
        if skeys[i] - skeys[i - 1] == 1 and sec[skeys[i - 1]] > 0:
            srets.append(math.log(sec[skeys[i]] / sec[skeys[i - 1]]))
    # 1m bars
    mins = {}
    for (ts, _, _), mid in zip(ticks, mids):
        mins[ts // 60000] = mid
    mkeys = sorted(mins)
    mrets = [math.log(mins[mkeys[i]] / mins[mkeys[i - 1]])
             for i in range(1, len(mkeys)) if mins[mkeys[i - 1]] > 0]
    return {
        "day": day_key,
        "n_ticks": len(mids),
        "median_spread": statistics.median(spreads),
        "p90_spread": sorted(spreads)[int(len(spreads) * 0.9)],
        "tick_acf1": acf(rets, 1),
        "tick_acf2": acf(rets, 2),
        "sign_acf1": acf(signs, 1),
        "vr10": vr_n_tick(mids, rets, 10),
        "vr50": vr_n_tick(mids, rets, 50),
        "vr100": vr_n_tick(mids, rets, 100),
        "s_acf1": acf(srets, 1),
        "m_acf1": acf(mrets, 1),
        "n_sec": len(srets),
        "n_min": len(mrets),
    }


def process_symbol(path: Path, pip: float, out_rows: list[dict]):
    day_buf = defaultdict(list)
    with path.open(newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        next(r, None)
        for row in r:
            try:
                ts = int(row[0])
                bid = float(row[1])
                ask = float(row[2])
            except (ValueError, IndexError):
                continue
            # server wall-clock date from ms
            srv_day_ord = ts // MS_DAY
            srv_date = dt.date(1970, 1, 1) + dt.timedelta(days=srv_day_ord)
            srv_off, ny_off = offsets_for_date(srv_date)
            ny_ms = ts + (ny_off - srv_off) * 60000
            ny_day = ny_ms // MS_DAY
            day_buf[ny_day].append((ny_ms, bid, ask))
    for d in sorted(day_buf):
        key = int((dt.date(1970, 1, 1) + dt.timedelta(days=d)).strftime("%Y%m%d"))
        st = day_stats(key, day_buf[d], pip)
        if st:
            st["symbol"] = path.name
            out_rows.append(st)
    return len(day_buf)


def summ(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return 0.0, 0.0, 0.0
    return sum(vals) / len(vals), statistics.median(vals), sum(1 for v in vals if v > 0) / len(vals) * 100


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="EURUSD,GBPUSD")
    ap.add_argument("--ticks-dir", type=Path, default=CM.OUT_ROOT / "ticks/mt5")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "discovery_tick_persistence")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    for sym in syms:
        p = args.ticks_dir / f"mt5_ticks_{sym}.csv"
        if not p.exists():
            print(f"[skip] missing {p}", file=sys.stderr)
            continue
        pip = 0.0001 if "JPY" not in sym else 0.01
        nd = process_symbol(p, pip, rows)
        print(f"[{sym}] days={nd} file={p.name}", flush=True)

    report = ["# Discovery D4.2 — multi-day tick persistence (MT5 ticks)", "",
              f"- Files: {', '.join(str(args.ticks_dir / ('mt5_ticks_' + s + '.csv')) for s in syms)}",
              "- Per-NY-day statistics; MT5 tick CSV exported 2026-10-05..2026-10-16 (server).",
              "- Tick data are broker demo quotes (bid/ask), not exchange L2.", "",
              "## Per-day statistics", "",
              "| symbol | NY day | ticks | med spread p | tick ACF1 | tick ACF2 | sign ACF1 | VR10 | VR50 | 1s ACF1 | 1m ACF1 |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for r in rows:
        report.append(f"| {r['symbol']} | {r['day']} | {r['n_ticks']} | {r['median_spread']:.2f} "
                      f"| {r['tick_acf1']:.4f} | {r['tick_acf2']:.4f} | {r['sign_acf1']:.4f} "
                      f"| {r['vr10'] if r['vr10'] is not None else float('nan'):.2f} "
                      f"| {r['vr50'] if r['vr50'] is not None else float('nan'):.2f} "
                      f"| {r['s_acf1']:.4f} | {r['m_acf1']:.4f} |")
    report.extend(["", "## Across-day summary", "",
                   "| symbol | metric | mean | median | % days > 0 | days |",
                   "|---|---|---:|---:|---:|---:|"])
    for sym in syms:
        sub = [r for r in rows if r["symbol"].endswith(f"_{sym}.csv")]
        for key in ("tick_acf1", "tick_acf2", "sign_acf1", "vr10", "vr50", "vr100", "s_acf1", "m_acf1"):
            vals = [r[key] for r in sub if r[key] is not None]
            if not vals:
                continue
            mean, med, pct = summ(vals)
            report.append(f"| {sym} | {key} | {mean:.4f} | {med:.4f} | {pct:.1f}% | {len(vals)} |")
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "daily_stats.csv", rows)
    print(f"Wrote {out_dir / 'report.md'}, daily_stats.csv; days={len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
