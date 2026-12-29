"""Model/cache persistence and runtime 15m panel/feature context."""
from __future__ import annotations

import csv
import gzip
import json
import math
import os
import tempfile
from bisect import bisect_left, bisect_right
from datetime import date
from pathlib import Path
from typing import Any

from . import wavelet as WV
from .bars import PanelData, panel_from_rows
from .ce2 import compute_hmm_on_slice
from .mr5b import feature_row_at, quad_values
from .timeutil import EPOCH_ORD

FEATURE_CACHE_HEADER = ["day", "minute", "lrv1", "lrv15", "lrv1h", "lrv1d",
                        *[f"lw{j}" for j in range(1, 11)],
                        "p_multi_vol", "p_single_1d"]
PANEL_CACHE_HEADER = ["day", "minute", "ret1", "rv1", "ret15", "rv15"]


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp",
                               dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def atomic_write_json(path: Path, obj: Any) -> None:
    atomic_write_text(path, json.dumps(obj, indent=2, sort_keys=True, allow_nan=False))


def atomic_write_gzip_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp",
                               dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as raw:
            with gzip.GzipFile(fileobj=raw, mode="wb", compresslevel=6) as gz:
                gz.write(text.encode("utf-8"))
            raw.flush()
            os.fsync(raw.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def model_path(state_dir: Path, logical: str) -> Path:
    return state_dir / "models" / f"{logical}.json"


def panel_cache_path(state_dir: Path, logical: str) -> Path:
    return state_dir / "cache" / f"{logical}_panel.csv.gz"


def feature_cache_path(state_dir: Path, logical: str) -> Path:
    return state_dir / "cache" / f"{logical}_features.csv.gz"


def panel_state_path(state_dir: Path, logical: str) -> Path:
    return state_dir / "cache" / f"{logical}_panel_state.json"


def load_symbol_model(state_dir: Path, logical: str) -> dict[str, Any] | None:
    p = model_path(state_dir, logical)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _day_to_ord(day_int: int) -> int:
    y = day_int // 10000
    m = (day_int // 100) % 100
    d = day_int % 100
    return date(y, m, d).toordinal()


def write_panel_cache(path: Path, panel: PanelData, start: int) -> None:
    rows = panel.to_recent_rows(start)
    lines = [",".join(PANEL_CACHE_HEADER)]
    for r in rows:
        lines.append(",".join(str(v) for v in r))
    atomic_write_gzip_text(path, "\n".join(lines) + "\n")


def load_panel_cache(path: Path) -> PanelData:
    rows = []
    if not path.exists():
        return PanelData()
    try:
        with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
            r = csv.reader(f)
            header = next(r, None)
            for row in r:
                if len(row) >= 6:
                    rows.append([int(row[0]), int(row[1]),
                                 float(row[2]), float(row[3]),
                                 float(row[4]), float(row[5])])
    except Exception:
        return PanelData()
    return panel_from_rows(rows)


def write_feature_cache(path: Path, keys: list[int], rows: list[list[float]]) -> None:
    lines = [",".join(FEATURE_CACHE_HEADER)]
    for k, row in zip(keys, rows):
        day_ord, minute = k // 1440, k % 1440
        d = date.fromordinal(day_ord)
        ds = d.year * 10000 + d.month * 100 + d.day
        vals = [ds, minute] + [round(float(v), 8) for v in row]
        lines.append(",".join(str(v) for v in vals))
    atomic_write_gzip_text(path, "\n".join(lines) + "\n")


def load_feature_cache(path: Path) -> tuple[list[int], list[list[float]]]:
    keys: list[int] = []
    rows: list[list[float]] = []
    if not path.exists():
        return keys, rows
    try:
        with gzip.open(path, "rt", newline="", encoding="utf-8") as f:
            r = csv.reader(f)
            header = next(r, None)
            for row in r:
                if len(row) < 2 + 16:
                    continue
                day_ord = _day_to_ord(int(row[0]))
                keys.append(day_ord * 1440 + int(row[1]))
                rows.append([float(v) for v in row[2:]])
    except Exception:
        return [], []
    return keys, rows


class FeatureLookup:
    """Sorted per-interval recent volatility feature rows for event-time lookup."""

    def __init__(self, keys: list[int], rows: list[list[float]],
                 keep_intervals: int = 6500):
        self.keys = list(keys)
        self.rows = list(rows)
        self.keep = max(500, int(keep_intervals))

    def append(self, key: int, row: list[float]) -> None:
        if self.keys and key <= self.keys[-1]:
            # replace if same key (recomputation)
            if key == self.keys[-1]:
                self.rows[-1] = row
                return
            # out of order: insert via bisect
            i = bisect_right(self.keys, key)
            self.keys.insert(i, key)
            self.rows.insert(i, row)
        else:
            self.keys.append(key)
            self.rows.append(row)
        if len(self.keys) > self.keep + 500:
            drop = len(self.keys) - self.keep
            self.keys = self.keys[drop:]
            self.rows = self.rows[drop:]

    def row_to_feat(self, row: list[float]) -> dict[str, float]:
        f: dict[str, float] = {
            "lrv1": row[0], "lrv15": row[1], "lrv1h": row[2], "lrv1d": row[3],
        }
        for j in range(10):
            f[f"lw{j + 1}"] = row[4 + j]
        f["p_multi_vol"] = row[14]
        f["p_single_1d"] = row[15]
        q = quad_values(f["lrv1"], f["lrv15"], f["lrv1h"], f["lrv1d"])
        names = ["quad_sq_lrv1", "quad_sq_lrv15", "quad_sq_lrv1h", "quad_sq_lrv1d",
                 "quad_lrv1_lrv15", "quad_lrv1_lrv1h", "quad_lrv1_lrv1d",
                 "quad_lrv15_lrv1h", "quad_lrv15_lrv1d", "quad_lrv1h_lrv1d"]
        for nm, val in zip(names, q):
            f[nm] = val
        return f

    def lookup_for_event(self, event_key: int) -> dict[str, float] | None:
        if not self.keys:
            return None
        limit = ((event_key + 1) // 15) * 15 - 15
        i = bisect_right(self.keys, limit) - 1
        if i < 0:
            return None
        return self.row_to_feat(self.rows[i])


class PanelContext:
    """Runtime recent 15m panel + feature maintenance for one symbol."""

    def __init__(self, model: dict[str, Any], panel: PanelData,
                 feature_keys: list[int], feature_rows: list[list[float]],
                 hmm_artifact: dict[str, Any] | None, logical: str):
        self.model = model
        self.panel = panel
        ps = model.get("panel_state", {})
        self.first_global_index = int(ps.get("first_global_index", max(0, int(ps.get("n_total", len(panel))) - len(panel))))
        self.warmup = int(ps.get("warmup", 7352))
        self.stride = int(ps.get("stride", 8))
        self.J = int(ps.get("wavelet_levels", 10))
        self.W = int(ps.get("wavelet_window", 96))
        self.keep_panel = int(ps.get("keep_panel", 7600))
        self.keep_features = int(ps.get("keep_features", 6500))
        self.hmm_artifact = hmm_artifact
        self.logical = logical
        self.features = FeatureLookup(feature_keys, feature_rows, self.keep_features)
        self.last_interval_key = int(self.panel.key[-1]) if len(self.panel) else 0
        self.next_scan_key = self.last_interval_key + 15 if self.last_interval_key else 0
        self.cur_bucket_id: int | None = None
        self.cur_bucket: list[tuple[int, float]] = []
        self.last_feat: dict[str, float] | None = None
        self.last_feat_key: int = 0
        self.new_intervals_since_save = 0
        if self.features.keys:
            self.last_feat_key = self.features.keys[-1]
            self.last_feat = self.features.row_to_feat(self.features.rows[-1])
        elif len(panel):
            # compute feature at last interval if none cached
            self.recompute_and_append(new_indices=[len(panel) - 1])

    def panel_feature_lookup(self, event_key: int) -> dict[str, float] | None:
        return self.features.lookup_for_event(event_key)

    def recompute_and_append(self, new_indices: list[int]) -> None:
        if not len(self.panel):
            return
        n = len(self.panel)
        wpref, max_lag = WV.causal_modwt_prefix_sq(self.panel.ret15, self.J)
        prv2 = [0.0] * (n + 1)
        acc = 0.0
        for i in range(n):
            v = self.panel.rv15[i]
            acc += v * v
            prv2[i + 1] = acc
        p_multi, p_single, _ = compute_hmm_on_slice(
            self.panel, wpref, prv2, self.first_global_index, self.warmup,
            self.stride, self.hmm_artifact, self.logical, self.J, self.W)
        # update features for requested indices (and ensure latest feature)
        idxs = sorted(set(i for i in new_indices if 0 <= i < n))
        for i in idxs:
            f = feature_row_at(self.panel, wpref, prv2, i, self.J, self.W)
            row = [f["lrv1"], f["lrv15"], f["lrv1h"], f["lrv1d"]] + \
                  [f[f"lw{j}"] for j in range(1, 11)] + \
                  [p_multi[i], p_single[i]]
            key = int(self.panel.key[i])
            self.features.append(key, row)
            if key >= self.last_feat_key:
                pf = dict(f)
                pf["p_multi_vol"] = p_multi[i]
                pf["p_single_1d"] = p_single[i]
                self.last_feat = pf
                self.last_feat_key = key
        if not idxs and n:
            i = n - 1
            f = feature_row_at(self.panel, wpref, prv2, i, self.J, self.W)
            pf = dict(f)
            pf["p_multi_vol"] = p_multi[i]
            pf["p_single_1d"] = p_single[i]
            self.last_feat = pf
            self.last_feat_key = int(self.panel.key[i])

    def sync_from_barstore(self, bar_data) -> list[int]:
        """Append newly completed 15m intervals from recent M1 bars.

        Returns list of new panel interval keys.
        """
        keys = bar_data.keys
        closes = bar_data.c
        if not len(keys):
            return []
        if not self.next_scan_key:
            return []
        start_idx = bisect_left(keys, self.next_scan_key)
        if start_idx >= len(keys):
            return []
        new_indices: list[int] = []
        for idx in range(start_idx, len(keys)):
            k = int(keys[idx])
            bid = k // 15
            if self.cur_bucket_id is None or bid != self.cur_bucket_id:
                if self.cur_bucket_id is not None:
                    # previous bucket incomplete -> abandon
                    pass
                self.cur_bucket_id = bid
                self.cur_bucket = [(k, float(closes[idx]))]
            else:
                self.cur_bucket.append((k, float(closes[idx])))
            if len(self.cur_bucket) == 15:
                k0 = self.cur_bucket[0][0]
                kend = self.cur_bucket[-1][0]
                if bid * 15 == k0 and kend - k0 == 14:
                    if self.panel.last_close is None and len(self.panel):
                        # fallback impossible normally
                        pass
                    prev = self.panel.last_close
                    if prev is None:
                        # seed from first close; cannot compute first interval
                        self.panel.last_close = self.cur_bucket[-1][1]
                    else:
                        cls = [p[1] for p in self.cur_bucket]
                        pr = prev
                        r1 = []
                        for cl in cls:
                            if pr > 0 and cl > 0:
                                r1.append(math.log(cl / pr))
                            else:
                                r1.append(0.0)
                            pr = cl
                        rv15 = math.sqrt(sum(x * x for x in r1)) * 1e4
                        ret15 = sum(r1) * 1e4
                        rv1 = sum(abs(x) for x in r1) / 15.0 * 1e4
                        ret1 = r1[-1] * 1e4
                        self.panel.append(k0 // 1440, k0 % 1440, ret1, rv1,
                                          ret15, rv15, close=cls[-1])
                        new_indices.append(len(self.panel) - 1)
                self.cur_bucket_id = None
                self.cur_bucket = []
        self.next_scan_key = int(keys[-1]) + 1
        if not new_indices:
            return []
        # trim panel to keep window
        if len(self.panel) > self.keep_panel:
            drop = len(self.panel) - self.keep_panel
            # panel slice from drop
            for name in ("day", "minute", "key", "ret1", "rv1", "ret15", "rv15"):
                arr = getattr(self.panel, name)
                setattr(self.panel, name, arr[drop:])
            self.first_global_index += drop
            new_indices = [i - drop for i in new_indices if i >= drop]
            # Note: indices before drop are gone; new_indices all at end so fine
            self.new_intervals_since_save += drop  # not used; marker
        self.recompute_and_append(new_indices)
        new_keys = [int(self.panel.key[i]) for i in new_indices]
        self.new_intervals_since_save += len(new_keys)
        return new_keys

    def current_panel_feat(self) -> dict[str, float] | None:
        return self.last_feat

    def save_caches(self, state_dir: Path) -> None:
        write_panel_cache(panel_cache_path(state_dir, self.logical),
                          self.panel, 0)
        write_feature_cache(feature_cache_path(state_dir, self.logical),
                            self.features.keys, self.features.rows)
        state = {
            "first_global_index": self.first_global_index,
            "n_total": self.first_global_index + len(self.panel),
            "warmup": self.warmup,
            "stride": self.stride,
            "wavelet_levels": self.J,
            "wavelet_window": self.W,
            "keep_panel": self.keep_panel,
            "keep_features": self.keep_features,
            "prev_close": self.panel.last_close,
            "last_interval_key": int(self.panel.key[-1]) if len(self.panel) else 0,
        }
        atomic_write_json(panel_state_path(state_dir, self.logical), state)
        self.new_intervals_since_save = 0


def load_panel_context(state_dir: Path, logical: str, model: dict[str, Any],
                       hmm_artifact: dict[str, Any] | None) -> PanelContext:
    panel = load_panel_cache(panel_cache_path(state_dir, logical))
    keys, rows = load_feature_cache(feature_cache_path(state_dir, logical))
    ps = dict(model.get("panel_state", {}))
    companion = load_panel_state(state_dir, logical)
    if companion:
        for k in ("first_global_index", "n_total", "warmup", "stride",
                  "wavelet_levels", "wavelet_window", "keep_panel",
                  "keep_features", "prev_close", "last_interval_key"):
            if k in companion:
                ps[k] = companion[k]
    model2 = dict(model)
    model2["panel_state"] = ps
    if len(panel):
        panel.last_close = ps.get("prev_close", panel.last_close)
    ctx = PanelContext(model2, panel, keys, rows, hmm_artifact, logical)
    if ps.get("last_interval_key"):
        ctx.last_interval_key = int(ps["last_interval_key"])
        ctx.next_scan_key = ctx.last_interval_key + 15
    return ctx


def load_panel_state(state_dir: Path, logical: str) -> dict[str, Any] | None:
    p = panel_state_path(state_dir, logical)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None
