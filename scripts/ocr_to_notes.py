#!/usr/bin/env python3
"""Turn OCR JSONL (data/ocr/all.jsonl) into per-thread readable notes.

Uses the `teal_boxes` detected by scripts/ocr_vision.swift (cropped re-OCR at
higher resolution) for verbatim callout transcription, plus header/clock and
chart label text. Output: data/ocr/notes/tNNN.md and data/ocr/all_threads_ocr.md.
"""
from __future__ import annotations

import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
OCR = ROOT / "data" / "ocr"
OUT = OCR / "notes"

NOISE_RE = re.compile(
    r"^(?:[0-9.,+\-−%() ]+|[0-9]{1,2}|[A-Z][a-z]{2}|[0-9]{1,2}:[0-9]{2}|"
    r"1D|5D|1M|3M|6M|YTD|1Y|5Y|All|USD|SELL|BUY|0\.0+)$"
)
TOOLBAR_WORDS = {"Select bar", "Replay", "TradingView", "1x", "D", "1D", "5D", "1M", "3M", "6M", "YTD", "1Y", "5Y", "All"}


def is_ui_noise(l: dict) -> bool:
    x, y, w, h = l["x"], l["y"], l["w"], l["h"]
    t = l["text"].strip()
    if y > 0.86 and "UTC" not in t:
        return True
    if x > 0.93 and "UTC" not in t:
        return True
    if t in TOOLBAR_WORDS or NOISE_RE.match(t):
        return True
    if y < 0.085 and x < 0.25:
        return True
    return False


def callout_boxes(data: dict) -> list[dict]:
    boxes = []
    for b in data.get("teal_boxes", []):
        text = b["text"].strip()
        if b["x"] > 0.82:  # price-axis tags
            continue
        if len(text) < 20 and b["w"] < 0.15:
            continue
        if re.fullmatch(r"[A-Z0-9./]+\s+[\d.,]+", text):
            continue
        boxes.append(b)
    boxes.sort(key=lambda b: (b["y"], b["x"]))
    return boxes


def format_thread(thread: dict, images: dict[str, dict]) -> str:
    folder = ROOT / thread["folder"]
    pngs = sorted(p.name for p in folder.glob("*.png"))
    out = [f"# t{thread['index']:03d} | week {thread['week']:02d} | {thread['thread_name']}"]
    out.append(f"created={thread['created']}")
    for name in pngs:
        data = images.get(str(folder / name))
        if data is None:
            for k, v in images.items():
                if k.endswith("/" + name):
                    data = v
                    break
        if data is None:
            out.append(f"\n## {name}\n(missing OCR)")
            continue
        lines = data["lines"]
        out.append(f"\n## {name}")
        header = [l["text"] for l in lines if l["y"] < 0.045 and l["x"] < 0.75]
        clock = [l["text"] for l in lines if "UTC" in l["text"]]
        if header:
            out.append("header: " + " | ".join(header))
        if clock:
            out.append("clock: " + clock[0])
        boxes = callout_boxes(data)
        if boxes:
            out.append("callouts:")
            for b in boxes:
                out.append(f'  - "{b["text"]}"')
        others = []
        for l in lines:
            if l["teal"] >= 0.25 and l["x"] < 0.9 and l["w"] > 0.02:
                continue
            if is_ui_noise(l):
                continue
            if l["y"] < 0.045 and l["x"] < 0.75:
                continue
            if "UTC" in l["text"]:
                continue
            others.append(l["text"].strip())
        if others:
            out.append("other text: " + " | ".join(others))
    return "\n".join(out)


def main():
    images: dict[str, dict] = {}
    for line in (OCR / "all.jsonl").read_text().splitlines():
        if not line.strip():
            continue
        d = json.loads(line)
        images[d["file"]] = d
    threads = json.loads((ROOT / "data" / "discord" / "threads.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    combined = []
    missing = []
    for t in threads:
        folder = ROOT / t["folder"]
        pngs = list(folder.glob("*.png"))
        if not pngs:
            missing.append(t["index"])
            continue
        md = format_thread(t, images)
        (OUT / f"t{t['index']:03d}.md").write_text(md)
        combined.append(md)
    (OCR / "all_threads_ocr.md").write_text("\n\n---\n\n".join(combined))
    print(f"wrote {len(combined)} thread notes; missing images for {missing}")


if __name__ == "__main__":
    main()
