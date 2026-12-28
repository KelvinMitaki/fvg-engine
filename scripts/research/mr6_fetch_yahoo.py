#!/usr/bin/env python3
"""MR-6 data fetch — exchange-traded futures bars from Yahoo Finance chart API.

Downloads CME/COMEX/NYMEX/ICE-style front-month continuous futures proxies:
  ES=F (E-mini S&P 500), NQ=F (E-mini Nasdaq 100), YM=F (E-mini Dow),
  GC=F (Gold), SI=F (Silver), CL=F (WTI Crude), 6E=F (Euro FX futures).

Intervals: 1d range=10y (long history), 60m range=730d (2 years),
5m range=60d (recent microstructure/range comparison).
Saves CSV per symbol/interval under data/research/mr6/futures_yahoo/.

Yahoo data are delayed/aggregated vendor bars (not exchange order-book / trade
tape); see MR-6 note for data limitations.

Usage:
  python3 scripts/research/mr6_fetch_yahoo.py
"""
from __future__ import annotations

import csv
import json
import sys
import time
import urllib.request
from pathlib import Path

OUT_DIR = Path(__file__).resolve().parents[2] / "data/research/mr6/futures_yahoo"
SYMBOLS = ["ES=F", "NQ=F", "YM=F", "GC=F", "SI=F", "CL=F", "6E=F"]
INTERVALS = [("1d", "10y"), ("60m", "730d"), ("5m", "60d")]


def fetch(symbol, interval, rng):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
           f"?interval={interval}&range={rng}&includePrePost=true")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for sym in SYMBOLS:
        for interval, rng in INTERVALS:
            t0 = time.time()
            data = fetch(sym, interval, rng)
            res = data["chart"]["result"][0]
            ts = res.get("timestamp") or []
            q = res["indicators"]["quote"][0]
            out = OUT_DIR / f"{sym.replace('=','_')}_{interval}.csv"
            n = 0
            with out.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["symbol", "interval", "ts_utc", "open", "high", "low",
                            "close", "volume"])
                for i, t in enumerate(ts):
                    o = q["open"][i]; h = q["high"][i]; l = q["low"][i]
                    c = q["close"][i]; v = q["volume"][i]
                    if o is None or h is None or l is None or c is None:
                        continue
                    w.writerow([sym, interval, t,
                                f"{o:.6f}", f"{h:.6f}", f"{l:.6f}", f"{c:.6f}",
                                "" if v is None else int(v)])
                    n += 1
            print(f"{sym} {interval} {rng}: bars={n} -> {out.name} ({time.time()-t0:.1f}s)",
                  flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
