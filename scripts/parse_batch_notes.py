#!/usr/bin/env python3
"""Parse data/analysis/batch_*_notes.md into structured per-thread records.

Outputs data/analysis/threads_parsed.json and a compact TSV for quick scanning.
Not a substitute for reading the notes, just an index.
"""
from __future__ import annotations

import glob
import json
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parent.parent
ANALYSIS = ROOT / "data" / "analysis"


def parse_file(path: pathlib.Path) -> list[dict]:
    text = path.read_text()
    # split on thread headings
    parts = re.split(r"(?m)^## (t\d{3}) \| week (\d+) \| (.*)$", text)
    out = []
    for i in range(1, len(parts), 4):
        idx, week, title, body = parts[i], parts[i + 1], parts[i + 2], parts[i + 3]
        body = re.split(r"(?m)^## Batch summary", body)[0]
        rec: dict = {
            "index": int(idx[1:]),
            "week": int(week),
            "title": title.strip(),
            "batch": path.name,
            "raw": body.strip(),
        }

        def field(name: str):
            m = re.search(rf"(?m)^- {re.escape(name)}: (.*)$", body)
            return m.group(1).strip() if m else ""

        rec["folder"] = field("folder")
        rec["instrument_raw"] = field("instrument_raw")
        rec["instrument"] = field("instrument_resolved")
        rec["asset_class"] = field("asset_class")
        rec["direction"] = field("direction")
        rec["grade"] = field("grade_in_title")
        rec["image_count"] = field("image_count")
        rec["timeframes"] = field("timeframes_in_order")
        rec["trade_levels"] = field("trade_levels")
        # collect screenshot callout lines verbatim
        callouts = []
        in_ss = False
        for line in body.splitlines():
            if line.startswith("- screenshots:"):
                in_ss = True
                continue
            if in_ss:
                if line.startswith("  - img "):
                    callouts.append(line.strip())
                elif line.startswith("- ") and not line.startswith("  - "):
                    in_ss = False
        rec["screenshot_lines"] = callouts
        rec["all_callouts"] = " || ".join(
            re.findall(r'teal callout\(s\): (.*?)(?= \| annotations|$)', "\n".join(callouts))
        )
        # grade notes / contradictions blocks
        for key, pat in (
            ("rule_facts", r"(?ms)^- rule_facts:\n(.*?)(?=^- grade_notes:)"),
            ("grade_notes", r"(?ms)^- grade_notes: (.*?)(?=^- contradictions_or_unclear:)"),
            ("contradictions", r"(?ms)^- contradictions_or_unclear: (.*?)(?=^- confidence:)"),
            ("confidence", r"(?m)^- confidence: (.*)$"),
        ):
            m = re.search(pat, body)
            rec[key] = m.group(1).strip() if m else ""
        out.append(rec)
    return out


def main():
    recs: list[dict] = []
    for p in sorted(ANALYSIS.glob("batch_*_notes.md")):
        recs.extend(parse_file(p))
    recs.sort(key=lambda r: r["index"])
    (ANALYSIS / "threads_parsed.json").write_text(json.dumps(recs, indent=2, ensure_ascii=False))
    with (ANALYSIS / "threads_parsed.tsv").open("w") as fh:
        fh.write("idx\tweek\tinst\tclass\tgrade\tdir\ttfs\timgs\tconf\n")
        for r in recs:
            fh.write(
                f"t{r['index']:03d}\tw{r['week']:02d}\t{r['instrument']}\t{r['asset_class']}\t"
                f"{r['grade']}\t{r['direction']}\t{r['timeframes']}\t{r['image_count']}\t{r['confidence']}\n"
            )
    print(f"parsed {len(recs)} threads from {len(set(r['batch'] for r in recs))} files")
    missing = [r["index"] for r in recs if not r["instrument"] or r["confidence"] == ""]
    if missing:
        print("incomplete:", missing)


if __name__ == "__main__":
    main()
