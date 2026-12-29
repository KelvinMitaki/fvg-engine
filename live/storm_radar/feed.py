"""Read the MQL5 StormRadar feed directory (read-only)."""
from __future__ import annotations

import csv
import json
import time
from pathlib import Path
from typing import Any

from .timeutil import parse_ny_key, parse_utc_dt


def read_json_retry(path: Path, retries: int = 4, delay: float = 0.04) -> Any:
    if not path.exists():
        return None
    last_err = None
    for _ in range(retries):
        try:
            txt = path.read_text(encoding="utf-8")
            if not txt.strip():
                raise ValueError("empty json")
            return json.loads(txt)
        except Exception as e:  # noqa: BLE001
            last_err = e
            time.sleep(delay)
    return None


def file_meta(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {"exists": False, "size": 0, "mtime": 0}
    st = path.stat()
    return {"exists": True, "size": st.st_size, "mtime": st.st_mtime,
            "mtime_ns": st.st_mtime_ns, "ino": st.st_ino}


class FeedReader:
    def __init__(self, feed_dir: Path):
        self.feed_dir = Path(feed_dir)
        self.status_path = self.feed_dir / "status.json"
        self.symbols_path = self.feed_dir / "symbols.json"
        self.quotes_path = self.feed_dir / "quotes.json"
        self.news_path = self.feed_dir / "news.csv"
        self.bars_dir = self.feed_dir / "bars"

    def exists(self) -> bool:
        return self.feed_dir.exists()

    def m1_path(self, logical: str) -> Path:
        binp = self.bars_dir / f"M1_{logical}.bin"
        csvp = self.bars_dir / f"M1_{logical}.csv"
        if binp.exists():
            return binp
        if csvp.exists():
            return csvp
        return binp

    def read_status(self) -> dict[str, Any] | None:
        d = read_json_retry(self.status_path)
        if not isinstance(d, dict):
            return None
        meta = file_meta(self.status_path)
        d["_file"] = meta
        return d

    def read_symbols(self) -> dict[str, Any] | None:
        d = read_json_retry(self.symbols_path)
        if isinstance(d, dict):
            return d
        return None

    def read_quotes(self) -> dict[str, Any] | None:
        d = read_json_retry(self.quotes_path)
        if isinstance(d, dict):
            d["_file"] = file_meta(self.quotes_path)
            return d
        return None

    def read_news(self) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        path = self.news_path
        meta = file_meta(path)
        rows: list[dict[str, Any]] = []
        if not path.exists():
            return rows, meta
        try:
            with path.open(newline="", encoding="utf-8", errors="replace") as f:
                r = csv.DictReader(f)
                for raw in r:
                    utc_s = (raw.get("utc_time") or "").strip()
                    ny_s = (raw.get("ny_time") or "").strip()
                    utc_dt = parse_utc_dt(utc_s)
                    ny_key = parse_ny_key(ny_s) if ny_s else None
                    if utc_dt is None and ny_key is None:
                        continue
                    row = {
                        "utc_time": utc_s,
                        "ny_time": ny_s,
                        "utc_epoch": int(utc_dt.timestamp()) if utc_dt else None,
                        "ny_key": ny_key,
                        "currency": (raw.get("currency") or "").strip().upper(),
                        "country": (raw.get("country") or "").strip().upper(),
                        "importance": _to_int(raw.get("importance"), 0),
                        "kind": (raw.get("kind") or "").strip(),
                        "event_name": (raw.get("event_name") or "").strip(),
                        "event_id": (raw.get("event_id") or "").strip(),
                        "headline": _to_int(raw.get("headline_flag"), 0),
                    }
                    rows.append(row)
        except Exception:
            rows = []
        rows.sort(key=lambda x: (x["utc_epoch"] is None, x["utc_epoch"] or 0,
                                 x["currency"], x["kind"]))
        meta["rows"] = len(rows)
        return rows, meta


def _to_int(v: Any, default: int = 0) -> int:
    try:
        return int(float(str(v).strip()))
    except Exception:
        return default
