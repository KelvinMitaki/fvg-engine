#!/usr/bin/env python3
"""L3 Economic & Execution Test — simulate pre-registered trade grid.

Reads frozen signals (l3_signals.csv.gz) and FX7 M1 bars read-only; simulates
40 pre-registered execution configs (36 factorial + 4 reference sensitivity)
for immediate CE-2 and snapshot30 PP-2C trade units. Saves trade metadata and
gross price PnL arrays to data/research/l3/l3_outcomes.pkl for l3_analyze.py.
Costs, statistics and grid reporting are applied in l3_analyze.py.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import math
import pickle
import sys
import time
from array import array
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

# config tuple: (sl_mode, tp_mode, be_mult, hold)
# sl_mode: "0.5","1.0","1.5","extreme"; tp_mode: "rr1.5","rr2","rr3","level","1r60"
PRIMARY_SLS = ["0.5", "1.0", "1.5"]
RR_TPS = [("rr1.5", 1.5), ("rr2", 2.0), ("rr3", 3.0)]
HOLDS = [120, 240]


def build_configs():
    cfgs = []
    for sl in PRIMARY_SLS:
        for tp, _rr in RR_TPS:
            for be in (None, 1.0):
                for hold in HOLDS:
                    cfgs.append((sl, tp, be, hold))
    # 4 reference sensitivity configs (ref = sl1.0, rr2, none, 240)
    cfgs.append(("extreme", "rr2", None, 240))
    cfgs.append(("1.0", "level", None, 240))
    cfgs.append(("1.0", "1r60", None, 240))
    cfgs.append(("1.0", "rr2", 1.5, 240))
    return cfgs


def level_group(lt: str) -> int:
    if lt == "prev_day_close":
        return 0
    if lt == "prev_week_close":
        return 1
    if lt == "day_open":
        return 2
    if lt in ("asia_high", "asia_low", "london_high", "london_low",
              "ny_high", "ny_low"):
        return 3
    return 4


def load_signals(path):
    by_pair = {}
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            pair = row["pair"]
            by_pair.setdefault(pair, []).append((
                int(row["event_key"]), row["level_type"], row["period"],
                int(row["year"]), int(float(row["side"])),
                float(row["log_r60"]), float(row["depth_r60"]),
                int(float(row["valid_8e"])), int(float(row["pp2c_elig"])),
                int(row["mask_ce2_fixed"]), int(row["mask_ce2_wf"]),
                int(row["mask_pp2c_fixed"]), int(row["mask_pp2c_wf"]),
            ))
    return by_pair


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--signals", type=Path,
                    default=CM.OUT_ROOT / "l3/l3_signals.csv.gz")
    ap.add_argument("--out", type=Path,
                    default=CM.OUT_ROOT / "l3/l3_outcomes.pkl")
    ap.add_argument("--symbols", default="")
    args = ap.parse_args()
    t0 = time.time()
    configs = build_configs()
    print(f"configs={len(configs)}", flush=True)
    sig_by_pair = load_signals(args.signals)
    syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()] or \
        sorted(sig_by_pair.keys())
    pair_names = sorted(sig_by_pair.keys())
    pidx = {p: i for i, p in enumerate(pair_names)}
    # unit metadata arrays
    M = {
        "pair": array("b"), "year": array("h"), "period": array("b"),
        "level_group": array("b"), "entry_mode": array("b"),
        "entry_key": array("q"), "entry_price": array("d"),
        "mask_fixed": bytearray(), "mask_wf": bytearray(),
    }
    risk_arrays = [array("d") for _ in range(4)]
    outcomes = [array("d") for _ in configs]
    # configs mapping helpers
    sl_index = {"0.5": 0, "1.0": 1, "1.5": 2, "extreme": 3}
    period_code = {"dev": 0, "val": 1, "legacy": 2}
    sl_ratio = {"0.5": 0.5, "1.0": 1.0, "1.5": 1.5}

    def evaluate_unit(e, entry, dirn, d0, r60_price, level_price, extreme_price,
                      i, keys, opens, highs, lows, closes, n):
        """Return (risk4, [40 gross price pnls or nan]) for one unit."""
        jmax = min(240, n - e)
        if jmax <= 0:
            return [float("nan")] * 4, [float("nan")] * len(configs)
        # path arrays
        cfav = [0.0] * jmax
        cadv = [0.0] * jmax
        raw_adv = [0.0] * jmax
        mfav = 0.0; madv = 0.0
        for j in range(jmax):
            bi = e + j
            hi = highs[bi]; lo = lows[bi]
            if dirn == 1:
                fv = hi - entry; ad = entry - lo
            else:
                fv = entry - lo; ad = hi - entry
            if fv > mfav: mfav = fv
            if ad > madv: madv = ad
            cfav[j] = mfav; cadv[j] = madv
            raw_adv[j] = ad
        # next index >= j with raw_adv >= 0
        next_adv0 = [jmax] * (jmax + 1)
        nxt = jmax
        for j in range(jmax - 1, -1, -1):
            if raw_adv[j] >= 0.0:
                nxt = j
            next_adv0[j] = nxt
        # rollover / gap handling
        roll_j = None; gap_j = None
        for j in range(1, jmax):
            if roll_j is None and ((keys[e + j] % 1440) >= 1020 and
                                   (keys[e + j] % 1440) <= 1139):
                roll_j = j
            if gap_j is None and keys[e + j] - keys[e + j - 1] > 240:
                gap_j = j
            if roll_j is not None and gap_j is not None:
                break
        hold_info = {}
        for H0 in (120, 240):
            if roll_j is not None and roll_j <= H0:
                if gap_j is not None and gap_j < roll_j:
                    hold_info[H0] = (False, 0, 0.0)
                else:
                    hold_info[H0] = (True, roll_j, opens[e + roll_j])
            else:
                if e + H0 - 1 >= n or (gap_j is not None and gap_j < H0):
                    hold_info[H0] = (False, 0, 0.0)
                else:
                    hold_info[H0] = (True, H0, closes[e + H0 - 1])
        # SL data for 4 modes
        risks = [float("nan")] * 4
        t_sls = [jmax] * 4
        stop_px = [0.0] * 4
        # mode 0..2 ratios
        for si, name in enumerate(("0.5", "1.0", "1.5")):
            rk = sl_ratio[name] * r60_price
            risks[si] = rk
            stop_px[si] = entry - dirn * rk
            t_sls[si] = bisect.bisect_left(cadv, rk)
        # extreme: adverse penetration extreme plus 0.1R buffer,
        # stop beyond extreme in d0 direction
        stop_ext = extreme_price + d0 * 0.1 * r60_price
        rk_ext = dirn * (entry - stop_ext)
        if rk_ext > 0 and math.isfinite(rk_ext):
            risks[3] = rk_ext
            stop_px[3] = stop_ext
            t_sls[3] = bisect.bisect_left(cadv, rk_ext)
        # TP data [sl_idx][tp_mode] -> (valid, tp_dist, t_tp, tp_price)
        tp_modes = ["rr1.5", "rr2", "rr3", "level", "1r60"]
        rr_val = {"rr1.5": 1.5, "rr2": 2.0, "rr3": 3.0}
        tp_data = {}
        for si in range(4):
            rk = risks[si]
            if not (rk > 0 and math.isfinite(rk)):
                for tpm in tp_modes:
                    tp_data[(si, tpm)] = None
                continue
            for tpm in tp_modes:
                if tpm in rr_val:
                    d = rr_val[tpm] * rk
                elif tpm == "level":
                    d = dirn * (level_price - entry)
                else:
                    d = r60_price
                if not (d > 0 and math.isfinite(d)):
                    tp_data[(si, tpm)] = None
                else:
                    t = bisect.bisect_left(cfav, d)
                    tp_data[(si, tpm)] = (d, t, entry + dirn * d)
        # BE data per sl/be
        be_data = {}
        for si in range(4):
            rk = risks[si]
            for be in (1.0, 1.5):
                if not (rk > 0 and math.isfinite(rk)):
                    be_data[(si, be)] = (jmax, jmax)
                    continue
                tbe = bisect.bisect_left(cfav, be * rk)
                if tbe < jmax:
                    tb = next_adv0[tbe + 1] if tbe + 1 <= jmax else jmax
                else:
                    tb = jmax
                be_data[(si, be)] = (tbe, tb)
        res = [float("nan")] * len(configs)
        inf = 10 ** 9
        for ci, (slm, tpm, be, hold) in enumerate(configs):
            si = sl_index[slm]
            rk = risks[si]
            if not (rk > 0 and math.isfinite(rk)):
                continue
            hvalid, eff, time_exit_px = hold_info[hold]
            if not hvalid:
                continue
            tpd = tp_data[(si, tpm)]
            if tpd is None:
                continue
            tpd_dist, t_tp, tp_price = tpd
            t_sl = t_sls[si]
            t_tp_eff = t_tp if t_tp < eff else inf
            if be is None:
                stop_t = t_sl if t_sl < eff else inf
                if stop_t <= t_tp_eff and stop_t < inf:
                    bi = e + stop_t; opx = opens[bi]
                    if dirn == 1:
                        fill = opx if opx < stop_px[si] else stop_px[si]
                    else:
                        fill = opx if opx > stop_px[si] else stop_px[si]
                    gross = dirn * (fill - entry)
                elif t_tp_eff < inf:
                    gross = tpd_dist
                else:
                    gross = dirn * (time_exit_px - entry)
                res[ci] = gross
            else:
                tbe, tb = be_data[(si, be)]
                stop_t = inf; stop_kind = 0
                if t_sl < eff and (tbe >= eff or t_sl <= tbe):
                    stop_t = t_sl; stop_kind = 1
                if tbe < eff and tb < eff:
                    if tb < stop_t:
                        stop_t = tb; stop_kind = 2
                if stop_t <= t_tp_eff and stop_t < inf:
                    bi = e + stop_t; opx = opens[bi]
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
                    gross = dirn * (fill - entry)
                elif t_tp_eff < inf:
                    gross = tpd_dist
                else:
                    gross = dirn * (time_exit_px - entry)
                res[ci] = gross
        return risks, res

    for sym in sorted(syms):
        tp = time.time()
        rows = sig_by_pair.get(sym, [])
        if not rows:
            continue
        path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
        bars = CM.load_intraday_bars(path)
        keys = []; opens = []; highs = []; lows = []; closes = []
        dc = {}; prev_key = None
        for day, minute, o, h, l, c, vol in bars:
            do = dc.get(day)
            if do is None:
                do = date(day // 10000, (day // 100) % 100, day % 100).toordinal()
                dc[day] = do
            k = do * 1440 + minute
            if prev_key is not None and k <= prev_key:
                continue
            prev_key = k
            keys.append(k); opens.append(o); highs.append(h)
            lows.append(l); closes.append(c)
        del bars
        n = len(keys)
        pid = pidx[sym]
        n_units_before = len(M["entry_key"])
        for row in rows:
            (evkey, ltype, period, yr, d0, log_r60, depth_r60,
             valid8e, pp2elig, mcf, mcw, mpf, mpw) = row
            i = bisect.bisect_left(keys, evkey)
            if i >= n or keys[i] != evkey:
                continue
            p0 = closes[i]
            if not (p0 > 0):
                continue
            r60_bps = math.exp(log_r60)
            r60_price = r60_bps / 1e4 * p0
            depth_bps = depth_r60 * r60_bps
            level_price = p0 * (1.0 - d0 * depth_bps / 1e4)
            if not (r60_price > 0 and math.isfinite(level_price)):
                continue
            dirn = -d0
            per_code = period_code.get(period, -1)
            if per_code < 0:
                continue
            lg = level_group(ltype)
            # immediate CE-2 unit
            if valid8e == 1:
                e = i + 1
                if e < n and keys[e] == evkey + 1:
                    m_e = keys[e] % 1440
                    if not (1020 <= m_e <= 1139):
                        entry = opens[e]
                        ext = highs[i] if d0 > 0 else lows[i]
                        risks, outs = evaluate_unit(
                            e, entry, dirn, d0, r60_price, level_price, ext,
                            i, keys, opens, highs, lows, closes, n)
                        M["pair"].append(pid); M["year"].append(yr)
                        M["period"].append(per_code); M["level_group"].append(lg)
                        M["entry_mode"].append(0); M["entry_key"].append(keys[e])
                        M["entry_price"].append(entry)
                        M["mask_fixed"].append(mcf); M["mask_wf"].append(mcw)
                        for si in range(4):
                            risk_arrays[si].append(risks[si])
                        for ci, v in enumerate(outs):
                            outcomes[ci].append(v)
            # snapshot30 PP-2C unit
            if pp2elig == 1:
                e = i + 31
                if e < n and (e - 30) >= 0:
                    # require bars i..i+31 exist contiguously? use indices;
                    # keys may have gaps; check i+31 < n.
                    m_e = keys[e] % 1440
                    if not (1020 <= m_e <= 1139):
                        # snapshot extreme over event bar through snapshot bar
                        if d0 > 0:
                            ext = max(highs[i:i + 31])
                        else:
                            ext = min(lows[i:i + 31])
                        entry = opens[e]
                        risks, outs = evaluate_unit(
                            e, entry, dirn, d0, r60_price, level_price, ext,
                            i, keys, opens, highs, lows, closes, n)
                        M["pair"].append(pid); M["year"].append(yr)
                        M["period"].append(per_code); M["level_group"].append(lg)
                        M["entry_mode"].append(1); M["entry_key"].append(keys[e])
                        M["entry_price"].append(entry)
                        M["mask_fixed"].append(mpf); M["mask_wf"].append(mpw)
                        for si in range(4):
                            risk_arrays[si].append(risks[si])
                        for ci, v in enumerate(outs):
                            outcomes[ci].append(v)
        print(f"[{sym}] units={len(M['entry_key'])-n_units_before} "
              f"elapsed={time.time()-tp:.1f}s total_units={len(M['entry_key'])} "
              f"elapsed_total={time.time()-t0:.1f}s", flush=True)
        del keys, opens, highs, lows, closes
    # save
    obj = {
        "configs": configs,
        "pair_names": pair_names,
        "meta": {
            "pair": np_bytes(M["pair"]), "year": M["year"],
            "period": M["period"], "level_group": M["level_group"],
            "entry_mode": M["entry_mode"], "entry_key": M["entry_key"],
            "entry_price": M["entry_price"], "mask_fixed": M["mask_fixed"],
            "mask_wf": M["mask_wf"],
        },
        "risk_arrays": risk_arrays,
        "outcomes": outcomes,
    }
    # convert arrays for pickle already picklable; np_bytes helper trivial
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with open(args.out, "wb") as f:
        pickle.dump(obj, f, protocol=4)
    print(f"Wrote {args.out} units={len(M['entry_key'])} configs={len(configs)} "
          f"elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


def np_bytes(a):
    return a


if __name__ == "__main__":
    raise SystemExit(main())
