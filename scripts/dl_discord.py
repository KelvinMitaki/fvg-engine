#!/usr/bin/env python3
"""Bulk-download Discord CDN screenshots for the FVG Engine project.

Accepts pasted message text (or a file) containing Discord attachment links,
one per line or several per line. Optional free text on a line becomes the
label in the manifest. media.discordapp.net proxy links are rewritten to the
original cdn.discordapp.com file without the webp transform.

Signed links expire (~24 h); the manifest never stores the signature.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import hashlib
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

URL_RE = re.compile(
    r"https?://(?:cdn\.discordapp\.com|media\.discordapp\.net)/attachments/[^\s<>\"'`]+",
    re.IGNORECASE,
)
UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


def parse_entries(text: str) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for raw in text.splitlines():
        urls = URL_RE.findall(raw)
        if not urls:
            continue
        label = URL_RE.sub("", raw).strip(" \t-–—:|")
        label = re.sub(r"\s+", " ", label)
        for url in urls:
            entries.append((label, url.rstrip(".,;)]}")))
    return entries


def normalize_url(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    q = urllib.parse.parse_qsl(p.query, keep_blank_values=True)
    q = [(k, v) for k, v in q if k not in ("format", "quality")]
    qs = urllib.parse.urlencode(q)
    return urllib.parse.urlunsplit(("https", "cdn.discordapp.com", p.path, qs, ""))


def attachment_id(url: str) -> str:
    parts = [x for x in urllib.parse.urlsplit(url).path.split("/") if x]
    # /attachments/<channel_id>/<attachment_id>/<filename>
    return parts[-2] if len(parts) >= 3 else hashlib.sha1(url.encode()).hexdigest()[:12]


def filename_for(url: str) -> str:
    name = urllib.parse.unquote(Path(urllib.parse.urlsplit(url).path).name)
    name = re.sub(r"[^\w.\-()+ ]+", "_", name).strip(" .")
    return name or "image.png"


def expiry_of(url: str) -> dt.datetime | None:
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    ex = q.get("ex")
    if not ex:
        return None
    try:
        return dt.datetime.fromtimestamp(int(ex, 16), dt.timezone.utc)
    except ValueError:
        return None


def looks_like_image(data: bytes) -> bool:
    return (
        data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith(b"\xff\xd8\xff")
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
        or data.startswith((b"GIF87a", b"GIF89a"))
    )


def fetch(url: str, attempts: int = 4) -> tuple[bytes, str]:
    last: Exception | None = None
    for k in range(attempts):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": UA,
                    "Accept": "image/*,*/*;q=0.8",
                    "Referer": "https://discord.com/",
                },
            )
            with urllib.request.urlopen(req, timeout=45) as resp:
                ctype = resp.headers.get("Content-Type", "")
                data = resp.read()
            if not looks_like_image(data):
                raise ValueError(
                    f"not an image (type={ctype!r}, bytes={len(data)})"
                )
            return data, ctype
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (429, 500, 502, 503, 504) and k < attempts - 1:
                ra = (e.headers or {}).get("Retry-After") if e.headers else None
                wait = float(ra) if ra and ra.replace(".", "", 1).isdigit() else 2.0 * (2**k)
                time.sleep(min(wait, 30))
                continue
            break
        except Exception as e:  # noqa: BLE001 - network errors
            last = e
            if k < attempts - 1:
                time.sleep(2.0 * (2**k))
                continue
            break
    assert last is not None
    raise last


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", nargs="?", help="text file with links; default stdin")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parent.parent / "screenshots" / "inbox"))
    ap.add_argument("--workers", type=int, default=5)
    args = ap.parse_args()

    text = Path(args.input).read_text(encoding="utf-8") if args.input else sys.stdin.read()
    entries = parse_entries(text)
    if not entries:
        print("no Discord attachment links found", file=sys.stderr)
        return 2

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    manifest = out_dir / f"manifest_{stamp}.tsv"

    seen: dict[str, int] = {}
    jobs = []
    records = []
    for idx, (label, url) in enumerate(entries, start=1):
        att = attachment_id(url)
        exp = expiry_of(url)
        if att in seen:
            records.append(dict(index=idx, label=label, attachment_id=att,
                                file="", local="", expiry="", status="duplicate",
                                detail=f"same attachment as #{seen[att]}", bytes=0))
            continue
        seen[att] = idx
        local = f"{idx:04d}_{att}_{filename_for(url)}"
        jobs.append((idx, label, att, normalize_url(url), local, exp))

    results: dict[int, dict] = {}
    pending_expiry = [
        (idx, label, att, url, exp)
        for idx, label, att, url, local, exp in jobs
        if exp and exp <= now
    ]
    for idx, label, att, url, exp in pending_expiry:
        results[idx] = dict(index=idx, label=label, attachment_id=att, file="", local="",
                            expiry=exp.isoformat(), status="expired",
                            detail="link expired before download; re-copy from Discord", bytes=0)
    to_fetch = [(idx, label, att, url, local, exp) for idx, label, att, url, local, exp in jobs
                if idx not in results]

    def worker(job):
        idx, label, att, url, local, exp = job
        rec = dict(index=idx, label=label, attachment_id=att, file=local, local="",
                   expiry=exp.isoformat() if exp else "", status="failed", detail="", bytes=0)
        try:
            data, ctype = fetch(url)
            dest = out_dir / local
            part = dest.with_suffix(dest.suffix + ".part")
            part.write_bytes(data)
            part.replace(dest)
            rec.update(local=str(dest.relative_to(Path(__file__).resolve().parent.parent))
                       if dest.is_relative_to(Path(__file__).resolve().parent.parent) else str(dest),
                       status="ok", detail=ctype, bytes=len(data))
        except urllib.error.HTTPError as e:
            rec["detail"] = f"HTTP {e.code} {e.reason}"
        except Exception as e:  # noqa: BLE001
            rec["detail"] = str(e)
        return idx, rec

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for idx, rec in ex.map(worker, to_fetch, chunksize=1):
            results[idx] = rec

    records.extend(results.values())
    records.sort(key=lambda r: r["index"])

    cols = ["index", "label", "attachment_id", "file", "local", "expiry", "status", "detail", "bytes"]
    with manifest.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t")
        w.writeheader()
        w.writerows(records)

    ok = sum(1 for r in records if r["status"] == "ok")
    failed = [r for r in records if r["status"] not in ("ok", "duplicate")]
    total = sum(r["bytes"] for r in records if r["status"] == "ok")
    print(f"downloaded={ok} failed/skipped={len(failed)} total_bytes={total}")
    print(f"manifest={manifest}")
    if failed:
        for r in failed:
            print(f"  FAIL #{r['index']} {r['attachment_id']}: {r['status']} {r['detail']}")
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
