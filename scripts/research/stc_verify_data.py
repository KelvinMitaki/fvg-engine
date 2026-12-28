#!/usr/bin/env python3
"""STC-1 data verification/QA after acquisition.

Reads data/research/stc/qa/data_manifest.csv and per-file data; checks coverage,
duplicates, missing adjusted closes, futures roll-jump flags, rate series, and
writes data/research/stc/qa/DATA_QA.md + coverage_by_year.csv.
"""
from __future__ import annotations

import csv
import math
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/research/stc"


def load_manifest():
    return list(csv.DictReader(
        (OUT / "qa/data_manifest.csv").open(newline="", encoding="utf-8")))


def read_dates(path):
    with path.open(newline="", encoding="utf-8") as f:
        return [r["date"] for r in csv.DictReader(f)]


def main() -> int:
    rows = load_manifest()
    by_kind = defaultdict(list)
    for r in rows:
        by_kind[r["kind"]].append(r)
    issues = []
    for r in rows:
        if r["status"] != "ok":
            issues.append(f"{r['kind']} {r['symbol']}: status={r['status']} notes={r['notes']}")
            continue
        p = ROOT / r["file"]
        if not p.exists():
            issues.append(f"{r['kind']} {r['symbol']}: missing file {r['file']}")
        if str(r["dup"]) not in ("0", ""):
            issues.append(f"{r['kind']} {r['symbol']}: duplicate dates={r['dup']}")
    # year coverage for ETFs/futures/fx spot
    cov_rows = []
    for kind in ("etf", "futures_continuous", "fx_spot"):
        for yr in range(2000, 2027):
            n = 0
            names = []
            for r in by_kind.get(kind, []):
                if r["status"] != "ok":
                    continue
                if r["first_date"] <= f"{yr}-12-31" and r["last_date"] >= f"{yr}-01-01":
                    # require >100 rows in year by reading file dates
                    p = ROOT / r["file"]
                    with p.open(newline="", encoding="utf-8") as f:
                        cnt = sum(1 for x in csv.DictReader(f)
                                  if x["date"].startswith(str(yr)))
                    if cnt >= 100:
                        n += 1
                        names.append(r["symbol"])
            cov_rows.append({"kind": kind, "year": yr, "n_symbols": n,
                             "symbols": ";".join(names)})
    # futures daily jump statistics
    fut_stats = []
    for r in by_kind.get("futures_continuous", []):
        if r["status"] != "ok":
            continue
        p = ROOT / r["file"]
        closes = []
        with p.open(newline="", encoding="utf-8") as f:
            for x in csv.DictReader(f):
                try:
                    closes.append(float(x["close"]))
                except Exception:
                    pass
        rets = [abs(closes[i] / closes[i - 1] - 1.0) for i in range(1, len(closes))
                if closes[i - 1] > 0]
        n5 = sum(1 for v in rets if v > 0.05)
        n10 = sum(1 for v in rets if v > 0.10)
        fut_stats.append({
            "symbol": r["symbol"], "rows": len(closes),
            "max_abs_daily_ret": max(rets) if rets else float("nan"),
            "n_gt5pct": n5, "n_gt10pct": n10,
        })
    # rates coverage
    rate_summary = []
    for r in by_kind.get("rates_fred", []) + by_kind.get("rates_policy", []):
        if r["status"] != "ok":
            continue
        extra = ""
        if r["kind"] == "rates_policy":
            p = ROOT / r["file"]
            cur = defaultdict(list)
            with p.open(newline="", encoding="utf-8") as f:
                for x in csv.DictReader(f):
                    cur[x["currency"]].append(x["date"])
            extra = ";".join(f"{k}:{min(v)}..{max(v)}" for k, v in sorted(cur.items()))
        rate_summary.append({
            "symbol": r["symbol"], "kind": r["kind"], "rows": r["rows"],
            "first": r["first_date"], "last": r["last_date"], "extra": extra,
        })
    # write coverage CSV
    with (OUT / "qa/coverage_by_year.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["kind", "year", "n_symbols", "symbols"])
        w.writeheader(); w.writerows(cov_rows)
    rep = [
        "# STC-1 data acquisition / QA",
        "",
        f"- Manifest entries: {len(rows)}; status errors/issues: {len(issues)}",
        f"- ETF symbols: {len(by_kind.get('etf', []))}; "
        f"futures variants: {len(by_kind.get('futures_continuous', []))}; "
        f"FX spot pairs: {len(by_kind.get('fx_spot', []))}; "
        f"FRED series: {len(by_kind.get('rates_fred', []))}; "
        f"policy-rate series: {len(by_kind.get('rates_policy', []))}",
        "",
        "## Issues",
        "",
    ]
    if issues:
        rep += [f"- {x}" for x in issues[:100]]
    else:
        rep.append("- None.")
    rep += [
        "",
        "## ETF / futures / FX coverage by year (number of symbols with >=100 bars)",
        "",
        "| year | ETFs | futures | FX spot |",
        "|---:|---:|---:|---:|",
    ]
    byky = defaultdict(dict)
    for r in cov_rows:
        byky[r["year"]][r["kind"]] = r["n_symbols"]
    for yr in range(2000, 2027):
        d = byky.get(yr, {})
        rep.append(f"| {yr} | {d.get('etf',0)} | {d.get('futures_continuous',0)} "
                   f"| {d.get('fx_spot',0)} |")
    rep += [
        "",
        "## ETF / frontier coverage details",
        "",
        "| symbol | asset | rows | first | last | dup | missing adjclose |",
        "|---|---|---:|---|---|---:|---:|",
    ]
    for r in sorted(by_kind.get("etf", []), key=lambda x: x["asset_class"] + x["symbol"]):
        rep.append(f"| {r['symbol']} | {r['asset_class']} | {r['rows']} "
                   f"| {r['first_date']} | {r['last_date']} | {r['dup']} "
                   f"| {r['missing_adj']} |")
    rep += [
        "",
        "## Futures continuous coverage and jump flags (unadjusted roll caveat)",
        "",
        "| symbol | asset | rows | first | last | max abs daily ret | >5% | >10% |",
        "|---|---|---:|---|---|---:|---:|---:|",
    ]
    fmap = {x["symbol"]: x for x in fut_stats}
    for r in sorted(by_kind.get("futures_continuous", []),
                    key=lambda x: x["asset_class"] + x["symbol"]):
        s = fmap.get(r["symbol"], {})
        rep.append(f"| {r['symbol']} | {r['asset_class']} | {r['rows']} "
                   f"| {r['first_date']} | {r['last_date']} "
                   f"| {s.get('max_abs_daily_ret', float('nan')):.4f} "
                   f"| {s.get('n_gt5pct',0)} | {s.get('n_gt10pct',0)} |")
    rep += [
        "",
        "## FX spot coverage",
        "",
        "| symbol | rows | first | last | dup |",
        "|---|---:|---|---|---:|",
    ]
    for r in by_kind.get("fx_spot", []):
        rep.append(f"| {r['symbol']} | {r['rows']} | {r['first_date']} "
                   f"| {r['last_date']} | {r['dup']} |")
    rep += [
        "",
        "## Rates coverage",
        "",
        "| series | kind | rows | first | last | notes |",
        "|---|---|---:|---|---|---|",
    ]
    for r in rate_summary:
        rep.append(f"| {r['symbol']} | {r['kind']} | {r['rows']} | {r['first']} "
                   f"| {r['last']} | {r['extra']} |")
    rep += [
        "",
        "## Known limitations / provenance",
        "",
        "- Yahoo Finance is a delayed/aggregated vendor feed; ETF adjusted close includes distributions/splits as vendor-adjusted; current-liquid ETF universe has survivorship/selection bias.",
        "- Yahoo futures symbols are front-month continuous series, unadjusted for rolls; roll jumps remain (see >5% / >10% counts). Contract-level rolls/term structure are not available from this free feed, so futures results are secondary robustness only; primary trend universe is ETF total-return.",
        "- FRED yields are daily constant-maturity Treasury yields, Fed funds effective, HY/IG OAS; BIS policy rates are daily central-bank policy rates (8 majors) from cached BIS bulk CSV.",
        "- Commodity futures curve/term-structure carry history is not available in this acquisition; commodity carry is a documented data gap.",
        "- FX spot is Yahoo daily close for 7 USD pairs; no bid/ask or transaction-level data.",
        "",
    ]
    (OUT / "qa/DATA_QA.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"QA written; issues={len(issues)}; cov_rows={len(cov_rows)}; "
          f"futures={len(fut_stats)}; rates={len(rate_summary)}", flush=True)
    # print a compact summary
    print("Issues:", issues[:10])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
