#!/usr/bin/env python3
"""STC-1 evaluation — multi-market slow trend & carry (pre-registered specs).

Reads data/research/stc/ (verified data) and implements the frozen protocol in
research/stc/2026-12-28-STC-1-protocol.md:
  - STC-1A TSMOM (ETF primary; futures continuous secondary robustness only)
  - STC-1B XSMOM (ETF)
  - STC-1C FX carry (BIS policy rates long history + FX spot) + secondary bond
    carry proxy (FRED yields vs DFF)
  - STC-1D combined inverse-vol/vol-targeted portfolio (plus equal-weight and
    trend-only neighborhoods)
Splits: dev 2008-2015, val 2016-2020, legacy 2021-2026-12-24; annual W-F
2008-2026; costs scaled by cost_mult (1, 2 primary stress; 4 for primary specs).
No frozen PV-1b/archived files changed. Stdlib only.
"""
from __future__ import annotations

import bisect
import csv
import math
import random
import statistics
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data/research/stc"
OUT = DATA / "out"
SPLITS = [("dev", "2008-01-01", "2015-12-31"),
          ("val", "2016-01-01", "2020-12-31"),
          ("legacy", "2021-01-01", "2026-12-24")]
WF_START_YEAR = 2009
WF_END_YEAR = 2026
COST_MULTS_ALL = [1.0, 2.0]
COST_MULTS_PRIMARY = [1.0, 2.0, 4.0]

_ORD = {}


def dord(s):
    v = _ORD.get(s)
    if v is None:
        v = date(int(s[0:4]), int(s[5:7]), int(s[8:10])).toordinal()
        _ORD[s] = v
    return v


def ds_from_ord(o):
    return date.fromordinal(o).isoformat()


def mean(xs):
    return sum(xs) / len(xs) if xs else 0.0


def stdev(xs):
    return statistics.stdev(xs) if len(xs) >= 2 else 0.0


def maxdd(returns):
    eq = 1.0; peak = 1.0; dd = 0.0
    for r in returns:
        eq *= (1.0 + r)
        if eq > peak:
            peak = eq
        d = (peak - eq) / peak if peak > 0 else 0.0
        if d > dd:
            dd = d
    return dd


def hac_t(xs, lags=5):
    n = len(xs)
    if n < 3:
        return 0.0
    m = mean(xs)
    gamma0 = sum((x - m) ** 2 for x in xs) / n
    var = gamma0
    for l in range(1, min(lags, n - 1) + 1):
        gl = sum((xs[t] - m) * (xs[t - l] - m) for t in range(l, n)) / n
        var += 2.0 * (1.0 - l / (lags + 1.0)) * gl
    if var <= 0:
        return 0.0
    return m / math.sqrt(var / n)


def bootstrap_p_pos(monthly, block=6, reps=500, seed=42):
    """Circular block bootstrap p-value for mean monthly return > 0."""
    m = len(monthly)
    if m < 8:
        return float("nan")
    rng = random.Random(seed)
    obs = mean(monthly)
    ge = 0
    nb = (m + block - 1) // block
    for _ in range(reps):
        vals = []
        for _b in range(nb):
            start = rng.randrange(m)
            for k in range(block):
                vals.append(monthly[(start + k) % m])
        if mean(vals[:m]) <= 0.0:
            ge += 1
    return (ge + 1.0) / (reps + 1.0)


def spearman(x, y):
    n = len(x)
    if n < 3:
        return float("nan")

    def ranks(v):
        order = sorted(range(n), key=lambda i: v[i])
        r = [0.0] * n
        i = 0
        while i < n:
            j = i + 1
            while j < n and v[order[j]] == v[order[i]]:
                j += 1
            avg = (i + j - 1) / 2.0 + 1.0
            for k in range(i, j):
                r[order[k]] = avg
            i = j
        return r
    rx = ranks(x); ry = ranks(y)
    mx = mean(rx); my = mean(ry)
    num = sum((rx[k] - mx) * (ry[k] - my) for k in range(n))
    dx = math.sqrt(sum((rx[k] - mx) ** 2 for k in range(n)))
    dy = math.sqrt(sum((ry[k] - my) ** 2 for k in range(n)))
    return num / (dx * dy) if dx > 0 and dy > 0 else 0.0


# ---------------------------------------------------------------------------
# Data loading
# ---------------------------------------------------------------------------

def load_manifest(kind):
    rows = list(csv.DictReader((DATA / "qa/data_manifest.csv").open(
        newline="", encoding="utf-8")))
    return [r for r in rows if r["kind"] == kind and r["status"] == "ok"]


def load_etf_or_futures_panel(kind):
    rows = load_manifest(kind)
    syms = [r["symbol"] for r in rows]
    asset_cls = {r["symbol"]: r["asset_class"] for r in rows}
    names = {r["symbol"]: r["name"] for r in rows}
    raw = {}
    dates_set = set()
    for r in rows:
        p = ROOT / r["file"]
        dmap = {}
        with p.open(newline="", encoding="utf-8") as f:
            for x in csv.DictReader(f):
                v = x["adjclose"] if kind == "etf" else x["close"]
                try:
                    val = float(v)
                except (TypeError, ValueError):
                    continue
                if val > 0:
                    dmap[x["date"]] = val
                    dates_set.add(x["date"])
        raw[r["symbol"]] = dmap
    dates = sorted(dates_set)
    T = len(dates); N = len(syms)
    didx = {d: i for i, d in enumerate(dates)}
    ords = [dord(d) for d in dates]
    prices = []; rets = []; first_valid = []; last_valid = []
    fills = 0
    for sym in syms:
        arr = [float("nan")] * T
        dm = raw[sym]
        for d, v in dm.items():
            arr[didx[d]] = v
        keys = sorted(dm)
        first_d = keys[0] if keys else None
        last_d = keys[-1] if keys else None
        lastv = float("nan")
        started = False
        for t, d in enumerate(dates):
            if math.isfinite(arr[t]):
                lastv = arr[t]; started = True
            elif started and d >= first_d and d <= last_d:
                arr[t] = lastv; fills += 1
        fv = next((t for t, v in enumerate(arr) if math.isfinite(v)), None)
        lv = len(arr) - 1 - next((t for t, v in enumerate(reversed(arr))
                                   if math.isfinite(v)), None) if fv is not None else None
        prices.append(arr); first_valid.append(fv); last_valid.append(lv)
        rr = [float("nan")] * T
        for t in range(1, T):
            if math.isfinite(arr[t]) and math.isfinite(arr[t - 1]) and arr[t - 1] > 0:
                rr[t] = arr[t] / arr[t - 1] - 1.0
        rets.append(rr)
    print(f"[panel {kind}] symbols={N} dates={T} fills={fills} "
          f"{dates[0]}..{dates[-1]}", flush=True)
    return {"kind": kind, "syms": syms, "asset_cls": asset_cls, "names": names,
            "dates": dates, "ords": ords, "prices": prices, "rets": rets,
            "first_valid": first_valid, "last_valid": last_valid}


def load_fred(series_id):
    path = DATA / "rates" / f"fred_{series_id}.csv"
    out = []
    with path.open(newline="", encoding="utf-8") as f:
        r = csv.reader(f)
        hdr = next(r)
        for row in r:
            if len(row) < 2:
                continue
            try:
                v = float(row[1])
            except ValueError:
                continue
            if math.isfinite(v):
                out.append((dord(row[0].strip()), v))
    out.sort()
    return out


def asof(series, ordv):
    if not series:
        return None
    i = bisect.bisect_right(series, (ordv, float("inf"))) - 1
    return series[i][1] if i >= 0 else None


def load_bis_rates():
    out = defaultdict(list)
    path = DATA / "rates/policy_rates_daily_long.csv"
    with path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                v = float(row["rate"])
            except ValueError:
                continue
            if math.isfinite(v):
                out[row["currency"]].append((dord(row["date"]), v))
    for k in out:
        out[k].sort()
    return out


def build_cash_daily(dates, ords, dff):
    out = [0.0] * len(dates)
    for t in range(1, len(dates)):
        rate = asof(dff, ords[t - 1])
        if rate is not None:
            out[t] = rate / 100.0 * (ords[t] - ords[t - 1]) / 365.0
    return out


def build_ex_rets(panel, cash):
    ex = []
    for rr in panel["rets"]:
        ex.append([rr[t] - cash[t] if math.isfinite(rr[t]) else float("nan")
                   for t in range(len(rr))])
    return ex


def month_end_indices(dates):
    out = []
    last = -1; ym = None
    for t, d in enumerate(dates):
        k = d[:7]
        if ym is not None and k != ym:
            out.append(last)
        ym = k; last = t
    if last >= 0:
        out.append(last)
    return out


def week_end_indices(dates):
    out = []
    last = -1; wk = None
    for t, d in enumerate(dates):
        dd = date.fromisoformat(d)
        k = (dd.isocalendar()[0], dd.isocalendar()[1])
        if wk is not None and k != wk:
            out.append(last)
        wk = k; last = t
    if last >= 0:
        out.append(last)
    return out


def split_of_date(d):
    if "2008-01-01" <= d <= "2015-12-31":
        return "dev"
    if "2016-01-01" <= d <= "2020-12-31":
        return "val"
    if d >= "2021-01-01" and d <= "2026-12-24":
        return "legacy"
    return None


# ---------------------------------------------------------------------------
# Strategy weight functions (ETF)
# ---------------------------------------------------------------------------

def make_tsmom_fn(panel, ex_rets, L, vol_target=0.10, cap=2.0, vol_win=60):
    rets = panel["rets"]; prices = panel["prices"]
    first_valid = panel["first_valid"]; N = len(prices)

    def fn(t):
        elig = []
        for i in range(N):
            fv = first_valid[i]
            if fv is None or t - fv < max(L, 252, vol_win):
                continue
            p1 = prices[i][t]
            p0 = prices[i][t - L]
            if not (math.isfinite(p1) and math.isfinite(p0) and p0 > 0 and p1 > 0):
                continue
            sig = 1.0 if p1 > p0 else (-1.0 if p1 < p0 else 0.0)
            if sig == 0.0:
                continue
            w = rets[i][t - vol_win + 1:t + 1]
            if any(not math.isfinite(x) for x in w):
                continue
            vol = stdev(w) * math.sqrt(252.0)
            if not (vol > 0):
                continue
            elig.append((i, sig, vol))
        if not elig:
            return [0.0] * N
        u = [sig / vol for _, sig, vol in elig]
        den = sum(abs(x) for x in u)
        if den <= 0:
            return [0.0] * N
        w0 = {elig[k][0]: u[k] / den for k in range(len(elig))}
        # portfolio trailing vol with fixed w0
        pr = []
        for k in range(t - vol_win + 1, t + 1):
            v = 0.0
            for i, wk in w0.items():
                x = rets[i][k]
                if math.isfinite(x):
                    v += wk * x
            pr.append(v)
        sp = stdev(pr) * math.sqrt(252.0)
        scale = min(cap, vol_target / sp) if sp > 1e-12 else 1.0
        out = [0.0] * N
        for i, wk in w0.items():
            out[i] = scale * wk
        return out
    return fn


def make_xsmom_fn(panel, ex_rets, L, frac, vol_target=None, cap=2.0,
                  vol_win=60):
    rets = panel["rets"]; prices = panel["prices"]
    first_valid = panel["first_valid"]; N = len(prices)

    def fn(t):
        elig = []
        for i in range(N):
            fv = first_valid[i]
            if fv is None or t - fv < max(L, 252, vol_win):
                continue
            p1 = prices[i][t]
            p0 = prices[i][t - L]
            if not (math.isfinite(p1) and math.isfinite(p0) and p0 > 0 and p1 > 0):
                continue
            elig.append((p1 / p0 - 1.0, i))
        if len(elig) < 2:
            return [0.0] * N
        elig.sort(key=lambda x: (-x[0], x[1]))
        n = len(elig)
        k = max(1, n // frac)
        k = min(k, n // 2)
        if k < 1:
            return [0.0] * N
        out = [0.0] * N
        for r in range(k):
            out[elig[r][1]] = 0.5 / k
            out[elig[n - 1 - r][1]] = -0.5 / k
        if vol_target is not None:
            pr = []
            for j in range(t - vol_win + 1, t + 1):
                v = 0.0
                for i in range(N):
                    if out[i] and math.isfinite(rets[i][j]):
                        v += out[i] * rets[i][j]
                pr.append(v)
            sp = stdev(pr) * math.sqrt(252.0)
            scale = min(cap, vol_target / sp) if sp > 1e-12 else 1.0
            out = [x * scale for x in out]
        return out
    return fn


def make_bond_carry_fn(panel, ex_rets, bond_syms, yields_map, dff):
    # universe indices for SHY,IEF,TLT and matching yield series
    sym_idx = {s: panel["syms"].index(s) for s in bond_syms if s in panel["syms"]}
    yield_series = {}
    for s in bond_syms:
        sid = yields_map.get(s)
        if sid:
            yield_series[s] = load_fred(sid)
    rets = panel["rets"]; dates = panel["dates"]; ords = panel["ords"]
    first_valid = panel["first_valid"]; N = len(panel["syms"]); vol_win = 60

    def fn(t):
        if t < 61:
            return [0.0] * N
        prev_ord = ords[t - 1]
        dff_v = asof(dff, prev_ord)
        if dff_v is None:
            return [0.0] * N
        scores = []
        for s, i in sym_idx.items():
            fv = first_valid[i]
            if fv is None or t - fv < 252:
                continue
            y = asof(yield_series.get(s, []), prev_ord)
            if y is None:
                continue
            w = rets[i][t - vol_win + 1:t + 1]
            if any(not math.isfinite(x) for x in w):
                continue
            vol = stdev(w) * math.sqrt(252.0)
            if not (vol > 0):
                continue
            scores.append(((y - dff_v) / vol, i))
        if len(scores) < 2:
            return [0.0] * N
        scores.sort(key=lambda x: (-x[0], x[1]))
        out = [0.0] * N
        out[scores[0][1]] = 0.5
        out[scores[-1][1]] = -0.5
        return out
    return fn


# ---------------------------------------------------------------------------
# Backtest engines
# ---------------------------------------------------------------------------

def run_weight_backtest(panel, ex_rets, rebal_set, weight_fn, cost_oneway,
                        borrow_annual, need_contrib=False, cost_mult=1.0):
    dates = panel["dates"]; ords = panel["ords"]; N = len(panel["syms"])
    syms = panel["syms"]; asset_cls = panel["asset_cls"]
    T = len(dates)
    w = [0.0] * N
    net = [0.0] * T; gross = [0.0] * T; cost_a = [0.0] * T
    borrow_a = [0.0] * T; lev = [0.0] * T
    turnover_events = []
    contrib_sym = {s: [0.0] * N for s, _, _ in SPLITS}
    contrib_cls = {s: defaultdict(float) for s, _, _ in SPLITS}
    split_arr = [split_of_date(d) for d in dates]
    for t in range(1, T):
        gr = 0.0
        sp = split_arr[t]
        for i in range(N):
            wi = w[i]
            if wi:
                x = ex_rets[i][t]
                if math.isfinite(x):
                    c = wi * x
                    gr += c
                    if need_contrib and sp is not None:
                        contrib_sym[sp][i] += c
                        contrib_cls[sp][asset_cls[syms[i]]] += c
        short_not = 0.0
        for wi in w:
            if wi < 0:
                short_not -= wi
        cal = ords[t] - ords[t - 1]
        br = short_not * borrow_annual * cost_mult * cal / 365.0
        rt = gr - br
        cost_t = 0.0; turn = 0.0
        if t in rebal_set:
            wn = weight_fn(t)
            turn = sum(abs(wn[i] - w[i]) for i in range(N))
            cost_t = cost_oneway * cost_mult * turn
            rt -= cost_t
            w = wn
            turnover_events.append((dates[t], turn, cost_t))
        net[t] = rt; gross[t] = gr; cost_a[t] = cost_t; borrow_a[t] = br
        lev[t] = sum(abs(x) for x in w)
    c_sym = None; c_cls = None
    if need_contrib:
        c_sym = {}
        c_cls = {}
        for sname, _, _ in SPLITS:
            c_sym[sname] = {syms[i]: contrib_sym[sname][i] for i in range(N)}
            c_cls[sname] = dict(contrib_cls[sname])
    return {"dates": dates, "net": net, "gross": gross, "cost": cost_a,
            "borrow": borrow_a, "lev": lev, "turnover": turnover_events,
            "contrib_sym": c_sym, "contrib_cls": c_cls}


# ---------------------------------------------------------------------------
# FX carry / bond carry panel
# ---------------------------------------------------------------------------

FX_PAIRS = [
    ("EUR", "EURUSD", False), ("GBP", "GBPUSD", False),
    ("CAD", "USDCAD", True), ("JPY", "USDJPY", True),
    ("CHF", "USDCHF", True), ("NZD", "NZDUSD", False),
    ("AUD", "AUDUSD", False),
]
CUR_ORDER = ["USD", "EUR", "GBP", "CAD", "JPY", "CHF", "NZD", "AUD"]
CUR_IDX = {c: i for i, c in enumerate(CUR_ORDER)}


def load_fx_panel(bis_rates):
    pair_dates = {}
    pair_close = {}
    pair_first = {}
    for cur, sym, inv in FX_PAIRS:
        p = DATA / "fx" / f"{sym}.csv"
        dmap = {}
        with p.open(newline="", encoding="utf-8") as f:
            for row in csv.DictReader(f):
                try:
                    v = float(row["close"])
                except ValueError:
                    continue
                if v > 0:
                    dmap[row["date"]] = v
        pair_close[sym] = dmap
        pair_dates[sym] = set(dmap.keys())
        pair_first[sym] = min(dmap) if dmap else None
    dates = sorted(set.intersection(*pair_dates.values()))
    T = len(dates)
    ords = [dord(d) for d in dates]
    # currency USD values
    vals = {}
    for cur, sym, inv in FX_PAIRS:
        vals[cur] = [1.0 / pair_close[sym][d] if inv else pair_close[sym][d]
                     for d in dates]
    vals["USD"] = [1.0] * T
    nonusd = [c for c, _, _ in FX_PAIRS]
    spot = {c: [0.0] * T for c in nonusd}
    for c in nonusd:
        v = vals[c]
        for t in range(1, T):
            spot[c][t] = v[t] / v[t - 1] - 1.0
    pair_closes = {c: [pair_close[sym][d] for d in dates]
                   for c, sym, _ in FX_PAIRS}
    pips = {c: (0.01 if c == "JPY" else 0.0001) for c in nonusd}
    # rates known as of previous FX trading day (for signal at t and accrual at t)
    rate_prev = {c: [None] * T for c in CUR_ORDER}
    for t in range(1, T):
        prev_ord = ords[t - 1]
        for c in CUR_ORDER:
            rate_prev[c][t] = asof(bis_rates.get(c, []), prev_ord)
    print(f"[fx panel] dates={T} {dates[0]}..{dates[-1]}", flush=True)
    return {"dates": dates, "ords": ords, "spot": spot,
            "rate_prev": rate_prev, "pair_closes": pair_closes,
            "pips": pips, "nonusd": nonusd}


def run_fx_carry(fxp, legs, freq, cost_pips, need_contrib=False, cost_mult=1.0):
    dates = fxp["dates"]; ords = fxp["ords"]; T = len(dates)
    nonusd = fxp["nonusd"]; spot = fxp["spot"]
    rate_prev = fxp["rate_prev"]; pcl = fxp["pair_closes"]; pips = fxp["pips"]
    rebal = set(month_end_indices(dates) if freq == "monthly"
                else week_end_indices(dates))
    w = [0.0] * len(nonusd)
    net = [0.0] * T; gross = [0.0] * T; cost_a = [0.0] * T
    carry_a = [0.0] * T; spot_a = [0.0] * T; lev = [0.0] * T
    turnover_events = []
    contrib_cur = {s: defaultdict(float) for s, _, _ in SPLITS}
    split_arr = [split_of_date(d) for d in dates]

    def make_weights(t):
        rv = {}
        for c in CUR_ORDER:
            v = rate_prev[c][t]
            if v is None:
                return [0.0] * len(nonusd)
            rv[c] = v
        order = sorted(CUR_ORDER, key=lambda c: (-rv[c], CUR_IDX[c]))
        w_all = {c: 0.0 for c in CUR_ORDER}
        for c in order[:legs]:
            w_all[c] = 0.5 / legs
        for c in order[-legs:]:
            w_all[c] = -0.5 / legs
        return [w_all[c] for c in nonusd]

    for t in range(1, T):
        cal = ords[t] - ords[t - 1]
        sp = 0.0; ca = 0.0
        usd_r = rate_prev["USD"][t]
        spl = split_arr[t]
        for k, c in enumerate(nonusd):
            wk = w[k]
            if wk:
                sr = wk * spot[c][t]
                r_prev = rate_prev[c][t]
                if r_prev is not None and usd_r is not None:
                    cr = wk * (r_prev - usd_r) / 100.0 * cal / 365.0
                else:
                    cr = 0.0
                sp += sr; ca += cr
                if need_contrib and spl is not None:
                    contrib_cur[spl][c] += sr + cr
        rt = sp + ca
        cost_t = 0.0; turn = 0.0
        if t in rebal:
            wn = make_weights(t)
            for k, c in enumerate(nonusd):
                d = abs(wn[k] - w[k])
                if d:
                    turn += d
                    cost_t += d * (cost_pips * cost_mult) * pips[c] / pcl[c][t]
            rt -= cost_t
            w = wn
            turnover_events.append((dates[t], turn, cost_t))
        net[t] = rt; gross[t] = sp + ca; cost_a[t] = cost_t
        carry_a[t] = ca; spot_a[t] = sp
        lev[t] = sum(abs(x) for x in w)
    c_cur = None
    if need_contrib:
        c_cur = {s: dict(contrib_cur[s]) for s, _, _ in SPLITS}
    return {"dates": dates, "net": net, "gross": gross, "cost": cost_a,
            "borrow": [0.0] * T, "lev": lev, "turnover": turnover_events,
            "carry": carry_a, "spot": spot_a, "contrib_sym": c_cur,
            "contrib_cls": c_cur}


# ---------------------------------------------------------------------------
# Metrics / reporting
# ---------------------------------------------------------------------------

def compute_metrics(res, start, end):
    dates = res["dates"]
    idx = [i for i, d in enumerate(dates) if start <= d <= end]
    if not idx:
        return None
    net = [res["net"][i] for i in idx]
    gross = [res["gross"][i] for i in idx]
    cost = [res["cost"][i] for i in idx]
    borrow = [res["borrow"][i] for i in idx]
    lev = [res["lev"][i] for i in idx]
    n = len(net)
    m = mean(net); sd = stdev(net)
    ann = m * 252.0
    vol = sd * math.sqrt(252.0)
    sharpe = (m / sd * math.sqrt(252.0)) if sd > 0 else 0.0
    # CAGR / maxdd
    eq = 1.0; peak = 1.0; dd = 0.0
    for r in net:
        eq *= (1.0 + r)
        if eq > peak:
            peak = eq
        d = (peak - eq) / peak if peak > 0 else 0.0
        if d > dd:
            dd = d
    cagr = (eq ** (252.0 / n) - 1.0) if eq > 0 else -1.0
    downside = [x for x in net if x < 0]
    dsd = stdev(downside) if len(downside) >= 2 else 0.0
    sortino = (m / dsd * math.sqrt(252.0)) if dsd > 0 else float("nan")
    # monthly
    bym = defaultdict(list)
    for i in idx:
        bym[dates[i][:7]].append(res["net"][i])
    monthly = []
    for k in sorted(bym):
        eqm = 1.0
        for x in bym[k]:
            eqm *= (1.0 + x)
        monthly.append(eqm - 1.0)
    mt = mean(monthly); msd = stdev(monthly)
    mtstat = (mt / msd * math.sqrt(len(monthly))) if msd > 0 else 0.0
    hac = hac_t(net, 5)
    bp = bootstrap_p_pos(monthly, 6, 500)
    # turnover
    turns = [t for d, t, c in res["turnover"] if start <= d <= end]
    years = n / 252.0
    ann_turn = sum(turns) / years if years > 0 else float("nan")
    avg_turn = mean(turns) if turns else 0.0
    return {
        "n_days": n, "ann_return": ann, "cagr": cagr, "ann_vol": vol,
        "sharpe": sharpe, "sortino": sortino, "max_drawdown": dd,
        "calmar": (cagr / dd) if dd > 0 else float("nan"),
        "hit_rate": sum(1 for x in net if x > 0) / n,
        "monthly_t": mtstat, "hac_t": hac, "bootstrap_p_pos": bp,
        "ann_turnover": ann_turn, "avg_turnover_per_rebal": avg_turn,
        "cost_drag_ann": mean(cost) * 252.0,
        "borrow_drag_ann": mean(borrow) * 252.0,
        "gross_ann": mean(gross) * 252.0,
        "avg_leverage": mean(lev),
        "n_rebal": len(turns),
    }


def yearly_returns(res, cost_mult, spec, variant):
    dates = res["dates"]
    by = defaultdict(list)
    for d, r in zip(dates, res["net"]):
        yr = int(d[:4])
        if WF_START_YEAR <= yr <= WF_END_YEAR:
            by[yr].append(r)
    out = []
    for yr in sorted(by):
        eq = 1.0
        for x in by[yr]:
            eq *= (1.0 + x)
        out.append({"spec": spec, "variant": variant, "cost_mult": cost_mult,
                    "year": yr, "net_return": eq - 1.0, "n_days": len(by[yr])})
    return out


def contrib_rows(spec, variant, cost_mult, res):
    rows = []
    if not res.get("contrib_cls"):
        return rows
    for split in ("dev", "val", "legacy"):
        for gtype, dct in (("asset_class", res["contrib_cls"][split]),
                           ("symbol", res.get("contrib_sym", {}).get(split, {}))):
            if not dct:
                continue
            tot = sum(dct.values())
            for k, v in sorted(dct.items(), key=lambda kv: -abs(kv[1])):
                rows.append({
                    "spec": spec, "variant": variant, "cost_mult": cost_mult,
                    "split": split, "group_type": gtype, "group": k,
                    "contribution": v, "share_of_total": (v / tot) if abs(tot) > 1e-15 else float("nan"),
                })
    return rows


def main() -> int:
    t0 = time.time(); OUT.mkdir(parents=True, exist_ok=True)
    dff = load_fred("DFF")
    bis_rates = load_bis_rates()
    etf = load_etf_or_futures_panel("etf")
    fut = load_etf_or_futures_panel("futures_continuous")
    etf_cash = build_cash_daily(etf["dates"], etf["ords"], dff)
    etf_ex = build_ex_rets(etf, etf_cash)
    fut_ex = build_ex_rets(fut, build_cash_daily(fut["dates"], fut["ords"], dff))
    # futures returns are price returns; no cash subtraction (secondary)
    fut_ex = fut["rets"]
    fxp = load_fx_panel(bis_rates)
    print(f"data loaded elapsed={time.time()-t0:.1f}s", flush=True)

    rebal_m_etf = month_end_indices(etf["dates"])
    rebal_w_etf = week_end_indices(etf["dates"])
    rebal_m_fut = month_end_indices(fut["dates"])
    rebal_w_fut = week_end_indices(fut["dates"])

    # spec definitions
    specs = []
    # TSMOM ETF
    for L in (63, 126, 252):
        specs.append({
            "spec": "STC-1A_TSMOM", "variant": f"ETF_L{L}_monthly",
            "params": {"panel": "etf", "L": L, "freq": "monthly"},
            "primary": (L == 252), "gate_group": "STC-1A",
            "cost_primary": True,
        })
    specs.append({
        "spec": "STC-1A_TSMOM", "variant": "ETF_L252_weekly",
        "params": {"panel": "etf", "L": 252, "freq": "weekly"},
        "primary": False, "gate_group": "STC-1A", "cost_primary": False,
    })
    # TSMOM futures secondary
    for L in (63, 126, 252):
        specs.append({
            "spec": "STC-1A_TSMOM_FUT_SEC", "variant": f"FUT_L{L}_monthly",
            "params": {"panel": "futures", "L": L, "freq": "monthly"},
            "primary": False, "gate_group": "STC-1A-fut",
            "cost_primary": False,
        })
    specs.append({
        "spec": "STC-1A_TSMOM_FUT_SEC", "variant": "FUT_L252_weekly",
        "params": {"panel": "futures", "L": 252, "freq": "weekly"},
        "primary": False, "gate_group": "STC-1A-fut", "cost_primary": False,
    })
    # XSMOM ETF
    for L in (63, 126, 252):
        for frac in (10, 5, 3):
            specs.append({
                "spec": "STC-1B_XSMOM", "variant": f"ETF_L{L}_frac{frac}_monthly",
                "params": {"panel": "etf", "L": L, "freq": "monthly", "frac": frac},
                "primary": (L == 252 and frac == 5), "gate_group": "STC-1B",
                "cost_primary": (L == 252 and frac == 5),
            })
    specs.append({
        "spec": "STC-1B_XSMOM", "variant": "ETF_L252_frac5_monthly_vt",
        "params": {"panel": "etf", "L": 252, "freq": "monthly", "frac": 5,
                   "vol_target": 0.10},
        "primary": False, "gate_group": "STC-1B", "cost_primary": False,
    })
    # FX carry
    for legs in (1, 2):
        for freq in ("monthly", "weekly"):
            specs.append({
                "spec": "STC-1C_FX_CARRY", "variant": f"FX_legs{legs}_{freq}",
                "params": {"legs": legs, "freq": freq},
                "primary": (legs == 2 and freq == "monthly"),
                "gate_group": "STC-1C",
                "cost_primary": (legs == 2 and freq == "monthly"),
            })
    # bond carry secondary
    specs.append({
        "spec": "STC-1C_BOND_CARRY_SEC", "variant": "BOND_yieldminudff_vol_ShyIefTlt_monthly",
        "params": {"freq": "monthly"}, "primary": False,
        "gate_group": "STC-1C-bond", "cost_primary": False,
    })

    all_results = {}
    metric_rows = []
    year_rows = []
    contrib_out = []
    # run non-combined specs
    for spec in specs:
        is_primary = spec["primary"]
        mults = list(COST_MULTS_ALL)
        if spec["cost_primary"]:
            mults = list(COST_MULTS_PRIMARY)
        for cm in mults:
            if spec["spec"] == "STC-1C_FX_CARRY":
                res = run_fx_carry(fxp, spec["params"]["legs"],
                                   spec["params"]["freq"], 1.2,
                                   need_contrib=(cm == 1.0), cost_mult=cm)
            elif spec["spec"] == "STC-1C_BOND_CARRY_SEC":
                fn_b = make_bond_carry_fn(
                    etf, etf_ex, ["SHY", "IEF", "TLT"],
                    {"SHY": "DGS2", "IEF": "DGS10", "TLT": "DGS30"}, dff)
                res = run_weight_backtest(
                    etf, etf_ex, set(month_end_indices(etf["dates"])), fn_b,
                    0.0005, 0.005, need_contrib=False, cost_mult=cm)
            elif spec["params"]["panel"] == "etf":
                p = spec["params"]
                if spec["spec"] == "STC-1A_TSMOM":
                    fn = make_tsmom_fn(etf, etf_ex, p["L"])
                    rb = set(rebal_m_etf if p["freq"] == "monthly" else rebal_w_etf)
                else:
                    fn = make_xsmom_fn(etf, etf_ex, p["L"], p["frac"],
                                       vol_target=p.get("vol_target"))
                    rb = set(rebal_m_etf)
                res = run_weight_backtest(etf, etf_ex, rb, fn, 0.0005, 0.005,
                                          need_contrib=(cm == 1.0), cost_mult=cm)
            else:
                p = spec["params"]
                fn = make_tsmom_fn(fut, fut_ex, p["L"]) if spec["spec"].startswith("STC-1A") else \
                     make_xsmom_fn(fut, fut_ex, p["L"], 5)
                rb = set(rebal_m_fut if p["freq"] == "monthly" else rebal_w_fut)
                res = run_weight_backtest(fut, fut_ex, rb, fn, 0.0005, 0.0,
                                          need_contrib=False, cost_mult=cm)
            all_results[(spec["spec"], spec["variant"], cm)] = res
            for spname, st, en in SPLITS:
                met = compute_metrics(res, st, en)
                if met:
                    row = {"spec": spec["spec"], "variant": spec["variant"],
                           "primary_variant": is_primary,
                           "cost_mult": cm, "split": spname, "start": st,
                           "end": en}
                    row.update(met)
                    metric_rows.append(row)
            if cm == 1.0:
                year_rows.extend(yearly_returns(res, cm, spec["spec"],
                                                spec["variant"]))
                contrib_out.extend(contrib_rows(spec["spec"], spec["variant"],
                                                cm, res))
        if spec["spec"] == "STC-1A_TSMOM" and spec["variant"] == "ETF_L252_monthly":
            print(f"primary TSMOM done elapsed={time.time()-t0:.1f}s", flush=True)

    # Combined sleeves: primary TSMOM/XSMOM/FX carry net returns by date
    def combine_variants(cm):
        out = []
        t_res = all_results[("STC-1A_TSMOM", "ETF_L252_monthly", cm)]
        x_res = all_results[("STC-1B_XSMOM", "ETF_L252_frac5_monthly", cm)]
        c_res = all_results[("STC-1C_FX_CARRY", "FX_legs2_monthly", cm)]
        maps = []
        for r in (t_res, x_res, c_res):
            maps.append({d: v for d, v in zip(r["dates"], r["net"])})
        dates = sorted(set(maps[0]) & set(maps[1]) & set(maps[2]))
        T = len(dates)
        sleeve_rets = [[maps[s][d] for d in dates] for s in range(3)]
        ords = [dord(d) for d in dates]
        rebal = set(month_end_indices(dates))
        spec_defs = [
            ("COMBINED_primary_invvol_VT10_cap2", [0, 1, 2], "invvol"),
            ("COMBINED_equal_weight_VT10_cap2", [0, 1, 2], "equal"),
            ("COMBINED_trend_only_invvol_VT10_cap2", [0, 1], "invvol"),
        ]
        for vname, sleeves, method in spec_defs:
            nsl = len(sleeves)
            w = [0.0] * nsl
            net = [0.0] * T; gross = [0.0] * T; cost_a = [0.0] * T
            lev = [0.0] * T; turnover_events = []
            contrib_sl = {s: [0.0] * nsl for s, _, _ in SPLITS}
            split_arr = [split_of_date(d) for d in dates]
            for t in range(1, T):
                gr = 0.0; sp = split_arr[t]
                for s in range(nsl):
                    if w[s]:
                        gr += w[s] * sleeve_rets[sleeves[s]][t]
                        if sp is not None:
                            contrib_sl[sp][s] += w[s] * sleeve_rets[sleeves[s]][t]
                rt = gr; cost_t = 0.0; turn = 0.0
                if t in rebal:
                    # compute sleeve vols from trailing 60 days
                    vols = []
                    for s in range(nsl):
                        xs = sleeve_rets[sleeves[s]][t - 59:t + 1]
                        vols.append(stdev(xs) * math.sqrt(252.0))
                    if method == "invvol":
                        inv = [1.0 / v if v > 1e-12 else 0.0 for v in vols]
                        ssum = sum(inv)
                        v = [x / ssum for x in inv] if ssum > 0 else [1.0 / nsl] * nsl
                    else:
                        v = [1.0 / nsl] * nsl
                    # combined trailing vol using fixed v
                    pr = []
                    for k in range(t - 59, t + 1):
                        pval = 0.0
                        for s in range(nsl):
                            pval += v[s] * sleeve_rets[sleeves[s]][k]
                        pr.append(pval)
                    spv = stdev(pr) * math.sqrt(252.0)
                    scale = min(2.0, 0.10 / spv) if spv > 1e-12 else 1.0
                    wn = [scale * v[s] for s in range(nsl)]
                    turn = sum(abs(wn[s] - w[s]) for s in range(nsl))
                    cost_t = 0.0005 * cm * turn
                    rt -= cost_t
                    w = wn
                    turnover_events.append((dates[t], turn, cost_t))
                net[t] = rt; gross[t] = gr; cost_a[t] = cost_t
                lev[t] = sum(abs(x) for x in w)
            res = {"dates": dates, "net": net, "gross": gross, "cost": cost_a,
                   "borrow": [0.0] * T, "lev": lev,
                   "turnover": turnover_events,
                   "contrib_cls": {s: {["TSMOM", "XSMOM", "FX_CARRY"][sleeves[k]]:
                                       contrib_sl[s][k] for k in range(nsl)}
                                   for s, _, _ in SPLITS},
                   "contrib_sym": {s: {["TSMOM", "XSMOM", "FX_CARRY"][sleeves[k]]:
                                       contrib_sl[s][k] for k in range(nsl)}
                                   for s, _, _ in SPLITS}}
            out.append((vname, res))
        return out

    combined_specs = {"COMBINED_primary_invvol_VT10_cap2": True,
                      "COMBINED_equal_weight_VT10_cap2": False,
                      "COMBINED_trend_only_invvol_VT10_cap2": False}
    for cm in COST_MULTS_PRIMARY:
        for vname, res in combine_variants(cm):
            all_results[("STC-1D_COMBINED", vname, cm)] = res
            for spname, st, en in SPLITS:
                met = compute_metrics(res, st, en)
                if met:
                    row = {"spec": "STC-1D_COMBINED", "variant": vname,
                           "primary_variant": combined_specs[vname],
                           "cost_mult": cm, "split": spname, "start": st,
                           "end": en}
                    row.update(met)
                    metric_rows.append(row)
            if cm == 1.0:
                year_rows.extend(yearly_returns(res, cm, "STC-1D_COMBINED", vname))
                contrib_out.extend(contrib_rows("STC-1D_COMBINED", vname, cm, res))
        if cm == 1.0:
            # correlations among primary sleeves
            t_res = all_results[("STC-1A_TSMOM", "ETF_L252_monthly", cm)]
            x_res = all_results[("STC-1B_XSMOM", "ETF_L252_frac5_monthly", cm)]
            c_res = all_results[("STC-1C_FX_CARRY", "FX_legs2_monthly", cm)]
            maps = [{d: v for d, v in zip(r["dates"], r["net"])}
                    for r in (t_res, x_res, c_res)]
            cdates = sorted(set(maps[0]) & set(maps[1]) & set(maps[2]))
            corr_rows = []
            for spname, st, en in SPLITS:
                idx = [i for i, d in enumerate(cdates) if st <= d <= en]
                arrs = [[maps[k][cdates[i]] for i in idx] for k in range(3)]
                names = ["TSMOM", "XSMOM", "FX_CARRY"]
                for a in range(3):
                    for b in range(3):
                        xa, xb = arrs[a], arrs[b]
                        ma, mb = mean(xa), mean(xb)
                        num = sum((xa[i] - ma) * (xb[i] - mb) for i in range(len(xa)))
                        da = math.sqrt(sum((x - ma) ** 2 for x in xa))
                        db = math.sqrt(sum((x - mb) ** 2 for x in xb))
                        corr_rows.append({"split": spname, "sleeve_a": names[a],
                                          "sleeve_b": names[b],
                                          "corr": num / (da * db) if da > 0 and db > 0 else float("nan")})
            with (OUT / "stc1_sleeve_correlations.csv").open(
                    "w", newline="", encoding="utf-8") as f:
                w = csv.DictWriter(f, fieldnames=["split", "sleeve_a", "sleeve_b", "corr"])
                w.writeheader(); w.writerows(corr_rows)

    # XSMOM rank IC primary
    ic_rows = []
    panel = etf
    L = 252
    me = month_end_indices(etf["dates"])
    for k, t in enumerate(me):
        if k + 1 >= len(me):
            continue
        tnext = me[k + 1]
        scores = []; fwd = []
        for i in range(len(panel["syms"])):
            fv = panel["first_valid"][i]
            if fv is None or t - fv < max(L, 252, 60):
                continue
            p0 = panel["prices"][i][t - L]; p1 = panel["prices"][i][t]
            p2 = panel["prices"][i][tnext]
            if not all(math.isfinite(x) and x > 0 for x in (p0, p1, p2)):
                continue
            scores.append(p1 / p0 - 1.0)
            fwd.append(p2 / p1 - 1.0)
        if len(scores) >= 3:
            dd = panel["dates"][t]
            spn = split_of_date(dd)
            if spn:
                ic_rows.append({"date": dd, "split": spn, "n_assets": len(scores),
                                "rank_ic": spearman(scores, fwd)})
    with (OUT / "stc1_xsmom_rank_ic.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["date", "split", "n_assets", "rank_ic"])
        w.writeheader(); w.writerows(ic_rows)

    # write metrics row CSVs
    def write_csv(name, rows):
        if not rows:
            return
        keys = []
        for r in rows:
            for k in r:
                if k not in keys:
                    keys.append(k)
        with (OUT / name).open("w", newline="", encoding="utf-8") as f:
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

    write_csv("stc1_results.csv", metric_rows)
    write_csv("stc1_yearly_returns.csv", year_rows)
    write_csv("stc1_contributions.csv", contrib_out)

    # gate check for primary variants (cost_mult 1 and 2)
    def getm(spec, variant, cm, split):
        for r in metric_rows:
            if (r["spec"] == spec and r["variant"] == variant and
                    abs(r["cost_mult"] - cm) < 1e-9 and r["split"] == split):
                return r
        return None

    gate_defs = [
        ("STC-1A", "STC-1A_TSMOM", "ETF_L252_monthly"),
        ("STC-1B", "STC-1B_XSMOM", "ETF_L252_frac5_monthly"),
        ("STC-1C", "STC-1C_FX_CARRY", "FX_legs2_monthly"),
        ("STC-1D", "STC-1D_COMBINED", "COMBINED_primary_invvol_VT10_cap2"),
    ]
    gate_rows = []
    for group, spec, var in gate_defs:
        checks = {}
        for cm in (1.0, 2.0):
            for split in ("val", "legacy"):
                m = getm(spec, var, cm, split)
                checks[f"c{cm}_val_pos_sharpe" if split == "val" else f"c{cm}_legacy_pos_sharpe"] = bool(m and m["sharpe"] > 0)
                checks[f"c{cm}_val_pos_return" if split == "val" else f"c{cm}_legacy_pos_return"] = bool(m and m["ann_return"] > 0)
        # WF years positive at primary cost
        yrs = [r for r in year_rows if r["spec"] == spec and r["variant"] == var
               and abs(r["cost_mult"] - 1.0) < 1e-9]
        nyr = len(yrs); posyr = sum(1 for r in yrs if r["net_return"] > 0)
        checks["wf_years_pos_ge60pct"] = bool(nyr > 0 and posyr / nyr >= 0.60)
        # concentration (val & legacy) from contributions
        for split in ("val", "legacy"):
            cr = [r for r in contrib_out if r["spec"] == spec and r["variant"] == var
                  and abs(r["cost_mult"] - 1.0) < 1e-9 and r["split"] == split
                  and r["group_type"] in ("asset_class", "sleeve")
                  or (r["spec"] == spec and r["variant"] == var and
                      abs(r["cost_mult"] - 1.0) < 1e-9 and r["split"] == split
                      and r["group_type"] == "asset_class")]
            # prefer asset_class; combined contributions are asset_class=sleeve names
            cr = [r for r in contrib_out if r["spec"] == spec and r["variant"] == var
                  and abs(r["cost_mult"] - 1.0) < 1e-9 and r["split"] == split
                  and r["group_type"] == "asset_class"]
            tot = sum(r["contribution"] for r in cr)
            maxshare = max((abs(r["contribution"]) / abs(tot) for r in cr), default=float("nan")) if abs(tot) > 1e-15 else float("nan")
            checks[f"{split}_asset_class_max_share_le_50pct"] = bool(abs(tot) > 1e-15 and maxshare <= 0.50)
        if group == "STC-1D":
            # combined must improve OOS Sharpe and/or maxDD vs best sleeve
            for split in ("val", "legacy"):
                comp = getm(spec, var, 1.0, split)
                sleeves = [getm(s, v, 1.0, split) for s, v in
                           [("STC-1A_TSMOM", "ETF_L252_monthly"),
                            ("STC-1B_XSMOM", "ETF_L252_frac5_monthly"),
                            ("STC-1C_FX_CARRY", "FX_legs2_monthly")]]
                best_sh = max((x["sharpe"] for x in sleeves if x), default=float("nan"))
                checks[f"{split}_combined_beats_best_sharpe"] = bool(comp and comp["sharpe"] > best_sh)
        passed = all(checks.values())
        gate_rows.append({"group": group, "spec": spec, "variant": var,
                          "checks": len(checks), "passed_checks": sum(1 for v in checks.values() if v),
                          "overall_passed": passed,
                          **{k: v for k, v in checks.items()}})
    write_csv("stc1_gates.csv", gate_rows)

    # report
    def fn(v, nd=4):
        if isinstance(v, float):
            if not math.isfinite(v): return ""
            return f"{v:.{nd}f}"
        return str(v)

    rep = [
        "# STC-1 — Multi-market slow trend & carry evaluation",
        "",
        "Pre-registered STC-1 protocol (`research/stc/2026-12-28-STC-1-protocol.md`). Data verified in `data/research/stc/qa/DATA_QA.md`. ETF primary total-return panel; futures unadjusted continuous secondary only; FX carry BIS policy rates; bond carry proxy secondary. No PnL/strategy promotion.",
        "",
        "## Primary specs — split metrics at cost_mult=1 and 2",
        "",
        "| spec | variant | cost_mult | split | n | ann ret | vol | Sharpe | maxDD | Calmar | ann turnover | cost drag | HAC t | boot p |",
        "|---|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for group, spec, var in gate_defs:
        for cm in (1.0, 2.0):
            for sp in ("dev", "val", "legacy"):
                m = getm(spec, var, cm, sp)
                if m:
                    rep.append(f"| {group} | {var} | {cm} | {sp} | {m['n_days']} "
                               f"| {fn(m['ann_return'])} | {fn(m['ann_vol'])} "
                               f"| {fn(m['sharpe'])} | {fn(m['max_drawdown'])} "
                               f"| {fn(m['calmar'])} | {fn(m['ann_turnover'],2)} "
                               f"| {fn(m['cost_drag_ann'])} | {fn(m['hac_t'],2)} "
                               f"| {fn(m['bootstrap_p_pos'])} |")
    rep += ["", "## Primary gates (pre-registered)", ""]
    for g in gate_rows:
        rep.append(f"- **{g['group']} {g['variant']}**: "
                   f"{'PASSED' if g['overall_passed'] else 'FAILED'} "
                   f"({g['passed_checks']}/{g['checks']} checks; details in `stc1_gates.csv`).")
    # full-grid summary + per-year primary
    rep += ["", "## Full-grid summary (all variants/splits/cost multiples in `stc1_results.csv`)", ""]
    byspec = defaultdict(list)
    for r in metric_rows:
        if r["split"] == "val" and abs(r["cost_mult"] - 1.0) < 1e-9:
            byspec[r["spec"]].append(r)
    rep += ["| spec | variants (val cost1) | mean Sharpe | positive variants |",
            "|---|---:|---:|---:|"]
    for sp, rs in byspec.items():
        sh = [x["sharpe"] for x in rs]
        rep.append(f"| {sp} | {len(rs)} | {fn(mean(sh))} | "
                   f"{sum(1 for x in sh if x > 0)}/{len(sh)} |")
    rep += ["", "## Primary variants — yearly net returns", ""]
    for group, spec, var in gate_defs:
        ys = [r for r in year_rows if r["spec"] == spec and r["variant"] == var
              and abs(r["cost_mult"] - 1.0) < 1e-9]
        rep.append(f"- {group} {var}: " + ", ".join(
            f"{r['year']}:{r['net_return']*100:.1f}%" for r in ys))
    rep += ["", "## XSMOM rank IC by split (monthly next-month asset returns)", ""]
    for spname, st, en in SPLITS:
        ics = [r["rank_ic"] for r in ic_rows if r["split"] == spname]
        if ics:
            rep.append(f"- {spname}: n={len(ics)} mean IC={fn(mean(ics))} "
                       f"t={fn(mean(ics)/stdev(ics)*math.sqrt(len(ics)) if stdev(ics)>0 else 0,2)}")
    rep += ["", "## Correlation matrix among primary sleeves (daily net returns)", ""]
    try:
        corr_rows = list(csv.DictReader((OUT / "stc1_sleeve_correlations.csv").open(
            newline="", encoding="utf-8")))
        for sp in ("val", "legacy"):
            rep.append(f"- {sp}: " + ", ".join(
                f"{r['sleeve_a']}-{r['sleeve_b']} {float(r['corr']):.3f}"
                for r in corr_rows if r["split"] == sp and r["sleeve_a"] <= r["sleeve_b"]))
    except Exception:
        pass
    rep += [
        "",
        "## Limitations",
        "",
        "- ETF adjusted closes from Yahoo (vendor-adjusted total return; current-liquid universe survivorship bias); no bid-ask/tick execution; costs are 5 bps one-way primary + short borrow 50 bps/yr primary, stress 2x/4x.",
        "- Futures continuous series are unadjusted for rolls and excluded from primary gates (secondary robustness only; price returns, 5 bps one-way, no borrow).",
        "- FX carry uses BIS policy-rate proxy and Yahoo FX spot closes; no broker swap/rollover; costs 1.2 pips (stress 2x/4x). Bond carry proxy uses FRED yields/DFF and only SHY/IEF/TLT; commodity term-structure carry data-blocked.",
        "- Combined sleeves use primary sleeve net returns on common dates; combined-level reallocation cost is a 5 bps-per-unit approximation; gross/net leverage and vol-target caps documented in protocol.",
        "- All full-grid results retained; no post-hoc selection/promotion; 2027+ is future lockbox. Backtests are research evaluation only, not EA promotion.",
        "",
    ]
    (OUT / "stc1_report.md").write_text("\n".join(rep) + "\n", encoding="utf-8")
    print(f"Wrote STC-1 outputs elapsed={time.time()-t0:.1f}s", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
