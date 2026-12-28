#!/usr/bin/env python3
"""FUT-1 L3 — NQ primary economic/execution grid + GC recent mechanical check.

Reads futures events/signals and NQ/GC 1m bars; simulates 40 pre-registered
execution configs with futures tick-size costs {2,3,4,6} ticks round-trip.
Outputs full-grid overall CSVs, NQ level-family grid, and report with
pre-registered economic gate (NQ 4-tick stress).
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
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM
import futures_events as FE

COSTS_TICKS = [2.0, 3.0, 4.0, 6.0]
TICK_SIZE = {"NQ": 0.25, "GC": 0.10}
SIGNAL_NAMES_NQ = ["CE2_ALL", "CE2_TOP20", "CE2_TOP10", "CE2_P70", "CE2_P80"]
SIGNAL_NAMES_GC = ["GC_ALL"]
LABELS_NQ = ["dev", "val", "legacy", "wf2022", "wf2023", "wf2024", "wf2025",
             "wf2026", "wf_pooled"]
LABELS_GC = ["val", "legacy"]
LEVEL_NAMES = ["prev_rth", "prev_day", "overnight", "rth_open"]
LEVEL_MAP = {n: i for i, n in enumerate(LEVEL_NAMES)}

PRIMARY_SLS = ["0.5", "1.0", "1.5"]
RR_TPS = [("rr1.5", 1.5), ("rr2", 2.0), ("rr3", 3.0)]
HOLDS = [120, 240]


def build_configs():
    cfgs = []
    for sl in PRIMARY_SLS:
        for tp, _ in RR_TPS:
            for be in (None, 1.0):
                for hold in HOLDS:
                    cfgs.append((sl, tp, be, hold))
    cfgs.append(("extreme", "rr2", None, 240))
    cfgs.append(("1.0", "level", None, 240))
    cfgs.append(("1.0", "1r60", None, 240))
    cfgs.append(("1.0", "rr2", 1.5, 240))
    return cfgs


def calc_group_ticks(idxs, gR, gB, cR, cB):
    n = [0]*4; sR = [0.0]*4; sB = [0.0]*4; wins = [0]*4
    gp = [0.0]*4; gl = [0.0]*4; cum = [0.0]*4; peak = [0.0]*4; dd = [0.0]*4
    p0, p1, p2, p3 = COSTS_TICKS
    for u in idxs:
        gr = gR[u]
        if gr != gr:
            continue
        cr = cR[u]; gb = gB[u]; cb = cB[u]
        for k, p in enumerate((p0, p1, p2, p3)):
            rr = gr - p * cr; bb = gb - p * cb
            n[k] += 1; sR[k] += rr; sB[k] += bb
            if rr > 0: wins[k] += 1; gp[k] += rr
            elif rr < 0: gl[k] += rr
            cum[k] += rr
            if cum[k] > peak[k]: peak[k] = cum[k]
            d = peak[k] - cum[k]
            if d > dd[k]: dd[k] = d
    out = []
    for k in range(4):
        if n[k] == 0:
            out.append({"n_trades": 0, "win_rate": float("nan"),
                        "expectancy_R": float("nan"), "expectancy_bps": float("nan"),
                        "profit_factor": float("nan"), "max_drawdown_R": float("nan")})
        else:
            pf = gp[k]/(-gl[k]) if gl[k] < 0 else float("inf")
            out.append({"n_trades": n[k], "win_rate": wins[k]/n[k],
                        "expectancy_R": sR[k]/n[k], "expectancy_bps": sB[k]/n[k],
                        "profit_factor": pf, "max_drawdown_R": dd[k]})
    return out


def evaluate_unit(e, entry, dirn, d0, r60_price, level_price, extreme_price,
                  keys, opens, highs, lows, closes, n, configs):
    jmax = min(240, n - e)
    if jmax <= 0:
        return [float("nan")]*4, [float("nan")]*len(configs)
    cfav = [0.0]*jmax; cadv = [0.0]*jmax; raw_adv = [0.0]*jmax
    mfav = 0.0; madv = 0.0
    for j in range(jmax):
        bi = e + j; hi = highs[bi]; lo = lows[bi]
        fv = hi - entry if dirn == 1 else entry - lo
        ad = entry - lo if dirn == 1 else hi - entry
        if fv > mfav: mfav = fv
        if ad > madv: madv = ad
        cfav[j] = mfav; cadv[j] = madv; raw_adv[j] = ad
    next_adv0 = [jmax]*(jmax+1)
    nxt = jmax
    for j in range(jmax-1, -1, -1):
        if raw_adv[j] >= 0.0: nxt = j
        next_adv0[j] = nxt
    # maintenance break: gap >= 60 min between consecutive bars; force exit at
    # close of previous bar
    break_j = None; gap_j = None
    for j in range(1, jmax):
        if break_j is None and keys[e+j] - keys[e+j-1] >= 60:
            break_j = j
        if gap_j is None and keys[e+j] - keys[e+j-1] > 240:
            gap_j = j
        if break_j is not None and gap_j is not None:
            break
    hold_info = {}
    for H0 in (120, 240):
        if break_j is not None and break_j <= H0:
            if gap_j is not None and gap_j < break_j:
                hold_info[H0] = (False, 0, 0.0)
            else:
                hold_info[H0] = (True, break_j, closes[e + break_j - 1])
        else:
            if e + H0 - 1 >= n or (gap_j is not None and gap_j < H0):
                hold_info[H0] = (False, 0, 0.0)
            else:
                hold_info[H0] = (True, H0, closes[e + H0 - 1])
    sl_ratio = {"0.5": 0.5, "1.0": 1.0, "1.5": 1.5}
    risks = [float("nan")]*4; t_sls = [jmax]*4; stop_px = [0.0]*4
    for si, name in enumerate(("0.5", "1.0", "1.5")):
        rk = sl_ratio[name]*r60_price
        risks[si] = rk; stop_px[si] = entry - dirn*rk
        t_sls[si] = bisect.bisect_left(cadv, rk)
    stop_ext = extreme_price + d0*0.1*r60_price
    rk_ext = dirn*(entry - stop_ext)
    if rk_ext > 0 and math.isfinite(rk_ext):
        risks[3] = rk_ext; stop_px[3] = stop_ext
        t_sls[3] = bisect.bisect_left(cadv, rk_ext)
    tp_modes = ["rr1.5", "rr2", "rr3", "level", "1r60"]
    rr_val = {"rr1.5": 1.5, "rr2": 2.0, "rr3": 3.0}
    tp_data = {}
    for si in range(4):
        rk = risks[si]
        for tpm in tp_modes:
            if not (rk > 0 and math.isfinite(rk)):
                tp_data[(si, tpm)] = None; continue
            if tpm in rr_val:
                d = rr_val[tpm]*rk
            elif tpm == "level":
                d = dirn*(level_price - entry)
            else:
                d = r60_price
            if not (d > 0 and math.isfinite(d)):
                tp_data[(si, tpm)] = None
            else:
                tp_data[(si, tpm)] = (d, bisect.bisect_left(cfav, d), entry + dirn*d)
    be_data = {}
    for si in range(4):
        rk = risks[si]
        for be in (1.0, 1.5):
            if not (rk > 0 and math.isfinite(rk)):
                be_data[(si, be)] = (jmax, jmax); continue
            tbe = bisect.bisect_left(cfav, be*rk)
            tb = next_adv0[tbe+1] if tbe < jmax and tbe+1 <= jmax else jmax
            be_data[(si, be)] = (tbe if tbe < jmax else jmax, tb)
    sl_index = {"0.5": 0, "1.0": 1, "1.5": 2, "extreme": 3}
    res = [float("nan")]*len(configs)
    inf = 10**9
    for ci, (slm, tpm, be, hold) in enumerate(configs):
        si = sl_index[slm]; rk = risks[si]
        if not (rk > 0 and math.isfinite(rk)): continue
        hvalid, eff, time_exit_px = hold_info[hold]
        if not hvalid: continue
        tpd = tp_data[(si, tpm)]
        if tpd is None: continue
        tpd_dist, t_tp, tp_price = tpd
        t_sl = t_sls[si]
        t_tp_eff = t_tp if t_tp < eff else inf
        if be is None:
            stop_t = t_sl if t_sl < eff else inf
            if stop_t <= t_tp_eff and stop_t < inf:
                opx = opens[e + stop_t]
                if dirn == 1:
                    fill = opx if opx < stop_px[si] else stop_px[si]
                else:
                    fill = opx if opx > stop_px[si] else stop_px[si]
                gross = dirn*(fill - entry)
            elif t_tp_eff < inf:
                gross = tpd_dist
            else:
                gross = dirn*(time_exit_px - entry)
            res[ci] = gross
        else:
            tbe, tb = be_data[(si, be)]
            stop_t = inf; stop_kind = 0
            if t_sl < eff and (tbe >= eff or t_sl <= tbe):
                stop_t = t_sl; stop_kind = 1
            if tbe < eff and tb < eff and tb < stop_t:
                stop_t = tb; stop_kind = 2
            if stop_t <= t_tp_eff and stop_t < inf:
                opx = opens[e + stop_t]
                if stop_kind == 1:
                    if dirn == 1:
                        fill = opx if opx < stop_px[si] else stop_px[si]
                    else:
                        fill = opx if opx > stop_px[si] else stop_px[si]
                else:
                    if dirn == 1:
                        fill = opx if opx < entry else entry
                    else:
                        fill = opx if opx > entry else entry
                gross = dirn*(fill - entry)
            elif t_tp_eff < inf:
                gross = tpd_dist
            else:
                gross = dirn*(time_exit_px - entry)
            res[ci] = gross
    return risks, res


def load_symbol_units(sym, data_dir, configs, tick_size):
    # returns meta dict lists and risk/outcome arrays
    ev_path = data_dir / (f"events_ce2_NQ.csv.gz" if sym == "NQ" else f"events_{sym}.csv.gz")
    signals = None
    if sym == "NQ":
        sig_path = data_dir / "fut1_signals_NQ.csv.gz"
        signals = {}
        with gzip.open(sig_path, "rt", newline="", encoding="utf-8") as f:
            r = csv.DictReader(f)
            for row in r:
                signals[row["event_id"]] = row
    units = []
    with gzip.open(ev_path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            if row["is_control"] != "0":
                continue
            if sym == "NQ":
                s = signals.get(row["event_id"])
                if not s or row.get("period") not in ("dev", "val", "legacy"):
                    continue
                if int(float(row.get("valid_8e", "0"))) != 1:
                    continue
                # only L3 model sample (valid_8e and avail>=240 as signals built)
                if int(float(row.get("avail_m1", "0"))) < 240:
                    continue
                mf = int(s["mask_fixed"]); mw = int(s["mask_wf"])
            else:
                if row.get("period") not in ("val", "legacy"):
                    continue
                mf = 1; mw = 0
            units.append((row, mf, mw))
    bars_path = data_dir.parent / "futures_hf/csv" / f"{sym}_1m.csv.gz"
    keys, opens, highs, lows, closes, vols = FE.load_bars(bars_path)
    nbar = len(keys)
    meta = {"symbol": [], "year": array("h"), "period": array("b"),
            "level_group": array("b"), "entry_key": array("q"),
            "entry_price": array("d"), "mask_fixed": bytearray(),
            "mask_wf": bytearray()}
    risk_arrays = [array("d") for _ in range(4)]
    outcomes = [array("d") for _ in configs]
    per_code = {"dev": 0, "val": 1, "legacy": 2} if sym == "NQ" else {"val": 0, "legacy": 1}
    for row, mf, mw in units:
        evkey = int(float(row["event_key"]))
        i = bisect.bisect_left(keys, evkey)
        if i >= nbar or keys[i] != evkey:
            continue
        e = i + 1
        if e >= nbar or keys[e] != evkey + 1:
            continue
        if 1020 <= (keys[e] % 1440) <= 1079:
            continue
        p0 = closes[i]
        d0 = int(float(row["side"]))
        r60_price = float(row["r60_bps"]) / 1e4 * p0
        depth_bps = float(row["depth_bps"])
        level = p0*(1.0 - d0*depth_bps/1e4)
        ext = highs[i] if d0 > 0 else lows[i]
        entry = opens[e]
        dirn = -d0
        if not (r60_price > 0 and math.isfinite(level) and entry > 0):
            continue
        risks, outs = evaluate_unit(e, entry, dirn, d0, r60_price, level, ext,
                                    keys, opens, highs, lows, closes, nbar, configs)
        meta["symbol"].append(sym)
        meta["year"].append(int(float(row["event_year"])))
        meta["period"].append(per_code[row["period"]])
        meta["level_group"].append(LEVEL_MAP.get(row["level_family"], 3))
        meta["entry_key"].append(keys[e]); meta["entry_price"].append(entry)
        meta["mask_fixed"].append(mf); meta["mask_wf"].append(mw)
        for si in range(4): risk_arrays[si].append(risks[si])
        for ci, v in enumerate(outs): outcomes[ci].append(v)
    return meta, risk_arrays, outcomes, tick_size


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=CM.OUT_ROOT / "futures")
    args = ap.parse_args()
    d = args.data_dir; t0 = time.time()
    configs = build_configs()
    fields = ["symbol", "config_id", "sl", "tp", "be", "hold", "cost_ticks",
              "signal", "split", "level_group", "n_trades", "win_rate",
              "expectancy_R", "expectancy_bps", "profit_factor", "max_drawdown_R"]
    # process symbols separately
    all_rows = {"NQ": [], "GC": []}
    level_rows = []
    for sym in ("NQ", "GC"):
        t1 = time.time()
        meta, risk_arrays, outcomes, tick_size = load_symbol_units(
            sym, d, configs, TICK_SIZE[sym])
        U = len(meta["entry_key"])
        print(f"[{sym}] L3 units={U} loaded+sim in {time.time()-t1:.1f}s", flush=True)
        if U == 0:
            continue
        order = sorted(range(U), key=lambda u: meta["entry_key"][u])
        labels = LABELS_NQ if sym == "NQ" else LABELS_GC
        signals = SIGNAL_NAMES_NQ if sym == "NQ" else SIGNAL_NAMES_GC
        nlab = len(labels); nsig = len(signals)
        overall = [[] for _ in range(nsig*nlab)]
        level_lists = [[] for _ in range(nsig*3*4)]
        for u in order:
            mode = 0
            pcode = meta["period"][u]; yr = meta["year"][u]
            lg = meta["level_group"][u]
            mf = meta["mask_fixed"][u]; mw = meta["mask_wf"][u]
            for bit in range(nsig):
                if mf & (1 << bit):
                    overall[bit*nlab + pcode].append(u)
                    level_lists[(bit*3 + pcode)*4 + lg].append(u)
                if sym == "NQ" and mw & (1 << bit) and 2022 <= yr <= 2026:
                    overall[bit*nlab + (3 + yr - 2022)].append(u)
                    overall[bit*nlab + 8].append(u)
        entry = meta["entry_price"]
        for ci, (slm, tpm, be, hold) in enumerate(configs):
            si = {"0.5": 0, "1.0": 1, "1.5": 2, "extreme": 3}[slm]
            risk = risk_arrays[si]; out = outcomes[ci]
            gR = [float("nan")]*U; gB = [float("nan")]*U
            cR = [0.0]*U; cB = [0.0]*U
            for u in range(U):
                o = out[u]; r = risk[u]
                if o == o and r == r and r > 0:
                    gR[u] = o/r; gB[u] = o/entry[u]*1e4
                    cR[u] = tick_size/r; cB[u] = tick_size/entry[u]*1e4
            for bit, sname in enumerate(signals):
                for li, lab in enumerate(labels):
                    st4 = calc_group_ticks(overall[bit*nlab + li], gR, gB, cR, cB)
                    for k, ct in enumerate(COSTS_TICKS):
                        row = {"symbol": sym, "config_id": ci, "sl": slm,
                               "tp": tpm, "be": "" if be is None else be,
                               "hold": hold, "cost_ticks": ct, "signal": sname,
                               "split": lab, "level_group": "", **st4[k]}
                        all_rows[sym].append(row)
                if sym == "NQ":
                    for li, lab in enumerate(("dev", "val", "legacy")):
                        for lg_i, lname in enumerate(LEVEL_NAMES):
                            st4 = calc_group_ticks(
                                level_lists[(bit*3 + li)*4 + lg_i], gR, gB, cR, cB)
                            for k, ct in enumerate(COSTS_TICKS):
                                level_rows.append({
                                    "symbol": sym, "config_id": ci, "sl": slm,
                                    "tp": tpm, "be": "" if be is None else be,
                                    "hold": hold, "cost_ticks": ct,
                                    "signal": sname, "split": lab,
                                    "level_group": lname, **st4[k]})
            if ci % 10 == 9:
                print(f"[{sym}] config {ci+1}/{len(configs)} elapsed={time.time()-t1:.1f}s",
                      flush=True)
    for sym, rows in all_rows.items():
        if rows:
            CM.write_csv(d / f"fut1_full_grid_{sym}.csv", rows, fieldnames=fields)
    if level_rows:
        CM.write_csv(d / "fut1_full_grid_NQ_level_family.csv", level_rows,
                     fieldnames=fields)
    # gate check NQ with 4-tick stress
    nq = all_rows.get("NQ", [])
    orow = {}
    for r in nq:
        orow[(r["config_id"], r["signal"], r["split"], r["cost_ticks"])] = r
    lrow = {}
    for r in level_rows:
        if abs(r["cost_ticks"] - 4.0) < 1e-9:
            lrow[(r["config_id"], r["signal"], r["split"], r["level_group"])] = r
    gate = []
    for ci, (slm, tpm, be, hold) in enumerate(configs):
        for sname in SIGNAL_NAMES_NQ:
            v = orow.get((ci, sname, "val", 4.0), {})
            l = orow.get((ci, sname, "legacy", 4.0), {})
            w = orow.get((ci, sname, "wf_pooled", 4.0), {})
            if not v or not l or not w:
                continue
            passes = (v["expectancy_R"] > 0 and l["expectancy_R"] > 0 and
                      w["expectancy_R"] > 0 and v["profit_factor"] > 1 and
                      l["profit_factor"] > 1 and w["profit_factor"] > 1 and
                      v["n_trades"] >= 100 and l["n_trades"] >= 50)
            if passes:
                pos_fam_val = sum(1 for lname in LEVEL_NAMES
                                  if (lrow.get((ci, sname, "val", lname), {}).get("expectancy_R", -1) > 0))
                pos_fam_leg = sum(1 for lname in LEVEL_NAMES
                                  if (lrow.get((ci, sname, "legacy", lname), {}).get("expectancy_R", -1) > 0))
                wf_pos = sum(1 for yy in range(2022, 2027)
                             if orow.get((ci, sname, f"wf{yy}", 4.0), {}).get("expectancy_R", -1) > 0)
                if pos_fam_val >= 3 and pos_fam_leg >= 3 and wf_pos >= 4:
                    gate.append((ci, slm, tpm, be, hold, sname, v, l, w,
                                 pos_fam_val, pos_fam_leg, wf_pos))
    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v): return ""
            if math.isinf(v): return "inf"
            return f"{v:.{nd}f}"
        return str(v)
    rep = [
        "# FUT-1 L3 — NQ primary economic/execution grid + GC recent mechanical check",
        "",
        f"- NQ 1m continuous (2016-2026, eval 2020-2026), GC 1m recent (2025-09..2026-10); 40 configs x signals x tick costs {COSTS_TICKS}; NQ tick .25=$5, GC .10=$10.",
        "- Full grid CSVs: `fut1_full_grid_NQ.csv`, `fut1_full_grid_GC.csv`, `fut1_full_grid_NQ_level_family.csv`.",
        "- Costs are round-trip ticks {2,3,4,6} * tick size (spread+slippage+commission proxy); no exact exchange/broker fee schedule in repo; vendor continuous futures roll adjustment unverified.",
        "",
        "## NQ economic gate (4-tick stress: val AND legacy AND WF pooled positive expectancy/PF>1; val n>=100 legacy n>=50; >=4/5 WF years; >=3/4 level families val & legacy)",
        "",
        f"- Passing gate combinations: **{len(gate)}** / {len(configs)*len(SIGNAL_NAMES_NQ)}",
        "",
    ]
    if gate:
        rep.append("| config | signal | val expR | val PF | val n | leg expR | leg PF | leg n | WF expR | WF PF | fam val/leg | WF+ |")
        rep.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for (ci, slm, tpm, be, hold, sn, v, l, w, pfv, pfl, wfp) in sorted(gate, key=lambda x: -x[6]["expectancy_R"])[:50]:
            rep.append(f"| {slm}/{tpm}/be{be}/h{hold} | {sn} | {fn(v['expectancy_R'])} | {fn(v['profit_factor'],2)} | {v['n_trades']} | {fn(l['expectancy_R'])} | {fn(l['profit_factor'],2)} | {l['n_trades']} | {fn(w['expectancy_R'])} | {fn(w['profit_factor'],2)} | {pfv}/4,{pfl}/4 | {wfp}/5 |")
    else:
        rep.append("- **No NQ combination passed the pre-registered 4-tick economic gate.**")
    # cost failure summary NQ & GC
    rep.extend(["", "## Cost sensitivity (positive-expectancy combinations)", "",
                "| symbol | tick cost | val positive | legacy positive | WF pooled positive | total combos |",
                "|---|---:|---:|---:|---:|---:|"])
    for sym in ("NQ", "GC"):
        rows = all_rows.get(sym, [])
        for ct in COSTS_TICKS:
            for split in ("val", "legacy", "wf_pooled"):
                if sym == "GC" and split == "wf_pooled":
                    continue
                ss = [r for r in rows if abs(r["cost_ticks"]-ct) < 1e-9 and r["split"] == split]
                pos = sum(1 for r in ss if r["expectancy_R"] > 0)
                rep.append(f"| {sym} | {ct} | {pos}/{len(ss)} |" if False else
                           f"| {sym} | {ct} | " + (f"{pos}/{len(ss)}" if split == "val" else "") +
                           (f" | {pos}/{len(ss)}" if split == "legacy" else "") +
                           (f" | {pos}/{len(ss)}" if split == "wf_pooled" else "") +
                           f" | {len(configs)*len(SIGNAL_NAMES_NQ if sym=='NQ' else SIGNAL_NAMES_GC)} |")
    # ref config snapshot NQ/GC
    ref = ("1.0", "rr2", None, 240)
    ci_ref = configs.index(ref)
    rep.extend(["", "## Reference config snapshot (SL1.0R60/TP RR2/noBE/hold240)", "",
                "| symbol | signal | split | cost ticks | n | exp R | exp bps | win | PF | maxDD R |",
                "|---|---|---|---:|---:|---:|---:|---:|---:|---:|"])
    for sym in ("NQ", "GC"):
        rows = all_rows.get(sym, [])
        sigs = SIGNAL_NAMES_NQ if sym == "NQ" else SIGNAL_NAMES_GC
        splits = ("dev", "val", "legacy", "wf_pooled") if sym == "NQ" else ("val", "legacy")
        for sname in sigs:
            for split in splits:
                for ct in (2.0, 3.0, 4.0, 6.0):
                    r = next((x for x in rows if x["config_id"] == ci_ref and
                              x["signal"] == sname and x["split"] == split and
                              abs(x["cost_ticks"]-ct) < 1e-9), None)
                    if r:
                        rep.append(f"| {sym} | {sname} | {split} | {ct} | {r['n_trades']} "
                                   f"| {fn(r['expectancy_R'])} | {fn(r['expectancy_bps'],2)} "
                                   f"| {fn(r['win_rate'],3)} | {fn(r['profit_factor'],2)} "
                                   f"| {fn(r['max_drawdown_R'],2)} |")
    # level family snapshot NQ val/legacy at cost4 reference config
    rep.extend(["", "## NQ level-family reference snapshot (cost 4 ticks)", "",
                "| level_family | signal | split | n | exp R | exp bps | win | PF |",
                "|---|---|---|---:|---:|---:|---:|---:|"])
    for r in level_rows:
        if r["config_id"] == ci_ref and abs(r["cost_ticks"]-4.0) < 1e-9 and \
           r["split"] in ("val", "legacy") and r["signal"] in ("CE2_ALL", "CE2_TOP20"):
            rep.append(f"| {r['level_group']} | {r['signal']} | {r['split']} | {r['n_trades']} "
                       f"| {fn(r['expectancy_R'])} | {fn(r['expectancy_bps'],2)} "
                       f"| {fn(r['win_rate'],3)} | {fn(r['profit_factor'],2)} |")
    rep.extend(["", "## Interpretation / limitations", "",
                "- NQ primary confirmatory: gate based on 4-tick round-trip stress, val/legacy/WF + level-family/year consistency; full grid reported in CSV.",
                "- GC has only 2025-09..2026-10 data and is a recent mechanical external check only (no model fit, no dev 2020-2023).",
                "- Continuous vendor futures series roll adjustment unverified; no historical bid/ask quotes; costs fixed tick scenarios, not exact exchange/broker fee schedule; no PnL/strategy claim beyond tested model.", ""])
    (d / "fut1_l3_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote FUT1 L3 report gate={len(gate)} elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
