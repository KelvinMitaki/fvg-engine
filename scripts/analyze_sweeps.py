#!/usr/bin/env python3
"""Offline analysis of FVG Engine X1-X3 sweep outputs (.cache/sweeps).

Reads each pass's OnTester sweep row and trade log, builds:
  - .cache/sweeps/analysis_summary.csv       (pooled per pass)
  - .cache/sweeps/analysis_by_symbol.csv     (per symbol per pass)
  - .cache/sweeps/analysis_report.md         (human-readable tables)
"""
from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SWEEPS_DIR = ROOT / ".cache/sweeps"
EXIT_BE = {"BE"}


def read_one_csv(path: Path) -> dict:
    with path.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    return rows[-1] if rows else {}


def fnum(row: dict, key: str, default: float = 0.0) -> float:
    v = row.get(key, "")
    try:
        return float(v) if v not in ("", None, "None") else default
    except ValueError:
        return default


def inum(row: dict, key: str, default: int = 0) -> int:
    try:
        return int(float(row.get(key, default)))
    except (ValueError, TypeError):
        return default


def analyze_trades(path: Path) -> tuple[dict, dict[str, dict]]:
    """Return (pooled, by_symbol) stats from CLOSE events."""
    pooled = {"closes": 0, "tp": 0, "sl": 0, "be": 0, "other": 0,
              "net_pnl": 0.0, "r_sum": 0.0, "wins_r": 0.0, "loss_r": 0.0}
    by_sym: dict[str, dict] = defaultdict(
        lambda: {"closes": 0, "tp": 0, "sl": 0, "be": 0, "other": 0,
                 "net_pnl": 0.0, "r_sum": 0.0}
    )
    if not path.exists():
        return pooled, dict(by_sym)
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("event") != "CLOSE":
                continue
            sym = r.get("symbol", "?")
            reason = r.get("exit_reason", "")
            pnl = fnum(r, "pnl")
            rmult = fnum(r, "r_multiple")
            is_be = reason in EXIT_BE
            if is_be:
                cat = "be"
            elif reason == "TP" or pnl > 0:
                cat = "tp"
            elif pnl < 0:
                cat = "sl"
            else:
                cat = "other"
            for bucket in (pooled, by_sym[sym]):
                bucket["closes"] += 1
                bucket[cat] += 1
                bucket["net_pnl"] += pnl
                bucket["r_sum"] += rmult
                if cat == "tp":
                    pool = pooled
                    pool["wins_r"] += rmult
                elif cat == "sl":
                    pooled["loss_r"] += rmult
    return pooled, dict(by_sym)


def build(args: argparse.Namespace) -> int:
    sweeps_dir: Path = args.sweeps_dir
    rows_out: list[dict] = []
    sym_out: list[dict] = []
    report = ["# FVG Engine sweep analysis", ""]
    for sweep_dir in sorted(p for p in sweeps_dir.iterdir() if p.is_dir() and p.name != "cache"):
        report.append(f"## {sweep_dir.name.upper()}")
        report.append("")
        report.append("| pass | inputs | trades | win% (TP/SL) | PF | net | exp | DD% | days stopped |")
        report.append("|---|---|---:|---:|---:|---:|---:|---:|---:|")
        for pass_dir in sorted(p for p in sweep_dir.iterdir() if p.is_dir()):
            meta_path = pass_dir / "summary.json"
            sweep_path = pass_dir / "sweep.csv"
            trade_path = pass_dir / "trades.csv"
            if not (meta_path.exists() and sweep_path.exists()):
                continue
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            srow = read_one_csv(sweep_path)
            pooled, by_sym = analyze_trades(trade_path)
            tp = inum(srow, "profit_trades", pooled["tp"])
            ls = inum(srow, "loss_trades", pooled["sl"] + pooled["be"])
            denom = tp + ls
            win_rate = (tp / denom * 100.0) if denom else 0.0
            pooled_win = pooled["tp"] / (pooled["tp"] + pooled["sl"]) * 100.0 if (pooled["tp"] + pooled["sl"]) else 0.0
            inputs = "; ".join(f"{k}={v}" for k, v in sorted(meta["inputs"].items()))
            rec = {
                "sweep": sweep_dir.name,
                "label": meta["label"],
                "inputs": inputs,
                "trades": inum(srow, "trades"),
                "net_profit": fnum(srow, "profit"),
                "profit_factor": fnum(srow, "profit_factor"),
                "expected_payoff": fnum(srow, "expected_payoff"),
                "equity_dd_rel_pct": fnum(srow, "equity_dd_rel_pct"),
                "recovery_factor": fnum(srow, "recovery_factor"),
                "criterion": fnum(srow, "criterion"),
                "profit_trades": tp,
                "loss_trades": ls,
                "win_rate_pct": round(win_rate, 2),
                "close_tp": pooled["tp"],
                "close_sl": pooled["sl"],
                "close_be": pooled["be"],
                "close_other": pooled["other"],
                "close_win_rate_ex_be_pct": round(pooled_win, 2),
                "close_net_pnl": round(pooled["net_pnl"], 2),
                "days_stopped": inum(srow, "days_stopped"),
                "days_won": inum(srow, "days_won"),
            }
            rows_out.append(rec)
            report.append(
                f"| {meta['label']} | {inputs} | {rec['trades']} | {rec['win_rate_pct']:.1f} "
                f"| {rec['profit_factor']:.2f} | {rec['net_profit']:.2f} "
                f"| {rec['expected_payoff']:.2f} | {rec['equity_dd_rel_pct']:.2f} "
                f"| {rec['days_stopped']} |"
            )
            for sym, stats in sorted(by_sym.items()):
                sl = stats["sl"] + stats["be"]
                den = stats["tp"] + sl
                sym_out.append({
                    "sweep": sweep_dir.name,
                    "label": meta["label"],
                    "symbol": sym,
                    "closes": stats["closes"],
                    "tp": stats["tp"],
                    "sl": stats["sl"],
                    "be": stats["be"],
                    "other": stats["other"],
                    "net_pnl": round(stats["net_pnl"], 2),
                    "r_sum": round(stats["r_sum"], 2),
                    "win_rate_ex_be_pct": round(stats["tp"] / den * 100.0, 2) if den else 0.0,
                })
        report.append("")

    out_summary = sweeps_dir / "analysis_summary.csv"
    out_sym = sweeps_dir / "analysis_by_symbol.csv"
    out_report = sweeps_dir / "analysis_report.md"
    if rows_out:
        with out_summary.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows_out[0].keys()))
            w.writeheader()
            w.writerows(rows_out)
    if sym_out:
        with out_sym.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(sym_out[0].keys()))
            w.writeheader()
            w.writerows(sym_out)
    out_report.write_text("\n".join(report) + "\n", encoding="utf-8")
    print("\n".join(report))
    print(f"\nWrote {out_summary}, {out_sym}, {out_report}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweeps-dir", type=Path, default=DEFAULT_SWEEPS_DIR)
    return build(ap.parse_args())


if __name__ == "__main__":
    raise SystemExit(main())
