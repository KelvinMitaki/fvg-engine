#!/usr/bin/env python3
"""Discovery D3.1b — explicit impulse fade/continuation rule family (M1 FX7).

Signal (same as D3.1):
  15-minute log return r_k; sigma from prior 60 one-minute returns;
  z = r_k / (sigma * sqrt(k)); |z| >= threshold; non-overlapping H-minute windows;
  rollover 17:00-18:59 NY excluded.

Entry: next M1 bar open after the impulse endpoint close P0.
Impulse size D = |P0 - close[i-k]|.
Modes:
  fade:         trade opposite the impulse;
  continuation: trade in the impulse direction.
Targets/stops anchored to P0:
  fade short:   stop = P0 + stop_frac*D, target = P0 - target_frac*D
  fade long:    stop = P0 - stop_frac*D, target = P0 + target_frac*D
  continuation mirror.
Exit: stop/target (SL assumed first if both touched in same M1 bar), or close
at H minutes. Costs: spread + slippage pips round trip; net R and 2x cost R.

Usage:
  python3 scripts/research/discovery_impulse_strategy.py --k 15 --H 60 --z 2.0
"""
from __future__ import annotations

import argparse
import math
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

ROLLOVER_START = 17 * 60
ROLLOVER_END = 19 * 60


def period_of(day: int) -> str:
    y = day // 10000
    if y <= 2021:
        return "2020-21"
    if y <= 2023:
        return "2022-23"
    if y <= 2025:
        return "2024-25"
    return "2026"


def session_of(minute: int) -> str:
    if minute >= 19 * 60 or minute < 60:
        return "asia"
    if minute < 120:
        return "prelondon"
    if minute < 300:
        return "london"
    if minute < 420:
        return "lunch"
    if minute < 660:
        return "ny"
    if minute < 780:
        return "late"
    return "after"


def simulate_trade(mode: str, dir_impulse: int, P0: float, D: float,
                   entry: float, highs, lows, closes, i: int, H: int,
                   target_frac: float, stop_frac: float):
    d = -dir_impulse if mode == "fade" else dir_impulse
    if d == 1:
        stop = P0 - stop_frac * D
        target = P0 + target_frac * D
        risk = entry - stop
    else:
        stop = P0 + stop_frac * D
        target = P0 - target_frac * D
        risk = stop - entry
    if risk <= 0:
        return None
    exit_price = None
    exit_reason = "TIME"
    for j in range(i + 1, i + H + 1):
        hi, lo = highs[j], lows[j]
        if d == 1:
            hit_sl = lo <= stop
            hit_tp = hi >= target
            if hit_sl and hit_tp:
                exit_price, exit_reason = stop, "SL"
                break
            if hit_sl:
                exit_price, exit_reason = stop, "SL"
                break
            if hit_tp:
                exit_price, exit_reason = target, "TP"
                break
        else:
            hit_sl = hi >= stop
            hit_tp = lo <= target
            if hit_sl and hit_tp:
                exit_price, exit_reason = stop, "SL"
                break
            if hit_sl:
                exit_price, exit_reason = stop, "SL"
                break
            if hit_tp:
                exit_price, exit_reason = target, "TP"
                break
    if exit_price is None:
        exit_price = closes[i + H]
        exit_reason = "TIME"
    gross = (exit_price - entry) * d
    return {
        "dir": d, "stop": stop, "target": target, "risk": risk,
        "exit": exit_price, "exit_reason": exit_reason,
        "gross_price": gross, "gross_r": gross / risk,
        "hold_min": min(j, i + H) - i if exit_price is not None else H,
    }


def summarize(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0}
    rs = [r["net_r"] for r in rows]
    gs = [r["gross_r"] for r in rows]
    r2 = [2 * r["net_r"] - r["gross_r"] for r in rows]
    return {
        "n": len(rows),
        "win_rate": sum(1 for x in rs if x > 0) / len(rs) * 100,
        "gross_r": sum(gs) / len(gs),
        "net_r": sum(rs) / len(rs),
        "net2x_r": sum(r2) / len(r2),
        "total_r": sum(rs),
        "pf": CM.profit_factor(rs),
        "t_stat": CM.t_stat(rs),
        "net_bps": sum(r["net_bps"] for r in rows) / len(rows),
        "tp_rate": sum(1 for r in rows if r["exit_reason"] == "TP") / len(rows) * 100,
        "sl_rate": sum(1 for r in rows if r["exit_reason"] == "SL") / len(rows) * 100,
        "time_rate": sum(1 for r in rows if r["exit_reason"] == "TIME") / len(rows) * 100,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--k", type=int, default=15)
    ap.add_argument("--H", type=int, default=60)
    ap.add_argument("--z", type=float, default=2.0)
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--slippage-pips", type=float, default=0.2)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    out_dir = args.out_dir or (CM.OUT_ROOT / f"discovery_impulse_strategy_k{args.k}_H{args.H}_z{args.z}")
    out_dir.mkdir(parents=True, exist_ok=True)

    configs = []
    for mode in ("fade", "continuation"):
        for tf in (0.5, 0.75):
            for sf in (0.5, 1.0):
                configs.append((mode, tf, sf))

    trades = []
    for sym in symbols:
        path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
        if not path.exists():
            print(f"[skip] missing {path}", file=sys.stderr)
            continue
        bars = CM.load_intraday_bars(path)
        by_day = defaultdict(list)
        for day, minute, o, h, l, c, vol in bars:
            if ROLLOVER_START <= minute < ROLLOVER_END:
                continue
            by_day[day].append((minute, o, h, l, c))
        pip = CM.PIP_SIZE.get(sym, 0.0001)
        cost_price = (args.spread_pips + args.slippage_pips) * pip
        n_events = 0
        for day in sorted(by_day):
            raw = sorted(by_day[day])
            segs = []
            cur = []
            for b in raw:
                if cur and b[0] - cur[-1][0] != 1:
                    segs.append(cur)
                    cur = []
                cur.append(b)
            if cur:
                segs.append(cur)
            per = period_of(day)
            wd = CM.day_to_date(day).weekday()
            for seg in segs:
                n = len(seg)
                if n < args.k + args.H + 5:
                    continue
                mins = [b[0] for b in seg]
                opens = [b[1] for b in seg]
                highs = [b[2] for b in seg]
                lows = [b[3] for b in seg]
                closes = [b[4] for b in seg]
                rets = [0.0] * n
                for j in range(1, n):
                    rets[j] = math.log(closes[j] / closes[j - 1]) if closes[j] > 0 and closes[j - 1] > 0 else 0.0
                pref = [0.0] * (n + 1)
                pref2 = [0.0] * (n + 1)
                for j in range(n):
                    pref[j + 1] = pref[j] + rets[j]
                    pref2[j + 1] = pref2[j] + rets[j] * rets[j]
                i = args.k + 1
                while i <= n - args.H - 1:
                    st = i - args.k
                    lo = max(1, st - 59)
                    cnt = st - lo + 1
                    if cnt < 25:
                        i += 1
                        continue
                    s = pref[st + 1] - pref[lo]
                    s2 = pref2[st + 1] - pref2[lo]
                    var = s2 / cnt - (s / cnt) ** 2
                    if var <= 0:
                        i += 1
                        continue
                    sd = math.sqrt(var)
                    rk = pref[i + 1] - pref[st + 1]
                    zval = rk / (sd * math.sqrt(args.k))
                    if abs(zval) >= args.z:
                        D = abs(closes[i] - closes[st])
                        P0 = closes[i]
                        entry = opens[i + 1]
                        if D > 0 and entry > 0:
                            dir_imp = 1 if rk > 0 else -1
                            n_events += 1
                            for mode, tf, sf in configs:
                                res = simulate_trade(mode, dir_imp, P0, D, entry,
                                                     highs, lows, closes, i, args.H, tf, sf)
                                if res is None:
                                    continue
                                risk = res["risk"]
                                gross_r = res["gross_price"] / risk
                                net_price = res["gross_price"] - cost_price
                                net_r = net_price / risk
                                trades.append({
                                    "symbol": sym, "mode": mode, "target": tf, "stop": sf,
                                    "day": day, "period": per, "session": session_of(mins[i]),
                                    "weekday": wd, "z": abs(zval),
                                    "zbucket": "2-2.5" if abs(zval) < 2.5 else ("2.5-3" if abs(zval) < 3 else "3+"),
                                    "impulse_bps": abs(entry / closes[st] - 1) * 1e4,
                                    "dir": res["dir"], "exit_reason": res["exit_reason"],
                                    "risk_pips": risk / pip,
                                    "gross_r": gross_r, "net_r": net_r,
                                    "net2x_r": 2 * net_r - gross_r,
                                    "net_bps": net_price / entry * 1e4,
                                    "hold_min": res["hold_min"],
                                })
                        i += args.H
                    else:
                        i += 1
        print(f"[{sym}] events={n_events}", flush=True)
        del bars, by_day

    # Summaries
    summary_rows = []
    report = [
        "# Discovery D3.1b — explicit impulse fade/continuation rule family (FX7 M1)",
        "",
        f"- Signal: {args.k}m impulse |z|>={args.z} (sigma prior 60m), H={args.H}m horizon, rollover 17:00-18:59 excluded.",
        f"- Entry next M1 open; targets/stops anchored to impulse endpoint P0 as fractions of impulse D.",
        f"- Costs: {args.spread_pips} pip spread + {args.slippage_pips} pip slippage round trip; net2x_r doubles cost.",
        f"- Events: {len(trades)//len(configs) if configs else 0}; total trade-variant rows: {len(trades)}",
        "",
        "## All variants (full 2020-2026 sample)",
        "",
        "| mode | target | stop | n | win% | gross R | net R | net2x R | PF | t | net bps | TP/SL/TIME% |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for mode, tf, sf in configs:
        rows = [t for t in trades if t["mode"] == mode and t["target"] == tf and t["stop"] == sf]
        st = summarize(rows)
        if not st["n"]:
            continue
        summary_rows.append({"scope": "all", "mode": mode, "target": tf, "stop": sf, **st})
        report.append(f"| {mode} | {tf:g} | {sf:g} | {st['n']} | {st['win_rate']:.1f}% "
                      f"| {st['gross_r']:.3f} | {st['net_r']:.3f} | {st['net2x_r']:.3f} "
                      f"| {st['pf']:.2f} | {st['t_stat']:.2f} | {st['net_bps']:.2f} "
                      f"| {st['tp_rate']:.0f}/{st['sl_rate']:.0f}/{st['time_rate']:.0f} |")
    report.append("")
    # primary-ish breakdown: all variants by period
    report.extend(["## Variant results by period (net R / n)", "",
                   "| mode | target | stop | 2020-21 | 2022-23 | 2024-25 | 2026 |",
                   "|---|---:|---:|---|---|---|---|"])
    for mode, tf, sf in configs:
        vals = []
        for per in ("2020-21", "2022-23", "2024-25", "2026"):
            rows = [t for t in trades if t["mode"] == mode and t["target"] == tf
                    and t["stop"] == sf and t["period"] == per]
            st = summarize(rows)
            vals.append(f"{st['net_r']:.3f}/{st['n']}" if st["n"] else "-")
        report.append(f"| {mode} | {tf:g} | {sf:g} | " + " | ".join(vals) + " |")
    report.append("")
    # session breakdown for fade t50 s1 maybe; show all fade variants by session? Keep fade t=.5 s=1 as illustrative.
    for mode, tf, sf in [("fade", 0.5, 1.0), ("continuation", 0.5, 1.0)]:
        rows = [t for t in trades if t["mode"] == mode and t["target"] == tf and t["stop"] == sf]
        report.extend([f"## {mode} target={tf:g} stop={sf:g} by session", "",
                       "| session | n | win% | net R | net2x R | PF | t |", "|---|---:|---:|---:|---:|---:|---:|"])
        for sess in ("asia", "prelondon", "london", "lunch", "ny", "late", "after"):
            sub = [t for t in rows if t["session"] == sess]
            st = summarize(sub)
            if st["n"]:
                report.append(f"| {sess} | {st['n']} | {st['win_rate']:.1f}% | {st['net_r']:.3f} "
                              f"| {st['net2x_r']:.3f} | {st['pf']:.2f} | {st['t_stat']:.2f} |")
        report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "summary.csv", summary_rows)
    CM.write_csv(out_dir / "trades.csv", trades)
    print(f"Wrote {out_dir / 'report.md'}, summary.csv, trades.csv")
    for row in summary_rows:
        print(f"{row['mode']:>12} t={row['target']:g} s={row['stop']:g}: n={row['n']} "
              f"win={row['win_rate']:.1f}% gross={row['gross_r']:.3f} net={row['net_r']:.3f} "
              f"net2x={row['net2x_r']:.3f} t={row['t_stat']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
