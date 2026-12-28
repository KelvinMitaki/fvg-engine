#!/usr/bin/env python3
"""OS-2 analysis — limit vs market reversal execution grid and gate.

Loads os2_outcomes_{FX,NQ}.pkl and computes full metrics per anchor/config/
split/cost, secondary W=120 reference sensitivity, paired cluster-robust
differences vs MKT, pair/level-family breakdowns, and the pre-registered
economic gate for the primary reference configuration.
"""
from __future__ import annotations

import csv
import math
import pickle
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

FX_COSTS = [0.8, 1.2, 2.0]
NQ_COSTS = [2.0, 3.0, 4.0, 6.0]
FX_STRESS = 1.2
NQ_STRESS = 4.0
PRIMARY_ANCHORS = ["MKT", "R05", "R10", "R15", "MODEL"]


def fmt(v, nd=4):
    if isinstance(v, float):
        if not math.isfinite(v):
            return "inf" if math.isinf(v) else ""
        return f"{v:.{nd}f}"
    return str(v)


def metrics_multi(indices, g_arr, fill_arr, entry_arr, sl_ratio, r60,
                  cost_prices):
    """Metrics for one anchor/config over indices for all cost levels."""
    K = len(cost_prices)
    n_sig = len(indices)
    n_filled = 0
    n_valid = 0
    sR = [0.0] * K; sB = [0.0] * K
    wins = [0] * K; gp = [0.0] * K; gl = [0.0] * K
    cum = [0.0] * K; peak = [0.0] * K; dd = [0.0] * K
    for i in indices:
        if fill_arr[i]:
            n_filled += 1
        g = g_arr[i]
        if not math.isfinite(g):
            continue
        n_valid += 1
        risk = sl_ratio * r60[i]
        if not (risk > 0):
            continue
        e = entry_arr[i]
        if not (e > 0):
            continue
        gR = g / risk
        gB = g / e * 1e4
        for k in range(K):
            cp = cost_prices[k][i]
            r = gR - cp / risk
            b = gB - cp / e * 1e4
            sR[k] += r; sB[k] += b
            if r > 0:
                wins[k] += 1; gp[k] += r
            elif r < 0:
                gl[k] += r
            cum[k] += r
            if cum[k] > peak[k]:
                peak[k] = cum[k]
            d = peak[k] - cum[k]
            if d > dd[k]:
                dd[k] = d
    out = []
    for k in range(K):
        if n_sig == 0:
            out.append({"n_signals": 0, "n_filled": 0, "fill_rate": float("nan"),
                        "n_valid": 0, "win_rate": float("nan"),
                        "expectancy_R": float("nan"),
                        "expectancy_R_signal": float("nan"),
                        "expectancy_bps": float("nan"),
                        "expectancy_bps_signal": float("nan"),
                        "profit_factor": float("nan"),
                        "max_drawdown_R": float("nan")})
            continue
        nf = n_filled
        out.append({
            "n_signals": n_sig, "n_filled": n_filled,
            "fill_rate": n_filled / n_sig if n_sig else float("nan"),
            "n_valid": n_valid,
            "win_rate": (wins[k] / n_valid) if n_valid else float("nan"),
            "expectancy_R": (sR[k] / nf) if nf else float("nan"),
            "expectancy_R_signal": sR[k] / n_sig,
            "expectancy_bps": (sB[k] / nf) if nf else float("nan"),
            "expectancy_bps_signal": sB[k] / n_sig,
            "profit_factor": (gp[k] / (-gl[k])) if gl[k] < 0 else
                             (float("inf") if gp[k] > 0 else float("nan")),
            "max_drawdown_R": dd[k],
        })
    return out


def paired_cluster_diff(indices, gross_a, fill_a, gross_m, fill_m, entry_a,
                        entry_m, sl_ratio, r60, cost_price, pair_arr,
                        event_key, r60_idx=None):
    """Per-signal net R difference A - MKT and cluster-robust t-test."""
    diffs = []
    clusters = []
    for i in indices:
        gm = gross_m[i]
        if not math.isfinite(gm):
            continue
        risk = sl_ratio * r60[i]
        if not (risk > 0):
            continue
        em = entry_m[i]
        if not (em > 0):
            continue
        rm = (gm - cost_price[i]) / risk
        ga = gross_a[i]
        fa = fill_a[i]
        if fa and math.isfinite(ga) and entry_a[i] > 0:
            ra = (ga - cost_price[i]) / risk
        else:
            ra = 0.0  # unfilled signal contributes zero
        diffs.append(ra - rm)
        clusters.append((int(pair_arr[i]), int(event_key[i]) // 1440))
    n = len(diffs)
    if n == 0:
        return {"n_pairs": 0, "diff_mean": float("nan"), "diff_t": float("nan"),
                "diff_p": float("nan"), "n_clusters": 0}
    dmean = sum(diffs) / n
    by = defaultdict(list)
    for d, c in zip(diffs, clusters):
        by[c].append(d)
    cvals = []
    for c, vals in by.items():
        cvals.append(sum(vals) / len(vals))
    nc = len(cvals)
    if nc < 2:
        return {"n_pairs": n, "diff_mean": dmean, "diff_t": float("nan"),
                "diff_p": float("nan"), "n_clusters": nc}
    cm = sum(cvals) / nc
    sd = math.sqrt(sum((x - cm) ** 2 for x in cvals) / (nc - 1))
    t = cm / (sd / math.sqrt(nc)) if sd > 0 else 0.0
    p = math.erfc(abs(t) / math.sqrt(2.0))
    return {"n_pairs": n, "diff_mean": dmean, "diff_t": t, "diff_p": p,
            "n_clusters": nc}


def analyze_market(market, d, t0):
    path = d / f"os2_outcomes_{market}.pkl"
    with open(path, "rb") as f:
        obj = pickle.load(f)
    anchors = obj["anchors"]; limit_anchors = obj["limit_anchors"]
    configs = obj["configs"]; ref_idx = obj["ref_idx"]
    meta = obj["meta"]; fill = obj["fill"]; entry = obj["entry"]
    gross = obj["gross"]; sec_fill = obj["sec_fill"]
    sec_gross = obj["sec_gross"]
    pair_names = obj["pair_names"]; level_names = obj["level_names"]
    N = len(meta["event_key"])
    r60 = meta["r60_price"]
    periods = meta["period"]; years = meta["year"]
    pair_arr = meta["pair"]; level_arr = meta["level_group"]
    event_key = meta["event_key"]; valid_w120 = meta["valid_w120"]
    if market == "FX":
        costs = FX_COSTS; stress = FX_STRESS; unit = "pips"
        sizes = [0.01 if "JPY" in pair_names[pair_arr[i]] else 0.0001
                 for i in range(N)]
    else:
        costs = NQ_COSTS; stress = NQ_STRESS; unit = "ticks"
        sizes = [0.25] * N
    cost_prices = [[sizes[i] * c for i in range(N)] for c in costs]
    cost_idx_stress = min(range(len(costs)), key=lambda k: abs(costs[k] - stress))
    # splits
    splits = {}
    for code, name in ((0, "dev"), (1, "val"), (2, "legacy")):
        splits[name] = [i for i in range(N) if periods[i] == code]
    for yr in range(2022, 2027):
        splits[f"wf{yr}"] = [i for i in range(N) if years[i] == yr]
    splits["wf_pooled"] = [i for i in range(N) if 2022 <= years[i] <= 2026]
    order_map = {}
    for name, idxs in splits.items():
        order_map[name] = sorted(idxs, key=lambda i: event_key[i])

    def raw_anchor(split, anchor):
        if anchor == "MODEL":
            return "MODEL_W" if split.startswith("wf") else "MODEL_F"
        return anchor

    rows = []
    # full primary grid
    for split in ["dev", "val", "legacy"] + [f"wf{y}" for y in range(2022, 2027)] + ["wf_pooled"]:
        idxs = order_map[split]
        for anchor in PRIMARY_ANCHORS:
            ra = raw_anchor(split, anchor)
            ai = anchors.index(ra)
            g_anchor = gross[ai]; fill_anchor = fill[ra]; entry_anchor = entry[ra]
            m_src = ""
            if anchor == "MODEL":
                m_src = "wf_expanding" if split.startswith("wf") else "dev_fit"
            for ci, (sl_name, sl_ratio, tp, hold) in enumerate(configs):
                ms = metrics_multi(idxs, g_anchor[ci], fill_anchor, entry_anchor,
                                   sl_ratio, r60, cost_prices)
                for k, c in enumerate(costs):
                    row = {
                        "market": market, "split": split, "anchor": anchor,
                        "anchor_raw": ra, "model_source": m_src,
                        "config_id": ci, "sl": sl_name, "tp": tp,
                        "hold": hold, "wait": 60, "be": "none",
                        "cost": c, "cost_unit": unit,
                    }
                    row.update(ms[k])
                    rows.append(row)
    # write full grid
    fieldnames = ["market", "split", "anchor", "anchor_raw", "model_source",
                  "config_id", "sl", "tp", "hold", "wait", "be", "cost",
                  "cost_unit", "n_signals", "n_filled", "fill_rate", "n_valid",
                  "win_rate", "expectancy_R", "expectancy_R_signal",
                  "expectancy_bps", "expectancy_bps_signal", "profit_factor",
                  "max_drawdown_R"]
    with open(d / f"os2_full_grid_{market}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for r in rows:
            out = {}
            for k in fieldnames:
                v = r.get(k, "")
                out[k] = round(v, 8) if isinstance(v, float) and math.isfinite(v) else (
                    "inf" if isinstance(v, float) and math.isinf(v) else v)
            w.writerow(out)
    print(f"[{market}] full grid rows={len(rows)} elapsed={time.time()-t0:.1f}s",
          flush=True)
    # reference metrics + paired diff vs MKT
    ref_rows = []
    ref_key = {}
    for split in ["dev", "val", "legacy"] + [f"wf{y}" for y in range(2022, 2027)] + ["wf_pooled"]:
        idxs = order_map[split]
        ra_mkt = raw_anchor(split, "MKT")
        ai_mkt = anchors.index(ra_mkt)
        sl_m, sl_ratio_m, tp_m, hold_m = configs[ref_idx]
        m_mkt = metrics_multi(idxs, gross[ai_mkt][ref_idx], fill[ra_mkt],
                              entry[ra_mkt], sl_ratio_m, r60, cost_prices)
        for k, c in enumerate(costs):
            ref_key[(split, "MKT", c, 60)] = m_mkt[k]
        for anchor in PRIMARY_ANCHORS:
            ra = raw_anchor(split, anchor)
            ai = anchors.index(ra)
            ms = metrics_multi(idxs, gross[ai][ref_idx], fill[ra], entry[ra],
                               sl_ratio_m, r60, cost_prices)
            for k, c in enumerate(costs):
                m = ms[k]
                ref_key[(split, anchor, c, 60)] = m
                pd = paired_cluster_diff(
                    idxs, gross[ai][ref_idx], fill[ra], gross[ai_mkt][ref_idx],
                    fill[ra_mkt], entry[ra], entry[ra_mkt], sl_ratio_m, r60,
                    cost_prices[k], pair_arr, event_key)
                row = {
                    "market": market, "split": split, "anchor": anchor,
                    "anchor_raw": ra, "config_id": ref_idx, "sl": sl_m,
                    "tp": tp_m, "hold": hold_m, "wait": 60, "cost": c,
                    "cost_unit": unit,
                }
                row.update(m)
                row.update({"diff_vs_mkt_R_signal": pd["diff_mean"],
                            "diff_vs_mkt_t": pd["diff_t"],
                            "diff_vs_mkt_p": pd["diff_p"],
                            "n_pairs_diff": pd["n_pairs"],
                            "n_clusters_diff": pd["n_clusters"]})
                ref_rows.append(row)
    ref_fields = ["market", "split", "anchor", "anchor_raw", "config_id", "sl",
                  "tp", "hold", "wait", "cost", "cost_unit", "n_signals",
                  "n_filled", "fill_rate", "n_valid", "win_rate",
                  "expectancy_R", "expectancy_R_signal", "expectancy_bps",
                  "expectancy_bps_signal", "profit_factor", "max_drawdown_R",
                  "diff_vs_mkt_R_signal", "diff_vs_mkt_t", "diff_vs_mkt_p",
                  "n_pairs_diff", "n_clusters_diff"]
    with open(d / f"os2_reference_{market}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=ref_fields)
        w.writeheader()
        for r in ref_rows:
            w.writerow({k: (round(r.get(k), 8) if isinstance(r.get(k), float)
                            and math.isfinite(r.get(k)) else
                            ("inf" if isinstance(r.get(k), float) and
                             math.isinf(r.get(k)) else r.get(k, "")))
                        for k in ref_fields})
    # secondary W=120 reference sensitivity (valid_w120 subset)
    sec_rows = []
    for split in ["dev", "val", "legacy"] + [f"wf{y}" for y in range(2022, 2027)] + ["wf_pooled"]:
        idxs = [i for i in order_map[split] if valid_w120[i]]
        for anchor in PRIMARY_ANCHORS:
            ra = raw_anchor(split, anchor)
            sl_name, sl_ratio, tp, hold = configs[ref_idx]
            if anchor == "MKT":
                ai = anchors.index("MKT")
                ms = metrics_multi(idxs, gross[ai][ref_idx], fill["MKT"],
                                   entry["MKT"], sl_ratio, r60, cost_prices)
            else:
                ms = metrics_multi(idxs, sec_gross[ra], sec_fill[ra],
                                   entry[ra], sl_ratio, r60, cost_prices)
            for k, c in enumerate(costs):
                row = {
                    "market": market, "split": split, "anchor": anchor,
                    "config_id": ref_idx, "sl": sl_name, "tp": tp,
                    "hold": hold, "wait": 120, "cost": c, "cost_unit": unit,
                }
                row.update(ms[k])
                sec_rows.append(row)
    sec_fields = ["market", "split", "anchor", "config_id", "sl", "tp", "hold",
                  "wait", "cost", "cost_unit", "n_signals", "n_filled",
                  "fill_rate", "n_valid", "win_rate", "expectancy_R",
                  "expectancy_R_signal", "expectancy_bps",
                  "expectancy_bps_signal", "profit_factor", "max_drawdown_R"]
    with open(d / f"os2_secondary_w120_{market}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=sec_fields)
        w.writeheader()
        for r in sec_rows:
            w.writerow({k: (round(r.get(k), 8) if isinstance(r.get(k), float)
                            and math.isfinite(r.get(k)) else
                            ("inf" if isinstance(r.get(k), float) and
                             math.isinf(r.get(k)) else r.get(k, "")))
                        for k in sec_fields})
    # pair & level-family breakdowns at stress cost reference config
    brk_rows = []
    for split in ("val", "legacy", "wf_pooled"):
        idxs = order_map[split]
        sl_name, sl_ratio, tp, hold = configs[ref_idx]
        cp = [cost_prices[cost_idx_stress]]
        for anchor in PRIMARY_ANCHORS:
            ra = raw_anchor(split, anchor)
            ai = anchors.index(ra)
            for gt_name, arr, names in (("pair", pair_arr, pair_names),
                                        ("level_family", level_arr, level_names)):
                groups = sorted(set(arr[i] for i in idxs))
                for gidx in groups:
                    sub = [i for i in idxs if arr[i] == gidx]
                    ms = metrics_multi(sub, gross[ai][ref_idx], fill[ra],
                                       entry[ra], sl_ratio, r60, cp)[0]
                    row = {"market": market, "split": split,
                           "anchor": anchor, "group_type": gt_name,
                           "group": names[gidx] if gidx < len(names) else str(gidx),
                           "cost": stress, "n_signals": ms["n_signals"],
                           "n_filled": ms["n_filled"], "fill_rate": ms["fill_rate"],
                           "expectancy_R": ms["expectancy_R"],
                           "expectancy_R_signal": ms["expectancy_R_signal"],
                           "expectancy_bps": ms["expectancy_bps"],
                           "profit_factor": ms["profit_factor"]}
                    brk_rows.append(row)
    brk_fields = ["market", "split", "anchor", "group_type", "group", "cost",
                  "n_signals", "n_filled", "fill_rate", "expectancy_R",
                  "expectancy_R_signal", "expectancy_bps", "profit_factor"]
    with open(d / f"os2_breakdowns_{market}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=brk_fields)
        w.writeheader()
        for r in brk_rows:
            w.writerow({k: (round(r.get(k), 8) if isinstance(r.get(k), float)
                            and math.isfinite(r.get(k)) else
                            ("inf" if isinstance(r.get(k), float) and
                             math.isinf(r.get(k)) else r.get(k, "")))
                        for k in brk_fields})
    # gate for primary reference config MODEL stress cost
    gate_details = {}
    model_ref = {}
    mkt_ref = {}
    for split in ("val", "legacy", "wf_pooled"):
        model_ref[split] = ref_key[(split, "MODEL", stress, 60)]
        mkt_ref[split] = ref_key[(split, "MKT", stress, 60)]
    wf_year_pos = 0
    wf_years_detail = {}
    for yr in range(2022, 2027):
        m = ref_key[(f"wf{yr}", "MODEL", stress, 60)]
        pos = m["expectancy_R_signal"] > 0
        if pos:
            wf_year_pos += 1
        wf_years_detail[yr] = {
            "exp_R_signal": m["expectancy_R_signal"],
            "fill_rate": m["fill_rate"], "n_filled": m["n_filled"],
            "positive": pos}
    min_filled = {"val": 200 if market == "FX" else 100,
                  "legacy": 100 if market == "FX" else 50}
    checks = {
        "val_pos_signal": model_ref["val"]["expectancy_R_signal"] > 0,
        "val_pos_filled": model_ref["val"]["expectancy_R"] > 0,
        "val_pf_gt1": model_ref["val"]["profit_factor"] > 1,
        "val_min_filled": model_ref["val"]["n_filled"] >= min_filled["val"],
        "legacy_pos_signal": model_ref["legacy"]["expectancy_R_signal"] > 0,
        "legacy_pos_filled": model_ref["legacy"]["expectancy_R"] > 0,
        "legacy_pf_gt1": model_ref["legacy"]["profit_factor"] > 1,
        "legacy_min_filled": model_ref["legacy"]["n_filled"] >= min_filled["legacy"],
        "wf_pos_signal": model_ref["wf_pooled"]["expectancy_R_signal"] > 0,
        "wf_pos_filled": model_ref["wf_pooled"]["expectancy_R"] > 0,
        "wf_pf_gt1": model_ref["wf_pooled"]["profit_factor"] > 1,
        "wf_year_pos_ge4": wf_year_pos >= 4,
        "beats_mkt_val": model_ref["val"]["expectancy_R_signal"] >
                         mkt_ref["val"]["expectancy_R_signal"],
        "beats_mkt_legacy": model_ref["legacy"]["expectancy_R_signal"] >
                            mkt_ref["legacy"]["expectancy_R_signal"],
    }
    passed = all(checks.values())
    gate_details = {"market": market, "cost": stress, "unit": unit,
                    "passed": passed, "checks": checks,
                    "model_val": model_ref["val"], "model_legacy": model_ref["legacy"],
                    "model_wf_pooled": model_ref["wf_pooled"],
                    "mkt_val": mkt_ref["val"], "mkt_legacy": mkt_ref["legacy"],
                    "mkt_wf_pooled": mkt_ref["wf_pooled"],
                    "wf_years": wf_years_detail}
    # grid summary at stress cost: count cells positive in val+legacy+wf_pooled
    grid_positive = {}
    for anchor in PRIMARY_ANCHORS:
        cnt = 0
        passing_cells = []
        for ci, cfg in enumerate(configs):
            vals = []
            ok = True
            for split in ("val", "legacy", "wf_pooled"):
                ra = raw_anchor(split, anchor)
                ai = anchors.index(ra)
                m = metrics_multi(
                    order_map[split], gross[ai][ci], fill[ra], entry[ra],
                    cfg[1], r60, [cost_prices[cost_idx_stress]])[0]
                vals.append(m["expectancy_R_signal"])
                if not (m["expectancy_R_signal"] > 0 and
                        m["expectancy_R"] > 0 and m["profit_factor"] > 1):
                    ok = False
            if ok:
                cnt += 1
                passing_cells.append((ci, vals))
        grid_positive[anchor] = {"n_pass": cnt, "passing": passing_cells}
    print(f"[{market}] analyzed N={N} gate_passed={passed} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    return {
        "market": market, "N": N, "costs": costs, "stress": stress,
        "unit": unit, "gate": gate_details, "grid_positive": grid_positive,
        "ref_rows": ref_rows, "sec_rows": sec_rows,
        "split_counts": {k: len(v) for k, v in splits.items()},
        "fill_rates": {a: sum(fill[a]) / N for a in anchors},
        "w120_valid": sum(valid_w120),
    }


def main() -> int:
    t0 = time.time()
    d = CM.OUT_ROOT / "overshoot"
    results = {}
    for market in ("FX", "NQ"):
        results[market] = analyze_market(market, d, t0)
    # gate CSV
    gate_rows = []
    for market, R in results.items():
        g = R["gate"]
        for k, v in g["checks"].items():
            gate_rows.append({"market": market, "cost": g["cost"],
                              "unit": g["unit"], "check": k, "value": v})
        gate_rows.append({"market": market, "cost": g["cost"],
                          "unit": g["unit"], "check": "OVERALL_PASSED",
                          "value": g["passed"]})
    with open(d / "os2_gate.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["market", "cost", "unit", "check", "value"])
        w.writeheader(); w.writerows(gate_rows)
    # report
    rep = [
        "# OS-2 — Limit orders at predicted overshoot vs market reversal entry",
        "",
        "Pre-registered experiment OS-2; OS-1 frozen all8e log1p(MFE_60_R60) predictions; reversal direction = -event side. No frozen PV-1b files changed.",
        "",
        "## Protocol summary",
        "",
        "- Primary anchors: MKT (next M1 open baseline), LIM_R05/R10/R15 (p0+d0*k*R60, k=.5/1/1.5), LIM_MODEL (p0+d0*clip(Ohat,0.1,2.0)*R60); reversal order wait expiry 60m; SL {0.5,1.0}R60 from entry; TP {level, RR2}; hold {120,240}m from fill bar inclusive; BE none; 40 configs per market.",
        "- Conservative M1-OHLC rules: fill at limit only on bar touch, no price improvement, no TP on limit fill bar, same-bar entry+stop stop-first/full stop loss, later same-bar stop+TP stop-first, stop gap worse of open/stop; FX rollover 17:00-18:59 cancellation/forced exit; NQ maintenance break cancellation/forced exit.",
        "- Costs: FX round-trip pips {0.8,1.2,2.0}; NQ round-trip ticks {2,3,4,6}; full cost deducted from gross price PnL, no passive spread credit; primary stress FX 1.2 pips, NQ 4 ticks.",
        "- Splits: dev (fixed dev fit, diagnostic), val 2024-2025 and legacy 2026 (fixed dev fit OOS), WF 2022-2026 pooled/yearly with causal expanding refits (MODEL_W). Unfilled signals are zero-PnL signals.",
        "",
        "## Sample and fill rates",
        "",
        "| market | eligible units | W120-valid | MKT | R05 | R10 | R15 | MODEL |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for m in ("FX", "NQ"):
        R = results[m]; fr = R["fill_rates"]
        rep.append(f"| {m} | {R['N']} | {R['w120_valid']} | {fr['MKT']:.4f} "
                   f"| {fr['R05']:.4f} | {fr['R10']:.4f} | {fr['R15']:.4f} "
                   f"| {fr['MODEL_F']:.4f} |")
    rep.extend([
        "",
        "## Primary reference configuration (MODEL, SL1.0R60, TP level, hold240, W60, BE none) vs market baseline",
        "",
    ])
    for m in ("FX", "NQ"):
        R = results[m]
        rep.extend([
            f"### {m} — stress cost {R['stress']} {R['unit']}",
            "",
            "| split | anchor | cost | n_sig | n_filled | fill_rate | exp R filled | exp R/signal | exp bps filled | PF | maxDD R |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for r in R["ref_rows"]:
            if r["split"] in ("dev", "val", "legacy", "wf_pooled") and \
               r["anchor"] in ("MKT", "MODEL"):
                rep.append(
                    f"| {r['split']} | {r['anchor']} | {r['cost']} "
                    f"| {r['n_signals']} | {r['n_filled']} | {fmt(r['fill_rate'])} "
                    f"| {fmt(r['expectancy_R'])} | {fmt(r['expectancy_R_signal'])} "
                    f"| {fmt(r['expectancy_bps'],2)} | {fmt(r['profit_factor'],2)} "
                    f"| {fmt(r['max_drawdown_R'],1)} |")
        rep.append("")
    rep.extend(["## Full-grid summary (all 40 configs/market; full CSVs)", "",
                "| market | anchor | configs positive val+legacy+wf_pooled at stress cost |",
                "|---|---|---:|"])
    for m in ("FX", "NQ"):
        for a in PRIMARY_ANCHORS:
            rep.append(f"| {m} | {a} | {results[m]['grid_positive'][a]['n_pass']}/8 |")
    rep.extend(["", "## Economic gate (pre-registered)", ""])
    for m in ("FX", "NQ"):
        g = results[m]["gate"]
        rep.append(f"### {m} — stress {g['cost']} {g['unit']}: **{'PASSED' if g['passed'] else 'REJECTED'}**")
        rep.append("")
        rep.append("| check | value |")
        rep.append("|---|---|")
        for k, v in g["checks"].items():
            rep.append(f"| {k} | {v} |")
        rep.append("")
        rep.append("Reference MODEL vs MKT net exp R/signal (filled exp R):")
        for sp in ("val", "legacy", "wf_pooled"):
            mm = g["model_" + sp] if ("model_" + sp) in g else g.get("model_" + sp)
            mk = g["mkt_" + sp]
            rep.append(f"- {sp}: MODEL {fmt(mm['expectancy_R_signal'])} "
                       f"({fmt(mm['expectancy_R'])} R filled, n={mm['n_filled']}, PF {fmt(mm['profit_factor'],2)}); "
                       f"MKT {fmt(mk['expectancy_R_signal'])} "
                       f"({fmt(mk['expectancy_R'])} R, n={mk['n_filled']}, PF {fmt(mk['profit_factor'],2)})")
        rep.append("- WF years MODEL net exp R/signal: " +
                   ", ".join(f"{y}:{fmt(v['exp_R_signal'])}" for y, v in g["wf_years"].items()))
        rep.append("")
    # paired reference grid all anchors at stress cost maybe
    rep.extend(["## Reference config — all anchors at stress cost (val/legacy/wf_pooled)", ""])
    for m in ("FX", "NQ"):
        R = results[m]
        rep.extend([f"### {m}", "",
                    "| split | anchor | n_filled | fill | exp R/signal | exp R filled | diff vs MKT R/signal | t | p |",
                    "|---|---|---:|---:|---:|---:|---:|---:|---:|"])
        for r in R["ref_rows"]:
            if r["cost"] == R["stress"] and r["split"] in ("val", "legacy", "wf_pooled"):
                rep.append(f"| {r['split']} | {r['anchor']} | {r['n_filled']} "
                           f"| {fmt(r['fill_rate'])} | {fmt(r['expectancy_R_signal'])} "
                           f"| {fmt(r['expectancy_R'])} | {fmt(r['diff_vs_mkt_R_signal'])} "
                           f"| {fmt(r['diff_vs_mkt_t'],2)} | {fmt(r['diff_vs_mkt_p'])} |")
        rep.append("")
    rep.extend(["## Secondary W=120m sensitivity (reference config only, valid_w120 subset)", "",
                "| market | split | anchor | n_filled | fill | exp R/signal stress |",
                "|---|---|---|---:|---:|---:|"])
    for m in ("FX", "NQ"):
        R = results[m]
        for r in R["sec_rows"]:
            if r["cost"] == R["stress"] and r["split"] in ("val", "legacy", "wf_pooled"):
                rep.append(f"| {m} | {r['split']} | {r['anchor']} | {r['n_filled']} "
                           f"| {fmt(r['fill_rate'])} | {fmt(r['expectancy_R_signal'])} |")
    rep.extend(["", "## Interpretation and limitations", "",
                "- M1-OHLC fill model is conservative but cannot resolve intrabar sequence; tick-sample validation in `os2_tick_validation.md` checks fill-rate/PnL bias (HistData EURUSD/GBPUSD Sep-Nov 2025 and NQ 2026-10-05 sample).",
                "- Costs are full round-trip all-in pips/ticks with no passive spread credit; exact broker/exchange fee schedules and historical bid/ask are unavailable.",
                "- Unfilled orders are retained as zero-PnL signals in per-signal expectancy; fill rate is reported separately. Long-run selection applies.",
                "- Frozen PV-1b lockbox untouched; OS-2 is a separate pre-registered study. No PnL/strategy promotion beyond pre-registered gate, and full grid is reported in CSV.", ""])
    (d / "os2_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote OS-2 analysis/report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
