#!/usr/bin/env python3
"""Feature diagnostic on dwfvg trade log (no rule changes).

Reads a trades.csv produced by study_dwfvg.py (must include feature columns),
filters to a chosen config (default primary M15/3R/newest/Asian-blocked), and
reports expectancy by feature bucket across dev / val / holdout, including a
2x-cost stress (net_r_2x = gross_r - 2*(gross_r - net_r)).

This is hypothesis generation, not promotion. Any bucket that looks positive
across all splits must be pre-registered and validated on a fresh sample
(e.g., earlier years or different markets).

Usage:
  python3 scripts/research/diagnose_dwfvg.py --trades data/research/dwfvg_primary/trades.csv
  python3 scripts/research/diagnose_dwfvg.py --trades ... --trigger M15 --rr 3 --priority newest --asian 0
"""
from __future__ import annotations

import argparse
import bisect
import csv
import statistics
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

SPLITS = [("dev", 20220101, 20240101), ("val", 20240101, 20260101),
          ("holdout", 20260101, 20261231)]


def fnum(r, k):
    try:
        return float(r.get(k) or 0.0)
    except ValueError:
        return 0.0


def qbins(values, n=4):
    vals = sorted(v for v in values if v is not None)
    if not vals:
        return [0.0] * (n - 1)
    return [vals[int(len(vals) * i / n)] for i in range(1, n)]


def bucket_label(feature, r, cuts):
    if feature == "entry_session":
        return r["entry_session"]
    if feature == "entry_hour":
        h = int(fnum(r, "entry_hour"))
        return f"{h:02d}"
    if feature == "state":
        return r["state"]
    if feature == "setup_tf":
        return r["setup_tf"]
    if feature == "direction":
        return "long" if int(fnum(r, "direction")) > 0 else "short"
    if feature == "trend_align":
        return str(int(fnum(r, "trend_align")))
    if feature == "trend_stack":
        return str(int(fnum(r, "trend_stack")))
    if feature == "trend_dist50_sign":
        v = fnum(r, "trend_dist50")
        return "above" if v > 0 else ("below" if v < 0 else "flat")
    if feature == "trend_slope50_sign":
        v = fnum(r, "trend_slope50")
        return "up" if v > 0 else ("down" if v < 0 else "flat")
    if feature == "form_to_tap":
        d = int(fnum(r, "form_to_tap_bars"))
        if d <= 1: return "1"
        if d == 2: return "2"
        if d <= 5: return "3-5"
        if d <= 10: return "6-10"
        return "11+"
    if feature == "tap_to_entry":
        d = int(fnum(r, "tap_to_entry_bars"))
        if d <= 0: return "0"
        if d == 1: return "1"
        if d <= 3: return "2-3"
        return "4+"
    if feature == "pair_mom20_rank_dir":
        rk = fnum(r, feature)
        if rk <= 2: return "low(1-2)"
        if rk <= 5: return "mid(3-5)"
        return "high(6-7)"
    val = r.get(feature)
    if val in (None, ""):
        return "missing"
    v = fnum(r, feature)
    labels = ["Q1", "Q2", "Q3", "Q4"]
    for i, c in enumerate(cuts):
        if v <= c:
            return labels[i]
    return labels[len(cuts)]


FEATURES = [
    "entry_session", "entry_hour", "state", "setup_tf", "direction",
    "trend_align", "trend_stack", "trend_dist50_sign", "trend_slope50_sign",
    "vol_pct", "fvg_size_adr", "fvg_size_pips", "displacement_adr",
    "displacement_pips", "sl_to_adr", "form_to_tap", "tap_to_entry",
    "pair_mom20_rank_dir", "pair_mom20",
]


def add_pair_rank_features(rows, bars_dir: Path):
    """Add direction-aligned 20-day cross-pair momentum rank (1=weakest .. 7=strongest)."""
    by_sym: dict[str, tuple[list[int], list[float]]] = {}
    for sym in CM.FX_SYMBOLS:
        p = CM.bar_path(sym, "D1", bars_dir)
        if not p.exists():
            continue
        days, closes = [], []
        with p.open(newline="", encoding="utf-8") as f:
            for r in csv.DictReader(f):
                s = r["time_server"]
                days.append(int(s[0:4] + s[5:7] + s[8:10]))
                closes.append(float(r["close"]))
        by_sym[sym] = (days, closes)
    # momentum per row
    for r in rows:
        r["pair_mom20"] = ""
        r["pair_mom20_rank_dir"] = ""
        sym = r.get("symbol")
        if sym not in by_sym:
            continue
        days, closes = by_sym[sym]
        d = int(r["entry_day"])
        idx = bisect.bisect_left(days, d) - 1
        if idx >= 20 and closes[idx - 20]:
            r["pair_mom20"] = closes[idx] / closes[idx - 20] - 1.0
        else:
            r["pair_mom20"] = ""
    # rank per entry_day across symbols
    by_day: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("pair_mom20") not in ("", None):
            by_day[r["entry_day"]].append(r)
    for day, rs in by_day.items():
        order = sorted(rs, key=lambda x: fnum(x, "pair_mom20"))
        n = len(order)
        for i, r in enumerate(order):
            rank = i + 1  # 1 weakest .. n strongest
            raw = rank
            if int(fnum(r, "direction")) < 0:
                rank = n + 1 - rank
            r["pair_mom20_rank_raw"] = raw
            r["pair_mom20_rank_dir"] = rank


def stats(rows):
    if not rows:
        return None
    net = [fnum(r, "net_r") for r in rows]
    gross = [fnum(r, "gross_r") for r in rows]
    net2 = [2 * n - g for n, g in zip(net, gross)]
    return {
        "n": len(rows),
        "win": sum(1 for x in net if x > 0) / len(net) * 100,
        "exp": sum(net) / len(net),
        "exp2x": sum(net2) / len(net2),
        "gross": sum(gross) / len(gross),
        "pf": CM.profit_factor(net),
        "t": CM.t_stat(net),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--trades", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "dwfvg_diag")
    ap.add_argument("--trigger", default="M15")
    ap.add_argument("--rr", default="3")
    ap.add_argument("--priority", default="newest")
    ap.add_argument("--asian", default="0")
    ap.add_argument("--min-n", type=int, default=30)
    ap.add_argument("--bars-dir", type=Path, default=CM.BARS_DIR)
    ap.add_argument("--split-set", default="main", choices=["main", "early"])
    args = ap.parse_args()
    used_splits = SPLITS if args.split_set == "main" else [
        ("2020", 20200101, 20210101), ("2021", 20210101, 20220101)]
    rows = list(csv.DictReader(args.trades.open(newline="", encoding="utf-8")))
    add_pair_rank_features(rows, args.bars_dir)
    # Filter dimension config (default primary). Pass empty string to disable.
    def match(r, key, val):
        if not val:
            return True
        cur = str(r.get(key, ""))
        if key in ("rr",):
            try:
                return abs(float(cur) - float(val)) < 1e-9
            except ValueError:
                return False
        return cur == val
    rows = [r for r in rows
            if match(r, "trigger_tf", args.trigger) and match(r, "rr", args.rr)
            and match(r, "priority", args.priority) and match(r, "asian", args.asian)]
    if not rows:
        print("No rows after config filter", file=sys.stderr)
        return 2
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    report = ["# dwfvg feature diagnostics", "",
              f"- Source: {args.trades}",
              f"- Config filter: trigger={args.trigger or 'all'} rr={args.rr or 'all'} "
              f"priority={args.priority or 'all'} asian={args.asian or 'all'}",
              f"- Rows: {len(rows)}",
              "- net2x = net return with all-in costs doubled (gross - 2*(gross-net)).",
              "- This is exploratory; any candidate must be pre-registered and tested on fresh data.",
              ""]
    bucket_rows = []
    base_col = {
        "trend_dist50_sign": "trend_dist50",
        "trend_slope50_sign": "trend_slope50",
    }
    for feat in FEATURES:
        if base_col.get(feat, feat) not in rows[0]:
            report.append(f"## {feat}\n\n(missing column)\n")
            continue
        values = [fnum(r, feat) for r in rows if r.get(feat) not in (None, "")]
        cuts = qbins(values) if feat in ("vol_pct", "fvg_size_adr", "fvg_size_pips",
                                         "displacement_adr", "displacement_pips",
                                         "sl_to_adr", "pair_mom20") else []
        groups = defaultdict(list)
        for r in rows:
            groups[bucket_label(feat, r, cuts)].append(r)
        split_cols = " | ".join(f"{s[0]} exp/n" for s in used_splits)
        report.extend([f"## {feat}", "",
                       f"| bucket | n | win% | exp R | exp 2x | gross R | PF | t | {split_cols} |",
                       "|---|---:|---:|---:|---:|---:|---:|---:|" + "---|" * len(used_splits)])
        for b in sorted(groups):
            sub = groups[b]
            if len(sub) < args.min_n:
                continue
            st = stats(sub)
            split_txt = []
            split_ok = True
            for sname, s0, s1 in used_splits:
                ss = [r for r in sub if s0 <= int(r["entry_day"]) < s1]
                if len(ss) < 15:
                    split_txt.append("-")
                    split_ok = False
                    continue
                sst = stats(ss)
                split_txt.append(f"{sst['exp']:.3f}/{sst['n']}")
                if sst["exp"] <= 0:
                    split_ok = False
            flag = " ✓" if split_ok and st["exp2x"] > 0 else ""
            report.append(
                f"| {b}{flag} | {st['n']} | {st['win']:.1f}% | {st['exp']:.3f} "
                f"| {st['exp2x']:.3f} | {st['gross']:.3f} | {st['pf']:.2f} | {st['t']:.2f} "
                f"| " + " | ".join(split_txt) + " |"
            )
            bucket_rows.append({
                "feature": feat, "bucket": b, "splits_positive": int(split_ok),
                **st,
            })
        report.append("")
    # Candidate summary
    cands = [r for r in bucket_rows if r["splits_positive"] and r["exp2x"] > 0 and r["n"] >= 50]
    report.insert(0, "")
    report.insert(0, f"Potential candidates (positive all splits + 2x cost): {len(cands)}")
    report.insert(1, "")
    for c in cands:
        report.insert(2, f"- {c['feature']} = {c['bucket']}: n={c['n']}, exp={c['exp']:.3f}, "
                        f"exp2x={c['exp2x']:.3f}, t={c['t']:.2f}")
    (out_dir / "report.md").write_text("\n".join(report) + "\n", encoding="utf-8")
    CM.write_csv(out_dir / "buckets.csv", bucket_rows)
    print(f"Wrote {out_dir / 'report.md'}, buckets.csv; candidates={len(cands)}")
    for c in cands:
        print(f"  {c['feature']}={c['bucket']} n={c['n']} exp={c['exp']:.3f} exp2x={c['exp2x']:.3f} t={c['t']:.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
