#!/usr/bin/env python3
"""Cheap research screen: D1 mean reversion on FX majors (meanrev-v0).

Signal at close t: rolling z-score of close versus its N-day SMA.
  z <= -k -> long at next day's open
  z >= +k -> short at next day's open
Exit at next day's open when z crosses exit_z (default 0) or max_hold days.

Costs: spread + slippage pips round trip, deducted once per trade.
No hard stop loss in this screen (see research/specs/meanrev_v0.md).

Usage:
  python3 scripts/research/study_meanrev.py
  python3 scripts/research/study_meanrev.py --grid
  python3 scripts/research/study_meanrev.py --n 20 --k 2.0 --max-hold 10
"""
from __future__ import annotations

import argparse
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C


def rolling_z(closes: list[float], n: int) -> list[float | None]:
    zs: list[float | None] = [None] * len(closes)
    if len(closes) < n or n < 2:
        return zs
    for i in range(n - 1, len(closes)):
        window = closes[i - n + 1:i + 1]
        m = sum(window) / n
        sd = statistics.stdev(window)
        zs[i] = (closes[i] - m) / sd if sd > 0 else 0.0
    return zs


def simulate_symbol(bars: list[tuple[int, float, float, float, float]], symbol: str,
                    n: int, k: float, max_hold: int, exit_z: float,
                    spread_pips: float, slippage_pips: float):
    """Simulate one symbol. Returns (trades, daily_returns_dict)."""
    days = [b[0] for b in bars]
    opens = [b[1] for b in bars]
    closes = [b[4] for b in bars]
    L = len(bars)
    zs = rolling_z(closes, n)
    pip = C.PIP_SIZE.get(symbol, 0.0001)
    cost_pips = spread_pips + slippage_pips

    trades = []
    daily: dict[int, float] = {}
    pos = 0
    entry_idx = -1
    entry_price = 0.0
    entry_day = 0
    cost_ret = 0.0
    exit_pending = False
    exit_reason = ""
    pending_entry = 0

    for i in range(L):
        ret = 0.0
        if pos != 0 and exit_pending:
            # Exit at open; capture overnight move from prior close.
            if i > 0 and closes[i - 1] > 0:
                ret += pos * (opens[i] / closes[i - 1] - 1.0)
            exit_price = opens[i]
            gross = pos * (exit_price / entry_price - 1.0)
            net = gross - cost_ret
            trades.append({
                "symbol": symbol,
                "entry_day": entry_day,
                "exit_day": days[i],
                "direction": pos,
                "entry_price": entry_price,
                "exit_price": exit_price,
                "hold_days": i - entry_idx,
                "gross_bps": gross * 1e4,
                "cost_bps": cost_ret * 1e4,
                "ret_bps": net * 1e4,
                "exit_reason": exit_reason,
            })
            pos = 0
            entry_idx = -1
            exit_pending = False
            exit_reason = ""
        elif pos == 0 and pending_entry != 0:
            pos = pending_entry
            pending_entry = 0
            entry_idx = i
            entry_day = days[i]
            entry_price = opens[i]
            cost_ret = cost_pips * pip / entry_price if entry_price > 0 else 0.0
            ret += pos * (closes[i] / opens[i] - 1.0) - cost_ret
        elif pos != 0:
            if i > 0 and closes[i - 1] > 0:
                ret += pos * (closes[i] / closes[i - 1] - 1.0)

        daily[days[i]] = ret

        # End-of-day decisions (executed at next day's open).
        if pos != 0:
            held_days = i - entry_idx + 1
            z = zs[i]
            z_exit = z is not None and ((pos == 1 and z >= exit_z) or (pos == -1 and z <= exit_z))
            hold_exit = held_days >= max_hold
            if (z_exit or hold_exit) and i + 1 < L:
                exit_pending = True
                exit_reason = "Z" if z_exit else "HOLD"
        else:
            if i + 1 < L and zs[i] is not None:
                z = zs[i]
                if z <= -k:
                    pending_entry = 1
                elif z >= k:
                    pending_entry = -1

    # Close any still-open position at the last close.
    if pos != 0:
        last = L - 1
        exit_price = closes[last]
        gross = pos * (exit_price / entry_price - 1.0)
        net = gross - cost_ret
        trades.append({
            "symbol": symbol,
            "entry_day": entry_day,
            "exit_day": days[last],
            "direction": pos,
            "entry_price": entry_price,
            "exit_price": exit_price,
            "hold_days": last - entry_idx + 1,
            "gross_bps": gross * 1e4,
            "cost_bps": cost_ret * 1e4,
            "ret_bps": net * 1e4,
            "exit_reason": "EOD",
        })
    return trades, daily


def trade_stats(trades: list[dict], label: str) -> dict:
    if not trades:
        return {"label": label, "n": 0}
    rs = [t["ret_bps"] for t in trades]
    wins = [r for r in rs if r > 0]
    losses = [r for r in rs if r < 0]
    return {
        "label": label,
        "n": len(rs),
        "win_rate": len(wins) / len(rs),
        "expectancy_bps": C.mean(rs),
        "gross_bps": C.mean([t["gross_bps"] for t in trades]),
        "cost_bps": C.mean([t["cost_bps"] for t in trades]),
        "total_bps": sum(rs),
        "profit_factor": C.profit_factor(rs),
        "max_dd_bps": C.cumulative_max_drawdown(rs),
        "t_stat": C.t_stat(rs),
        "avg_hold": C.mean([t["hold_days"] for t in trades]),
        "z_exit_rate": sum(1 for t in trades if t["exit_reason"] == "Z") / len(rs),
    }


def portfolio_stats(daily_by_sym: dict[str, dict[int, float]], label: str,
                    start_day: int, end_day: int, periods: float = 252.0) -> dict:
    if not daily_by_sym:
        return {"label": label, "n": 0}
    common_start = max(min(d.keys()) for d in daily_by_sym.values())
    common_end = min(max(d.keys()) for d in daily_by_sym.values())
    start = max(start_day, common_start)
    end = min(end_day, common_end + 1)
    days = sorted(day for day in set.intersection(*(set(d.keys()) for d in daily_by_sym.values()))
                  if start <= day < end)
    if not days:
        return {"label": label, "n": 0}
    rets = []
    for day in days:
        vals = [daily_by_sym[s][day] for s in daily_by_sym]
        rets.append(sum(vals) / len(vals))
    eq = C.equity_curve(rets)
    dd, _ = C.max_drawdown(eq)
    return {
        "label": label,
        "n": len(rets),
        "mean_daily": C.mean(rets),
        "t_stat": C.t_stat(rets),
        "sharpe": C.annualised_sharpe(rets, periods),
        "ann_return": C.mean(rets) * periods,
        "max_dd": dd,
        "hit_rate": sum(1 for r in rets if r > 0) / len(rets),
        "total_return": eq[-1] - 1.0,
    }


def z_bucket_diagnostic(bars_by_sym: dict[str, list], n: int, max_day: int) -> list[dict]:
    """Mean forward 1d/5d returns by z bucket over dev+val (days < max_day)."""
    buckets = [
        ("z<=-2", lambda z: z <= -2.0),
        ("-2<z<=-1", lambda z: -2.0 < z <= -1.0),
        ("-1<z<0", lambda z: -1.0 < z < 0.0),
        ("0<=z<1", lambda z: 0.0 <= z < 1.0),
        ("1<=z<2", lambda z: 1.0 <= z < 2.0),
        ("z>=2", lambda z: z >= 2.0),
    ]
    acc = {name: {"fwd1": [], "fwd5": []} for name, _ in buckets}
    for sym, bars in bars_by_sym.items():
        closes = [b[4] for b in bars]
        days = [b[0] for b in bars]
        zs = rolling_z(closes, n)
        for i, z in enumerate(zs):
            if z is None or i + 5 >= len(bars) or days[i] >= max_day:
                continue
            fwd1 = closes[i + 1] / closes[i] - 1.0 if closes[i] else 0.0
            fwd5 = closes[i + 5] / closes[i] - 1.0 if closes[i] else 0.0
            for name, cond in buckets:
                if cond(z):
                    acc[name]["fwd1"].append(fwd1 * 1e4)
                    acc[name]["fwd5"].append(fwd5 * 1e4)
                    break
    out = []
    for name, _ in buckets:
        f1, f5 = acc[name]["fwd1"], acc[name]["fwd5"]
        out.append({
            "bucket": name, "n": len(f1),
            "fwd1_bps": C.mean(f1) if f1 else 0.0,
            "fwd1_t": C.t_stat(f1) if f1 else 0.0,
            "fwd5_bps": C.mean(f5) if f5 else 0.0,
            "fwd5_t": C.t_stat(f5) if f5 else 0.0,
        })
    return out


def random_entry_null(bars_by_sym: dict[str, list], trades_by_sym: dict[str, list],
                      n: int, spread_pips: float, slippage_pips: float,
                      n_rep: int = 300) -> dict:
    """Random entry day with same per-symbol count, direction mix and hold distribution."""
    all_rs = [t["ret_bps"] for ts in trades_by_sym.values() for t in ts]
    if not all_rs:
        return {"actual_bps": 0.0, "null_mean_bps": 0.0, "p_value": 1.0, "n_rep": 0}
    actual = C.mean(all_rs)
    rng = random.Random(42)
    means = []
    for _ in range(n_rep):
        rs = []
        for sym, ts in trades_by_sym.items():
            if not ts:
                continue
            bars = bars_by_sym[sym]
            opens = [b[1] for b in bars]
            days = [b[0] for b in bars]
            pip = C.PIP_SIZE.get(sym, 0.0001)
            for t in ts:
                hold = max(1, int(t["hold_days"]))
                lo = n + 1
                hi = len(opens) - hold - 2
                if hi <= lo:
                    continue
                idx = rng.randrange(lo, hi)
                exit_idx = idx + hold
                entry = opens[idx]
                exitp = opens[exit_idx]
                if entry <= 0 or exitp <= 0:
                    continue
                cost = (spread_pips + slippage_pips) * pip / entry
                rs.append((t["direction"] * (exitp / entry - 1.0) - cost) * 1e4)
        if rs:
            means.append(C.mean(rs))
    means.sort()
    p = (1 + sum(1 for x in means if x >= actual)) / (1 + len(means))
    return {"actual_bps": actual, "null_mean_bps": C.mean(means),
            "null_p95_bps": C.percentile(means, 0.95), "p_value": p, "n_rep": len(means)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(C.FX_SYMBOLS))
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--k", type=float, default=2.0)
    ap.add_argument("--max-hold", type=int, default=10)
    ap.add_argument("--exit-z", type=float, default=0.0)
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--slippage-pips", type=float, default=0.2)
    ap.add_argument("--bars-dir", type=Path, default=C.BARS_DIR)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--grid", action="store_true")
    ap.add_argument("--no-null", action="store_true")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    out_dir = args.out_dir or (C.OUT_ROOT / "meanrev")
    out_dir.mkdir(parents=True, exist_ok=True)

    bars_by_sym: dict[str, list] = {}
    for sym in symbols:
        path = C.bar_path(sym, "D1", args.bars_dir)
        if not path.exists():
            print(f"[skip] missing {path}", file=sys.stderr)
            continue
        bars = C.load_d1_bars(path)
        if len(bars) > 100:
            bars_by_sym[sym] = bars
    if not bars_by_sym:
        print("No D1 bars loaded; run scripts/export_research_data.py first.", file=sys.stderr)
        return 2

    def run_config(n: int, k: float, max_hold: int):
        trades_by_sym = {}
        daily_by_sym = {}
        for sym, bars in bars_by_sym.items():
            ts, daily = simulate_symbol(bars, sym, n, k, max_hold, args.exit_z,
                                        args.spread_pips, args.slippage_pips)
            trades_by_sym[sym] = ts
            daily_by_sym[sym] = daily
        return trades_by_sym, daily_by_sym

    # Primary config detailed report
    trades_by_sym, daily_by_sym = run_config(args.n, args.k, args.max_hold)
    all_trades = [t for ts in trades_by_sym.values() for t in ts]
    report = [
        f"# Mean-reversion research screen — D1 (meanrev-v0)",
        "",
        f"- Symbols: {', '.join(sorted(bars_by_sym))}",
        f"- Primary: N={args.n}, k={args.k}, exit_z={args.exit_z}, max_hold={args.max_hold}",
        f"- Costs: spread {args.spread_pips} + slippage {args.slippage_pips} pips round trip",
        "- Entry next open after z threshold; exit next open on z-cross or max hold; no hard stop in v0",
        "- Splits: dev 2022-2023, val 2024-2025, holdout 2026",
        "",
        "## Primary pooled trade stats",
        "",
        "| split | n | win% | exp bps | gross bps | cost bps | total bps | PF | max DD bps | t | avg hold | z-exit% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    primary_rows = []
    for label, start, end in [("all", 0, 99999999)] + [(x, s, e) for x, s, e in C.SPLITS]:
        rows = [t for t in all_trades if start <= t["entry_day"] < end]
        st = trade_stats(rows, label)
        primary_rows.append(st)
        if st["n"]:
            report.append(
                f"| {label} | {st['n']} | {C.fmt(st['win_rate']*100,1)}% "
                f"| {C.fmt(st['expectancy_bps'],2)} | {C.fmt(st['gross_bps'],2)} "
                f"| {C.fmt(st['cost_bps'],2)} | {C.fmt(st['total_bps'],1)} "
                f"| {C.fmt(st['profit_factor'],2)} | {C.fmt(st['max_dd_bps'],1)} "
                f"| {C.fmt(st['t_stat'],2)} | {C.fmt(st['avg_hold'],1)} "
                f"| {C.fmt(st['z_exit_rate']*100,0)}% |"
            )
    report.extend(["", "## Primary equal-weight daily portfolio", "",
                   "| split | days | mean daily | t | Sharpe | ann return | max DD | hit% |",
                   "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for label, start, end in [("all", 0, 99999999)] + [(x, s, e) for x, s, e in C.SPLITS]:
        st = portfolio_stats(daily_by_sym, label, start, end)
        if st["n"]:
            report.append(
                f"| {label} | {st['n']} | {C.fmt(st['mean_daily'],6)} "
                f"| {C.fmt(st['t_stat'],2)} | {C.fmt(st['sharpe'],2)} "
                f"| {C.fmt(st['ann_return']*100,2)}% | {C.fmt(st['max_dd']*100,2)}% "
                f"| {C.fmt(st['hit_rate']*100,1)}% |"
            )
    report.extend(["", f"## Per-symbol validation (N={args.n}, k={args.k}, max_hold={args.max_hold})", "",
                   "| symbol | n | win% | exp bps | total bps | PF | max DD bps | t |",
                   "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for sym in sorted(bars_by_sym):
        rows = [t for t in trades_by_sym[sym] if 20240101 <= t["entry_day"] < 20260101]
        st = trade_stats(rows, sym)
        if st["n"]:
            report.append(
                f"| {sym} | {st['n']} | {C.fmt(st['win_rate']*100,1)}% "
                f"| {C.fmt(st['expectancy_bps'],2)} | {C.fmt(st['total_bps'],1)} "
                f"| {C.fmt(st['profit_factor'],2)} | {C.fmt(st['max_dd_bps'],1)} "
                f"| {C.fmt(st['t_stat'],2)} |"
            )
    report.append("")

    # Direction breakdown for primary (validation + all)
    report.extend([f"## Direction breakdown (N={args.n}, k={args.k}, max_hold={args.max_hold})", "",
                   "| group | n | win% | exp bps | total bps | PF | max DD bps | t |",
                   "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for label, cond, start, end in [
        ("long all", lambda t: t["direction"] == 1, 0, 99999999),
        ("short all", lambda t: t["direction"] == -1, 0, 99999999),
        ("long val", lambda t: t["direction"] == 1, 20240101, 20260101),
        ("short val", lambda t: t["direction"] == -1, 20240101, 20260101),
    ]:
        rows = [t for t in all_trades if cond(t) and start <= t["entry_day"] < end]
        st = trade_stats(rows, label)
        if st["n"]:
            report.append(
                f"| {label} | {st['n']} | {C.fmt(st['win_rate']*100,1)}% "
                f"| {C.fmt(st['expectancy_bps'],2)} | {C.fmt(st['total_bps'],1)} "
                f"| {C.fmt(st['profit_factor'],2)} | {C.fmt(st['max_dd_bps'],1)} "
                f"| {C.fmt(st['t_stat'],2)} |"
            )
    report.append("")

    # z-score bucket diagnostic
    diag = z_bucket_diagnostic(bars_by_sym, args.n, 20260101)
    report.extend(["## Z-score bucket diagnostic (dev+val, forward returns)", "",
                   "| z bucket | n | fwd 1d bps | t | fwd 5d bps | t |",
                   "|---|---:|---:|---:|---:|---:|"])
    for r in diag:
        report.append(f"| {r['bucket']} | {r['n']} | {C.fmt(r['fwd1_bps'],2)} "
                      f"| {C.fmt(r['fwd1_t'],2)} | {C.fmt(r['fwd5_bps'],2)} "
                      f"| {C.fmt(r['fwd5_t'],2)} |")
    report.append("")

    # Null
    if not args.no_null:
        null = random_entry_null(bars_by_sym, trades_by_sym, args.n,
                                 args.spread_pips, args.slippage_pips)
        report.extend([
            "## Random-entry null (primary)",
            "",
            f"- Actual mean trade return: {C.fmt(null['actual_bps'],2)} bps",
            f"- Random entry days matched count/direction/hold: mean {C.fmt(null['null_mean_bps'],2)} bps, "
            f"95th pct {C.fmt(null['null_p95_bps'],2)} bps, p-value {C.fmt(null['p_value'],4)} "
            f"({null['n_rep']} draws)",
            "",
        ])

    # Parameter grid across all splits (selection uses validation only).
    grid_rows = []
    if args.grid:
        ns = [10, 20, 50]
        ks = [1.5, 2.0, 2.5]
        holds = [5, 10, 20]
        report.extend(["## Parameter neighbour grid", "",
                       "Pre-registered neighbourhood: N in {10,20,50}, k in {1.5,2.0,2.5}, max_hold in {5,10,20}.", "",
                       "| N | k | max_hold | dev n/exp/t | val n/exp/t | holdout n/exp/t | val PF | val portfolio Sharpe | val max DD bps |",
                       "|---:|---:|---:|---|---|---|---:|---:|---:|"])
        for n in ns:
            for k in ks:
                for hold in holds:
                    ts_by, dly = run_config(n, k, hold)
                    all_t = [t for ts in ts_by.values() for t in ts]
                    split_stats = {}
                    for sname, s0, s1 in C.SPLITS:
                        rows = [t for t in all_t if s0 <= t["entry_day"] < s1]
                        split_stats[sname] = trade_stats(rows, sname)
                    val_st = split_stats["val"]
                    val_pst = portfolio_stats(dly, "val", 20240101, 20260101)
                    row = {"N": n, "k": k, "max_hold": hold}
                    for sname in ("dev", "val", "holdout"):
                        s = split_stats[sname]
                        row[f"{sname}_n"] = s.get("n", 0)
                        row[f"{sname}_exp_bps"] = s.get("expectancy_bps", 0.0)
                        row[f"{sname}_t"] = s.get("t_stat", 0.0)
                        row[f"{sname}_pf"] = s.get("profit_factor", 0.0)
                        row[f"{sname}_total_bps"] = s.get("total_bps", 0.0)
                        row[f"{sname}_max_dd_bps"] = s.get("max_dd_bps", 0.0)
                    row["val_portfolio_sharpe"] = val_pst.get("sharpe", 0.0)
                    row["val_portfolio_ann_return"] = val_pst.get("ann_return", 0.0)
                    grid_rows.append(row)
                    if val_st["n"]:
                        report.append(
                            f"| {n} | {k:.1f} | {hold} "
                            f"| {row['dev_n']} / {C.fmt(row['dev_exp_bps'],1)} / {C.fmt(row['dev_t'],2)} "
                            f"| {row['val_n']} / {C.fmt(row['val_exp_bps'],1)} / {C.fmt(row['val_t'],2)} "
                            f"| {row['holdout_n']} / {C.fmt(row['holdout_exp_bps'],1)} / {C.fmt(row['holdout_t'],2)} "
                            f"| {C.fmt(row['val_pf'],2)} | {C.fmt(row['val_portfolio_sharpe'],2)} "
                            f"| {C.fmt(row['val_max_dd_bps'],0)} |"
                        )
        report.append("")
        pos_val = sum(1 for r in grid_rows if r.get("val_n") and r["val_exp_bps"] > 0)
        pos_all = sum(1 for r in grid_rows
                      if r.get("val_n") and r["dev_exp_bps"] > 0
                      and r["val_exp_bps"] > 0 and r["holdout_exp_bps"] > 0)
        report.append(f"Positive validation-expectancy cells: {pos_val}/{len(grid_rows)}")
        report.append(f"Positive in dev + val + holdout: {pos_all}/{len(grid_rows)}")
        report.append("")

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    C.write_csv(out_dir / "summary.csv", primary_rows)
    C.write_csv(out_dir / "trades.csv", all_trades,
                fieldnames=["symbol", "entry_day", "exit_day", "direction",
                            "entry_price", "exit_price", "hold_days", "gross_bps",
                            "cost_bps", "ret_bps", "exit_reason"])
    C.write_csv(out_dir / "grid.csv", grid_rows)
    C.write_json(out_dir / "summary.json", {
        "primary": {"N": args.n, "k": args.k, "max_hold": args.max_hold,
                    "exit_z": args.exit_z, "spread_pips": args.spread_pips,
                    "slippage_pips": args.slippage_pips},
        "primary_rows": primary_rows, "diagnostic": diag, "grid": grid_rows,
    })
    print(f"Wrote {report_path}, summary.csv, trades.csv" + (", grid.csv" if grid_rows else ""))
    for r in primary_rows:
        if r.get("n"):
            print(f"meanrev {r['label']:>7}: n={r['n']} win={r['win_rate']*100:.1f}% "
                  f"exp={r['expectancy_bps']:.2f}bps PF={r['profit_factor']:.2f} "
                  f"t={r['t_stat']:.2f} maxDD={r['max_dd_bps']:.1f}bps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
