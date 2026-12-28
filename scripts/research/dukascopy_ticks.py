#!/usr/bin/env python3
"""Dukascopy FX tick downloader / reader (stdlib only).

Cache URL pattern:
  https://datafeed.dukascopy.com/datafeed/{SYM}/{YYYY}/{MM0}/{DD}/{HH}h_ticks.bi5
where MM0 is zero-based month (00=Jan .. 11=Dec), files are hourly UTC.
Each .bi5 is LZMA-compressed records: >3I2f = (ms_in_hour, ask, bid, ask_vol, bid_vol).
Prices are integers scaled by 1e5 (EURUSD/GBPUSD/...) or 1e3 (JPY pairs).

Raw compressed files are cached under:
  data/research/ticks/dukascopy/raw/<SYM>/<YYYY>/<MM0>/<DD>/<HH>h_ticks.bi5

Usage:
  python3 scripts/research/dukascopy_ticks.py download --symbols EURUSD,GBPUSD \
      --start 2025-01-01 --end 2025-12-31 --workers 12
  python3 scripts/research/dukascopy_ticks.py stats --symbols EURUSD --start 2025-01-01 --end 2025-12-31
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import lzma
import struct
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

_RATE_LOCK = threading.Lock()
_NEXT_REQ_TIME = 0.0
MIN_REQUEST_INTERVAL = 0.25


def rate_limit_wait() -> None:
    global _NEXT_REQ_TIME
    with _RATE_LOCK:
        now = time.monotonic()
        wait = max(0.0, _NEXT_REQ_TIME - now)
        _NEXT_REQ_TIME = max(now, _NEXT_REQ_TIME) + MIN_REQUEST_INTERVAL
    if wait > 0:
        time.sleep(wait)

ROOT = Path(__file__).resolve().parent.parent.parent
RAW_ROOT = ROOT / "data/research/ticks/dukascopy/raw"
BASE_URL = "https://datafeed.dukascopy.com/datafeed"
PRICE_SCALE = {"USDJPY": 1e3, "EURJPY": 1e3, "GBPJPY": 1e3, "AUDJPY": 1e3,
               "NZDJPY": 1e3, "CADJPY": 1e3, "CHFJPY": 1e3}


def scale_for(sym: str) -> float:
    return PRICE_SCALE.get(sym.upper(), 1e5)


def raw_path(sym: str, t: dt.datetime) -> Path:
    # t is the hour-start UTC
    return (RAW_ROOT / sym / f"{t.year}" / f"{t.month - 1:02d}" /
            f"{t.day:02d}" / f"{t.hour:02d}h_ticks.bi5")


def url_for(sym: str, t: dt.datetime) -> str:
    return (f"{BASE_URL}/{sym}/{t.year}/{t.month - 1:02d}/"
            f"{t.day:02d}/{t.hour:02d}h_ticks.bi5")


def is_market_hour(t: dt.datetime) -> bool:
    # FX market: Sunday 21:00 UTC open .. Friday 21:00 UTC close (approx).
    wd = t.weekday()  # Mon=0..Sun=6
    if wd == 5:  # Saturday
        return False
    if wd == 6 and t.hour < 21:  # Sunday before open
        return False
    if wd == 4 and t.hour >= 21:  # Friday after close
        return False
    return True


def iter_hours(start: dt.date, end: dt.date):
    day = start
    while day <= end:
        base = dt.datetime(day.year, day.month, day.day, tzinfo=dt.timezone.utc)
        for h in range(24):
            t = base + dt.timedelta(hours=h)
            if is_market_hour(t):
                yield t
        day += dt.timedelta(days=1)


def fetch_one(sym: str, t: dt.datetime) -> tuple[str, dt.datetime, str]:
    path = raw_path(sym, t)
    if path.exists() and path.stat().st_size > 0:
        return sym, t, "cached"
    path.parent.mkdir(parents=True, exist_ok=True)
    url = url_for(sym, t)
    req = urllib.request.Request(url, headers={"User-Agent": "fvg-research/1.0"})
    last = "fail"
    for attempt in range(6):
        rate_limit_wait()
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = resp.read()
            if data:
                path.write_bytes(data)
                return sym, t, "ok"
            return sym, t, "empty"
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return sym, t, "404"
            if e.code in (429, 503):
                last = "429"
                time.sleep(8 + 6 * attempt)
                continue
            last = f"http{e.code}"
            time.sleep(2 + attempt)
        except Exception:
            last = "err"
            time.sleep(2 + attempt)
    return sym, t, last


def cmd_download(args) -> int:
    global MIN_REQUEST_INTERVAL
    MIN_REQUEST_INTERVAL = max(0.0, args.min_interval)
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    start = dt.date.fromisoformat(args.start)
    end = dt.date.fromisoformat(args.end)
    hours = list(iter_hours(start, end))
    total = len(symbols) * len(hours)
    print(f"download: {len(symbols)} symbols x {len(hours)} hours = {total} requests "
          f"(workers={args.workers})", flush=True)
    tasks = [(sym, t) for sym in symbols for t in hours]
    counts = {}
    t0 = time.time()
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as ex:
        futs = [ex.submit(fetch_one, sym, t) for sym, t in tasks]
        for fut in concurrent.futures.as_completed(futs):
            try:
                sym, t, status = fut.result()
            except Exception:
                status = "err"
                sym = "?"
            counts[status] = counts.get(status, 0) + 1
            done += 1
            if done % 500 == 0 or done == total:
                elapsed = time.time() - t0
                print(f"  {done}/{total} {elapsed:.1f}s {counts}", flush=True)
    print(f"done in {time.time() - t0:.1f}s counts={counts}")
    return 0


def load_hour_ticks(sym: str, t: dt.datetime):
    """Yield (ts_ms, ask, bid, ask_vol, bid_vol) for one hour."""
    p = raw_path(sym, t)
    if not p.exists() or p.stat().st_size == 0:
        return
    try:
        data = lzma.decompress(p.read_bytes(), format=lzma.FORMAT_AUTO)
    except Exception:
        return
    n = len(data) // 20
    base_ms = int(t.timestamp() * 1000)
    scale = scale_for(sym)
    for i in range(n):
        ms, ask_i, bid_i, av, bv = struct.unpack_from(">3I2f", data, i * 20)
        yield base_ms + ms, ask_i / scale, bid_i / scale, av, bv


def iter_ticks(sym: str, start: dt.date, end: dt.date):
    for t in iter_hours(start, end):
        yield from load_hour_ticks(sym, t)


def cmd_stats(args) -> int:
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    start = dt.date.fromisoformat(args.start)
    end = dt.date.fromisoformat(args.end)
    for sym in symbols:
        n = 0
        days = set()
        first = last = None
        spreads = []
        bad = 0
        for ts_ms, ask, bid, av, bv in iter_ticks(sym, start, end):
            n += 1
            if ask <= 0 or bid <= 0 or ask < bid:
                bad += 1
            if first is None:
                first = ts_ms
            last = ts_ms
            d = dt.datetime.fromtimestamp(ts_ms / 1000, tz=dt.timezone.utc).date()
            days.add(d)
            if len(spreads) < 200000:
                spreads.append((ask - bid) * (1e4 if "JPY" not in sym else 1e2))
        spreads.sort()
        med = spreads[len(spreads) // 2] if spreads else 0.0
        p90 = spreads[int(len(spreads) * 0.9)] if spreads else 0.0
        print(f"{sym}: ticks={n} days={len(days)} first={first} last={last} "
              f"bad={bad} spread_median_pips={med:.2f} p90={p90:.2f}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("download", "stats"):
        p = sub.add_parser(name)
        p.add_argument("--symbols", default="EURUSD,GBPUSD")
        p.add_argument("--start", default="2025-01-01")
        p.add_argument("--end", default="2025-12-31")
        if name == "download":
            p.add_argument("--workers", type=int, default=2)
            p.add_argument("--min-interval", type=float, default=0.25)
    args = ap.parse_args()
    if args.cmd == "download":
        return cmd_download(args)
    if args.cmd == "stats":
        return cmd_stats(args)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
