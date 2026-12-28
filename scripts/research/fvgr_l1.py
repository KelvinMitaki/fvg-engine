#!/usr/bin/env python3
"""FVG-R1 Level 1 — objective D1/H4/H1 FVG respect vs matched controls.

Builds NY-aligned H1/H4/D1 bars from FX7 M1 (2020-2026), detects standard
3-candle FVGs, finds first M1 tap after c3 confirmation, measures respect/fail
and MFE/MAE at 60m/240m/EOD, and builds matched non-FVG virtual controls
(same pair, split, NY hour, R60 quintile, exact relative width, non-FVG
exclusion). Writes events, matched controls, L1 comparison tables and report
under data/research/fvg_respect/.

Pre-registration: research/fvg_respect/2026-12-28-FVG-R1-protocol.md.
"""
from __future__ import annotations

import argparse
import bisect
import csv
import gzip
import json
import math
import random
import statistics
import sys
import time
from array import array
from collections import defaultdict, deque
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/research/fvg_respect"
FX_SYMS = CM.FX_SYMBOLS
TF_MIN = {"H1": 60, "H4": 240, "D1": 1440}
TF_MINCOUNT = {"H1": 50, "H4": 200, "D1": 600}
TF_ORDER = ["D1", "H4", "H1"]
HORIZONS = [60, 240, "eod"]
SPLITS_DEF = [
    ("dev", date(2020, 1, 1).toordinal(), date(2023, 12, 31).toordinal()),
    ("val", date(2024, 1, 1).toordinal(), date(2025, 12, 31).toordinal()),
    ("legacy", date(2026, 1, 1).toordinal(), date(2026, 12, 24).toordinal()),
]
H1_SPLIT = ("2025H1", date(2025, 1, 1).toordinal(), date(2025, 6, 30).toordinal())
_NY_PARSE_CACHE = {}


def ny_key(s):
    """Parse 'YYYY.MM.DD HH:MM:SS' NY timestamp -> (key, minute_key)."""
    d = s[:10]
    do = _NY_PARSE_CACHE.get(d)
    if do is None:
        do = date(int(d[0:4]), int(d[5:7]), int(d[8:10])).toordinal()
        _NY_PARSE_CACHE[d] = do
    hh = int(s[11:13]); mm = int(s[14:16])
    return do * 1440 + hh * 60 + mm


def split_of_key(k):
    do = k // 1440
    for name, lo, hi in SPLITS_DEF:
        if lo <= do <= hi:
            return name
    return None


def session_of_key(k):
    m = k % 1440
    h = m // 60
    if m >= 1020 or m < 60:
        return "asian"
    if h == 1:
        return "prelondon"
    if 2 <= h < 5:
        return "london"
    if 5 <= h < 7:
        return "lunch"
    if 7 <= h < 11:
        return "ny"
    if 11 <= h < 13:
        return "late_london"
    return "other"


def load_pair_m1(sym):
    path = CM.BARS_DIR / f"m1_bars_{sym}_M1.csv"
    keys = array("q"); highs = array("d"); lows = array("d"); closes = array("d")
    h1 = {}; h4 = {}; d1 = {}
    with path.open(newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            k = ny_key(row["time_ny"])
            o = float(row["open"]); h = float(row["high"])
            l = float(row["low"]); c = float(row["close"])
            keys.append(k); highs.append(h); lows.append(l); closes.append(c)
            do = k // 1440; mod = k % 1440
            k1 = do * 1440 + (mod // 60) * 60
            k4 = do * 1440 + (mod // 240) * 240
            kd = do * 1440
            b = h1.get(k1)
            if b is None:
                h1[k1] = [o, h, l, c, 1]
            else:
                if h > b[1]: b[1] = h
                if l < b[2]: b[2] = l
                b[3] = c; b[4] += 1
            b = h4.get(k4)
            if b is None:
                h4[k4] = [o, h, l, c, 1]
            else:
                if h > b[1]: b[1] = h
                if l < b[2]: b[2] = l
                b[3] = c; b[4] += 1
            b = d1.get(kd)
            if b is None:
                d1[kd] = [o, h, l, c, 1]
            else:
                if h > b[1]: b[1] = h
                if l < b[2]: b[2] = l
                b[3] = c; b[4] += 1
    bars = {}
    for tf, dct, per in (("H1", h1, 60), ("H4", h4, 240), ("D1", d1, 1440)):
        minc = TF_MINCOUNT[tf]
        arr = []
        for k in sorted(dct):
            o, h, l, c, cnt = dct[k]
            if cnt >= minc:
                arr.append((k, k + per, o, h, l, c))
        bars[tf] = arr
    return keys, highs, lows, closes, bars


def detect_zones(tf, bars, period):
    zones = []
    for i in range(2, len(bars)):
        if tf != "D1":
            if (bars[i][0] - bars[i - 1][0] != period or
                    bars[i - 1][0] - bars[i - 2][0] != period):
                continue
        c1 = bars[i - 2]; c3 = bars[i]
        if c3[4] > c1[3]:
            direction = 1; top = c3[4]; bottom = c1[3]
        elif c3[3] < c1[4]:
            direction = -1; top = c1[4]; bottom = c3[3]
        else:
            continue
        if top <= bottom:
            continue
        zones.append({
            "zone_i": i, "dir": direction, "top": top, "bottom": bottom,
            "confirm_key": c3[1], "form_open": c1[2], "form_close": c3[5],
            "tf": tf,
        })
    return zones


class BlockSearch:
    def __init__(self, lows, highs, block=256):
        self.lows = lows; self.highs = highs
        n = len(lows); self.n = n; B = block; self.B = B
        nb = (n + B - 1) // B; self.nb = nb
        bmin = [float("inf")] * nb; bmax = [float("-inf")] * nb
        for i in range(n):
            b = i // B
            if lows[i] < bmin[b]: bmin[b] = lows[i]
            if highs[i] > bmax[b]: bmax[b] = highs[i]
        size = 1
        while size < nb:
            size <<= 1
        self.size = size
        tmin = [float("inf")] * (2 * size)
        tmax = [float("-inf")] * (2 * size)
        for b in range(nb):
            tmin[size + b] = bmin[b]
            tmax[size + b] = bmax[b]
        for k in range(size - 1, 0, -1):
            tmin[k] = min(tmin[2 * k], tmin[2 * k + 1])
            tmax[k] = max(tmax[2 * k], tmax[2 * k + 1])
        self.tmin = tmin; self.tmax = tmax

    def _find_block(self, ql, thr, mode):
        tree = self.tmin if mode == "min" else self.tmax
        nb = self.nb; size = self.size

        def rec(node, nl, nr):
            if nr <= ql or nl >= nb:
                return -1
            if mode == "min":
                if tree[node] >= thr:
                    return -1
            else:
                if tree[node] <= thr:
                    return -1
            if nr - nl == 1:
                return nl
            mid = (nl + nr) // 2
            res = rec(node * 2, nl, mid)
            if res != -1:
                return res
            return rec(node * 2 + 1, mid, nr)
        return rec(1, 0, size)

    def first_low_lt(self, start, thr):
        n = self.n
        if start >= n:
            return -1
        end = min(n, (start // self.B + 1) * self.B)
        lo = self.lows
        for i in range(start, end):
            if lo[i] < thr:
                return i
        b = start // self.B + 1
        if b >= self.nb:
            return -1
        bb = self._find_block(b, thr, "min")
        if bb < 0:
            return -1
        for i in range(bb * self.B, min(n, (bb + 1) * self.B)):
            if lo[i] < thr:
                return i
        return -1

    def first_high_gt(self, start, thr):
        n = self.n
        if start >= n:
            return -1
        end = min(n, (start // self.B + 1) * self.B)
        hi = self.highs
        for i in range(start, end):
            if hi[i] > thr:
                return i
        b = start // self.B + 1
        if b >= self.nb:
            return -1
        bb = self._find_block(b, thr, "max")
        if bb < 0:
            return -1
        for i in range(bb * self.B, min(n, (bb + 1) * self.B)):
            if hi[i] > thr:
                return i
        return -1


def compute_r60(highs, lows, closes):
    n = len(closes)
    out = array("d", [float("nan")]) * n
    maxdq = deque(); mindq = deque()
    for t in range(n):
        while maxdq and highs[maxdq[-1]] <= highs[t]:
            maxdq.pop()
        maxdq.append(t)
        while mindq and lows[mindq[-1]] >= lows[t]:
            mindq.pop()
        mindq.append(t)
        while maxdq and maxdq[0] < t - 59:
            maxdq.popleft()
        while mindq and mindq[0] < t - 59:
            mindq.popleft()
        if t >= 59:
            v = (highs[maxdq[0]] - lows[mindq[0]]) / closes[t] * 1e4
            out[t] = v if v > 0.5 else 0.5
    return out


def quantile_cut(sorted_v, q):
    n = len(sorted_v)
    if n == 0:
        return float("nan")
    pos = q * (n - 1)
    lo = int(math.floor(pos)); hi = int(math.ceil(pos))
    if lo == hi:
        return sorted_v[lo]
    f = pos - lo
    return sorted_v[lo] * (1 - f) + sorted_v[hi] * f


def build_gap_pref(keys):
    n = len(keys)
    pref = array("i", [0]) * n
    acc = 0
    for j in range(1, n):
        if keys[j] - keys[j - 1] > 240:
            acc += 1
        pref[j] = acc
    return pref


def path_ok(t, h, pref, n):
    j = t + h
    return j < n and pref[j] - pref[t] == 0


def eod_end_idx(keys, t):
    day = keys[t] // 1440
    return bisect.bisect_right(keys, day * 1440 + 1439) - 1


def compute_outcomes(t, ref, far, direction, keys, highs, lows, closes, pref, n):
    out = {}
    # validity already checked for event/control candidates
    beyond0 = (closes[t] < far) if direction == 1 else (closes[t] > far)
    for h in (60, 240):
        ok = path_ok(t, h, pref, n)
        if not ok:
            out[f"respected_{h}"] = None
            out[f"mfe_{h}_bps"] = None
            out[f"mae_{h}_bps"] = None
            continue
        resp = 1
        if beyond0:
            resp = 0
        else:
            for j in range(t + 1, t + h + 1):
                c = closes[j]
                if (c < far) if direction == 1 else (c > far):
                    resp = 0; break
            if resp == 1 and beyond0:
                resp = 0
        # respect should be 0 if beyond0 regardless; above handles
        if beyond0:
            resp = 0
        mfe = 0.0; mae = 0.0
        for j in range(t + 1, t + h + 1):
            fav = highs[j] if direction == 1 else lows[j]
            adv = lows[j] if direction == 1 else highs[j]
            v = direction * (fav - ref) / ref * 1e4
            if v > mfe: mfe = v
            a = -direction * (adv - ref) / ref * 1e4
            if a > mae: mae = a
        out[f"respected_{h}"] = resp
        out[f"mfe_{h}_bps"] = mfe
        out[f"mae_{h}_bps"] = mae
    e = eod_end_idx(keys, t)
    ok_e = e > t and pref[e] - pref[t] == 0
    if not ok_e:
        out["respected_eod"] = None; out["mfe_eod_bps"] = None
        out["mae_eod_bps"] = None; out["eod_min"] = None
    else:
        resp = 0 if beyond0 else 1
        if resp:
            for j in range(t + 1, e + 1):
                c = closes[j]
                if (c < far) if direction == 1 else (c > far):
                    resp = 0; break
        mfe = 0.0; mae = 0.0
        for j in range(t + 1, e + 1):
            fav = highs[j] if direction == 1 else lows[j]
            adv = lows[j] if direction == 1 else highs[j]
            v = direction * (fav - ref) / ref * 1e4
            if v > mfe: mfe = v
            a = -direction * (adv - ref) / ref * 1e4
            if a > mae: mae = a
        out["respected_eod"] = resp
        out["mfe_eod_bps"] = mfe; out["mae_eod_bps"] = mae
        out["eod_min"] = keys[e] - keys[t]
    return out


def valid_event_path(t, keys, pref, n):
    if t < 59:
        return False
    if not path_ok(t, 60, pref, n) or not path_ok(t, 240, pref, n):
        return False
    e = eod_end_idx(keys, t)
    if not (e > t and pref[e] - pref[t] == 0):
        return False
    return True


def split_rows_by(rows, split_name):
    out = []
    for r in rows:
        do = int(r["tap_key"]) // 1440
        for name, lo, hi in [SPLITS_DEF[0], SPLITS_DEF[1], SPLITS_DEF[2], H1_SPLIT]:
            if name == split_name and lo <= do <= hi:
                out.append(r); break
    return out


def paired_cluster(diffs, clusters):
    n = len(diffs)
    if n == 0:
        return {"n": 0, "mean": float("nan"), "t": float("nan"), "p": float("nan"),
                "n_clusters": 0}
    m = sum(diffs) / n
    by = defaultdict(list)
    for d, c in zip(diffs, clusters):
        by[c].append(d)
    cv = [sum(v) / len(v) for v in by.values()]
    nc = len(cv)
    if nc < 2:
        return {"n": n, "mean": m, "t": float("nan"), "p": float("nan"),
                "n_clusters": nc}
    cm = sum(cv) / nc
    sd = math.sqrt(sum((x - cm) ** 2 for x in cv) / (nc - 1))
    t = cm / (sd / math.sqrt(nc)) if sd > 0 else 0.0
    p = math.erfc(abs(t) / math.sqrt(2.0))
    return {"n": n, "mean": m, "t": t, "p": p, "n_clusters": nc}


def bh_fdr(pvals):
    m = len(pvals)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: pvals[i])
    q = [1.0] * m; prev = 1.0
    for rank in range(m, 0, -1):
        i = order[rank - 1]
        val = min(prev, pvals[i] * m / rank)
        q[i] = val; prev = val
    return q


def write_rows(path, rows, gz=False):
    if not rows:
        return
    keys = []
    for r in rows:
        for k in r:
            if k not in keys:
                keys.append(k)
    cm = gzip.open(path, "wt", newline="", encoding="utf-8", compresslevel=6) if gz else path.open("w", newline="", encoding="utf-8")
    with cm as f:
        w = csv.DictWriter(f, fieldnames=keys, restval="")
        w.writeheader()
        for r in rows:
            out = {}
            for k in keys:
                v = r.get(k, "")
                if isinstance(v, float):
                    if math.isnan(v): out[k] = ""
                    elif math.isinf(v): out[k] = "inf"
                    else: out[k] = round(v, 8)
                else: out[k] = v
            w.writerow(out)


def main() -> int:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(20261228)
    events_out = []
    all_valid_events = []
    controls_out = []
    qa = {"pairs": {}, "zone_counts": defaultdict(int),
          "tap_counts": defaultdict(int), "valid_counts": defaultdict(int),
          "matched_counts": defaultdict(int), "unmatched_no_cell": 0,
          "excluded_horizon": 0}
    for sym in FX_SYMS:
        tp = time.time()
        keys, highs, lows, closes, bars = load_pair_m1(sym)
        n = len(keys)
        pref = build_gap_pref(keys)
        r60 = compute_r60(highs, lows, closes)
        bs = BlockSearch(lows, highs)
        # dev R60 quantile edges for matching
        dev_vals = []
        for t in range(59, n):
            do = keys[t] // 1440
            if SPLITS_DEF[0][1] <= do <= SPLITS_DEF[0][2]:
                dev_vals.append(r60[t])
        dev_vals.sort()
        qedges = [quantile_cut(dev_vals, q) for q in (0.2, 0.4, 0.6, 0.8)]
        # D1 ADR prefix from complete D1 bars
        d1 = bars["D1"]
        d1_ends = [b[1] for b in d1]
        d1_rng = [b[3] - b[4] for b in d1]
        adr_pref = [0.0]
        for x in d1_rng:
            adr_pref.append(adr_pref[-1] + x)
        def adr20_at(k):
            i = bisect.bisect_right(d1_ends, k)
            if i < 20:
                return float("nan")
            return (adr_pref[i] - adr_pref[i - 20]) / 20.0
        pair_events = []
        all_tap_keys = []
        for tf in TF_ORDER:
            zones = detect_zones(tf, bars[tf], TF_MIN[tf])
            qa["zone_counts"][f"{sym}|{tf}"] = len(zones)
            for z in zones:
                start = bisect.bisect_left(keys, z["confirm_key"])
                if start >= n:
                    continue
                if z["dir"] == 1:
                    t = bs.first_low_lt(start, z["top"])
                else:
                    t = bs.first_high_gt(start, z["bottom"])
                if t < 0:
                    continue
                all_tap_keys.append(int(keys[t]))
                qa["tap_counts"][f"{sym}|{tf}"] += 1
                if not valid_event_path(t, keys, pref, n):
                    qa["excluded_horizon"] += 1
                    continue
                ref = z["top"] if z["dir"] == 1 else z["bottom"]
                far = z["bottom"] if z["dir"] == 1 else z["top"]
                if not (ref > 0 and far > 0):
                    continue
                out = compute_outcomes(t, ref, far, z["dir"], keys, highs,
                                       lows, closes, pref, n)
                if any(out.get(f"respected_{h}") is None for h in (60, 240)) or out["respected_eod"] is None:
                    qa["excluded_horizon"] += 1
                    continue
                width = z["top"] - z["bottom"]
                width_bps = width / ref * 1e4
                adr = adr20_at(int(keys[t]))
                age_min = int(keys[t] - z["confirm_key"])
                tap_key = int(keys[t])
                rq = bisect.bisect_right(qedges, r60[t])
                sp = split_of_key(tap_key)
                do = tap_key // 1440
                ev = {
                    "event_id": f"{sym}|{tf}|{z['zone_i']}|{tap_key}",
                    "pair": sym, "timeframe": tf, "direction": z["dir"],
                    "confirm_key": int(z["confirm_key"]), "tap_key": tap_key,
                    "tap_date": date.fromordinal(do).isoformat(),
                    "split": sp,
                    "is_2025H1": 1 if (H1_SPLIT[1] <= do <= H1_SPLIT[2]) else 0,
                    "ref_price": ref, "zone_top": z["top"],
                    "zone_bottom": z["bottom"], "width_bps": width_bps,
                    "adr20": adr,
                    "gap_adr": (width / adr) if (math.isfinite(adr) and adr > 0) else float("nan"),
                    "disp_adr": (abs(z["form_close"] - z["form_open"]) / adr)
                                if (math.isfinite(adr) and adr > 0) else float("nan"),
                    "age_min": age_min,
                    "fresh": 1 if age_min <= TF_MIN[tf] else 0,
                    "session": session_of_key(tap_key),
                    "r60_bps": r60[t], "r60_q": int(rq),
                    "hour": (tap_key % 1440) // 60,
                    "tap_idx": t,
                }
                ev.update(out)
                pair_events.append(ev)
                qa["valid_counts"][f"{sym}|{tf}"] += 1
        qa["pairs"][sym] = len(pair_events)
        all_valid_events.extend(pair_events)
        # exclusion mask +/-60m around ALL FVG taps (all timeframes)
        diff = array("i", [0]) * (n + 1)
        for tk in all_tap_keys:
            a = bisect.bisect_left(keys, tk - 60)
            b = bisect.bisect_right(keys, tk + 60)
            if a < b:
                diff[a] += 1; diff[b] -= 1
        mask = bytearray(n)
        cur = 0
        for i in range(n):
            cur += diff[i]
            if cur > 0:
                mask[i] = 1
        # candidate pools by cell (split,hour,rq) for event cells needed
        needed = set((e["split"], e["hour"], e["r60_q"]) for e in pair_events)
        pools = defaultdict(list)
        if needed:
            for t in range(59, n):
                if mask[t]:
                    continue
                if not path_ok(t, 240, pref, n):
                    continue
                # EOD quick: need next bar same day; exact checked after selection
                if t + 1 >= n or keys[t + 1] // 1440 != keys[t] // 1440:
                    continue
                do = keys[t] // 1440
                sp = split_of_key(keys[t])
                if sp is None:
                    continue
                hour = (keys[t] % 1440) // 60
                rq = bisect.bisect_right(qedges, r60[t])
                cell = (sp, hour, rq)
                if cell in needed:
                    pools[cell].append((t, rq))
        # shuffle pools deterministically
        for cell in sorted(pools):
            rng.shuffle(pools[cell])
        # sample one control per event
        for ev in sorted(pair_events, key=lambda x: x["event_id"]):
            cell = (ev["split"], ev["hour"], ev["r60_q"])
            pool = pools.get(cell)
            ctl_t = None; ctl_rq = ev["r60_q"]
            if pool:
                # pop until valid EOD
                while pool:
                    cand, rq = pool.pop()
                    if valid_event_path(cand, keys, pref, n):
                        ctl_t = cand; ctl_rq = rq; break
                # also ensure valid 60/240 (valid_event_path covers all)
                if ctl_t is not None:
                    eok = eod_end_idx(keys, ctl_t)
                    if not (eok > ctl_t and pref[eok] - pref[ctl_t] == 0):
                        ctl_t = None
            if ctl_t is None:
                qa["unmatched_no_cell"] += 1
                continue
            ref_c = closes[ctl_t]
            width_bps = ev["width_bps"]
            d = ev["direction"]
            far_c = ref_c * (1.0 - d * width_bps / 1e4)
            out_c = compute_outcomes(ctl_t, ref_c, far_c, d, keys, highs,
                                     lows, closes, pref, n)
            if any(out_c.get(f"respected_{h}") is None for h in (60, 240)) or out_c["respected_eod"] is None:
                qa["unmatched_no_cell"] += 1
                continue
            ctl = {
                "event_id": ev["event_id"], "pair": sym,
                "timeframe": ev["timeframe"], "direction": d,
                "split": ev["split"], "tap_date": ev["tap_date"],
                "is_2025H1": ev["is_2025H1"],
                "control_key": int(keys[ctl_t]),
                "control_date": date.fromordinal(keys[ctl_t] // 1440).isoformat(),
                "ref_price": ref_c, "width_bps": width_bps,
                "r60_bps": r60[ctl_t], "r60_q": int(ctl_rq),
                "hour": (keys[ctl_t] % 1440) // 60,
            }
            ctl.update(out_c)
            ev["control_key"] = int(keys[ctl_t])
            ev["control_ref"] = ref_c
            controls_out.append(ctl)
            events_out.append(ev)
            qa["matched_counts"][f"{sym}|{ev['timeframe']}"] += 1
        print(f"[{sym}] events_valid={len(pair_events)} matched="
              f"{sum(1 for e in pair_events if e.get('control_key'))} "
              f"taps={len(all_tap_keys)} elapsed={time.time()-tp:.1f}s",
              flush=True)
        del keys, highs, lows, closes, r60, pref, bs, mask, pools
    # write events/controls (only matched events for L1; all valid events also saved)
    write_rows(OUT / "fvgr_events_all.csv.gz", all_valid_events, gz=True)
    write_rows(OUT / "fvgr_events_matched.csv.gz", events_out, gz=True)
    write_rows(OUT / "fvgr_matched_controls.csv.gz", controls_out, gz=True)
    # L1 analysis on matched pairs
    ev_by_id = {e["event_id"]: e for e in events_out}
    rows = []
    for c in controls_out:
        ev = ev_by_id[c["event_id"]]
        rows.append({"ev": ev, "ctl": c})
    summary = []
    for tf in TF_ORDER:
        for h in HORIZONS:
            sub = [r for r in rows if r["ev"]["timeframe"] == tf]
            if not sub:
                continue
            key = f"respected_{h}"
            diffs = [r["ev"][key] - r["ctl"][key] for r in sub]
            clusters = [(r["ev"]["pair"], int(r["ev"]["tap_key"]) // 1440)
                        for r in sub]
            st = paired_cluster(diffs, clusters)
            ev_rate = sum(r["ev"][key] for r in sub) / len(sub)
            ct_rate = sum(r["ctl"][key] for r in sub) / len(sub)
            mfe_key = f"mfe_{h}_bps"; mae_key = f"mae_{h}_bps"
            if h == "eod":
                mfe_key = "mfe_eod_bps"; mae_key = "mae_eod_bps"
            d_mfe = [r["ev"][mfe_key] - r["ctl"][mfe_key] for r in sub]
            d_mae = [r["ev"][mae_key] - r["ctl"][mae_key] for r in sub]
            sm = paired_cluster(d_mfe, clusters)
            sa = paired_cluster(d_mae, clusters)
            summary.append({
                "timeframe": tf, "horizon": h, "n": len(sub),
                "event_respect": ev_rate, "control_respect": ct_rate,
                "diff_respect": st["mean"], "t": st["t"], "p": st["p"],
                "n_clusters": st["n_clusters"],
                "event_mfe": statistics.mean(r["ev"][mfe_key] for r in sub),
                "control_mfe": statistics.mean(r["ctl"][mfe_key] for r in sub),
                "diff_mfe": sm["mean"], "mfe_t": sm["t"], "mfe_p": sm["p"],
                "event_mae": statistics.mean(r["ev"][mae_key] for r in sub),
                "control_mae": statistics.mean(r["ctl"][mae_key] for r in sub),
                "diff_mae": sa["mean"], "mae_t": sa["t"], "mae_p": sa["p"],
            })
    # BH-FDR primary 9 respect tests
    qs = bh_fdr([r["p"] for r in summary])
    for r, q in zip(summary, qs):
        r["q_primary"] = q
    # split sensitivity (dev/val/legacy/2025H1) for respect diff
    split_rows = []
    for tf in TF_ORDER:
        for h in HORIZONS:
            sub = [r for r in rows if r["ev"]["timeframe"] == tf]
            key = f"respected_{h}"
            for spname in ("dev", "val", "legacy", "2025H1"):
                if spname == "2025H1":
                    ss = [r for r in sub if r["ev"]["is_2025H1"] == 1]
                else:
                    ss = [r for r in sub if r["ev"]["split"] == spname]
                if not ss:
                    continue
                diffs = [r["ev"][key] - r["ctl"][key] for r in ss]
                cl = [(r["ev"]["pair"], int(r["ev"]["tap_key"]) // 1440) for r in ss]
                st = paired_cluster(diffs, cl)
                split_rows.append({
                    "timeframe": tf, "horizon": h, "split": spname,
                    "n": len(ss),
                    "event_respect": sum(r["ev"][key] for r in ss) / len(ss),
                    "control_respect": sum(r["ctl"][key] for r in ss) / len(ss),
                    "diff": st["mean"], "t": st["t"], "p": st["p"],
                })
    write_rows(OUT / "fvgr_l1_summary.csv", summary)
    write_rows(OUT / "fvgr_l1_splits.csv", split_rows)
    with (OUT / "fvgr_l1_qa.json").open("w", encoding="utf-8") as f:
        json.dump({k: (dict(v) if isinstance(v, defaultdict) else v)
                   for k, v in qa.items()}, f, indent=2, default=int)
    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v): return ""
            return f"{v:.{nd}f}"
        return str(v)
    rep = [
        "# FVG-R1 Level 1 — FVG respect vs matched non-FVG controls",
        "",
        "Pre-registered protocol: research/fvg_respect/2026-12-28-FVG-R1-protocol.md. Objective D1/H4/H1 FVGs from FX7 M1 (2020-2026); first M1 tap; near-boundary reference; matched controls same pair/split/hour/R60 quintile/exact relative width, ±60m FVG-tap exclusion. Paired event-control differences clustered by event pair-day; primary 9-test BH-FDR.",
        "",
        "## Primary: respected rate and MFE/MAE (event minus control)",
        "",
        "| tf | horizon | n | FVG resp | ctrl resp | Δresp | t | p | q | ΔMFE bps (t) | ΔMAE bps (t) |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in summary:
        rep.append(f"| {r['timeframe']} | {r['horizon']} | {r['n']} "
                   f"| {fn(r['event_respect'])} | {fn(r['control_respect'])} "
                   f"| {fn(r['diff_respect'])} | {fn(r['t'],2)} | {fn(r['p'])} "
                   f"| {fn(r['q_primary'])} | {fn(r['diff_mfe'],3)} ({fn(r['mfe_t'],2)}) "
                   f"| {fn(r['diff_mae'],3)} ({fn(r['mae_t'],2)}) |")
    rep += ["", "## Split sensitivity (respect difference, event minus control; 2025H1 reported separately)", "",
            "| tf | horizon | split | n | FVG resp | ctrl resp | Δ | t | p |",
            "|---|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in split_rows:
        rep.append(f"| {r['timeframe']} | {r['horizon']} | {r['split']} | {r['n']} "
                   f"| {fn(r['event_respect'])} | {fn(r['control_respect'])} "
                   f"| {fn(r['diff'])} | {fn(r['t'],2)} | {fn(r['p'])} |")
    # L1 gate
    gate = False; gate_reasons = []
    for tf in TF_ORDER:
        for h in ("240", "eod"):
            r = next((x for x in summary if x["timeframe"] == tf and str(x["horizon"]) == h), None)
            if not r:
                continue
            if (r["q_primary"] < 0.05 and abs(r["diff_respect"]) > 0 and
                    all(x["diff"] * r["diff_respect"] > 0
                        for x in split_rows
                        if x["timeframe"] == tf and str(x["horizon"]) == h and
                        x["split"] in ("dev", "val"))):
                consistency = ((r["diff_mfe"] > 0 and r["diff_respect"] > 0) or
                               (r["diff_mae"] < 0 and r["diff_respect"] > 0) or
                               (r["diff_respect"] < 0 and r["diff_mfe"] < 0))
                if consistency:
                    gate = True; gate_reasons.append(f"{tf}/{h}")
    rep += ["", "## L1 real-difference gate for L2", "",
            f"- Gate passed: **{gate}**" + (f" ({', '.join(gate_reasons)})" if gate_reasons else ""),
            f"- QA: valid events={len(events_out)}; matched={len(controls_out)}; "
            f"unmatched={qa['unmatched_no_cell']}; horizon-excluded={qa['excluded_horizon']}; "
            f"zones={dict(qa['zone_counts'])}",
            "- If gate failed, L2 may run only as explicitly labelled exploratory quick check; L3 blocked.",
            ""]
    (OUT / "fvgr_l1_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    with (OUT / "fvgr_l1_gate.json").open("w", encoding="utf-8") as f:
        json.dump({"gate_passed": gate, "reasons": gate_reasons}, f, indent=2)
    print(f"Wrote FVG-R1 L1 outputs elapsed={time.time()-t0:.1f}s gate={gate}",
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
