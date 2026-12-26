#!/usr/bin/env python3
"""Run X1-X3 Strategy Tester sweeps headlessly on the local macOS MT5.

Each pass is a normal single-run backtest (Optimization=0) using the installed
FVGEngine.ex5 and the base tester INI (default: MT5/config/fvg_all7_exec.ini).
Candidate logging is disabled for speed; trade logs and the OnTester sweep row
are kept per pass under .cache/sweeps/<sweep>/<label>/.

Usage:
  scripts/run_sweeps.py --sweeps x1 x2 x3
  scripts/run_sweeps.py --sweeps x1 --from-date 2025.01.01 --to-date 2025.06.30
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
WINE = Path("/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine")
WINEPREFIX = HOME / "Library/Application Support/net.metaquotes.wine.metatrader5"
MT5 = WINEPREFIX / "drive_c/Program Files/MetaTrader 5"
BASE_INI = MT5 / "config/fvg_all7_exec.ini"
RUN_INI = MT5 / "config/fvg_sweep_run.ini"
OUT_ROOT = ROOT / ".cache/sweeps"

# Small, one-factor-first sweep grids from rules/VARIABLES.md.
# X1: F3 sl_adr_multiplier around the 0.16 seed + F1 adr_lookback_days.
# X2: G3 tp_rr x G5 be_trigger_r (0.0 disables BE).
# X3: G8 max_losses_day x G9 max_daily_loss_pct.
SWEEPS: dict[str, list[dict]] = {
    "x1": [
        {"label": "sl010_d5", "inputs": {"InpSlAdrMultiplier": 0.10, "InpAdrLookbackDays": 5}},
        {"label": "sl016_d3", "inputs": {"InpSlAdrMultiplier": 0.16, "InpAdrLookbackDays": 3}},
        {"label": "sl016_d4", "inputs": {"InpSlAdrMultiplier": 0.16, "InpAdrLookbackDays": 4}},
        {"label": "sl016_d5", "inputs": {"InpSlAdrMultiplier": 0.16, "InpAdrLookbackDays": 5}},
        {"label": "sl022_d5", "inputs": {"InpSlAdrMultiplier": 0.22, "InpAdrLookbackDays": 5}},
        {"label": "sl030_d5", "inputs": {"InpSlAdrMultiplier": 0.30, "InpAdrLookbackDays": 5}},
    ],
    "x2": [
        {"label": "tp25_be20", "inputs": {"InpTpRR": 2.5, "InpBeTriggerR": 2.0}},
        {"label": "tp30_be20", "inputs": {"InpTpRR": 3.0, "InpBeTriggerR": 2.0}},
        {"label": "tp40_be20", "inputs": {"InpTpRR": 4.0, "InpBeTriggerR": 2.0}},
        {"label": "tp25_beoff", "inputs": {"InpTpRR": 2.5, "InpBeTriggerR": 0.0}},
        {"label": "tp30_beoff", "inputs": {"InpTpRR": 3.0, "InpBeTriggerR": 0.0}},
        {"label": "tp40_beoff", "inputs": {"InpTpRR": 4.0, "InpBeTriggerR": 0.0}},
    ],
    "x3": [
        {"label": "loss2_cap15", "inputs": {"InpMaxLossesDay": 2, "InpMaxDailyLossPct": 1.5}},
        {"label": "loss3_cap10", "inputs": {"InpMaxLossesDay": 3, "InpMaxDailyLossPct": 1.0}},
        {"label": "loss3_cap15", "inputs": {"InpMaxLossesDay": 3, "InpMaxDailyLossPct": 1.5}},
        {"label": "loss3_cap20", "inputs": {"InpMaxLossesDay": 3, "InpMaxDailyLossPct": 2.0}},
        {"label": "loss4_cap15", "inputs": {"InpMaxLossesDay": 4, "InpMaxDailyLossPct": 1.5}},
    ],
    # Opposing-FVG proximity sweep under within_atr scope (K=1..9 by default).
    "k_atr": [
        {"label": f"k{v:g}", "inputs": {"InpHtfScope": 2, "InpHtfWithinAtrK": float(v)}}
        for v in range(1, 10)
    ],
}


def fmt_val(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def set_ini_value(line: str, value) -> str:
    key = line.split("=", 1)[0]
    if "||" in line:
        parts = line.split("=", 1)[1].split("||")
        if len(parts) >= 5:
            parts[0] = fmt_val(value)
            parts[1] = fmt_val(value)
            parts[3] = fmt_val(value)
            parts[4] = "N"
            return f"{key}=" + "||".join(parts)
    return f"{key}={fmt_val(value)}"


def build_ini(base_text: str, overrides: dict, sweep_file: str, trade_file: str,
              from_date: str | None, to_date: str | None) -> str:
    out = []
    section = ""
    seen: set[str] = set()
    for line in base_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1]
            out.append(line)
            continue
        if section == "Tester":
            if stripped.startswith("Optimization="):
                out.append("Optimization=0")
                continue
            if stripped.startswith("Visual="):
                out.append("Visual=0")
                continue
            if stripped.startswith("ShutdownTerminal="):
                out.append("ShutdownTerminal=1")
                continue
            if stripped.startswith("Report="):
                out.append("Report=fvg_sweep_run")
                continue
            if stripped.startswith("ReplaceReport="):
                out.append("ReplaceReport=1")
                continue
            if stripped.startswith("FromDate=") and from_date:
                out.append(f"FromDate={from_date}")
                continue
            if stripped.startswith("ToDate=") and to_date:
                out.append(f"ToDate={to_date}")
                continue
        if section == "TesterInputs" and "=" in stripped and not stripped.startswith(";"):
            key = stripped.split("=", 1)[0]
            if key == "InpLogCandidates":
                out.append(set_ini_value(line, False))
                seen.add(key)
                continue
            if key == "InpLogTrades":
                out.append(set_ini_value(line, True))
                seen.add(key)
                continue
            if key == "InpDryRun":
                out.append(set_ini_value(line, False))
                seen.add(key)
                continue
            if key == "InpSweepFile":
                out.append(f"InpSweepFile={sweep_file}")
                seen.add(key)
                continue
            if key == "InpTradeLogFile":
                out.append(f"InpTradeLogFile={trade_file}")
                seen.add(key)
                continue
            if key in overrides:
                out.append(set_ini_value(line, overrides[key]))
                seen.add(key)
                continue
        out.append(line)
    # Add any override not present in the base INI (e.g. newly added inputs).
    missing = [k for k in overrides if k not in seen]
    if missing:
        out.append("; Added by run_sweeps.py")
        for k in missing:
            out.append(f"{k}={fmt_val(overrides[k])}")
    return "\n".join(out) + "\n"


def terminal_running() -> bool:
    r = subprocess.run(["pgrep", "-f", "terminal64.exe"], capture_output=True, text=True)
    return r.returncode == 0 and bool(r.stdout.strip())


def find_output(agent_root: Path, filename: str, started: float) -> Path | None:
    candidates = list(agent_root.glob(f"Agent-*/MQL5/Files/{filename}"))
    if not candidates:
        # Fall back to any recent file with this name in Tester.
        candidates = list(agent_root.rglob(filename))
    candidates = [p for p in candidates if p.exists() and p.stat().st_mtime >= started - 5]
    if not candidates:
        return None
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return candidates[0]


def run_pass(label: str, inputs: dict, sweep_name: str, base_text: str,
             from_date: str | None, to_date: str | None) -> None:
    ex5 = MT5 / "MQL5/Experts/FVGEngine/FVGEngine.ex5"
    code_stamp = ex5.stat().st_mtime if ex5.exists() else 0.0
    cache_key_src = json.dumps(
        {"inputs": inputs, "from": from_date, "to": to_date, "code_mtime": code_stamp},
        sort_keys=True,
    )
    cache_key = hashlib.sha1(cache_key_src.encode()).hexdigest()[:12]
    cache_dir = OUT_ROOT / "cache" / cache_key
    pass_dir = OUT_ROOT / sweep_name / label
    for d in (cache_dir, pass_dir):
        d.mkdir(parents=True, exist_ok=True)

    cached_summary = cache_dir / "summary.json"
    cached_trades = cache_dir / "trades.csv"
    cached_sweep = cache_dir / "sweep.csv"
    cached_log = cache_dir / "tester.log"
    if cached_summary.exists() and cached_trades.exists() and cached_sweep.exists():
        print(f"[skip] {sweep_name}/{label} (cached {cache_key})", flush=True)
        cached_meta = json.loads(cached_summary.read_text(encoding="utf-8"))
        cached_meta.update({"sweep": sweep_name, "label": label, "inputs": inputs})
        (pass_dir / "summary.json").write_text(json.dumps(cached_meta, indent=2), encoding="utf-8")
        for src, dst in ((cached_trades, pass_dir / "trades.csv"),
                         (cached_sweep, pass_dir / "sweep.csv"),
                         (cached_log, pass_dir / "tester.log")):
            if src.exists():
                shutil.copy2(src, dst)
        return

    if terminal_running():
        raise SystemExit("terminal64.exe is already running; close MT5 before sweeps")

    sweep_file = f"fvg_sweep_{cache_key}.csv"
    trade_file = f"fvg_trades_{cache_key}.csv"
    RUN_INI.write_text(build_ini(base_text, inputs, sweep_file, trade_file,
                                 from_date, to_date), encoding="utf-8")
    started = time.time()
    log_path = cache_dir / "tester.log"
    print(f"[run ] {sweep_name}/{label}: {inputs}", flush=True)
    with log_path.open("w", encoding="utf-8", errors="replace") as log:
        proc = subprocess.run(
            [str(WINE), "C:\\Program Files\\MetaTrader 5\\terminal64.exe",
             "/config:C:\\Program Files\\MetaTrader 5\\config\\fvg_sweep_run.ini"],
            env={**os.environ, "WINEPREFIX": str(WINEPREFIX), "WINEDEBUG": "-all"},
            stdout=log, stderr=subprocess.STDOUT, timeout=900,
        )
    if proc.returncode != 0:
        raise RuntimeError(f"wine/tester rc={proc.returncode} for {sweep_name}/{label}")

    agent_root = MT5 / "Tester"
    sweep_src = find_output(agent_root, sweep_file, started)
    trade_src = find_output(agent_root, trade_file, started)
    if sweep_src is None:
        raise RuntimeError(f"missing sweep output {sweep_file} for {sweep_name}/{label}")
    if trade_src is None:
        raise RuntimeError(f"missing trade output {trade_file} for {sweep_name}/{label}")
    shutil.copy2(sweep_src, cache_dir / "sweep.csv")
    shutil.copy2(trade_src, cache_dir / "trades.csv")
    summary = {
        "sweep": sweep_name,
        "label": label,
        "inputs": inputs,
        "cache_key": cache_key,
        "returncode": proc.returncode,
        "elapsed_sec": round(time.time() - started, 1),
        "sweep_file": sweep_file,
        "trade_file": trade_file,
    }
    cached_summary.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    for src, dst in ((cached_summary, pass_dir / "summary.json"),
                     (cache_dir / "trades.csv", pass_dir / "trades.csv"),
                     (cache_dir / "sweep.csv", pass_dir / "sweep.csv"),
                     (cached_log, pass_dir / "tester.log")):
        shutil.copy2(src, dst)
    print(f"[done] {sweep_name}/{label} in {summary['elapsed_sec']}s", flush=True)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--sweeps", nargs="+", default=["x1", "x2", "x3"],
                    choices=sorted(SWEEPS.keys()))
    ap.add_argument("--k-values", nargs="+", type=float, default=None,
                    help="override k_atr grid, e.g. --k-values 0.5 1 1.5 2 ... 9")
    ap.add_argument("--base-ini", type=Path, default=BASE_INI)
    ap.add_argument("--from-date", default=None, help="override FromDate (YYYY.MM.DD)")
    ap.add_argument("--to-date", default=None, help="override ToDate (YYYY.MM.DD)")
    args = ap.parse_args()

    if not args.base_ini.exists():
        print(f"base INI not found: {args.base_ini}", file=sys.stderr)
        return 2
    base_text = args.base_ini.read_text(encoding="utf-8")
    if args.k_values:
        SWEEPS["k_atr"] = [
            {"label": f"k{v:g}", "inputs": {"InpHtfScope": 2, "InpHtfWithinAtrK": v}}
            for v in args.k_values
        ]
    for sweep_name in args.sweeps:
        for spec in SWEEPS[sweep_name]:
            run_pass(spec["label"], spec["inputs"], sweep_name, base_text,
                     args.from_date, args.to_date)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
