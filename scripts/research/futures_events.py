#!/usr/bin/env python3
"""FUT-1 — NQ/GC futures reference-level event + matched-control builder.

Futures session conventions (America/New_York):
  trade day D = 18:00 ET D-1 .. 16:59 ET D (CME Globex; 17:00-17:59 maintenance);
  NQ RTH 09:30-15:59 ET; GC RTH 08:20-13:29 ET.
Levels (point-in-time):
  prev_rth_high/low/close (prior trade day RTH), prev_day_high/low/close
  (prior full trade day), overnight_high/low (current overnight, active RTH),
  rth_open (current RTH open, both sides).
Event: first M1 close strictly crossing level with previous close not beyond
(threshold 0). R60 = pre-event 60-bar high-low range/price floor 0.5 bps.
Forward outcomes 1/5/15/30/60/120 observed M1 bars (gap>240m invalid) and
primary reversal time R60_1.0 up to 480 observed M1 bars.
Matched controls: same symbol, 30-min time bucket, ATR60 quintile, period,
+/-5 bars event exclusion, virtual level at matched depth.
Roll exclusions: NQ dates in Mon-Fri week containing third Friday of
Mar/Jun/Sep/Dec; GC dates in last 3 / first 2 calendar days of month.

Output: data/research/futures/events_<SYM>.csv.gz
"""
from __future__ import annotations

import argparse
import bisect
import calendar
import csv
import gzip
import math
import random
import sys
import time
from array import array
from collections import defaultdict
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common as CM

NY = ZoneInfo("America/New_York")
EPOCH_ORD = date(1970, 1, 1).toordinal()
HORIZONS = [1, 5, 15, 30, 60, 120]
HMAX = 120
REV_MAX = 480
BLOCK = 64

BASE_FEATS = [
    "fam_prev_rth", "fam_prev_day", "fam_overnight",
    "kind_high", "kind_low", "kind_open", "side", "sess_rth",
    "tod_sin", "tod_cos", "log_r60", "depth_r60", "atr60_r60",
    "dow_sin", "dow_cos",
]
CONTEXT_FEATS = []
for W in (5, 15, 60, 240):
    CONTEXT_FEATS += [f"ctx_ret_{W}_r60", f"ctx_range_{W}_r60", f"ctx_pe_{W}"]
OUT_FIELDS = [f"{m}_{h}" for h in HORIZONS for m in
              ("fret", "mfe", "mae", "retin", "tret", "peff", "cons")]
META_FIELDS = [
    "event_id", "pair", "is_control", "level_type", "level_family",
    "kind", "side", "event_key", "day_ord", "trade_day", "period",
    "event_year", "weekday", "hour", "minute", "session_pen",
    "depth_bps", "depth_atr", "atr60_bps", "r60_bps", "log_r60",
    "depth_r60", "atr60_r60", "avail_m1", "tt_M1", "rev240_M1",
]
FIELDNAMES = META_FIELDS + BASE_FEATS + CONTEXT_FEATS + OUT_FIELDS

RTH_TIMES = {"NQ": (570, 960), "GC": (500, 810), "ES": (570, 960)}


def load_bars(path):
    keys = array("q"); opens = array("d"); highs = array("d")
    lows = array("d"); closes = array("d"); vols = array("d")
    off_cache = {}
    prev_key = None
    with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
        r = csv.DictReader(f)
        for row in r:
            ts = int(row["ts_utc"])
            hi = ts // 3600
            off = off_cache.get(hi)
            if off is None:
                off = datetime.fromtimestamp(hi * 3600, timezone.utc).astimezone(NY).utcoffset().total_seconds()
                off_cache[hi] = off
            local = ts + off
            de = local // 86400
            mod = local % 86400
            minute = int(mod // 60)
            key = (EPOCH_ORD + int(de)) * 1440 + minute
            if prev_key is not None and key <= prev_key:
                continue
            prev_key = key
            keys.append(key)
            opens.append(float(row["open"])); highs.append(float(row["high"]))
            lows.append(float(row["low"])); closes.append(float(row["close"]))
            vols.append(float(row["volume"]))
    return keys, opens, highs, lows, closes, vols


def period_of_year(y):
    if y < 2020:
        return "early"
    if y <= 2023:
        return "dev"
    if y <= 2025:
        return "val"
    return "legacy"


def third_friday(y, m):
    d = date(y, m, 1)
    # weekday Monday=0 Friday=4
    first_fri = 1 + (4 - d.weekday()) % 7
    return date(y, m, first_fri + 14)


def roll_excluded(symbol, d: date):
    if symbol in ("NQ", "ES"):
        for m in (3, 6, 9, 12):
            tf = third_friday(d.year, m)
            mon = tf.toordinal() - 4
            fri = tf.toordinal()
            if mon <= d.toordinal() <= fri:
                return True
        return False
    # GC: last 3 or first 2 calendar days of month
    last = calendar.monthrange(d.year, d.month)[1]
    return d.day <= 2 or d.day > last - 3


def find_first_cross(level, side, start_idx, end_idx, keys, closes, bmax, bmin):
    if start_idx >= end_idx:
        return None
    if side == 1:
        b = start_idx // BLOCK
        lastb = (end_idx - 1) // BLOCK
        while b <= lastb:
            if bmax[b] > level:
                lo = max(start_idx, b * BLOCK)
                hi = min(end_idx, (b + 1) * BLOCK)
                prev_close = closes[lo - 1] if lo > 0 else -1e300
                for j in range(lo, hi):
                    cj = closes[j]
                    if cj > level and prev_close <= level:
                        return j
                    prev_close = cj
            b += 1
    else:
        b = start_idx // BLOCK
        lastb = (end_idx - 1) // BLOCK
        while b <= lastb:
            if bmin[b] < level:
                lo = max(start_idx, b * BLOCK)
                hi = min(end_idx, (b + 1) * BLOCK)
                prev_close = closes[lo - 1] if lo > 0 else 1e300
                for j in range(lo, hi):
                    cj = closes[j]
                    if cj < level and prev_close >= level:
                        return j
                    prev_close = cj
            b += 1
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--symbols", default="NQ,GC")
    ap.add_argument("--seed", type=int, default=20261227)
    ap.add_argument("--out-dir", type=Path, default=CM.OUT_ROOT / "futures")
    args = ap.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for sym in [s.strip().upper() for s in args.symbols.split(",") if s.strip()]:
        tsym = time.time()
        path = args.out_dir.parent / "futures_hf/csv" / f"{sym}_1m.csv.gz"
        keys, opens, highs, lows, closes, vols = load_bars(path)
        n = len(keys)
        print(f"[{sym}] bars={n} loaded in {time.time()-tsym:.1f}s", flush=True)
        # prefix range and path abs
        pr = array("d", [0.0]) * (n + 1)
        pab = array("d", [0.0]) * n
        acc = 0.0; ab = 0.0
        for i in range(n):
            acc += highs[i] - lows[i]
            pr[i + 1] = acc
            if i > 0:
                ab += abs(closes[i] - closes[i - 1])
            pab[i] = ab
        nb = (n + BLOCK - 1) // BLOCK
        bmax = [-1e300] * nb; bmin = [1e300] * nb
        for i in range(n):
            b = i // BLOCK; c = closes[i]
            if c > bmax[b]: bmax[b] = c
            if c < bmin[b]: bmin[b] = c

        def atr_at(i, window=60):
            if i + 1 - window < 0:
                return float("nan")
            return (pr[i + 1] - pr[i + 1 - window]) / window

        # trade day session stats
        sess = {}
        for i in range(n):
            k = keys[i]; dord = k // 1440; m = k % 1440
            td = dord + 1 if m >= 1080 else dord
            st = sess.get(td)
            if st is None:
                st = {"first_i": i, "last_i": i, "first_key": k, "last_key": k,
                      "hi": highs[i], "lo": lows[i], "open": opens[i], "close": closes[i],
                      "count": 1,
                      "r_hi": None, "r_lo": None, "r_open": None, "r_close": None, "r_cnt": 0,
                      "o_hi": None, "o_lo": None, "o_open": None, "o_close": None, "o_cnt": 0}
                sess[td] = st
            else:
                if highs[i] > st["hi"]: st["hi"] = highs[i]
                if lows[i] < st["lo"]: st["lo"] = lows[i]
                st["close"] = closes[i]; st["count"] += 1; st["last_i"] = i; st["last_key"] = k
            ro, rc = RTH_TIMES[sym]
            if ro <= m < rc:
                if st["r_cnt"] == 0:
                    st["r_open"] = opens[i]; st["r_hi"] = highs[i]; st["r_lo"] = lows[i]
                    st["r_first_i"] = i; st["r_first_key"] = k
                else:
                    if highs[i] > st["r_hi"]: st["r_hi"] = highs[i]
                    if lows[i] < st["r_lo"]: st["r_lo"] = lows[i]
                st["r_close"] = closes[i]; st["r_cnt"] += 1; st["r_last_i"] = i; st["r_last_key"] = k
            elif m >= 1080 or m < ro:
                # true overnight: 18:00 prev calendar day .. RTH open
                if st["o_cnt"] == 0:
                    st["o_open"] = opens[i]; st["o_hi"] = highs[i]; st["o_lo"] = lows[i]
                else:
                    if highs[i] > st["o_hi"]: st["o_hi"] = highs[i]
                    if lows[i] < st["o_lo"]: st["o_lo"] = lows[i]
                st["o_close"] = closes[i]; st["o_cnt"] += 1
        tdays = sorted(sess)
        print(f"[{sym}] trade_days={len(tdays)} session_stats={time.time()-tsym:.1f}s",
              flush=True)

        def outcome_metrics(i, p0, level, side, atr60):
            out = {}
            for h in HORIZONS:
                for nm in ("fret", "mfe", "mae", "peff", "cons"):
                    out[f"{nm}_{h}"] = float("nan")
                out[f"retin_{h}"] = -1
                out[f"tret_{h}"] = -1
            max_fav = 0.0; max_adv = 0.0; path_abs = 0.0; cons_cnt = 0; ret_found = None
            prev_c = closes[i]
            for kk in range(1, HMAX + 1):
                j = i + kk
                if j >= n:
                    break
                if keys[j] - keys[j - 1] > 240:
                    break
                c = closes[j]; hi = highs[j]; lo = lows[j]
                if side == 1:
                    fav = hi - p0; adv = p0 - lo
                    if ret_found is None and c <= level: ret_found = kk
                else:
                    fav = p0 - lo; adv = hi - p0
                    if ret_found is None and c >= level: ret_found = kk
                if fav > max_fav: max_fav = fav
                if adv > max_adv: max_adv = adv
                path_abs += abs(c - prev_c); prev_c = c
                if atr60 > 0 and abs(c - p0) <= 0.25 * atr60:
                    cons_cnt += 1
                if kk in HORIZONS:
                    out[f"fret_{kk}"] = side * (c - p0) / p0 * 1e4
                    out[f"mfe_{kk}"] = max_fav / p0 * 1e4
                    out[f"mae_{kk}"] = max_adv / p0 * 1e4
                    out[f"retin_{kk}"] = 1 if ret_found is not None else 0
                    out[f"tret_{kk}"] = ret_found if ret_found is not None else -1
                    out[f"peff_{kk}"] = abs(c - p0) / path_abs if path_abs > 0 else 0.0
                    out[f"cons_{kk}"] = cons_cnt / kk
            return out

        def reversal_metrics(i, p0, side, r60_eff):
            ext = p0; tt = -1; avail = 0
            maxb = min(REV_MAX, n - i - 1)
            for kk in range(1, maxb + 1):
                j = i + kk
                if j >= n:
                    break
                if keys[j] - keys[j - 1] > 240:
                    break
                avail = kk
                c = closes[j]
                if side * (c - ext) > 0:
                    ext = c
                else:
                    adv = -side * (c - ext) / p0 * 1e4
                    if adv >= r60_eff and tt < 0:
                        tt = kk
            return avail, tt

        def context_feats(i, side, p0, r60_eff):
            feats = {}
            for W in (5, 15, 60, 240):
                if i < W:
                    feats[f"ctx_ret_{W}_r60"] = 0.0
                    feats[f"ctx_range_{W}_r60"] = 0.0
                    feats[f"ctx_pe_{W}"] = 0.0
                    continue
                ret = side * (p0 - closes[i - W]) / p0 * 1e4
                hi = max(highs[i - W + 1:i + 1]); lo = min(lows[i - W + 1:i + 1])
                rng = (hi - lo) / p0 * 1e4
                ps = pab[i] - pab[i - W]
                pe = abs(closes[i] - closes[i - W]) / ps if ps > 0 else 0.0
                feats[f"ctx_ret_{W}_r60"] = ret / r60_eff
                feats[f"ctx_range_{W}_r60"] = rng / r60_eff
                feats[f"ctx_pe_{W}"] = pe
            return feats

        events = []
        # build level instances for each trade day
        td_set = set(tdays)
        prev_td_of = {}
        last = None
        for td in tdays:
            prev_td_of[td] = last
            last = td
        for td in tdays:
            dt = date.fromordinal(td)
            if roll_excluded(sym, dt):
                continue
            st = sess[td]
            ro, rc = RTH_TIMES[sym]
            start_key = (td - 1) * 1440 + 1080
            end_key = td * 1440 + 1020
            rth_start_key = td * 1440 + ro
            rth_end_key = td * 1440 + rc
            prev_td = prev_td_of.get(td)
            pst = sess.get(prev_td) if prev_td is not None else None
            if pst is not None and pst["r_cnt"] >= 60:
                w = pst["r_hi"] - pst["r_lo"]
                levels = [
                    ("prev_rth_high", "prev_rth", pst["r_hi"], 1, start_key, end_key, start_key, w),
                    ("prev_rth_low", "prev_rth", pst["r_lo"], -1, start_key, end_key, start_key, w),
                    ("prev_rth_close", "prev_rth", pst["r_close"], 1, start_key, end_key, start_key, None),
                    ("prev_rth_close", "prev_rth", pst["r_close"], -1, start_key, end_key, start_key, None),
                ]
            else:
                levels = []
            if pst is not None and pst["count"] >= 300:
                w = pst["hi"] - pst["lo"]
                levels += [
                    ("prev_day_high", "prev_day", pst["hi"], 1, start_key, end_key, start_key, w),
                    ("prev_day_low", "prev_day", pst["lo"], -1, start_key, end_key, start_key, w),
                    ("prev_day_close", "prev_day", pst["close"], 1, start_key, end_key, start_key, None),
                    ("prev_day_close", "prev_day", pst["close"], -1, start_key, end_key, start_key, None),
                ]
            if st["o_cnt"] >= 60:
                levels += [
                    ("overnight_high", "overnight", st["o_hi"], 1, rth_start_key, rth_end_key, rth_start_key, None),
                    ("overnight_low", "overnight", st["o_lo"], -1, rth_start_key, rth_end_key, rth_start_key, None),
                ]
            if st["r_cnt"] >= 60:
                levels += [
                    ("rth_open", "rth_open", st["r_open"], 1, rth_start_key, rth_end_key, rth_start_key, None),
                    ("rth_open", "rth_open", st["r_open"], -1, rth_start_key, rth_end_key, rth_start_key, None),
                ]
            for ltype, fam, value, side, sk, ek, availk, width in levels:
                if value is None or not (value > 0):
                    continue
                si = bisect.bisect_left(keys, sk)
                ei = bisect.bisect_left(keys, ek)
                j = find_first_cross(value, side, si, ei, keys, closes, bmax, bmin)
                if j is None or j < 240:
                    continue
                p0 = closes[j]
                a60 = atr_at(j, 60)
                if not (a60 and a60 > 0 and math.isfinite(a60)):
                    continue
                depth_price = side * (p0 - value)
                if not (depth_price > 0):
                    continue
                depth_bps = depth_price / p0 * 1e4
                hi60 = max(highs[j - 59:j + 1]); lo60 = min(lows[j - 59:j + 1])
                r60_raw = (hi60 - lo60) / p0 * 1e4
                if not (r60_raw > 0 and math.isfinite(r60_raw)):
                    continue
                r60_eff = max(r60_raw, 0.5)
                avail, tt = reversal_metrics(j, p0, side, r60_eff)
                if avail < 60:
                    continue
                out = outcome_metrics(j, p0, value, side, a60)
                k = keys[j]; dord = k // 1440; minute = k % 1440
                dt_ev = date.fromordinal(dord)
                kind = "high" if ltype.endswith("high") else ("low" if ltype.endswith("low") else ("close" if "close" in ltype else "open"))
                sess_pen = "rth" if ro <= minute < rc else "overnight"
                ev = {
                    "event_id": f"{sym}|{k}|{ltype}|{side}",
                    "pair": sym, "is_control": 0, "level_type": ltype,
                    "level_family": fam, "kind": kind, "side": side,
                    "event_key": k, "day_ord": dord, "trade_day": td,
                    "period": period_of_year(dt_ev.year), "event_year": dt_ev.year,
                    "weekday": dt_ev.weekday(), "hour": minute // 60,
                    "minute": minute, "session_pen": sess_pen,
                    "depth_bps": depth_bps, "depth_atr": depth_price / a60,
                    "atr60_bps": a60 / p0 * 1e4, "r60_bps": r60_eff,
                    "log_r60": math.log(r60_eff),
                    "depth_r60": depth_bps / r60_eff,
                    "atr60_r60": (a60 / p0 * 1e4) / r60_eff,
                    "avail_m1": avail, "tt_M1": tt,
                    "rev240_M1": 1 if (0 < tt <= 240 and avail >= 240) else 0,
                    "fam_prev_rth": 1.0 if fam == "prev_rth" else 0.0,
                    "fam_prev_day": 1.0 if fam == "prev_day" else 0.0,
                    "fam_overnight": 1.0 if fam == "overnight" else 0.0,
                    "kind_high": 1.0 if kind == "high" else 0.0,
                    "kind_low": 1.0 if kind == "low" else 0.0,
                    "kind_open": 1.0 if kind == "open" else 0.0,
                    "sess_rth": 1.0 if sess_pen == "rth" else 0.0,
                    "tod_sin": math.sin(2 * math.pi * minute / 1440.0),
                    "tod_cos": math.cos(2 * math.pi * minute / 1440.0),
                    "dow_sin": math.sin(2 * math.pi * dt_ev.weekday() / 5.0),
                    "dow_cos": math.cos(2 * math.pi * dt_ev.weekday() / 5.0),
                    "_idx": j, "_p0": p0, "_a60": a60, "_depth_price": depth_price,
                    "_level": value, "_key": k, "_side": side,
                }
                ev.update(context_feats(j, side, p0, r60_eff))
                ev.update(out)
                events.append(ev)
        print(f"[{sym}] events={len(events)} elapsed={time.time()-tsym:.1f}s", flush=True)

        # matched controls (single symbol)
        mask = bytearray(n)
        for ev in events:
            idx = ev["_idx"]; lo = max(0, idx - 5); hi = min(n, idx + 6)
            mask[lo:hi] = b"\x01" * (hi - lo)
        sample_atr = []
        step = max(1, (n - 400) // 200000)
        for i in range(300, n - 120, step):
            a = atr_at(i, 60)
            if a and a > 0 and math.isfinite(a):
                sample_atr.append(a)
        sample_atr.sort()
        cuts = [sample_atr[int(len(sample_atr) * q / 5)] for q in (1, 2, 3, 4)] if sample_atr else [0, 0, 0, 0]
        pools = defaultdict(list)
        ro, rc = RTH_TIMES[sym]
        pcache = {}
        for i in range(240, n):
            if mask[i]:
                continue
            a = atr_at(i, 60)
            if not (a and a > 0 and math.isfinite(a)):
                continue
            vq = bisect.bisect_right(cuts, a)
            k = keys[i]; dord = k // 1440; minute = k % 1440
            dt = date.fromordinal(dord)
            per = pcache.get(dord)
            if per is None:
                per = period_of_year(dt.year); pcache[dord] = per
            # exclude roll dates for controls too
            if roll_excluded(sym, dt):
                continue
            pools[((minute // 30), vq, per)].append(i)
        rng = random.Random(args.seed + sum(ord(c) for c in sym))
        controls = []
        fallback = 0
        for ev in events:
            i_ev = ev["_idx"]
            a_ev = atr_at(i_ev, 60)
            vq = bisect.bisect_right(cuts, a_ev)
            tod = (ev["event_key"] % 1440) // 30
            per = ev["period"]
            pool = pools.get((tod, vq, per))
            if not pool:
                cand = []
                for (t, v, p), lst in pools.items():
                    if p == per and v == vq:
                        cand = lst; break
                if not cand:
                    for (t, v, p), lst in pools.items():
                        if p == per:
                            cand = lst; break
                pool = cand; fallback += 1
            if not pool:
                continue
            ci = rng.choice(pool)
            side = ev["side"]
            p0 = closes[ci]
            depth_price = ev["_depth_price"]
            level = p0 - side * depth_price
            a60 = atr_at(ci, 60)
            if not (a60 and a60 > 0):
                continue
            r60_raw = (max(highs[ci - 59:ci + 1]) - min(lows[ci - 59:ci + 1])) / p0 * 1e4
            if not (r60_raw > 0 and math.isfinite(r60_raw)):
                continue
            r60_eff = max(r60_raw, 0.5)
            avail, tt = reversal_metrics(ci, p0, side, r60_eff)
            if avail < 60:
                continue
            out = outcome_metrics(ci, p0, level, side, a60)
            k = keys[ci]; dord = k // 1440; minute = k % 1440
            dt_ev = date.fromordinal(dord)
            kind = ev["kind"]
            sess_pen = "rth" if ro <= minute < rc else "overnight"
            rec = {
                "event_id": f"{sym}|CTRL|{k}|{ev['level_type']}|{side}|{len(controls)}",
                "pair": sym, "is_control": 1,
                "level_type": ev["level_type"], "level_family": ev["level_family"],
                "kind": kind, "side": side, "event_key": k, "day_ord": dord,
                "trade_day": dord + 1 if minute >= 1080 else dord,
                "period": per, "event_year": dt_ev.year,
                "weekday": dt_ev.weekday(), "hour": minute // 60, "minute": minute,
                "session_pen": sess_pen,
                "depth_bps": ev["depth_bps"], "depth_atr": ev["depth_atr"],
                "atr60_bps": a60 / p0 * 1e4, "r60_bps": r60_eff,
                "log_r60": math.log(r60_eff),
                "depth_r60": ev["depth_bps"] / r60_eff,
                "atr60_r60": (a60 / p0 * 1e4) / r60_eff,
                "avail_m1": avail, "tt_M1": tt,
                "rev240_M1": 1 if (0 < tt <= 240 and avail >= 240) else 0,
                "fam_prev_rth": 1.0 if ev["level_family"] == "prev_rth" else 0.0,
                "fam_prev_day": 1.0 if ev["level_family"] == "prev_day" else 0.0,
                "fam_overnight": 1.0 if ev["level_family"] == "overnight" else 0.0,
                "kind_high": 1.0 if kind == "high" else 0.0,
                "kind_low": 1.0 if kind == "low" else 0.0,
                "kind_open": 1.0 if kind == "open" else 0.0,
                "sess_rth": 1.0 if sess_pen == "rth" else 0.0,
                "tod_sin": math.sin(2 * math.pi * minute / 1440.0),
                "tod_cos": math.cos(2 * math.pi * minute / 1440.0),
                "dow_sin": math.sin(2 * math.pi * dt_ev.weekday() / 5.0),
                "dow_cos": math.cos(2 * math.pi * dt_ev.weekday() / 5.0),
                "_idx": ci,
            }
            rec.update(context_feats(ci, side, p0, r60_eff))
            rec.update(out)
            controls.append(rec)
        print(f"[{sym}] controls={len(controls)} fallback={fallback} "
              f"elapsed={time.time()-tsym:.1f}s", flush=True)
        # write
        out_path = args.out_dir / f"events_{sym}.csv.gz"
        fields = [f for f in FIELDNAMES if f != "kind" or True]
        # include kind field explicitly (not in meta list previously? add)
        if "kind" not in fields:
            fields.insert(fields.index("level_family") + 1, "kind")
        with gzip.open(out_path, "wt", newline="", encoding="utf-8", compresslevel=6) as f:
            w = csv.DictWriter(f, fieldnames=FIELDNAMES, extrasaction="ignore", restval="")
            w.writeheader()
            for ev in events:
                row = {k: (round(v, 6) if isinstance(v, float) and math.isfinite(v) else v)
                       for k, v in ev.items() if not k.startswith("_")}
                w.writerow(row)
            for ct in controls:
                row = {k: (round(v, 6) if isinstance(v, float) and math.isfinite(v) else v)
                       for k, v in ct.items() if not k.startswith("_")}
                w.writerow(row)
        print(f"[{sym}] wrote {out_path} events={len(events)} controls={len(controls)} "
              f"elapsed={time.time()-tsym:.1f}s total={time.time()-t0:.1f}s", flush=True)
        del keys, opens, highs, lows, closes, vols, pr, pab, events, controls
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
