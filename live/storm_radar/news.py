"""High-impact economic calendar index and countdown helpers."""
from __future__ import annotations

from bisect import bisect_left, bisect_right
from typing import Any

from .features import ECON_FEATS


class NewsIndex:
    def __init__(self, rows: list[dict[str, Any]]):
        # de-duplicate overlapping calendar chunk returns
        dedup: dict[tuple, dict[str, Any]] = {}
        for r in rows:
            key = (r.get("utc_epoch"), r.get("currency"), r.get("event_id") or r.get("event_name"))
            prev = dedup.get(key)
            if prev is None or int(r.get("importance", 0)) > int(prev.get("importance", 0)):
                dedup[key] = r
        self.rows = list(dedup.values())
        self.rows.sort(key=lambda x: (x.get("utc_epoch") is None, x.get("utc_epoch") or 0))
        self.headline_times: list[int] = []
        self.headline_by_cur: dict[str, list[int]] = {}
        self.high_times: list[int] = []
        self.high_by_cur: dict[str, list[int]] = {}
        for r in self.rows:
            if r.get("ny_key") is None:
                continue
            imp = int(r.get("importance", 0))
            k = int(r["ny_key"])
            cur = r.get("currency") or ""
            if imp >= 3:
                self.high_times.append(k)
                if cur:
                    self.high_by_cur.setdefault(cur, []).append(k)
            is_headline = bool(r.get("headline", 0)) or (r.get("kind") not in ("", None))
            if imp >= 3 and is_headline:
                self.headline_times.append(k)
                if cur:
                    self.headline_by_cur.setdefault(cur, []).append(k)
        self.headline_times.sort()
        for cur in self.headline_by_cur:
            self.headline_by_cur[cur].sort()
        self.high_times.sort()
        for cur in self.high_by_cur:
            self.high_by_cur[cur].sort()

    @staticmethod
    def _cnt(lst: list[int], a: int, b: int) -> int:
        if not lst:
            return 0
        return bisect_right(lst, b) - bisect_left(lst, a)

    def econ_features(self, tdec: int, currencies: list[str]) -> dict[str, float]:
        rel: list[int] = []
        for c in currencies:
            rel.extend(self.headline_by_cur.get(c.upper(), []))
        rel.sort()
        hi = self.headline_times
        return {
            "ev_high_pre30": 1.0 if self._cnt(hi, tdec - 30, tdec) > 0 else 0.0,
            "ev_high_post30": 1.0 if self._cnt(hi, tdec + 1, tdec + 30) > 0 else 0.0,
            "ev_high_pre60": 1.0 if self._cnt(hi, tdec - 60, tdec) > 0 else 0.0,
            "ev_high_post60": 1.0 if self._cnt(hi, tdec + 1, tdec + 60) > 0 else 0.0,
            "ev_rel_high_pre60": 1.0 if self._cnt(rel, tdec - 60, tdec) > 0 else 0.0,
            "ev_rel_high_post60": 1.0 if self._cnt(rel, tdec + 1, tdec + 60) > 0 else 0.0,
            "ev_high_count_60": float(self._cnt(hi, tdec - 60, tdec + 60)),
        }

    def high_impact_rows(self, min_importance: int = 3) -> list[dict[str, Any]]:
        return [r for r in self.rows
                if int(r.get("importance", 0)) >= min_importance
                and r.get("utc_epoch") is not None]

    def upcoming(self, now_utc_epoch: int, cfg: dict, currencies: list[str] | None = None,
                 limit: int = 8) -> list[dict[str, Any]]:
        lookahead = int(cfg.get("lookahead_hours", 48)) * 3600
        out = []
        cur_filter = None
        if currencies:
            cur_filter = {c.upper() for c in currencies}
        for r in self.high_impact_rows(int(cfg.get("high_importance_min", 3))):
            if cur_filter is not None and (r.get("currency") or "") not in cur_filter:
                continue
            ep = int(r["utc_epoch"])
            if ep < now_utc_epoch - 600:
                continue
            if ep > now_utc_epoch + lookahead:
                continue
            out.append(r)
        out.sort(key=lambda r: int(r["utc_epoch"]))
        return out[:limit]

    def active_window(self, now_ny_key: int, currencies: list[str] | None = None) -> dict[str, Any]:
        """High-impact pre/post windows relative to now (all importance>=3 events)."""
        t = now_ny_key + 1
        hi = self.high_times
        if currencies:
            rel = []
            for c in currencies:
                rel.extend(self.high_by_cur.get(c.upper(), []))
            rel.sort()
        else:
            rel = hi
        pre30 = self._cnt(hi, t - 30, t) > 0
        post30 = self._cnt(hi, t + 1, t + 30) > 0
        pre60 = self._cnt(hi, t - 60, t) > 0
        post60 = self._cnt(hi, t + 1, t + 60) > 0
        rel_pre = self._cnt(rel, t - 60, t) > 0
        rel_post = self._cnt(rel, t + 1, t + 60) > 0
        label = "clear"
        if pre30:
            label = "pre30"
        elif post30:
            label = "post30"
        elif post60:
            label = "post60"
        elif pre60:
            label = "pre60"
        return {
            "label": label,
            "pre30": pre30, "post30": post30,
            "pre60": pre60, "post60": post60,
            "rel_pre60": rel_pre, "rel_post60": rel_post,
        }
