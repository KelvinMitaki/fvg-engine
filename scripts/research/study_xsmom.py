#!/usr/bin/env python3
"""Cheap research screen: cross-sectional currency momentum (xsmom-v0).

Universe: 7 currencies vs USD from the FX pairs:
  EUR(EURUSD), GBP(GBPUSD), NZD(NZDUSD), AUD(AUDUSD)  -> currency value = price
  CAD(USDCAD), JPY(USDJPY), CHF(USDCHF)               -> currency value = 1/price

At each D1 close t:
  mom_c = value_c[t] / value_c[t-L] - 1
  rank currencies by mom; long top `legs`, short bottom `legs`
  (total long weight +0.5, total short weight -0.5, dollar-neutral).
Rebalance at next open; hold open-to-open until the following open.
Costs: spread + slippage pips per unit notional traded.

See research/specs/xsmom_v0.md and docs/STRATEGY_RESEARCH.md. Screen only,
not a promotion decision.

Usage:
  python3 scripts/research/study_xsmom.py
  python3 scripts/research/study_xsmom.py --L 60 --legs 1 --grid
  python3 scripts/research/study_xsmom.py --spread-pips 2.0 --no-null
"""
from __future__ import annotations

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C

# (currency, symbol, inverted) — inverted means pair is USDXXX, value = 1/price.
CURRENCIES = [
    ("EUR", "EURUSD", False),
    ("GBP", "GBPUSD", False),
    ("CAD", "USDCAD", True),
    ("JPY", "USDJPY", True),
    ("CHF", "USDCHF", True),
    ("NZD", "NZDUSD", False),
    ("AUD", "AUDUSD", False),
]


def load_panel(bars_dir: Path):
    """Return aligned days, currency open/close USD values, pair opens."""
    pair_data: dict[str, dict[int, tuple[float, float]]] = {}
    for _cur, sym, _inv in CURRENCIES:
        path = C.bar_path(sym, "D1", bars_dir)
        if not path.exists():
            raise FileNotFoundError(path)
        bars = C.load_d1_bars(path)
        pair_data[sym] = {day: (o, c) for day, o, _h, _l, c in bars}
        if len(bars) < 100:
            raise ValueError(f"too few bars for {sym}: {len(bars)}")
    days = sorted(set.intersection(*(set(d.keys()) for d in pair_data.values())))
    currencies = []
    for cur, sym, inv in CURRENCIES:
        open_val, close_val, pair_open = [], [], []
        for day in days:
            o, c = pair_data[sym][day]
            if o <= 0 or c <= 0:
                raise ValueError(f"bad price {sym} {day}")
            if inv:
                open_val.append(1.0 / o)
                close_val.append(1.0 / c)
            else:
                open_val.append(o)
                close_val.append(c)
            pair_open.append(o)
        currencies.append({
            "cur": cur, "sym": sym, "inv": inv,
            "open": open_val, "close": close_val, "pair_open": pair_open,
            "pip": C.PIP_SIZE.get(sym, 0.0001),
        })
    return days, currencies


def target_weights(mom: list[float], legs: int) -> list[float]:
    order = sorted(range(len(mom)), key=lambda i: mom[i], reverse=True)
    w = [0.0] * len(mom)
    if legs < 1 or len(mom) < 2 * legs:
        return w
    for k in order[:legs]:
        w[k] = 0.5 / legs
    for k in order[-legs:]:
        w[k] = -0.5 / legs
    return w


def simulate(days: list[int], currencies: list[dict], L: int, legs: int,
             spread_pips: float, slippage_pips: float,
             randomize_ranks: bool = False, rng: random.Random | None = None):
    """Return daily rows (dicts) for one config."""
    n = len(days)
    m = len(currencies)
    rows = []
    prev_w = [0.0] * m
    if randomize_ranks and rng is None:
        rng = random.Random(42)

    for i in range(L, n - 2):
        if randomize_ranks:
            order = list(range(m))
            rng.shuffle(order)
            w = [0.0] * m
            for k in order[:legs]:
                w[k] = 0.5 / legs
            for k in order[-legs:]:
                w[k] = -0.5 / legs
        else:
            mom = [currencies[k]["close"][i] / currencies[k]["close"][i - L] - 1.0
                   for k in range(m)]
            w = target_weights(mom, legs)

        cost = 0.0
        turnover = 0.0
        for k in range(m):
            delta = abs(w[k] - prev_w[k])
            if delta:
                pair_price = currencies[k]["pair_open"][i + 1]
                cost += delta * (spread_pips + slippage_pips) * currencies[k]["pip"] / pair_price
                turnover += delta

        gross = 0.0
        long_contrib = 0.0
        short_contrib = 0.0
        for k in range(m):
            r = currencies[k]["open"][i + 2] / currencies[k]["open"][i + 1] - 1.0
            contrib = w[k] * r
            gross += contrib
            if w[k] > 0:
                long_contrib += contrib
            elif w[k] < 0:
                short_contrib += contrib

        rows.append({
            "day": days[i + 1],
            "net": gross - cost,
            "gross": gross,
            "cost": cost,
            "turnover": turnover,
            "long_contrib": long_contrib,
            "short_contrib": short_contrib,
        })
        prev_w = w
    return rows


def stats(rows: list[dict], label: str) -> dict:
    if not rows:
        return {"label": label, "n": 0}
    rets = [r["net"] for r in rows]
    gross = [r["gross"] for r in rows]
    eq = C.equity_curve(rets)
    dd, _ = C.max_drawdown(eq)
    return {
        "label": label,
        "n": len(rets),
        "mean_daily_bps": C.mean(rets) * 1e4,
        "gross_daily_bps": C.mean(gross) * 1e4,
        "cost_daily_bps": C.mean([r["cost"] for r in rows]) * 1e4,
        "t_stat": C.t_stat(rets),
        "sharpe": C.annualised_sharpe(rets, 252),
        "ann_return": C.mean(rets) * 252,
        "max_dd": dd,
        "hit_rate": sum(1 for r in rets if r > 0) / len(rets),
        "turnover": C.mean([r["turnover"] for r in rows]),
        "long_contrib_bps": C.mean([r["long_contrib"] for r in rows]) * 1e4,
        "short_contrib_bps": C.mean([r["short_contrib"] for r in rows]) * 1e4,
        "total_return": eq[-1] - 1.0,
    }


def rankdata(vals: list[float]) -> list[float]:
    order = sorted(range(len(vals)), key=lambda i: vals[i])
    ranks = [0.0] * len(vals)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and vals[order[j + 1]] == vals[order[i]]:
            j += 1
        avg = (i + j) / 2.0 + 1.0
        for k in range(i, j + 1):
            ranks[order[k]] = avg
        i = j + 1
    return ranks


def rank_ic(days: list[int], currencies: list[dict], L: int, min_day: int, max_day: int,
            horizon: int) -> dict:
    ics = []
    m = len(currencies)
    for i in range(L, len(days) - horizon):
        if not (min_day <= days[i] < max_day):
            continue
        mom = [currencies[k]["close"][i] / currencies[k]["close"][i - L] - 1.0 for k in range(m)]
        fwd = [currencies[k]["close"][i + horizon] / currencies[k]["close"][i] - 1.0 for k in range(m)]
        ic = C.correlation(rankdata(mom), rankdata(fwd))
        ics.append(ic)
    return {
        "horizon": horizon,
        "n_days": len(ics),
        "mean_ic": C.mean(ics),
        "t_stat": C.t_stat(ics),
        "hit_rate": sum(1 for x in ics if x > 0) / len(ics) if ics else 0.0,
    }


def permutation_null(days, currencies, L, legs, spread_pips, slippage_pips,
                     actual_mean_bps: float, n_rep: int = 300) -> dict:
    rng = random.Random(42)
    means = []
    for _ in range(n_rep):
        rows = simulate(days, currencies, L, legs, spread_pips, slippage_pips,
                        randomize_ranks=True, rng=rng)
        if rows:
            means.append(C.mean([r["net"] for r in rows]) * 1e4)
    means.sort()
    p = (1 + sum(1 for x in means if x >= actual_mean_bps)) / (1 + len(means))
    return {"null_mean_bps": C.mean(means), "null_p95_bps": C.percentile(means, 0.95),
            "p_value": p, "n_rep": len(means)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--L", type=int, default=60)
    ap.add_argument("--legs", type=int, default=1)
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--slippage-pips", type=float, default=0.2)
    ap.add_argument("--bars-dir", type=Path, default=C.BARS_DIR)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--grid", action="store_true")
    ap.add_argument("--no-null", action="store_true")
    args = ap.parse_args()
    out_dir = args.out_dir or (C.OUT_ROOT / "xsmom")
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        days, currencies = load_panel(args.bars_dir)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Data error: {exc}; run scripts/export_research_data.py first.", file=sys.stderr)
        return 2

    primary_rows = simulate(days, currencies, args.L, args.legs,
                            args.spread_pips, args.slippage_pips)
    report = [
        "# Cross-sectional momentum screen — D1 (xsmom-v0)",
        "",
        f"- Currencies: {', '.join(c['cur'] for c in currencies)} (all vs USD, dollar-neutral)",
        f"- Aligned days: {len(days)} ({days[0]} .. {days[-1]})",
        f"- Primary: L={args.L}, legs={args.legs}, daily rebalance next open -> following open",
        f"- Costs: spread {args.spread_pips} + slippage {args.slippage_pips} pips per unit notional traded",
        "- Splits: dev 2022-2023, val 2024-2025, holdout 2026",
        "",
        "## Primary pooled portfolio",
        "",
        "| split | days | mean daily bps | gross bps | cost bps | t | Sharpe | ann return | max DD | hit% | turnover | long leg bps | short leg bps |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    summary_rows = []
    for label, start, end in [("all", 0, 99999999)] + [(x, s, e) for x, s, e in C.SPLITS]:
        rows = [r for r in primary_rows if start <= r["day"] < end]
        st = stats(rows, label)
        summary_rows.append(st)
        if st["n"]:
            report.append(
                f"| {label} | {st['n']} | {C.fmt(st['mean_daily_bps'],2)} "
                f"| {C.fmt(st['gross_daily_bps'],2)} | {C.fmt(st['cost_daily_bps'],2)} "
                f"| {C.fmt(st['t_stat'],2)} | {C.fmt(st['sharpe'],2)} "
                f"| {C.fmt(st['ann_return']*100,2)}% | {C.fmt(st['max_dd']*100,2)}% "
                f"| {C.fmt(st['hit_rate']*100,1)}% | {C.fmt(st['turnover'],3)} "
                f"| {C.fmt(st['long_contrib_bps'],2)} | {C.fmt(st['short_contrib_bps'],2)} |"
            )
    report.append("")

    # Rank IC diagnostic (primary L) on dev+val and holdout separately.
    report.extend(["## Cross-sectional rank IC (past L return vs forward currency return)", "",
                   "| sample | horizon | days | mean IC | t | IC>0% |",
                   "|---|---:|---:|---:|---:|---:|"])
    for sample_label, min_day, max_day in [("dev+val", 0, 20260101),
                                           ("holdout", 20260101, 99999999)]:
        for h in (1, 5):
            ic = rank_ic(days, currencies, args.L, min_day, max_day, h)
            report.append(f"| {sample_label} | {h}d | {ic['n_days']} | {C.fmt(ic['mean_ic'],4)} "
                          f"| {C.fmt(ic['t_stat'],2)} | {C.fmt(ic['hit_rate']*100,1)}% |")
    report.append("")

    # Null test
    if not args.no_null:
        st_all = stats(primary_rows, "all")
        null = permutation_null(days, currencies, args.L, args.legs,
                                args.spread_pips, args.slippage_pips,
                                st_all["mean_daily_bps"])
        report.extend([
            "## Rank-permutation null (primary)",
            "",
            f"- Actual mean daily net return: {C.fmt(st_all['mean_daily_bps'],2)} bps",
            f"- Random currency ranks each day: mean {C.fmt(null['null_mean_bps'],2)} bps, "
            f"95th pct {C.fmt(null['null_p95_bps'],2)} bps, p-value {C.fmt(null['p_value'],4)} "
            f"({null['n_rep']} draws)",
            "",
        ])

    # Grid
    grid_rows = []
    if args.grid:
        report.extend(["## Parameter neighbour grid", "",
                       "Pre-registered: L in {20,60,120} x legs in {1,2}.", "",
                       "| L | legs | dev n/exp bps/t | val n/exp bps/t | holdout n/exp bps/t | val Sharpe | val max DD |",
                       "|---:|---:|---|---|---|---:|---:|"])
        for L in (20, 60, 120):
            for legs in (1, 2):
                rows = simulate(days, currencies, L, legs, args.spread_pips, args.slippage_pips)
                rec = {"L": L, "legs": legs}
                for sname, s0, s1 in C.SPLITS:
                    st = stats([r for r in rows if s0 <= r["day"] < s1], sname)
                    rec[f"{sname}_n"] = st.get("n", 0)
                    rec[f"{sname}_exp_bps"] = st.get("mean_daily_bps", 0.0)
                    rec[f"{sname}_t"] = st.get("t_stat", 0.0)
                    rec[f"{sname}_sharpe"] = st.get("sharpe", 0.0)
                    rec[f"{sname}_max_dd"] = st.get("max_dd", 0.0)
                grid_rows.append(rec)
                report.append(
                    f"| {L} | {legs} "
                    f"| {rec['dev_n']} / {C.fmt(rec['dev_exp_bps'],2)} / {C.fmt(rec['dev_t'],2)} "
                    f"| {rec['val_n']} / {C.fmt(rec['val_exp_bps'],2)} / {C.fmt(rec['val_t'],2)} "
                    f"| {rec['holdout_n']} / {C.fmt(rec['holdout_exp_bps'],2)} / {C.fmt(rec['holdout_t'],2)} "
                    f"| {C.fmt(rec['val_sharpe'],2)} | {C.fmt(rec['val_max_dd']*100,2)}% |"
                )
        pos_val = sum(1 for r in grid_rows if r["val_exp_bps"] > 0)
        pos_all = sum(1 for r in grid_rows if r["dev_exp_bps"] > 0
                      and r["val_exp_bps"] > 0 and r["holdout_exp_bps"] > 0)
        report.append("")
        report.append(f"Positive validation-expectancy cells: {pos_val}/{len(grid_rows)}")
        report.append(f"Positive in dev + val + holdout: {pos_all}/{len(grid_rows)}")
        report.append("")

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    C.write_csv(out_dir / "summary.csv", summary_rows)
    C.write_csv(out_dir / "daily.csv", primary_rows)
    C.write_csv(out_dir / "grid.csv", grid_rows)
    C.write_json(out_dir / "summary.json", {
        "primary": {"L": args.L, "legs": args.legs, "spread_pips": args.spread_pips,
                    "slippage_pips": args.slippage_pips},
        "aligned_days": len(days), "first_day": days[0], "last_day": days[-1],
        "primary_rows": summary_rows, "grid": grid_rows,
    })
    print(f"Wrote {report_path}, summary.csv, daily.csv" + (", grid.csv" if grid_rows else ""))
    for r in summary_rows:
        if r.get("n"):
            print(f"xsmom {r['label']:>7}: n={r['n']} mean={r['mean_daily_bps']:.2f}bps "
                  f"t={r['t_stat']:.2f} Sharpe={r['sharpe']:.2f} DD={r['max_dd']*100:.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
