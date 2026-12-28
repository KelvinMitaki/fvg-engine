#!/usr/bin/env python3
"""Strategy-agnostic trade-log analysis for any EA using the shared schema.

Expected trade CSV: event log with `event=CLOSE` rows and at least
symbol, ts_ny, r_multiple (optional pnl, exit_reason, direction). This is the
same schema FVGEngine writes (`TradeLog.mqh`), so future strategy EAs should
keep those columns.

Outputs under --out-dir:
  report.md     human-readable overall / by split / by symbol tables
  summary.csv   pooled and per-split metrics
  by_symbol.csv per-symbol metrics

Usage:
  python3 scripts/analyze_trade_log.py --trades .cache/run_exec_all7_v7/fvg_trades.csv \
      --out-dir data/research/fvg_v7_review
"""
from __future__ import annotations

import argparse
import csv
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "research"))
import common as C


def ts_day(s: str) -> int:
    s = (s or "").strip()
    if len(s) < 10:
        return 0
    return int(s[0:4] + s[5:7] + s[8:10])


def fnum(r: dict, key: str, default: float = 0.0) -> float:
    v = r.get(key, "")
    try:
        return float(v) if v not in ("", None, "None") else default
    except ValueError:
        return default


def stats(rows: list[dict], label: str) -> dict:
    if not rows:
        return {"label": label, "n": 0}
    rs = [fnum(r, "r_multiple") for r in rows]
    pnls = [fnum(r, "pnl") for r in rows]
    lo, hi = C.bootstrap_ci(rs, n_boot=2000, seed=42)
    # Remove best 5% of trades (by R) to test dependence on outliers.
    k = max(0, int(len(rs) * 0.05))
    trimmed = sorted(rs)[:-k] if k > 0 else rs
    dd = C.cumulative_max_drawdown(rs)
    eq = C.equity_curve([p / 10000.0 for p in pnls]) if any(pnls) else []
    eq_dd = C.max_drawdown(eq)[0] if eq else 0.0
    return {
        "label": label,
        "n": len(rs),
        "win_rate": sum(1 for r in rs if r > 0) / len(rs),
        "expectancy_r": C.mean(rs),
        "total_r": sum(rs),
        "profit_factor": C.profit_factor(rs),
        "max_dd_r": dd,
        "t_stat": C.t_stat(rs),
        "ci_lo_r": lo,
        "ci_hi_r": hi,
        "trimmed_mean_r": C.mean(trimmed),
        "net_pnl": sum(pnls),
        "max_dd_pct": eq_dd * 100.0,
    }


def row_md(st: dict) -> str:
    return (f"| {st['label']} | {st['n']} | {C.fmt(st['win_rate']*100,1)}% "
            f"| {C.fmt(st['expectancy_r'],3)} | [{C.fmt(st['ci_lo_r'],3)}, {C.fmt(st['ci_hi_r'],3)}] "
            f"| {C.fmt(st['total_r'],1)} | {C.fmt(st['profit_factor'],2)} "
            f"| {C.fmt(st['max_dd_r'],1)} | {C.fmt(st['t_stat'],2)} "
            f"| {C.fmt(st['trimmed_mean_r'],3)} | {C.fmt(st['net_pnl'],2)} |")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trades", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    args = ap.parse_args()
    if not args.trades.exists():
        print(f"missing trade log: {args.trades}", file=sys.stderr)
        return 2
    with args.trades.open(newline="", encoding="utf-8") as f:
        all_rows = list(csv.DictReader(f))
    closes = [r for r in all_rows if r.get("event") == "CLOSE"]
    if not closes:
        print("no CLOSE rows found", file=sys.stderr)
        return 1
    for r in closes:
        r["_day"] = ts_day(r.get("ts_ny", ""))

    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    header = ("| group | n | win% | exp R | 95% CI | total R | PF | max DD R | t "
              "| trimmed mean R | net PnL |")
    sep = "|---|---:|---:|---:|---|---:|---:|---:|---:|---:|---:|"
    report = [
        "# Trade-log analysis",
        "",
        f"- Source: `{args.trades}`",
        f"- Closed trades: {len(closes)}",
        "- `trimmed mean R` removes the best 5% of trades.",
        "- Splits are the research default: dev 2022-2023, val 2024-2025, holdout 2026.",
        "",
        "## Overall",
        "",
        header, sep,
    ]
    summary_rows = []
    overall = stats(closes, "all")
    summary_rows.append({"group": "overall", **overall})
    report.append(row_md(overall))
    report.extend(["", "## By split", "", header, sep])
    for name, start, end in C.SPLITS:
        rows = [r for r in closes if start <= r["_day"] < end]
        st = stats(rows, name)
        summary_rows.append({"group": "split", **st})
        if st["n"]:
            report.append(row_md(st))
    report.extend(["", "## By symbol", "", header, sep])
    sym_rows = defaultdict(list)
    for r in closes:
        sym_rows[r.get("symbol", "?")].append(r)
    by_sym = []
    for sym in sorted(sym_rows):
        st = stats(sym_rows[sym], sym)
        by_sym.append(st)
        report.append(row_md(st))
    report.extend(["", "## By exit reason", "", "| reason | n | win% | exp R | total R |", "|---|---:|---:|---:|---:|"])
    reasons = defaultdict(list)
    for r in closes:
        reasons[r.get("exit_reason", "")].append(r)
    for reason in sorted(reasons):
        rs = [fnum(r, "r_multiple") for r in reasons[reason]]
        report.append(f"| {reason or '(blank)'} | {len(rs)} | "
                      f"{C.fmt(sum(1 for x in rs if x > 0)/len(rs)*100,1)}% | "
                      f"{C.fmt(C.mean(rs),3)} | {C.fmt(sum(rs),1)} |")
    report.append("")

    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    C.write_csv(out_dir / "summary.csv", summary_rows)
    C.write_csv(out_dir / "by_symbol.csv", by_sym)
    print("\n".join(report))
    print(f"\nWrote {out_dir / 'report.md'}, summary.csv, by_symbol.csv")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
