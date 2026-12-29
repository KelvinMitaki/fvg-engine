"""Offline/background per-symbol calibration: MR-5b + own-history + caches."""
from __future__ import annotations

import time
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Callable

from . import wavelet as WV
from .bars import (
    M1Data,
    build_panel_from_arrays,
    load_m1_full,
    load_m1_research_csv,
)
from .ce2 import compute_hmm_on_slice
from .config import Config, REPO_ROOT, SymbolCfg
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


def _resolve_repo_path(p: str | Path) -> Path:
    q = Path(p).expanduser()
    return q if q.is_absolute() else REPO_ROOT / q


def _load_calibration_history(cfg: Config, sym: SymbolCfg, feed: FeedReader,
                              conv: WallClockConverter):
    """Load deepest available history, merging FX research 2020-2026 + live M1."""
    live_path = feed.m1_path(sym.logical)
    live = load_m1_full(live_path, conv) if live_path.exists() else M1Data()
    live_rows = len(live)
    hcfg = cfg.section("history")
    sources: list[str] = []
    research_path = None
    research_rows = 0
    merged = live
    if sym.cls == "fx":
        rdir = _resolve_repo_path(hcfg.get("fx_research_m1_dir", "data/research/bars"))
        pattern = str(hcfg.get("fx_research_m1_pattern", "m1_bars_{logical}_M1.csv"))
        rp = rdir / pattern.format(logical=sym.logical)
        if rp.exists():
            research_path = rp
            live_first_key = int(live.keys[0]) if live_rows else None
            max_key = live_first_key if live_first_key is not None else None
            research = load_m1_research_csv(rp, conv, max_key=max_key)
            research_rows = len(research)
            if research_rows:
                merged = M1Data()
                for name in ("ts", "o", "h", "l", "c", "vol", "spread", "keys"):
                    getattr(merged, name).extend(getattr(research, name))
                if live_rows:
                    for name in ("ts", "o", "h", "l", "c", "vol", "spread", "keys"):
                        getattr(merged, name).extend(getattr(live, name))
                else:
                    merged.ts = research.ts; merged.o = research.o
                    merged.h = research.h; merged.l = research.l
                    merged.c = research.c; merged.vol = research.vol
                    merged.spread = research.spread; merged.keys = research.keys
                if live_rows:
                    r0 = date.fromordinal(int(research.keys[0]) // 1440).isoformat()
                    r1 = date.fromordinal(int(research.keys[-1]) // 1440).isoformat()
                    sources.append(f"research M1 {r0}..{r1}")
                else:
                    r0 = date.fromordinal(int(research.keys[0]) // 1440).isoformat()
                    r1 = date.fromordinal(int(research.keys[-1]) // 1440).isoformat()
                    sources.append(f"research M1 {r0}..{r1}")
            if live_rows:
                l0 = date.fromordinal(int(live.keys[0]) // 1440).isoformat()
                l1 = date.fromordinal(int(live.keys[-1]) // 1440).isoformat()
                sources.append(f"MT5 live M1 {l0}..{l1}")
        elif live_rows:
            l0 = date.fromordinal(int(live.keys[0]) // 1440).isoformat()
            l1 = date.fromordinal(int(live.keys[-1]) // 1440).isoformat()
            sources.append(f"MT5 live M1 {l0}..{l1}")
    elif live_rows:
        l0 = date.fromordinal(int(live.keys[0]) // 1440).isoformat()
        l1 = date.fromordinal(int(live.keys[-1]) // 1440).isoformat()
        sources.append(f"MT5 live M1 {l0}..{l1}")
    meta = {
        "live_rows": live_rows,
        "research_rows": research_rows,
        "merged_rows": len(merged),
        "sources": sources,
        "source_summary": " + ".join(sources) if sources else "unknown",
        "research_path": str(research_path) if research_path else "",
        "live_path": str(live_path) if live_path.exists() else "",
    }
    return merged, meta


def _training_history(m1: M1Data, panel_len: int, meta: dict[str, Any]) -> dict[str, Any]:
    if len(m1.keys) == 0:
        return {"sources": meta.get("sources", []), "source_summary": meta.get("source_summary", "")}
    first_key = int(m1.keys[0]); last_key = int(m1.keys[-1])
    first_d = date.fromordinal(first_key // 1440)
    last_d = date.fromordinal(last_key // 1440)
    first_ts = int(m1.ts[0]); last_ts = int(m1.ts[-1])
    span_days = max(0.0, (last_ts - first_ts) / 86400.0)
    span_years = span_days / 365.25
    span_months = span_years * 12.0
    return {
        "start_date": first_d.isoformat(),
        "end_date": last_d.isoformat(),
        "span_days": round(span_days, 2),
        "span_months": round(span_months, 2),
        "span_years": round(span_years, 3),
        "m1_rows": len(m1.keys),
        "panel_intervals": int(panel_len),
        "live_m1_rows": int(meta.get("live_rows", 0)),
        "research_m1_rows": int(meta.get("research_rows", 0)),
        "sources": list(meta.get("sources", [])),
        "source_summary": meta.get("source_summary", ""),
        "research_path": meta.get("research_path", ""),
    }


def calibrate_symbol(cfg: Config, sym: SymbolCfg, conv: WallClockConverter,
                     feed: FeedReader, hmm_artifact: dict[str, Any] | None,
                     broker_symbol: str | None = None,
                     progress: Callable[[str], None] | None = None) -> dict[str, Any]:
    t0 = time.time()

    def log(msg: str):
        if progress:
            progress(f"[{sym.logical}] {msg}")

    path = feed.m1_path(sym.logical)
    m1, history_meta = _load_calibration_history(cfg, sym, feed, conv)
    n_bars = len(m1)
    if n_bars < 500:
        detail = f"M1 file missing: {path}" if not path.exists() and not history_meta.get("research_rows") else f"too few M1 bars: {n_bars}"
        return {"ok": False, "error": detail, "logical": sym.logical}
    if history_meta.get("research_rows"):
        log(f"loaded {n_bars} M1 bars ({history_meta.get('source_summary')})")
    else:
        log(f"loaded {n_bars} M1 bars ({history_meta.get('source_summary')})")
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
    live_st = path.stat() if path.exists() else None
    training_history = _training_history(m1, n_panel, history_meta)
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
            "file_size": live_st.st_size if live_st else 0,
            "file_mtime": live_st.st_mtime if live_st else 0,
            "live_rows": history_meta.get("live_rows", 0),
            "research_rows": history_meta.get("research_rows", 0),
            "source_summary": history_meta.get("source_summary", ""),
        },
        "training_history": training_history,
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
