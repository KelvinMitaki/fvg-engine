#!/usr/bin/env python3
"""HistData.com free monthly FX tick downloader/reader (stdlib only).

HistData generic ASCII tick CSV format (inside monthly zip):
  YYYYMMDD HHMMSSmmm,bid,ask,0
No header; timestamps are HistData local clock (NY market clock with their
documented no-DST caveat — verify before session analysis).

Download uses the free download page token flow:
  GET  /download-free-forex-historical-data/?/ascii/tick-data-quotes/<pair>/<year>/<month>
  POST /get.php  (tk, date, datemonth, platform=ASCII, timeframe=T, fxpair)

Usage:
  python3 scripts/research/histdata_ticks.py download --symbols EURUSD,GBPUSD \
      --months 2025-09,2025-10,2025-11
  python3 scripts/research/histdata_ticks.py stats --symbols EURUSD --months 2025-09
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import http.cookiejar
import io
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "data/research/ticks/histdata"
BASE = "https://www.histdata.com"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) fvg-research/1.0"


def zip_path(sym: str, ym: str) -> Path:
    return OUT_DIR / f"HISTDATA_{sym.upper()}_T_{ym.replace('-', '')}.zip"


def download_month(sym: str, ym: str, force: bool = False) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    dst = zip_path(sym, ym)
    if dst.exists() and dst.stat().st_size > 100_000 and not force:
        return dst
    year, month = ym.split("-")
    pair = sym.lower()
    page = f"{BASE}/download-free-forex-historical-data/?/ascii/tick-data-quotes/{pair}/{year}/{int(month)}"
    cj = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(cj))
    req = urllib.request.Request(page, headers={"User-Agent": UA})
    html = opener.open(req, timeout=40).read().decode("utf-8", "ignore")
    m = re.search(r'name="tk"[^>]*value="([^"]+)"', html)
    if not m:
        raise RuntimeError(f"token not found for {sym} {ym} (page len {len(html)})")
    tk = m.group(1)
    form = urllib.parse.urlencode({
        "tk": tk, "date": year, "datemonth": f"{year}{int(month):02d}",
        "platform": "ASCII", "timeframe": "T", "fxpair": sym.upper(),
    }).encode()
    req2 = urllib.request.Request(
        f"{BASE}/get.php", data=form,
        headers={"User-Agent": UA, "Referer": page,
                 "Content-Type": "application/x-www-form-urlencoded"})
    body = opener.open(req2, timeout=120).read()
    if not body.startswith(b"PK"):
        raise RuntimeError(f"download did not return zip for {sym} {ym}: {body[:80]!r}")
    tmp = dst.with_suffix(".tmp")
    tmp.write_bytes(body)
    tmp.replace(dst)
    print(f"[down] {sym} {ym}: {len(body)/1e6:.1f} MB -> {dst.name}", flush=True)
    return dst


def iter_ticks(sym: str, ym: str):
    p = zip_path(sym, ym)
    if not p.exists():
        raise FileNotFoundError(p)
    with zipfile.ZipFile(p) as zf:
        member = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(member) as raw:
            text = io.TextIOWrapper(raw, encoding="ascii", errors="ignore", newline="")
            for line in text:
                # manual parse faster than csv for ~2M rows
                line = line.strip()
                if not line:
                    continue
                try:
                    a, b, c, _ = line.split(",")
                    ds, ts = a.split(" ")
                    frac = int(ts[6:9])
                    sec = int(ts[0:2]) * 3600 + int(ts[2:4]) * 60 + int(ts[4:6])
                    day = dt.date(int(ds[0:4]), int(ds[4:6]), int(ds[6:8])).toordinal()
                    ts_ms = day * 86_400_000 + sec * 1000 + frac
                    yield ts_ms, float(b), float(c)
                except (ValueError, IndexError):
                    continue


def cmd_download(args) -> int:
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    months = [m.strip() for m in args.months.split(",") if m.strip()]
    for sym in symbols:
        for ym in months:
            try:
                download_month(sym, ym, args.force)
            except Exception as e:
                print(f"[fail] {sym} {ym}: {e}", file=sys.stderr)
    return 0


def cmd_stats(args) -> int:
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    months = [m.strip() for m in args.months.split(",") if m.strip()]
    for sym in symbols:
        pip = 0.01 if "JPY" in sym else 0.0001
        for ym in months:
            n = 0
            bids = asks = 0.0
            sp = []
            first = last = None
            for ts_ms, bid, ask in iter_ticks(sym, ym):
                if first is None:
                    first = ts_ms
                last = ts_ms
                if bid <= 0 or ask <= 0 or ask < bid:
                    continue
                n += 1
                sp.append((ask - bid) / pip)
            sp.sort()
            med = sp[len(sp) // 2] if sp else 0.0
            p90 = sp[int(len(sp) * 0.9)] if sp else 0.0
            print(f"{sym} {ym}: n={n} spread_med={med:.3f} p90={p90:.3f} first={first} last={last}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("download", "stats"):
        p = sub.add_parser(name)
        p.add_argument("--symbols", default="EURUSD,GBPUSD")
        p.add_argument("--months", default="2025-09,2025-10,2025-11")
        if name == "download":
            p.add_argument("--force", action="store_true")
    args = ap.parse_args()
    if args.cmd == "download":
        return cmd_download(args)
    return cmd_stats(args)


if __name__ == "__main__":
    raise SystemExit(main())
