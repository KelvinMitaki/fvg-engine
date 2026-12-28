#!/usr/bin/env python3
"""PP-2D — tick-resolution forward-path pilot on HistData quote ticks.

EURUSD/GBPUSD 2025-09..2025-11 only; frozen RL-1 events + matched controls.
Builds tick mid-path metrics anchored on the last valid quote at/before the
decision close, plus same-event frozen PP-2 M1 metrics for events.

Pre-registered definitions: see research/pp/registry.csv (PP-2D).
Outputs data/research/pp/pp2d/pp2d_rows.csv.gz
"""
from __future__ import annotations

import argparse
import csv
import gzip
import io
import math
import sys
import time
import zipfile
from array import array
from bisect import bisect_left, bisect_right
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import pp2_build_metrics as P2
import histdata_ticks as HD

HORIZONS = (60, 240, 480)
MAX_H = 480
MAX_GAP_MS = 60 * 60 * 1000
ANCHOR_MAX_MS = 5 * 60 * 1000
MAX_SPREAD = 0.0050
MONTHS = ("2025-09", "2025-10", "2025-11")

FIELDNAMES = [
    "row_id", "event_id", "pair", "is_control", "level_type", "level_family",
    "side", "event_key", "month", "depth_bps", "p0_m1", "r60_eff", "level",
    "tick_anchor_ts", "anchor_basis_bps", "anchor_spread_bps",
    "valid_tick", "valid_60", "valid_240", "valid_480",
    "tick_count_240", "tick_count_480", "max_gap_240",
    "tick_tt_r60_05", "tick_tt_r60_10", "tick_tt_r60_15",
    "tick_tt_fixed5", "tick_tt_fixed10",
    "tick_cons_tt_r60_10",
    "tick_max_fav_60", "tick_max_adv_60", "tick_max_retr_60",
    "tick_fret_60", "tick_range_r60_60", "tick_ti_60",
    "tick_max_fav_240", "tick_max_adv_240", "tick_max_retr_240",
    "tick_fret_240", "tick_range_r60_240", "tick_ti_240",
    "tick_max_fav_480", "tick_max_adv_480", "tick_max_retr_480",
    "tick_fret_480", "tick_range_r60_480", "tick_ti_480",
    "m1_avail_m1", "m1_r60_bps", "m1_tt_rev_r60_05", "m1_tt_rev_r60_10",
    "m1_tt_rev_r60_15", "m1_tt_rev_fixed5", "m1_tt_rev_fixed10",
    "m1_max_fav_240", "m1_max_adv_240", "m1_max_retr_240", "m1_fret_240",
    "m1_max_fav_480", "m1_max_adv_480", "m1_max_retr_480", "m1_fret_480",
]


def month_of_key(key: int) -> str:
    d = date.fromordinal(key // 1440)
    return f"{d.year:04d}-{d.month:02d}"


def load_tick_month(sym: str, ym: str, ts: array, bids: array, asks: array):
    p = HD.zip_path(sym, ym)
    if not p.exists():
        return 0
    dord_cache = {}
    n = 0
    with zipfile.ZipFile(p) as zf:
        member = next(n for n in zf.namelist() if n.lower().endswith(".csv"))
        with zf.open(member) as raw:
            text = io.TextIOWrapper(raw, encoding="ascii", errors="ignore", newline="")
            for line in text:
                line = line.strip()
                if not line:
                    continue
                parts = line.split(",")
                if len(parts) < 3:
                    continue
                try:
                    dt = parts[0]
                    ds = dt[:8]
                    dord = dord_cache.get(ds)
                    if dord is None:
                        dord = date(int(ds[0:4]), int(ds[4:6]), int(ds[6:8])).toordinal()
                        dord_cache[ds] = dord
                    ts_part = dt[9:]
                    hh = int(ts_part[0:2]); mm = int(ts_part[2:4])
                    ss = int(ts_part[4:6]); ms = int(ts_part[6:9])
                    bid = float(parts[1]); ask = float(parts[2])
                except (ValueError, IndexError):
                    continue
                if bid <= 0 or ask <= 0 or ask < bid or (ask - bid) > MAX_SPREAD:
                    continue
                t = dord * 86_400_000 + (hh * 3600 + mm * 60 + ss) * 1000 + ms
                ts.append(t); bids.append(bid); asks.append(ask)
                n += 1
    return n


def load_rl1_window(symbols, months):
    rows = []
    with gzip.open(CM.OUT_ROOT / "rl/rl1/events.csv.gz", "rt", newline="",
                   encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if row["pair"] not in symbols:
                continue
            key = int(row["event_key"])
            if month_of_key(key) not in months:
                continue
            rows.append({
                "pair": row["pair"], "is_control": int(row["is_control"]),
                "level_type": row["level_type"],
                "level_family": row.get("level_family", ""),
                "side": int(row["side"]), "event_key": key,
                "depth_bps": float(row["depth_bps"]) if row["depth_bps"] != "" else float("nan"),
                "month": month_of_key(key),
                "event_id": f"{row['pair']}|{row['event_key']}|{row['level_type']}|{row['side']}",
            })
    return rows


def load_pp2_m1(event_ids):
    out = {}
    p = CM.OUT_ROOT / "pp/pp2/pp2_M1.csv.gz"
    with gzip.open(p, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            eid = row["event_id"]
            if eid not in event_ids:
                continue
            def fl(k):
                v = row.get(k, "")
                try:
                    return float(v) if v not in ("", None) else float("nan")
                except ValueError:
                    return float("nan")
            out[eid] = {
                "m1_avail_m1": int(float(row["avail_m1"])) if row["avail_m1"] not in ("", None) else -1,
                "m1_r60_bps": fl("r60_bps"),
                "m1_tt_rev_r60_05": fl("tt_rev_r60_05"),
                "m1_tt_rev_r60_10": fl("tt_rev_r60_10"),
                "m1_tt_rev_r60_15": fl("tt_rev_r60_15"),
                "m1_tt_rev_fixed5": fl("tt_rev_fixed5"),
                "m1_tt_rev_fixed10": fl("tt_rev_fixed10"),
                "m1_max_fav_240": fl("max_fav_240"),
                "m1_max_adv_240": fl("max_adv_240"),
                "m1_max_retr_240": fl("max_retr_240"),
                "m1_fret_240": fl("fret_240"),
                "m1_max_fav_480": fl("max_fav_480"),
                "m1_max_adv_480": fl("max_adv_480"),
                "m1_max_retr_480": fl("max_retr_480"),
                "m1_fret_480": fl("fret_480"),
            }
    return out


def metric_row(row, m1bars_pair, ts, bids, asks, pp2):
    pair, key, d0 = row["pair"], row["event_key"], row["side"]
    keys, highs, lows, closes = m1bars_pair
    out = {
        "row_id": f"{pair}|{row['is_control']}|{key}|{row['level_type']}|{d0}",
        "event_id": row["event_id"], "pair": pair, "is_control": row["is_control"],
        "level_type": row["level_type"], "level_family": row["level_family"],
        "side": d0, "event_key": key, "month": row["month"],
        "depth_bps": row["depth_bps"],
    }
    for k in FIELDNAMES:
        out.setdefault(k, "")
    out["valid_tick"] = 0; out["valid_60"] = 0; out["valid_240"] = 0; out["valid_480"] = 0
    i = bisect_left(keys, key)
    if i >= len(keys) or keys[i] != key or i < 60:
        return out
    p0 = closes[i]
    if not (p0 > 0) or not math.isfinite(row["depth_bps"]) or abs(row["depth_bps"]) <= 0:
        return out
    hi60 = max(highs[i - 59:i + 1]); lo60 = min(lows[i - 59:i + 1])
    r60_raw = (hi60 - lo60) / p0 * 1e4
    if not math.isfinite(r60_raw) or r60_raw <= 0:
        return out
    r60_eff = max(r60_raw, 0.5)
    level = p0 - d0 * abs(row["depth_bps"]) / 1e4 * p0
    out["p0_m1"] = round(p0, 8)
    out["r60_eff"] = round(r60_eff, 6)
    out["level"] = round(level, 8)
    if row["is_control"] == 0:
        pm = pp2.get(row["event_id"])
        if pm:
            for k, v in pm.items():
                if isinstance(v, float) and not math.isfinite(v):
                    out[k] = ""
                else:
                    out[k] = v if isinstance(v, int) else round(v, 6)
    decision_ms = (key + 1) * 60_000
    # anchor = last valid tick at or before decision time
    pa = bisect_right(ts, decision_ms) - 1
    if pa < 0 or decision_ms - ts[pa] > ANCHOR_MAX_MS:
        return out
    anchor_ts = ts[pa]
    anchor_mid = (bids[pa] + asks[pa]) / 2.0
    out["tick_anchor_ts"] = anchor_ts
    out["anchor_basis_bps"] = round((anchor_mid - p0) / p0 * 1e4, 6)
    out["anchor_spread_bps"] = round((asks[pa] - bids[pa]) / anchor_mid * 1e4, 6)
    p0t = anchor_mid
    cons_anchor = bids[pa] if d0 > 0 else asks[pa]
    # thresholds relative to each source's anchor (bps)
    thresholds = (
        ("r60_05", 0.5 * r60_eff),
        ("r60_10", 1.0 * r60_eff),
        ("r60_15", 1.5 * r60_eff),
        ("fixed5", 5.0),
        ("fixed10", 10.0),
    )
    tt = {name: -1.0 for name, _ in thresholds}
    ext = p0t; max_retr = 0.0
    max_fav = 0.0; max_adv = 0.0
    hi_t = p0t; lo_t = p0t
    tt_cons = -1.0
    ext_c = cons_anchor
    ti = -1.0
    snap = {}
    j0 = bisect_right(ts, decision_ms)
    j1 = bisect_right(ts, decision_ms + MAX_H * 60_000)
    out["valid_tick"] = 1 if j0 < j1 else 0
    if j0 >= j1:
        return out
    prev_ts = anchor_ts
    max_gap_so_far = 0
    processed = 0
    first_el = None; last_el = None; last_dd = 0.0
    done = {h: False for h in HORIZONS}

    def finalize(h):
        snap[h] = {
            "nfav": max_fav, "nadv": max_adv, "nretr": max_retr,
            "fret": last_dd,
            "range": ((hi_t - lo_t) / p0t * 1e4 / r60_eff) if processed else 0.0,
            "count": processed, "first_el": first_el, "last_el": last_el,
            "max_gap": max_gap_so_far,
        }

    for idx in range(j0, j1):
        t = ts[idx]
        el = (t - decision_ms) / 60_000.0
        if el > MAX_H:
            break
        for h in HORIZONS:
            if not done[h] and el > h:
                finalize(h)
                done[h] = True
        gap = t - prev_ts
        prev_ts = t
        if gap > max_gap_so_far:
            max_gap_so_far = gap
        mid = (bids[idx] + asks[idx]) / 2.0
        if d0 * (mid - ext) > 0:
            ext = mid
        else:
            adv = -d0 * (mid - ext) / p0t * 1e4
            if adv > max_retr:
                max_retr = adv
            for name, thr in thresholds:
                if tt[name] < 0 and adv >= thr:
                    tt[name] = el
        dd = d0 * (mid - p0t) / p0t * 1e4
        last_dd = dd
        if dd > max_fav:
            max_fav = dd
        if -dd > max_adv:
            max_adv = -dd
        if mid > hi_t: hi_t = mid
        if mid < lo_t: lo_t = mid
        q = bids[idx] if d0 > 0 else asks[idx]
        if d0 * (q - ext_c) > 0:
            ext_c = q
        elif tt_cons < 0:
            advc = -d0 * (q - ext_c) / cons_anchor * 1e4
            if advc >= r60_eff:
                tt_cons = el
        if ti < 0 and d0 * (mid - level) <= 0:
            ti = el
        processed += 1
        if first_el is None:
            first_el = el
        last_el = el
    for h in HORIZONS:
        if not done[h]:
            finalize(h)
            done[h] = True
    out["tick_tt_r60_05"] = round(tt["r60_05"], 4) if tt["r60_05"] >= 0 else -1
    out["tick_tt_r60_10"] = round(tt["r60_10"], 4) if tt["r60_10"] >= 0 else -1
    out["tick_tt_r60_15"] = round(tt["r60_15"], 4) if tt["r60_15"] >= 0 else -1
    out["tick_tt_fixed5"] = round(tt["fixed5"], 4) if tt["fixed5"] >= 0 else -1
    out["tick_tt_fixed10"] = round(tt["fixed10"], 4) if tt["fixed10"] >= 0 else -1
    out["tick_cons_tt_r60_10"] = round(tt_cons, 4) if tt_cons >= 0 else -1
    for h in HORIZONS:
        s = snap[h]
        valid = (s["count"] > 0 and s["first_el"] is not None and
                 s["first_el"] <= 5.0 and s["last_el"] >= h - 5.0 and
                 s["max_gap"] <= MAX_GAP_MS)
        out[f"valid_{h}"] = 1 if valid else 0
        if h == 240:
            out["tick_count_240"] = s["count"]
            out["max_gap_240"] = round(s["max_gap"] / 60_000.0, 3)
        if h == 480:
            out["tick_count_480"] = s["count"]
        out[f"tick_max_fav_{h}"] = round(s["nfav"], 6) if s["count"] else ""
        out[f"tick_max_adv_{h}"] = round(s["nadv"], 6) if s["count"] else ""
        out[f"tick_max_retr_{h}"] = round(s["nretr"], 6) if s["count"] else ""
        out[f"tick_fret_{h}"] = round(s["fret"], 6) if s["count"] else ""
        out[f"tick_range_r60_{h}"] = round(s["range"], 6) if s["count"] else ""
        out[f"tick_ti_{h}"] = round(ti, 4) if (ti >= 0 and ti <= h) else -1
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="EURUSD,GBPUSD")
    ap.add_argument("--months", default="2025-09,2025-10,2025-11")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "pp/pp2d")
    ap.add_argument("--max-rows", type=int, default=0)
    args = ap.parse_args()
    syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    months = tuple(m.strip() for m in args.months.split(",") if m.strip())
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "pp2d_rows.csv.gz"
    t0 = time.time()
    rl1 = load_rl1_window(set(syms), set(months))
    if args.max_rows:
        rl1 = rl1[:args.max_rows]
    print(f"RL-1 rows in window={len(rl1)} (events={sum(1 for r in rl1 if r['is_control']==0)}, "
          f"controls={sum(1 for r in rl1 if r['is_control']==1)})", flush=True)
    event_ids = {r["event_id"] for r in rl1 if r["is_control"] == 0}
    pp2 = load_pp2_m1(event_ids)
    print(f"loaded frozen PP-2 M1 rows={len(pp2)} in {time.time()-t0:.1f}s", flush=True)

    # load M1 bars per pair for p0/r60/level
    bars = {}
    for sym in syms:
        keys, highs, lows, closes, _ve = P2.load_pair_bars(sym)
        bars[sym] = (keys, highs, lows, closes)
        print(f"loaded M1 bars {sym} n={len(keys)} elapsed={time.time()-t0:.1f}s", flush=True)

    out_rows = []
    for sym in syms:
        ts = array("q"); bids = array("d"); asks = array("d")
        for ym in months:
            n = load_tick_month(sym, ym, ts, bids, asks)
            print(f"[ticks {sym} {ym}] valid={n} total_pair={len(ts)} elapsed={time.time()-t0:.1f}s",
                  flush=True)
        sub = [r for r in rl1 if r["pair"] == sym]
        for row in sub:
            out_rows.append(metric_row(row, bars[sym], ts, bids, asks, pp2))
        del ts, bids, asks
        print(f"[metrics {sym}] rows={len(sub)} elapsed={time.time()-t0:.1f}s", flush=True)

    with gzip.open(out_path, "wt", newline="", encoding="utf-8", compresslevel=6) as f:
        w = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore", restval="")
        w.writeheader()
        for r in out_rows:
            w.writerow(r)
    ev = [r for r in out_rows if r["is_control"] == 0]
    co = [r for r in out_rows if r["is_control"] == 1]
    def cnt(rows, k):
        return sum(1 for r in rows if r.get(k) == 1)
    print(f"Wrote {out_path} rows={len(out_rows)} events={len(ev)} controls={len(co)} "
          f"valid240 ev/co={cnt(ev,'valid_240')}/{cnt(co,'valid_240')} "
          f"valid480 ev={cnt(ev,'valid_480')} elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
