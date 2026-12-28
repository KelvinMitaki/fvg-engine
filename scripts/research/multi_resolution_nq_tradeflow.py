#!/usr/bin/env python3
"""MR-6B — NQ exchange trade-level order-flow predictive test (Feb-Mar 2025).

Data: tickstream free NQ trades preview (22.9M trades) aggregated to 1m bars
(see mr6_parse_nq_ticks.py):
  ts/price/size/side (aggressor-inferred; 80 unknown trades out of 22.9M).
  Excludes 2025-03-17 NQ roll (208.5-point contract step) and tiny pre-open bars.

Question: does trade-level order-flow / trade-activity information predict
subsequent 1m/5m returns or volatility beyond ordinary OHLCV price bars?

Features:
  Price/OHLCV baseline (11): returns 1/5/15/60m, log range 1/5/15/60m,
    log volume, log mean volume 5m, relative log volume vs 60m.
  Order-flow (4): volume-signed order-flow imbalance at 1/5/15/60m
    (buy_vol - sell_vol)/(buy_vol+sell_vol).
  Additional trade-level (10): trade-count imbalance 1/5/15m, relative trade
    count, relative avg trade size, large-trade (>=10 contracts) imbalance 1m/5m,
    large-trade volume share 5m, log trade-price realized variance 1m/5m.
  Trade-only model = 14 trade-level features without price/OHLCV features.

Targets: next-1m return, next-5m return, next-1m log range, next-5m log mean range.
Evaluation:
  - Fixed split: train Feb 2025, test Mar 2025 (roll day excluded), day-clustered DM.
  - Expanding daily walk-forward for primary targets (next-1m return, next-1m vol):
    train all prior valid days, predict each March day; pooled day-clustered DM.
  - Descriptive: OFI/return autocorrelation, correlation with next return,
    top/bottom decile gross spread vs NQ round-trip cost estimate.

No PnL/cost strategy claim; statistical incremental information only.

Usage:
  python3 scripts/research/multi_resolution_nq_tradeflow.py
"""
from __future__ import annotations

import argparse
import csv
import math
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR

EPS = 1e-9
ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/research/mr6/nq_preview/nq_1m.csv"
OUT_DIR = ROOT / "data/research/mr6/nq_tradeflow"

PRICE_FEATS = ["ret1", "ret5", "ret15", "ret60",
               "lrange1", "lrange5", "lrange15", "lrange60",
               "lvol", "lvol5", "lvol_rel"]
OFI_FEATS = ["ofi1", "ofi5", "ofi15", "ofi60"]
TRADE_EXTRA = ["cntimb1", "cntimb5", "cntimb15", "lcount_rel",
               "lavg_size_rel", "large_ofi1", "large_ofi5", "large_share5",
               "tick_rv1", "tick_rv5"]
TRADE_FEATS = OFI_FEATS + TRADE_EXTRA


def load_bars():
    bars = []
    with open(DATA, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            bars.append({
                "minute": int(row["minute_utc"]),
                "day": int(row["day_ny"]),
                "min_ny": int(row["min_ny"]),
                "o": float(row["open"]), "h": float(row["high"]),
                "l": float(row["low"]), "c": float(row["close"]),
                "v": int(row["volume"]), "nt": int(row["trades"]),
                "bv": int(row["buy_vol"]), "sv": int(row["sell_vol"]),
                "uv": int(row["unknown_vol"]),
                "bt": int(row["buy_trades"]), "st": int(row["sell_trades"]),
                "lbv": int(row["large_buy_vol"]), "lsv": int(row["large_sell_vol"]),
                "rv_pts": float(row["rv_points"]),
            })
    bars.sort(key=lambda x: x["minute"])
    # exclude tiny pre-open days and NQ roll day 2025-03-17
    day_counts = defaultdict(int)
    for b in bars:
        day_counts[b["day"]] += 1
    valid_days = {d for d, n in day_counts.items() if n >= 100 and d != 20250317}
    bars = [b for b in bars if b["day"] in valid_days]
    return bars


def build_rows(bars):
    n = len(bars)
    mins = [b["minute"] for b in bars]
    close = [b["c"] for b in bars]
    high = [b["h"] for b in bars]
    low = [b["l"] for b in bars]
    rng_bps = [0.0] * n
    rv_bps = [0.0] * n
    lvol = [0.0] * n
    lcount = [0.0] * n
    sv = [0.0] * n
    sc = [0.0] * n
    sl = [0.0] * n
    slt = [0.0] * n
    for i, b in enumerate(bars):
        rng_bps[i] = math.log(b["h"] / b["l"]) * 1e4 if b["h"] > b["l"] else 0.0
        rv_bps[i] = b["rv_pts"] / b["c"] * 1e4
        lvol[i] = math.log1p(max(0, b["v"]))
        lcount[i] = math.log1p(max(0, b["nt"]))
        sv[i] = b["bv"] - b["sv"]
        sc[i] = b["bt"] - b["st"]
        sl[i] = b["lbv"] - b["lsv"]
        slt[i] = b["lbv"] + b["lsv"]
    # prefix sums
    names = ["rng", "vol", "nt", "sv", "sc", "sl", "slt", "lvol", "lcount", "rv"]
    pref = {k: [0.0] * (n + 1) for k in names}
    for i in range(n):
        vals = {
            "rng": rng_bps[i], "vol": float(bars[i]["v"]), "nt": float(bars[i]["nt"]),
            "sv": sv[i], "sc": sc[i], "sl": sl[i], "slt": slt[i],
            "lvol": lvol[i], "lcount": lcount[i], "rv": rv_bps[i],
        }
        for k in names:
            pref[k][i + 1] = pref[k][i] + vals[k]

    def wsum(k, i, w):
        return pref[k][i + 1] - pref[k][i + 1 - w]

    rows = []
    for i in range(60, n - 5):
        # require 60 consecutive prior minutes and 5 consecutive next minutes
        if mins[i] - mins[i - 60] != 60:
            continue
        if mins[i + 5] - mins[i] != 5:
            continue
        if any(mins[j + 1] - mins[j] != 1 for j in range(i - 60, i)):
            continue  # redundant safety
        if any(mins[j + 1] - mins[j] != 1 for j in range(i, i + 5)):
            continue
        row = {
            "minute": mins[i], "day": bars[i]["day"],
            "min_ny": bars[i]["min_ny"],
            "regular": 570 <= bars[i]["min_ny"] < 960,
        }
        # price baseline
        for w in (1, 5, 15, 60):
            row[f"ret{w}"] = math.log(close[i] / close[i - w]) * 1e4
            row[f"lrange{w}"] = math.log(wsum("rng", i, w) / w + 0.01)
        row["lvol"] = lvol[i]
        row["lvol5"] = math.log1p(wsum("vol", i, 5) / 5.0)
        row["lvol_rel"] = lvol[i] - wsum("lvol", i, 60) / 60.0
        # order-flow
        for w in (1, 5, 15, 60):
            tv = wsum("vol", i, w)
            tn = wsum("nt", i, w)
            row[f"ofi{w}"] = wsum("sv", i, w) / (tv + EPS) if tv > 0 else 0.0
            row[f"cntimb{w}"] = wsum("sc", i, w) / (tn + EPS) if tn > 0 else 0.0
        row["lcount_rel"] = lcount[i] - wsum("lcount", i, 60) / 60.0
        avg_size_i = (bars[i]["v"] + EPS) / (bars[i]["nt"] + EPS)
        avg_size60 = (wsum("vol", i, 60) + EPS) / (wsum("nt", i, 60) + EPS)
        row["lavg_size_rel"] = math.log(avg_size_i / avg_size60)
        for w in (1, 5):
            row[f"large_ofi{w}"] = (wsum("sl", i, w) /
                                    (wsum("slt", i, w) + EPS)
                                    if wsum("slt", i, w) > 0 else 0.0)
        row["large_share5"] = (wsum("slt", i, 5) /
                               (wsum("vol", i, 5) + EPS))
        for w in (1, 5):
            row[f"tick_rv{w}"] = math.log(max(1e-6, wsum("rv", i, w) / w) + 0.01)
        # targets
        row["y_ret1"] = math.log(close[i + 1] / close[i]) * 1e4
        row["y_ret5"] = math.log(close[i + 5] / close[i]) * 1e4
        row["y_lrange1"] = math.log(rng_bps[i + 1] + 0.01)
        row["y_lrange5"] = math.log(sum(rng_bps[i + 1:i + 6]) / 5.0 + 0.01)
        row["split"] = "train" if bars[i]["day"] < 20250301 else "test"
        rows.append(row)
    return rows


def fit_predict(train, test, target, feat_names):
    ytr = [r[target] for r in train]
    Xtr = [tuple(r[f] for f in feat_names) for r in train]
    means, sds, coef = HAR.fit_ols(Xtr, ytr)
    cm = sum(ytr) / len(ytr)
    pred = [HAR.predict_ols(tuple(r[f] for f in feat_names), means, sds, coef)
            for r in test]
    return pred, cm


def metric(rows, target, pred, cm):
    y = [r[target] for r in rows]
    sq = [(y[i] - pred[i]) ** 2 for i in range(len(rows))]
    mse = sum(sq) / len(sq)
    mae = sum(abs(y[i] - pred[i]) for i in range(len(rows))) / len(rows)
    const = sum((v - cm) ** 2 for v in y) / len(y)
    day_sq = defaultdict(list)
    for i, r in enumerate(rows):
        day_sq[r["day"]].append(sq[i])
    return {"n": len(rows), "mae": mae, "mse": mse,
            "r2": 1.0 - mse / const if const > 0 else 0.0,
            "day_sq": day_sq}


def day_dm(a, b):
    common = [d for d in a if d in b]
    if len(common) < 3:
        return None
    diffs = []
    for d in common:
        ma = sum(a[d]) / len(a[d])
        mb = sum(b[d]) / len(b[d])
        diffs.append(mb - ma)
    md = sum(diffs) / len(diffs)
    sd = (sum((x - md) ** 2 for x in diffs) / (len(diffs) - 1)) ** 0.5
    t = md / (sd / math.sqrt(len(diffs))) if sd > 0 else 0.0
    return {"dm_t": t, "dm_p": math.erfc(abs(t) / math.sqrt(2.0)),
            "dm_days": len(common)}


def corr(a, b):
    n = len(a)
    ma = sum(a) / n; mb = sum(b) / n
    va = sum((x - ma) ** 2 for x in a)
    vb = sum((x - mb) ** 2 for x in b)
    if va <= 0 or vb <= 0:
        return 0.0
    return sum((a[i] - ma) * (b[i] - mb) for i in range(n)) / math.sqrt(va * vb)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path, default=OUT_DIR)
    ap.add_argument("--skip-wf", action="store_true")
    args = ap.parse_args()
    out = args.out_dir
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    bars = load_bars()
    rows = build_rows(bars)
    print(f"bars={len(bars)} rows={len(rows)} regular={sum(1 for r in rows if r['regular'])} "
          f"({time.time()-t0:.1f}s)", flush=True)
    train = [r for r in rows if r["split"] == "train"]
    test = [r for r in rows if r["split"] == "test"]
    print(f"train={len(train)} test={len(test)}", flush=True)

    models = {
        "price": PRICE_FEATS,
        "price+ofi": PRICE_FEATS + OFI_FEATS,
        "price+trade": PRICE_FEATS + TRADE_FEATS,
        "trade_only": TRADE_FEATS,
    }
    targets = ["y_ret1", "y_ret5", "y_lrange1", "y_lrange5"]
    fixed_rows = []
    fixed_comp = []
    for target in targets:
        res = {}
        for mn, feats in models.items():
            pred, cm = fit_predict(train, test, target, feats)
            res[mn] = (metric(test, target, pred, cm), pred)
        for mn in models:
            m = res[mn][0]
            dm = day_dm(m["day_sq"], res["price"][0]["day_sq"]) if mn != "price" else None
            fixed_rows.append({
                "target": target, "split": "fixed_mar", "model": mn,
                "n": m["n"], "mae": m["mae"], "mse": m["mse"], "r2": m["r2"],
                "dm_vs_price_t": dm["dm_t"] if dm else 0.0,
                "dm_vs_price_p": dm["dm_p"] if dm else 1.0,
                "dm_days": dm["dm_days"] if dm else 0,
            })
        for a, b in (("price+ofi", "price"), ("price+trade", "price"),
                     ("price+trade", "price+ofi"), ("trade_only", "price")):
            dm = day_dm(res[a][0]["day_sq"], res[b][0]["day_sq"])
            if dm:
                fixed_comp.append({
                    "target": target, "split": "fixed_mar",
                    "model_a": a, "model_b": b,
                    "r2_a": res[a][0]["r2"], "r2_b": res[b][0]["r2"],
                    "mse_a": res[a][0]["mse"], "mse_b": res[b][0]["mse"],
                    "mse_improve": res[b][0]["mse"] - res[a][0]["mse"], **dm,
                })
        print(f"[fixed {target}] done {time.time()-t0:.1f}s", flush=True)
    # regular-session robustness subset (fixed split)
    reg_train = [r for r in train if r["regular"]]
    reg_test = [r for r in test if r["regular"]]
    reg_rows = []
    for target in ("y_ret1", "y_lrange1"):
        res = {}
        for mn in ("price", "price+ofi", "price+trade"):
            pred, cm = fit_predict(reg_train, reg_test, target, models[mn])
            res[mn] = metric(reg_test, target, pred, cm)
        for mn in ("price", "price+ofi", "price+trade"):
            dm = day_dm(res[mn]["day_sq"], res["price"]["day_sq"]) if mn != "price" else None
            reg_rows.append({
                "target": target, "split": "regular_session_fixed_mar",
                "model": mn, "n": res[mn]["n"], "mae": res[mn]["mae"],
                "mse": res[mn]["mse"], "r2": res[mn]["r2"],
                "dm_vs_price_t": dm["dm_t"] if dm else 0.0,
                "dm_vs_price_p": dm["dm_p"] if dm else 1.0,
            })
    CM.write_csv(out / "tradeflow_fixed_results.csv", fixed_rows + reg_rows)
    CM.write_csv(out / "tradeflow_fixed_comparisons.csv", fixed_comp)

    # expanding daily walk-forward for primary targets, price vs price+trade
    wf_rows = []
    wf_months = []
    if not args.skip_wf:
        days = sorted({r["day"] for r in rows})
        test_days = [d for d in days if d >= 20250301]
        for target in ("y_ret1", "y_lrange1"):
            # accumulate per-day squared error per model
            day_sq = {mn: defaultdict(list) for mn in ("price", "price+trade")}
            preds_all = []
            y_all = []
            day_r2 = {mn: [] for mn in ("price", "price+trade")}
            for d in test_days:
                tr = [r for r in rows if r["day"] < d]
                te = [r for r in rows if r["day"] == d]
                if len(tr) < 2000 or len(te) < 50:
                    continue
                for mn, feats in (("price", PRICE_FEATS),
                                  ("price+trade", PRICE_FEATS + TRADE_FEATS)):
                    pred, cm = fit_predict(tr, te, target, feats)
                    m = metric(te, target, pred, cm)
                    for dd, v in m["day_sq"].items():
                        day_sq[mn][dd].extend(v)
                    day_r2[mn].append(m["r2"])
                    if mn == "price+trade":
                        preds_all.extend(pred)
                        y_all.extend([r[target] for r in te])
            for mn in ("price", "price+trade"):
                dm = (day_dm(day_sq[mn], day_sq["price"])
                      if mn != "price" else None)
                wf_rows.append({
                    "target": target, "split": "expanding_daily_wf",
                    "model": mn, "days": len(day_sq[mn]),
                    "mean_daily_r2": sum(day_r2[mn]) / len(day_r2[mn]) if day_r2[mn] else 0.0,
                    "dm_vs_price_t": dm["dm_t"] if dm else 0.0,
                    "dm_vs_price_p": dm["dm_p"] if dm else 1.0,
                    "dm_days": dm["dm_days"] if dm else 0,
                })
            # gross top/bottom decile spread of OOS price+trade predictions
            if preds_all:
                pairs = sorted(zip(preds_all, y_all), key=lambda x: x[0])
                k = max(1, len(pairs) // 10)
                low = sum(y for _, y in pairs[:k]) / k
                high = sum(y for _, y in pairs[-k:]) / k
                wf_months.append({
                    "target": target, "n": len(pairs),
                    "decile_low_mean_bps": low, "decile_high_mean_bps": high,
                    "decile_spread_bps": high - low,
                })
            print(f"[wf {target}] done {time.time()-t0:.1f}s", flush=True)
    CM.write_csv(out / "tradeflow_wf_results.csv", wf_rows)
    CM.write_csv(out / "tradeflow_wf_decile.csv", wf_months)

    # descriptive stats (on all valid rows)
    desc_rows = []
    for name, f in (("ret1", "y_ret1"),):
        pass
    # autocorrelation of 1m features and correlation with next 1m return
    series = {
        "ret1": [r["ret1"] for r in rows],
        "lrange1": [r["lrange1"] for r in rows],
        "ofi1": [r["ofi1"] for r in rows],
        "ofi5": [r["ofi5"] for r in rows],
        "cntimb1": [r["cntimb1"] for r in rows],
        "lvol_rel": [r["lvol_rel"] for r in rows],
    }
    next_ret = [r["y_ret1"] for r in rows]
    next_lr = [r["y_lrange1"] for r in rows]
    desc_rows.append({"metric": "rows", "value": len(rows)})
    desc_rows.append({"metric": "median_price", "value": statistics.median([b["c"] for b in bars])})
    for name, vals in series.items():
        # lag1 autocorr only within same day consecutive minutes
        a = []; b = []
        for i in range(1, len(rows)):
            if rows[i]["minute"] - rows[i - 1]["minute"] == 1:
                a.append(vals[i - 1]); b.append(vals[i])
        ac1 = corr(a, b) if a else 0.0
        desc_rows.append({"metric": f"ac1_{name}", "value": ac1})
        desc_rows.append({"metric": f"corr_{name}_next_ret1", "value": corr(vals, next_ret)})
        desc_rows.append({"metric": f"corr_{name}_next_lrange1", "value": corr(vals, next_lr)})
    CM.write_csv(out / "tradeflow_descriptive.csv", desc_rows)

    # report
    rep = [
        "# MR-6B — NQ exchange trade-level order-flow predictive test",
        "",
        f"- Data: tickstream free NQ trades preview Feb-Mar 2025 (22.9M trades); parsed to {len(bars)} 1m bars; modelling rows={len(rows)} (train Feb={len(train)}, test Mar={len(test)}).",
        "- Excluded 2025-03-17 roll day (208.5pt contract step) and tiny pre-open days; require 60 consecutive prior minutes and next 5 minutes.",
        "- Features: OHLCV price baseline 11; order-flow imbalance (OFI) 4; additional trade-level 10 (count imbalance, relative count/size, large-trade flow, trade-price RV); trade-only = 14.",
        "- Targets: next-1m/5m return bps; next-1m/5m log range (vol proxy).",
        "- Fixed split: train Feb 2025; test Mar 2025; day-clustered DM. Expanding WF refits daily for March (primary targets).",
        "",
        "## Fixed split OOS (Mar 2025)",
        "",
        "| target | model | n | MAE | MSE | R2 | DM t vs price | p |",
        "|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in fixed_rows:
        if r["split"] != "fixed_mar":
            continue
        rep.append(
            f"| {r['target']} | {r['model']} | {r['n']} | {r['mae']:.4f} "
            f"| {r['mse']:.5f} | {r['r2']:.5f} | {r['dm_vs_price_t']:.2f} "
            f"| {r['dm_vs_price_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Fixed split nested comparisons (positive DM t = model A better)",
        "",
        "| target | model A | model B | R2 A | R2 B | ΔMSE | DM t | p |",
        "|---|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in fixed_comp:
        rep.append(
            f"| {r['target']} | {r['model_a']} | {r['model_b']} | {r['r2_a']:.5f} "
            f"| {r['r2_b']:.5f} | {r['mse_improve']:.5f} | {r['dm_t']:.2f} "
            f"| {r['dm_p']:.4g} |"
        )
    if reg_rows:
        rep.extend([
            "",
            "## Regular-session robustness (09:30-16:00 NY, fixed split)",
            "",
            "| target | model | n | R2 | DM t vs price | p |",
            "|---|---|---:|---:|---:|---:|",
        ])
        for r in reg_rows:
            rep.append(
                f"| {r['target']} | {r['model']} | {r['n']} | {r['r2']:.5f} "
                f"| {r['dm_vs_price_t']:.2f} | {r['dm_vs_price_p']:.4g} |"
            )
    if wf_rows:
        rep.extend([
            "",
            "## Expanding daily walk-forward (Mar 2025, price vs price+trade)",
            "",
            "| target | model | days | mean daily R2 | DM t vs price | p |",
            "|---|---|---:|---:|---:|---:|",
        ])
        for r in wf_rows:
            rep.append(
                f"| {r['target']} | {r['model']} | {r['days']} "
                f"| {r['mean_daily_r2']:.5f} | {r['dm_vs_price_t']:.2f} "
                f"| {r['dm_vs_price_p']:.4g} |"
            )
    if wf_months:
        rep.extend([
            "",
            "## OOS prediction decile spreads (price+trade, expanding WF)",
            "",
            "| target | n | low decile mean bps | high decile mean bps | spread bps |",
            "|---|---:|---:|---:|---:|",
        ])
        for r in wf_months:
            rep.append(
                f"| {r['target']} | {r['n']} | {r['decile_low_mean_bps']:.4f} "
                f"| {r['decile_high_mean_bps']:.4f} | {r['decile_spread_bps']:.4f} |"
            )
    rep.extend([
        "",
        "## Descriptive",
        "",
        "| metric | value |",
        "|---|---:|",
    ])
    for r in desc_rows:
        rep.append(f"| {r['metric']} | {r['value']:.5f} |")
    # cost note
    rep.extend([
        "",
        "- NQ tick=0.25 index points; at price ~21000-22000 one tick ~0.12 bps; "
        "assume ~0.25-0.5 bps round-trip cost including commission/spread for any tradability check.",
        "- Data limitations: single exchange futures symbol, 2 months, aggressor side inferred (unknown only 80/22.9M trades), no quotes/order-book depth, continuous contract roll excluded.",
        "",
    ])
    (out / "report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote {out / 'report.md'} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
