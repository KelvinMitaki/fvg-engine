#!/usr/bin/env python3
"""Export a Discord channel's threads (week markers onward) with images.

Reads the bot token from ~/.config/fvg-engine/discord_bot_token.
Uses the Discord REST API directly (no third-party exporter needed).

What it does:
  * reads parent-channel messages to find "week N" markers
  * lists archived + active threads in the channel
  * keeps threads created on/after the start marker (e.g. week 6)
  * fetches every message in each kept thread
  * downloads image attachments into screenshots/discord/weekNN/
  * writes per-thread thread.json and a global manifest.tsv

Usage:
  python3 scripts/discord_export.py --dry-run
  python3 scripts/discord_export.py
  python3 scripts/discord_export.py --from-week 6 --only-threads 1,2,3
"""
from __future__ import annotations

import argparse
import concurrent.futures
import csv
import datetime as dt
import json
import os
import pathlib
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://discord.com/api/v10"
UA = "DiscordBot (fvg-engine, 0.1)"
ROOT = pathlib.Path(__file__).resolve().parent.parent
DEFAULT_OUT = ROOT / "screenshots" / "discord"
TOKEN_PATH = pathlib.Path.home() / ".config" / "fvg-engine" / "discord_bot_token"
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")


def token() -> str:
    tok = TOKEN_PATH.read_text().strip()
    if not tok:
        raise SystemExit(f"empty token file: {TOKEN_PATH}")
    return tok


def api_get(path: str, tok: str, attempts: int = 6):
    for k in range(attempts):
        req = urllib.request.Request(
            API + path,
            headers={"Authorization": "Bot " + tok, "User-Agent": UA},
        )
        try:
            with urllib.request.urlopen(req, timeout=45) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            if e.code == 429:
                try:
                    ra = float(e.headers.get("Retry-After") or 1)
                except ValueError:
                    ra = 1.0
                time.sleep(min(ra + 0.1, 30))
                continue
            if e.code in (500, 502, 503, 504) and k < attempts - 1:
                time.sleep(1.5 * (2**k))
                continue
            body = e.read().decode(errors="replace")[:300]
            raise SystemExit(f"GET {path} -> HTTP {e.code}: {body}")
        except Exception as e:  # network error
            if k < attempts - 1:
                time.sleep(1.5 * (2**k))
                continue
            raise SystemExit(f"GET {path} -> {e!r}")
    raise SystemExit(f"GET {path} -> exhausted retries")


def parse_ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def fetch_channel_messages(channel_id: str, tok: str) -> list[dict]:
    out: list[dict] = []
    before = None
    while True:
        path = f"/channels/{channel_id}/messages?limit=100"
        if before:
            path += f"&before={before}"
        page = api_get(path, tok)
        if not page:
            break
        out.extend(page)
        if len(page) < 100:
            break
        before = page[-1]["id"]
        time.sleep(0.15)
    out.sort(key=lambda m: int(m["id"]))
    return out


def week_markers(parent_msgs: list[dict]) -> list[tuple[int, dt.datetime, str]]:
    markers: list[tuple[int, dt.datetime, str]] = []
    for m in parent_msgs:
        content = (m.get("content") or "").strip()
        mm = re.match(r"^week\s+(\d+)\b", content, re.IGNORECASE)
        if mm:
            markers.append((int(mm.group(1)), parse_ts(m["timestamp"]), m["id"]))
    markers.sort(key=lambda x: x[1])
    return markers


def list_threads(channel_id: str, tok: str) -> list[dict]:
    threads: dict[str, dict] = {}
    # active threads in guild are fetched per-guild; the channel endpoint below covers archived
    # plus we can fetch active via guild id from the channel object
    ch = api_get(f"/channels/{channel_id}", tok)
    guild_id = ch.get("guild_id")
    if guild_id:
        act = api_get(f"/guilds/{guild_id}/threads/active", tok)
        for t in act.get("threads", []):
            if t.get("parent_id") == channel_id:
                threads[t["id"]] = t
    before = None
    while True:
        path = f"/channels/{channel_id}/threads/archived/public?limit=100"
        if before:
            path += f"&before={before}"
        page = api_get(path, tok)
        for t in page.get("threads", []):
            threads[t["id"]] = t
        if not page.get("has_more"):
            break
        before = page.get("threads", [{}])[-1].get("thread_metadata", {}).get("archive_timestamp")
        if not before:
            break
        time.sleep(0.15)
    return sorted(
        threads.values(),
        key=lambda t: (t.get("thread_metadata", {}).get("create_timestamp", ""), t["id"]),
    )


def fetch_thread_messages(thread_id: str, tok: str) -> list[dict]:
    msgs: list[dict] = []
    before = None
    while True:
        path = f"/channels/{thread_id}/messages?limit=100"
        if before:
            path += f"&before={before}"
        page = api_get(path, tok)
        if not page:
            break
        msgs.extend(page)
        if len(page) < 100:
            break
        before = page[-1]["id"]
        time.sleep(0.1)
    msgs.sort(key=lambda m: int(m["id"]))
    return msgs


def slugify(name: str, limit: int = 48) -> str:
    s = re.sub(r"[^\w.\-+ ]+", "_", name, flags=re.UNICODE).strip(" ._")
    s = re.sub(r"\s+", "_", s)
    return (s[:limit] or "thread").strip("._")


def looks_like_image(data: bytes) -> bool:
    return (
        data.startswith(b"\x89PNG\r\n\x1a\n")
        or data.startswith(b"\xff\xd8\xff")
        or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")
        or data.startswith((b"GIF87a", b"GIF89a"))
    )


def download(url: str, dest: pathlib.Path, attempts: int = 5) -> tuple[bool, str, int]:
    last = ""
    for k in range(attempts):
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
                    "Accept": "image/*,*/*;q=0.8",
                },
            )
            with urllib.request.urlopen(req, timeout=60) as r:
                data = r.read()
                ctype = r.headers.get("Content-Type", "")
            if not looks_like_image(data):
                last = f"not an image (type={ctype!r}, bytes={len(data)})"
                if k < attempts - 1:
                    time.sleep(1.5 * (2**k))
                    continue
                return False, last, 0
            tmp = dest.with_suffix(dest.suffix + ".part")
            tmp.write_bytes(data)
            tmp.replace(dest)
            return True, ctype, len(data)
        except urllib.error.HTTPError as e:
            last = f"HTTP {e.code} {e.reason}"
            if e.code in (429, 500, 502, 503, 504) and k < attempts - 1:
                try:
                    wait = float(e.headers.get("Retry-After") or 0)
                except ValueError:
                    wait = 0
                time.sleep(min(wait or 2.0 * (2**k), 30))
                continue
            return False, last, 0
        except Exception as e:  # noqa: BLE001
            last = str(e)
            if k < attempts - 1:
                time.sleep(2.0 * (2**k))
                continue
            return False, last, 0
    return False, last, 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--channel", default="1522281732231921727")
    ap.add_argument("--from-week", type=int, default=6)
    ap.add_argument("--out", default=str(DEFAULT_OUT))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--only-threads", default="", help="comma separated 1-based indexes within the kept range")
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    tok = token()
    out_dir = pathlib.Path(args.out)
    parent_msgs = fetch_channel_messages(args.channel, tok)
    markers = week_markers(parent_msgs)
    print("week markers:", [(w, ts.strftime("%Y-%m-%d %H:%M UTC"), mid) for w, ts, mid in markers])
    start = next((m for m in markers if m[0] == args.from_week), None)
    if not start:
        raise SystemExit(f"week {args.from_week} marker not found")
    start_ts = start[1]
    print(f"cutoff: week {args.from_week} @ {start_ts.isoformat()}")

    def week_of(ts: dt.datetime) -> int:
        cur = markers[0][0]
        for w, mts, _ in markers:
            if mts <= ts:
                cur = w
            else:
                break
        return cur

    threads = list_threads(args.channel, tok)
    kept = []
    for t in threads:
        md = t.get("thread_metadata") or {}
        created = parse_ts(md["create_timestamp"])
        if created >= start_ts:
            kept.append((t, md, created, week_of(created)))
    print(f"threads total={len(threads)} kept(from week {args.from_week})={len(kept)}")

    # metadata pass
    jobs = []
    plan_rows = []
    for i, (t, md, created, week) in enumerate(kept, start=1):
        msgs = fetch_thread_messages(t["id"], tok)
        # reconstruct title from thread name; starter message is type 21
        starter_text = ""
        for m in msgs:
            if m.get("type") == 21 and m.get("referenced_message"):
                starter_text = (m["referenced_message"].get("content") or "").strip()
        # latest message edited in parent may differ from thread name; keep both
        folder_name = f"t{i:03d}_{t['id']}_{slugify(t.get('name') or 'thread')}"
        folder = out_dir / f"week{week:02d}" / folder_name
        att_idx = 0
        msg_records = []
        for m in msgs:
            att_records = []
            for a in m.get("attachments") or []:
                fname = a.get("filename") or "file"
                is_img = (a.get("content_type") or "").startswith("image/") or fname.lower().endswith(IMAGE_EXT)
                local = None
                if is_img:
                    att_idx += 1
                    safe = re.sub(r"[^\w.\-()+ ]+", "_", fname).strip(" .") or "image.png"
                    local = f"{att_idx:02d}_{a['id']}_{safe}"
                    jobs.append((folder / local, a["url"], folder, local))
                att_records.append(
                    {
                        "id": a["id"],
                        "filename": a.get("filename"),
                        "content_type": a.get("content_type"),
                        "width": a.get("width"),
                        "height": a.get("height"),
                        "size": a.get("size"),
                        "local": local,
                    }
                )
            msg_records.append(
                {
                    "id": m["id"],
                    "author": (m.get("author") or {}).get("username"),
                    "timestamp": m["timestamp"],
                    "type": m.get("type"),
                    "content": m.get("content") or "",
                    "edited": m.get("edited_timestamp"),
                    "attachments": att_records,
                    "embeds": [
                        {"url": e.get("url"), "title": e.get("title"), "type": e.get("type")}
                        for e in (m.get("embeds") or [])
                    ],
                    "referenced_message": (
                        {"content": (m.get("referenced_message") or {}).get("content")}
                        if m.get("referenced_message")
                        else None
                    ),
                }
            )
        img_count = att_idx
        rec = {
            "index": i,
            "week": week,
            "thread_id": t["id"],
            "thread_name": t.get("name"),
            "starter_text": starter_text,
            "created": created.isoformat(),
            "archived": md.get("archive_timestamp"),
            "message_count": len(msgs),
            "image_count": img_count,
            "folder": str(folder.relative_to(ROOT)) if folder.is_relative_to(ROOT) else str(folder),
            "messages": msg_records,
        }
        plan_rows.append(rec)
        if not args.dry_run:
            folder.mkdir(parents=True, exist_ok=True)
            (folder / "thread.json").write_text(json.dumps(rec, indent=2, ensure_ascii=False))
        time.sleep(0.1)

    print(f"images to download: {len(jobs)}")
    if args.dry_run:
        for r in plan_rows:
            print(
                f"  t{r['index']:03d} w{r['week']:02d} {r['created'][:16]} imgs={r['image_count']:2d} "
                f"msgs={r['message_count']:2d} | {r['thread_name']}"
            )
        return 0

    only = set()
    if args.only_threads:
        only = {int(x) for x in args.only_threads.split(",") if x.strip()}
    if only:
        allowed_folders = {
            out_dir / f"week{r['week']:02d}" / pathlib.Path(r["folder"]).name
            for r in plan_rows
            if r["index"] in only
        }
        jobs = [j for j in jobs if j[2] in allowed_folders]

    out_dir.mkdir(parents=True, exist_ok=True)
    results = []

    def work(job):
        dest, url, folder, local = job
        if dest.exists() and dest.stat().st_size > 0:
            return dest, True, "cached", dest.stat().st_size
        ok, detail, size = download(url, dest)
        return dest, ok, detail, size

    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        for dest, ok, detail, size in ex.map(work, jobs):
            results.append((dest, ok, detail, size))
            if not ok:
                print("  FAIL", dest.name, detail)

    ok_count = sum(1 for r in results if r[1])
    total_bytes = sum(r[3] for r in results if r[1])
    print(f"downloaded ok={ok_count}/{len(results)} bytes={total_bytes}")

    # write manifest + threads.json (local metadata, under data/ to keep out of git)
    meta_dir = ROOT / "data" / "discord"
    meta_dir.mkdir(parents=True, exist_ok=True)
    (meta_dir / "threads.json").write_text(json.dumps(plan_rows, indent=2, ensure_ascii=False))
    with (meta_dir / "manifest.tsv").open("w", newline="", encoding="utf-8") as fh:
        cols = ["index", "week", "thread_id", "created", "message_count", "image_count", "thread_name", "folder"]
        w = csv.DictWriter(fh, fieldnames=cols, delimiter="\t", extrasaction="ignore")
        w.writeheader()
        w.writerows(plan_rows)
    print("metadata:", meta_dir / "threads.json", "|", meta_dir / "manifest.tsv")
    return 0 if ok_count == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
