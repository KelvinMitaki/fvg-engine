#!/usr/bin/env python3
"""Download and filter BIS central-bank daily policy rates for FX carry research.

Source: BIS WS_CBPOL bulk CSV (central bank policy rates)
  https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip
Output: data/research/rates/policy_rates_daily.csv
  columns: date,currency,rate
  currencies mapped from BIS reference areas:
    US->USD, XM->EUR, GB->GBP, CA->CAD, JP->JPY, CH->CHF, NZ->NZD, AU->AUD

Stdlib only; download is ~4 MB zip, filtered locally to keep the repo/outputs small.
"""
from __future__ import annotations

import csv
import io
import math
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "data/research/rates"
ZIP_PATH = OUT_DIR / "WS_CBPOL_csv_flat.zip"
OUT_PATH = OUT_DIR / "policy_rates_daily.csv"
URL = "https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip"

AREA_TO_CUR = {
    "US": "USD", "XM": "EUR", "GB": "GBP", "CA": "CAD",
    "JP": "JPY", "CH": "CHF", "NZ": "NZD", "AU": "AUD",
}
START_DATE = "2021-06-01"  # include warm-up before 2022


def download() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if ZIP_PATH.exists() and ZIP_PATH.stat().st_size > 3_000_000:
        print(f"using cached {ZIP_PATH}")
        return
    print(f"downloading {URL} ...")
    req = urllib.request.Request(URL, headers={"User-Agent": "fvg-engine-research/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, ZIP_PATH.open("wb") as f:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    print(f"saved {ZIP_PATH} ({ZIP_PATH.stat().st_size / 1e6:.1f} MB)")


def extract() -> int:
    rows: dict[tuple[str, str], float] = {}
    with zipfile.ZipFile(ZIP_PATH) as zf:
        member = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(member) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            reader = csv.DictReader(text)
            for r in reader:
                freq = r.get("FREQ:Frequency", "")
                area_field = r.get("REF_AREA:Reference area", "")
                area = area_field.split(":", 1)[0].strip()
                if not freq.startswith("D") or area not in AREA_TO_CUR:
                    continue
                date = r.get("TIME_PERIOD:Time period or range", "")
                if date < START_DATE:
                    continue
                try:
                    val = float(r.get("OBS_VALUE:Observation Value", ""))
                except ValueError:
                    continue
                if not math.isfinite(val):
                    continue
                rows[(date, AREA_TO_CUR[area])] = val
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    with OUT_PATH.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "currency", "rate"])
        for (date, cur), val in sorted(rows.items()):
            w.writerow([date, cur, f"{val:.6f}"])
    print(f"wrote {OUT_PATH} ({len(rows)} rows)")
    return len(rows)


def main() -> int:
    download()
    n = extract()
    return 0 if n > 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
