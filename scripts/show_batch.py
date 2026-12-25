#!/usr/bin/env python3
"""Print OCR digest sections for the threads listed in a batch file."""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
DIGEST = (ROOT / "data" / "ocr" / "digest.md").read_text()

blocks = re.split(r"(?m)^(?=## t\d{3} )", DIGEST)
by_idx = {}
for b in blocks:
    m = re.match(r"## t(\d{3})", b)
    if m:
        by_idx[int(m.group(1))] = b


def main() -> None:
    if len(sys.argv) < 2:
        print("usage: show_batch.py <batch_file> [batch_file...]")
        return
    for arg in sys.argv[1:]:
        text = pathlib.Path(arg).read_text()
        idxs = [int(x) for x in re.findall(r"t(\d{3})", text)]
        seen = []
        for i in idxs:
            if i not in seen:
                seen.append(i)
        print(f"# ==== {pathlib.Path(arg).name}: {seen} ====")
        for i in seen:
            if i in by_idx:
                print(by_idx[i].rstrip())
            else:
                print(f"## t{i:03d} (missing)")


if __name__ == "__main__":
    main()
