#!/usr/bin/env python3
"""FVG-R1 Level 3 — combine frozen L2 Hold/Fail score with archived FVG logs.

Activated by L2 support gate (fvgr_l2_gate.json). Frozen L2 M1 model score is
mapped to:
  - dwfvg-v0 primary config D1 trades: reconstruct broker-D1 FVG zone from
    research_bars_{sym}_D1.csv matching setup_form_ts, verify width vs logged
    fvg_size_pips, find first M1 tap, compute same causal tap features, score.
  - FVG EA v0.3.8 wide trades: approximate mapping to active L1 H4/H1 scored
    zones (most recent first tap before decision, not invalidated at decision;
    H4 before H1 tie); coverage reported.

Baseline FVG rules unchanged; 2025 H1 excluded; costs 0.8/1.2/2.0 pips.
Outputs data/research/fvg_respect/fvgr_l3_*. Deferred protocol in
research/fvg_respect/2026-12-28-FVG-R1-protocol.md.
"""
from __future__ import annotations

import bisect
import csv
import gzip
import json
import math
import statistics
import sys
import time
from array import array
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
from fvgr_l1 import (
    BlockSearch, compute_r60, build_gap_pref, session_of_key, ny_key,
    TF_MIN,
)
from fvgr_l2_model import load_panel as l2_load_panel, attach_har as l2_attach_har
from os1_analyze import quantile_cut

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/research/fvg_respect"
COSTS = [0.8, 1.2, 2.0]
HAR_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d", "wave_short", "wave_long"]


def parse_ds_sec(s):
    """'YYYY.MM.DD HH:MM:SS' -> seconds since year-1 ordinal."""
    do = date(int(s[0:4]), int(s[5:7]), int(s[8:10])).toordinal()
    return do * 86400 + int(s[11:13]) * 3600 + int(s[14:16]) * 60 + int(s[17:19])


def load_m1_arrays(sym):
    p = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
    keys = array("q"); highs = array("d"); lows = array("d"); closes = array("d")
    cache = {}
    with p.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            t = row["time_ny"]
            ds = t[:10]
            do = cache.get(ds)
            if do is None:
                do = date(int(ds[0:4]), int(ds[5:7]), int(ds[8:10])).toordinal()
                cache[ds] = do
            k = do * 1440 + int(t[11:13]) * 60 + int(t[14:16])
            keys.append(k)
            highs.append(float(row["high"])); lows.append(float(row["low"]))
            closes.append(float(row["close"]))
    return keys, highs, lows, closes


def load_broker_d1(sym):
    p = CM.BARS_DIR / f"research_bars_{sym}_D1.csv"
    bars = []
    with p.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            srvs = parse_ds_sec(row["time_server"])
            nys = parse_ds_sec(row["time_ny"])
            bars.append((srvs, nys, float(row["open"]), float(row["high"]),
                         float(row["low"]), float(row["close"])))
    return bars


def load_l2_model():
    return json.loads((OUT / "fvgr_l2_model.json").read_text(encoding="utf-8"))


def predict_model(model, feat_dict):
    pred = model["coef"][-1]
    for j, f in enumerate(model["features"]):
        v = feat_dict.get(f, 0.0)
        if not math.isfinite(v):
            return None
        pred += model["coef"][j] * (v - model["means"][j]) / model["sds"][j]
    return min(1.0, max(0.0, pred))


def make_feature_dict(pair, timeframe, direction, session, width_bps,
                      gap_adr, disp_adr, age_min, r60_bps, har_feats):
    return {
        "log_width_bps": math.log(width_bps) if width_bps > 0 else float("nan"),
        "log_gap_adr": math.log(gap_adr) if gap_adr > 0 else float("nan"),
        "log_disp_adr": math.log(max(disp_adr, 1e-9)) if math.isfinite(disp_adr) else float("nan"),
        "log_age_min": math.log1p(max(0.0, age_min)),
        "fresh": 1.0 if age_min <= TF_MIN.get(timeframe, 1440) else 0.0,
        "dir_bull": 1.0 if direction > 0 else 0.0,
        "log_r60_bps": math.log(r60_bps) if r60_bps > 0 else float("nan"),
        "tf_D1": 1.0 if timeframe == "D1" else 0.0,
        "tf_H1": 1.0 if timeframe == "H1" else 0.0,
        "tf_H4": 1.0 if timeframe == "H4" else 0.0,
        f"pair_{pair}": 1.0,
        f"sess_{session}": 1.0,
        **har_feats,
    }


def dwfvg_split(entry_ny_ts):
    do = int(entry_ny_ts) // 86400
    if date(2022, 1, 1).toordinal() <= do <= date(2023, 12, 31).toordinal():
        return "dev"
    if date(2024, 1, 1).toordinal() <= do <= date(2025, 12, 31).toordinal():
        if do <= date(2025, 6, 30).toordinal():
            return None
        return "val"
    if date(2026, 1, 1).toordinal() <= do <= date(2026, 12, 24).toordinal():
        return "legacy"
    return None


def ea_split(decision_key):
    do = decision_key // 1440
    if date(2022, 1, 1).toordinal() <= do <= date(2023, 12, 31).toordinal():
        return "dev"
    if date(2024, 1, 1).toordinal() <= do <= date(2024, 12, 31).toordinal():
        return "val"
    if date(2025, 7, 1).toordinal() <= do <= date(2025, 12, 31).toordinal():
        return "legacy"
    return None


def pf(vals):
    if not vals:
        return float("nan")
    gp = sum(v for v in vals if v > 0)
    gl = sum(v for v in vals if v < 0)
    if gl < 0:
        return gp / (-gl)
    return float("inf") if gp > 0 else float("nan")


def main() -> int:
    t0 = time.time()
    model = load_l2_model()
    print(f"L2 model features={len(model['features'])} target={model['target']}",
          flush=True)
    # dev score thresholds from L2 prediction file
    dev_scores = []
    score_by_event = {}
    pred_path = OUT / "fvgr_l2_predictions.csv.gz"
    with gzip.open(pred_path, "rt", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            sc = float(r["score"])
            score_by_event[r["event_id"]] = sc
            if r["split"] == "dev":
                dev_scores.append(sc)
    dev_scores.sort()
    p25 = quantile_cut(dev_scores, 0.25)
    p50 = quantile_cut(dev_scores, 0.50)
    p75 = quantile_cut(dev_scores, 0.75)
    print(f"L2 dev score n={len(dev_scores)} p25/p50/p75="
          f"{p25:.4f}/{p50:.4f}/{p75:.4f}", flush=True)
    panel = l2_load_panel()

    # -------- dwfvg D1 trades --------
    dw_rows = list(csv.DictReader(
        (OUT.parent / "dwfvg_primary/trades.csv").open(
            newline="", encoding="utf-8")))
    dw_d1 = [r for r in dw_rows if r["setup_tf"] == "D1"]
    dw_w1 = len(dw_rows) - len(dw_d1)
    by_sym = defaultdict(list)
    for k, r in enumerate(dw_d1):
        by_sym[r["symbol"]].append(k)
    zone_cache = {}
    # collect unique zones per pair from broker D1 bars to compute tap/HAR
    unique_zones = {}
    unmatches = {"d1_total": len(dw_d1), "w1_unscored": dw_w1,
                 "zone_map_fail": 0, "width_mismatch": 0, "tap_fail": 0,
                 "feature_fail": 0}
    zone_rows_for_har = []
    # First pass per pair: load M1, D1 broker, find zone/tap basics
    for sym, idxs in sorted(by_sym.items()):
        keys, highs, lows, closes = load_m1_arrays(sym)
        bs = BlockSearch(lows, highs)
        r60 = compute_r60(highs, lows, closes)
        d1b = load_broker_d1(sym)
        srv_map = {b[0]: i for i, b in enumerate(d1b)}
        d1_ends = [b[1] // 60 + 1440 for b in d1b]
        d1_rng = [b[3] - b[4] for b in d1b]
        adr_pref = [0.0]
        for x in d1_rng:
            adr_pref.append(adr_pref[-1] + x)

        def adr20(tap_key):
            i = bisect.bisect_right(d1_ends, tap_key)
            if i < 20:
                return float("nan")
            return (adr_pref[i] - adr_pref[i - 20]) / 20.0
        zmap = {}
        for k in idxs:
            r = dw_d1[k]
            if not r["setup_form_ts"] or not r["fvg_size_pips"]:
                continue
            srv = int(r["setup_form_ts"])
            i = srv_map.get(srv)
            if i is None or i < 2:
                continue
            c1 = d1b[i - 2]; c3 = d1b[i]
            if c3[4] > c1[3]:
                d = 1; top = c3[4]; bottom = c1[3]
            elif c3[3] < c1[4]:
                d = -1; top = c1[4]; bottom = c3[3]
            else:
                continue
            if d != int(float(r["direction"])):
                continue
            pip = 0.01 if "JPY" in sym else 0.0001
            width_pips = (top - bottom) / pip
            if abs(width_pips - float(r["fvg_size_pips"])) > 0.10 * max(1.0, abs(float(r["fvg_size_pips"]))):
                unmatches["width_mismatch"] += 1
                continue
            confirm_key = c3[1] // 60 + 1440
            start = bisect.bisect_left(keys, confirm_key)
            if start >= len(keys):
                unmatches["tap_fail"] += 1
                continue
            if d == 1:
                t = bs.first_low_lt(start, top)
            else:
                t = bs.first_high_gt(start, bottom)
            if t < 0:
                unmatches["tap_fail"] += 1
                continue
            zkey = (sym, srv, d)
            if zkey not in zone_cache:
                ref = top if d == 1 else bottom
                width_bps = (top - bottom) / ref * 1e4
                tap_key = int(keys[t])
                adr = adr20(tap_key)
                age_min = tap_key - confirm_key
                if not (math.isfinite(adr) and adr > 0) or t < 59 or not math.isfinite(r60[t]):
                    unmatches["feature_fail"] += 1
                    zmap[k] = None
                    continue
                # drift/displacement uses broker D1 c3 close - c1 open
                disp_adr = abs(c3[5] - c1[2]) / adr
                gap_adr = (top - bottom) / adr
                ev = {
                    "pair": sym, "timeframe": "D1", "direction": d,
                    "tap_key": tap_key, "tap_idx": t, "width_bps": width_bps,
                    "gap_adr": gap_adr, "disp_adr": disp_adr,
                    "age_min": age_min, "session": session_of_key(tap_key),
                    "r60_bps": r60[t],
                }
                zone_cache[zkey] = ev
                zone_rows_for_har.append({
                    "event_id": "|".join(map(str, zkey)), "pair": sym,
                    "tap_key": tap_key,
                })
            zmap[k] = zkey
        # attach scores per unique zone in this pair after HAR later
        for k in idxs:
            r = dw_d1[k]
            # store mapping temporary
            r["_zone_key"] = zmap.get(k)
        del keys, highs, lows, closes, bs, r60
    # attach HAR for unique dwfvg zones
    har_map = l2_attach_har(zone_rows_for_har, panel) if zone_rows_for_har else {}
    zone_score = {}
    for zkey, ev in zone_cache.items():
        eid = "|".join(map(str, zkey))
        hf = har_map.get(eid)
        if not hf:
            unmatches["feature_fail"] += 1
            continue
        fd = make_feature_dict(ev["pair"], "D1", ev["direction"],
                               ev["session"], ev["width_bps"], ev["gap_adr"],
                               ev["disp_adr"], ev["age_min"], ev["r60_bps"], hf)
        sc = predict_model(model, fd)
        if sc is None:
            unmatches["feature_fail"] += 1
            continue
        zone_score[zkey] = sc
    dw_trades = []
    for r in dw_d1:
        split = dwfvg_split(r["entry_ny_ts"])
        if split is None:
            continue
        zkey = r.get("_zone_key")
        sc = zone_score.get(zkey) if zkey else None
        gross = float(r["gross_r"]); net = float(r["net_r"])
        cost_r = gross - net
        dw_trades.append({
            "log": "dwfvg", "symbol": r["symbol"], "direction": int(float(r["direction"])),
            "split": split, "decision_day": int(r["entry_ny_ts"]) // 86400,
            "score": sc, "gross_r": gross, "cost_r_logged": cost_r,
            "risk_pips": None, "net_by_cost": {c: gross - cost_r * (c / 1.2) for c in COSTS},
        })
    print(f"[dwfvg] d1={len(dw_d1)} w1_unscored={dw_w1} zones={len(zone_cache)} "
          f"scored={sum(1 for r in dw_trades if r['score'] is not None)} "
          f"trade_rows={len(dw_trades)} unmatched={unmatches} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)

    # -------- EA wide approximate mapping --------
    ea_path = ROOT / ".cache/run_wide_2022_2025/fvg_trades_wide.csv"
    ev_by_ticket = defaultdict(list)
    with ea_path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            ev_by_ticket[r["ticket"]].append(r)
    # L1 events scored H4/H1
    l1_events = {}
    with gzip.open(OUT / "fvgr_events_all.csv.gz", "rt", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r["timeframe"] not in ("H4", "H1"):
                continue
            sc = score_by_event.get(r["event_id"])
            if sc is None:
                continue
            l1_events[r["event_id"]] = {
                "event_id": r["event_id"], "pair": r["pair"],
                "timeframe": r["timeframe"], "direction": int(float(r["direction"])),
                "tap_key": int(float(r["tap_key"])),
                "zone_top": float(r["zone_top"]),
                "zone_bottom": float(r["zone_bottom"]),
                "score": sc,
            }
    cand_by_pair_dir = defaultdict(list)
    for e in l1_events.values():
        cand_by_pair_dir[(e["pair"], e["direction"])].append(e)
    for k in cand_by_pair_dir:
        cand_by_pair_dir[k].sort(key=lambda x: x["tap_key"])
    # build EA trade records
    ea_trades_raw = []
    for tk, evs in ev_by_ticket.items():
        opens = [e for e in evs if e["event"] == "OPEN"]
        closes = [e for e in evs if e["event"] == "CLOSE"]
        if not opens or not closes:
            continue
        o = sorted(opens, key=lambda e: e["ts_utc"])[0]
        c = sorted(closes, key=lambda e: e["ts_utc"])[0]
        pls = [e for e in evs if e["event"] == "PLACE_LIMIT"]
        dec = sorted(pls, key=lambda e: e["ts_utc"])[0] if pls else o
        dstr = dec["ts_ny"]
        key = ny_key(dstr)
        split = ea_split(key)
        if split is None:
            continue
        try:
            entry = float(o["price"]); sl = float(o["sl"]); exitp = float(c["price"])
            logged_r = float(c["r_multiple"])
        except Exception:
            continue
        d = 1 if o["direction"].upper() == "LONG" else -1
        risk = abs(entry - sl)
        pip = 0.01 if "JPY" in o["symbol"] else 0.0001
        if not (risk > 0 and entry > 0):
            continue
        risk_pips = risk / pip
        gross_r = d * (exitp - entry) / risk
        ea_trades_raw.append({
            "ticket": tk, "pair": o["symbol"], "direction": d,
            "decision_key": key, "decision_day": key // 1440,
            "split": split, "gross_r": gross_r, "logged_r": logged_r,
            "risk_pips": risk_pips,
            "net_by_cost": {cst: gross_r - cst / risk_pips for cst in COSTS},
        })
    # map EA trades to active H4/H1 zones per pair
    ea_by_pair = defaultdict(list)
    for r in ea_trades_raw:
        ea_by_pair[r["pair"]].append(r)
    ea_scores = []
    ea_unmapped = 0
    for sym, trs in sorted(ea_by_pair.items()):
        keys, highs, lows, closes = load_m1_arrays(sym)
        bs_close = BlockSearch(closes, closes)
        # invalid key per event for this pair
        cands = []
        for d in (1, -1):
            for e in cand_by_pair_dir.get((sym, d), []):
                ti = bisect.bisect_left(keys, e["tap_key"])
                if ti >= len(keys) or keys[ti] != e["tap_key"]:
                    continue
                far = e["zone_bottom"] if d == 1 else e["zone_top"]
                if d == 1:
                    inv = bs_close.first_low_lt(ti, far)
                else:
                    inv = bs_close.first_high_gt(ti, far)
                inv_key = int(keys[inv]) if inv >= 0 else None
                cands.append((e["tap_key"], 1 if e["timeframe"] == "H4" else 0,
                              inv_key, e))
        for d in (1, -1):
            cand_by_pair_dir[(sym, d)] = sorted(
                [c for c in cands if c[3]["direction"] == d],
                key=lambda x: (x[0], x[1]))
        for r in trs:
            dec = r["decision_key"]
            chosen = None
            for d in (r["direction"],):
                arr = cand_by_pair_dir.get((sym, d), [])
                j = bisect.bisect_right([x[0] for x in arr], dec) - 1
                while j >= 0:
                    tap_key, tfp, inv_key, e = arr[j]
                    if inv_key is None or inv_key > dec:
                        chosen = e
                        break
                    j -= 1
            r["score"] = chosen["score"] if chosen else None
            r["zone_tf"] = chosen["timeframe"] if chosen else None
            if chosen:
                ea_scores.append(chosen["score"])
            else:
                ea_unmapped += 1
        del keys, highs, lows, closes, bs_close
    ea_trades = ea_trades_raw
    print(f"[EA] trade_rows={len(ea_trades)} scored={sum(1 for r in ea_trades if r['score'] is not None)} "
          f"unmapped={ea_unmapped} elapsed={time.time()-t0:.1f}s", flush=True)

    # -------- evaluate bands, splits, costs --------
    def eval_trades(log, trades):
        out_rows = []; comp_rows = []
        def subset_rows(rows, band):
            if band == "ALL":
                return rows
            if band == "SCORED_ALL":
                return [r for r in rows if r["score"] is not None]
            if band == "HIGH75":
                return [r for r in rows if r["score"] is not None and r["score"] >= p75]
            if band == "HIGH50":
                return [r for r in rows if r["score"] is not None and r["score"] >= p50]
            if band == "LOW25":
                return [r for r in rows if r["score"] is not None and r["score"] <= p25]
            return []
        for split in ("dev", "val", "legacy"):
            srows = [r for r in trades if r["split"] == split]
            for band in ("ALL", "SCORED_ALL", "HIGH75", "HIGH50", "LOW25"):
                sub = subset_rows(srows, band)
                for cst in COSTS:
                    vals = [r["net_by_cost"][cst] for r in sub]
                    if not vals:
                        continue
                    out_rows.append({
                        "log": log, "split": split, "band": band, "cost_pips": cst,
                        "n": len(vals), "mean_net_r": sum(vals) / len(vals),
                        "total_r": sum(vals),
                        "win_rate": sum(1 for v in vals if v > 0) / len(vals),
                        "profit_factor": pf(vals),
                    })
        return out_rows, comp_rows

    all_rows = []
    for log, trades in (("dwfvg", dw_trades), ("ea_wide", ea_trades)):
        rows_, _ = eval_trades(log, trades)
        all_rows.extend(rows_)
        # report score coverage summary
        sc = [r["score"] for r in trades if r["score"] is not None]
        if sc:
            print(f"[{log}] score mean={statistics.mean(sc):.3f} "
                  f"min={min(sc):.3f} max={max(sc):.3f} n_scored={len(sc)}", flush=True)
    # gate evaluation
    def get_row(log, split, band, cost):
        return next((r for r in all_rows if r["log"] == log and r["split"] == split
                     and r["band"] == band and abs(r["cost_pips"] - cost) < 1e-9), None)
    gate_rows = []
    for log in ("dwfvg", "ea_wide"):
        checks = {}
        for split in ("val", "legacy"):
            r_all = get_row(log, split, "ALL", 1.2)
            r_hi = get_row(log, split, "HIGH75", 1.2)
            r_hi2 = get_row(log, split, "HIGH75", 2.0)
            checks[f"{split}_high75_beats_all_1.2"] = bool(r_all and r_hi and r_hi["mean_net_r"] > r_all["mean_net_r"])
            checks[f"{split}_high75_pos_2.0"] = bool(r_hi2 and r_hi2["mean_net_r"] > 0)
        passed = all(checks.values())
        gate_rows.append({"log": log, "passed": passed,
                          "checks": len(checks),
                          "passed_checks": sum(1 for v in checks.values() if v),
                          **checks})
    # write CSVs
    def wr(path, rows_):
        if not rows_: return
        keys=[]
        for r in rows_:
            for k in r:
                if k not in keys: keys.append(k)
        with path.open("w", newline="", encoding="utf-8") as f:
            w=csv.DictWriter(f, fieldnames=keys, restval="")
            w.writeheader()
            for r in rows_:
                out={}
                for k in keys:
                    v=r.get(k,"")
                    if isinstance(v,float):
                        out[k]="" if math.isnan(v) else (round(v,8) if math.isfinite(v) else "inf")
                    else: out[k]=v
                w.writerow(out)
    wr(OUT/"fvgr_l3_results.csv", all_rows)
    wr(OUT/"fvgr_l3_gate.csv", gate_rows)
    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v): return ""
            return f"{v:.{nd}f}"
        return str(v)
    rep = [
        "# FVG-R1 Level 3 — combine frozen L2 Hold/Fail score with archived FVG logs",
        "",
        "Activated by L2 gate (`fvgr_l2_gate.json` passed). Frozen L2 M1 score (dev 2020-2023); bands from dev event scores: "
        f"p25={p25:.4f}, p50={p50:.4f}, p75={p75:.4f}. Baseline FVG rules unchanged; 2025H1 excluded. "
        "dwfvg: D1 trades reconstructed from broker D1 zones; W1 trades unscored. EA wide: approximate mapping to active L1 H4/H1 zones.",
        f"- dwfvg mapping: {unmatches}; trade rows in splits={len(dw_trades)}; scored={sum(1 for r in dw_trades if r['score'] is not None)}",
        f"- EA mapping: trade rows in splits={len(ea_trades)}; scored={sum(1 for r in ea_trades if r['score'] is not None)}; unmapped={ea_unmapped}",
        "",
        "## Results by split and cost (band means net R)",
        "",
        "| log | split | band | cost | n | mean net R | total R | win | PF |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in all_rows:
        if r["cost_pips"] in (1.2, 2.0):
            rep.append(f"| {r['log']} | {r['split']} | {r['band']} | {r['cost_pips']} "
                       f"| {r['n']} | {fn(r['mean_net_r'])} | {fn(r['total_r'],2)} "
                       f"| {fn(r['win_rate'],3)} | {fn(r['profit_factor'],2)} |")
    rep += ["", "## L3 conditioning gate", ""]
    for g in gate_rows:
        rep.append(f"- {g['log']}: {'PASSED' if g['passed'] else 'FAILED'} "
                   f"({g['passed_checks']}/{g['checks']}) — details fvgr_l3_gate.csv")
    rep += ["", "Limitations: L2 score is dominated by timeframe/base-rate differences; dwfvg W1 unscored; EA mapping approximate (lacks zone IDs, only H4/H1 L1 zones); archived FVG baselines negative; costs reconstructed; no PnL/strategy promotion.", ""]
    (OUT/"fvgr_l3_report.md").write_text("\n".join(rep)+"\n", encoding="utf-8")
    print(f"Wrote L3 outputs elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
