#!/usr/bin/env python3
"""L3 Economic & Execution Test — aggregate full pre-registered grid.

Loads data/research/l3/l3_outcomes.pkl (gross price PnLs and metadata), applies
round-trip costs 0.0/0.8/1.2/2.0 pips, computes net expectancy (R/bps), win
rate, profit factor, max drawdown (R, chronological entry order), trade count
for all signals x 40 configs x costs x splits, per-pair and reference-config
level-family breakdowns; writes full-grid CSVs and report.
"""
from __future__ import annotations

import argparse
import csv
import math
import pickle
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

COSTS = [0.0, 0.8, 1.2, 2.0]
SIGNAL_NAMES = [
    "CE2_ALL", "CE2_TOP20", "CE2_TOP10", "CE2_P70", "CE2_P80",
    "PP2C_ALL", "PP2C_TOP20", "PP2C_TOP10", "PP2C_P70", "PP2C_P80",
]
LABELS_OVERALL = ["dev", "val", "legacy", "wf2022", "wf2023", "wf2024",
                  "wf2025", "wf2026", "wf_pooled"]
LABELS_PAIR = ["dev", "val", "legacy", "wf_pooled"]
LABELS_LEVEL = ["dev", "val", "legacy"]
LEVEL_NAMES = ["prev_day_close", "prev_week_close", "day_open",
               "session_highlow", "other"]
SL_NAMES = ["0.5", "1.0", "1.5", "extreme"]

FIELDS = ["config_id", "sl", "tp", "be", "hold", "cost_pips", "signal",
          "split", "pair", "level_group", "n_trades", "win_rate",
          "expectancy_R", "expectancy_bps", "profit_factor", "max_drawdown_R"]


def calc_group(idxs, gR, gB, cR, cB, pips_list=COSTS):
    """Return list of 4 stat dicts (one per cost) for one trade-index list."""
    n = [0, 0, 0, 0]
    sR = [0.0, 0.0, 0.0, 0.0]
    sB = [0.0, 0.0, 0.0, 0.0]
    wins = [0, 0, 0, 0]
    gp = [0.0, 0.0, 0.0, 0.0]
    gl = [0.0, 0.0, 0.0, 0.0]
    cum = [0.0, 0.0, 0.0, 0.0]
    peak = [0.0, 0.0, 0.0, 0.0]
    dd = [0.0, 0.0, 0.0, 0.0]
    p0, p1, p2, p3 = pips_list
    for u in idxs:
        gr = gR[u]
        if gr != gr:
            continue
        cr = cR[u]
        gb = gB[u]
        cb = cB[u]
        # cost 0
        rr = gr; bb = gb
        n[0] += 1; sR[0] += rr; sB[0] += bb
        if rr > 0:
            wins[0] += 1; gp[0] += rr
        elif rr < 0:
            gl[0] += rr
        cum[0] += rr
        if cum[0] > peak[0]:
            peak[0] = cum[0]
        d = peak[0] - cum[0]
        if d > dd[0]:
            dd[0] = d
        # cost 1
        rr = gr - p1 * cr; bb = gb - p1 * cb
        n[1] += 1; sR[1] += rr; sB[1] += bb
        if rr > 0:
            wins[1] += 1; gp[1] += rr
        elif rr < 0:
            gl[1] += rr
        cum[1] += rr
        if cum[1] > peak[1]:
            peak[1] = cum[1]
        d = peak[1] - cum[1]
        if d > dd[1]:
            dd[1] = d
        # cost 2
        rr = gr - p2 * cr; bb = gb - p2 * cb
        n[2] += 1; sR[2] += rr; sB[2] += bb
        if rr > 0:
            wins[2] += 1; gp[2] += rr
        elif rr < 0:
            gl[2] += rr
        cum[2] += rr
        if cum[2] > peak[2]:
            peak[2] = cum[2]
        d = peak[2] - cum[2]
        if d > dd[2]:
            dd[2] = d
        # cost 3
        rr = gr - p3 * cr; bb = gb - p3 * cb
        n[3] += 1; sR[3] += rr; sB[3] += bb
        if rr > 0:
            wins[3] += 1; gp[3] += rr
        elif rr < 0:
            gl[3] += rr
        cum[3] += rr
        if cum[3] > peak[3]:
            peak[3] = cum[3]
        d = peak[3] - cum[3]
        if d > dd[3]:
            dd[3] = d
    out = []
    for k in range(4):
        if n[k] == 0:
            out.append({"n_trades": 0, "win_rate": float("nan"),
                        "expectancy_R": float("nan"),
                        "expectancy_bps": float("nan"),
                        "profit_factor": float("nan"),
                        "max_drawdown_R": float("nan")})
        else:
            pf = gp[k] / (-gl[k]) if gl[k] < 0 else float("inf")
            out.append({
                "n_trades": n[k], "win_rate": wins[k] / n[k],
                "expectancy_R": sR[k] / n[k], "expectancy_bps": sB[k] / n[k],
                "profit_factor": pf, "max_drawdown_R": dd[k],
            })
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pickle", type=Path,
                    default=CM.OUT_ROOT / "l3/l3_outcomes.pkl")
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "l3")
    args = ap.parse_args()
    out_dir = args.out_dir; out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    with open(args.pickle, "rb") as f:
        obj = pickle.load(f)
    configs = obj["configs"]; meta = obj["meta"]
    risk_arrays = obj["risk_arrays"]; outcomes = obj["outcomes"]
    pair_names = obj["pair_names"]
    U = len(meta["entry_key"])
    print(f"loaded outcomes U={U} configs={len(configs)} pairs={len(pair_names)} "
          f"in {time.time()-t0:.1f}s", flush=True)
    pair_arr = meta["pair"]; year_arr = meta["year"]
    period_arr = meta["period"]; lvl_arr = meta["level_group"]
    emode_arr = meta["entry_mode"]; ekey_arr = meta["entry_key"]
    entry_arr = meta["entry_price"]
    mfix = meta["mask_fixed"]; mwf = meta["mask_wf"]
    sl_index = {"0.5": 0, "1.0": 1, "1.5": 2, "extreme": 3}
    pip_size = [0.01 if pair_names[pair_arr[u]].endswith("JPY") else 0.0001
                for u in range(U)]
    # chronological order by entry key (ties pair, mode)
    order = sorted(range(U), key=lambda u: (ekey_arr[u], pair_arr[u], emode_arr[u]))
    # index lists
    overall = [[] for _ in range(10 * 9)]
    pair_lists = [[] for _ in range(10 * 4 * len(pair_names))]
    level_lists = [[] for _ in range(10 * 3 * 5)]
    for u in order:
        mode = emode_arr[u]
        pcode = period_arr[u]
        pair = pair_arr[u]
        lg = lvl_arr[u]
        yr = year_arr[u]
        mf = mfix[u]; mw = mwf[u]
        base = mode * 5
        for bit in range(5):
            si = base + bit
            if mf & (1 << bit):
                overall[si * 9 + pcode].append(u)
                pair_lists[(si * 4 + pcode) * len(pair_names) + pair].append(u)
                level_lists[(si * 3 + pcode) * 5 + lg].append(u)
            if mw & (1 << bit) and 2022 <= yr <= 2026:
                wli = 3 + (yr - 2022)
                overall[si * 9 + wli].append(u)
                overall[si * 9 + 8].append(u)
                pair_lists[(si * 4 + 3) * len(pair_names) + pair].append(u)
    print(f"index lists built in {time.time()-t0:.1f}s", flush=True)
    # files
    f_over = open(out_dir / "l3_full_grid_overall.csv", "w", newline="",
                  encoding="utf-8")
    w_over = csv.DictWriter(f_over, fieldnames=FIELDS); w_over.writeheader()
    f_pair = open(out_dir / "l3_full_grid_per_pair.csv", "w", newline="",
                  encoding="utf-8")
    w_pair = csv.DictWriter(f_pair, fieldnames=FIELDS); w_pair.writeheader()
    f_lvl = open(out_dir / "l3_level_family_reference.csv", "w", newline="",
                 encoding="utf-8")
    w_lvl = csv.DictWriter(f_lvl, fieldnames=FIELDS); w_lvl.writeheader()
    ref_cfg = ("1.0", "rr2", None, 240)
    overall_rows_for_report = []
    gate_pair = {}
    # precompute arrays per config
    for ci, (slm, tpm, be, hold) in enumerate(configs):
        si = sl_index[slm]
        risk = risk_arrays[si]
        out = outcomes[ci]
        gR = [float("nan")] * U
        gB = [float("nan")] * U
        cR = [0.0] * U
        cB = [0.0] * U
        for u in range(U):
            o = out[u]; r = risk[u]
            if o == o and r == r and r > 0:
                gR[u] = o / r
                gB[u] = o / entry_arr[u] * 1e4
                cR[u] = pip_size[u] / r
                cB[u] = pip_size[u] / entry_arr[u] * 1e4
        # overall labels
        for si_idx, signame in enumerate(SIGNAL_NAMES):
            for li, lab in enumerate(LABELS_OVERALL):
                st4 = calc_group(overall[si_idx * 9 + li], gR, gB, cR, cB)
                for k, cost in enumerate(COSTS):
                    row = {
                        "config_id": ci, "sl": slm, "tp": tpm,
                        "be": "" if be is None else be, "hold": hold,
                        "cost_pips": cost, "signal": signame, "split": lab,
                        "pair": "", "level_group": "", **st4[k],
                    }
                    w_over.writerow(row)
                    if lab in ("dev", "val", "legacy", "wf_pooled"):
                        overall_rows_for_report.append(row)
        # per-pair (dev/val/legacy/wf_pooled)
        for si_idx, signame in enumerate(SIGNAL_NAMES):
            for pli, plab in enumerate(LABELS_PAIR):
                for pid, pname in enumerate(pair_names):
                    idxs = pair_lists[(si_idx * 4 + pli) * len(pair_names) + pid]
                    st4 = calc_group(idxs, gR, gB, cR, cB)
                    for k, cost in enumerate(COSTS):
                        row = {
                            "config_id": ci, "sl": slm, "tp": tpm,
                            "be": "" if be is None else be, "hold": hold,
                            "cost_pips": cost, "signal": signame,
                            "split": plab, "pair": pname,
                            "level_group": "", **st4[k],
                        }
                        w_pair.writerow(row)
                        if plab == "val" and abs(cost - 2.0) < 1e-9:
                            gate_pair[(ci, signame, pname)] = st4[k]
        # level-family reference config only
        if (slm, tpm, be, hold) == ref_cfg:
            for si_idx, signame in enumerate(SIGNAL_NAMES):
                for li, lab in enumerate(LABELS_LEVEL):
                    for lg, lname in enumerate(LEVEL_NAMES):
                        idxs = level_lists[(si_idx * 3 + li) * 5 + lg]
                        st4 = calc_group(idxs, gR, gB, cR, cB)
                        for k, cost in enumerate(COSTS):
                            row = {
                                "config_id": ci, "sl": slm, "tp": tpm,
                                "be": "" if be is None else be, "hold": hold,
                                "cost_pips": cost, "signal": signame,
                                "split": lab, "pair": "",
                                "level_group": lname, **st4[k],
                            }
                            w_lvl.writerow(row)
        print(f"[config {ci+1}/{len(configs)}] {slm}/{tpm}/be{be}/h{hold} "
              f"elapsed={time.time()-t0:.1f}s", flush=True)
    f_over.close(); f_pair.close(); f_lvl.close()
    # ---- gate evaluation and report ----
    # map overall rows keyed
    orow = {}
    for r in overall_rows_for_report:
        orow[(r["config_id"], r["signal"], r["split"], round(r["cost_pips"], 1))] = r
    def num(v, nd=4):
        if v is None:
            return ""
        if isinstance(v, float):
            if math.isnan(v):
                return ""
            if math.isinf(v):
                return "inf"
            return f"{v:.{nd}f}"
        return str(v)
    gate_candidates = []
    for ci, (slm, tpm, be, hold) in enumerate(configs):
        for signame in SIGNAL_NAMES:
            v = orow.get((ci, signame, "val", 2.0), {})
            l = orow.get((ci, signame, "legacy", 2.0), {})
            w = orow.get((ci, signame, "wf_pooled", 2.0), {})
            if not v or not l or not w:
                continue
            n_val = v["n_trades"]; n_leg = l["n_trades"]
            passes = (
                v["expectancy_R"] > 0 and l["expectancy_R"] > 0 and
                w["expectancy_R"] > 0 and
                v["profit_factor"] > 1 and l["profit_factor"] > 1 and
                w["profit_factor"] > 1 and n_val >= 100 and n_leg >= 50
            )
            if passes:
                pos_pairs = 0
                for pname in pair_names:
                    pr = gate_pair.get((ci, signame, pname))
                    if pr and pr["n_trades"] > 0 and pr["expectancy_R"] > 0:
                        pos_pairs += 1
                wf_pos_years = 0
                for yy in range(2022, 2027):
                    mr = orow.get((ci, signame, f"wf{yy}", 2.0))
                    if mr and mr["n_trades"] > 0 and mr["expectancy_R"] > 0:
                        wf_pos_years += 1
                if pos_pairs >= 5 and wf_pos_years >= 4:
                    gate_candidates.append((ci, slm, tpm, be, hold, signame,
                                            v, l, w, pos_pairs, wf_pos_years))
    # report
    rep = [
        "# L3 Economic & Execution Test — pre-registered full grid report",
        "",
        f"- Trade units={U}; configs={len(configs)} (36 factorial +4 reference sensitivity); signals=10; costs={COSTS} pips round-trip.",
        "- Full grid CSVs: `l3_full_grid_overall.csv` (all configs x signals x costs x dev/val/legacy/WF years/WF pooled), `l3_full_grid_per_pair.csv` (per pair across all combinations), `l3_level_family_reference.csv` (level-family check at reference config SL1.0/RR2/no-BE/hold240).",
        "- Metrics: net expectancy R and bps, win rate (net R>0), profit factor (net R), max drawdown R (trade sequence ordered by entry key), trade count; costs applied round-trip pips subtracted from gross price PnL.",
        "",
        "## Economic gate check (2.0 pips stress: val AND 2026 legacy AND WF pooled positive expectancy/PF>1; val n>=100, legacy n>=50; >=5/7 pairs positive val; >=4/5 WF years positive)",
        "",
        f"- Passing pre-registered gate combinations: **{len(gate_candidates)}** / {len(configs)*10}",
        "",
    ]
    if gate_candidates:
        rep.append("| config | signal | val exp R | val PF | val n | legacy exp R | legacy PF | legacy n | WF exp R | WF PF | +pairs | +WF yrs |")
        rep.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
        for (ci, slm, tpm, be, hold, signame, v, l, w, pp, wy) in sorted(
                gate_candidates, key=lambda x: -x[6]["expectancy_R"])[:50]:
            rep.append(f"| {slm}/{tpm}/be{be}/h{hold} | {signame} | {num(v['expectancy_R'])} | {num(v['profit_factor'],2)} | {v['n_trades']} | {num(l['expectancy_R'])} | {num(l['profit_factor'],2)} | {l['n_trades']} | {num(w['expectancy_R'])} | {num(w['profit_factor'],2)} | {pp}/7 | {wy}/5 |")
    else:
        rep.append("- **No combination passed the pre-registered Level 3 economic gate.** All results should be treated as reject/inconclusive for strategy promotion.")
    # summary: primary cost 1.2 and stress 2.0 reference config table
    rep.extend([
        "",
        "## Reference execution config snapshot (SL1.0R60, TP RR2, BE none, hold240)",
        "",
        "| signal | split | cost | n | exp R | exp bps | win | PF | maxDD R |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ])
    ref_ci = configs.index(ref_cfg)
    for signame in SIGNAL_NAMES:
        for split in ("dev", "val", "legacy", "wf_pooled"):
            for cost in (0.0, 1.2, 2.0):
                r = orow.get((ref_ci, signame, split, cost))
                if r:
                    rep.append(f"| {signame} | {split} | {cost} | {r['n_trades']} "
                               f"| {num(r['expectancy_R'])} | {num(r['expectancy_bps'],2)} "
                               f"| {num(r['win_rate'],3)} | {num(r['profit_factor'],2)} "
                               f"| {num(r['max_drawdown_R'],2)} |")
    # gross vs cost summary at reference config val/legacy for ALL/TOP20 signals
    rep.extend([
        "",
        "## Level-family reference-config snapshot (val, cost 2.0 pips, CE2_ALL / PP2C_ALL)",
        "",
        "| level group | signal | split | n | exp R | exp bps | win | PF | maxDD R |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ])
    # load level CSV
    with open(out_dir / "l3_level_family_reference.csv", newline="",
              encoding="utf-8") as f:
        rr = csv.DictReader(f)
        for r in rr:
            if r["split"] in ("val",) and abs(float(r["cost_pips"]) - 2.0) < 1e-9 \
               and r["signal"] in ("CE2_ALL", "CE2_TOP20", "PP2C_ALL", "PP2C_TOP20"):
                rep.append(f"| {r['level_group']} | {r['signal']} | {r['split']} "
                           f"| {r['n_trades']} | {num(float(r['expectancy_R']))} "
                           f"| {num(float(r['expectancy_bps']),2)} "
                           f"| {num(float(r['win_rate']),3)} "
                           f"| {num(float(r['profit_factor']),2)} "
                           f"| {num(float(r['max_drawdown_R']),2)} |")
    rep.extend([
        "",
        "## Interpretation / limitations",
        "",
        "- This is a pre-registered, honest full-grid economic/execution test; all combinations (including losers) are in the CSVs. Dev 2020-2023 is fit/threshold-selection (in-sample dev) only; val 2024-2025 and 2026 legacy and WF are the out-of-sample checks.",
        "- Execution approximations: M1 bars, next-open entry, conservative intrabar stop-first, no positive gap fills, BE applied next bar, rollover 17:00-18:59 entries excluded/forced exit, fixed round-trip costs in pips; no live order book/slippage distribution/capacity; no PnL claim beyond this model.",
        "- Overlapping trades/events and pair-day dependence are not adjusted here; full grid is descriptive economic evaluation of pre-registered rules, not a significance-tested strategy discovery.",
        "",
    ])
    (out_dir / "l3_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote L3 report elapsed={time.time()-t0:.1f}s gate_passing={len(gate_candidates)}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
