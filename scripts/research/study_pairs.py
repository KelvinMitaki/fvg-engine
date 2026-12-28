#!/usr/bin/env python3
"""Cheap research screen: cross-pair relative value on derived FX crosses (pairs-v0).

Spreads from FX7 D1 bars (hedge ratio fixed at 1):
  EURGBP = EURUSD / GBPUSD  -> legs: +EURUSD, -GBPUSD
  AUDNZD = AUDUSD / NZDUSD  -> legs: +AUDUSD, -NZDUSD
  EURCHF = EURUSD * USDCHF  -> legs: +EURUSD, +USDCHF

Signal at close t: rolling z-score of log spread vs its N-day mean/std.
  z <= -k -> long spread (next open); z >= +k -> short spread (next open).
Exit at next open when z crosses 0 or after max_hold days.
Costs: spread + slippage pips per unit notional traded on each leg at entry/exit.

See research/specs/pairs_v0.md and docs/STRATEGY_RESEARCH.md. Screen only,
not a promotion decision.

Usage:
  python3 scripts/research/study_pairs.py
  python3 scripts/research/study_pairs.py --grid
  python3 scripts/research/study_pairs.py --spread-pips 2.0 --no-null
"""
from __future__ import annotations

import argparse
import math
import random
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C

SPREADS = [
    {"name": "EURGBP", "legs": [("EURUSD", +1), ("GBPUSD", -1)]},
    {"name": "AUDNZD", "legs": [("AUDUSD", +1), ("NZDUSD", -1)]},
    {"name": "EURCHF", "legs": [("EURUSD", +1), ("USDCHF", +1)]},
]

NEEDED_SYMBOLS = sorted({sym for sp in SPREADS for sym, _ in sp["legs"]})


def load_panel(bars_dir: Path):
    pair_data: dict[str, dict[int, tuple[float, float]]] = {}
    for sym in NEEDED_SYMBOLS:
        path = C.bar_path(sym, "D1", bars_dir)
        if not path.exists():
            raise FileNotFoundError(path)
        bars = C.load_d1_bars(path)
        if len(bars) < 100:
            raise ValueError(f"too few bars for {sym}: {len(bars)}")
        pair_data[sym] = {day: (o, c) for day, o, _h, _l, c in bars}
    days = sorted(set.intersection(*(set(d.keys()) for d in pair_data.values())))
    spreads = []
    for sp in SPREADS:
        legs = []
        for sym, sign in sp["legs"]:
            opens = [pair_data[sym][day][0] for day in days]
            closes = [pair_data[sym][day][1] for day in days]
            legs.append({
                "sym": sym, "sign": sign,
                "open": opens, "close": closes,
                "pip": C.PIP_SIZE.get(sym, 0.0001),
            })
        spreads.append({"name": sp["name"], "legs": legs})
    return days, spreads


def rolling_z(series: list[float], n: int) -> list[float | None]:
    zs: list[float | None] = [None] * len(series)
    if len(series) < n or n < 2:
        return zs
    for i in range(n - 1, len(series)):
        window = series[i - n + 1:i + 1]
        m = sum(window) / n
        sd = statistics.stdev(window)
        zs[i] = (series[i] - m) / sd if sd > 0 else 0.0
    return zs


def spread_close_log(legs, i: int) -> float:
    return sum(leg["sign"] * math.log(leg["close"][i]) for leg in legs)


def spread_period_return(legs, i: int) -> float:
    """Simple open(i) -> open(i+1) spread return."""
    out = 0.0
    for leg in legs:
        out += leg["sign"] * (leg["open"][i + 1] / leg["open"][i] - 1.0)
    return out


def leg_cost_frac(leg, i: int, spread_pips: float, slippage_pips: float) -> float:
    return (spread_pips + slippage_pips) * leg["pip"] / leg["open"][i]


def simulate_spread(days: list[int], spread: dict, n: int, k: float, max_hold: int,
                    exit_z: float, spread_pips: float, slippage_pips: float):
    legs = spread["legs"]
    N = len(days)
    s_close = [spread_close_log(legs, i) for i in range(N)]
    zs = rolling_z(s_close, n)
    trades = []
    in_pos = False
    direction = 0
    entry_signal_t = -1
    entry_idx = -1
    last_exit_idx = -1

    for t in range(n - 1, N - 1):
        z = zs[t]
        if in_pos:
            held_days = t - entry_signal_t
            z_exit = z is not None and ((direction == 1 and z >= exit_z) or
                                        (direction == -1 and z <= exit_z))
            if (z_exit or held_days >= max_hold) and t + 1 < N:
                exit_idx = t + 1
                _close_trade(days, spread, trades, direction, entry_idx, exit_idx,
                             "Z" if z_exit else "HOLD", spread_pips, slippage_pips)
                in_pos = False
                last_exit_idx = exit_idx
        else:
            if z is not None and t + 1 < N:
                if z <= -k:
                    in_pos, direction = True, 1
                    entry_signal_t, entry_idx = t, t + 1
                elif z >= k:
                    in_pos, direction = True, -1
                    entry_signal_t, entry_idx = t, t + 1

    if in_pos and entry_idx < N - 1:
        _close_trade(days, spread, trades, direction, entry_idx, N - 1, "EOD",
                     spread_pips, slippage_pips)

    # Daily attribution per spread: days[0..N-2], flat days = 0.
    daily: dict[int, float] = {days[i]: 0.0 for i in range(N - 1)}
    for tr in trades:
        entry_idx = tr.pop("_entry_idx")
        exit_idx = tr.pop("_exit_idx")
        dir = tr.pop("_direction")
        cost_total = tr["cost_bps"] / 1e4
        entry_cost = 0.5 * sum(leg_cost_frac(leg, entry_idx, spread_pips, slippage_pips)
                               for leg in legs)
        exit_cost = cost_total - entry_cost
        for i in range(entry_idx, exit_idx):
            daily[days[i]] += 0.5 * dir * spread_period_return(legs, i)
        daily[days[entry_idx]] -= entry_cost
        daily[days[exit_idx - 1]] -= exit_cost
    return trades, daily


def _close_trade(days, spread, trades, direction, entry_idx, exit_idx, reason,
                 spread_pips, slippage_pips):
    legs = spread["legs"]
    if exit_idx <= entry_idx:
        return
    spread_ret = sum(leg["sign"] * (leg["open"][exit_idx] / leg["open"][entry_idx] - 1.0)
                     for leg in legs)
    gross = 0.5 * direction * spread_ret
    entry_cost = 0.5 * sum(leg_cost_frac(leg, entry_idx, spread_pips, slippage_pips)
                           for leg in legs)
    exit_cost = 0.5 * sum(leg_cost_frac(leg, exit_idx, spread_pips, slippage_pips)
                          for leg in legs)
    cost = entry_cost + exit_cost
    net = gross - cost
    trades.append({
        "spread": spread["name"],
        "entry_day": days[entry_idx],
        "exit_day": days[exit_idx],
        "direction": direction,
        "hold_days": exit_idx - entry_idx,
        "gross_bps": gross * 1e4,
        "cost_bps": cost * 1e4,
        "ret_bps": net * 1e4,
        "exit_reason": reason,
        "_entry_idx": entry_idx,
        "_exit_idx": exit_idx,
        "_direction": direction,
    })


def trade_stats(trades: list[dict], label: str) -> dict:
    if not trades:
        return {"label": label, "n": 0}
    rs = [t["ret_bps"] for t in trades]
    return {
        "label": label,
        "n": len(rs),
        "win_rate": sum(1 for r in rs if r > 0) / len(rs),
        "expectancy_bps": C.mean(rs),
        "gross_bps": C.mean([t["gross_bps"] for t in trades]),
        "cost_bps": C.mean([t["cost_bps"] for t in trades]),
        "total_bps": sum(rs),
        "profit_factor": C.profit_factor(rs),
        "max_dd_bps": C.cumulative_max_drawdown(rs),
        "t_stat": C.t_stat(rs),
        "avg_hold": C.mean([t["hold_days"] for t in trades]),
    }


def portfolio_stats(daily_by_spread: dict[str, dict[int, float]], label: str,
                    start_day: int, end_day: int) -> dict:
    if not daily_by_spread:
        return {"label": label, "n": 0}
    common_days = set.intersection(*(set(d.keys()) for d in daily_by_spread.values()))
    days = sorted(d for d in common_days if start_day <= d < end_day)
    if not days:
        return {"label": label, "n": 0}
    rets = [sum(daily_by_spread[s][d] for s in daily_by_spread) / len(daily_by_spread)
            for d in days]
    eq = C.equity_curve(rets)
    dd, _ = C.max_drawdown(eq)
    return {
        "label": label,
        "n": len(rets),
        "mean_daily_bps": C.mean(rets) * 1e4,
        "t_stat": C.t_stat(rets),
        "sharpe": C.annualised_sharpe(rets, 252),
        "ann_return": C.mean(rets) * 252,
        "max_dd": dd,
        "hit_rate": sum(1 for r in rets if r > 0) / len(rets),
        "total_return": eq[-1] - 1.0,
    }


def z_bucket_diagnostic(days, spreads, n: int, max_day: int) -> list[dict]:
    buckets = [
        ("z<=-2", lambda z: z <= -2.0),
        ("-2<z<=-1", lambda z: -2.0 < z <= -1.0),
        ("-1<z<0", lambda z: -1.0 < z < 0.0),
        ("0<=z<1", lambda z: 0.0 <= z < 1.0),
        ("1<=z<2", lambda z: 1.0 <= z < 2.0),
        ("z>=2", lambda z: z >= 2.0),
    ]
    acc = {name: {"fwd1": [], "fwd5": []} for name, _ in buckets}
    for sp in spreads:
        legs = sp["legs"]
        N = len(days)
        s_close = [spread_close_log(legs, i) for i in range(N)]
        zs = rolling_z(s_close, n)
        for i, z in enumerate(zs):
            if z is None or i + 5 >= N or days[i] >= max_day:
                continue
            # Forward spread return (log difference) in bps.
            fwd1 = (s_close[i + 1] - s_close[i]) * 1e4
            fwd5 = (s_close[i + 5] - s_close[i]) * 1e4
            for name, cond in buckets:
                if cond(z):
                    acc[name]["fwd1"].append(fwd1)
                    acc[name]["fwd5"].append(fwd5)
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


def random_entry_null(days, spreads, trades_by_spread, n: int, args,
                      n_rep: int = 300) -> dict:
    all_rs = [t["ret_bps"] for ts in trades_by_spread.values() for t in ts]
    if not all_rs:
        return {"actual_bps": 0.0, "null_mean_bps": 0.0, "p_value": 1.0, "n_rep": 0}
    actual = C.mean(all_rs)
    rng = random.Random(42)
    N = len(days)
    sp_by_name = {sp["name"]: sp for sp in spreads}
    means = []
    for _ in range(n_rep):
        rs = []
        for name, trs in trades_by_spread.items():
            if not trs:
                continue
            legs = sp_by_name[name]["legs"]
            for tr in trs:
                hold = max(1, int(tr["hold_days"]))
                lo = n + 1
                hi = N - hold - 2
                if hi <= lo:
                    continue
                idx = rng.randrange(lo, hi)
                exit_idx = idx + hold
                spread_ret = sum(leg["sign"] * (leg["open"][exit_idx] / leg["open"][idx] - 1.0)
                                 for leg in legs)
                cost = 0.5 * sum(leg_cost_frac(leg, idx, args.spread_pips, args.slippage_pips)
                                 + leg_cost_frac(leg, exit_idx, args.spread_pips, args.slippage_pips)
                                 for leg in legs)
                rs.append((0.5 * tr["direction"] * spread_ret - cost) * 1e4)
        if rs:
            means.append(C.mean(rs))
    means.sort()
    p = (1 + sum(1 for x in means if x >= actual)) / (1 + len(means))
    return {"actual_bps": actual, "null_mean_bps": C.mean(means),
            "null_p95_bps": C.percentile(means, 0.95), "p_value": p,
            "n_rep": len(means)}


def main() -> int:
    ap = argparse.ArgumentParser()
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
    out_dir = args.out_dir or (C.OUT_ROOT / "pairs")
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        days, spreads = load_panel(args.bars_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Data error: {exc}; run scripts/export_research_data.py first.", file=sys.stderr)
        return 2

    def run_config(n: int, k: float, max_hold: int):
        trades_by = {}
        daily_by = {}
        for sp in spreads:
            tr, daily = simulate_spread(days, sp, n, k, max_hold, args.exit_z,
                                        args.spread_pips, args.slippage_pips)
            trades_by[sp["name"]] = tr
            daily_by[sp["name"]] = daily
        return trades_by, daily_by

    trades_by, daily_by = run_config(args.n, args.k, args.max_hold)
    all_trades = [t for ts in trades_by.values() for t in ts]
    report = [
        "# Cross-pair relative value screen — D1 (pairs-v0)",
        "",
        f"- Spreads: {', '.join(sp['name'] for sp in spreads)}",
        f"- Aligned days: {len(days)} ({days[0]} .. {days[-1]})",
        f"- Primary: N={args.n}, k={args.k}, exit_z={args.exit_z}, max_hold={args.max_hold}",
        f"- Costs: {args.spread_pips} spread + {args.slippage_pips} slippage pips per leg per unit traded",
        "- Entry/exit next open; one position per spread; no hard stop in v0",
        "- Splits: dev 2022-2023, val 2024-2025, holdout 2026",
        "",
        "## Primary pooled trade stats",
        "",
        "| split | n | win% | exp bps | gross bps | cost bps | total bps | PF | max DD bps | t | avg hold |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    summary_rows = []
    for label, start, end in [("all", 0, 99999999)] + [(x, s, e) for x, s, e in C.SPLITS]:
        rows = [t for t in all_trades if start <= t["entry_day"] < end]
        st = trade_stats(rows, label)
        summary_rows.append(st)
        if st["n"]:
            report.append(
                f"| {label} | {st['n']} | {C.fmt(st['win_rate']*100,1)}% "
                f"| {C.fmt(st['expectancy_bps'],2)} | {C.fmt(st['gross_bps'],2)} "
                f"| {C.fmt(st['cost_bps'],2)} | {C.fmt(st['total_bps'],1)} "
                f"| {C.fmt(st['profit_factor'],2)} | {C.fmt(st['max_dd_bps'],1)} "
                f"| {C.fmt(st['t_stat'],2)} | {C.fmt(st['avg_hold'],1)} |"
            )
    report.extend(["", "## Primary equal-weight multi-spread daily portfolio", "",
                   "| split | days | mean daily bps | t | Sharpe | ann return | max DD | hit% |",
                   "|---|---:|---:|---:|---:|---:|---:|---:|"])
    for label, start, end in [("all", 0, 99999999)] + [(x, s, e) for x, s, e in C.SPLITS]:
        st = portfolio_stats(daily_by, label, start, end)
        if st["n"]:
            report.append(
                f"| {label} | {st['n']} | {C.fmt(st['mean_daily_bps'],2)} "
                f"| {C.fmt(st['t_stat'],2)} | {C.fmt(st['sharpe'],2)} "
                f"| {C.fmt(st['ann_return']*100,2)}% | {C.fmt(st['max_dd']*100,2)}% "
                f"| {C.fmt(st['hit_rate']*100,1)}% |"
            )
    report.extend(["", "## Per-spread validation", "",
                   "| spread | n | win% | exp bps | gross bps | cost bps | PF | max DD bps | t |",
                   "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
    for sp in spreads:
        rows = [t for t in trades_by[sp["name"]]
                if 20240101 <= t["entry_day"] < 20260101]
        st = trade_stats(rows, sp["name"])
        if st["n"]:
            report.append(
                f"| {sp['name']} | {st['n']} | {C.fmt(st['win_rate']*100,1)}% "
                f"| {C.fmt(st['expectancy_bps'],2)} | {C.fmt(st['gross_bps'],2)} "
                f"| {C.fmt(st['cost_bps'],2)} | {C.fmt(st['profit_factor'],2)} "
                f"| {C.fmt(st['max_dd_bps'],1)} | {C.fmt(st['t_stat'],2)} |"
            )
    report.append("")

    diag = z_bucket_diagnostic(days, spreads, args.n, 20260101)
    report.extend(["## Spread z-score bucket diagnostic (dev+val, forward spread returns)", "",
                   "| z bucket | n | fwd 1d bps | t | fwd 5d bps | t |",
                   "|---|---:|---:|---:|---:|---:|"])
    for r in diag:
        report.append(f"| {r['bucket']} | {r['n']} | {C.fmt(r['fwd1_bps'],2)} "
                      f"| {C.fmt(r['fwd1_t'],2)} | {C.fmt(r['fwd5_bps'],2)} "
                      f"| {C.fmt(r['fwd5_t'],2)} |")
    report.append("")

    if not args.no_null:
        null = random_entry_null(days, spreads, trades_by, args.n, args)
        report.extend([
            "## Random-entry null (primary)",
            "",
            f"- Actual mean trade return: {C.fmt(null['actual_bps'],2)} bps",
            f"- Random entry days matched count/direction/hold: mean {C.fmt(null['null_mean_bps'],2)} bps, "
            f"95th pct {C.fmt(null['null_p95_bps'],2)} bps, p-value {C.fmt(null['p_value'],4)} "
            f"({null['n_rep']} draws)",
            "",
        ])

    grid_rows = []
    if args.grid:
        report.extend(["## Parameter neighbour grid", "",
                       "Pre-registered: N in {20,60} x k in {1.5,2.0} x max_hold in {10,20}.", "",
                       "| N | k | max_hold | dev n/exp/t | val n/exp/t | holdout n/exp/t | val Sharpe | val max DD |",
                       "|---:|---:|---:|---|---|---|---:|---:|"])
        for n in (20, 60):
            for k in (1.5, 2.0):
                for hold in (10, 20):
                    tb, dly = run_config(n, k, hold)
                    all_t = [t for ts in tb.values() for t in ts]
                    rec = {"N": n, "k": k, "max_hold": hold}
                    for sname, s0, s1 in C.SPLITS:
                        rows = [t for t in all_t if s0 <= t["entry_day"] < s1]
                        st = trade_stats(rows, sname)
                        rec[f"{sname}_n"] = st.get("n", 0)
                        rec[f"{sname}_exp_bps"] = st.get("expectancy_bps", 0.0)
                        rec[f"{sname}_t"] = st.get("t_stat", 0.0)
                        pst = portfolio_stats(dly, sname, s0, s1)
                        rec[f"{sname}_sharpe"] = pst.get("sharpe", 0.0)
                        rec[f"{sname}_max_dd"] = pst.get("max_dd", 0.0)
                    grid_rows.append(rec)
                    report.append(
                        f"| {n} | {k:.1f} | {hold} "
                        f"| {rec['dev_n']} / {C.fmt(rec['dev_exp_bps'],2)} / {C.fmt(rec['dev_t'],2)} "
                        f"| {rec['val_n']} / {C.fmt(rec['val_exp_bps'],2)} / {C.fmt(rec['val_t'],2)} "
                        f"| {rec['holdout_n']} / {C.fmt(rec['holdout_exp_bps'],2)} / {C.fmt(rec['holdout_t'],2)} "
                        f"| {C.fmt(rec['val_sharpe'],2)} | {C.fmt(rec['val_max_dd']*100,2)}% |"
                    )
        pos_val = sum(1 for r in grid_rows if r["val_n"] and r["val_exp_bps"] > 0)
        pos_all = sum(1 for r in grid_rows if r["val_n"] and r["dev_exp_bps"] > 0
                      and r["val_exp_bps"] > 0 and r["holdout_exp_bps"] > 0)
        report.append("")
        report.append(f"Positive validation-expectancy cells: {pos_val}/{len(grid_rows)}")
        report.append(f"Positive in dev + val + holdout: {pos_all}/{len(grid_rows)}")
        report.append("")

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    C.write_csv(out_dir / "summary.csv", summary_rows)
    C.write_csv(out_dir / "trades.csv", all_trades)
    C.write_csv(out_dir / "grid.csv", grid_rows)
    C.write_json(out_dir / "summary.json", {
        "primary": {"N": args.n, "k": args.k, "max_hold": args.max_hold,
                    "exit_z": args.exit_z},
        "aligned_days": len(days), "first_day": days[0], "last_day": days[-1],
        "primary_rows": summary_rows, "diagnostic": diag, "grid": grid_rows,
    })
    print(f"Wrote {report_path}, summary.csv, trades.csv" + (", grid.csv" if grid_rows else ""))
    for r in summary_rows:
        if r.get("n"):
            print(f"pairs {r['label']:>7}: n={r['n']} win={r['win_rate']*100:.1f}% "
                  f"exp={r['expectancy_bps']:.2f}bps PF={r['profit_factor']:.2f} "
                  f"t={r['t_stat']:.2f} maxDD={r['max_dd_bps']:.1f}bps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
