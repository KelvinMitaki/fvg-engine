#!/usr/bin/env python3
"""STC-1 additional FX spot acquisition (Yahoo daily, 2000+).

Fetches 7 USD FX spot pairs used for FX carry construction and updates
data/research/stc/qa/data_manifest.csv. Run after stc_fetch_data.py.
"""
from __future__ import annotations

import csv
import json
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/research/stc"
PAIRS = ["EURUSD=X", "GBPUSD=X", "USDJPY=X", "USDCAD=X", "USDCHF=X",
         "AUDUSD=X", "NZDUSD=X"]
PERIOD1 = 946684800
PERIOD2 = int(time.time()) + 86400


def fetch(sym):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}"
           f"?interval=1d&period1={PERIOD1}&period2={PERIOD2}")
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    for k in range(3):
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.load(r)
        except Exception:
            time.sleep(2 + 2 * k)
    raise RuntimeError("fetch failed")


def main() -> int:
    fdir = OUT / "fx"
    fdir.mkdir(parents=True, exist_ok=True)
    manifest_path = OUT / "qa/data_manifest.csv"
    rows = list(csv.DictReader(manifest_path.open(newline="", encoding="utf-8")))
    fields = list(rows[0].keys()) if rows else None
    rows = [r for r in rows if r["kind"] != "fx_spot"]
    for sym in PAIRS:
        t0 = time.time()
        data = fetch(sym)
        res = data["chart"]["result"][0]
        ts = res.get("timestamp") or []
        q = res["indicators"]["quote"][0]
        path = fdir / f"{sym.replace('=X','')}.csv"
        n = 0
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["date", "ts_utc", "open", "high", "low", "close", "volume"])
            for i, t in enumerate(ts):
                o = q["open"][i]; h = q["high"][i]; l = q["low"][i]
                c = q["close"][i]; v = q["volume"][i]
                if o is None or h is None or l is None or c is None:
                    continue
                d = datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")
                w.writerow([d, t, f"{o:.8f}", f"{h:.8f}", f"{l:.8f}",
                            f"{c:.8f}", "" if v is None else int(v)])
                n += 1
        with path.open(newline="", encoding="utf-8") as f:
            rr = list(csv.DictReader(f))
        dates = [r["date"] for r in rr]
        rows.append({
            "symbol": sym, "kind": "fx_spot", "asset_class": "fx_spot",
            "name": sym.replace("=X", ""), "file": str(path.relative_to(ROOT)),
            "rows": n, "first_date": dates[0] if dates else "",
            "last_date": dates[-1] if dates else "",
            "dup": len(dates) - len(set(dates)), "missing_adj": "",
            "status": "ok", "notes": "Yahoo FX spot daily close",
        })
        print(f"[FX {sym}] rows={n} elapsed={time.time()-t0:.1f}s", flush=True)
        time.sleep(0.15)
    if fields:
        with manifest_path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader(); w.writerows(rows)
    print(f"FX spot fetch done; manifest rows={len(rows)}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
