#!/usr/bin/env python3
"""Cheap research screen: post-news reaction and drift on FX M5.

Uses the exported MT5 calendar snapshot (data/research/news/fvg_news.csv) and
M5 bars with NY timestamps. For each event and affected pair, compares the
close just before the release with closes at +30/+60/+120 minutes:

  reaction_30   = close(t+30) / close(t) - 1
  drift_30_60   = close(t+60) / close(t+30) - 1
  continuation  = sign(reaction_30) * drift

Positive continuation mean = post-news drift in the direction of the initial
reaction; negative = fade. USD events are mapped to all 7 FX pairs and
aggregated per event before statistics (avoids counting 7 correlated pairs as
7 independent observations).

This is an event-study screen, not a promotion decision. It does not model
news-time spread widening; treat bps results as optimistic until tested with
real-tick execution in an EA.

Usage:
  python3 scripts/research/study_post_news.py
  python3 scripts/research/study_post_news.py --kinds NFP,CPI --currencies USD
"""
from __future__ import annotations

import argparse
import bisect
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as C

CURRENCY_TO_SYMBOLS = {
    "USD": C.FX_SYMBOLS,
    "EUR": ["EURUSD"],
    "GBP": ["GBPUSD"],
    "JPY": ["USDJPY"],
    "CHF": ["USDCHF"],
    "CAD": ["USDCAD"],
    "AUD": ["AUDUSD"],
    "NZD": ["NZDUSD"],
}


def close_at(minutes: list[int], closes: list[float], target: int):
    """Close of the last bar whose open minute is strictly before target."""
    idx = bisect.bisect_left(minutes, target) - 1
    if idx < 0:
        return None
    return closes[idx]


def bar_open_at_or_after(minutes: list[int], target: int):
    idx = bisect.bisect_left(minutes, target)
    return idx if idx < len(minutes) else None


def load_bars_by_day(path: Path):
    bars = C.load_intraday_bars(path)
    by_day: dict[int, tuple[list[int], list[float]]] = {}
    tmp: dict[int, tuple[list[int], list[float]]] = defaultdict(lambda: ([], []))
    for day, minute, _o, _h, _l, close, _v in bars:
        mins, cls = tmp[day]
        mins.append(minute)
        cls.append(close)
    return dict(tmp)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--currencies", default="USD",
                    help="USD, or comma list, or 'all'")
    ap.add_argument("--kinds", default="FOMC_DECISION,FOMC_PRESSER,NFP,CPI,PPI")
    ap.add_argument("--spread-pips", type=float, default=1.0)
    ap.add_argument("--slippage-pips", type=float, default=0.2)
    ap.add_argument("--bars-dir", type=Path, default=C.BARS_DIR)
    ap.add_argument("--news-file", type=Path, default=C.NEWS_FILE)
    ap.add_argument("--out-dir", type=Path, default=None)
    args = ap.parse_args()
    out_dir = args.out_dir or (C.OUT_ROOT / "postnews")
    out_dir.mkdir(parents=True, exist_ok=True)
    if not args.news_file.exists():
        print(f"news file not found: {args.news_file}; run scripts/export_research_data.py",
              file=sys.stderr)
        return 2

    kinds = {k.strip().upper() for k in args.kinds.split(",") if k.strip()}
    if args.currencies.lower() == "all":
        currencies = set(CURRENCY_TO_SYMBOLS)
    else:
        currencies = {c.strip().upper() for c in args.currencies.split(",") if c.strip()}
    news = C.load_news(args.news_file)
    events = [r for r in news if r["kind"].upper() in kinds and r["currency"].upper() in currencies]
    print(f"Events selected: {len(events)} (currencies={sorted(currencies)}, kinds={sorted(kinds)})")

    # symbol -> events touching it
    events_by_sym: dict[str, list[dict]] = defaultdict(list)
    for ev in events:
        for sym in CURRENCY_TO_SYMBOLS.get(ev["currency"].upper(), []):
            events_by_sym[sym].append(ev)

    rows = []
    for sym in C.FX_SYMBOLS:
        sym_events = events_by_sym.get(sym, [])
        if not sym_events:
            continue
        path = C.bar_path(sym, "M5", args.bars_dir)
        if not path.exists():
            print(f"[skip] missing {path}", file=sys.stderr)
            continue
        by_day = load_bars_by_day(path)
        pip = C.PIP_SIZE.get(sym, 0.0001)
        cost_bps_round = None
        for ev in sym_events:
            day = ev["ny_day"]
            if day not in by_day:
                continue
            mins, closes = by_day[day]
            if not mins:
                continue
            m = ev["ny_min"]
            idx0 = bar_open_at_or_after(mins, m)
            if idx0 is None or idx0 < 1:
                continue
            # Require bars around the full window; skip holidays/half-days.
            pre_close = close_at(mins, closes, m)
            c30 = close_at(mins, closes, m + 30)
            c60 = close_at(mins, closes, m + 60)
            c120 = close_at(mins, closes, m + 120)
            if pre_close is None or c30 is None or c60 is None or c120 is None:
                continue
            if pre_close <= 0 or c30 <= 0 or c60 <= 0:
                continue
            reaction = c30 / pre_close - 1.0
            drift60 = c60 / c30 - 1.0
            drift120 = c120 / c30 - 1.0
            if abs(reaction) < 1e-12:
                continue
            sign_r = 1 if reaction > 0 else -1
            # Cost in bps for this pair at the pre-event price (round trip).
            cost_bps = (args.spread_pips + args.slippage_pips) * pip / pre_close * 1e4
            cont60_bps = sign_r * drift60 * 1e4
            cont120_bps = sign_r * drift120 * 1e4
            rows.append({
                "symbol": sym,
                "currency": ev["currency"],
                "kind": ev["kind"],
                "utc_time": ev["utc_time"],
                "ny_time": ev["ny_time"],
                "day": day,
                "reaction_30_bps": reaction * 1e4,
                "drift_30_60_bps": drift60 * 1e4,
                "drift_30_120_bps": drift120 * 1e4,
                "cont_60_bps": cont60_bps,
                "cont_120_bps": cont120_bps,
                "net_cont_60_bps": cont60_bps - cost_bps,
                "net_cont_120_bps": cont120_bps - cost_bps,
                "cost_bps": cost_bps,
            })
        del by_day
        print(f"  {sym}: {len(sym_events)} events touched")

    if not rows:
        print("No event rows produced.", file=sys.stderr)
        return 1

    # Aggregate per event (for USD events: average across the 7 pairs).
    by_event: dict[tuple[str, str, str], list[dict]] = defaultdict(list)
    for r in rows:
        by_event[(r["utc_time"], r["currency"], r["kind"])].append(r)
    events_agg = []
    for (utc, cur, kind), rs in by_event.items():
        if len(rs) < 2 and cur == "USD":
            continue
        events_agg.append({
            "utc_time": utc,
            "currency": cur,
            "kind": kind,
            "day": rs[0]["day"],
            "n_symbols": len(rs),
            "reaction_30_bps": C.mean([x["reaction_30_bps"] for x in rs]),
            "drift_30_60_bps": C.mean([x["drift_30_60_bps"] for x in rs]),
            "drift_30_120_bps": C.mean([x["drift_30_120_bps"] for x in rs]),
            "cont_60_bps": C.mean([x["cont_60_bps"] for x in rs]),
            "cont_120_bps": C.mean([x["cont_120_bps"] for x in rs]),
            "net_cont_60_bps": C.mean([x["net_cont_60_bps"] for x in rs]),
            "net_cont_120_bps": C.mean([x["net_cont_120_bps"] for x in rs]),
            "cost_bps": C.mean([x["cost_bps"] for x in rs]),
        })

    def stat_block(evs: list[dict], label: str) -> dict:
        if not evs:
            return {"label": label, "n": 0}
        c60 = [x["cont_60_bps"] for x in evs]
        c120 = [x["cont_120_bps"] for x in evs]
        n60 = [x["net_cont_60_bps"] for x in evs]
        n120 = [x["net_cont_120_bps"] for x in evs]
        react = [x["reaction_30_bps"] for x in evs]
        return {
            "label": label,
            "n": len(evs),
            "avg_abs_reaction_30_bps": C.mean([abs(x) for x in react]),
            "cont_60_bps": C.mean(c60),
            "cont_60_t": C.t_stat(c60),
            "cont_60_hit": sum(1 for x in c60 if x > 0) / len(c60),
            "cont_120_bps": C.mean(c120),
            "cont_120_t": C.t_stat(c120),
            "cont_120_hit": sum(1 for x in c120 if x > 0) / len(c120),
            "net_cont_60_bps": C.mean(n60),
            "net_cont_120_bps": C.mean(n120),
        }

    report = [
        "# Post-news event study — FX M5",
        "",
        f"- News snapshot: {args.news_file}",
        f"- Currencies: {sorted(currencies)}; kinds: {sorted(kinds)}",
        f"- Cost assumption for net columns: spread {args.spread_pips} + slippage {args.slippage_pips} pips round trip",
        "- One observation per event (USD events average the 7 pairs; non-USD single pair).",
        "- `cont_*` = sign(reaction 0-30m) * subsequent drift; positive = continuation, negative = fade.",
        "- Event-time spread widening is NOT modelled; net columns are optimistic.",
        "",
        "## By event kind",
        "",
        "| group | n | avg |reaction| bps | cont 60 bps | t | hit% | cont 120 bps | t | hit% | net 60 bps | net 120 bps |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    all_groups = [("all", events_agg)] + [
        (k, [e for e in events_agg if e["kind"] == k]) for k in sorted(kinds)
    ]
    summary_rows = []
    for label, evs in all_groups:
        st = stat_block(evs, label)
        summary_rows.append(st)
        if st["n"] == 0:
            continue
        report.append(
            f"| {label} | {st['n']} | {C.fmt(st['avg_abs_reaction_30_bps'],2)} "
            f"| {C.fmt(st['cont_60_bps'],2)} | {C.fmt(st['cont_60_t'],2)} "
            f"| {C.fmt(st['cont_60_hit']*100,1)}% | {C.fmt(st['cont_120_bps'],2)} "
            f"| {C.fmt(st['cont_120_t'],2)} | {C.fmt(st['cont_120_hit']*100,1)}% "
            f"| {C.fmt(st['net_cont_60_bps'],2)} | {C.fmt(st['net_cont_120_bps'],2)} |"
        )
    report.extend(["", "## By split (all kinds)", ""])
    report.append("| split | n | cont 60 bps | t | cont 120 bps | t | net 60 bps | net 120 bps |")
    report.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for name, start, end in C.SPLITS:
        evs = [e for e in events_agg if start <= e["day"] < end]
        st = stat_block(evs, name)
        if st["n"]:
            report.append(
                f"| {name} | {st['n']} | {C.fmt(st['cont_60_bps'],2)} | {C.fmt(st['cont_60_t'],2)} "
                f"| {C.fmt(st['cont_120_bps'],2)} | {C.fmt(st['cont_120_t'],2)} "
                f"| {C.fmt(st['net_cont_60_bps'],2)} | {C.fmt(st['net_cont_120_bps'],2)} |"
            )
    report.extend(["", "## By symbol (all kinds, validation+dev)", ""])
    report.append("| symbol | n | cont 60 bps | t | cont 120 bps | t |")
    report.append("|---|---:|---:|---:|---:|---:|")
    for sym in C.FX_SYMBOLS:
        rs = [r for r in rows if r["symbol"] == sym and r["day"] < 20260101]
        if not rs:
            continue
        c60 = [x["cont_60_bps"] for x in rs]
        c120 = [x["cont_120_bps"] for x in rs]
        report.append(f"| {sym} | {len(rs)} | {C.fmt(C.mean(c60),2)} | {C.fmt(C.t_stat(c60),2)} "
                      f"| {C.fmt(C.mean(c120),2)} | {C.fmt(C.t_stat(c120),2)} |")
    report.append("")

    report_path = out_dir / "report.md"
    report_path.write_text("\n".join(report) + "\n", encoding="utf-8")
    C.write_csv(out_dir / "summary.csv", summary_rows)
    C.write_csv(out_dir / "events.csv", events_agg)
    C.write_csv(out_dir / "event_symbols.csv", rows)
    C.write_json(out_dir / "summary.json", {"currencies": sorted(currencies),
                                            "kinds": sorted(kinds),
                                            "n_events": len(events),
                                            "n_symbol_rows": len(rows),
                                            "groups": summary_rows})
    print(f"Wrote {report_path}, summary.csv, events.csv")
    for r in summary_rows:
        if r["n"]:
            print(f"{r['label']:>14}: n={r['n']:>3} cont60={r['cont_60_bps']:>6.2f}bps "
                  f"t={r['cont_60_t']:>5.2f} cont120={r['cont_120_bps']:>6.2f}bps t={r['cont_120_t']:>5.2f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
