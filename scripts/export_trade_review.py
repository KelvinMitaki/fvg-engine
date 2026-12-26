#!/usr/bin/env python3
"""Join FVG Engine trade + candidate logs into a chart-review export.

Outputs under data/analysis/v4_review/:
  - loss_trades.csv        all non-BE losing closes, full setup/trade detail
  - loss_trades_compact.csv compact chart-navigation columns
  - all_trades.csv         all closes (TP/SL/BE/news) with the same detail
  - summary.md             counts and loss breakdown by symbol
"""
from __future__ import annotations

import argparse
import calendar
import csv
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOGDIR = ROOT / ".cache/run_exec_all7_v4"
DEFAULT_OUT = ROOT / "data/analysis/v4_review"
FMT = "%Y.%m.%d %H:%M:%S"


def parse_dt(s: str) -> datetime | None:
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, FMT)
    except ValueError:
        return None


def fmt_dt(d: datetime | None) -> str:
    return d.strftime(FMT) if d else ""


def nth_weekday(year: int, month: int, weekday: int, nth: int) -> int:
    first_dow = calendar.weekday(year, month, 1)
    # calendar.weekday: Mon=0..Sun=6 -> convert to Sun=0..Sat=6
    first_sun0 = (first_dow + 1) % 7
    first = 1 + ((weekday - first_sun0) % 7)
    return first + (nth - 1) * 7


def last_weekday(year: int, month: int, weekday: int) -> int:
    dim = calendar.monthrange(year, month)[1]
    last_dow = (calendar.weekday(year, month, dim) + 1) % 7
    return dim - ((last_dow - weekday) % 7)


def utc_from_ny(ny: datetime) -> datetime:
    y = ny.year
    start = datetime(y, 3, nth_weekday(y, 3, 0, 2), 2, 0, 0)
    end = datetime(y, 11, nth_weekday(y, 11, 0, 1), 2, 0, 0)
    off = 4 if start <= ny < end else 5
    return ny.replace(tzinfo=timezone.utc) + __import__("datetime").timedelta(hours=off)


def eu_dst_active_utc(utc: datetime) -> bool:
    u = utc.replace(tzinfo=None)
    y = u.year
    start = datetime(y, 3, last_weekday(y, 3, 0), 1, 0, 0)
    end = datetime(y, 10, last_weekday(y, 10, 0), 1, 0, 0)
    return start <= u < end


def server_from_ny(ny: datetime) -> datetime:
    utc = utc_from_ny(ny).replace(tzinfo=None)
    off = 3 if eu_dst_active_utc(utc) else 2
    return utc + __import__("datetime").timedelta(hours=off)


def add_server_fields(rec: dict, ny_col: str) -> None:
    ny = parse_dt(rec.get(ny_col, ""))
    if ny:
        rec[ny_col.replace("_ny", "_utc")] = fmt_dt(utc_from_ny(ny).replace(tzinfo=None))
        rec[ny_col.replace("_ny", "_server")] = fmt_dt(server_from_ny(ny))


def first(rows: list[dict], event: str) -> dict:
    for r in rows:
        if r.get("event") == event:
            return r
    return {}


def build(logdir: Path, outdir: Path) -> int:
    trades = list(csv.DictReader((logdir / "fvg_trades.csv").open(newline="", encoding="utf-8")))
    cand = list(csv.DictReader((logdir / "fvg_candidates.csv").open(newline="", encoding="utf-8")))

    ok_actions = {"PLACED_LIMIT", "OPENED_MARKET", "OPENED_MARKET_RETRACE"}
    cand_by_ticket: dict[str, dict] = {}
    trigger_idx: dict[tuple[str, str, str], dict] = {}
    for r in cand:
        t = r.get("ticket", "")
        if t and r.get("exec_action") in ok_actions:
            cand_by_ticket[t] = r
        if r.get("event") == "TRIGGER":
            trigger_idx[(r.get("symbol", ""), r.get("direction", ""), r.get("ts_ny", ""))] = r

    by_ticket: dict[str, list[dict]] = defaultdict(list)
    for r in trades:
        key = r.get("order_ticket") or r.get("ticket", "")
        by_ticket[key].append(r)

    rows_all: list[dict] = []
    closes = [r for r in trades if r.get("event") == "CLOSE"]
    for cl in closes:
        key = cl.get("order_ticket") or cl.get("ticket", "")
        evs = by_ticket.get(key, [])
        op = first(evs, "OPEN")
        pl = first(evs, "PLACE_LIMIT")
        bes = [r for r in evs if r.get("event") == "BE"]
        ca = cand_by_ticket.get(key, {})
        if not ca:
            ca = cand_by_ticket.get(op.get("order_ticket", ""), {})
        # Pre-window candidates log a PREWIN_TRIGGER row without MSS fields;
        # recover them from the origin TRIGGER row when available.
        ca_mss_swing = ca.get("mss_swing_ny", "")
        ca_mss_swing_price = ca.get("mss_swing_price", "")
        ca_mss_confirm = ca.get("mss_confirm_ny", "")
        if ca.get("event") == "PREWIN_TRIGGER" and not ca_mss_swing:
            notes = ca.get("notes", "")
            m = __import__("re").search(r"origin_trigger=([0-9.: ]+)", notes)
            if m:
                orig = trigger_idx.get((ca.get("symbol", ""), ca.get("direction", ""), m.group(1)))
                if orig:
                    ca_mss_swing = orig.get("mss_swing_ny", "")
                    ca_mss_swing_price = orig.get("mss_swing_price", "")
                    ca_mss_confirm = orig.get("mss_confirm_ny", "")
        result = cl.get("exit_reason", "")
        pnl = cl.get("pnl", "")
        is_loss = result not in ("TP", "BE") and float(pnl or 0) < 0
        is_be = result == "BE"
        outcome = "BE" if is_be else ("LOSS" if is_loss else "WIN")

        rec = {
            "outcome": outcome,
            "result": result,
            "symbol": cl.get("symbol", ""),
            "direction": cl.get("direction", ""),
            "position_ticket": cl.get("ticket", ""),
            "order_ticket": cl.get("order_ticket", ""),
            "entry_type": op.get("entry_type", cl.get("entry_type", "")),
            "entry_time_ny": op.get("ts_ny", ""),
            "entry_price": op.get("price", ""),
            "initial_sl": op.get("sl", ""),
            "initial_tp": op.get("tp", ""),
            "final_sl": cl.get("sl", ""),
            "be_moved": "1" if bes else "0",
            "be_time_ny": bes[0].get("ts_ny", "") if bes else "",
            "be_sl": bes[0].get("price", "") if bes else "",
            "exit_time_ny": cl.get("ts_ny", ""),
            "exit_price": cl.get("price", ""),
            "exit_reason": result,
            "r_multiple": cl.get("r_multiple", ""),
            "pnl": pnl,
            "lot": op.get("lot", ""),
            "risk_amount": op.get("risk_amount", ""),
            "risk_pct": op.get("risk_pct", ""),
            "daily_losses_at_close": cl.get("daily_losses", ""),
            "daily_pnl_pct_at_close": cl.get("daily_pnl_pct", ""),
            "day_win_at_close": cl.get("day_win", ""),
            "day_stopped_at_close": cl.get("day_stopped", ""),
            # candidate / signal context
            "candidate_event": ca.get("event", ""),
            "trigger_ny": ca.get("trigger_ny", ca.get("ts_ny", "")),
            "decision": ca.get("decision", ""),
            "decision_reason": ca.get("reason", ""),
            "retrace_case": ca.get("retrace_case", ""),
            "limit_price": ca.get("limit_price", ""),
            "entry_ref": ca.get("entry_ref", ""),
            "score": ca.get("score", ""),
            "session": ca.get("session", ""),
            "news_state": ca.get("news_state", ""),
            "news_events": ca.get("news_events", ""),
            "htf_tf": ca.get("htf_tf", ""),
            "htf_form_ny": ca.get("htf_form_ny", ""),
            "htf_tap_ny": ca.get("htf_tap_ny", ""),
            "htf_zone_bottom": ca.get("htf_bottom", ""),
            "htf_zone_top": ca.get("htf_top", ""),
            "htf_lookback": ca.get("htf_lookback", ""),
            "opposing_count": ca.get("opposing_count", ""),
            "opposing_detail": ca.get("opposing_detail", ""),
            "dol_label": ca.get("dol_label", ""),
            "dol_price": ca.get("dol_price", ""),
            "dol_dist_pips": ca.get("dol_dist", ""),
            "dol_room_r": ca.get("dol_room_r", ""),
            "dol_min_rr": ca.get("dol_min_rr", ""),
            "mss_tf": ca.get("mss_tf", ""),
            "fvg_tf": ca.get("fvg_tf", ""),
            "mss_swing_ny": ca_mss_swing,
            "mss_swing_price": ca_mss_swing_price,
            "mss_confirm_ny": ca_mss_confirm,
            "fvg_form_ny": ca.get("fvg_form_ny", ""),
            "fvg_top": ca.get("fvg_top", ""),
            "fvg_bottom": ca.get("fvg_bottom", ""),
            "fvg_touches": ca.get("fvg_touches", ""),
            "adr": ca.get("adr", ""),
            "adr_days": ca.get("adr_n", ""),
            "sl_adr_mult": ca.get("sl_adr_mult", ""),
            "sl_planned_pips": ca.get("sl_planned", ""),
            "sl_signal_pips": ca.get("sl_dist_pips", ""),
            "sl_dist_ok": ca.get("sl_dist_ok", ""),
            "signal_sl": ca.get("sl", ""),
            "candidate_notes": ca.get("notes", ""),
            "place_notes": pl.get("notes", ""),
            "close_notes": cl.get("notes", ""),
        }
        add_server_fields(rec, "entry_time_ny")
        add_server_fields(rec, "exit_time_ny")
        add_server_fields(rec, "trigger_ny")
        add_server_fields(rec, "htf_form_ny")
        add_server_fields(rec, "htf_tap_ny")
        add_server_fields(rec, "mss_swing_ny")
        add_server_fields(rec, "mss_confirm_ny")
        add_server_fields(rec, "fvg_form_ny")
        rows_all.append(rec)

    rows_all.sort(key=lambda r: r.get("entry_time_ny", ""))
    # Assign stable ids.
    for i, r in enumerate(rows_all, 1):
        r["trade_id"] = f"T{i:03d}"

    losses = [r for r in rows_all if r["outcome"] == "LOSS"]
    for i, r in enumerate(losses, 1):
        r["loss_id"] = f"L{i:03d}"

    outdir.mkdir(parents=True, exist_ok=True)
    field_order = ["loss_id", "trade_id", "outcome", "result", "symbol", "direction",
                   "entry_type", "entry_time_ny", "entry_time_utc", "entry_time_server",
                   "entry_price", "initial_sl", "initial_tp", "final_sl", "be_moved",
                   "be_time_ny", "be_sl", "exit_time_ny", "exit_time_utc",
                   "exit_time_server", "exit_price", "exit_reason", "r_multiple", "pnl",
                   "lot", "risk_amount", "risk_pct", "daily_losses_at_close",
                   "daily_pnl_pct_at_close", "day_win_at_close", "day_stopped_at_close",
                   "candidate_event", "trigger_ny", "trigger_utc", "trigger_server",
                   "decision", "decision_reason", "retrace_case", "limit_price",
                   "entry_ref", "score", "session", "news_state", "news_events",
                   "htf_tf", "htf_form_ny", "htf_form_utc", "htf_form_server",
                   "htf_tap_ny", "htf_tap_utc", "htf_tap_server",
                   "htf_zone_bottom", "htf_zone_top", "htf_lookback",
                   "opposing_count", "opposing_detail", "dol_label", "dol_price",
                   "dol_dist_pips", "dol_room_r", "dol_min_rr",
                   "mss_tf", "fvg_tf", "mss_swing_ny", "mss_swing_utc", "mss_swing_server",
                   "mss_swing_price", "mss_confirm_ny", "mss_confirm_utc", "mss_confirm_server",
                   "fvg_form_ny", "fvg_form_utc", "fvg_form_server", "fvg_top", "fvg_bottom",
                   "fvg_touches", "adr", "adr_days", "sl_adr_mult", "sl_planned_pips",
                   "sl_signal_pips", "sl_dist_ok", "signal_sl", "candidate_notes",
                   "place_notes", "close_notes", "position_ticket", "order_ticket"]

    def write_csv(path: Path, rows: list[dict], fields: list[str]) -> None:
        with path.open("w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)

    write_csv(outdir / "loss_trades.csv", losses, field_order)
    write_csv(outdir / "all_trades.csv", rows_all, field_order)
    by_sym_files: dict[str, list[dict]] = defaultdict(list)
    for r in losses:
        by_sym_files[r["symbol"]].append(r)
    for sym, srows in sorted(by_sym_files.items()):
        write_csv(outdir / f"loss_trades_{sym}.csv", srows, field_order)

    compact_fields = [
        "loss_id", "trade_id", "symbol", "direction", "entry_type",
        "entry_time_ny", "entry_time_server", "entry_price", "initial_sl", "initial_tp",
        "final_sl", "be_moved", "exit_time_ny", "exit_time_server", "exit_price",
        "exit_reason", "r_multiple", "pnl", "htf_tf", "htf_form_ny", "htf_form_server",
        "htf_tap_ny", "htf_tap_server", "htf_zone_bottom", "htf_zone_top",
        "opposing_count", "opposing_detail", "dol_label", "dol_price", "dol_room_r",
        "mss_tf", "fvg_tf", "mss_swing_ny", "mss_confirm_ny", "fvg_form_ny",
        "fvg_top", "fvg_bottom", "trigger_ny", "trigger_server", "decision",
        "decision_reason", "retrace_case", "limit_price", "score", "news_state",
        "news_events", "candidate_notes", "close_notes",
    ]
    for r in losses:
        r["chart_hint"] = (
            f"{r['symbol']} {r['direction']} {r['entry_type']} | "
            f"entry {r['entry_time_server']} srv / {r['entry_time_ny']} NY | "
            f"HTF {r['htf_tf']} {r['htf_form_ny']}->{r['htf_tap_ny']} | "
            f"trigger {r['trigger_ny']} NY | exit {r['exit_time_ny']} NY"
        )
    compact_fields = ["chart_hint"] + compact_fields
    write_csv(outdir / "loss_trades_compact.csv", losses, compact_fields)

    # Summary markdown
    by_sym = defaultdict(lambda: {"n": 0, "pnl": 0.0, "sl": 0, "other": 0})
    for r in losses:
        b = by_sym[r["symbol"]]
        b["n"] += 1
        b["pnl"] += float(r["pnl"] or 0)
        if r["exit_reason"] == "SL":
            b["sl"] += 1
        else:
            b["other"] += 1
    try:
        src_display = logdir.resolve().relative_to(ROOT)
    except ValueError:
        src_display = logdir
    md = [
        f"# {logdir.name} losing trades — chart review",
        "",
        f"Source: `{src_display}`",
        f"Actual losing closes (non-BE): **{len(losses)}**",
        f"All closes: **{len(rows_all)}** (TP {sum(1 for r in rows_all if r['result']=='TP')}, "
        f"SL {sum(1 for r in rows_all if r['result']=='SL')}, "
        f"BE {sum(1 for r in rows_all if r['result']=='BE')}, "
        f"other {sum(1 for r in rows_all if r['result'] not in ('TP','SL','BE'))})",
        "",
        "## Losses by symbol",
        "",
        "| symbol | losses | SL | other | net PnL |",
        "|---|---:|---:|---:|---:|",
    ]
    for sym in sorted(by_sym):
        b = by_sym[sym]
        md.append(f"| {sym} | {b['n']} | {b['sl']} | {b['other']} | {b['pnl']:.2f} |")
    md.append("")
    md.append("## Files")
    md.append("- `loss_trades.csv` — full joined detail (signal, HTF setup, DOL, MSS/FVG, entry/exit, NY/UTC/server times)")
    md.append("- `loss_trades_compact.csv` — compact chart-navigation view")
    md.append("- `loss_trades_<SYMBOL>.csv` — per-pair copies of the full loss detail")
    md.append("- `all_trades.csv` — all closes for comparison (TP/SL/BE/news)")
    (outdir / "summary.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:14]))
    print(f"\nWrote {outdir}/loss_trades.csv ({len(losses)} rows), loss_trades_compact.csv, all_trades.csv ({len(rows_all)} rows), summary.md")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--logdir", type=Path, default=DEFAULT_LOGDIR)
    ap.add_argument("--outdir", type=Path, default=DEFAULT_OUT)
    args = ap.parse_args()
    return build(args.logdir, args.outdir)


if __name__ == "__main__":
    raise SystemExit(main())
