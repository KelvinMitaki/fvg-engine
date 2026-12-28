#!/usr/bin/env python3
"""STC-1 data acquisition — slow trend & carry programme (new separate pillar).

Downloads and verifies broad daily data into data/research/stc/:
  - ETFs (Yahoo Finance, daily, period 2000+, adjusted close + dividends/splits)
  - Futures front-month continuous (Yahoo Finance daily; unadjusted roll caveat)
  - FRED daily Treasury yields / Fed funds / credit spreads
  - BIS central-bank daily policy rates long history (2000+, from cached bulk zip)

Writes per-symbol CSVs under data/research/stc/{etf,futures}/ and rates under
data/research/stc/rates/, plus qa/data_manifest.csv and qa/feed_events.csv.

Stdlib only. Network required for Yahoo/FRED; BIS uses local cached zip if
present (downloads otherwise).
"""
from __future__ import annotations

import csv
import io
import json
import math
import sys
import time
import urllib.request
import zipfile
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/research/stc"
BIS_ZIP = ROOT / "data/research/rates/WS_CBPOL_csv_flat.zip"
PERIOD1 = 946684800  # 2000-01-01 UTC
PERIOD2 = int(time.time()) + 86400

ETF_UNIVERSE = [
    # symbol, asset_class, name
    ("SPY", "equities", "SPDR S&P 500 ETF"),
    ("QQQ", "equities", "Invesco QQQ Nasdaq 100"),
    ("IWM", "equities", "iShares Russell 2000"),
    ("DIA", "equities", "SPDR Dow Jones Industrial Average"),
    ("EFA", "equities", "iShares MSCI EAFE"),
    ("EEM", "equities", "iShares MSCI Emerging Markets"),
    ("VGK", "equities", "Vanguard FTSE Europe"),
    ("EWJ", "equities", "iShares MSCI Japan"),
    ("SHY", "bonds", "iShares 1-3 Year Treasury Bond"),
    ("IEF", "bonds", "iShares 7-10 Year Treasury Bond"),
    ("TLT", "bonds", "iShares 20+ Year Treasury Bond"),
    ("LQD", "bonds", "iShares iBoxx Investment Grade Corporate"),
    ("HYG", "bonds", "iShares iBoxx High Yield Corporate"),
    ("TIP", "bonds", "iShares TIPS Bond"),
    ("EMB", "bonds", "iShares J.P. Morgan USD Emerging Markets Bond"),
    ("GLD", "commodities", "SPDR Gold Shares"),
    ("SLV", "commodities", "iShares Silver Trust"),
    ("DBC", "commodities", "Invesco DB Commodity Index Tracking"),
    ("USO", "commodities", "United States Oil Fund"),
    ("UNG", "commodities", "United States Natural Gas Fund"),
    ("CORN", "commodities", "Teucrium Corn Fund"),
    ("WEAT", "commodities", "Teucrium Wheat Fund"),
    ("FXE", "fx", "Invesco CurrencyShares Euro Trust"),
    ("FXY", "fx", "Invesco CurrencyShares Japanese Yen Trust"),
    ("FXB", "fx", "Invesco CurrencyShares British Pound"),
    ("FXA", "fx", "Invesco CurrencyShares Australian Dollar"),
    ("FXC", "fx", "Invesco CurrencyShares Canadian Dollar"),
    ("FXF", "fx", "Invesco CurrencyShares Swiss Franc"),
    ("UUP", "fx", "Invesco DB US Dollar Index Bullish"),
    ("VNQ", "real_estate", "Vanguard Real Estate ETF"),
]

FUT_UNIVERSE = [
    ("ES=F", "equities", "E-mini S&P 500", "ES", 0.25, 12.50),
    ("NQ=F", "equities", "E-mini Nasdaq 100", "NQ", 0.25, 5.00),
    ("YM=F", "equities", "E-mini Dow", "YM", 1.0, 5.00),
    ("RTY=F", "equities", "E-mini Russell 2000", "RTY", 0.10, 5.00),
    ("ZT=F", "bonds", "2-Year T-Note", "ZT", 0.0078125, 2000.0),
    ("ZF=F", "bonds", "5-Year T-Note", "ZF", 0.0078125, 1000.0),
    ("ZN=F", "bonds", "10-Year T-Note", "ZN", 0.015625, 1000.0),
    ("ZB=F", "bonds", "30-Year T-Bond", "ZB", 0.03125, 1000.0),
    ("GC=F", "commodities", "Gold", "GC", 0.10, 10.0),
    ("SI=F", "commodities", "Silver", "SI", 0.005, 5.0),
    ("HG=F", "commodities", "Copper", "HG", 0.0005, 25.0),
    ("CL=F", "commodities", "WTI Crude Oil", "CL", 0.01, 10.0),
    ("BZ=F", "commodities", "Brent Crude Oil", "BZ", 0.01, 10.0),
    ("NG=F", "commodities", "Natural Gas", "NG", 0.001, 10.0),
    ("ZC=F", "commodities", "Corn", "ZC", 0.25, 50.0),
    ("ZS=F", "commodities", "Soybeans", "ZS", 0.25, 50.0),
    ("ZW=F", "commodities", "Chicago Wheat", "ZW", 0.25, 50.0),
    ("KC=F", "commodities", "Coffee", "KC", 0.05, 37.5),
    ("SB=F", "commodities", "Sugar", "SB", 0.01, 11.20),
    ("CT=F", "commodities", "Cotton", "CT", 0.01, 5.00),
    ("6E=F", "fx", "Euro FX", "6E", 0.00005, 6.25),
    ("6B=F", "fx", "British Pound FX", "6B", 0.0001, 6.25),
    ("6J=F", "fx", "Japanese Yen FX", "6J", 0.0000005, 6.25),
    ("6C=F", "fx", "Canadian Dollar FX", "6C", 0.00005, 10.0),
    ("6A=F", "fx", "Australian Dollar FX", "6A", 0.00005, 10.0),
    ("6N=F", "fx", "New Zealand Dollar FX", "6N", 0.00005, 10.0),
    ("6S=F", "fx", "Swiss Franc FX", "6S", 0.00005, 12.50),
    ("6M=F", "fx", "Mexican Peso FX", "6M", 0.00001, 5.00),
]

FRED_SERIES = [
    ("DFF", "fed_funds_effective"),
    ("DGS1MO", "ust_1mo"),
    ("DGS3MO", "ust_3mo"),
    ("DGS6MO", "ust_6mo"),
    ("DGS1", "ust_1y"),
    ("DGS2", "ust_2y"),
    ("DGS3", "ust_3y"),
    ("DGS5", "ust_5y"),
    ("DGS7", "ust_7y"),
    ("DGS10", "ust_10y"),
    ("DGS20", "ust_20y"),
    ("DGS30", "ust_30y"),
    ("BAMLH0A0HYM2", "hy_oas"),
    ("BAMLC0A0CM", "ig_oas"),
]

BIS_AREAS = {
    "US": "USD", "XM": "EUR", "GB": "GBP", "CA": "CAD",
    "JP": "JPY", "CH": "CHF", "NZ": "NZD", "AU": "AUD",
}


def fetch_url(url, timeout=45, retries=3):
    last = None
    for k in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": "Mozilla/5.0 fvg-research/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:
            last = e
            time.sleep(2 + 2 * k)
    raise last


def yahoo_symbol(sym):
    return sym.replace("=", "%3D")


def fetch_yahoo(sym):
    url = (f"https://query1.finance.yahoo.com/v8/finance/chart/{yahoo_symbol(sym)}"
           f"?interval=1d&period1={PERIOD1}&period2={PERIOD2}"
           f"&events=div%2Csplits")
    body = fetch_url(url, timeout=45)
    data = json.loads(body)
    res = (data.get("chart") or {}).get("result")
    if not res:
        raise RuntimeError(f"Yahoo error for {sym}: {data.get('chart',{}).get('error')}")
    return res[0]


def write_yahoo_csv(sym, res, path):
    ts = res.get("timestamp") or []
    q = res["indicators"]["quote"][0]
    adj = None
    if "adjclose" in res["indicators"] and res["indicators"]["adjclose"]:
        adj = res["indicators"]["adjclose"][0].get("adjclose")
    n = 0
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["date", "ts_utc", "open", "high", "low", "close",
                    "adjclose", "volume"])
        for i, t in enumerate(ts):
            o = q["open"][i]; h = q["high"][i]; l = q["low"][i]
            c = q["close"][i]; v = q["volume"][i]
            a = adj[i] if adj is not None else None
            if o is None or h is None or l is None or c is None:
                continue
            d = datetime.fromtimestamp(t, tz=timezone.utc).strftime("%Y-%m-%d")
            w.writerow([d, t, f"{o:.8f}", f"{h:.8f}", f"{l:.8f}",
                        f"{c:.8f}", "" if a is None else f"{a:.8f}",
                        "" if v is None else int(v)])
            n += 1
    return n


def fetch_events(res, sym, div_rows, split_rows):
    ev = res.get("events") or {}
    for t, x in (ev.get("dividends") or {}).items():
        d = datetime.fromtimestamp(int(x.get("date", t)),
                                   tz=timezone.utc).strftime("%Y-%m-%d")
        div_rows.append((sym, d, x.get("amount", "")))
    for t, x in (ev.get("splits") or {}).items():
        d = datetime.fromtimestamp(int(x.get("date", t)),
                                   tz=timezone.utc).strftime("%Y-%m-%d")
        split_rows.append((sym, d, x.get("numerator", ""),
                           x.get("denominator", "")))


def fetch_fred(series_id):
    url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
    last = None
    for k in range(4):
        try:
            # FRED has been observed to reject custom User-Agent headers
            with urllib.request.urlopen(url, timeout=45) as r:
                body = r.read().decode("utf-8", "ignore")
            if body.startswith("observation_date") or body.startswith("DATE"):
                return body
            last = RuntimeError(f"unexpected FRED body: {body[:80]!r}")
        except Exception as e:
            last = e
        time.sleep(2 + 2 * k)
    raise last


def process_bis_long():
    out_path = OUT / "rates/policy_rates_daily_long.csv"
    if not BIS_ZIP.exists():
        try:
            body = fetch_url(
                "https://data.bis.org/static/bulk/WS_CBPOL_csv_flat.zip",
                timeout=180)
            BIS_ZIP.parent.mkdir(parents=True, exist_ok=True)
            BIS_ZIP.write_bytes(body)
        except Exception as e:
            print(f"[BIS] download failed: {e}", flush=True)
            return 0
    rows = 0
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(BIS_ZIP) as zf:
        member = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(member) as raw:
            text = io.TextIOWrapper(raw, encoding="utf-8-sig", newline="")
            rd = csv.DictReader(text)
            tmp = out_path.with_suffix(".tmp")
            with tmp.open("w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["date", "currency", "rate"])
                for r in rd:
                    freq = r.get("FREQ:Frequency", "")
                    if not freq.startswith("D"):
                        continue
                    area_field = r.get("REF_AREA:Reference area", "")
                    area = area_field.split(":", 1)[0].strip()
                    if area not in BIS_AREAS:
                        continue
                    date = r.get("TIME_PERIOD:Time period or range", "")
                    if date < "2000-01-01" or date > "2026-12-31":
                        continue
                    try:
                        val = float(r.get("OBS_VALUE:Observation Value", ""))
                    except ValueError:
                        continue
                    if not math.isfinite(val):
                        continue
                    w.writerow([date, BIS_AREAS[area], f"{val:.6f}"])
                    rows += 1
            tmp.replace(out_path)
    return rows


def qa_yahoo_file(path):
    rows = list(csv.DictReader(path.open(newline="", encoding="utf-8")))
    dates = [r["date"] for r in rows]
    dup = len(dates) - len(set(dates))
    return {
        "rows": len(rows),
        "first_date": dates[0] if dates else "",
        "last_date": dates[-1] if dates else "",
        "duplicate_dates": dup,
        "missing_adjclose": sum(1 for r in rows if r["adjclose"] in ("", None)),
    }


def main() -> int:
    for sub in ("etf", "futures", "rates", "qa"):
        (OUT / sub).mkdir(parents=True, exist_ok=True)
    manifest = []
    div_rows = []; split_rows = []
    t0 = time.time()
    # ETFs
    etf_map = {s: (ac, name) for s, ac, name in ETF_UNIVERSE}
    for sym, asset_class, name in ETF_UNIVERSE:
        path = OUT / "etf" / f"{sym}.csv"
        try:
            res = fetch_yahoo(sym)
            n = write_yahoo_csv(sym, res, path)
            fetch_events(res, sym, div_rows, split_rows)
            qa = qa_yahoo_file(path)
            manifest.append({
                "symbol": sym, "kind": "etf", "asset_class": asset_class,
                "name": name, "file": str(path.relative_to(ROOT)),
                "rows": qa["rows"], "first_date": qa["first_date"],
                "last_date": qa["last_date"], "dup": qa["duplicate_dates"],
                "missing_adj": qa["missing_adjclose"], "status": "ok",
                "notes": "",
            })
            print(f"[ETF {sym}] rows={n} {qa['first_date']}..{qa['last_date']} "
                  f"elapsed={time.time()-t0:.1f}s", flush=True)
        except Exception as e:
            manifest.append({
                "symbol": sym, "kind": "etf", "asset_class": asset_class,
                "name": name, "file": "", "rows": 0, "first_date": "",
                "last_date": "", "dup": "", "missing_adj": "",
                "status": "error", "notes": str(e),
            })
            print(f"[ETF {sym}] ERROR {e}", flush=True)
        time.sleep(0.15)
    # Futures
    for sym, asset_class, name, code, tick, tickval in FUT_UNIVERSE:
        path = OUT / "futures" / f"{sym.replace('=', '_')}.csv"
        try:
            res = fetch_yahoo(sym)
            n = write_yahoo_csv(sym, res, path)
            qa = qa_yahoo_file(path)
            manifest.append({
                "symbol": sym, "kind": "futures_continuous", "asset_class": asset_class,
                "name": name, "file": str(path.relative_to(ROOT)),
                "rows": qa["rows"], "first_date": qa["first_date"],
                "last_date": qa["last_date"], "dup": qa["duplicate_dates"],
                "missing_adj": qa["missing_adjclose"], "status": "ok",
                "notes": f"unadjusted front continuous; tick={tick} tickval={tickval}",
            })
            print(f"[FUT {sym}] rows={n} {qa['first_date']}..{qa['last_date']} "
                  f"elapsed={time.time()-t0:.1f}s", flush=True)
        except Exception as e:
            manifest.append({
                "symbol": sym, "kind": "futures_continuous", "asset_class": asset_class,
                "name": name, "file": "", "rows": 0, "first_date": "",
                "last_date": "", "dup": "", "missing_adj": "",
                "status": "error", "notes": str(e),
            })
            print(f"[FUT {sym}] ERROR {e}", flush=True)
        time.sleep(0.15)
    # FRED
    for sid, label in FRED_SERIES:
        path = OUT / "rates" / f"fred_{sid}.csv"
        try:
            body = fetch_fred(sid)
            path.write_text(body, encoding="utf-8")
            lines = [l for l in body.splitlines() if l.strip()]
            hdr = lines[0].split(",") if lines else []
            first = lines[1].split(",")[0] if len(lines) > 1 else ""
            last = lines[-1].split(",")[0] if len(lines) > 1 else ""
            manifest.append({
                "symbol": sid, "kind": "rates_fred", "asset_class": label,
                "name": sid, "file": str(path.relative_to(ROOT)),
                "rows": max(0, len(lines) - 1), "first_date": first,
                "last_date": last, "dup": 0, "missing_adj": "",
                "status": "ok", "notes": ",".join(hdr),
            })
            print(f"[FRED {sid}] rows={max(0,len(lines)-1)} {first}..{last}",
                  flush=True)
        except Exception as e:
            manifest.append({
                "symbol": sid, "kind": "rates_fred", "asset_class": label,
                "name": sid, "file": "", "rows": 0, "first_date": "",
                "last_date": "", "dup": "", "missing_adj": "",
                "status": "error", "notes": str(e),
            })
            print(f"[FRED {sid}] ERROR {e}", flush=True)
        time.sleep(0.15)
    # BIS policy rates long
    t1 = time.time()
    try:
        nbis = process_bis_long()
        p = OUT / "rates/policy_rates_daily_long.csv"
        rows = list(csv.DictReader(p.open(newline="", encoding="utf-8")))
        dates = [r["date"] for r in rows]
        manifest.append({
            "symbol": "BIS_CBPOL", "kind": "rates_policy", "asset_class": "policy_rates",
            "name": "BIS central bank policy rates 8 majors long",
            "file": str(p.relative_to(ROOT)), "rows": len(rows),
            "first_date": dates[0] if dates else "",
            "last_date": dates[-1] if dates else "",
            "dup": len(dates) - len(set((r["date"], r["currency"]) for r in rows)),
            "missing_adj": "", "status": "ok",
            "notes": "8 majors USD/EUR/GBP/CAD/JPY/CHF/NZD/AUD",
        })
        print(f"[BIS] rows={nbis} elapsed={time.time()-t1:.1f}s", flush=True)
    except Exception as e:
        manifest.append({
            "symbol": "BIS_CBPOL", "kind": "rates_policy",
            "asset_class": "policy_rates", "name": "BIS policy rates",
            "file": "", "rows": 0, "first_date": "", "last_date": "",
            "dup": "", "missing_adj": "", "status": "error", "notes": str(e),
        })
        print(f"[BIS] ERROR {e}", flush=True)
    # events CSVs
    with (OUT / "qa/etf_dividends.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["symbol", "date", "amount"])
        for r in sorted(div_rows): w.writerow(r)
    with (OUT / "qa/etf_splits.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["symbol", "date", "numerator", "denominator"])
        for r in sorted(split_rows): w.writerow(r)
    fields = ["symbol", "kind", "asset_class", "name", "file", "rows",
              "first_date", "last_date", "dup", "missing_adj", "status", "notes"]
    with (OUT / "qa/data_manifest.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields); w.writeheader()
        w.writerows(manifest)
    print(f"Wrote manifest rows={len(manifest)} elapsed={time.time()-t0:.1f}s",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
