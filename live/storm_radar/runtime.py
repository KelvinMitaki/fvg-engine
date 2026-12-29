"""Per-symbol runtime: M1 stream, level monitor, panel features and risk scoring."""
from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from .bars import M1IncrementalReader
from .ce2 import risk_label, score_frozen_ce2, score_own_history
from .config import Config, SymbolCfg
from .features import build_event_features
from .levels import LevelMonitor
from .model_store import (
    load_panel_context,
    load_symbol_model,
    model_path,
)
from .timeutil import WallClockConverter


class SymbolRuntime:
    def __init__(self, cfg: Config, sym: SymbolCfg, conv: WallClockConverter,
                 feed, frozen_ce2: dict[str, Any] | None,
                 hmm_artifact: dict[str, Any] | None, news_index=None):
        self.cfg = cfg
        self.sym = sym
        self.conv = conv
        self.feed = feed
        self.frozen_ce2 = frozen_ce2
        self.hmm_artifact = hmm_artifact
        self.news_index = news_index
        recent_days = int(cfg.section("levels").get("recent_days", 60))
        self.reader = M1IncrementalReader(feed.m1_path(sym.logical), conv, recent_days)
        if feed.m1_path(sym.logical).exists():
            self.reader.initialize()
        self.monitor: LevelMonitor | None = None
        self.model: dict[str, Any] | None = None
        self.model_mtime: float = 0.0
        self.panel_ctx = None
        self.last_cache_save = 0.0
        if len(self.reader.data.keys) > 0:
            self.monitor = LevelMonitor(cfg, sym, conv, self.reader.data)
        self.reload_model_if_changed(force=True)

    @property
    def bars(self):
        return self.reader.data

    def reload_model_if_changed(self, force: bool = False) -> bool:
        p = model_path(self.cfg.state_dir, self.sym.logical)
        if not p.exists():
            return False
        try:
            mtime = p.stat().st_mtime
        except OSError:
            return False
        if not force and abs(mtime - self.model_mtime) < 1e-6:
            return False
        model = load_symbol_model(self.cfg.state_dir, self.sym.logical)
        if model is None:
            return False
        self.model = model
        self.model_mtime = mtime
        try:
            self.panel_ctx = load_panel_context(self.cfg.state_dir, self.sym.logical,
                                                model, self.hmm_artifact)
            if self.panel_ctx is not None and len(self.panel_ctx.panel.key) == 0:
                self.panel_ctx = None
            if self.panel_ctx is not None and len(self.reader.data.keys) > 0:
                self.panel_ctx.sync_from_barstore(self.reader.data)
        except Exception:
            self.panel_ctx = None
        # reset risk scoring so events are scored under the new model/features
        if self.monitor is not None:
            for ev in self.monitor.events:
                ev.risk = None
                ev.risk_attempted = False
            for st in self.monitor.levels.values():
                st.risk = None
                st.risk_attempted = False
        self.score_unscored()
        return True

    def poll_bars(self) -> bool:
        """Poll feed for new closed bars. Returns True if bars/monitor reloaded."""
        new_bars, reloaded = self.reader.poll_new_bars()
        if reloaded:
            if len(self.reader.data.keys) > 0:
                self.monitor = LevelMonitor(self.cfg, self.sym, self.conv,
                                            self.reader.data)
            else:
                self.monitor = None
            if self.model is not None:
                try:
                    self.panel_ctx = load_panel_context(
                        self.cfg.state_dir, self.sym.logical, self.model,
                        self.hmm_artifact)
                    if self.panel_ctx is not None and len(self.panel_ctx.panel.key) == 0:
                        self.panel_ctx = None
                    if self.panel_ctx is not None and len(self.reader.data.keys) > 0:
                        self.panel_ctx.sync_from_barstore(self.reader.data)
                except Exception:
                    self.panel_ctx = None
            self.score_unscored()
            return True
        if new_bars:
            if self.monitor is None and len(self.reader.data.keys) > 0:
                if self.panel_ctx is not None:
                    self.panel_ctx.sync_from_barstore(self.reader.data)
                self.monitor = LevelMonitor(self.cfg, self.sym, self.conv,
                                            self.reader.data)
            elif self.monitor is not None:
                if self.panel_ctx is not None:
                    self.panel_ctx.sync_from_barstore(self.reader.data)
                self.monitor.update_new_bars(len(new_bars))
            self.score_unscored()
        return False

    def score_unscored(self) -> None:
        if self.monitor is None or self.model is None or self.panel_ctx is None:
            return
        for ev in list(self.monitor.unscored_events()):
            pf = self.panel_ctx.panel_feature_lookup(ev.key)
            if pf is None:
                self.monitor.mark_risk_attempted(ev.id)
                continue
            bars = self.reader.data
            if ev.idx < 0 or ev.idx >= len(bars.keys):
                self.monitor.mark_risk_attempted(ev.id)
                continue
            same = self.monitor.count_same_bar(ev.key)
            win15 = self.monitor.count_win15(ev.key)
            feats = build_event_features(
                bars.keys, bars.h, bars.l, bars.c, bars.vol, ev.idx,
                ev.level_type, ev.side, ev.price, ev.avail_key, pf,
                news_index=self.news_index,
                currencies=self.sym.currencies,
                same_count=same, win15_count=win15,
                prefixes=None,
            )
            ce2_cfg = self.cfg.section("ce2")
            label_low = float(ce2_cfg.get("risk_label_low", 0.40))
            label_high = float(ce2_cfg.get("risk_label_high", 0.78))
            risk = None
            if self.sym.reversal_provenance == "fx_ce2" and self.frozen_ce2 is not None:
                p = score_frozen_ce2(self.frozen_ce2, feats)
                base = float(self.frozen_ce2.get("positive_rate", 0.5))
                rl = risk_label(p, low=label_low, high=label_high)
                ext = (" (extrapolated: level outside RL-1 families)"
                       if ("swing" in ev.level_type or ev.level_type.startswith("rth_")) else "")
                cal = self.frozen_ce2.get("calibration")
                cal_txt = "Platt-calibrated" if isinstance(cal, dict) else "uncalibrated raw OLS"
                risk = {
                    "available": True, "p": round(p, 4), "label": rl["label"],
                    "base_rate": round(base, 4),
                    "low_threshold": rl["low_threshold"],
                    "high_threshold": rl["high_threshold"],
                    "model": self.frozen_ce2.get("model_name", "CE2_M1_ce1_all8e"),
                    "provenance": f"FX CE-2 all8e frozen PV-1b ({cal_txt})" + ext,
                    "probability_calibration": cal_txt,
                    "event_key": ev.key, "level_type": ev.level_type,
                    "side": ev.side, "features_source": "recent 15m panel + MT5 calendar",
                }
            else:
                own = (self.model or {}).get("own_history")
                if isinstance(own, dict) and own.get("ok"):
                    p = score_own_history(own, feats)
                    base = float(own.get("base_rate", 0.5))
                    rl = risk_label(p, low=label_low, high=label_high)
                    cal = own.get("calibration")
                    cal_txt = "Platt-calibrated" if isinstance(cal, dict) else "uncalibrated raw OLS"
                    risk = {
                        "available": True, "p": round(p, 4), "label": rl["label"],
                        "base_rate": round(base, 4),
                        "low_threshold": rl["low_threshold"],
                        "high_threshold": rl["high_threshold"],
                        "model": f"own_history_{self.sym.logical}",
                        "provenance": (
                            f"Own-history OLS linear-prob calibration from MT5 M1 "
                            f"({cal_txt}; n={own.get('n_events')}, val AUC={own.get('auc_val')}, "
                            f"events {own.get('train_period', ['?','?'])[0]}..{own.get('train_period', ['?','?'])[1]})"),
                        "probability_calibration": cal_txt,
                        "event_key": ev.key, "level_type": ev.level_type,
                        "side": ev.side,
                        "features_source": "recent 15m panel (HMM n/a for non-FX)",
                    }
                elif isinstance(own, dict):
                    risk = {
                        "available": False,
                        "reason": own.get("reason", "own-history model not ready"),
                        "event_key": ev.key,
                        "provenance": "own-history calibration pending/insufficient",
                    }
            if risk is None:
                risk = {"available": False, "reason": "risk model unavailable",
                        "event_key": ev.key}
            self.monitor.attach_risk(ev.id, risk)

    def save_caches_if_due(self, now: float, min_interval: float = 300.0):
        if self.panel_ctx is None:
            return False
        if now - self.last_cache_save < min_interval:
            return False
        self.panel_ctx.save_caches(self.cfg.state_dir)
        self.last_cache_save = now
        return True

    def save_caches_now(self) -> None:
        if self.panel_ctx is not None:
            self.panel_ctx.save_caches(self.cfg.state_dir)
