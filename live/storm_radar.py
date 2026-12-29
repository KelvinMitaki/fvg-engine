#!/usr/bin/env python3
"""Storm Radar + Level Monitor — read-only live dashboard and calibration CLI.

Examples:
  # calibrate from current MT5 feed files (M1 history must be exported first)
  python3 live/storm_radar.py --calibrate

  # run continuous dashboard (auto-calibrates missing/stale models when history ready)
  python3 live/storm_radar.py --serve --open

  # single snapshot (no background calibration)
  python3 live/storm_radar.py --once
"""
from __future__ import annotations

import argparse
import http.server
import os
import sys
import threading
import time
import webbrowser
from functools import partial
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))

from storm_radar.calibrate import calibrate_symbol  # noqa: E402
from storm_radar.ce2 import load_hmm_artifact  # noqa: E402
from storm_radar.config import load_config, REPO_ROOT  # noqa: E402
from storm_radar.engine import StormRadarEngine, _resolve_path  # noqa: E402
from storm_radar.feed import FeedReader  # noqa: E402
from storm_radar.timeutil import WallClockConverter  # noqa: E402


class QuietHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):  # noqa: A003
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def start_server(directory: Path, port: int):
    handler = partial(QuietHTTPRequestHandler, directory=str(directory))
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", port), handler)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd


def cmd_calibrate(args) -> int:
    cfg = load_config(args.config)
    feed_dir = cfg.resolve_feed_dir(args.feed_dir)
    print(f"feed dir: {feed_dir}")
    feed = FeedReader(feed_dir)
    conv = WallClockConverter(str(cfg.get("server_tz", "Europe/Athens")),
                              str(cfg.get("ny_tz", "America/New_York")))
    ce2_cfg = cfg.section("ce2")
    hmm = load_hmm_artifact(_resolve_path(cfg, ce2_cfg.get("hmm_artifact", "live/models/ce2_hmm.json")))
    symbols_obj = feed.read_symbols() or {}
    spec_map = symbols_obj.get("symbols", symbols_obj) if isinstance(symbols_obj, dict) else {}
    wanted = None
    if args.symbols:
        wanted = {s.strip().upper() for s in args.symbols.split(",") if s.strip()}
    logs_before = time.time()
    ok_count = 0
    fail_count = 0
    for sym in cfg.symbols:
        if wanted is not None and sym.logical not in wanted:
            continue
        broker = (spec_map.get(sym.logical) or {}).get("broker_symbol", sym.broker)

        def cb(msg: str):
            print(msg, flush=True)

        res = calibrate_symbol(cfg, sym, conv, feed, hmm, broker_symbol=broker, progress=cb)
        if res.get("ok"):
            ok_count += 1
            m = res.get("model", {})
            mr = m.get("mr5b", {})
            own = m.get("own_history") or {}
            print(f"  OK {sym.logical}: mr5b={'ok' if mr.get('ok') else mr.get('error')} "
                  f"rows={mr.get('n_rows')} own={'ok '+str(own.get('auc_val')) if own.get('ok') else own.get('reason','n/a')}",
                  flush=True)
        else:
            fail_count += 1
            print(f"  FAIL {sym.logical}: {res.get('error')}", flush=True)
    print(f"calibration done: ok={ok_count} fail={fail_count} elapsed={time.time()-logs_before:.1f}s")
    return 0 if fail_count == 0 else 1


def cmd_run(args) -> int:
    cfg = load_config(args.config)
    if args.refresh:
        cfg.raw["refresh_sec"] = int(args.refresh)
        cfg.raw["dashboard_refresh_sec"] = int(args.refresh)
    auto = True if args.serve or args.loop else False
    if args.auto_calibrate:
        auto = True
    if args.no_auto_calibrate:
        auto = False
    engine = StormRadarEngine(cfg=cfg, feed_dir=args.feed_dir,
                              auto_calibrate=auto, notify=args.notify)
    httpd = None
    if args.serve:
        port = int(args.port)
        # render once before opening the browser/server so dashboard.html exists
        try:
            engine.refresh_once()
        except Exception as e:  # noqa: BLE001
            print(f"initial refresh warning: {e}", file=sys.stderr, flush=True)
        httpd = start_server(engine.state_dir, port)
        url = f"http://127.0.0.1:{port}/dashboard.html"
        print(f"serving dashboard at {url} (state dir {engine.state_dir})", flush=True)
        if args.open:
            try:
                webbrowser.open(url)
            except Exception:
                pass
    elif args.open:
        # generate once then open file
        engine.refresh_once()
        path = engine.state_dir / "dashboard.html"
        try:
            webbrowser.open(path.resolve().as_uri())
        except Exception:
            pass
        print(f"wrote {path}")
        return 0

    if not args.loop and not args.serve:
        state = engine.refresh_once()
        path = engine.state_dir / "dashboard.html"
        sp = engine.state_dir / "storm_radar_state.json"
        print(f"wrote {sp}")
        print(f"wrote {path}")
        feed = state.get("feed", {})
        print(f"feed={feed.get('level')} heartbeat={feed.get('heartbeat_age_sec')} "
              f"alerts={len(state.get('alerts', []))} symbols={len(state.get('symbols', []))}")
        engine.save_all_caches()
        return 0

    interval = max(1, int(cfg.get("refresh_sec", 5)))
    print(f"running loop every {interval}s; Ctrl-C to stop", flush=True)
    try:
        while True:
            t0 = time.time()
            try:
                state = engine.refresh_once()
                if args.verbose:
                    print(f"{state.get('generated_at_utc')} alerts={len(state.get('alerts', []))} "
                          f"calib={state.get('calibration', {}).get('running')}", flush=True)
            except Exception as e:  # noqa: BLE001
                print(f"refresh error: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            dt = interval - (time.time() - t0)
            if dt > 0:
                time.sleep(dt)
    except KeyboardInterrupt:
        print("\nstopping; saving caches...", flush=True)
    finally:
        engine.save_all_caches()
        if httpd is not None:
            httpd.shutdown()
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Storm Radar + Level Monitor (read-only)")
    ap.add_argument("--config", default=None, help="path to storm_radar_config.json")
    ap.add_argument("--feed-dir", default=None,
                    help="MQL5/Files/StormRadar directory (default: auto-detect / env STORM_RADAR_FEED_DIR)")
    ap.add_argument("--once", action="store_true", help="write one snapshot/dashboard and exit")
    ap.add_argument("--loop", action="store_true", help="continuous refresh loop")
    ap.add_argument("--serve", action="store_true", help="continuous loop + local HTTP server")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--open", action="store_true", help="open dashboard in browser")
    ap.add_argument("--notify", action="store_true", help="macOS notifications for high/medium alerts")
    ap.add_argument("--calibrate", action="store_true", help="run calibration synchronously then exit")
    ap.add_argument("--symbols", default=None, help="comma-separated logical symbols for --calibrate")
    ap.add_argument("--refresh", type=int, default=None, help="override refresh seconds")
    ap.add_argument("--auto-calibrate", action="store_true", help="enable background calibration")
    ap.add_argument("--no-auto-calibrate", action="store_true", help="disable background calibration")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()
    if args.calibrate:
        return cmd_calibrate(args)
    if args.once:
        args.loop = False
        args.serve = False
    return cmd_run(args)


if __name__ == "__main__":
    raise SystemExit(main())
