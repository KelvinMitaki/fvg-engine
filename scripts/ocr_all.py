#!/usr/bin/env python3
"""Run scripts/ocr_vision.swift over all screenshots/discord PNGs.

Builds the Swift binary into a temp dir if needed and writes data/ocr/all.jsonl
(one JSON object per image). Parallel workers each capture their own stdout so
JSON lines never interleave.
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import pathlib
import subprocess
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
SWIFT = ROOT / "scripts" / "ocr_vision.swift"
OUT = ROOT / "data" / "ocr" / "all.jsonl"
TMP = pathlib.Path(tempfile.gettempdir()) / "fvgocr"
BIN = TMP / "ocr_vision"


def build() -> None:
    TMP.mkdir(parents=True, exist_ok=True)
    if BIN.exists() and BIN.stat().st_mtime >= SWIFT.stat().st_mtime:
        return
    subprocess.run(["swiftc", "-O", str(SWIFT), "-o", str(BIN)], check=True)


def run_one(path: str) -> str:
    res = subprocess.run([str(BIN), path], capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ocr failed for {path}: {res.stderr[:200]}")
    return res.stdout.strip()


def main() -> int:
    build()
    paths = sorted(str(p) for p in (ROOT / "screenshots" / "discord").rglob("*.png"))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    results: dict[str, str] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(run_one, p): p for p in paths}
        for fut in concurrent.futures.as_completed(futs):
            p = futs[fut]
            try:
                results[p] = fut.result()
            except Exception as e:  # noqa: BLE001
                print("ERR", p, e, file=sys.stderr)
    with OUT.open("w") as fh:
        for p in paths:
            if p in results:
                for line in results[p].splitlines():
                    json.loads(line)  # validate
                    fh.write(line + "\n")
    print(f"wrote {len(results)}/{len(paths)} -> {OUT}")
    return 0 if len(results) == len(paths) else 1


if __name__ == "__main__":
    raise SystemExit(main())
