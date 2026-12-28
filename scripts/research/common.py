#!/usr/bin/env python3
"""Shared stdlib-only helpers for offline strategy research.

Data lives under data/research/ (gitignored):
  bars/   research_bars_<symbol>_<tf>.csv from ResearchBarExport.mq5
  news/   fvg_news.csv calendar snapshot

All studies use the 2022-2026 MT5 history. Default split windows:
  dev     2022-01-01 .. 2023-12-31
  val     2024-01-01 .. 2025-12-31
  holdout 2026-01-01 .. 2026-12-26
"""
from __future__ import annotations

import csv
import json
import math
import random
import statistics
from datetime import date
from pathlib import Path
from typing import Sequence

ROOT = Path(__file__).resolve().parents[2]
BARS_DIR = ROOT / "data/research/bars"
NEWS_FILE = ROOT / "data/research/news/fvg_news.csv"
OUT_ROOT = ROOT / "data/research"

FX_SYMBOLS = ["EURUSD", "GBPUSD", "USDCAD", "USDJPY", "USDCHF", "NZDUSD", "AUDUSD"]
PIP_SIZE = {"USDJPY": 0.01, "USDCHF": 0.0001, "USDCAD": 0.0001,
            "EURUSD": 0.0001, "GBPUSD": 0.0001, "AUDUSD": 0.0001, "NZDUSD": 0.0001}

SPLITS: list[tuple[str, int, int]] = [
    ("dev", 20220101, 20240101),
    ("val", 20240101, 20260101),
    ("holdout", 20260101, 20261231),
]

# Hours per day for annualisation of bar returns.
BARS_PER_DAY = {"D1": 1, "H4": 6, "H1": 24, "M15": 96, "M5": 288}
TRADING_DAYS_PER_YEAR = 252


def split_of(day: int) -> str:
    """Return dev/val/holdout for a YYYYMMDD day key."""
    for name, start, end in SPLITS:
        if start <= day < end:
            return name
    return "out"


def bar_path(symbol: str, timeframe: str, bars_dir: Path = BARS_DIR) -> Path:
    return bars_dir / f"research_bars_{symbol}_{timeframe}.csv"


def day_to_date(day: int) -> date:
    y, m, d = day // 10000, (day // 100) % 100, day % 100
    return date(y, m, d)


def date_to_day(y: int, m: int, d: int) -> int:
    return y * 10000 + m * 100 + d


# ---------------------------------------------------------------------------
# CSV loading
# ---------------------------------------------------------------------------

def _ts_day(s: str) -> int:
    """'YYYY.MM.DD HH:MM:SS' -> YYYYMMDD int."""
    return int(s[0:4] + s[5:7] + s[8:10])


def _ts_min(s: str) -> int:
    """'YYYY.MM.DD HH:MM:SS' -> minute of day."""
    return int(s[11:13]) * 60 + int(s[14:16])


def load_intraday_bars(path: Path, with_ny: bool = True) -> list[tuple[int, int, float, float, float, float, int]]:
    """Load M5 (or similar) bars as (ny_day, ny_min, o, h, l, c, tick_volume).

    Uses time_ny when present (session studies); otherwise falls back to
    time_server. File order is preserved (chronological).
    """
    out: list[tuple[int, int, float, float, float, float, int]] = []
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        tcol = "time_ny" if with_ny and "time_ny" in (reader.fieldnames or []) else "time_server"
        for r in reader:
            ts = r[tcol]
            day = _ts_day(ts)
            minute = _ts_min(ts)
            out.append((
                day, minute,
                float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]),
                int(float(r.get("tick_volume") or 0)),
            ))
    return out


def load_series(path: Path, use_ny: bool = False) -> list[tuple[str, int, float]]:
    """Load (timestamp_string, day_int, close) for momentum studies.

    Uses time_server by default so D1 bars keep their broker trading-day label.
    """
    out: list[tuple[str, int, float]] = []
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        tcol = "time_ny" if use_ny and "time_ny" in (reader.fieldnames or []) else "time_server"
        for r in reader:
            ts = r[tcol]
            out.append((ts, _ts_day(ts), float(r["close"])))
    return out


def load_d1_bars(path: Path) -> list[tuple[int, float, float, float, float]]:
    """Load D1 bars as (server_day, open, high, low, close)."""
    out = []
    with path.open(newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        for r in reader:
            day = _ts_day(r["time_server"])
            out.append((day, float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])))
    return out


def load_news(path: Path = NEWS_FILE) -> list[dict]:
    rows = []
    with path.open(newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            r["ny_day"] = _ts_day(r["ny_time"])
            r["ny_min"] = _ts_min(r["ny_time"])
            rows.append(r)
    return rows


# ---------------------------------------------------------------------------
# Statistics
# ---------------------------------------------------------------------------

def mean(xs: Sequence[float]) -> float:
    return sum(xs) / len(xs) if xs else 0.0


def stdev(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return 0.0
    return statistics.stdev(xs)


def t_stat(xs: Sequence[float]) -> float:
    if len(xs) < 2:
        return 0.0
    sd = stdev(xs)
    if sd == 0:
        return 0.0
    return mean(xs) / (sd / math.sqrt(len(xs)))


def percentile(sorted_xs: Sequence[float], p: float) -> float:
    if not sorted_xs:
        return 0.0
    k = (len(sorted_xs) - 1) * p
    lo = int(math.floor(k))
    hi = int(math.ceil(k))
    if lo == hi:
        return sorted_xs[lo]
    return sorted_xs[lo] * (hi - k) + sorted_xs[hi] * (k - lo)


def bootstrap_ci(values: Sequence[float], n_boot: int = 2000, seed: int = 42,
                 alpha: float = 0.05) -> tuple[float, float]:
    """iid bootstrap confidence interval for the mean."""
    if not values:
        return (0.0, 0.0)
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(n_boot):
        s = 0.0
        for _ in range(n):
            s += values[rng.randrange(n)]
        means.append(s / n)
    means.sort()
    return (percentile(means, alpha / 2), percentile(means, 1 - alpha / 2))


def bootstrap_mean_se(values: Sequence[float], n_boot: int = 1000, seed: int = 42) -> float:
    if not values:
        return 0.0
    rng = random.Random(seed)
    n = len(values)
    means = []
    for _ in range(n_boot):
        means.append(sum(values[rng.randrange(n)] for _ in range(n)) / n)
    return stdev(means)


def correlation(xs: Sequence[float], ys: Sequence[float]) -> float:
    n = min(len(xs), len(ys))
    if n < 2:
        return 0.0
    mx, my = mean(xs[:n]), mean(ys[:n])
    num = sum((xs[i] - mx) * (ys[i] - my) for i in range(n))
    dx = math.sqrt(sum((xs[i] - mx) ** 2 for i in range(n)))
    dy = math.sqrt(sum((ys[i] - my) ** 2 for i in range(n)))
    if dx == 0 or dy == 0:
        return 0.0
    return num / (dx * dy)


def max_drawdown(equity: Sequence[float]) -> tuple[float, float]:
    """Return (max drawdown fraction, max drawdown absolute) from an equity curve."""
    if not equity:
        return (0.0, 0.0)
    peak = equity[0]
    max_dd = 0.0
    max_dd_abs = 0.0
    for v in equity:
        if v > peak:
            peak = v
        dd = (peak - v) / peak if peak > 0 else 0.0
        if dd > max_dd:
            max_dd = dd
        if peak - v > max_dd_abs:
            max_dd_abs = peak - v
    return (max_dd, max_dd_abs)


def cumulative_max_drawdown(values: Sequence[float]) -> float:
    """Max peak-to-trough decline of a cumulative sum series (e.g. R multiples)."""
    peak = 0.0
    cum = 0.0
    max_dd = 0.0
    for v in values:
        cum += v
        if cum > peak:
            peak = cum
        if peak - cum > max_dd:
            max_dd = peak - cum
    return max_dd


def profit_factor(rs: Sequence[float]) -> float:
    wins = sum(r for r in rs if r > 0)
    losses = -sum(r for r in rs if r < 0)
    if losses == 0:
        return float("inf") if wins > 0 else 0.0
    return wins / losses


def annualised_sharpe(returns: Sequence[float], periods_per_year: float) -> float:
    if len(returns) < 2:
        return 0.0
    sd = stdev(returns)
    if sd == 0:
        return 0.0
    return mean(returns) / sd * math.sqrt(periods_per_year)


def equity_curve(returns: Sequence[float], start: float = 1.0) -> list[float]:
    eq = [start]
    cur = start
    for r in returns:
        cur *= (1.0 + r)
        eq.append(cur)
    return eq


# ---------------------------------------------------------------------------
# Output helpers
# ---------------------------------------------------------------------------

def write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None) -> None:
    if not rows:
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = fieldnames or list(rows[0].keys())
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def write_json(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, default=str), encoding="utf-8")


def fmt(x: float, nd: int = 3) -> str:
    if x == float("inf"):
        return "inf"
    if abs(x) >= 10000:
        return f"{x:.0f}"
    return f"{x:.{nd}f}"
