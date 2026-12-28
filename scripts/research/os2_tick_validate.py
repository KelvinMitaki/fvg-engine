#!/usr/bin/env python3
"""OS-2 tick validation — compare M1-OHLC limit-fill model vs quote ticks.

FX validation uses HistData EURUSD/GBPUSD quote ticks Sep-Nov 2025; events are
the OS-2 eligible EURUSD/GBPUSD val-period events (OS-1 fixed-model signals).
NQ validation uses the single-day NQ tick sample 2026-10-05 (price/ask; no bid;
price used as sell-side proxy) on OS-2 eligible events that day.

For limit anchors R05/R10/R15 and MODEL (fixed prediction in val), reference
execution config (SL1.0*R60, TP level, hold240) is compared:
  - M1-OHLC simulation exactly as os2_simulate (limit touch on high/low,
    conservative rules);
  - tick-path simulation: sell limit fills when bid >= limit (NQ price >= limit),
    buy limit fills when ask <= limit; fill price always limit; exits use
    conservative quote side, same stop/TP/hold from fill tick; coverage requires
    ticks around decision through +300m and anchor basis <=10 bps.

Outputs: data/research/overshoot/os2_tick_validation.csv/.md
"""
from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import math
import sys
import time
from array import array
from collections import defaultdict
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import futures_events as FE
import pp2d_build_metrics as P2
from os2_simulate import (
    CONFIGS, REF_IDX, CLIP_LO, CLIP_HI, WAIT, HMAX,
    load_fx_bars, prep_arrays, eval_fill,
)

NY = ZoneInfo("America/New_York")


def cluster_t(diffs, clusters):
    n = len(diffs)
    if n == 0:
        return 0.0, float("nan"), float("nan")
    dm = sum(diffs) / n
    by = defaultdict(list)
    for d, c in zip(diffs, clusters):
        by[c].append(d)
    cv = [sum(v) / len(v) for v in by.values()]
    nc = len(cv)
    if nc < 2:
        return dm, float("nan"), float("nan")
    cm = sum(cv) / nc
    sd = math.sqrt(sum((x - cm) ** 2 for x in cv) / (nc - 1))
    t = cm / (sd / math.sqrt(nc)) if sd > 0 else 0.0
    p = math.erfc(abs(t) / math.sqrt(2.0))
    return dm, t, p


def load_fx_ticks(sym, months):
    ts = array("q"); bids = array("d"); asks = array("d")
    for ym in months:
        P2.load_tick_month(sym, ym, ts, bids, asks)
    return ts, bids, asks


def load_nq_ticks(path):
    ts = array("q"); prices = array("d"); asks = array("d")
    with open(path, "r", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            us = int(row["ts_utc_us"])
            dt = datetime.fromtimestamp(us / 1e6, tz=timezone.utc).astimezone(NY)
            key_ms = (date(dt.year, dt.month, dt.day).toordinal() * 86400000 +
                      (dt.hour * 3600 + dt.minute * 60 + dt.second) * 1000 +
                      dt.microsecond // 1000)
            ts.append(key_ms)
            prices.append(float(row["price"]))
            asks.append(float(row["ask"]))
    return ts, prices, asks


def tick_sim(ts, q_sell, q_buy, decision_ms, limit, d0, sl_dist, level_price,
             market, horizon_ms=240 * 60_000, wait_ms=60 * 60_000):
    """Return (filled, gross_price_pnl in dirn=-d0, fill_delay_min)."""
    dirn = -d0
    j0 = bisect.bisect_right(ts, decision_ms)
    j_end = bisect.bisect_right(ts, decision_ms + wait_ms)
    n_ticks = len(ts)
    f_idx = None
    for idx in range(j0, min(j_end, n_ticks)):
        t = ts[idx]
        if market == "FX":
            m = (t // 60000) % 1440
            if 1020 <= m <= 1139:
                break
        else:
            if idx > j0 and t - ts[idx - 1] >= 60 * 60_000:
                break
        if d0 == 1:
            if q_sell[idx] >= limit:
                f_idx = idx; break
        else:
            if q_buy[idx] <= limit:
                f_idx = idx; break
    if f_idx is None:
        return 0, float("nan"), float("nan")
    entry = limit
    fill_t = ts[f_idx]
    delay = (fill_t - decision_ms) / 60000.0
    stop_px = entry + d0 * sl_dist
    tp_px = level_price
    # same-tick conservative stop
    if d0 == 1 and q_buy[f_idx] >= stop_px:
        return 1, dirn * (q_buy[f_idx] - entry), delay
    if d0 == -1 and q_sell[f_idx] <= stop_px:
        return 1, dirn * (q_sell[f_idx] - entry), delay
    end_ms = fill_t + horizon_ms
    j_end2 = bisect.bisect_right(ts, end_ms)
    exit_px = None
    prev_t = fill_t
    for idx in range(f_idx + 1, min(j_end2, n_ticks)):
        t = ts[idx]
        if market == "FX":
            m = (t // 60000) % 1440
            if 1020 <= m <= 1139:
                exit_px = q_buy[idx] if d0 == 1 else q_sell[idx]
                break
        else:
            if t - prev_t >= 60 * 60_000:
                li = idx - 1
                if li >= f_idx:
                    exit_px = (q_sell[li] + q_buy[li]) / 2.0
                break
        prev_t = t
        if d0 == 1:
            if q_buy[idx] >= stop_px:
                exit_px = q_buy[idx]; break
            if q_buy[idx] <= tp_px:
                exit_px = tp_px; break
        else:
            if q_sell[idx] <= stop_px:
                exit_px = q_sell[idx]; break
            if q_sell[idx] >= tp_px:
                exit_px = tp_px; break
    if exit_px is None:
        li = bisect.bisect_right(ts, end_ms) - 1
        if li < f_idx:
            return 0, float("nan"), delay
        exit_px = (q_sell[li] + q_buy[li]) / 2.0
    return 1, dirn * (exit_px - entry), delay


def m1_sim_anchor(i, e, n, p0, d0, r60_price, level_price, dist, keys, opens,
                  highs, lows, closes, barrier, next_barrier):
    limit = p0 + d0 * dist
    f60 = None
    for j in range(e, min(e + WAIT, n)):
        if barrier[j]:
            break
        if d0 == 1:
            if highs[j] >= limit:
                f60 = j; break
        else:
            if lows[j] <= limit:
                f60 = j; break
    if f60 is None:
        return 0, float("nan")
    barrier_j = next_barrier[f60 + 1] if f60 + 1 < n else n
    g = eval_fill(f60, limit, d0, -d0, r60_price, level_price, barrier_j,
                  opens, highs, lows, closes, n, "FX", False)
    return 1, g[REF_IDX]


def validate_fx(rows, months, t0):
    out_rows = []
    by_pair = defaultdict(list)
    for row in rows:
        by_pair[row["pair"]].append(row)
    for sym in sorted(by_pair):
        tp = time.time()
        keys, opens, highs, lows, closes = load_fx_bars(sym)
        n = len(keys)
        gap_pref, barrier, next_barrier = prep_arrays(keys, "FX")
        ts, bids, asks = load_fx_ticks(sym, months)
        print(f"[FX tick {sym}] bars={n} ticks={len(ts)} "
              f"elapsed={time.time()-tp:.1f}s", flush=True)
        events = sorted(by_pair[sym], key=lambda r: int(float(r["event_key"])))
        anchors = ["R05", "R10", "R15", "MODEL"]
        stats = defaultdict(list)
        n_cov = 0
        for row in events:
            evkey = int(float(row["event_key"]))
            i = bisect.bisect_left(keys, evkey)
            if i >= n or keys[i] != evkey:
                continue
            e = i + 1
            if e >= n or keys[e] != evkey + 1:
                continue
            m_e = keys[e] % 1440
            if 1020 <= m_e <= 1139:
                continue
            if i + WAIT + HMAX - 1 >= n:
                continue
            if gap_pref[i + WAIT + HMAX - 1] - gap_pref[i] != 0:
                continue
            p0 = closes[i]
            d0 = int(float(row["side"]))
            r60_price = float(row["r60_bps"]) / 1e4 * p0
            depth_price = float(row["depth_r60"]) * r60_price
            level_price = p0 - d0 * depth_price
            pred = (float(row["pred_mfe_fixed"])
                    if row.get("pred_mfe_fixed", "") != "" else float("nan"))
            dists = {"R05": 0.5 * r60_price, "R10": 1.0 * r60_price,
                     "R15": 1.5 * r60_price}
            if math.isfinite(pred):
                dists["MODEL"] = min(CLIP_HI, max(CLIP_LO, pred)) * r60_price
            else:
                dists["MODEL"] = float("nan")
            decision_ms = (evkey + 1) * 60000
            pa = bisect.bisect_right(ts, decision_ms) - 1
            if pa < 0 or decision_ms - ts[pa] > 5 * 60_000:
                continue
            j0 = bisect.bisect_right(ts, decision_ms)
            if j0 >= len(ts) or ts[j0] - decision_ms > 5 * 60_000:
                continue
            end_ms = decision_ms + 300 * 60_000
            jlast = bisect.bisect_right(ts, end_ms) - 1
            if jlast < j0 or end_ms - ts[jlast] > 15 * 60_000:
                continue
            anchor_mid = (bids[pa] + asks[pa]) / 2.0
            basis_bps = (anchor_mid - p0) / p0 * 1e4
            if abs(basis_bps) > 10.0:
                continue
            n_cov += 1
            day = evkey // 1440
            cluster = (sym, day)
            sl_dist = 1.0 * r60_price
            cost_price = 1.2 * 0.0001  # stress pips (EUR/GBP USD quote)
            for a in anchors:
                dist = dists[a]
                if not (dist > 0 and math.isfinite(dist)):
                    continue
                limit = p0 + d0 * dist
                m1_f, m1_g = m1_sim_anchor(
                    i, e, n, p0, d0, r60_price, level_price, dist,
                    keys, opens, highs, lows, closes, barrier, next_barrier)
                tk_f, tk_g, tk_delay = tick_sim(
                    ts, bids, asks, decision_ms, limit, d0, sl_dist,
                    level_price, "FX")
                # net bps per signal (unfilled zero)
                m1_net = ((m1_g - cost_price) / limit * 1e4
                          if m1_f and math.isfinite(m1_g) else 0.0)
                tk_net = ((tk_g - cost_price) / limit * 1e4
                          if tk_f and math.isfinite(tk_g) else 0.0)
                key = (a, "all")
                stats[key].append((m1_f, tk_f, m1_net, tk_net, cluster,
                                   m1_g if m1_f else float("nan"),
                                   tk_g if tk_f else float("nan"), limit,
                                   tk_delay))
                side_key = "short_rev" if d0 == 1 else "long_rev"
                stats[(a, side_key)].append(
                    (m1_f, tk_f, m1_net, tk_net, cluster,
                     m1_g if m1_f else float("nan"),
                     tk_g if tk_f else float("nan"), limit, tk_delay))
        print(f"[FX tick {sym}] covered_events={n_cov} "
              f"elapsed={time.time()-tp:.1f}s", flush=True)
        for (a, sg), recs in sorted(stats.items()):
            n_ev = len(recs)
            if n_ev == 0:
                continue
            m1f = sum(r[0] for r in recs)
            tkf = sum(r[1] for r in recs)
            both = sum(1 for r in recs if r[0] and r[1])
            m1only = sum(1 for r in recs if r[0] and not r[1])
            tkonly = sum(1 for r in recs if not r[0] and r[1])
            neither = n_ev - both - m1only - tkonly
            m1_sig = [r[2] for r in recs]
            tk_sig = [r[3] for r in recs]
            diffs = [tk_sig[k] - m1_sig[k] for k in range(n_ev)]
            cl = [r[4] for r in recs]
            dm, dt, dp = cluster_t(diffs, cl)
            both_recs = [r for r in recs if r[0] and r[1]]
            if both_recs:
                m1_cond = [(r[5] / r[7] * 1e4) for r in both_recs]
                tk_cond = [(r[6] / r[7] * 1e4) for r in both_recs]
                dcond = [tk_cond[k] - m1_cond[k] for k in range(len(both_recs))]
                clc = [r[4] for r in both_recs]
                dcm, dct, dcp = cluster_t(dcond, clc)
                m1_cond_mean = sum(m1_cond) / len(m1_cond)
                tk_cond_mean = sum(tk_cond) / len(tk_cond)
            else:
                m1_cond_mean = tk_cond_mean = dcm = dct = dcp = float("nan")
            delays = [r[8] for r in recs if r[1] and math.isfinite(r[8])]
            out_rows.append({
                "market": "FX", "symbol": sym, "anchor": a, "side_group": sg,
                "n_events": n_ev,
                "m1_fill_rate": m1f / n_ev, "tick_fill_rate": tkf / n_ev,
                "both_fill": both, "m1_only": m1only, "tick_only": tkonly,
                "neither": neither,
                "m1_net_bps_signal": sum(m1_sig) / n_ev,
                "tick_net_bps_signal": sum(tk_sig) / n_ev,
                "diff_tick_minus_m1_bps_signal": dm,
                "diff_t": dt, "diff_p": dp,
                "n_both_cond": len(both_recs),
                "m1_cond_gross_bps": m1_cond_mean,
                "tick_cond_gross_bps": tk_cond_mean,
                "diff_cond_gross_bps": dcm,
                "diff_cond_t": dct, "diff_cond_p": dcp,
                "tick_delay_med_min": (sorted(delays)[len(delays) // 2]
                                       if delays else float("nan")),
            })
        del keys, opens, highs, lows, closes, ts, bids, asks
        del gap_pref, barrier, next_barrier
    return out_rows


def validate_nq(rows, tick_path, t0):
    out_rows = []
    tp = time.time()
    keys, opens, highs, lows, closes, _vols = FE.load_bars(
        CM.OUT_ROOT / "futures_hf/csv/NQ_1m.csv.gz")
    n = len(keys)
    gap_pref, barrier, next_barrier = prep_arrays(keys, "NQ")
    ts, q_sell, q_buy = load_nq_ticks(tick_path)
    print(f"[NQ tick] bars={n} ticks={len(ts)} elapsed={time.time()-tp:.1f}s",
          flush=True)
    anchors = ["R05", "R10", "R15", "MODEL"]
    stats = defaultdict(list)
    n_cov = 0
    for row in rows:
        evkey = int(float(row["event_key"]))
        d = date.fromordinal(evkey // 1440)
        if not (d.year == 2026 and d.month == 10 and d.day == 5):
            continue
        i = bisect.bisect_left(keys, evkey)
        if i >= n or keys[i] != evkey:
            continue
        e = i + 1
        if e >= n or keys[e] != evkey + 1:
            continue
        m_e = keys[e] % 1440
        if 1020 <= m_e <= 1079:
            continue
        if i + WAIT + HMAX - 1 >= n:
            continue
        if gap_pref[i + WAIT + HMAX - 1] - gap_pref[i] != 0:
            continue
        p0 = closes[i]
        d0 = int(float(row["side"]))
        r60_price = float(row["r60_bps"]) / 1e4 * p0
        depth_price = float(row["depth_r60"]) * r60_price
        level_price = p0 - d0 * depth_price
        pred = (float(row["pred_mfe_fixed"])
                if row.get("pred_mfe_fixed", "") != "" else float("nan"))
        dists = {"R05": 0.5 * r60_price, "R10": 1.0 * r60_price,
                 "R15": 1.5 * r60_price}
        if math.isfinite(pred):
            dists["MODEL"] = min(CLIP_HI, max(CLIP_LO, pred)) * r60_price
        else:
            dists["MODEL"] = float("nan")
        decision_ms = (evkey + 1) * 60000
        pa = bisect.bisect_right(ts, decision_ms) - 1
        if pa < 0 or decision_ms - ts[pa] > 5 * 60_000:
            continue
        j0 = bisect.bisect_right(ts, decision_ms)
        if j0 >= len(ts) or ts[j0] - decision_ms > 5 * 60_000:
            continue
        end_ms = decision_ms + 300 * 60_000
        jlast = bisect.bisect_right(ts, end_ms) - 1
        if jlast < j0 or end_ms - ts[jlast] > 15 * 60_000:
            continue
        anchor_mid = (q_sell[pa] + q_buy[pa]) / 2.0
        basis_bps = (anchor_mid - p0) / p0 * 1e4
        if abs(basis_bps) > 10.0:
            continue
        n_cov += 1
        day = evkey // 1440
        cluster = ("NQ", day)
        sl_dist = 1.0 * r60_price
        cost_price = 4.0 * 0.25  # NQ stress 4 ticks * .25
        for a in anchors:
            dist = dists[a]
            if not (dist > 0 and math.isfinite(dist)):
                continue
            limit = p0 + d0 * dist
            # M1 limit fill using NQ barrier/next_barrier and eval_fill market NQ
            f60 = None
            for j in range(e, min(e + WAIT, n)):
                if barrier[j]:
                    break
                if d0 == 1:
                    if highs[j] >= limit:
                        f60 = j; break
                else:
                    if lows[j] <= limit:
                        f60 = j; break
            if f60 is not None:
                barrier_j = next_barrier[f60 + 1] if f60 + 1 < n else n
                g = eval_fill(f60, limit, d0, -d0, r60_price, level_price,
                              barrier_j, opens, highs, lows, closes, n, "NQ",
                              False)
                m1_f = 1; m1_g = g[REF_IDX]
            else:
                m1_f = 0; m1_g = float("nan")
            tk_f, tk_g, tk_delay = tick_sim(
                ts, q_sell, q_buy, decision_ms, limit, d0, sl_dist,
                level_price, "NQ")
            m1_net = ((m1_g - cost_price) / limit * 1e4
                      if m1_f and math.isfinite(m1_g) else 0.0)
            tk_net = ((tk_g - cost_price) / limit * 1e4
                      if tk_f and math.isfinite(tk_g) else 0.0)
            side_key = "short_rev" if d0 == 1 else "long_rev"
            for sk in ("all", side_key):
                stats[(a, sk)].append(
                    (m1_f, tk_f, m1_net, tk_net, cluster,
                     m1_g if m1_f else float("nan"),
                     tk_g if tk_f else float("nan"), limit, tk_delay))
    print(f"[NQ tick] covered_events={n_cov} elapsed={time.time()-tp:.1f}s",
          flush=True)
    for (a, sg), recs in sorted(stats.items()):
        n_ev = len(recs)
        if n_ev == 0:
            continue
        m1f = sum(r[0] for r in recs); tkf = sum(r[1] for r in recs)
        both = sum(1 for r in recs if r[0] and r[1])
        m1only = sum(1 for r in recs if r[0] and not r[1])
        tkonly = sum(1 for r in recs if not r[0] and r[1])
        neither = n_ev - both - m1only - tkonly
        m1_sig = [r[2] for r in recs]; tk_sig = [r[3] for r in recs]
        diffs = [tk_sig[k] - m1_sig[k] for k in range(n_ev)]
        cl = [r[4] for r in recs]
        dm, dt, dp = cluster_t(diffs, cl)
        both_recs = [r for r in recs if r[0] and r[1]]
        if both_recs:
            m1c = [r[5] / r[7] * 1e4 for r in both_recs]
            tkc = [r[6] / r[7] * 1e4 for r in both_recs]
            dcond = [tkc[k] - m1c[k] for k in range(len(both_recs))]
            dcm, dct, dcp = cluster_t(dcond, [r[4] for r in both_recs])
            m1cm = sum(m1c) / len(m1c); tkcm = sum(tkc) / len(tkc)
        else:
            m1cm = tkcm = dcm = dct = dcp = float("nan")
        delays = [r[8] for r in recs if r[1] and math.isfinite(r[8])]
        out_rows.append({
            "market": "NQ", "symbol": "NQ", "anchor": a, "side_group": sg,
            "n_events": n_ev,
            "m1_fill_rate": m1f / n_ev, "tick_fill_rate": tkf / n_ev,
            "both_fill": both, "m1_only": m1only, "tick_only": tkonly,
            "neither": neither,
            "m1_net_bps_signal": sum(m1_sig) / n_ev,
            "tick_net_bps_signal": sum(tk_sig) / n_ev,
            "diff_tick_minus_m1_bps_signal": dm,
            "diff_t": dt, "diff_p": dp,
            "n_both_cond": len(both_recs),
            "m1_cond_gross_bps": m1cm, "tick_cond_gross_bps": tkcm,
            "diff_cond_gross_bps": dcm, "diff_cond_t": dct,
            "diff_cond_p": dcp,
            "tick_delay_med_min": (sorted(delays)[len(delays) // 2]
                                   if delays else float("nan")),
        })
    return out_rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=CM.OUT_ROOT / "overshoot")
    args = ap.parse_args()
    d = args.data_dir; t0 = time.time()
    # FX rows Sep-Nov 2025 EURUSD/GBPUSD
    fx_rows = []
    with gzip.open(d / "os2_signals_FX.csv.gz", "rt", newline="",
                   encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if row["pair"] not in ("EURUSD", "GBPUSD"):
                continue
            key = int(float(row["event_key"]))
            dd = date.fromordinal(key // 1440)
            if not (dd.year == 2025 and dd.month in (9, 10, 11)):
                continue
            fx_rows.append(row)
    print(f"FX tick-validation candidate rows={len(fx_rows)}", flush=True)
    rows = validate_fx(fx_rows, ["2025-09", "2025-10", "2025-11"], t0)
    nq_rows = []
    with gzip.open(d / "os2_signals_NQ.csv.gz", "rt", newline="",
                   encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            nq_rows.append(row)
    rows += validate_nq(nq_rows, d / "NQ_tick_20261005.csv", t0)
    fields = ["market", "symbol", "anchor", "side_group", "n_events",
              "m1_fill_rate", "tick_fill_rate", "both_fill", "m1_only",
              "tick_only", "neither", "m1_net_bps_signal",
              "tick_net_bps_signal", "diff_tick_minus_m1_bps_signal",
              "diff_t", "diff_p", "n_both_cond", "m1_cond_gross_bps",
              "tick_cond_gross_bps", "diff_cond_gross_bps", "diff_cond_t",
              "diff_cond_p", "tick_delay_med_min"]
    with open(d / "os2_tick_validation.csv", "w", newline="",
              encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in rows:
            w.writerow({k: (round(r.get(k), 6) if isinstance(r.get(k), float)
                            and math.isfinite(r.get(k)) else
                            ("" if isinstance(r.get(k), float) else r.get(k, "")))
                        for k in fields})
    rep = [
        "# OS-2 tick validation — M1-OHLC limit fills vs quote ticks",
        "",
        "FX: HistData EURUSD/GBPUSD quotes Sep-Nov 2025; NQ: single-day 2026-10-05 sample (price/ask; price used as sell-side proxy). Reference config SL1.0R60, TP level, hold240; costs FX1.2 pips / NQ4 ticks. Coverage: tick within 5m of decision and +300m, |anchor basis|<=10 bps.",
        "",
        "| market | symbol | anchor | side | n | M1 fill | tick fill | both | M1 only | tick only | M1 net bps/sig | tick net bps/sig | diff bps/sig | t | p | M1 cond gross | tick cond gross | diff cond |",
        "|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in rows:
        rep.append(
            f"| {r['market']} | {r['symbol']} | {r['anchor']} | {r['side_group']} "
            f"| {r['n_events']} | {r['m1_fill_rate']:.3f} | {r['tick_fill_rate']:.3f} "
            f"| {r['both_fill']} | {r['m1_only']} | {r['tick_only']} "
            f"| {r['m1_net_bps_signal']:.3f} | {r['tick_net_bps_signal']:.3f} "
            f"| {r['diff_tick_minus_m1_bps_signal']:.3f} "
            f"| {fmt(r['diff_t'],2)} | {fmt(r['diff_p'])} "
            f"| {fmt(r['m1_cond_gross_bps'],3)} | {fmt(r['tick_cond_gross_bps'],3)} "
            f"| {fmt(r['diff_cond_gross_bps'],3)} |")
    rep.extend([
        "",
        "Interpretation: positive tick-minus-M1 fill rate / PnL means M1-OHLC simulation is optimistic relative to quote ticks (adverse selection/spread not captured); report both fill-rate agreement and conditional PnL. NQ sample has very few events (single day) and no bid quote; treat NQ tick check as a sanity check only.",
        "",
    ])
    (d / "os2_tick_validation.md").write_text("\n".join(rep) + "\n",
                                               encoding="utf-8")
    print(f"Wrote os2_tick_validation elapsed={time.time()-t0:.1f}s",
          flush=True)
    return 0


def fmt(v, nd=4):
    if isinstance(v, float):
        if not math.isfinite(v):
            return ""
        return f"{v:.{nd}f}"
    return str(v)


if __name__ == "__main__":
    raise SystemExit(main())
