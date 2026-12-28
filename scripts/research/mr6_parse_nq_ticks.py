#!/usr/bin/env python3
"""Parse tickstream free NQ trades preview (Feb-Mar 2025) into 1m bars.

Input: data/research/mr6/nq_preview/nq-ticks-free-preview-2mo.csv.zst
CSV header: ts,price,size,side (ts microseconds UTC; side 1 buy, -1 sell, 0 unknown)

Output: data/research/mr6/nq_preview/nq_1m.csv with OHLC, volume, trade count,
buy/sell/unknown volume, buy/sell counts, large-trade (size>=10) buy/sell volume,
max trade size, within-minute realized variance from trade price changes.

Also prints basic data-quality stats (monotonicity, side unknown fraction,
trade-size distribution, minute coverage/gaps).
"""
from __future__ import annotations

import csv
import math
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[2]
ZST = ROOT / "data/research/mr6/nq_preview/nq-ticks-free-preview-2mo.csv.zst"
OUT = ROOT / "data/research/mr6/nq_preview/nq_1m.csv"
NY = ZoneInfo("America/New_York")


def main() -> int:
    t0 = time.time()
    proc = subprocess.Popen(["zstd", "-dc", str(ZST)], stdout=subprocess.PIPE,
                            text=True, bufsize=1 << 20)
    r = proc.stdout
    header = r.readline()
    bars = {}
    prev_price = None
    prev_ts = None
    n = 0
    ooo = 0
    n_unknown_side = 0
    vol_unknown = 0
    n_buy = n_sell = 0
    vol_buy = vol_sell = 0
    size_hist = {}
    large_threshold = 10
    for line in r:
        parts = line.rstrip("\n").split(",")
        if len(parts) < 4:
            continue
        try:
            ts = int(parts[0])
            price = float(parts[1])
            size = int(parts[2])
            side = int(parts[3])
        except Exception:
            continue
        if price <= 0 or size <= 0:
            continue
        n += 1
        if prev_ts is not None and ts < prev_ts:
            ooo += 1
        prev_ts = ts
        if side == 1:
            n_buy += 1
            vol_buy += size
        elif side == -1:
            n_sell += 1
            vol_sell += size
        elif side == 0:
            n_unknown_side += 1
            vol_unknown += size
        size_hist[size] = size_hist.get(size, 0) + 1
        bucket = ts // 60_000_000
        b = bars.get(bucket)
        if b is None:
            # [first, last, high, low, volume, count, buy_vol, sell_vol, unk_vol,
            #  buy_cnt, sell_cnt, large_buy, large_sell, max_size, sum_sq_diff]
            b = [price, price, price, price, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0.0]
            bars[bucket] = b
        if price > b[2]:
            b[2] = price
        if price < b[3]:
            b[3] = price
        b[1] = price
        b[4] += size
        b[5] += 1
        if side == 1:
            b[6] += size
            b[9] += 1
            if size >= large_threshold:
                b[11] += size
        elif side == -1:
            b[7] += size
            b[10] += 1
            if size >= large_threshold:
                b[12] += size
        else:
            b[8] += size
        if size > b[13]:
            b[13] = size
        if prev_price is not None:
            d = price - prev_price
            b[14] += d * d
        prev_price = price
        if n % 2_000_000 == 0:
            print(f"parsed {n} lines elapsed={time.time()-t0:.1f}s minutes={len(bars)}",
                  flush=True)
    proc.wait()
    print(f"total trades={n} minutes={len(bars)} out_of_order={ooo} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    # write sorted CSV
    keys = sorted(bars)
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["minute_utc", "ts_utc", "day_ny", "min_ny",
                    "open", "high", "low", "close", "volume", "trades",
                    "buy_vol", "sell_vol", "unknown_vol", "buy_trades",
                    "sell_trades", "large_buy_vol", "large_sell_vol",
                    "max_trade_size", "rv_points"])
        for k in keys:
            b = bars[k]
            dt = datetime.fromtimestamp(k * 60, tz=timezone.utc).astimezone(NY)
            w.writerow([
                k, int(k * 60), int(dt.strftime("%Y%m%d")),
                dt.hour * 60 + dt.minute,
                f"{b[0]:.6f}", f"{b[2]:.6f}", f"{b[3]:.6f}", f"{b[1]:.6f}",
                int(b[4]), int(b[5]), int(b[6]), int(b[7]), int(b[8]),
                int(b[9]), int(b[10]), int(b[11]), int(b[12]), int(b[13]),
                f"{math.sqrt(max(0.0, b[14])):.6f}",
            ])
    elapsed_min = (keys[-1] - keys[0] + 1) if keys else 0
    print(f"span_minutes={elapsed_min} observed_minutes={len(keys)} "
          f"coverage={len(keys)/elapsed_min if elapsed_min else 0:.3f}")
    tot_vol = vol_buy + vol_sell + vol_unknown
    print(f"side: buy_trades={n_buy} sell_trades={n_sell} unknown_trades={n_unknown_side} "
          f"unknown_frac_trades={n_unknown_side/n if n else 0:.4f} "
          f"unknown_frac_vol={vol_unknown/tot_vol if tot_vol else 0:.4f}")
    top = sorted(size_hist.items(), key=lambda kv: kv[1], reverse=True)[:15]
    print("size hist top:", top, "large_threshold", large_threshold,
          "large_trades_frac", sum(v for k, v in size_hist.items() if k >= large_threshold) / n)
    print(f"wrote {OUT} ({time.time()-t0:.1f}s total)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
