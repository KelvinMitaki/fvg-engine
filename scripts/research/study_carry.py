#!/usr/bin/env python3
"""Cheap research screen: FX policy-rate carry (carry-v0).

Universe: 8 currencies vs USD (USD + EUR, GBP, CAD, JPY, CHF, NZD, AUD from
the FX7 pairs). Signal: rank all 8 by BIS central-bank policy rate (latest
known as of prior close); long top `legs`, short bottom `legs` (total +0.5 /
-0.5, USD weight implicit in USD pairs). Primary: monthly rebalance, legs=1.

Daily P&L decomposes into:
  spot  = open-to-open change in currency USD value x weights
  carry = sum w_c * (rate_c - rate_USD)/100 * calendar_days / 365
  cost  = spread + slippage pips per unit notional traded at rebalance
Net = spot + carry - cost.

Rates come from data/research/rates/policy_rates_daily.csv produced by
scripts/export_policy_rates.py (BIS WS_CBPOL daily policy rates). Policy rates
are a proxy for broker swap rates; verify swap/rollover on demo before any EA
promotion.

Usage:
  python3 scripts/research/study_carry.py
  python3 scripts/research/study_carry.py --grid
  python3 scripts/research/study_carry.py --spread-pips 2.0 --no-null
"""
from __future__ import annotations

import argparse
import bisect
import csv
import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C

RATES_FILE = C.OUT_ROOT / "rates/policy_rates_daily.csv"

# (currency, symbol, inverted)
CURRENCIES = [
    ("EUR", "EURUSD", False),
    ("GBP", "GBPUSD", False),
    ("CAD", "USDCAD", True),
    ("JPY", "USDJPY", True),
    ("CHF", "USDCHF", True),
    ("NZD", "NZDUSD", False),
    ("AUD", "AUDUSD", False),
]
ALL_CURS = [c[0] for c in CURRENCIES] + ["USD"]


def load_fx_panel(bars_dir: Path):
    pair_data: dict[str, dict[int, tuple[float, float]]] = {}
    for _cur, sym, _inv in CURRENCIES:
        path = C.bar_path(sym, "D1", bars_dir)
        if not path.exists():
            raise FileNotFoundError(path)
        bars = C.load_d1_bars(path)
        if len(bars) < 100:
            raise ValueError(f"too few bars for {sym}")
        pair_data[sym] = {day: (o, c) for day, o, _h, _l, c in bars}
    days = sorted(set.intersection(*(set(d.keys()) for d in pair_data.values())))
    cur_data = []
    for cur, sym, inv in CURRENCIES:
        opens, pair_open = [], []
        for day in days:
            o, _c = pair_data[sym][day]
            if o <= 0:
                raise ValueError(f"bad price {sym} {day}")
            opens.append(1.0 / o if inv else o)
            pair_open.append(o)
        cur_data.append({
            "cur": cur, "sym": sym, "inv": inv,
            "open": opens, "pair_open": pair_open,
            "pip": C.PIP_SIZE.get(sym, 0.0001),
        })
    return days, cur_data


def load_rates(path: Path):
    if not path.exists():
        raise FileNotFoundError(path)
    series: dict[str, list[tuple[int, float]]] = {c: [] for c in ALL_CURS}
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            cur = r["currency"].strip().upper()
            if cur not in series:
                continue
            d = r["date"].strip()
            day = int(d[0:4] + d[5:7] + d[8:10])
            try:
                val = float(r["rate"])
            except ValueError:
                continue
            if not math.isfinite(val):
                continue
            series[cur].append((day, val))
    for cur in series:
        series[cur].sort()
    return series


def rate_asof(series: list[tuple[int, float]], day: int):
    if not series:
        return None
    idx = bisect.bisect_right(series, (day, float("inf"))) - 1
    return series[idx][1] if idx >= 0 else None


def period_key(day: int, freq: str):
    if freq == "monthly":
        return day // 100
    d = C.day_to_date(day)
    iso = d.isocalendar()
    return (iso[0], iso[1])


def build_components(days, cur_data, rates):
    """Precompute daily per-currency spot/carry returns and rates-on-day."""
    n = len(days)
    k = len(cur_data)
    spot = [[0.0] * (n - 1) for _ in range(k)]
    carry = [[0.0] * (n - 1) for _ in range(k)]
    rates_on_day = []
    for i, day in enumerate(days):
        rates_on_day.append({cur: rate_asof(rates[cur], day) for cur in ALL_CURS})
    for i in range(n - 1):
        cal_days = (C.day_to_date(days[i + 1]) - C.day_to_date(days[i])).days
        # Use prior close's known rates for both signal and accrual (no lookahead).
        prev_rates = rates_on_day[i - 1] if i >= 1 else rates_on_day[i]
        usd_rate = prev_rates.get("USD")
        for c in range(k):
            cur = cur_data[c]["cur"]
            spot[c][i] = cur_data[c]["open"][i + 1] / cur_data[c]["open"][i] - 1.0
            rc = prev_rates.get(cur)
            if rc is not None and usd_rate is not None:
                carry[c][i] = (rc - usd_rate) / 100.0 * cal_days / 365.0
    return spot, carry, rates_on_day


def target_weights(rate_vals: dict[str, float], legs: int) -> list[float]:
    """Return weights for the 7 non-USD currencies; USD weight is implicit."""
    order = sorted(ALL_CURS, key=lambda c: rate_vals[c], reverse=True)
    w_all = {c: 0.0 for c in ALL_CURS}
    if legs < 1 or len(order) < 2 * legs:
        return [0.0] * len(CURRENCIES)
    for c in order[:legs]:
        w_all[c] = 0.5 / legs
    for c in order[-legs:]:
        w_all[c] = -0.5 / legs
    return [w_all[c[0]] for c in CURRENCIES]


def simulate(days, cur_data, spot, carry, rates_on_day, freq: str, legs: int,
             spread_pips: float, slippage_pips: float,
             randomize: bool = False, rng: random.Random | None = None):
    n = len(days)
    k = len(cur_data)
    rows = []
    prev_w = [0.0] * k
    if randomize and rng is None:
        rng = random.Random(42)
    for i in range(1, n - 1):
        rebalance = i == 1 or period_key(days[i], freq) != period_key(days[i - 1], freq)
        cost = 0.0
        turnover = 0.0
        if rebalance:
            vals = rates_on_day[i - 1]
            if any(vals.get(c) is None for c in ALL_CURS):
                continue
            if randomize:
                order = list(ALL_CURS)
                rng.shuffle(order)
                w_all = {c: 0.0 for c in ALL_CURS}
                if legs >= 1 and len(order) >= 2 * legs:
                    for c in order[:legs]:
                        w_all[c] = 0.5 / legs
                    for c in order[-legs:]:
                        w_all[c] = -0.5 / legs
                w_new = [w_all[c["cur"]] for c in cur_data]
            else:
                w_new = target_weights(vals, legs)
            for c in range(k):
                delta = abs(w_new[c] - prev_w[c])
                if delta:
                    cost += delta * (spread_pips + slippage_pips) * cur_data[c]["pip"] / cur_data[c]["pair_open"][i]
                    turnover += delta
            prev_w = w_new
        w = prev_w
        gross_spot = sum(w[c] * spot[c][i] for c in range(k))
        gross_carry = sum(w[c] * carry[c][i] for c in range(k))
        rows.append({
            "day": days[i],
            "net": gross_spot + gross_carry - cost,
            "spot": gross_spot,
            "carry": gross_carry,
            "cost": cost,
            "turnover": turnover,
        })
    return rows


def stats(rows: list[dict], label: str) -> dict:
    if not rows:
        return {"label": label, "n": 0}
    rets = [r["net"] for r in rows]
    eq = C.equity_curve(rets)
    dd, _ = C.max_drawdown(eq)
    return {
        "label": label,
        "n": len(rets),
        "mean_daily_bps": C.mean(rets) * 1e4,
        "spot_bps": C.mean([r["spot"] for r in rows]) * 1e4,
        "carry_bps": C.mean([r["carry"] for r in rows]) * 1e4,
        "cost_bps": C.mean([r["cost"] for r in rows]) * 1e4,
        "t_stat": C.t_stat(rets),
        "sharpe": C.annualised_sharpe(rets, 252),
        "ann_return": C.mean(rets) * 252,
        "max_dd": dd,
        "hit_rate": sum(1 for r in rets if r > 0) / len(rets),
        "turnover": C.mean([r["turnover"] for r in rows]),
        "ann_carry": C.mean([r["carry"] for r in rows]) * 252,
    }


def permutation_null(days, cur_data, spot, carry, rates_on_day, freq, legs,
                     spread_pips, slippage_pips, actual_bps: float, n_rep: int = 300) -> dict:
    rng = random.Random(42)
    means = []
    for _ in range(n_rep):
        rows = simulate(days, cur_data, spot, carry, rates_on_day, freq, legs,
                        spread_pips, slippage_pips, randomize=True, rng=rng)
        if rows:
            means.append(C.mean([r["net"] for r in rows]) * 1e4)
    means.sort()
    p = (1 + sum(1 for x in means if x >= actual_bps)) / (1 + len(means))
    return {"null_mean_bps": C.mean(means), "null_p95_bps": C.percentile(means, 0.95),
            "p_value": p, "n_rep": len(means)}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--freq", default="monthly", choices=["monthly", "weekly"])
    ap.add_argument("--legs", type=int, default=1)
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--slippage-pips", type=float, default=0.2)
    ap.add_argument("--bars-dir", type=Path, default=C.BARS_DIR)
    ap.add_argument("--rates-file", type=Path, default=RATES_FILE)
    ap.add_argument("--out-dir", type=Path, default=None)
    ap.add_argument("--grid", action="store_true")
    ap.add_argument("--no-null", action="store_true")
    args = ap.parse_args()
    out_dir = args.out_dir or (C.OUT_ROOT / "carry")
    out_dir.mkdir(parents=True, exist_ok=True)
    try:
        days, cur_data = load_fx_panel(args.bars_dir)
        rates = load_rates(args.rates_file)
    except (FileNotFoundError, ValueError) as exc:
        print(f"Data error: {exc}", file=sys.stderr)
        print("Run scripts/export_policy_rates.py (and scripts/export_research_data.py).",
              file=sys.stderr)
        return 2

    spot, carry, rates_on_day = build_components(days, cur_data, rates)
    primary_rows = simulate(days, cur_data, spot, carry, rates_on_day, args.freq, args.legs,
                            args.spread_pips, args.slippage_pips)
    report = [
        "# Carry research screen — D1 (carry-v0)",
        "",
        f"- Currencies: {', '.join(ALL_CURS)} vs USD; policy rates from BIS daily series",
        f"- Aligned days: {len(days)} ({days[0]} .. {days[-1]})",
        f"- Primary: freq={args.freq}, legs={args.legs}; rebalance at period change open using prior-close rates",
        f"- Costs: spread {args.spread_pips} + slippage {args.slippage_pips} pips per unit traded",
        "- Daily P&L = spot (open-to-open) + carry accrual - rebalance cost",
        "- Splits: dev 2022-2023, val 2024-2025, holdout 2026",
        "- Policy rates are a proxy for broker swap/rollover; verify on demo before EA promotion",
        "",
        "## Primary pooled portfolio",
        "",
        "| split | days | mean daily bps | spot bps | carry bps | cost bps | t | Sharpe | ann return | max DD | hit% | turnover | ann carry |",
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
                f"| {C.fmt(st['spot_bps'],2)} | {C.fmt(st['carry_bps'],2)} "
                f"| {C.fmt(st['cost_bps'],2)} | {C.fmt(st['t_stat'],2)} "
                f"| {C.fmt(st['sharpe'],2)} | {C.fmt(st['ann_return']*100,2)}% "
                f"| {C.fmt(st['max_dd']*100,2)}% | {C.fmt(st['hit_rate']*100,1)}% "
                f"| {C.fmt(st['turnover'],3)} | {C.fmt(st['ann_carry']*100,2)}% |"
            )
    report.append("")

    if not args.no_null:
        st_all = stats(primary_rows, "all")
        null = permutation_null(days, cur_data, spot, carry, rates_on_day,
                                args.freq, args.legs, args.spread_pips, args.slippage_pips,
                                st_all["mean_daily_bps"])
        report.extend([
            "## Rank-permutation null (primary)",
            "",
            f"- Actual mean daily net return: {C.fmt(st_all['mean_daily_bps'],2)} bps",
            f"- Random currency-rate ranks each rebalance: mean {C.fmt(null['null_mean_bps'],2)} bps, "
            f"95th pct {C.fmt(null['null_p95_bps'],2)} bps, p-value {C.fmt(null['p_value'],4)} "
            f"({null['n_rep']} draws)",
            "",
        ])

    grid_rows = []
    if args.grid:
        report.extend(["## Parameter neighbour grid", "",
                       "Pre-registered: freq in {monthly, weekly} x legs in {1,2}.", "",
                       "| freq | legs | dev n/exp bps/t | val n/exp bps/t | holdout n/exp bps/t | val Sharpe | val max DD |",
                       "|---|---:|---|---|---|---:|---:|"])
        for freq in ("monthly", "weekly"):
            for legs in (1, 2):
                rows = simulate(days, cur_data, spot, carry, rates_on_day, freq, legs,
                                args.spread_pips, args.slippage_pips)
                rec = {"freq": freq, "legs": legs}
                for sname, s0, s1 in C.SPLITS:
                    st = stats([r for r in rows if s0 <= r["day"] < s1], sname)
                    rec[f"{sname}_n"] = st.get("n", 0)
                    rec[f"{sname}_exp_bps"] = st.get("mean_daily_bps", 0.0)
                    rec[f"{sname}_t"] = st.get("t_stat", 0.0)
                    rec[f"{sname}_sharpe"] = st.get("sharpe", 0.0)
                    rec[f"{sname}_max_dd"] = st.get("max_dd", 0.0)
                grid_rows.append(rec)
                report.append(
                    f"| {freq} | {legs} "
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
        "primary": {"freq": args.freq, "legs": args.legs,
                    "spread_pips": args.spread_pips, "slippage_pips": args.slippage_pips},
        "aligned_days": len(days), "first_day": days[0], "last_day": days[-1],
        "primary_rows": summary_rows, "grid": grid_rows,
    })
    print(f"Wrote {report_path}, summary.csv, daily.csv" + (", grid.csv" if grid_rows else ""))
    for r in summary_rows:
        if r.get("n"):
            print(f"carry {r['label']:>7}: n={r['n']} mean={r['mean_daily_bps']:.2f}bps "
                  f"(spot {r['spot_bps']:.2f} carry {r['carry_bps']:.2f} cost {r['cost_bps']:.2f}) "
                  f"t={r['t_stat']:.2f} Sharpe={r['sharpe']:.2f} DD={r['max_dd']*100:.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
