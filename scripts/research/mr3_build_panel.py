#!/usr/bin/env python3
"""MR-3 data prep — complete 15-minute trading-time panel from FX7 M1 bars.

Builds intervals requiring all 15 consecutive one-minute bars in a 15m bucket,
using NY time. Unlike MR-1's HAR panel (which dropped Monday because previous
NY day was a short Sunday session), this panel concatenates all available
15m intervals in chronological/trading time, carrying the previous close across
day/session boundaries. Overnight/weekend gaps appear as the next interval's
return (event/trading-time convention) instead of being removed.

Output fields per interval:
  symbol, day (YYYYMMDD NY), minute (0-1425), ret1 (bps, last 1m bar),
  rv1 (bps, mean |1m return| inside interval), ret15 (bps, interval return),
  rv15 (bps, sqrt(sum 1m squared returns)).

Usage:
  python3 scripts/research/mr3_build_panel.py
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


def build_symbol(sym: str):
    path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
    bars = CM.load_intraday_bars(path)
    by_day = defaultdict(list)
    for day, minute, o, h, l, c, vol in bars:
        by_day[day].append((minute, c))
    del bars
    rows = []
    prev_close = None
    for day in sorted(by_day):
        raw = sorted(by_day[day])
        buckets = defaultdict(list)
        for minute, c in raw:
            buckets[minute // 15].append((minute, c))
        for bi in sorted(buckets):
            bs = buckets[bi]
            if len(bs) != 15:
                continue
            if bs[0][0] != bi * 15 or any(bs[j][0] - bs[j - 1][0] != 1 for j in range(1, 15)):
                continue
            if prev_close is None:
                prev_close = bs[-1][1]
                continue
            prev = prev_close
            r1 = []
            for m, c in bs:
                if prev > 0 and c > 0:
                    r1.append(math.log(c / prev))
                else:
                    r1.append(0.0)
                prev = c
            rv15 = math.sqrt(sum(x * x for x in r1)) * 1e4
            ret15 = sum(r1) * 1e4
            rv1 = sum(abs(x) for x in r1) / 15.0 * 1e4
            ret1 = r1[-1] * 1e4
            rows.append((day, bi * 15, ret1, rv1, ret15, rv15))
            prev_close = bs[-1][1]
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--out", type=Path,
                    default=CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    total = 0
    with gzip.open(args.out, "wt", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["symbol", "day", "minute", "ret1", "rv1", "ret15", "rv15"])
        for sym in symbols:
            rows = build_symbol(sym)
            for r in rows:
                w.writerow((sym,) + r)
            total += len(rows)
            print(f"[{sym}] intervals={len(rows)} elapsed={time.time()-t0:.1f}s", flush=True)
    print(f"Wrote {args.out} total_rows={total} elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
