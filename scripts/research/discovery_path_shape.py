#!/usr/bin/env python3
"""Discovery D3.1 — impulse → retracement/continuation conditional statistics (M1).

For each symbol/day segment of consecutive NY-minute bars (rollover minutes
17:00-18:59 excluded), look for normalized k-minute impulses:
    z = r_k / (sigma_1m * sqrt(k))   with sigma from prior 60 one-minute returns
Events require |z| >= threshold and non-overlapping observation windows (H min).

Metrics after the impulse endpoint:
  - max retracement depth (fraction of impulse size D)
  - max continuation/extension (fraction of D)
  - final move over H (fraction of D)
  - hit rates for 25/50/75/100% retracement
  - time to 50% retracement (minutes, censored if not hit)

Compared against non-overlapping random-time windows (same symbol/period/session
mix) to see whether large impulses behave differently from ordinary paths.

Usage:
  python3 scripts/research/discovery_path_shape.py --k 15 --H 60 --z 2.0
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


def path_metrics(direction: int, close0: float, D: float,
                 highs, lows, closes, i: int, H: int):
    """Metrics for window bars i+1 .. i+H after impulse endpoint i."""
    fh = highs[i + 1:i + H + 1]
    fl = lows[i + 1:i + H + 1]
    fc = closes[i + 1:i + H + 1]
    if len(fl) < H or D <= 0:
        return None
    if direction > 0:
        max_ret = max(0.0, (close0 - min(fl)) / D)
        max_ext = max(0.0, (max(fh) - close0) / D)
        final = (fc[-1] - close0) / D
        t50 = next((j + 1 for j, v in enumerate(fl) if v <= close0 - 0.5 * D), H)
    else:
        max_ret = max(0.0, (max(fh) - close0) / D)
        max_ext = max(0.0, (close0 - min(fl)) / D)
        final = (close0 - fc[-1]) / D
        t50 = next((j + 1 for j, v in enumerate(fh) if v >= close0 + 0.5 * D), H)
    return {
        "max_ret": max_ret,
        "max_ext": max_ext,
        "final": final,
        "hit25": int(max_ret >= 0.25),
        "hit50": int(max_ret >= 0.50),
        "hit75": int(max_ret >= 0.75),
        "hit100": int(max_ret >= 1.00),
        "t50": t50,
    }


def summarize(rows: list[dict]) -> dict:
    if not rows:
        return {"n": 0}
    def q(vals, p):
        s = sorted(vals)
        return s[min(len(s) - 1, int(len(s) * p))]
    mr = [r["max_ret"] for r in rows]
    me = [r["max_ext"] for r in rows]
    fn = [r["final"] for r in rows]
    t50 = [r["t50"] for r in rows]
    return {
        "n": len(rows),
        "ret_med": q(mr, 0.5), "ret_mean": sum(mr) / len(mr), "ret_p75": q(mr, 0.75),
        "ext_med": q(me, 0.5), "ext_mean": sum(me) / len(me),
        "final_med": q(fn, 0.5), "final_mean": sum(fn) / len(fn),
        "hit25": sum(r["hit25"] for r in rows) / len(rows) * 100,
        "hit50": sum(r["hit50"] for r in rows) / len(rows) * 100,
        "hit75": sum(r["hit75"] for r in rows) / len(rows) * 100,
        "hit100": sum(r["hit100"] for r in rows) / len(rows) * 100,
        "t50_med": q(t50, 0.5), "t50_mean": sum(t50) / len(t50),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default=",".join(CM.FX_SYMBOLS))
    ap.add_argument("--k", type=int, default=15)
    ap.add_argument("--H", type=int, default=60)
    ap.add_argument("--z", type=float, default=2.0)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    symbols = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    out_dir = args.out_dir or (CM.OUT_ROOT / f"discovery_path_k{args.k}_H{args.H}_z{args.z}")
    out_dir.mkdir(parents=True, exist_ok=True)
    events = []
    baseline = []

    for sym in symbols:
        path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
        if not path.exists():
            print(f"[skip] missing {path}", file=sys.stderr)
            continue
        bars = CM.load_intraday_bars(path)
        # group by NY day, split into segments outside rollover window
        by_day = defaultdict(list)
        for day, minute, o, h, l, c, vol in bars:
            if ROLLOVER_START <= minute < ROLLOVER_END:
                continue
            by_day[day].append((minute, o, h, l, c))
        n_events_sym = 0
        for day in sorted(by_day):
            raw = sorted(by_day[day])
            # split on non-consecutive minutes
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
                highs = [b[2] for b in seg]
                lows = [b[3] for b in seg]
                closes = [b[4] for b in seg]
                # log returns: valid between consecutive bars (segment ensures consecutive)
                rets = [0.0] * n
                for j in range(1, n):
                    rets[j] = math.log(closes[j] / closes[j - 1]) if closes[j] > 0 and closes[j - 1] > 0 else 0.0
                # event scan with cooldown H (non-overlapping observation windows)
                i = args.k + 1
                while i <= n - args.H - 1:
                    # sigma from prior 60 returns ending at impulse start index i-k
                    st = i - args.k
                    lo = max(1, st - 59)
                    win = rets[lo:st + 1]
                    if len(win) < 25:
                        i += 1
                        continue
                    sd = statistics.pstdev(win)
                    if sd <= 0:
                        i += 1
                        continue
                    rk = sum(rets[st + 1:i + 1])
                    z = rk / (sd * math.sqrt(args.k))
                    if abs(z) >= args.z:
                        D = abs(closes[i] - closes[st])
                        if D > 0:
                            direction = 1 if rk > 0 else -1
                            m = path_metrics(direction, closes[i], D, highs, lows, closes, i, args.H)
                            if m is not None:
                                m.update({
                                    "symbol": sym, "day": day, "period": per,
                                    "session": session_of(mins[i]), "weekday": wd,
                                    "direction": direction, "z": abs(z),
                                    "zbucket": "2-2.5" if abs(z) < 2.5 else ("2.5-3" if abs(z) < 3 else "3+"),
                                    "impulse_bps": abs(closes[i] / closes[st] - 1) * 1e4,
                                })
                                events.append(m)
                                n_events_sym += 1
                        i += args.H
                    else:
                        i += 1
                # matched baseline: non-overlapping windows at step H
                ib = args.k + 1
                while ib <= n - args.H - 1:
                    st = ib - args.k
                    D = abs(closes[ib] - closes[st])
                    if D > 0:
                        direction = 1 if closes[ib] > closes[st] else -1
                        m = path_metrics(direction, closes[ib], D, highs, lows, closes, ib, args.H)
                        if m is not None:
                            m.update({"symbol": sym, "day": day, "period": per,
                                      "session": session_of(mins[ib]), "weekday": wd,
                                      "direction": direction})
                            baseline.append(m)
                    ib += args.H
        print(f"[{sym}] events={n_events_sym} segments_days={len(by_day)}", flush=True)
        del bars, by_day

    def write_group(rows, label):
        st = summarize(rows)
        return {"group": label, **st}

    summary_rows = []
    report = [
        f"# Discovery D3.1 — impulse → path behaviour (FX7 M1, 2020-2026)",
        "",
        f"- Definition: k={args.k} min impulse, z = r_k/(sigma_1m*sqrt(k)) with sigma from prior 60 returns; |z|>={args.z}",
        f"- Observation horizon H={args.H} min; non-overlapping event windows; rollover 17:00-18:59 NY excluded.",
        f"- Total impulse events: {len(events)}; baseline windows: {len(baseline)}",
        "- Metrics are in units of impulse size D unless stated; t50 in minutes (censored at H).",
        "",
        "## Event vs random-time baseline (pooled)",
        "",
        "| group | n | ret med | ret mean | ret p75 | ext med | final mean | hit25% | hit50% | hit75% | hit100% | t50 med |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for label, rows in [("events", events), ("baseline", baseline)]:
        st = summarize(rows)
        summary_rows.append(write_group(rows, label))
        if st["n"]:
            report.append(f"| {label} | {st['n']} | {st['ret_med']:.3f} | {st['ret_mean']:.3f} "
                          f"| {st['ret_p75']:.3f} | {st['ext_med']:.3f} | {st['final_mean']:.3f} "
                          f"| {st['hit25']:.1f} | {st['hit50']:.1f} | {st['hit75']:.1f} "
                          f"| {st['hit100']:.1f} | {st['t50_med']:.0f} |")
    # Breakouts
    def add_breakdown(title, keyfunc, keys, rows=events):
        report.extend(["", f"## {title}", "",
                       "| group | n | ret med | ret mean | ext med | final mean | hit50% | hit75% | t50 med |",
                       "|---|---:|---:|---:|---:|---:|---:|---:|---:|"])
        for k in keys:
            sub = [r for r in rows if keyfunc(r) == k]
            st = summarize(sub)
            if not st["n"]:
                continue
            summary_rows.append(write_group(sub, f"{title}:{k}"))
            report.append(f"| {k} | {st['n']} | {st['ret_med']:.3f} | {st['ret_mean']:.3f} "
                          f"| {st['ext_med']:.3f} | {st['final_mean']:.3f} | {st['hit50']:.1f} "
                          f"| {st['hit75']:.1f} | {st['t50_med']:.0f} |")
    add_breakdown("By direction", lambda r: "up" if r["direction"] > 0 else "down", ["up", "down"])
    add_breakdown("By z bucket", lambda r: r["zbucket"], ["2-2.5", "2.5-3", "3+"])
    add_breakdown("By session", lambda r: r["session"],
                  ["asia", "prelondon", "london", "lunch", "ny", "late", "after"])
    add_breakdown("By period", lambda r: r["period"], ["2020-21", "2022-23", "2024-25", "2026"])
    add_breakdown("By weekday", lambda r: str(r["weekday"]), ["0", "1", "2", "3", "4"])
    # By symbol
    add_breakdown("By symbol", lambda r: r["symbol"], symbols)
    report.append("")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "summary.csv", summary_rows)
    CM.write_csv(out_dir / "events.csv", events)
    print(f"Wrote {out_dir / 'report.md'}, summary.csv, events.csv")
    ev = summarize(events); ba = summarize(baseline)
    print(f"EVENTS n={ev.get('n',0)} ret_med={ev.get('ret_med',0):.3f} hit50={ev.get('hit50',0):.1f}% "
          f"BASELINE n={ba.get('n',0)} ret_med={ba.get('ret_med',0):.3f} hit50={ba.get('hit50',0):.1f}%")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
