#!/usr/bin/env python3
"""MR-6A — multi-resolution volatility structure & forecasting in exchange-traded futures.

Data: Yahoo Finance front-month continuous futures bars (delayed/aggregated
vendor bars, not trade tape/order book):
  ES=F, NQ=F, YM=F, GC=F, SI=F, CL=F, 6E=F
  - 1d 10y (2016-2026)
  - 60m 730d (~2024-08..2026-12)
  - 5m 60d (cost/range descriptive only)

Tests (vol targets only; direction handled in MR-6B trade-level):
  - Hourly bars: HAR vol baseline; HAR+quadratic; HAR+causal wavelet; combinations;
    plus real exchange volume features (log volume + relative volume).
    Targets: next-1h log range, next-1d (24h) log mean range.
  - Daily bars: same stack at daily scales (1/5/20/60-day HAR; J4 wavelet;
    volume). Targets: next-1d log range, next-5d log mean range.
  - Temporal OOS splits (no leakage):
      hourly: dev < 2025-10-01, val 2025-10-01..2026-03-31, holdout >= 2026-04-01
      daily : dev < 2022-01-01, val 2022..2024, holdout >= 2025-01-01
  - Day-clustered DM vs HAR; per-symbol stability for key models.
  - Descriptive cost-to-range comparison: futures 5m range vs estimated round-trip
    cost in bps; compare with FX7 M5 median range and 1.2-pip cost (~1.26 bps).

Usage:
  python3 scripts/research/multi_resolution_futures.py
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_har as HAR
import multi_resolution_wavelet as WV

EPS = 1e-6
NY = ZoneInfo("America/New_York")
ROOT = Path(__file__).resolve().parents[2]
YAHOO_DIR = ROOT / "data/research/mr6/futures_yahoo"
SYMBOLS = ["ES=F", "NQ=F", "YM=F", "GC=F", "SI=F", "CL=F", "6E=F"]
TICK_SIZE = {"ES=F": 0.25, "NQ=F": 0.25, "YM=F": 1.0, "GC=F": 0.10,
             "SI=F": 0.005, "CL=F": 0.01, "6E=F": 0.00005}
# FX pip costs from D1.2 estimate (~1.0+0.2 pips round trip)
FX_COST_PIPS = 1.2


def load_csv(path):
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            try:
                ts = int(float(row["ts_utc"]))
                o = float(row["open"]); h = float(row["high"])
                l = float(row["low"]); c = float(row["close"])
                v = float(row["volume"]) if row.get("volume") not in ("", None) else 0.0
            except Exception:
                continue
            if not (o > 0 and h >= l > 0 and c > 0):
                continue
            dt = datetime.fromtimestamp(ts, tz=timezone.utc).astimezone(NY)
            out.append({
                "ts": ts, "day": int(dt.strftime("%Y%m%d")),
                "minute": dt.hour * 60 + dt.minute,
                "o": o, "h": h, "l": l, "c": c, "v": v,
            })
    out.sort(key=lambda x: x["ts"])
    # dedupe identical timestamps
    ded = []
    last = None
    for x in out:
        if last is not None and x["ts"] == last:
            continue
        ded.append(x)
        last = x["ts"]
    return ded


def _quad_terms(row):
    a, b, c, d = row["lv1"], row["lv2"], row["lv3"], row["lv4"]
    return [a * a, b * b, c * c, d * d,
            a * b, a * c, a * d, b * c, b * d, c * d]


def make_feats(J, quad=False, wave=False, vol=False):
    def fn(r):
        out = [r["lv1"], r["lv2"], r["lv3"], r["lv4"]]
        if quad:
            out.extend(_quad_terms(r))
        if wave:
            out.extend(r[f"lw{j}"] for j in range(1, J + 1))
        if vol:
            out.extend([r["lvol"], r["lvol_rel"]])
        return tuple(out)
    return fn


def build_rows(symbols, interval, scales, J, wave_window, split_dates, stride=1):
    rows_by_sym = {}
    for sym in symbols:
        path = YAHOO_DIR / f"{sym.replace('=','_')}_{interval}.csv"
        if not path.exists():
            print(f"missing {path}", flush=True)
            continue
        bars = load_csv(path)
        n = len(bars)
        if n < 300:
            continue
        r_bps = [0.0] * n
        range_bps = [0.0] * n
        lvol = [0.0] * n
        for i in range(n):
            b = bars[i]
            if i > 0 and bars[i - 1]["c"] > 0:
                r_bps[i] = math.log(b["c"] / bars[i - 1]["c"]) * 1e4
            range_bps[i] = math.log(b["h"] / b["l"]) * 1e4
            lvol[i] = math.log1p(max(0.0, b["v"]))
        wpref, max_lag = WV.causal_modwt_prefix_sq(r_bps, J)
        warmup = min(max_lag + wave_window + max(0, wave_window - 1), n - 10)
        # prefix sums of range and logvol
        pr = [0.0] * (n + 1)
        plv = [0.0] * (n + 1)
        ar = 0.0
        alv = 0.0
        for i in range(n):
            ar += range_bps[i]
            alv += lvol[i]
            pr[i + 1] = ar
            plv[i + 1] = alv
        sD = scales[-1]
        rows = []
        start = max(warmup, sD)
        for t in range(start, n - sD, stride):
            vals = []
            for k, s in enumerate(scales):
                mean_r = (pr[t + 1] - pr[t + 1 - s]) / s
                vals.append(math.log(mean_r + EPS))
            row = {
                "symbol": sym, "day": bars[t]["day"],
                "minute": bars[t]["minute"],
                "lv1": vals[0], "lv2": vals[1], "lv3": vals[2], "lv4": vals[3],
                "lvol": lvol[t],
                "lvol_rel": lvol[t] - (plv[t + 1] - plv[t + 1 - sD]) / sD,
                "ret": r_bps[t],
            }
            for j in range(J):
                P = wpref[j]
                e = (P[t + 1] - P[t + 1 - wave_window]) / wave_window
                row[f"lw{j+1}"] = math.log(e + EPS)
            row["y_lr1"] = math.log(range_bps[t + 1] + EPS)
            nextD = (pr[t + 1 + sD] - pr[t + 1]) / sD
            row["y_lrD"] = math.log(nextD + EPS)
            day = row["day"]
            if split_dates:
                if day < split_dates[0]:
                    row["split"] = "dev"
                elif day < split_dates[1]:
                    row["split"] = "val"
                else:
                    row["split"] = "holdout"
            else:
                row["split"] = "dev"
            rows.append(row)
        rows_by_sym[sym] = rows
        print(f"[{sym} {interval}] bars={n} rows={len(rows)} warmup={warmup}",
              flush=True)
    return rows_by_sym


def fit_predict(train, test, target, fn):
    ytr = [r[target] for r in train]
    means, sds, coef = HAR.fit_ols([fn(r) for r in train], ytr)
    cm = sum(ytr) / len(ytr)
    pred = [HAR.predict_ols(fn(r), means, sds, coef) for r in test]
    return pred, cm


def metrics(rows, target, pred, cm):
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
    if len(common) < 5:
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


def analyze_interval(rows_by_sym, interval, J, targets, label, out_dir):
    all_rows = [r for s in sorted(rows_by_sym) for r in rows_by_sym[s]]
    splits = defaultdict(int)
    for r in all_rows:
        splits[r["split"]] += 1
    print(f"[{interval}] total rows={len(all_rows)} splits={dict(splits)}", flush=True)
    models = {
        "HAR": make_feats(J),
        "HAR+quad": make_feats(J, quad=True),
        "HAR+wave": make_feats(J, wave=True),
        "HAR+quad+wave": make_feats(J, quad=True, wave=True),
        "HAR+vol": make_feats(J, vol=True),
        "HAR+quad+wave+vol": make_feats(J, quad=True, wave=True, vol=True),
    }
    out_rows = []
    cmp_rows = []
    for target in targets:
        dev = [r for r in all_rows if r["split"] == "dev"]
        evals = {}
        for split in ("val", "holdout"):
            ev = [r for r in all_rows if r["split"] == split]
            if not ev:
                continue
            evals[split] = {}
            for mn, fn in models.items():
                pred, cm = fit_predict(dev, ev, target, fn)
                evals[split][mn] = metrics(ev, target, pred, cm)
        for split, res in evals.items():
            for mn in models:
                m = res[mn]
                dm = day_dm(m["day_sq"], res["HAR"]["day_sq"]) if mn != "HAR" else None
                out_rows.append({
                    "interval": interval, "target": target, "split": split,
                    "model": mn, "n": m["n"], "mae": m["mae"], "mse": m["mse"],
                    "r2": m["r2"],
                    "dm_vs_HAR_t": dm["dm_t"] if dm else 0.0,
                    "dm_vs_HAR_p": dm["dm_p"] if dm else 1.0,
                })
            pairs = [
                ("HAR+quad", "HAR"), ("HAR+wave", "HAR"), ("HAR+vol", "HAR"),
                ("HAR+quad+wave", "HAR+quad"), ("HAR+quad+wave", "HAR+wave"),
                ("HAR+quad+wave", "HAR"),
                ("HAR+quad+wave+vol", "HAR+quad+wave"),
                ("HAR+quad+wave+vol", "HAR+vol"),
            ]
            for a, b in pairs:
                dm = day_dm(res[a]["day_sq"], res[b]["day_sq"])
                if dm:
                    cmp_rows.append({
                        "interval": interval, "target": target, "split": split,
                        "model_a": a, "model_b": b,
                        "r2_a": res[a]["r2"], "r2_b": res[b]["r2"],
                        "mse_a": res[a]["mse"], "mse_b": res[b]["mse"],
                        "mse_improve": res[b]["mse"] - res[a]["mse"],
                        **dm,
                    })
        print(f"[{interval} {target}] done", flush=True)
    CM.write_csv(out_dir / f"futures_{label}_results.csv", out_rows)
    CM.write_csv(out_dir / f"futures_{label}_comparisons.csv", cmp_rows)
    return all_rows, out_rows, cmp_rows, models


def per_symbol_key(rows_by_sym, interval, target, J, label, out_dir):
    models = {
        "HAR": make_feats(J),
        "HAR+quad": make_feats(J, quad=True),
        "HAR+quad+wave": make_feats(J, quad=True, wave=True),
        "HAR+quad+wave+vol": make_feats(J, quad=True, wave=True, vol=True),
    }
    rows = []
    for sym in sorted(rows_by_sym):
        rs = rows_by_sym[sym]
        dev = [r for r in rs if r["split"] == "dev"]
        if len(dev) < 100:
            continue
        for split in ("val", "holdout"):
            te = [r for r in rs if r["split"] == split]
            if len(te) < 50:
                continue
            r2s = {}
            for mn, fn in models.items():
                pred, cm = fit_predict(dev, te, target, fn)
                r2s[mn] = metrics(te, target, pred, cm)["r2"]
            rows.append({
                "symbol": sym, "split": split, "target": target,
                "har_r2": r2s["HAR"], "quad_r2": r2s["HAR+quad"],
                "quad_wave_r2": r2s["HAR+quad+wave"],
                "quad_wave_vol_r2": r2s["HAR+quad+wave+vol"],
                "delta_quad": r2s["HAR+quad"] - r2s["HAR"],
                "delta_quad_wave": r2s["HAR+quad+wave"] - r2s["HAR"],
                "delta_quad_wave_vol": r2s["HAR+quad+wave+vol"] - r2s["HAR"],
                "delta_vol_vs_quad_wave": r2s["HAR+quad+wave+vol"] - r2s["HAR+quad+wave"],
            })
    CM.write_csv(out_dir / f"futures_{label}_bysym.csv", rows)
    return rows


def cost_range_table(out_dir):
    """5m futures median range bps vs FK 5m median range and cost ratios."""
    rows = []
    # futures 5m
    for sym in SYMBOLS:
        path = YAHOO_DIR / f"{sym.replace('=','_')}_5m.csv"
        if not path.exists():
            continue
        bars = load_csv(path)
        ranges = []
        closes = []
        for b in bars:
            if b["h"] >= b["l"] > 0 and b["c"] > 0:
                ranges.append(math.log(b["h"] / b["l"]) * 1e4)
                closes.append(b["c"])
        if not ranges:
            continue
        ranges.sort()
        med_r = ranges[len(ranges) // 2]
        price = sorted(closes)[len(closes) // 2]
        tick = TICK_SIZE.get(sym, 0.0)
        # assume round-trip cost = 2 ticks (spread 1 tick + commission/slippage proxy)
        cost_bps = (2.0 * tick / price) * 1e4 if price > 0 else 0.0
        rows.append({
            "market": "futures", "symbol": sym, "bars": len(bars),
            "median_range_bps": med_r, "price_median": price,
            "tick_size": tick, "cost_bps": cost_bps,
            "cost_to_range": cost_bps / med_r if med_r > 0 else 0.0,
        })
    # FX7 5m from local research bars (median range bps, cost ~1.2 pips)
    for sym in CM.FX_SYMBOLS:
        path = CM.BARS_DIR / f"research_bars_{sym}_M5.csv"
        if not path.exists():
            continue
        ranges = []
        closes = []
        with open(path, newline="", encoding="utf-8") as f:
            r = csv.DictReader(f)
            for row in r:
                try:
                    h = float(row["high"]); l = float(row["low"]); c = float(row["close"])
                except Exception:
                    continue
                if h >= l > 0 and c > 0:
                    ranges.append(math.log(h / l) * 1e4)
                    closes.append(c)
        if not ranges:
            continue
        ranges.sort()
        med_r = ranges[len(ranges) // 2]
        price = sorted(closes)[len(closes) // 2]
        pip = CM.PIP_SIZE.get(sym, 0.0001)
        cost_bps = (FX_COST_PIPS * pip / price) * 1e4 if price > 0 else 0.0
        rows.append({
            "market": "fx_otc", "symbol": sym, "bars": len(ranges),
            "median_range_bps": med_r, "price_median": price,
            "tick_size": pip, "cost_bps": cost_bps,
            "cost_to_range": cost_bps / med_r if med_r > 0 else 0.0,
        })
    CM.write_csv(out_dir / "cost_range_comparison.csv", rows)
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out-dir", type=Path,
                    default=ROOT / "data/research/mr6/futures")
    ap.add_argument("--skip-cost", action="store_true")
    args = ap.parse_args()
    out_dir = args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()

    # ---------------- Hourly ----------------
    h_rows = build_rows(SYMBOLS, "60m", [1, 4, 24, 120], J=8, wave_window=24,
                        split_dates=(20251001, 20260401))
    h_all, h_res, h_cmp, _ = analyze_interval(
        h_rows, "60m", 8, ["y_lr1", "y_lrD"], "hourly", out_dir)
    h_by = per_symbol_key(h_rows, "60m", "y_lr1", 8, "hourly", out_dir)

    # ---------------- Daily ----------------
    d_rows = build_rows(SYMBOLS, "1d", [1, 5, 20, 60], J=4, wave_window=20,
                        split_dates=(20220101, 20250101))
    d_all, d_res, d_cmp, _ = analyze_interval(
        d_rows, "1d", 4, ["y_lr1", "y_lrD"], "daily", out_dir)
    d_by = per_symbol_key(d_rows, "1d", "y_lr1", 4, "daily", out_dir)

    cost_rows = [] if args.skip_cost else cost_range_table(out_dir)

    # ---------------- Report ----------------
    rep = [
        "# MR-6A — Exchange-traded futures bars: multi-resolution volatility structure",
        "",
        "- Data: Yahoo Finance front-month continuous futures (ES,NQ,YM,GC,SI,CL,6E); "
        "60m ~2024-08..2026-12; 1d 10y 2016-12..2026-12; 5m 60d for cost/range.",
        "- Features: HAR log mean high-low range at 4 scales; quadratic terms; "
        "causal db4 MODWT wavelet energies (J8 hourly / J4 daily); exchange volume "
        "(log volume + relative-to-trailing-scale log volume).",
        "- Splits: hourly dev<2025-10, val 2025-10..2026-03, holdout>=2026-04; "
        "daily dev<2022, val 2022-2024, holdout>=2025.",
        "- OLS fit on dev; OOS R2 vs dev-mean constant; day-clustered DM vs HAR.",
        "",
        "## Hourly results (val / holdout)",
        "",
        "| target | split | model | n | MAE | MSE | R2 | DM t vs HAR | p |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for r in h_res:
        rep.append(
            f"| {r['target']} | {r['split']} | {r['model']} | {r['n']} | {r['mae']:.4f} "
            f"| {r['mse']:.5f} | {r['r2']:.5f} | {r['dm_vs_HAR_t']:.2f} "
            f"| {r['dm_vs_HAR_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Hourly nested comparisons (positive DM t = model A better)",
        "",
        "| target | split | model A | model B | R2 A | R2 B | ΔMSE | DM t | p |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in h_cmp:
        rep.append(
            f"| {r['target']} | {r['split']} | {r['model_a']} | {r['model_b']} "
            f"| {r['r2_a']:.5f} | {r['r2_b']:.5f} | {r['mse_improve']:.6f} "
            f"| {r['dm_t']:.2f} | {r['dm_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Daily results (val / holdout)",
        "",
        "| target | split | model | n | MAE | MSE | R2 | DM t vs HAR | p |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    for r in d_res:
        rep.append(
            f"| {r['target']} | {r['split']} | {r['model']} | {r['n']} | {r['mae']:.4f} "
            f"| {r['mse']:.5f} | {r['r2']:.5f} | {r['dm_vs_HAR_t']:.2f} "
            f"| {r['dm_vs_HAR_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Daily nested comparisons (positive DM t = model A better)",
        "",
        "| target | split | model A | model B | R2 A | R2 B | ΔMSE | DM t | p |",
        "|---|---|---|---|---:|---:|---:|---:|---:|",
    ])
    for r in d_cmp:
        rep.append(
            f"| {r['target']} | {r['split']} | {r['model_a']} | {r['model_b']} "
            f"| {r['r2_a']:.5f} | {r['r2_b']:.5f} | {r['mse_improve']:.6f} "
            f"| {r['dm_t']:.2f} | {r['dm_p']:.4g} |"
        )
    rep.extend([
        "",
        "## Per-symbol stability (key ΔR2 vs HAR)",
        "",
        "| interval | target | split | metric | symbols >0 | min | median | max |",
        "|---|---|---|---|---:|---:|---:|---:|",
    ])
    for interval, rows in (("60m", h_by), ("1d", d_by)):
        for split in ("val", "holdout"):
            for col in ("delta_quad", "delta_quad_wave", "delta_quad_wave_vol",
                        "delta_vol_vs_quad_wave"):
                vals = sorted(r[col] for r in rows if r["split"] == split)
                if not vals:
                    continue
                pos = sum(1 for v in vals if v > 0)
                rep.append(
                    f"| {interval} | y_lr1 | {split} | {col} | {pos}/{len(vals)} "
                    f"| {vals[0]:.5f} | {vals[len(vals)//2]:.5f} | {vals[-1]:.5f} |"
                )
    if cost_rows:
        rep.extend([
            "",
            "## Cost-to-range comparison (median 5m range vs assumed round-trip cost)",
            "",
            "| market | symbol | bars | median range bps | price | tick | cost bps | cost/range |",
            "|---|---|---:|---:|---:|---:|---:|---:|",
        ])
        for r in cost_rows:
            rep.append(
                f"| {r['market']} | {r['symbol']} | {r['bars']} | {r['median_range_bps']:.2f} "
                f"| {r['price_median']:.4f} | {r['tick_size']} | {r['cost_bps']:.3f} "
                f"| {r['cost_to_range']:.4f} |"
            )
    rep.append("")
    (out_dir / "report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote {out_dir / 'report.md'} elapsed={time.time()-t0:.1f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
