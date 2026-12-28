#!/usr/bin/env python3
"""Cheap research screen: time-series momentum on FX majors (D1 or H4).

Signal at bar close t: sign(close[t] / close[t-L] - 1), position held for the
next bar. Pooled portfolio is equal-weight across all symbols present on a
timestamp; per-symbol and per-split stats are also reported.

This is a signal screen (close-to-close, simplified costs), not a promotion
decision. See research/specs/tsmom_v0.md and docs/STRATEGY_RESEARCH.md.

Usage:
  python3 scripts/research/study_tsmom.py --timeframe D1
  python3 scripts/research/study_tsmom.py --timeframe H4 --lookbacks 30,60,120,240
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C


def build_panels(timeframe: str, symbols: list[str], bars_dir: Path):
    """Return per-symbol {ts: close}, day lookup, and aligned timestamps."""
    series: dict[str, dict[str, float]] = {}
    ts_day: dict[str, int] = {}
    for sym in symbols:
        path = C.bar_path(sym, timeframe, bars_dir)
        if not path.exists():
            print(f"[skip] missing {path}", file=sys.stderr)
            continue
        rows = C.load_series(path)
        if len(rows) < 50:
            continue
        series[sym] = {}
        for ts, day, close in rows:
            series[sym][ts] = close
            ts_day[ts] = day
    if not series:
        return {}, {}, []
    # Align on timestamps present for every loaded symbol.
    ts_all = sorted(set.intersection(*(set(m.keys()) for m in series.values())))
    return series, ts_day, ts_all


def per_symbol_positions(closes: list[float], lookback: int):
    """Return list of (position_at_t, next_bar_return_of_t, cost_at_next_bar).

    position_at_t is decided at close t and earns return from t to t+1.
    """
    n = len(closes)
    out = []
    prev_pos = 0
    for i in range(lookback, n - 1):
        past = closes[i] / closes[i - lookback] - 1.0 if closes[i - lookback] else 0.0
        pos = 1 if past > 0 else (-1 if past < 0 else 0)
        nxt = closes[i + 1] / closes[i] - 1.0
        out.append((i, pos, nxt, prev_pos))
        prev_pos = pos
    return out


def run_lookback(series, ts_day, ts_all, lookback: int, symbols: list[str],
                 spread_pips: float):
    """Compute per-symbol and pooled strategy daily/bar returns."""
    per_sym: dict[str, list[tuple[str, int, float, float, int]]] = {}
    # For each symbol, build aligned timestamp -> (pos, ret, cost, turnover)
    for sym in symbols:
        if sym not in series:
            continue
        m = series[sym]
        closes = [m[ts] for ts in ts_all]
        pos_ret = per_symbol_positions(closes, lookback)
        # Map timestamp of decision bar -> (pos, next return, prev_pos)
        by_ts = {ts_all[i]: (pos, nxt, prev_pos) for (i, pos, nxt, prev_pos) in pos_ret}
        rows = []
        for idx, ts in enumerate(ts_all):
            if ts not in by_ts:
                continue
            pos, nxt, prev_pos = by_ts[ts]
            # Cost charged per unit position change: half-spread on |delta|.
            delta = abs(pos - prev_pos)
            pip = C.PIP_SIZE.get(sym, 0.0001)
            cost = delta * 0.5 * spread_pips * pip / m[ts]
            net = pos * nxt - cost
            rows.append((ts, ts_day[ts], net, pos * nxt, delta))
        per_sym[sym] = rows

    # Pooled equal-weight across symbols per timestamp.
    by_ts_lists: dict[str, list[tuple[int, float, float, float]]] = {}
    for sym, rows in per_sym.items():
        for ts, day, net, gross, delta in rows:
            by_ts_lists.setdefault(ts, []).append((day, net, gross, delta))
    pooled: list[tuple[str, int, float, float, float]] = []
    for ts in sorted(by_ts_lists):
        vals = by_ts_lists[ts]
        if len(vals) < 2:
            continue
        day = vals[0][0]
        net = sum(v[1] for v in vals) / len(vals)
        gross = sum(v[2] for v in vals) / len(vals)
        turnover = sum(v[3] for v in vals) / len(vals)
        pooled.append((ts, day, net, gross, turnover))
    return per_sym, pooled


def stats_for(rows: list[tuple[str, int, float, float, float]], periods_per_year: float,
              turnover_override: float | None = None) -> dict:
    rets = [r[2] for r in rows]
    gross = [r[3] for r in rows]
    if not rets:
        return {}
    eq = C.equity_curve(rets)
    dd, _ = C.max_drawdown(eq)
    return {
        "n": len(rets),
        "mean": C.mean(rets),
        "mean_gross": C.mean(gross),
        "t_stat": C.t_stat(rets),
        "sharpe": C.annualised_sharpe(rets, periods_per_year),
        "ann_return": C.mean(rets) * periods_per_year,
        "max_dd": dd,
        "hit_rate": sum(1 for r in rets if r > 0) / len(rets),
        "turnover": sum(r[4] for r in rows) / len(rows),
        "total_return": eq[-1] - 1.0,
    }


def quantile_monotonicity(series, ts_all, symbols, lookback: int):
    """Per-symbol quintile buckets of past L-bar return vs next-bar return."""
    buckets = {q: [] for q in range(1, 6)}
    pairs_all = []
    for sym in symbols:
        if sym not in series:
            continue
        m = series[sym]
        closes = [m[ts] for ts in ts_all]
        pairs = []
        for i in range(lookback, len(closes) - 1):
            past = closes[i] / closes[i - lookback] - 1.0
            fwd = closes[i + 1] / closes[i] - 1.0
            pairs.append((past, fwd))
        if len(pairs) < 50:
            continue
        ordered = sorted(pairs, key=lambda x: x[0])
        n = len(ordered)
        for idx, (_past, fwd) in enumerate(ordered):
            q = min(5, idx * 5 // n + 1)
            buckets[q].append(fwd)
    return {q: (C.mean(v), len(v), C.t_stat(v)) for q, v in buckets.items()}


def permutation_null(series, ts_day, ts_all, symbols, lookback, args, n_perm: int = 500):
    """Circularly shift each symbol's signal relative to its returns.

    Per-symbol returns stay fixed; only the position series is shifted, so the
    null breaks timing while preserving each symbol's return distribution and
    each signal's long/short frequency. Pooled means are averaged over the
    same common sample.
    """
    per_sym, pooled = run_lookback(series, ts_day, ts_all, lookback, symbols, args.spread_pips)
    actual = C.mean([r[2] for r in pooled])
    rng = random.Random(42)
    # Rebuild per-symbol arrays of (nxt_return, pos, cost_frac_per_delta) on ts_all.
    sym_data = {}
    min_len = None
    for sym in symbols:
        if sym not in series:
            continue
        m = series[sym]
        closes = [m[ts] for ts in ts_all]
        rows = per_symbol_positions(closes, lookback)
        if not rows:
            continue
        rets = [r[2] for r in rows]
        poss = [r[1] for r in rows]
        prevs = [r[3] for r in rows]
        pip = C.PIP_SIZE.get(sym, 0.0001)
        prices = [closes[r[0]] for r in rows]
        sym_data[sym] = (rets, poss, prevs, pip, prices)
        min_len = len(rets) if min_len is None else min(min_len, len(rets))
    if not sym_data or not min_len:
        return {"actual_mean": actual, "null_mean": 0.0, "null_p95": 0.0,
                "p_value": 1.0, "n_perm": n_perm, "n_obs": 0}
    null_means = []
    for _ in range(n_perm):
        # Each permutation builds a pooled equal-weight bar return series.
        per_bar = [[] for _ in range(min_len)]
        for sym, (rets, poss, prevs, pip, prices) in sym_data.items():
            shift = rng.randrange(min_len) if min_len > 1 else 0
            for i in range(min_len):
                j = (i + shift) % min_len
                pos = poss[j]
                prev = poss[(j - 1) % min_len] if j > 0 else 0
                delta = abs(pos - prev)
                cost = delta * 0.5 * args.spread_pips * pip / prices[j]
                per_bar[i].append(pos * rets[i] - cost)
        null_means.append(C.mean([sum(v) / len(v) for v in per_bar]))
    p = (1 + sum(1 for x in null_means if x >= actual)) / (1 + n_perm)
    null_means.sort()
    return {
        "actual_mean": actual,
        "null_mean": C.mean(null_means),
        "null_p95": C.percentile(null_means, 0.95),
        "p_value": p,
        "n_perm": n_perm,
        "n_obs": min_len,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--timeframe", default="D1", choices=["D1", "H4"])
    ap.add_argument("--symbols", default=",".join(C.FX_SYMBOLS))
    ap.add_argument("--lookbacks", default=None)
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--bars-dir", type=Path, default=C.BARS_DIR)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--no-null", action="store_true")
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    if args.lookbacks:
        lookbacks = [int(x) for x in args.lookbacks.split(",") if x.strip()]
    else:
        lookbacks = [20, 55, 100, 200] if args.timeframe == "D1" else [30, 60, 120, 240]

    series, ts_day, ts_all = build_panels(args.timeframe, symbols, args.bars_dir)
    if not ts_all:
        print("No bars loaded; run scripts/export_research_data.py first.", file=sys.stderr)
        return 2
    periods_per_year = C.BARS_PER_DAY[args.timeframe] * C.TRADING_DAYS_PER_YEAR
    out_dir = args.out_dir or (C.OUT_ROOT / "tsmom")
    out_dir.mkdir(parents=True, exist_ok=True)

    summary_rows = []
    report = [
        f"# TSMOM research screen — {args.timeframe}",
        "",
        f"- Symbols: {', '.join(symbols)}",
        f"- Bars aligned: {len(ts_all)} timestamps; range {ts_all[0]} .. {ts_all[-1]}",
        f"- Cost assumption: {args.spread_pips} pip spread, charged half-spread per unit position change",
        "- Splits: dev 2022-2023, val 2024-2025, holdout 2026",
        "",
        "## Pooled portfolio by lookback and split",
        "",
        "| lookback | split | n | mean bar | t | Sharpe | ann return | max DD | hit% | turnover |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]

    for lb in lookbacks:
        per_sym, pooled = run_lookback(series, ts_day, ts_all, lb, symbols, args.spread_pips)
        # Overall and per split
        for split_name, start, end in [("all", 0, 99999999)] + [(n, s, e) for n, s, e in C.SPLITS]:
            rows = [r for r in pooled if start <= r[1] < end]
            if not rows:
                continue
            st = stats_for(rows, periods_per_year)
            rec = {"lookback": lb, "split": split_name, **st}
            summary_rows.append(rec)
            report.append(
                f"| {lb} | {split_name} | {st['n']} | {C.fmt(st['mean'], 6)} | {C.fmt(st['t_stat'], 2)} "
                f"| {C.fmt(st['sharpe'], 2)} | {C.fmt(st['ann_return'] * 100, 2)}% "
                f"| {C.fmt(st['max_dd'] * 100, 2)}% | {C.fmt(st['hit_rate'] * 100, 1)}% "
                f"| {C.fmt(st['turnover'], 3)} |"
            )
        # Per-symbol validation summary for this lookback
        report.append("")
        report.append(f"### Per-symbol validation (lookback {lb})")
        report.append("")
        report.append("| symbol | n | mean bar | t | Sharpe | max DD | hit% |")
        report.append("|---|---:|---:|---:|---:|---:|---:|")
        for sym in symbols:
            rows = [r for r in per_sym.get(sym, []) if 20240101 <= r[1] < 20260101]
            if not rows:
                continue
            st = stats_for(rows, periods_per_year)
            report.append(
                f"| {sym} | {st['n']} | {C.fmt(st['mean'], 6)} | {C.fmt(st['t_stat'], 2)} "
                f"| {C.fmt(st['sharpe'], 2)} | {C.fmt(st['max_dd'] * 100, 2)}% "
                f"| {C.fmt(st['hit_rate'] * 100, 1)}% |"
            )
        report.append("")

    # Monotonicity on dev+val only.
    report.extend([
        "## Signal monotonicity (past L-bar return quintile -> next-bar return, dev+val)",
        "",
    ])
    for lb in lookbacks:
        # Quantiles are computed per symbol over the whole sample for stability,
        # but the table is a diagnostic; holdout is evaluated separately above.
        buckets = quantile_monotonicity(series, [ts for ts in ts_all if 20220101 <= ts_day[ts] < 20260101],
                                        symbols, lb)
        report.append(f"**L={lb}**")
        report.append("")
        report.append("| quintile | mean fwd return | n | t |")
        report.append("|---:|---:|---:|---:|")
        for q in range(1, 6):
            m, n, t = buckets.get(q, (0.0, 0, 0.0))
            report.append(f"| Q{q} | {C.fmt(m, 6)} | {n} | {C.fmt(t, 2)} |")
        report.append("")

    # Null test for the first lookback on validation (or all if no null flag).
    if not args.no_null:
        lb = lookbacks[len(lookbacks) // 2]
        null = permutation_null(series, ts_day, ts_all, symbols, lb, args)
        report.extend([
            "## Permutation null (circular shift of per-symbol signals)",
            "",
            f"- Lookback: {lb}",
            f"- Actual pooled mean bar return: {C.fmt(null['actual_mean'], 6)}",
            f"- Null mean: {C.fmt(null['null_mean'], 6)}; null 95th percentile: {C.fmt(null['null_p95'], 6)}",
            f"- p-value: {C.fmt(null['p_value'], 4)} ({null['n_perm']} permutations)",
            "",
        ])

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    C.write_csv(out_dir / "summary.csv", summary_rows)
    C.write_json(out_dir / "summary.json", {"timeframe": args.timeframe, "symbols": symbols,
                                            "lookbacks": lookbacks, "spread_pips": args.spread_pips,
                                            "bars": len(ts_all), "rows": summary_rows})
    print(f"Wrote {report_path} and {out_dir / 'summary.csv'}")
    # Brief console summary: validation rows only
    for r in summary_rows:
        if r["split"] == "val":
            print(f"L={r['lookback']:>3} val: n={r['n']} mean={r['mean']:.6f} "
                  f"t={r['t_stat']:.2f} Sharpe={r['sharpe']:.2f} DD={r['max_dd']*100:.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
