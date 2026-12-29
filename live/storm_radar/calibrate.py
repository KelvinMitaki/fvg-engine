"""Offline/background per-symbol calibration: MR-5b + own-history + caches."""
from __future__ import annotations

import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import wavelet as WV
from .bars import build_panel_from_arrays, load_m1_full
from .ce2 import compute_hmm_on_slice
from .config import Config, SymbolCfg
from .feed import FeedReader
from .model_store import (
    atomic_write_json,
    feature_cache_path,
    model_path,
    panel_cache_path,
    write_feature_cache,
    write_panel_cache,
)
from .mr5b import feature_row_at, fit_mr5b_precomputed
from .ownhistory import calibrate_own_history
from .timeutil import WallClockConverter


def _iso_utc(now: float) -> str:
    return datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def calibrate_symbol(cfg: Config, sym: SymbolCfg, conv: WallClockConverter,
                     feed: FeedReader, hmm_artifact: dict[str, Any] | None,
                     broker_symbol: str | None = None,
                     progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    t0 = time.time()

    def log(msg: str):
        if progress:
            progress(f"[{sym.logical}] {msg}")

    path = feed.m1_path(sym.logical)
    if not path.exists():
        return {"ok": False, "error": f"M1 file missing: {path}", "logical": sym.logical}
    m1 = load_m1_full(path, conv)
    n_bars = len(m1)
    if n_bars < 500:
        return {"ok": False, "error": f"too few M1 bars: {n_bars}", "logical": sym.logical}
    log(f"loaded {n_bars} M1 bars")
    panel = build_panel_from_arrays(m1.keys, m1.o, m1.h, m1.l, m1.c)
    n_panel = len(panel)
    if n_panel < 200:
        return {"ok": False, "error": f"too few 15m intervals: {n_panel}", "logical": sym.logical,
                "n_bars": n_bars, "n_panel": n_panel}
    mr_cfg = cfg.section("mr5b")
    J = int(mr_cfg.get("wavelet_levels", 10))
    W = int(mr_cfg.get("wavelet_window", 96))
    stride = int(mr_cfg.get("stride", 8))
    mood_q = cfg.get("mood_quantiles", [0.33, 0.75])
    keep_panel = int(mr_cfg.get("recent_panel_intervals", 7600))
    keep_feat = int(mr_cfg.get("recent_feature_intervals", 6500))
    wpref, max_lag = WV.causal_modwt_prefix_sq(panel.ret15, J)
    warmup = min(max_lag + W + max(0, W - 1), n_panel - 10)
    prv2 = [0.0] * (n_panel + 1)
    acc = 0.0
    for i in range(n_panel):
        v = panel.rv15[i]
        acc += v * v
        prv2[i + 1] = acc
    mr_model = fit_mr5b_precomputed(panel, wpref, prv2, warmup, max_lag,
                                    mr_cfg, mood_q, keep_panel)
    log(f"panel={n_panel} warmup={warmup} mr5b_ok={mr_model.get('ok')} rows={mr_model.get('n_rows')}")
    # HMM posteriors only needed for FX CE-2 live features
    if sym.reversal_provenance == "fx_ce2":
        p_multi, p_single, _hmm_info = compute_hmm_on_slice(
            panel, wpref, prv2, 0, warmup, stride, hmm_artifact,
            sym.logical, J, W)
    else:
        p_multi = [0.5] * n_panel
        p_single = [0.5] * n_panel
    # save recent panel cache
    start_panel = max(0, n_panel - keep_panel)
    write_panel_cache(panel_cache_path(cfg.state_dir, sym.logical), panel, start_panel)
    # save recent feature cache
    start_feat = max(0, n_panel - keep_feat)
    fkeys: list[int] = []
    frows: list[list[float]] = []
    for i in range(start_feat, n_panel):
        f = feature_row_at(panel, wpref, prv2, i, J, W)
        row = [f["lrv1"], f["lrv15"], f["lrv1h"], f["lrv1d"]] + \
              [f[f"lw{j}"] for j in range(1, 11)] + \
              [float(p_multi[i]), float(p_single[i])]
        fkeys.append(int(panel.key[i]))
        frows.append(row)
    write_feature_cache(feature_cache_path(cfg.state_dir, sym.logical), fkeys, frows)
    log(f"wrote caches panel_rows={n_panel - start_panel} feature_rows={len(fkeys)}")
    own_model = None
    if sym.reversal_provenance != "fx_ce2":
        log("running own-history calibration...")
        d0 = date.fromordinal(int(panel.day[0])).isoformat()
        d1 = date.fromordinal(int(panel.day[-1])).isoformat()
        own_model = calibrate_own_history(
            m1, panel, wpref, prv2, warmup,
            cfg.section("own_history"), cfg.section("levels"),
            sym.logical, sym.cls, (d0, d1), J, W)
        log(f"own_history ok={own_model.get('ok')} events={own_model.get('n_events')} "
            f"used={own_model.get('n_events_used')} auc_val={own_model.get('auc_val')}"
            + (f" reason={own_model.get('reason')}" if not own_model.get("ok") else ""))
    now = time.time()
    model = {
        "version": 1,
        "logical": sym.logical,
        "broker_symbol": broker_symbol or sym.broker,
        "symbol_class": sym.cls,
        "reversal_provenance": sym.reversal_provenance,
        "calibrated_at_utc": _iso_utc(now),
        "calibration_unix": now,
        "m1": {
            "rows": n_bars,
            "first_ny_key": int(m1.keys[0]),
            "last_ny_key": int(m1.keys[-1]),
            "last_server_ts": m1.last_server_ts(),
            "file_size": path.stat().st_size,
            "file_mtime": path.stat().st_mtime,
        },
        "mr5b": mr_model,
        "panel_state": {
            "first_global_index": start_panel,
            "n_total": n_panel,
            "warmup": warmup,
            "max_lag": max_lag,
            "stride": stride,
            "wavelet_levels": J,
            "wavelet_window": W,
            "keep_panel": keep_panel,
            "keep_features": keep_feat,
            "prev_close": panel.last_close,
            "last_interval_key": int(panel.key[-1]),
        },
        "own_history": own_model,
        "ce2": ({"model_name": cfg.section("ce2").get("model_name", "CE2_M1_ce1_all8e"),
                 "provenance": "FX CE-2 all8e frozen PV-1b model (OLS linear-prob)"}
                if sym.reversal_provenance == "fx_ce2" else None),
        "calibration_elapsed_sec": round(time.time() - t0, 2),
    }
    atomic_write_json(model_path(cfg.state_dir, sym.logical), model)
    log(f"model saved elapsed={time.time() - t0:.1f}s")
    return {"ok": True, "logical": sym.logical, "model": model}
