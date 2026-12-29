"""Main Storm Radar engine: feed ingestion, calibration, view state assembly."""
from __future__ import annotations

import json
import math
import threading
import time
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from . import __version__
from .bars import M1Data
from .calibrate import calibrate_symbol
from .ce2 import load_frozen_ce2, load_hmm_artifact
from .config import Config, REPO_ROOT, load_config
from .extras import (
    apply_confluence,
    calc_sizing,
    compute_exhaustion,
    guard_spec,
    make_trade_plan,
    safe_div,
    usd_strength,
)
from .feed import FeedReader, read_json_retry
from .model_store import (
    atomic_write_json,
    feature_cache_path,
    load_symbol_model,
    model_path,
    panel_cache_path,
)
from .mr5b import classify_mood, predict_expected_rv
from .news import NewsIndex
from .runtime import SymbolRuntime
from .timeutil import (
    WallClockConverter,
    compute_d12_clock,
    fmt_duration,
    parse_utc_dt,
    session_date_ord,
)


def _now_utc() -> datetime:
    return datetime.now(timezone.utc)


def _iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def _resolve_path(cfg: Config, p: str | Path) -> Path:
    q = Path(p).expanduser()
    return q if q.is_absolute() else REPO_ROOT / q


class StormRadarEngine:
    def __init__(self, cfg: Config | None = None, feed_dir: str | None = None,
                 auto_calibrate: bool = False, notify: bool = False):
        self.cfg = cfg or load_config()
        self.feed_dir = self.cfg.resolve_feed_dir(feed_dir)
        self.feed = FeedReader(self.feed_dir)
        self.conv = WallClockConverter(
            str(self.cfg.get("server_tz", "Europe/Athens")),
            str(self.cfg.get("ny_tz", "America/New_York")))
        self.state_dir = self.cfg.state_dir
        self.state_dir.mkdir(parents=True, exist_ok=True)
        (self.state_dir / "models").mkdir(parents=True, exist_ok=True)
        (self.state_dir / "cache").mkdir(parents=True, exist_ok=True)
        ce2_cfg = self.cfg.section("ce2")
        self.frozen_ce2 = load_frozen_ce2(
            _resolve_path(self.cfg, ce2_cfg.get("frozen_models", "research/pv/PV1B_FROZEN_MODELS.json")),
            str(ce2_cfg.get("model_name", "CE2_M1_ce1_all8e")))
        self.ce2_calibration = None
        cal_path = _resolve_path(
            self.cfg, ce2_cfg.get("calibration_artifact", "live/models/ce2_calibration.json"))
        if cal_path.exists():
            try:
                cal_obj = json.loads(cal_path.read_text(encoding="utf-8"))
                if isinstance(cal_obj, dict) and cal_obj.get("method") == "platt":
                    self.ce2_calibration = cal_obj
                    if self.frozen_ce2 is not None:
                        self.frozen_ce2 = dict(self.frozen_ce2)
                        self.frozen_ce2["calibration"] = cal_obj
            except Exception:
                self.ce2_calibration = None
        self.hmm_artifact = load_hmm_artifact(
            _resolve_path(self.cfg, ce2_cfg.get("hmm_artifact", "live/models/ce2_hmm.json")))
        self.auto_calibrate = auto_calibrate
        self.notify = bool(notify or self.cfg.get("notify", False))
        self.runtimes: dict[str, SymbolRuntime] = {}
        self.news_rows: list[dict[str, Any]] = []
        self.news_meta: dict[str, Any] = {}
        self.news_index = NewsIndex([])
        self.spec_baseline = self._load_spec_baseline()
        self._spec_baseline_dirty = False
        self.calib_lock = threading.Lock()
        self.calib_running = False
        self.calib_progress = ""
        self.calib_errors: dict[str, str] = {}
        self.calib_queue: list[str] = []
        self.calib_current = ""
        self.calib_last_attempt: dict[str, float] = {}
        self.calib_cooldown_sec = 1800.0
        self._last_alerts: dict[str, float] = {}
        self.last_saved_symbols: float = 0.0

    # ------------------------------------------------------------------
    def _load_spec_baseline(self) -> dict[str, Any]:
        p = self.state_dir / "spec_baseline.json"
        if p.exists():
            try:
                return json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                pass
        return {}

    def _check_spec_baseline(self, logical: str, spec: dict[str, Any]) -> list[str]:
        fields = ["broker_symbol", "digits", "point", "tick_size", "contract_size",
                  "volume_min", "volume_step", "trade_mode", "currency_base",
                  "currency_profit", "stops_level"]
        cur = {k: spec.get(k) for k in fields}
        # normalize broker key
        cur["broker_symbol"] = spec.get("broker_symbol") or spec.get("broker")
        base = self.spec_baseline.get(logical)
        warns = []
        if base is None:
            self.spec_baseline[logical] = cur
            self._spec_baseline_dirty = True
        else:
            for k in fields:
                bv, cv = base.get(k), cur.get(k)
                if isinstance(bv, (int, float)) and isinstance(cv, (int, float)):
                    if abs(float(bv) - float(cv)) > 1e-12:
                        warns.append(f"spec changed: {k} {bv} -> {cv}")
                elif bv != cv:
                    warns.append(f"spec changed: {k} {bv} -> {cv}")
        return warns

    def _save_spec_baseline_if_dirty(self):
        if self._spec_baseline_dirty:
            atomic_write_json(self.state_dir / "spec_baseline.json", self.spec_baseline)
            self._spec_baseline_dirty = False

    # ------------------------------------------------------------------
    def _read_feed_inputs(self):
        status = self.feed.read_status()
        symbols_obj = self.feed.read_symbols()
        quotes_obj = self.feed.read_quotes()
        news_meta_prev = self.news_meta.get("mtime")
        news_rows, news_meta = self.feed.read_news()
        if news_meta.get("exists") and (not self.news_rows or news_meta.get("mtime") != news_meta_prev):
            self.news_rows = news_rows
            self.news_meta = news_meta
            self.news_index = NewsIndex(news_rows)
            for rt in self.runtimes.values():
                rt.news_index = self.news_index
        elif not self.news_meta.get("exists"):
            self.news_meta = news_meta
        return status, symbols_obj, quotes_obj

    def _ensure_runtime(self, sym) -> SymbolRuntime:
        rt = self.runtimes.get(sym.logical)
        if rt is None:
            rt = SymbolRuntime(self.cfg, sym, self.conv, self.feed,
                               self.frozen_ce2, self.hmm_artifact,
                               news_index=self.news_index)
            self.runtimes[sym.logical] = rt
        return rt

    def sync_feed(self):
        status, symbols_obj, quotes_obj = self._read_feed_inputs()
        # poll bars and models for each symbol
        for sym in self.cfg.symbols:
            rt = self._ensure_runtime(sym)
            if self.news_index is not None:
                rt.news_index = self.news_index
            rt.poll_bars()
            rt.reload_model_if_changed()
        return status, symbols_obj, quotes_obj

    # ------------------------------------------------------------------
    def _model_stale(self, sym, model: dict[str, Any] | None) -> tuple[bool, str]:
        refresh_h = float(self.cfg.section("own_history").get("refresh_hours", 24)
                          if sym.reversal_provenance != "fx_ce2"
                          else self.cfg.section("mr5b").get("refresh_hours", 24))
        if model is None:
            return True, "no model"
        if not panel_cache_path(self.state_dir, sym.logical).exists() or \
                not feature_cache_path(self.state_dir, sym.logical).exists():
            return True, "panel/feature cache missing"
        age = time.time() - float(model.get("calibration_unix", 0))
        if age > refresh_h * 3600:
            return True, f"older than {refresh_h:g}h"
        mr = model.get("mr5b")
        if not isinstance(mr, dict) or not mr.get("ok"):
            return True, "mr5b not ok"
        if sym.reversal_provenance != "fx_ce2":
            own = model.get("own_history")
            if not isinstance(own, dict) or not own.get("ok"):
                return True, "own_history not ok"
        return False, ""

    def _pending_calibrations(self) -> list[str]:
        pending = []
        now = time.time()
        for sym in self.cfg.symbols:
            m = load_symbol_model(self.state_dir, sym.logical)
            stale, _ = self._model_stale(sym, m)
            if not stale:
                continue
            last = self.calib_last_attempt.get(sym.logical, 0.0)
            # allow immediate first attempt; back off retries (especially on failures)
            if last > 0 and now - last < self.calib_cooldown_sec:
                continue
            pending.append(sym.logical)
        return pending

    def maybe_start_calibration(self, status: dict[str, Any] | None):
        if not self.auto_calibrate:
            return
        with self.calib_lock:
            if self.calib_running:
                return
            if status is None:
                return
            hp = status.get("history_pending")
            if hp is None or int(hp) > 0:
                return
            pending = self._pending_calibrations()
            if not pending:
                return
            self.calib_running = True
            self.calib_queue = list(pending)
            self.calib_errors = {}
            self.calib_progress = "queued: " + ", ".join(pending)
        t = threading.Thread(target=self._calibration_worker,
                             args=(list(pending),), daemon=True)
        t.start()

    def _calibration_worker(self, pending: list[str]):
        conv = WallClockConverter(str(self.cfg.get("server_tz", "Europe/Athens")),
                                  str(self.cfg.get("ny_tz", "America/New_York")))
        feed = FeedReader(self.feed_dir)
        symbols = None
        try:
            symbols = feed.read_symbols()
        except Exception:
            symbols = None
        spec_map = (symbols or {}).get("symbols", {}) if isinstance(symbols, dict) else {}
        for logical in pending:
            sym = self.cfg.symbols_by_logical.get(logical)
            if sym is None:
                continue
            with self.calib_lock:
                self.calib_current = logical
                self.calib_queue = [s for s in self.calib_queue if s != logical]
                self.calib_progress = f"{logical}: starting"
            broker = (spec_map.get(logical) or {}).get("broker_symbol", sym.broker)

            def cb(msg: str):
                with self.calib_lock:
                    self.calib_progress = msg
            self.calib_last_attempt[logical] = time.time()
            try:
                res = calibrate_symbol(self.cfg, sym, conv, feed, self.hmm_artifact,
                                       broker_symbol=broker, progress=cb)
                if not res.get("ok"):
                    self.calib_errors[logical] = str(res.get("error", "failed"))
                else:
                    self.calib_errors.pop(logical, None)
            except Exception as e:  # noqa: BLE001
                self.calib_errors[logical] = f"calibration exception: {e}"
            with self.calib_lock:
                self.calib_progress = f"{logical}: done"
        with self.calib_lock:
            self.calib_running = False
            self.calib_current = ""
            self.calib_progress = "idle"

    # ------------------------------------------------------------------
    def _quote_age(self, q: dict[str, Any] | None, quotes_obj: dict[str, Any] | None,
                   status: dict[str, Any] | None) -> float | None:
        if not q:
            return None
        t = q.get("time")
        if t is None:
            return None
        ref = None
        if quotes_obj and quotes_obj.get("updated_server_epoch") is not None:
            ref = quotes_obj.get("updated_server_epoch")
        elif status and status.get("server_epoch") is not None:
            ref = status.get("server_epoch")
        if ref is None:
            return None
        try:
            return max(0.0, float(ref) - float(t))
        except Exception:
            return None

    def _session_range(self, bars: M1Data, market_key: int) -> dict[str, Any]:
        if len(bars.keys) == 0:
            return {}
        day_ord = market_key // 1440
        minute = market_key % 1440
        D = session_date_ord(day_ord, minute)
        s_hi = -1e300; s_lo = 1e300; s_open = None; s_close = None
        d_hi = -1e300; d_lo = 1e300; d_open = None; d_close = None
        n = len(bars.keys)
        for i in range(n - 1, -1, -1):
            k = int(bars.keys[i])
            kd = k // 1440
            km = k % 1440
            kD = session_date_ord(kd, km)
            if kD < D:
                break
            if kD == D:
                h = float(bars.h[i]); l = float(bars.l[i])
                if h > s_hi: s_hi = h
                if l < s_lo: s_lo = l
                s_open = float(bars.o[i])
                if s_close is None:
                    s_close = float(bars.c[i])
                # day range same as session date D for FX convention
                if h > d_hi: d_hi = h
                if l < d_lo: d_lo = l
                d_open = float(bars.o[i])
                if d_close is None:
                    d_close = float(bars.c[i])
        return {
            "session_date": D,
            "session_high": s_hi if s_hi > -1e299 else None,
            "session_low": s_lo if s_lo < 1e299 else None,
            "session_open": s_open,
            "session_close": s_close,
            "session_range_price": (s_hi - s_lo) if s_hi > -1e299 and s_lo < 1e299 else None,
            "day_range_price": (d_hi - d_lo) if d_hi > -1e299 and d_lo < 1e299 else None,
        }

    def _build_symbol_view(self, sym, spec_all: dict[str, Any],
                           quotes_all: dict[str, Any], status: dict[str, Any] | None,
                           now_dt: datetime, clock_by_class: dict[str, Any],
                           cfg_raw: dict[str, Any]) -> dict[str, Any]:
        logical = sym.logical
        rt = self.runtimes.get(logical)
        spec = spec_all.get(logical) or {}
        quote = quotes_all.get(logical) or {}
        guard = guard_spec(sym, spec, quote, self.cfg)
        baseline_warns = self._check_spec_baseline(logical, spec) if spec.get("found") else []
        bid = guard.get("bid", 0.0)
        ask = guard.get("ask", 0.0)
        last = float(quote.get("last") or 0.0)
        mid = ((bid + ask) / 2.0) if bid > 0 and ask >= bid else last
        if mid <= 0 and rt and len(rt.bars.c):
            mid = float(rt.bars.c[-1])
        elif mid <= 0 and rt and len(rt.bars.c):
            mid = float(rt.bars.c[-1])
        digits = int(guard.get("digits", spec.get("digits", 5)) or 5)
        point = guard.get("point", 0.0)
        spread_price = guard.get("spread_price", 0.0)
        spread_points = guard.get("spread_points", 0.0)
        quote_age = self._quote_age(quote, quotes_all, status)
        q_warn = float(self.cfg.get("quote_stale_warn_sec", 120))
        q_crit = float(self.cfg.get("quote_stale_crit_sec", 600))
        if quote_age is None:
            quote_level = "crit" if not quote else "warn"
        elif quote_age >= q_crit:
            quote_level = "crit"
        elif quote_age >= q_warn:
            quote_level = "warn"
        else:
            quote_level = "ok"
        bars = rt.bars if rt else M1Data()
        n_bars = len(bars.keys)
        market_key = int(bars.keys[-1]) if n_bars else self.conv.utc_dt_to_ny_key(now_dt)
        last_bar_ny = self.conv.ny_key_str(market_key) if n_bars else ""
        cur_ny_key = self.conv.utc_dt_to_ny_key(now_dt)
        bar_age_min = max(0, cur_ny_key - market_key) if n_bars else None
        # clock per class with symbol-specific range
        clock = dict(clock_by_class.get(sym.cls, {}))
        srange = self._session_range(bars, market_key) if n_bars else {}
        clock["session_high"] = srange.get("session_high")
        clock["session_low"] = srange.get("session_low")
        clock["session_open"] = srange.get("session_open")
        clock["session_range_price"] = srange.get("session_range_price")
        clock["day_range_price"] = srange.get("day_range_price")
        sr = srange.get("session_range_price")
        dr = srange.get("day_range_price")
        clock["session_range_points"] = sr / point if sr and point > 0 else None
        clock["day_range_points"] = dr / point if dr and point > 0 else None
        clock["session_range_vs_spread"] = safe_div(sr, spread_price, 0.0) if sr and spread_price > 0 else None
        clock["day_range_vs_spread"] = safe_div(dr, spread_price, 0.0) if dr and spread_price > 0 else None
        # MR-5b forecast
        model = rt.model if rt else None
        panel_feat = rt.panel_ctx.current_panel_feat() if (rt and rt.panel_ctx) else None
        mr_model = (model or {}).get("mr5b")
        mr5b_view: dict[str, Any] = {
            "ok": False, "status": "pending",
            "provenance": "MR-5b per-symbol HAR4+quadratic+wavelets (calibration pending)",
            "expected_1h_bps": None, "expected_1d_bps": None,
            "expected_1h_points": None, "expected_1d_points": None,
            "expected_1h_price": None, "expected_1d_price": None,
            "mood": "N/A", "mood_thresholds_bps": None,
            "warning_range_vs_spread": False, "range_spread_multiple": None,
            "cost_to_range": None, "cost_to_stop": None,
            "sl_distance_price": None, "sl_distance_points": None,
            "sl_binding": "", "risk_usd": float(self.cfg.get("risk_usd", 100.0)),
            "sizing": None, "calibration": None,
            "feature_interval_ny": "",
        }
        if rt and rt.panel_ctx:
            mr5b_view["feature_interval_ny"] = self.conv.ny_key_str(int(rt.panel_ctx.last_feat_key))
        exp1_bps = exp1d_bps = None
        calibrated = False
        if isinstance(mr_model, dict) and mr_model.get("ok") and panel_feat and mid > 0:
            exp1_bps = predict_expected_rv(mr_model, panel_feat, "1h")
            exp1d_bps = predict_expected_rv(mr_model, panel_feat, "1d")
            calibrated = True
            mr5b_view["ok"] = True
            mr5b_view["status"] = "calibrated"
            mr5b_view["provenance"] = (
                "Per-symbol MR-5b OLS on own MT5 M1 15m panel: HAR4+10 quadratic+10 causal db4 wavelets")
            tgt1 = mr_model["targets"]["1h"]
            mr5b_view["mood"] = classify_mood(mr_model, exp1_bps)
            mr5b_view["mood_thresholds_bps"] = [tgt1.get("mood_p_low_bps"), tgt1.get("mood_p_high_bps")]
            mr5b_view["calibration"] = {
                "calibrated_at": (model or {}).get("calibrated_at_utc"),
                "n_rows": mr_model.get("n_rows"),
                "warmup": mr_model.get("warmup"),
                "r2_1h": mr_model["targets"]["1h"].get("r2_train"),
                "r2_1d": mr_model["targets"]["1d"].get("r2_train"),
                "median_1h_bps": mr_model["targets"]["1h"].get("pred_median_bps"),
            }
        elif panel_feat:
            # fallback: trailing realized RV from current 15m feature row
            if panel_feat.get("lrv1h") is not None:
                exp1_bps = math.exp(max(-50.0, min(50.0, float(panel_feat["lrv1h"]))))
                exp1d_bps = math.exp(max(-50.0, min(50.0, float(panel_feat["lrv1d"]))))
                mr5b_view["status"] = "fallback"
                mr5b_view["ok"] = True
                mr5b_view["provenance"] = "Fallback trailing realized RV (calibration pending/insufficient history)"
                mr5b_view["mood"] = "N/A"
        if exp1_bps is not None and mid > 0:
            exp1_price = exp1_bps / 1e4 * mid
            exp1d_price = (exp1d_bps / 1e4 * mid) if exp1d_bps is not None else None
            mr5b_view["expected_1h_bps"] = round(exp1_bps, 4)
            mr5b_view["expected_1d_bps"] = round(exp1d_bps, 4) if exp1d_bps is not None else None
            mr5b_view["expected_1h_price"] = exp1_price
            mr5b_view["expected_1d_price"] = exp1d_price
            if point > 0:
                mr5b_view["expected_1h_points"] = round(exp1_price / point, 2)
                if exp1d_price is not None:
                    mr5b_view["expected_1d_points"] = round(exp1d_price / point, 2)
            if spread_price > 0:
                mr5b_view["range_spread_multiple"] = round(exp1_price / spread_price, 2)
                mr5b_view["warning_range_vs_spread"] = exp1_price < float(
                    self.cfg.get("range_warn_spread_multiple", 3.0)) * spread_price
                mr5b_view["cost_to_range"] = round(spread_price / exp1_price, 4) if exp1_price > 0 else None
            else:
                mr5b_view["cost_to_range"] = 0.0
        # SL / sizing for fixed $ risk based on expected 1h range
        mult = float(self.cfg.get("sl_expected_range_mult", 1.0))
        risk_usd = float(self.cfg.get("risk_usd", 100.0))
        stops = int(guard.get("stops_level", 0))
        min_stop = max((stops * point if point > 0 else 0.0), 2.0 * spread_price)
        exp1_price = mr5b_view.get("expected_1h_price")
        if exp1_price and exp1_price > 0:
            sl_dist = max(mult * exp1_price, min_stop, point if point > 0 else 0.0)
            bind = "1h expected range x %.2f" % mult
            if sl_dist > mult * exp1_price + 1e-15:
                bind = "broker min stop / 2x spread"
        else:
            # fallback ATR60 or min stop
            atr60 = None
            if n_bars >= 60:
                atr60 = sum(float(bars.h[j]) - float(bars.l[j]) for j in range(n_bars - 60, n_bars)) / 60.0
            sl_dist = max(min_stop, atr60 or 0.0, point if point > 0 else 0.0)
            bind = "ATR60 fallback (expected range unavailable)"
        mr5b_view["sl_distance_price"] = sl_dist
        mr5b_view["sl_distance_points"] = sl_dist / point if point > 0 else None
        mr5b_view["sl_binding"] = bind
        if sl_dist > 0:
            sizing = calc_sizing(guard, sl_dist, risk_usd)
            mr5b_view["sizing"] = sizing
            if spread_price > 0:
                mr5b_view["cost_to_stop"] = round(spread_price / sl_dist, 4)
            else:
                mr5b_view["cost_to_stop"] = 0.0
        # levels (only if monitor ready)
        levels: list[dict[str, Any]] = []
        recent_events: list[dict[str, Any]] = []
        if rt and rt.monitor is not None and n_bars > 0:
            lviews = rt.monitor.level_views(market_key)
            # ATR60 price for confluence and exhaustion baseline
            if n_bars >= 60:
                atr60_price = sum(float(bars.h[j]) - float(bars.l[j])
                                  for j in range(n_bars - 60, n_bars)) / 60.0
            else:
                atr60_price = (exp1_price / 1.6) if exp1_price else 0.0
            band = float(self.cfg.section("levels").get("confluence_atr_frac", 0.25)) * atr60_price
            if point > 0:
                band = max(band, 2.0 * point)
            for lv in lviews:
                p = float(lv["price"])
                dist = p - mid if mid > 0 else 0.0
                lv["price"] = p
                lv["price_str"] = f"{p:.{digits}f}"
                lv["distance_price"] = dist
                lv["distance_abs"] = abs(dist)
                lv["distance_points"] = abs(dist) / point if point > 0 else None
                lv["distance_bps"] = abs(dist) / mid * 1e4 if mid > 0 else None
                lv["distance_pct"] = abs(dist) / mid * 100.0 if mid > 0 else None
                lv["side"] = "above" if dist > 0 else ("below" if dist < 0 else "at")
                lv["avail_ny"] = self.conv.ny_key_str(int(lv["avail_key"]))
                lv["avail_age_min"] = max(0, market_key - int(lv["avail_key"]))
                if lv.get("post_break"):
                    lv["post_break"]["key_ny"] = self.conv.ny_key_str(int(lv["post_break"]["key"]))
                if lv["post_break"] is None:
                    lv["exhaustion"] = compute_exhaustion(
                        bars, n_bars - 1, p, self.cfg.section("levels"))
                else:
                    lv["exhaustion"] = None
                lv["risk"] = lv.get("risk")
            apply_confluence(lviews, band)
            # keep level output manageable but include all active levels
            lviews.sort(key=lambda x: x["distance_abs"])
            levels = lviews
            # recent primary break events
            evs = sorted(rt.monitor.events, key=lambda e: e.key, reverse=True)[:20]
            for e in evs:
                recent_events.append({
                    "id": e.id, "level_id": e.level_id, "level_type": e.level_type,
                    "price": e.price, "price_str": f"{e.price:.{digits}f}",
                    "side": e.side, "key": e.key,
                    "time_ny": self.conv.ny_key_str(e.key),
                    "touches_before_break": e.touches_before_break,
                    "touch_on_break": e.touch_on_break,
                    "risk": e.risk,
                    "age_min": max(0, market_key - e.key),
                })
        nearest_above = next((l for l in levels if l["price"] > mid), None) if mid > 0 else None
        nearest_below = next((l for l in levels if l["price"] < mid), None) if mid > 0 else None
        # news relevant to symbol (use current NY time for countdown windows)
        news_active = self.news_index.active_window(cur_ny_key, sym.currencies)
        news_next = self._news_list(self.news_index.upcoming(
            int(now_dt.timestamp()), self.cfg.section("news"), sym.currencies, limit=3), now_dt)
        # trade plans (read-only) around nearest support/resistance
        trade_plans = {"long": None, "short": None}
        if guard.get("ok") and sl_dist > 0 and mid > 0:
            base_warns = []
            if mr5b_view.get("warning_range_vs_spread"):
                base_warns.append("expected 1h range < 3x live spread")
            if news_active.get("label") != "clear":
                base_warns.append(f"news window: {news_active['label']}")
            if clock.get("in_rollover"):
                base_warns.append("rollover window")
            for side_key, lv in (("long", nearest_below), ("short", nearest_above)):
                if lv is None:
                    continue
                warns = list(base_warns)
                ex = lv.get("exhaustion")
                if ex and ex.get("state") in ("exhausted", "extended"):
                    warns.append(f"pre-break {ex['state']} ({ex.get('travel_r60', 0):+.2f} R60)")
                if lv.get("already_wicked"):
                    warns.append("level already wicked before break")
                risk = lv.get("risk")
                rlabel = risk.get("label") if isinstance(risk, dict) and risk.get("available") else None
                side = "long" if side_key == "long" else "short"
                plan = make_trade_plan(side, float(lv["price"]), sl_dist, guard,
                                       self.cfg.raw, warns, level_price=float(lv["price"]),
                                       level_type=lv["level_type"], risk_label=rlabel)
                plan["level_id"] = lv["id"]
                plan["freshness"] = lv.get("freshness")
                plan["confluence_count"] = lv.get("confluence_count")
                trade_plans[side_key] = plan
        # health
        health_warns = []
        if quote_level == "crit":
            health_warns.append("quote stale/critical")
        elif quote_level == "warn":
            health_warns.append("quote stale")
        if spread_price <= 0 and guard.get("ok"):
            health_warns.append("zero spread")
        if n_bars == 0:
            health_warns.append("no M1 bars")
        elif (clock.get("market_open", True) and bar_age_min is not None
              and bar_age_min > float(self.cfg.get("bar_stale_warn_sec", 600)) / 60.0):
            health_warns.append(f"last M1 bar {bar_age_min}m old")
        if status and status.get("connected") is False:
            health_warns.append("terminal disconnected")
        if model is None:
            health_warns.append("model calibration pending")
        stale, reason = self._model_stale(sym, model)
        if model is not None and stale:
            health_warns.append(f"model stale: {reason}")
        if guard.get("critical"):
            health_warns.extend(guard["critical"])
        if guard.get("warnings"):
            health_warns.extend(guard["warnings"])
        if baseline_warns:
            health_warns.extend(baseline_warns)
        # provenance info
        own = (model or {}).get("own_history")
        provenance = {
            "reversal": ("FX CE-2 all8e (frozen PV-1b)" if sym.reversal_provenance == "fx_ce2"
                         else "Own-history MT5 M1 calibration"),
            "reversal_detail": (self.frozen_ce2.get("provenance", "frozen PV-1b")
                                if sym.reversal_provenance == "fx_ce2" and self.frozen_ce2
                                else (f"OLS linear-prob + Platt calibration, n={own.get('n_events')}, "
                                      f"val AUC={own.get('auc_val')}, events {own.get('train_period')}"
                                      if isinstance(own, dict) and own.get("ok")
                                      else "calibration pending/insufficient")),
            "mr5b": mr5b_view.get("provenance"),
        }
        if sym.reversal_provenance == "fx_ce2" and self.frozen_ce2 is not None:
            cal_txt = " + Platt calibration" if self.ce2_calibration else ""
            provenance["reversal_detail"] = (
                f"Frozen PV-1b CE2_M1_ce1_all8e OLS{cal_txt} (AUC .803 val / .798 legacy, 2020-26)")
        symbol_view = {
            "logical": logical,
            "class": sym.cls,
            "broker_symbol": guard.get("broker_symbol", sym.broker),
            "currencies": sym.currencies,
            "digits": digits,
            "quote": {
                "bid": bid, "ask": ask, "last": last, "mid": mid,
                "spread_price": spread_price,
                "spread_points": round(spread_points, 2),
                "time": quote.get("time"),
                "time_ny": (self.conv.ny_key_str(self.conv.server_to_ny_key(int(quote["time"])))
                            if quote.get("time") else ""),
                "age_sec": quote_age,
                "level": quote_level,
            },
            "spec": guard,
            "spec_baseline_warnings": baseline_warns,
            "clock": clock,
            "mr5b": mr5b_view,
            "news": {"active": news_active, "next": news_next},
            "levels": levels,
            "nearest_above": nearest_above["id"] if nearest_above else None,
            "nearest_below": nearest_below["id"] if nearest_below else None,
            "trade_plans": trade_plans,
            "recent_events": recent_events,
            "health": {
                "bars": n_bars,
                "last_bar_ny": last_bar_ny,
                "bar_age_min": bar_age_min,
                "warnings": health_warns,
            },
            "provenance": provenance,
            "model": {
                "exists": model is not None,
                "calibrated_at": (model or {}).get("calibrated_at_utc"),
                "mr5b_ok": bool(isinstance(mr_model, dict) and mr_model.get("ok")),
                "own_history_ok": bool(isinstance(own, dict) and own.get("ok")),
                "stale": stale, "stale_reason": reason,
            },
            "bars_meta": {
                "first_ny_key": int(bars.keys[0]) if n_bars else None,
                "last_ny_key": int(bars.keys[-1]) if n_bars else None,
            },
        }
        return symbol_view

    def _news_list(self, rows: list[dict[str, Any]], now_dt: datetime) -> list[dict[str, Any]]:
        now_ep = int(now_dt.timestamp())
        out = []
        for r in rows:
            ep = int(r.get("utc_epoch") or 0)
            mins = (ep - now_ep) / 60.0
            out.append({
                "utc_time": r.get("utc_time"),
                "ny_time": r.get("ny_time"),
                "utc_epoch": ep,
                "ny_key": r.get("ny_key"),
                "minutes_until": round(mins, 1),
                "currency": r.get("currency"),
                "country": r.get("country"),
                "importance": r.get("importance"),
                "kind": r.get("kind"),
                "headline": r.get("headline"),
                "event_name": r.get("event_name"),
                "event_id": r.get("event_id"),
            })
        return out

    # ------------------------------------------------------------------
    def _build_alerts(self, symbol_views: list[dict[str, Any]],
                      feed_health: dict[str, Any],
                      global_news: list[dict[str, Any]],
                      usd: dict[str, Any] | None) -> list[dict[str, Any]]:
        alerts: list[dict[str, Any]] = []

        def add(sev: str, key: str, text: str, symbol: str = ""):
            alerts.append({"severity": sev, "key": key, "text": text, "symbol": symbol})

        fh = feed_health.get("level")
        if fh == "crit":
            add("high", "feed:crit", "Feed stale/missing: " + "; ".join(feed_health.get("warnings", [])))
        elif fh == "warn":
            add("medium", "feed:warn", "Feed warning: " + "; ".join(feed_health.get("warnings", [])))
        if self.calib_running:
            add("info", "calib:running", "Calibration running: " + self.calib_progress)
        for logical, err in self.calib_errors.items():
            add("medium", f"calib:err:{logical}", f"Calibration error {logical}: {err}")
        # global upcoming news within 30m
        for n in global_news:
            m = n.get("minutes_until")
            if m is not None and -10 <= m <= 30 and int(n.get("importance", 0)) >= 3:
                sev = "high" if abs(m) <= 5 else "medium"
                add(sev, f"news:{n.get('event_id') or n.get('utc_time')}",
                    f"High-impact {n.get('currency')} {n.get('event_name')} in {m:+.0f}m")
        for sv in symbol_views:
            logical = sv["logical"]
            q = sv["quote"]
            market_open = bool(sv["clock"].get("market_open", True))
            if market_open and q["level"] == "crit":
                age_txt = f"{q['age_sec']:.0f}s" if q.get("age_sec") is not None else "n/a"
                add("high", f"{logical}:quote_crit",
                    f"{logical} quote stale ({age_txt}) or missing", logical)
            elif market_open and q["level"] == "warn":
                age_txt = f"{q['age_sec']:.0f}s" if q.get("age_sec") is not None else "n/a"
                add("medium", f"{logical}:quote_warn",
                    f"{logical} quote age {age_txt}", logical)
            mr = sv["mr5b"]
            if mr.get("warning_range_vs_spread"):
                add("medium", f"{logical}:range_spread",
                    f"{logical} expected 1h range {mr.get('expected_1h_points')} pts is < 3x spread "
                    f"({mr.get('range_spread_multiple')}x)", logical)
            if mr.get("mood") == "Stormy":
                add("info", f"{logical}:stormy", f"{logical} Storm mood: expected 1h RV {mr.get('expected_1h_bps')} bps", logical)
            if sv["clock"].get("in_rollover"):
                add("info", f"{logical}:rollover", f"{logical} in rollover window {sv['clock'].get('rollover_window')}", logical)
            if sv["news"]["active"].get("label") != "clear":
                add("medium", f"{logical}:news_active",
                    f"{logical} news window {sv['news']['active']['label']}", logical)
            # recent high reversal-risk breaks (last 90 minutes only to avoid stale noise)
            risk_alerts = 0
            for ev in sv["recent_events"][:8]:
                if ev.get("age_min") is not None and ev["age_min"] > 90:
                    continue
                if risk_alerts >= 2:
                    break
                r = ev.get("risk")
                if isinstance(r, dict) and r.get("available") and r.get("label") == "High":
                    add("medium", f"{logical}:risk:{ev['id']}",
                        f"{logical} {ev['level_type']} break {ev['price_str']} reversal risk High "
                        f"p={r.get('p')} ({ev.get('age_min')}m ago)", logical)
                    risk_alerts += 1
            crit = sv["spec"].get("critical") or []
            if crit:
                add("high", f"{logical}:spec_crit", f"{logical} spec guard: " + "; ".join(crit), logical)
            if sv["spec_baseline_warnings"]:
                add("medium", f"{logical}:spec_change",
                    f"{logical} " + "; ".join(sv["spec_baseline_warnings"]), logical)
        order = {"high": 0, "medium": 1, "info": 2}
        alerts.sort(key=lambda a: (order.get(a["severity"], 9), a["symbol"], a["text"]))
        # de-dupe keys
        seen = set()
        out = []
        for a in alerts:
            if a["key"] in seen:
                continue
            seen.add(a["key"])
            out.append(a)
        return out

    def _feed_health(self, status: dict[str, Any] | None,
                     symbols_obj: dict[str, Any] | None,
                     now_dt: datetime) -> dict[str, Any]:
        now_ep = int(now_dt.timestamp())
        warnings: list[str] = []
        exists = self.feed.exists()
        if not exists:
            warnings.append(f"feed directory missing: {self.feed_dir}")
        if status is None:
            warnings.append("status.json missing/unreadable")
        stale_warn = float(self.cfg.get("feed_stale_warn_sec", 15))
        stale_crit = float(self.cfg.get("feed_stale_crit_sec", 60))
        heartbeat_age = None
        file_age = None
        if status is not None:
            meta = status.get("_file", {})
            if meta.get("mtime"):
                file_age = max(0.0, time.time() - float(meta["mtime"]))
            ue = status.get("updated_utc_epoch")
            if ue is None:
                ue_dt = parse_utc_dt(str(status.get("updated_utc", "")))
                if ue_dt is not None:
                    ue = int(ue_dt.timestamp())
            if ue is not None:
                heartbeat_age = max(0.0, now_ep - float(ue))
        if heartbeat_age is None:
            heartbeat_age = file_age
        hp = status.get("history_pending") if status is not None else None
        seeding = hp is not None and int(hp) > 0
        level = "ok"
        if heartbeat_age is None or heartbeat_age >= stale_crit:
            if seeding:
                # first-time history sync can block the EA timer for a while
                level = "warn"
                warnings.append(
                    f"EA busy seeding history (heartbeat {heartbeat_age if heartbeat_age is not None else 'n/a'}s)")
            else:
                level = "crit"
                warnings.append(f"EA heartbeat age {heartbeat_age if heartbeat_age is not None else 'n/a'}s")
        elif heartbeat_age >= stale_warn:
            level = "warn"
            warnings.append(f"EA heartbeat age {heartbeat_age:.0f}s")
        if status is not None:
            if status.get("connected") in (False, 0, "0"):
                level = "crit" if level == "ok" else level
                warnings.append("terminal not connected")
            if status.get("last_error"):
                warnings.append("EA error: " + str(status["last_error"]))
            if seeding:
                if level == "ok":
                    level = "warn"
                warnings.append(f"history seeding pending ({hp} symbols)")
            sm = status.get("server_minus_gmt_min")
            if sm is not None:
                # expected offset from server zone
                try:
                    off = self.conv.server_tz.utcoffset(now_dt.astimezone(self.conv.server_tz))
                    exp_min = int(off.total_seconds() // 60) if off else 0
                    if abs(int(sm) - exp_min) > 5:
                        warnings.append(f"server offset mismatch: feed {sm}m vs expected {exp_min}m")
                except Exception:
                    pass
        if symbols_obj is None:
            warnings.append("symbols.json missing")
        news_meta = self.news_meta or {}
        if not news_meta.get("exists"):
            if level == "ok":
                level = "warn"
            warnings.append("news.csv missing")
        else:
            nm = news_meta.get("mtime")
            if nm:
                news_age_min = max(0.0, (time.time() - float(nm)) / 60.0)
                if news_age_min > float(self.cfg.get("news_stale_warn_min", 45)):
                    if level == "ok":
                        level = "warn"
                    warnings.append(f"news.csv age {news_age_min:.0f}m")
        if status is not None and status.get("news_error"):
            if level == "ok":
                level = "warn"
            warnings.append("news error: " + str(status["news_error"]))
        return {
            "exists": exists,
            "dir": str(self.feed_dir),
            "level": level,
            "heartbeat_age_sec": heartbeat_age,
            "file_age_sec": file_age,
            "warnings": warnings,
            "status": status or {},
        }

    # ------------------------------------------------------------------
    def build_state(self, status=None, symbols_obj=None, quotes_obj=None) -> dict[str, Any]:
        now_dt = _now_utc()
        now_ep = int(now_dt.timestamp())
        feed_health = self._feed_health(status, symbols_obj, now_dt)
        symbols_map = {}
        if isinstance(symbols_obj, dict):
            if "symbols" in symbols_obj and isinstance(symbols_obj["symbols"], dict):
                symbols_map = symbols_obj["symbols"]
            else:
                symbols_map = {k: v for k, v in symbols_obj.items()
                               if not k.startswith("_") and isinstance(v, dict)}
        quotes_map = {}
        if isinstance(quotes_obj, dict):
            q = quotes_obj.get("quotes")
            if isinstance(q, dict):
                quotes_map = q
            else:
                quotes_map = {k: v for k, v in quotes_obj.items()
                              if not k.startswith("_") and isinstance(v, dict)}
        # global D1.2 clock per class
        clock_by_class = {}
        for cls in ("fx", "index", "oil", "metal"):
            c = compute_d12_clock(now_dt, cls, self.cfg.raw, self.conv)
            d = asdict(c)
            d["session_label"] = d["session"].upper()
            d["rth_short"] = d["rth_state"]
            d["next_session_in"] = fmt_duration(d["minutes_to_next_session"])
            d["rollover_in"] = fmt_duration(d["minutes_to_rollover"])
            clock_by_class[cls] = d
        # ensure runtime bars current; build views
        symbol_views = []
        for sym in self.cfg.symbols:
            sv = self._build_symbol_view(sym, symbols_map, quotes_map, status,
                                         now_dt, clock_by_class, self.cfg.raw)
            symbol_views.append(sv)
        # global news upcoming
        news_cfg = self.cfg.section("news")
        global_upcoming = self._news_list(
            self.news_index.upcoming(now_ep, news_cfg, None,
                                     limit=int(news_cfg.get("upcoming_list", 8))),
            now_dt)
        # USD strength across FX7
        bars_by_sym = {}
        for sym in self.cfg.symbols:
            if sym.cls == "fx":
                rt = self.runtimes.get(sym.logical)
                if rt is not None:
                    bars_by_sym[sym.logical] = rt.bars
        usd_cfg = self.cfg.section("usd_strength")
        try:
            usd = usd_strength(bars_by_sym, self.cfg.symbols_by_logical,
                               [int(h) for h in usd_cfg.get("horizons_min", [15, 60, 240, 1440])],
                               float(usd_cfg.get("neutral_bps", 0.5)))
        except Exception as e:  # noqa: BLE001
            usd = {"summary_label": "n/a", "horizons": {}, "error": str(e)}
        alerts = self._build_alerts(symbol_views, feed_health, global_upcoming, usd)
        # calibration status / model summaries
        calib_models = []
        short_years = float(self.cfg.section("history").get("short_history_warn_years", 1.0))
        for sym in self.cfg.symbols:
            m = load_symbol_model(self.state_dir, sym.logical)
            if m is None:
                calib_models.append({
                    "logical": sym.logical, "exists": False,
                    "short_history": False,
                    "short_history_threshold": short_years,
                })
                continue
            own = m.get("own_history") or {}
            th = m.get("training_history")
            if not isinstance(th, dict) and isinstance(m.get("m1"), dict):
                mk = m["m1"]
                fk = mk.get("first_ny_key"); lk = mk.get("last_ny_key")
                if fk and lk:
                    fk = int(fk); lk = int(lk)
                    fd = date.fromordinal(fk // 1440); ld = date.fromordinal(lk // 1440)
                    days = max(0, (lk - fk) / 1440.0)
                    yrs = days / 365.25
                    th = {
                        "start_date": fd.isoformat(), "end_date": ld.isoformat(),
                        "span_days": round(days, 2),
                        "span_months": round(yrs * 12, 2),
                        "span_years": round(yrs, 3),
                        "m1_rows": mk.get("rows"),
                        "sources": ["MT5 live M1"],
                        "source_summary": "MT5 live M1",
                    }
            span_years = float((th or {}).get("span_years", 0)) if isinstance(th, dict) else 0.0
            calib_models.append({
                "logical": sym.logical,
                "exists": True,
                "calibrated_at": m.get("calibrated_at_utc"),
                "age_sec": max(0.0, time.time() - float(m.get("calibration_unix", 0))),
                "mr5b_ok": bool((m.get("mr5b") or {}).get("ok")),
                "mr5b_r2_1h": ((m.get("mr5b") or {}).get("targets") or {}).get("1h", {}).get("r2_train"),
                "mr5b_r2_1d": ((m.get("mr5b") or {}).get("targets") or {}).get("1d", {}).get("r2_train"),
                "own_history_ok": bool(own.get("ok")) if sym.reversal_provenance != "fx_ce2" else None,
                "own_auc_val": own.get("auc_val") if isinstance(own, dict) else None,
                "own_n_events": own.get("n_events") if isinstance(own, dict) else None,
                "own_calibration": own.get("calibration") if isinstance(own, dict) else None,
                "own_calibration_metrics": (
                    own.get("calibration_metrics") if isinstance(own, dict) else None),
                "provenance": m.get("reversal_provenance"),
                "training_history": th,
                "short_history": bool(span_years < short_years),
                "short_history_threshold": short_years,
            })
        with self.calib_lock:
            calib = {
                "running": self.calib_running,
                "progress": self.calib_progress,
                "queue": list(self.calib_queue),
                "current": self.calib_current,
                "errors": dict(self.calib_errors),
                "models": calib_models,
            }
        state = {
            "version": __version__,
            "read_only": True,
            "generated_at_utc": _iso(time.time()),
            "generated_at_utc_epoch": time.time(),
            "refresh_sec": int(self.cfg.get("dashboard_refresh_sec", 5)),
            "feed": feed_health,
            "clocks": clock_by_class,
            "news": {
                "upcoming": global_upcoming,
                "rows": len(self.news_rows),
                "updated": self.news_meta.get("mtime"),
                "stale_warn_min": self.cfg.get("news_stale_warn_min", 45),
            },
            "usd_strength": usd,
            "alerts": alerts,
            "calibration": calib,
            "ce2_calibration": self.ce2_calibration,
            "symbols": symbol_views,
            "config_summary": {
                "risk_usd": self.cfg.get("risk_usd", 100.0),
                "sl_expected_range_mult": self.cfg.get("sl_expected_range_mult", 1.0),
                "tp_r_multiples": self.cfg.get("tp_r_multiples", [1.0, 2.0]),
                "range_warn_spread_multiple": self.cfg.get("range_warn_spread_multiple", 3.0),
                "server_tz": self.cfg.get("server_tz"),
                "ny_tz": self.cfg.get("ny_tz"),
            },
        }
        return state

    # ------------------------------------------------------------------
    def write_outputs(self, state: dict[str, Any]) -> tuple[Path, Path]:
        state_path = self.state_dir / "storm_radar_state.json"
        atomic_write_json(state_path, state)
        from .dashboard import render_dashboard
        html = render_dashboard(state, serve_mode=False)
        html_path = self.state_dir / "dashboard.html"
        from .model_store import atomic_write_text
        atomic_write_text(html_path, html)
        return state_path, html_path

    def refresh_once(self) -> dict[str, Any]:
        status, symbols_obj, quotes_obj = self.sync_feed()
        self.maybe_start_calibration(status)
        self._save_spec_baseline_if_dirty()
        state = self.build_state(status, symbols_obj, quotes_obj)
        self.write_outputs(state)
        if self.notify:
            self._maybe_notify(state)
        now = time.time()
        if now - self.last_saved_symbols >= 300.0 and not self.calib_running:
            for rt in self.runtimes.values():
                try:
                    rt.save_caches_if_due(now, 299.0)
                except Exception:
                    pass
            self.last_saved_symbols = now
        return state

    def _maybe_notify(self, state: dict[str, Any]):
        try:
            import subprocess
            now = time.time()
            cooldown = float(self.cfg.get("notify_cooldown_sec", 300))
            for a in state.get("alerts", []):
                if a.get("severity") not in ("high", "medium"):
                    continue
                key = a.get("key", "")
                if not key:
                    continue
                if now - self._last_alerts.get(key, 0) < cooldown:
                    continue
                self._last_alerts[key] = now
                msg = a.get("text", "")[:200].replace('"', "'")
                subprocess.run(["osascript", "-e",
                                f'display notification "{msg}" with title "Storm Radar"'],
                               check=False, timeout=5)
        except Exception:
            pass

    def save_all_caches(self):
        for rt in self.runtimes.values():
            try:
                rt.save_caches_now()
            except Exception:
                pass
