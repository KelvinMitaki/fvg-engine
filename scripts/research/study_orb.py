#!/usr/bin/env python3
"""Cheap research screen: session opening-range breakout (ORB) on FX M5.

Sessions (NY local time):
  ny      OR [07:00, 07:00+or_minutes), breakout [07:00+or_minutes, 11:00)
  london  OR [01:00, 01:00+or_minutes), breakout [01:00+or_minutes, 05:00)

Signal: first M5 close in the breakout window strictly beyond the OR high/low.
Entry at next M5 open; SL at opposite side of the OR; TP at rr * risk; exit at
session end. Conservative intrabar rule: if SL and TP are both touched in the
same bar, SL is assumed first. Costs: spread + slippage pips (round trip).

See research/specs/orb_v0.md and docs/STRATEGY_RESEARCH.md. This is a screen,
not a promotion decision.

Usage:
  python3 scripts/research/study_orb.py --session both --or-minutes 60 --rr 2.0
  python3 scripts/research/study_orb.py --session ny --or-minutes 30 --rr 2.0 --spread-pips 1.5
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C

# Session definitions in NY minutes-of-day: (or_start, window_end)
SESSIONS = {
    "ny": (7 * 60, 11 * 60),
    "london": (1 * 60, 5 * 60),
}

PreparedDay = tuple[int, float, float, list[tuple[int, float, float, float, float]]]


def prepare_session(symbol: str, path: Path, session_name: str, or_minutes: int) -> list[PreparedDay]:
    """Load M5 bars once and build valid (day, or_high, or_low, window_bars) rows."""
    or_start, win_end = SESSIONS[session_name]
    or_end = or_start + or_minutes
    if or_end >= win_end:
        return []
    bars = C.load_intraday_bars(path)
    by_day: dict[int, list[tuple[int, float, float, float, float]]] = {}
    for day, minute, o, h, l, c, _vol in bars:
        if or_start <= minute < win_end:
            by_day.setdefault(day, []).append((minute, o, h, l, c))
    prepared: list[PreparedDay] = []
    expected = max(1, or_minutes // 5)
    min_or_bars = max(3, expected * 3 // 5)
    for day in sorted(by_day):
        raw = by_day[day]
        or_bars = [b for b in raw if b[0] < or_end]
        window = [b for b in raw if b[0] >= or_end]
        if len(or_bars) < min_or_bars or len(window) < 2:
            continue
        or_high = max(b[2] for b in or_bars)
        or_low = min(b[3] for b in or_bars)
        if or_high <= or_low:
            continue
        prepared.append((day, or_high, or_low, window))
    return prepared


def simulate(day: int, symbol: str, or_high: float, or_low: float,
             window: list[tuple[int, float, float, float, float]],
             session_name: str, rr: float, spread_pips: float, slippage_pips: float,
             buffer_pips: float, random_entry: bool = False,
             rng: random.Random | None = None):
    """Simulate one symbol-day. Returns trade dict or None."""
    pip = C.PIP_SIZE.get(symbol, 0.0001)
    buffer_price = buffer_pips * pip
    cost_price = (spread_pips + slippage_pips) * pip
    sig_idx = None
    direction = 0
    if random_entry:
        if rng is None:
            rng = random.Random()
        sig_idx = rng.randrange(0, len(window) - 1)
        direction = 1 if rng.random() < 0.5 else -1
    else:
        for k in range(len(window) - 1):
            close = window[k][4]
            if close > or_high + buffer_price:
                sig_idx, direction = k, 1
                break
            if close < or_low - buffer_price:
                sig_idx, direction = k, -1
                break
    if sig_idx is None or direction == 0:
        return None

    entry_bar = window[sig_idx + 1]
    entry = entry_bar[1]
    if direction == 1:
        sl = or_low
        risk = entry - sl
        if risk <= 0:
            return None
        tp = entry + rr * risk
    else:
        sl = or_high
        risk = sl - entry
        if risk <= 0:
            return None
        tp = entry - rr * risk

    exit_price = None
    exit_reason = "TIME"
    for b in window[sig_idx + 2:]:
        _m, _o, high, low, _c = b
        if direction == 1:
            if low <= sl:
                exit_price, exit_reason = sl, "SL"
                break
            if high >= tp:
                exit_price, exit_reason = tp, "TP"
                break
        else:
            if high >= sl:
                exit_price, exit_reason = sl, "SL"
                break
            if low <= tp:
                exit_price, exit_reason = tp, "TP"
                break
    if exit_price is None:
        exit_price = window[-1][4]
        exit_reason = "TIME"

    gross_r = ((exit_price - entry) * direction) / risk
    net_r = (((exit_price - entry) * direction) - cost_price) / risk
    return {
        "symbol": symbol,
        "day": day,
        "session": session_name,
        "direction": direction,
        "sig_minute": window[sig_idx][0],
        "entry_minute": entry_bar[0],
        "or_width": or_high - or_low,
        "risk": risk,
        "entry": entry,
        "sl": sl,
        "tp": tp,
        "exit": exit_price,
        "exit_reason": exit_reason,
        "gross_r": gross_r,
        "r": net_r,
    }


def summarize(trades: list[dict], label: str) -> dict:
    if not trades:
        return {"label": label, "n": 0}
    rs = [t["r"] for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    return {
        "label": label,
        "n": len(rs),
        "win_rate": len(wins) / len(rs),
        "expectancy_r": C.mean(rs),
        "total_r": sum(rs),
        "profit_factor": C.profit_factor(rs),
        "max_dd_r": C.cumulative_max_drawdown(rs),
        "t_stat": C.t_stat(rs),
        "avg_win": C.mean(wins) if wins else 0.0,
        "avg_loss": C.mean(losses) if losses else 0.0,
        "tp_rate": sum(1 for t in trades if t["exit_reason"] == "TP") / len(rs),
        "sl_rate": sum(1 for t in trades if t["exit_reason"] == "SL") / len(rs),
        "time_rate": sum(1 for t in trades if t["exit_reason"] == "TIME") / len(rs),
    }


def fmt_stats_row(st: dict) -> str:
    return (f"| {st['label']} | {st['n']} | {C.fmt(st['win_rate']*100,1)}% "
            f"| {C.fmt(st['expectancy_r'],3)} | {C.fmt(st['total_r'],1)} "
            f"| {C.fmt(st['profit_factor'],2)} | {C.fmt(st['max_dd_r'],1)} "
            f"| {C.fmt(st['t_stat'],2)} | {C.fmt(st['tp_rate']*100,0)}% / "
            f"{C.fmt(st['sl_rate']*100,0)}% / {C.fmt(st['time_rate']*100,0)}% |")


def random_entry_null(prepared_by_sym: dict[str, list[PreparedDay]], args,
                      session_name: str, actual_expectancy: float,
                      n_perm: int = 150) -> dict:
    """Random direction + random entry bar on validation symbol-days only."""
    rng = random.Random(42)
    val_by_sym = {sym: [p for p in rows if 20240101 <= p[0] < 20260101]
                  for sym, rows in prepared_by_sym.items()}
    means = []
    for _ in range(n_perm):
        rs = []
        for sym, rows in val_by_sym.items():
            for day, or_high, or_low, window in rows:
                tr = simulate(day, sym, or_high, or_low, window, session_name, args.rr,
                              args.spread_pips, args.slippage_pips, args.buffer_pips,
                              random_entry=True, rng=rng)
                if tr is not None:
                    rs.append(tr["r"])
        if rs:
            means.append(C.mean(rs))
    means.sort()
    p = (1 + sum(1 for x in means if x >= actual_expectancy)) / (1 + len(means))
    return {"null_mean": C.mean(means), "null_p95": C.percentile(means, 0.95),
            "p_value": p, "n_perm": len(means)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", default="both",
                    help="ny, london, or both (comma-separated also accepted)")
    ap.add_argument("--or-minutes", type=int, default=60)
    ap.add_argument("--rr", type=float, default=2.0)
    ap.add_argument("--buffer-pips", type=float, default=0.0)
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--slippage-pips", type=float, default=0.2)
    ap.add_argument("--symbols", default=",".join(C.FX_SYMBOLS))
    ap.add_argument("--bars-dir", type=Path, default=C.BARS_DIR)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--no-null", action="store_true")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if args.session == "both":
        sessions = ["ny", "london"]
    else:
        sessions = [s.strip().lower() for s in args.session.split(",") if s.strip()]
    out_dir = args.out_dir or (C.OUT_ROOT / "orb")
    out_dir.mkdir(parents=True, exist_ok=True)

    report = [
        "# ORB research screen — M5",
        "",
        f"- Symbols: {', '.join(symbols)}",
        f"- OR minutes: {args.or_minutes}; RR: {args.rr}; buffer: {args.buffer_pips} pip",
        f"- Costs: spread {args.spread_pips} + slippage {args.slippage_pips} pips round trip",
        "- Splits: dev 2022-2023, val 2024-2025, holdout 2026",
        "- Intrabar rule: if SL and TP both touched in one bar, SL first (conservative)",
        "",
    ]
    all_summary = []
    all_trades = []

    for session_name in sessions:
        if session_name not in SESSIONS:
            print(f"unknown session {session_name}", file=sys.stderr)
            continue
        prepared_by_sym: dict[str, list[PreparedDay]] = {}
        trades_by_sym: dict[str, list[dict]] = {}
        session_trades: list[dict] = []
        for sym in symbols:
            path = C.bar_path(sym, "M5", args.bars_dir)
            if not path.exists():
                print(f"[skip] missing {path}", file=sys.stderr)
                continue
            prepared = prepare_session(sym, path, session_name, args.or_minutes)
            prepared_by_sym[sym] = prepared
            trades = []
            for day, or_high, or_low, window in prepared:
                tr = simulate(day, sym, or_high, or_low, window, session_name, args.rr,
                              args.spread_pips, args.slippage_pips, args.buffer_pips)
                if tr is not None:
                    trades.append(tr)
            trades_by_sym[sym] = trades
            session_trades.extend(trades)
        all_trades.extend(session_trades)

        report.append(f"## Session: {session_name} (OR {SESSIONS[session_name][0]//60:02d}:00 NY, {args.or_minutes} min)")
        report.append("")
        report.append("| group | n | win% | exp R | total R | PF | max DD R | t | TP/SL/TIME |")
        report.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|")
        for label, start, end in [("all", 0, 99999999)] + [(n, s, e) for n, s, e in C.SPLITS]:
            rows = [t for t in session_trades if start <= t["day"] < end]
            st = summarize(rows, label)
            all_summary.append({"session": session_name, **st})
            if st["n"]:
                report.append(fmt_stats_row(st))
        report.append("")
        report.append(f"### Per-symbol validation (session {session_name})")
        report.append("")
        report.append("| symbol | n | win% | exp R | total R | PF | max DD R | t |")
        report.append("|---|---:|---:|---:|---:|---:|---:|---:|")
        for sym in symbols:
            rows = [t for t in trades_by_sym.get(sym, []) if 20240101 <= t["day"] < 20260101]
            st = summarize(rows, sym)
            if st["n"]:
                report.append(f"| {sym} | {st['n']} | {C.fmt(st['win_rate']*100,1)}% "
                              f"| {C.fmt(st['expectancy_r'],3)} | {C.fmt(st['total_r'],1)} "
                              f"| {C.fmt(st['profit_factor'],2)} | {C.fmt(st['max_dd_r'],1)} "
                              f"| {C.fmt(st['t_stat'],2)} |")
        report.append("")
        # Direction split on validation only (all splits too noisy for screen)
        for label, cond in [("long(val)", lambda t: t["direction"] == 1),
                            ("short(val)", lambda t: t["direction"] == -1)]:
            rows = [t for t in session_trades if cond(t) and 20240101 <= t["day"] < 20260101]
            st = summarize(rows, label)
            all_summary.append({"session": session_name, "group": "direction", **st})
        if not args.no_null and session_trades:
            val_trades = [t for t in session_trades if 20240101 <= t["day"] < 20260101]
            actual_exp = C.mean([t["r"] for t in val_trades]) if val_trades else 0.0
            null = random_entry_null(prepared_by_sym, args, session_name, actual_exp, n_perm=150)
            report.extend([
                f"### Random-entry null (session {session_name}, validation sample)",
                "",
                f"- Actual validation expectancy: {C.fmt(actual_exp, 3)} R ({len(val_trades)} trades)",
                f"- Random direction + random entry bar on same validation days: mean {C.fmt(null['null_mean'], 3)} R, "
                f"95th pct {C.fmt(null['null_p95'], 3)} R, p-value {C.fmt(null['p_value'], 4)} ({null['n_perm']} draws)",
                "",
            ])

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    C.write_csv(out_dir / "summary.csv", [r for r in all_summary if r.get("n")])
    C.write_csv(out_dir / "trades.csv", all_trades,
                fieldnames=["symbol", "day", "session", "direction", "sig_minute",
                            "entry_minute", "or_width", "risk", "entry", "sl", "tp",
                            "exit", "exit_reason", "gross_r", "r"])
    C.write_json(out_dir / "summary.json", {"sessions": sessions, "or_minutes": args.or_minutes,
                                            "rr": args.rr, "spread_pips": args.spread_pips,
                                            "slippage_pips": args.slippage_pips,
                                            "rows": all_summary})
    print(f"Wrote {report_path}, summary.csv, trades.csv ({len(all_trades)} trades)")
    for r in all_summary:
        if r.get("label") in ("val", "all") and r.get("n"):
            print(f"{r['session']:>6} {r['label']:>4}: n={r['n']} win={r['win_rate']*100:.1f}% "
                  f"exp={r['expectancy_r']:.3f}R total={r['total_r']:.1f}R "
                  f"PF={r['profit_factor']:.2f} t={r['t_stat']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
