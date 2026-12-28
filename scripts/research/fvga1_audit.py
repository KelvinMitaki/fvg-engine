#!/usr/bin/env python3
"""FVG-A1 — small pre-registered FVG-conditioning audit.

Tests whether causal CE-2-style vol/regime features (HAR4 log vol from FX7
15m panel, causal db4 MODWT wavelet energies, path efficiency) and archived
FVG context features condition trade outcomes on archived FVG logs, without
changing baseline FVG rules.

Logs:
  dwfvg_v0 : data/research/dwfvg_primary/trades.csv (primary config)
  ea_wide  : .cache/run_wide_2022_2025/fvg_trades_wide.csv (v0.3.8 opens/closes)
Splits (clean primary): dev 2022-2023; val 2024; legacy >= 2025-07-01
(2025 H1 rule-selection window excluded).

Writes data/research/fvg_audit/ outputs.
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
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import multi_resolution_wavelet as WV
from os1_analyze import quantile_cut, spearman
from pp2c_analyze import fit_ols_cols, predict_ols_cols
from rl1_analyze import bh_fdr

EPS = WV.EPS
WINDOW = 96
J = 10
CE2_FEATS = ["lrv1", "lrv15", "lrv1h", "lrv1d", "wave_short", "wave_long",
             "pe_60", "ret60_vol"]
DW_SESSIONS = ["prelondon", "london", "lunch", "late_london", "ny"]
EA_SESSIONS = ["prelondon", "london", "lunch", "ny", "late_london", "other"]


def dstr_to_ord(ds):
    return date(int(ds[0:4]), int(ds[5:7]), int(ds[8:10])).toordinal()


def parse_dt_sec(s):
    return (dstr_to_ord(s[:10]) * 86400 + int(s[11:13]) * 3600 +
            int(s[14:16]) * 60 + int(s[17:19]))


def ymd_to_ord(d):
    return date(d // 10000, (d // 100) % 100, d % 100).toordinal()


def load_panel():
    groups = defaultdict(lambda: {
        "keys": array("q"), "ret15": array("d"),
        "rv15": array("d"), "rv1": array("d")})
    path = CM.OUT_ROOT / "multi_resolution_mr3/panel15m.csv.gz"
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        cur = None; g = None; dord_cache = {}
        for row in r:
            sym = row["symbol"]
            if sym != cur:
                cur = sym; g = groups[sym]
            ds = row["day"]
            do = dord_cache.get(ds)
            if do is None:
                do = date(int(ds[:4]), int(ds[4:6]), int(ds[6:8])).toordinal()
                dord_cache[ds] = do
            g["keys"].append(do * 1440 + int(row["minute"]))
            g["ret15"].append(float(row["ret15"]))
            g["rv15"].append(float(row["rv15"]))
            g["rv1"].append(float(row["rv1"]))
    return groups


def load_m5_time_map(sym, needed):
    out = {}
    p = CM.BARS_DIR / f"research_bars_{sym}_M5.csv"
    if not p.exists():
        return out
    with p.open(newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            ss = parse_dt_sec(row["time_server"])
            if ss in needed:
                ns = parse_dt_sec(row["time_ny"])
                out[ss] = ns
                if len(out) == len(needed):
                    break
    return out


def load_dwfvg():
    path = CM.OUT_ROOT / "dwfvg_primary/trades.csv"
    rows = list(csv.DictReader(path.open(newline="", encoding="utf-8")))
    by_sym = defaultdict(list)
    for idx, r in enumerate(rows):
        by_sym[r["symbol"]].append(idx)
    dec_ny = {}
    for sym, idxs in by_sym.items():
        needed = set(int(rows[i]["trigger_ts"]) for i in idxs)
        m = load_m5_time_map(sym, needed)
        for i in idxs:
            ts = int(rows[i]["trigger_ts"])
            if ts in m:
                dec_ny[i] = m[ts]
    out = []
    for i, r in enumerate(rows):
        ns = dec_ny.get(i)
        if ns is None:
            continue
        tf_min = 15 if r["trigger_tf"] == "M15" else 5
        boundary = ns // 60 + tf_min
        day_ord = boundary // 1440
        yr = date.fromordinal(day_ord).year
        mo = date.fromordinal(day_ord).month
        ds = date.fromordinal(day_ord)
        if ds <= date(2023, 12, 31):
            split = "dev"
        elif ds.year == 2024:
            split = "val"
        elif ds >= date(2025, 7, 1):
            split = "legacy"
        else:
            split = "excluded"
        vol_pct = float(r["vol_pct"]) if r.get("vol_pct", "") != "" else float("nan")
        out.append({
            "log": "dwfvg", "event_id": f"dwfvg|{i}",
            "symbol": r["symbol"], "direction": int(float(r["direction"])),
            "boundary_key": boundary, "split": split,
            "target": float(r["net_r"]), "gross_r": float(r["gross_r"]),
            "state": r["state"], "setup_tf": r["setup_tf"],
            "session": r["entry_session"], "vol_pct": vol_pct,
            "log_fvg_size_adr": math.log(max(1e-6, float(r["fvg_size_adr"]))),
            "log_displacement_adr": math.log(max(1e-6, float(r["displacement_adr"]))),
            "log_sl_to_adr": math.log(max(1e-6, float(r["sl_to_adr"]))),
            "trend_stack": float(r["trend_stack"]),
            "trend_align": float(r["trend_align"]),
        })
    return out


def load_ea_wide():
    path = Path(".cache/run_wide_2022_2025/fvg_trades_wide.csv")
    by_ticket = defaultdict(list)
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            by_ticket[r["ticket"]].append(r)
    out = []
    for tk, evs in by_ticket.items():
        opens = [e for e in evs if e["event"] == "OPEN"]
        closes = [e for e in evs if e["event"] == "CLOSE"]
        if not opens or not closes:
            continue
        o = sorted(opens, key=lambda e: e["ts_utc"])[0]
        c = sorted(closes, key=lambda e: e["ts_utc"])[0]
        pls = [e for e in evs if e["event"] == "PLACE_LIMIT"]
        dec_ev = sorted(pls, key=lambda e: e["ts_utc"])[0] if pls else o
        ds = dec_ev["ts_ny"]
        day_ord = dstr_to_ord(ds[:10])
        minute = int(ds[11:13]) * 60 + int(ds[14:16])
        boundary = day_ord * 1440 + minute
        d = date.fromordinal(day_ord)
        if d <= date(2023, 12, 31):
            split = "dev"
        elif d.year == 2024:
            split = "val"
        elif d >= date(2025, 7, 1):
            split = "legacy"
        else:
            split = "excluded"
        hr = int(ds[11:13])
        if hr < 2: sess = "prelondon"
        elif hr < 5: sess = "london"
        elif hr < 7: sess = "lunch"
        elif hr < 11: sess = "ny"
        elif hr < 13: sess = "late_london"
        else: sess = "other"
        out.append({
            "log": "ea_wide", "event_id": f"ea|{tk}",
            "symbol": o["symbol"],
            "direction": 1 if o["direction"].upper() == "LONG" else -1,
            "boundary_key": boundary, "split": split,
            "target": float(c["r_multiple"]), "gross_r": float("nan"),
            "entry_type": o["entry_type"],
            "entry_type_limit": 1.0 if o["entry_type"] == "LIMIT" else 0.0,
            "session": sess,
        })
    return out


def attach_features(events, panel, t0):
    by_sym = defaultdict(list)
    for k, ev in enumerate(events):
        by_sym[ev["symbol"]].append(k)
    out = {}
    for sym, idxs in sorted(by_sym.items()):
        g = panel.get(sym)
        if g is None:
            continue
        keys = g["keys"]; ret15 = g["ret15"]; rv15 = g["rv15"]; rv1 = g["rv1"]
        n = len(keys)
        prv2 = [0.0] * (n + 1)
        pret = [0.0] * (n + 1)
        pabs = [0.0] * (n + 1)
        a2 = 0.0; at = 0.0; aa = 0.0
        for i in range(n):
            v = rv15[i]; v2 = v * v
            a2 += v2; at += ret15[i]; aa += abs(ret15[i])
            prv2[i + 1] = a2; pret[i + 1] = at; pabs[i + 1] = aa
        wpref, max_lag = WV.causal_modwt_prefix_sq(list(rv15), J)
        warmup = min(max_lag + WINDOW + max(0, WINDOW - 1), n - 10)
        n_in = 0
        for k in idxs:
            ev = events[k]
            boundary = ev["boundary_key"]
            limit = ((boundary) // 15) * 15 - 15
            p = bisect.bisect_right(keys, limit) - 1
            if p < warmup or p < WINDOW:
                continue
            rv1v = rv1[p]; rv15v = rv15[p]
            lrv1 = math.log(rv1v + EPS)
            lrv15 = math.log(rv15v + EPS)
            rv1h = math.sqrt(max(0.0, prv2[p + 1] - prv2[p + 1 - 4]))
            rv1d = math.sqrt(max(0.0, prv2[p + 1] - prv2[p + 1 - WINDOW]))
            lrv1h = math.log(rv1h + EPS)
            lrv1d = math.log(rv1d + EPS)
            lw = []
            for j in range(J):
                P = wpref[j]
                e = (P[p + 1] - P[p + 1 - WINDOW]) / WINDOW
                lw.append(math.log(e + EPS))
            wave_short = (lw[0] + lw[1] + lw[2]) / 3.0
            wave_long = (lw[7] + lw[8] + lw[9]) / 3.0
            ret4 = pret[p + 1] - pret[p + 1 - 4]
            abs4 = pabs[p + 1] - pabs[p + 1 - 4]
            pe_60 = abs(ret4) / max(abs4, EPS)
            ret60_vol = ret4 / max(rv1d, EPS)
            feats = {
                "lrv1": lrv1, "lrv15": lrv15, "lrv1h": lrv1h,
                "lrv1d": lrv1d, "wave_short": wave_short,
                "wave_long": wave_long, "pe_60": pe_60,
                "ret60_vol": ret60_vol,
            }
            out[ev["event_id"]] = (p, feats)
            n_in += 1
        print(f"[feat {sym}] panel={n} warmup={warmup} "
              f"events={len(idxs)} valid={n_in}", flush=True)
    return out


def cluster_diff_test(sub_rows, scores, y, top_cut, bot_cut):
    n = len(sub_rows)
    top_mask = [scores[i] >= top_cut for i in range(n)]
    bot_mask = [scores[i] <= bot_cut for i in range(n)]
    n_top = sum(top_mask); n_bot = sum(bot_mask)
    if n_top == 0 or n_bot == 0:
        return {"n_top": n_top, "n_bot": n_bot, "diff": float("nan"),
                "t": float("nan"), "p": float("nan"),
                "mean_top": float("nan"), "mean_bot": float("nan"),
                "n_clusters": 0}
    mt = sum(y[i] for i in range(n) if top_mask[i]) / n_top
    mb = sum(y[i] for i in range(n) if bot_mask[i]) / n_bot
    diff = mt - mb
    sums_t = defaultdict(float); cnt_t = defaultdict(int)
    sums_b = defaultdict(float); cnt_b = defaultdict(int)
    for i in range(n):
        cl = (sub_rows[i]["symbol"], sub_rows[i]["boundary_key"] // 1440)
        if top_mask[i]:
            sums_t[cl] += y[i]; cnt_t[cl] += 1
        elif bot_mask[i]:
            sums_b[cl] += y[i]; cnt_b[cl] += 1
    clusters = set(sums_t) | set(sums_b)
    C = len(clusters)
    var = 0.0
    if C > 1:
        for cl in clusters:
            if_t = (sums_t.get(cl, 0.0) - cnt_t.get(cl, 0) * mt) / n_top
            if_b = (sums_b.get(cl, 0.0) - cnt_b.get(cl, 0) * mb) / n_bot
            d = if_t - if_b
            var += d * d
        var *= C / (C - 1)
    se = math.sqrt(var) if var > 0 else 0.0
    t = diff / se if se > 0 else 0.0
    p = math.erfc(abs(t) / math.sqrt(2.0))
    return {"n_top": n_top, "n_bot": n_bot, "diff": diff,
            "t": t, "p": p, "mean_top": mt, "mean_bot": mb,
            "n_clusters": C}


def pf(vals):
    if not vals:
        return float("nan")
    gp = sum(v for v in vals if v > 0)
    gl = sum(v for v in vals if v < 0)
    if gl < 0:
        return gp / (-gl)
    return float("inf") if gp > 0 else float("nan")


def run_log(log, events, feats_map, t0):
    rows = []
    for ev in events:
        f = feats_map.get(ev["event_id"])
        if f is None:
            continue
        rec = dict(ev)
        rec.update(f[1])
        rows.append(rec)
    # split counts
    splits = {s: [i for i, r in enumerate(rows) if r["split"] == s]
              for s in ("dev", "val", "legacy")}
    print(f"[{log}] rows={len(rows)} dev/val/legacy="
          f"{len(splits['dev'])}/{len(splits['val'])}/{len(splits['legacy'])} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    y = [r["target"] for r in rows]
    # fill missing vol_pct with dev median
    if log == "dwfvg":
        dev_vp = sorted(r["vol_pct"] for i, r in enumerate(rows)
                        if r["split"] == "dev" and math.isfinite(r["vol_pct"]))
        med_vp = dev_vp[len(dev_vp) // 2] if dev_vp else 0.0
        for r in rows:
            if not math.isfinite(r["vol_pct"]):
                r["vol_pct"] = med_vp
    # construct feature columns for models
    feature_sets = {
        "CE2": list(CE2_FEATS),
        "CTX": list(CE2_FEATS),
    }
    if log == "dwfvg":
        ctx_extra = ["log_fvg_size_adr", "log_displacement_adr",
                     "log_sl_to_adr", "vol_pct", "trend_stack",
                     "trend_align", "direction"]
        for s in DW_SESSIONS:
            if s == "lunch":
                continue
            ctx_extra.append(f"sess_{s}")
        ctx_extra += ["state_reclaimed_no_purge", "state_reclaimed_purge",
                      "setup_w1"]
    else:
        ctx_extra = ["direction", "entry_type_limit"]
        for s in EA_SESSIONS:
            if s == "lunch":
                continue
            ctx_extra.append(f"sess_{s}")
    feature_sets["CTX"] += ctx_extra
    # build cols dict for all features needed
    all_feats = sorted(set(feature_sets["CE2"] + feature_sets["CTX"]))
    cols = {f: array("d") for f in all_feats}
    for i, r in enumerate(rows):
        for f in CE2_FEATS:
            cols[f].append(float(r[f]))
        if log == "dwfvg":
            cols["log_fvg_size_adr"].append(r["log_fvg_size_adr"])
            cols["log_displacement_adr"].append(r["log_displacement_adr"])
            cols["log_sl_to_adr"].append(r["log_sl_to_adr"])
            cols["vol_pct"].append(r["vol_pct"])
            cols["trend_stack"].append(r["trend_stack"])
            cols["trend_align"].append(r["trend_align"])
            cols["direction"].append(1.0 if r["direction"] > 0 else 0.0)
            for s in DW_SESSIONS:
                if s != "lunch":
                    cols[f"sess_{s}"].append(1.0 if r["session"] == s else 0.0)
            cols["state_reclaimed_no_purge"].append(
                1.0 if r["state"] == "reclaimed_no_purge" else 0.0)
            cols["state_reclaimed_purge"].append(
                1.0 if r["state"] == "reclaimed_purge" else 0.0)
            cols["setup_w1"].append(1.0 if r["setup_tf"] == "W1" else 0.0)
        else:
            cols["direction"].append(1.0 if r["direction"] > 0 else 0.0)
            cols["entry_type_limit"].append(r["entry_type_limit"])
            for s in EA_SESSIONS:
                if s != "lunch":
                    cols[f"sess_{s}"].append(1.0 if r["session"] == s else 0.0)
    model_rows = []
    comp_rows = []
    scores_by_model = {}
    for mname in ("CE2", "CTX"):
        feats = feature_sets[mname]
        means, sds, coef = fit_ols_cols(cols, feats, y, splits["dev"])
        sc = predict_ols_cols(cols, feats, means, sds, coef, list(range(len(rows))))
        scores_by_model[mname] = sc
        dev_sc = sorted(sc[i] for i in splits["dev"])
        p25 = quantile_cut(dev_sc, 0.25)
        p75 = quantile_cut(dev_sc, 0.75)
        for split in ("dev", "val", "legacy"):
            idxs = splits[split]
            ys = [y[i] for i in idxs]
            ic = spearman([sc[i] for i in idxs], ys)
            sub_rows = [rows[i] for i in idxs]
            cdt = cluster_diff_test(sub_rows, [sc[i] for i in idxs],
                                    ys, p75, p25)
            # overall and top subset stats
            top_idx = [i for i in idxs if sc[i] >= p75]
            top_vals = [y[i] for i in top_idx]
            top_gross = ([rows[i]["gross_r"] for i in top_idx]
                         if log == "dwfvg" else [])
            top_net2 = [2 * y[i] - rows[i]["gross_r"] for i in top_idx] \
                if log == "dwfvg" else []
            row = {
                "log": log, "model": mname, "split": split,
                "n": len(idxs), "baseline_mean": sum(ys) / len(ys),
                "baseline_pf": pf(ys),
                "ic": ic,
                "n_top": len(top_idx),
                "top_mean": sum(top_vals) / len(top_vals) if top_vals else float("nan"),
                "top_pf": pf(top_vals),
                "top_win": (sum(1 for v in top_vals if v > 0) / len(top_vals)
                            if top_vals else float("nan")),
                "top_mean_gross": (sum(top_gross) / len(top_gross)
                                   if top_gross else float("nan")),
                "top_mean_2x_cost": (sum(top_net2) / len(top_net2)
                                     if top_net2 else float("nan")),
                "n_bot": cdt["n_bot"], "bot_mean": cdt["mean_bot"],
                "top_minus_bot": cdt["diff"],
                "cluster_t": cdt["t"], "cluster_p": cdt["p"],
                "n_clusters": cdt.get("n_clusters", 0),
            }
            model_rows.append(row)
            if split == "val":
                comp_rows.append({
                    "log": log, "model": mname, "split": split,
                    "n": len(idxs), "ic": ic,
                    "top_minus_bot": cdt["diff"], "cluster_t": cdt["t"],
                    "cluster_p": cdt["p"],
                })
        print(f"[{log}] model {mname} dev={len(splits['dev'])} "
              f"val top={sum(1 for i in splits['val'] if sc[i]>=p75)} "
              f"legacy top={sum(1 for i in splits['legacy'] if sc[i]>=p75)}",
              flush=True)
    # individual-feature bucket tables (continuous + context numeric)
    bucket_rows = []
    feat_names = list(CE2_FEATS)
    if log == "dwfvg":
        feat_names += ["log_fvg_size_adr", "log_displacement_adr",
                       "log_sl_to_adr", "vol_pct", "trend_stack",
                       "trend_align"]
    for f in feat_names:
        vals = [cols[f][i] for i in splits["dev"]]
        ds = sorted(vals)
        e1 = quantile_cut(ds, 0.25); e2 = quantile_cut(ds, 0.5)
        e3 = quantile_cut(ds, 0.75)
        if e1 == e3:
            # binary/categorical/discrete: unique-value buckets
            uniq = sorted(set(ds))
            def qlab(v):
                return f"val{v}" if len(uniq) <= 4 else "other"
            cuts = None
            labels = [f"val{u}" for u in uniq]
        else:
            cuts = [e1, e2, e3]
            labels = ["Q1", "Q2", "Q3", "Q4"]

        def label(v):
            if cuts is None:
                return f"val{v}" if len(uniq) <= 4 else "other"
            if v <= cuts[0]: return "Q1"
            if v <= cuts[1]: return "Q2"
            if v <= cuts[2]: return "Q3"
            return "Q4"

        for split in ("dev", "val", "legacy"):
            idxs = splits[split]
            groups = defaultdict(list)
            for i in idxs:
                groups[label(cols[f][i])].append(y[i])
            for lab in (labels if cuts is not None else sorted(groups)):
                vals2 = groups.get(lab, [])
                if not vals2:
                    continue
                bucket_rows.append({
                    "log": log, "feature": f, "split": split,
                    "bucket": lab, "n": len(vals2),
                    "mean_net_r": sum(vals2) / len(vals2),
                    "pf": pf(vals2),
                })
    return {"log": log, "rows": rows, "model_rows": model_rows,
            "comp_rows": comp_rows, "bucket_rows": bucket_rows,
            "feature_sets": feature_sets}


def write_rows(path, rows):
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=keys, restval="")
        w.writeheader()
        for r in rows:
            out = {}
            for k in keys:
                v = r.get(k, "")
                if isinstance(v, float):
                    if math.isnan(v):
                        out[k] = ""
                    elif math.isinf(v):
                        out[k] = "inf"
                    else:
                        out[k] = round(v, 8)
                else:
                    out[k] = v
            w.writerow(out)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path,
                    default=CM.OUT_ROOT / "fvg_audit")
    args = ap.parse_args()
    d = args.data_dir; d.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    panel = load_panel()
    print(f"panel symbols={list(panel.keys())} elapsed={time.time()-t0:.1f}s",
          flush=True)
    dw = load_dwfvg()
    ea = load_ea_wide()
    all_events = dw + ea
    feats = attach_features(all_events, panel, t0)
    print(f"features attached={len(feats)}/{len(all_events)} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    res = {}
    for log, evs in (("dwfvg", dw), ("ea_wide", ea)):
        res[log] = run_log(log, evs, feats, t0)
    # BH-FDR across val primary tests (2 logs x 2 models)
    comps = []
    for log in ("dwfvg", "ea_wide"):
        comps += res[log]["comp_rows"]
    qvals = bh_fdr([r["cluster_p"] for r in comps])
    for r, q in zip(comps, qvals):
        r["q_val"] = q
    model_rows = []
    for log in ("dwfvg", "ea_wide"):
        model_rows += res[log]["model_rows"]
    for r in model_rows:
        if r["split"] == "val":
            match = next(x for x in comps if x["log"] == r["log"] and
                         x["model"] == r["model"])
            r["q_val"] = match["q_val"]
        else:
            r["q_val"] = ""
    bucket_rows = []
    for log in ("dwfvg", "ea_wide"):
        bucket_rows += res[log]["bucket_rows"]
    write_rows(d / "fvga1_model_results.csv", model_rows)
    write_rows(d / "fvga1_comparisons.csv", comps)
    write_rows(d / "fvga1_feature_buckets.csv", bucket_rows)
    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v):
                return ""
            return f"{v:.{nd}f}"
        return str(v)

    def mrow(log, model, split):
        return next(r for r in model_rows
                    if r["log"] == log and r["model"] == model and
                    r["split"] == split)

    rep = [
        "# FVG-A1 — small pre-registered FVG-conditioning audit",
        "",
        "Archived FVG baseline rules unchanged. Causal CE-2-style 15m features attached at last completed 15m NY interval at/before trigger/decision close. Clean primary splits: dev 2022-2023, val 2024, legacy 2025-07-01 onward; 2025 H1 rule-selection window excluded. Conditioning only; no promotion, no new execution/PnL simulation.",
        "",
        "## Coverage and baseline",
        "",
        "| log | split | n | baseline mean net R | baseline PF |",
        "|---|---|---:|---:|---:|",
    ]
    for log in ("dwfvg", "ea_wide"):
        for split in ("dev", "val", "legacy"):
            r = mrow(log, "CE2", split)
            rep.append(f"| {log} | {split} | {r['n']} | {fn(r['baseline_mean'])} "
                       f"| {fn(r['baseline_pf'],2)} |")
    rep.extend([
        "",
        "## Pre-registered conditioning models (dev-fit OLS score; dev p25/p75 cutoffs)",
        "",
        "| log | model | split | n | IC | top n | top mean | top PF | top 2x cost | top−bot | cluster t | cluster p | q (val) |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])
    for log in ("dwfvg", "ea_wide"):
        for model in ("CE2", "CTX"):
            for split in ("val", "legacy"):
                r = mrow(log, model, split)
                rep.append(
                    f"| {log} | {model} | {split} | {r['n']} | {fn(r['ic'])} "
                    f"| {r['n_top']} | {fn(r['top_mean'])} | {fn(r['top_pf'],2)} "
                    f"| {fn(r['top_mean_2x_cost'])} | {fn(r['top_minus_bot'])} "
                    f"| {fn(r['cluster_t'],2)} | {fn(r['cluster_p'])} "
                    f"| {fn(r['q_val']) if split=='val' else ''} |")
    rep.extend([
        "",
        "## Decision",
        "",
    ])
    any_pass = False
    for log in ("dwfvg", "ea_wide"):
        val = mrow(log, "CTX", "val")
        leg = mrow(log, "CTX", "legacy")
        val2 = mrow(log, "CE2", "val")
        leg2 = mrow(log, "CE2", "legacy")
        for model, v, l in (("CE2", val2, leg2), ("CTX", val, leg)):
            if (isinstance(v["q_val"], float) and v["q_val"] < 0.05 and
                    v["top_minus_bot"] > 0 and v["ic"] > 0 and
                    l["top_minus_bot"] > 0 and l["ic"] > 0):
                any_pass = True
    if any_pass:
        rep.append("- At least one pre-registered conditioning model showed val FDR-significant positive top-bottom and consistent legacy direction. Treat as hypothesis only; baseline FVG rules remain archived/negative; no promotion.")
    else:
        rep.append("- **No robust FVG conditioning signal found.** No model/log passed the pre-registered val BH-FDR + positive IC/top-bottom + consistent legacy rule. Archived FVG baselines remain negative; no rescue/promotion.")
    rep.extend([
        "- Full per-feature dev-quartile bucket table: `fvga1_feature_buckets.csv` (descriptive, multiple-tested; no promotion). Full model stats: `fvga1_model_results.csv`, `fvga1_comparisons.csv`.",
        "- Caveats: sample sizes small (dwfvg dev/val/legacy ~1420/791/1129; EA ~669/291/134); FVG rules were archived/negative and v0.3.8 tuned on 2025 H1 (excluded); EA wide lacks candidate context and uses PLACE_LIMIT/OPEN timestamps; EA outcome r_multiple net proxy; no tick/execution claim. Conditioning features are new and chronological splits are clean with respect to their pre-registration.",
        "",
    ])
    (d / "fvga1_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote FVG-A1 report elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
