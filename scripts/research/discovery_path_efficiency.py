#!/usr/bin/env python3
"""Discovery D3.1c — path-efficiency conditioning of impulse paths (FX7 M1).

For each 15m |z|>=2 impulse event (same detection as D3.1/D3.1b), compute
Kaufman efficiency ratio over the impulse:
    ER = |close_i - close[i-k]| / sum(|close_j - close[j-1]|)
and compare retracement/extension geometry and primary fade/continuation
outcomes across ER quartiles (quartile edges computed from dev 2020-2023 only).

Usage:
  python3 scripts/research/discovery_path_efficiency.py --k 15 --H 60 --z 2.0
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
from discovery_path_shape import path_metrics
from discovery_impulse_strategy import simulate_trade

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


def summ(rows, key):
    vals = [r[key] for r in rows if r.get(key) is not None]
    if not vals:
        return 0.0, 0.0
    return sum(vals) / len(vals), statistics.median(vals)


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
    out_dir = args.out_dir or (CM.OUT_ROOT / "discovery_path_efficiency")
    out_dir.mkdir(parents=True, exist_ok=True)
    events = []

    for sym in symbols:
        path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
        if not path.exists():
            continue
        bars = CM.load_intraday_bars(path)
        by_day = defaultdict(list)
        for day, minute, o, h, l, c, vol in bars:
            if ROLLOVER_START <= minute < ROLLOVER_END:
                continue
            by_day[day].append((minute, o, h, l, c))
        pip = CM.PIP_SIZE.get(sym, 0.0001)
        cost_price = (args.spread_pips + args.slippage_pips) * pip
        n_ev = 0
        for day in sorted(by_day):
            raw = sorted(by_day[day])
            segs = []
            cur = []
            for b in raw:
                if cur and b[0] - cur[-1][0] != 1:
                    segs.append(cur); cur = []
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
                pref_abs = [0.0] * (n + 1)
                for j in range(n):
                    pref[j + 1] = pref[j] + rets[j]
                    pref2[j + 1] = pref2[j] + rets[j] * rets[j]
                    pref_abs[j + 1] = pref_abs[j] + abs(closes[j] - closes[j - 1]) if j > 0 else pref_abs[j]
                i = args.k + 1
                while i <= n - args.H - 1:
                    st = i - args.k
                    lo = max(1, st - 59)
                    cnt = st - lo + 1
                    if cnt < 25:
                        i += 1; continue
                    s = pref[st + 1] - pref[lo]
                    s2 = pref2[st + 1] - pref2[lo]
                    var = s2 / cnt - (s / cnt) ** 2
                    if var <= 0:
                        i += 1; continue
                    sd = math.sqrt(var)
                    rk = pref[i + 1] - pref[st + 1]
                    zval = rk / (sd * math.sqrt(args.k))
                    if abs(zval) >= args.z:
                        D = abs(closes[i] - closes[st])
                        path_sum = pref_abs[i + 1] - pref_abs[st + 1]
                        if D > 0 and path_sum > 0:
                            er = D / path_sum
                            dir_imp = 1 if rk > 0 else -1
                            pm = path_metrics(dir_imp, closes[i], D, highs, lows, closes, i, args.H)
                            if pm is not None:
                                entry = opens[i + 1]
                                res_f = simulate_trade("fade", dir_imp, closes[i], D, entry,
                                                       highs, lows, closes, i, args.H, 0.5, 1.0)
                                res_c = simulate_trade("continuation", dir_imp, closes[i], D, entry,
                                                       highs, lows, closes, i, args.H, 0.5, 1.0)
                                rec = {
                                    "symbol": sym, "day": day, "period": per,
                                    "session": session_of(mins[i]), "weekday": wd,
                                    "z": abs(zval), "dir_imp": dir_imp, "ER": er,
                                    "D_pips": D / pip,
                                    **pm,
                                }
                                if res_f:
                                    g = res_f["gross_price"] / res_f["risk"]
                                    rec["fade_gross_r"] = g
                                    rec["fade_net_r"] = (res_f["gross_price"] - cost_price) / res_f["risk"]
                                if res_c:
                                    g = res_c["gross_price"] / res_c["risk"]
                                    rec["cont_gross_r"] = g
                                    rec["cont_net_r"] = (res_c["gross_price"] - cost_price) / res_c["risk"]
                                events.append(rec)
                                n_ev += 1
                        i += args.H
                    else:
                        i += 1
        print(f"[{sym}] events={n_ev}", flush=True)
        del bars, by_day

    dev_er = sorted(e["ER"] for e in events if e["period"] in ("2020-21", "2022-23"))
    cuts = [dev_er[int(len(dev_er) * q)] for q in (0.25, 0.5, 0.75)] if dev_er else [0, 0, 0]
    print("ER dev quartile cuts:", [round(x, 4) for x in cuts], flush=True)

    def qlabel(er):
        if er <= cuts[0]: return "Q1_choppy"
        if er <= cuts[1]: return "Q2"
        if er <= cuts[2]: return "Q3"
        return "Q4_clean"

    for e in events:
        e["ERq"] = qlabel(e["ER"])

    report = [
        "# Discovery D3.1c — path-efficiency conditioning of impulse paths",
        "",
        f"- k={args.k}m impulse |z|>={args.z}, H={args.H}m; FX7 M1 2020-2026; rollover excluded.",
        f"- ER = |close_i-close[i-k]| / sum(|1m close changes|); dev ER quartile cuts: {[round(x,4) for x in cuts]}.",
        f"- Events: {len(events)}; costs: {args.spread_pips}+{args.slippage_pips} pips; primary rules fade/cont target .5D stop 1D.",
        "- ER quartiles computed on dev 2020-2023 events only, applied to all periods.",
        "",
        "## Path geometry by ER quartile (all events)",
        "",
        "| ER quartile | n | ER med | ret med | ret mean | hit50% | hit75% | hit100% | ext med | final mean | t50 med | fade gross R | fade net R | cont gross R | cont net R |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    summary_rows = []
    for q in ("Q1_choppy", "Q2", "Q3", "Q4_clean"):
        sub = [e for e in events if e["ERq"] == q]
        if not sub:
            continue
        def mean(k): return statistics.mean(e[k] for e in sub if e.get(k) is not None) if any(e.get(k) is not None for e in sub) else 0.0
        def med(k): return statistics.median(e[k] for e in sub if e.get(k) is not None) if any(e.get(k) is not None for e in sub) else 0.0
        st = {
            "ERq": q, "n": len(sub), "ER_med": med("ER"),
            "ret_med": med("max_ret"), "ret_mean": mean("max_ret"),
            "hit50": mean("hit50") * 100 if any("hit50" in e for e in sub) else 0.0,
            "hit75": mean("hit75") * 100, "hit100": mean("hit100") * 100,
            "ext_med": med("max_ext"), "final_mean": mean("final"), "t50_med": med("t50"),
            "fade_gross": mean("fade_gross_r"), "fade_net": mean("fade_net_r"),
            "cont_gross": mean("cont_gross_r"), "cont_net": mean("cont_net_r"),
        }
        summary_rows.append(st)
        report.append(
            f"| {q} | {st['n']} | {st['ER_med']:.3f} | {st['ret_med']:.3f} | {st['ret_mean']:.3f} "
            f"| {st['hit50']:.1f} | {st['hit75']:.1f} | {st['hit100']:.1f} | {st['ext_med']:.3f} "
            f"| {st['final_mean']:.3f} | {st['t50_med']:.0f} | {st['fade_gross']:.3f} | {st['fade_net']:.3f} "
            f"| {st['cont_gross']:.3f} | {st['cont_net']:.3f} |"
        )
    # Period stability: Q1 vs Q4 ret_med / hit50 by period
    report.extend(["", "## Choosy vs clean by period (ret med / hit50% / fade gross R)", "",
                   "| period | Q1 n | Q1 ret med | Q1 hit50 | Q1 fade gross | Q4 n | Q4 ret med | Q4 hit50 | Q4 fade gross |",
                   "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
    for per in ("2020-21", "2022-23", "2024-25", "2026"):
        q1 = [e for e in events if e["period"] == per and e["ERq"] == "Q1_choppy"]
        q4 = [e for e in events if e["period"] == per and e["ERq"] == "Q4_clean"]
        def ms(sub):
            if not sub: return 0, 0, 0, 0
            return (len(sub), statistics.median(e["max_ret"] for e in sub),
                    statistics.mean(e["hit50"] for e in sub) * 100,
                    statistics.mean(e["fade_gross_r"] for e in sub if e.get("fade_gross_r") is not None))
        a = ms(q1); b = ms(q4)
        report.append(f"| {per} | {a[0]} | {a[1]:.3f} | {a[2]:.1f} | {a[3]:.3f} "
                      f"| {b[0]} | {b[1]:.3f} | {b[2]:.1f} | {b[3]:.3f} |")
    # ER vs retracement correlation
    if events:
        def corr(xs, ys):
            n = len(xs); mx = sum(xs) / n; my = sum(ys) / n
            cov = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
            vx = sum((xs[i] - mx) ** 2 for i in range(n)); vy = sum((ys[i] - my) ** 2 for i in range(n))
            return cov / math.sqrt(vx * vy) if vx > 0 and vy > 0 else 0.0
        c1 = corr([e["ER"] for e in events], [e["max_ret"] for e in events])
        c2 = corr([e["ER"] for e in events], [e["hit50"] for e in events])
        report.extend(["", f"- Correlation ER vs max_ret: **{c1:.3f}**; ER vs hit50: **{c2:.3f}**", ""])
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "summary.csv", summary_rows)
    CM.write_csv(out_dir / "events.csv", events)
    print(f"Wrote {out_dir / 'report.md'}, summary.csv, events.csv")
    for s in summary_rows:
        print(f"{s['ERq']}: n={s['n']} ret_med={s['ret_med']:.3f} hit50={s['hit50']:.1f}% "
              f"fade_gross={s['fade_gross']:.3f} fade_net={s['fade_net']:.3f} "
              f"cont_gross={s['cont_gross']:.3f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
