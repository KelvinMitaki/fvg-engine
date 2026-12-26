#!/usr/bin/env bash
# Compile MQL5 sources from src/mql5 into the installed MT5 portable tree.
#
# Usage: scripts/compile_mql5.sh <relative-or-absolute .mq5 path under src/mql5> [expert|script]
#   scripts/compile_mql5.sh FVGProbe.mq5
#   scripts/compile_mql5.sh FVGCalendarExport.mq5 script
#
# Copies the source into <MT5>/MQL5/Experts/FVGEngine (or Scripts/FVGEngine),
# invokes MetaEditor64.exe via the bundled Wine in command-line compile mode,
# and prints the UTF-16 log.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
WINE_BASE="/Users/kelvinmitaki/Library/Application Support/net.metaquotes.wine.metatrader5"
MT5="/Users/kelvinmitaki/Library/Application Support/net.metaquotes.wine.metatrader5/drive_c/Program Files/MetaTrader 5"
WINE="/Applications/MetaTrader 5.app/Contents/SharedSupport/wine/bin/wine"

src_arg="${1:?usage: compile_mql5.sh <path under src/mql5, e.g. FVGProbe.mq5> [expert|script]}"
kind="${2:-expert}"

case "$src_arg" in
  /*) src="$src_arg" ;;
  *)  src="$ROOT/src/mql5/$src_arg" ;;
esac

if [[ ! -f "$src" ]]; then
  echo "source not found: $src" >&2
  exit 2
fi

name="$(basename "$src")"
case "$kind" in
  script)
    dest_dir="$MT5/MQL5/Scripts/FVGEngine"
    win_src="C:\\Program Files\\MetaTrader 5\\MQL5\\Scripts\\FVGEngine\\$name"
    win_log="C:\\Program Files\\MetaTrader 5\\MQL5\\Scripts\\FVGEngine\\${name%.mq5}.compile.log"
    ;;
  *)
    dest_dir="$MT5/MQL5/Experts/FVGEngine"
    win_src="C:\\Program Files\\MetaTrader 5\\MQL5\\Experts\\FVGEngine\\$name"
    win_log="C:\\Program Files\\MetaTrader 5\\MQL5\\Experts\\FVGEngine\\${name%.mq5}.compile.log"
    ;;
esac
log_path="$dest_dir/${name%.mq5}.compile.log"

mkdir -p "$dest_dir"
# Copy the whole source tree so #include files (src/mql5/fvg/*.mqh) travel with the program.
cp -R "$ROOT/src/mql5/." "$dest_dir/"
rm -f "$dest_dir/${name%.mq5}.ex5" "$log_path"

# MetaEditor CLI must be invoked from a Windows shell: passing /compile:... directly
# through the bundled Wine binary drops the arguments. A temp .bat avoids that.
bat="$MT5/_fvg_compile.bat"
{
  printf '@echo off\r\n'
  printf 'cd /d "C:\\Program Files\\MetaTrader 5"\r\n'
  printf '"C:\\Program Files\\MetaTrader 5\\MetaEditor64.exe" /portable /compile:"%s" /log:"%s"\r\n' "$win_src" "$win_log"
  printf 'exit /b %%ERRORLEVEL%%\r\n'
} > "$bat"

set +e
WINEPREFIX="$WINE_BASE" WINEDLLOVERRIDES="mscoree=" WINEDEBUG=-all \
  "$WINE" cmd /c "C:\\Program Files\\MetaTrader 5\\_fvg_compile.bat"
status=$?
set -e
rm -f "$bat"

if [[ ! -f "$log_path" ]]; then
  echo "compile failed: no log produced (status $status)" >&2
  exit 1
fi

python3 - "$log_path" <<'PY'
import sys
from pathlib import Path

raw = Path(sys.argv[1]).read_bytes()
for enc in ("utf-16", "utf-8"):
    try:
        text = raw.decode(enc)
        break
    except Exception:
        continue
else:
    text = raw.decode("latin-1")

lines = text.splitlines()
keep = [ln for ln in lines if "generating code" not in ln]
print("\n".join(keep[-12:]).strip())
PY
