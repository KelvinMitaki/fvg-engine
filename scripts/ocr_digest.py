#!/usr/bin/env python3
"""Build a compact digest of OCR notes: one block per thread with callouts only.

Used for manual rule extraction / cross-checking against batch_*_notes.md.
"""
from __future__ import annotations

import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
OCR = ROOT / "data" / "ocr"


def instrument_from_header(lines: list[str]) -> str:
    for line in lines:
        if not line.startswith("header:"):
            continue
        text = line[len("header:"):].strip()
        m = re.search(r"([A-Za-z0-9&. ]+?(?:Index|Futures|CFD|Dollar|Gold|Silver|Platinum|Oil|100|225)[A-Za-z0-9&. ()/-]*?)\s*[•.]\s*(?:\d+[A-Za-z]*|1D|1W)", text)
        if m:
            return m.group(1).strip()
        return text[:60]
    return ""


def main() -> None:
    out = []
    for p in sorted(OCR.joinpath("notes").glob("t*.md")):
        text = p.read_text()
        lines = text.splitlines()
        out.append(f"## {lines[0][2:]}")
        # find first header per screenshot and callouts
        current_img = ""
        for line in lines[1:]:
            if line.startswith("## "):
                current_img = line[3:]
            elif line.startswith("header:"):
                inst = instrument_from_header([line])
                if inst:
                    out.append(f"  [{current_img[:2]}] instrument: {inst}")
            elif line.startswith("callouts:"):
                pass
            elif line.startswith('  - "'):
                out.append(f"  [{current_img[:2]}] {line[4:]}")
        out.append("")
    (OCR / "digest.md").write_text("\n".join(out))
    print("wrote", OCR / "digest.md", len("\n".join(out)), "bytes")


if __name__ == "__main__":
    main()
