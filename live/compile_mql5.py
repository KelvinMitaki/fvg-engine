#!/usr/bin/env python3
"""Compile an MQL5 source from live/mql5 into the local MT5 portable tree."""
from __future__ import annotations
import argparse, os, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOME = Path.home()
WINEPREFIX = HOME / "Library/Application Support/net.metaquotes.wine.metatrader5"
MT5 = WINEPREFIX / "drive_c/Program Files/MetaTrader 5"
WINE = Path("/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine")


def compile_one(src: Path, kind: str = "script") -> Path:
    name = src.name
    if kind == "script":
        dest_dir = MT5 / "MQL5/Scripts/StormRadar"
        win_src = f"C:\\Program Files\\MetaTrader 5\\MQL5\\Scripts\\StormRadar\\{name}"
        win_log = f"C:\\Program Files\\MetaTrader 5\\MQL5\\Scripts\\StormRadar\\{src.stem}.compile.log"
    else:
        dest_dir = MT5 / "MQL5/Experts/StormRadar"
        win_src = f"C:\\Program Files\\MetaTrader 5\\MQL5\\Experts\\StormRadar\\{name}"
        win_log = f"C:\\Program Files\\MetaTrader 5\\MQL5\\Experts\\StormRadar\\{src.stem}.compile.log"
    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dest_dir / name)
    # copy any .mqh includes from live/mql5 too
    for inc in src.parent.glob("*.mqh"):
        shutil.copy2(inc, dest_dir / inc.name)
    ex5 = dest_dir / (src.stem + ".ex5")
    log_path = dest_dir / (src.stem + ".compile.log")
    for p in (ex5, log_path):
        if p.exists():
            p.unlink()
    bat = MT5 / "_storm_radar_compile.bat"
    bat.write_text(
        "@echo off\r\n"
        "cd /d \"C:\\Program Files\\MetaTrader 5\"\r\n"
        f"\"C:\\Program Files\\MetaTrader 5\\MetaEditor64.exe\" /portable /compile:\"{win_src}\" /log:\"{win_log}\"\r\n"
        "exit /b %ERRORLEVEL%\r\n", encoding="ascii")
    env = {**os.environ, "WINEPREFIX": str(WINEPREFIX),
           "WINEDLLOVERRIDES": "mscoree=", "WINEDEBUG": "-all"}
    subprocess.run([str(WINE), "cmd", "/c", "C:\\Program Files\\MetaTrader 5\\_storm_radar_compile.bat"], env=env, check=False)
    bat.unlink(missing_ok=True)
    if not log_path.exists():
        raise RuntimeError("compile failed: no log produced")
    raw = log_path.read_bytes()
    text = None
    for enc in ("utf-16", "utf-8"):
        try:
            text = raw.decode(enc); break
        except Exception:
            pass
    if text is None:
        text = raw.decode("latin-1")
    lines = [ln for ln in text.splitlines() if "generating code" not in ln]
    print("\n".join(lines[-10:]).strip())
    if not ex5.exists():
        raise RuntimeError("compile failed: .ex5 missing")
    return ex5


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("--kind", choices=["script", "expert"], default="script")
    args = ap.parse_args()
    src = args.source if args.source.is_absolute() else ROOT / args.source
    ex5 = compile_one(src, args.kind)
    print(f"compiled {ex5}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
