"""M1 bar loading, NY 15m trading panel, M15 bars and swing detection."""
from __future__ import annotations

import csv
import math
import os
import struct
from array import array
from bisect import bisect_left
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from .timeutil import WallClockConverter


M1_HEADER = ["time_server", "open", "high", "low", "close",
             "tick_volume", "spread_points"]
# Fixed 56-byte binary record written by StormRadarFeed.mq5 (SrBar):
# <q 4d q i i> = time_server, open, high, low, close, tick_volume, spread, pad
BIN_BAR = struct.Struct("<q4dqii")
BIN_BAR_SIZE = BIN_BAR.size
assert BIN_BAR_SIZE == 56


def _parse_ts(v: str) -> int:
    v = v.strip()
    if not v:
        return 0
    try:
        return int(float(v))
    except ValueError:
        pass
    # fallback 'YYYY.MM.DD HH:MM:SS' interpreted as broker wall clock
    s = v.replace("-", ".")
    try:
        y = int(s[0:4]); mo = int(s[5:7]); da = int(s[8:10])
        hh = int(s[11:13]); mm = int(s[14:16]); ss = int(s[17:19]) if len(s) >= 19 else 0
        from datetime import datetime, timezone
        return int(datetime(y, mo, da, hh, mm, ss, tzinfo=timezone.utc).timestamp())
    except Exception:
        return 0


class M1Data:
    __slots__ = ("ts", "o", "h", "l", "c", "vol", "spread", "keys")

    def __init__(self):
        self.ts = array("q")
        self.o = array("d")
        self.h = array("d")
        self.l = array("d")
        self.c = array("d")
        self.vol = array("q")
        self.spread = array("i")
        self.keys = array("q")

    def __len__(self) -> int:
        return len(self.keys)

    def append_row(self, ts: int, o: float, h: float, l: float, c: float,
                   vol: int, spread: int, key: int) -> None:
        self.ts.append(int(ts))
        self.o.append(o); self.h.append(h); self.l.append(l); self.c.append(c)
        self.vol.append(int(vol)); self.spread.append(int(spread))
        self.keys.append(int(key))

    def last_key(self) -> int:
        return int(self.keys[-1]) if self.keys else 0

    def last_server_ts(self) -> int:
        return int(self.ts[-1]) if self.ts else 0

    def trim_before_key(self, cutoff_key: int) -> int:
        """Drop leading rows with key < cutoff_key; returns number dropped."""
        if not self.keys:
            return 0
        idx = bisect_left(self.keys, cutoff_key)
        if idx <= 0:
            return 0
        for name in ("ts", "o", "h", "l", "c", "vol", "spread", "keys"):
            arr = getattr(self, name)
            setattr(self, name, arr[idx:])
        return idx


def _parse_line(line: str, conv: WallClockConverter):
    parts = line.strip().split(",")
    if len(parts) < 7:
        return None
    ts = _parse_ts(parts[0])
    if ts <= 0:
        return None
    try:
        o = float(parts[1]); h = float(parts[2]); l = float(parts[3]); c = float(parts[4])
        vol = int(float(parts[5] or 0)); spread = int(float(parts[6] or 0))
    except ValueError:
        return None
    if not (o > 0 and h > 0 and l > 0 and c > 0):
        return None
    key = conv.server_to_ny_key(ts)
    return ts, o, h, l, c, vol, spread, key


def _parse_bin_buffer(buf: bytes, conv: WallClockConverter, data: M1Data,
                      last_key: int, cutoff_ts: int | None = None):
    n = len(buf) // BIN_BAR_SIZE
    out = []
    unpack = BIN_BAR.unpack_from
    for i in range(n):
        ts, o, h, l, c, vol, spread, _pad = unpack(buf, i * BIN_BAR_SIZE)
        if cutoff_ts is not None and ts < cutoff_ts:
            continue
        if ts <= 0 or not (o > 0 and h > 0 and l > 0 and c > 0):
            continue
        key = conv.server_to_ny_key(ts)
        if key <= last_key:
            continue
        last_key = key
        data.append_row(ts, o, h, l, c, vol, spread, key)
        out.append((ts, o, h, l, c, vol, spread, key))
    return last_key, out


def load_m1_full_bin(path: Path, conv: WallClockConverter) -> M1Data:
    data = M1Data()
    if not path.exists():
        return data
    size = path.stat().st_size
    nrec = size // BIN_BAR_SIZE
    if nrec <= 0:
        return data
    last_key = -1
    block_records = 50000
    with path.open("rb") as f:
        done = 0
        while done < nrec:
            cnt = min(block_records, nrec - done)
            buf = f.read(cnt * BIN_BAR_SIZE)
            if len(buf) < cnt * BIN_BAR_SIZE:
                break
            last_key, _ = _parse_bin_buffer(buf, conv, data, last_key)
            done += cnt
    return data


def load_m1_tail_bin(path: Path, conv: WallClockConverter, recent_days: int) -> M1Data:
    data = M1Data()
    if not path.exists():
        return data
    size = path.stat().st_size
    nrec = size // BIN_BAR_SIZE
    if nrec <= 0:
        return data
    with path.open("rb") as f:
        # last record timestamp
        f.seek((nrec - 1) * BIN_BAR_SIZE)
        last_rec = BIN_BAR.unpack(f.read(BIN_BAR_SIZE))
        last_ts = int(last_rec[0])
        if last_ts <= 0:
            return data
        cutoff_ts = last_ts - recent_days * 86400
        # estimate record count from max bars/min; grow backwards until cutoff reached
        approx = recent_days * 1440 + 2000
        start_rec = max(0, nrec - approx)
        while True:
            f.seek(start_rec * BIN_BAR_SIZE)
            buf = f.read((nrec - start_rec) * BIN_BAR_SIZE)
            first_ts = 0
            if len(buf) >= BIN_BAR_SIZE:
                first_ts = int(BIN_BAR.unpack_from(buf, 0)[0])
            if start_rec == 0 or (first_ts and first_ts <= cutoff_ts):
                break
            start_rec = max(0, start_rec - approx)
        # parse only records with ts >= cutoff
        # find first index via quick scan? parse in chunks filtering
        last_key = -1
        total = len(buf) // BIN_BAR_SIZE
        for off in range(0, total, 20000):
            m = min(total, off + 20000)
            chunk = buf[off * BIN_BAR_SIZE:m * BIN_BAR_SIZE]
            last_key, _ = _parse_bin_buffer(chunk, conv, data, last_key, cutoff_ts)
    return data


def load_m1_research_csv(path: Path, conv: WallClockConverter,
                         max_key: int | None = None) -> M1Data:
    """Load research M1 CSV (time_server,time_ny,open,high,low,close,...).

    Keeps rows with NY key < max_key when provided (used to merge 2020-2026
    research history with the newer live MT5 binary without duplicates).
    """
    data = M1Data()
    if not path.exists():
        return data
    last_key = -1
    with path.open("r", newline="", encoding="utf-8", errors="replace") as f:
        header = f.readline()
        if not header:
            return data
        for line in f:
            if not line or line[0] == "#":
                continue
            parts = line.rstrip("\r\n").split(",")
            if len(parts) < 8:
                continue
            ts = _parse_ts(parts[0])
            if ts <= 0:
                continue
            key = conv.server_to_ny_key(ts)
            if max_key is not None and key >= max_key:
                break
            if key <= last_key:
                continue
            try:
                o = float(parts[2]); h = float(parts[3])
                l = float(parts[4]); c = float(parts[5])
                vol = int(float(parts[6] or 0))
                spread = int(float(parts[7] or 0))
            except ValueError:
                continue
            if not (o > 0 and h > 0 and l > 0 and c > 0):
                continue
            last_key = key
            data.append_row(ts, o, h, l, c, vol, spread, key)
    return data


def load_m1_full(path: Path, conv: WallClockConverter) -> M1Data:
    if path.suffix.lower() == ".bin":
        return load_m1_full_bin(path, conv)
    if path.suffix.lower() == ".csv" and path.name.startswith("m1_bars_"):
        return load_m1_research_csv(path, conv)
    data = M1Data()
    if not path.exists():
        return data
    last_key = -1
    with path.open("r", newline="", encoding="utf-8", errors="replace") as f:
        # detect header
        first = f.readline()
        if not first:
            return data
        if not first[0].isdigit():
            pass  # header consumed
        else:
            f.seek(0)
        for line in f:
            if not line or line[0] == "#":
                continue
            rec = _parse_line(line, conv)
            if rec is None:
                continue
            ts, o, h, l, c, vol, spread, key = rec
            if key <= last_key:
                continue
            last_key = key
            data.append_row(ts, o, h, l, c, vol, spread, key)
    return data


def load_m1_tail(path: Path, conv: WallClockConverter, recent_days: int) -> M1Data:
    """Load the most recent `recent_days` of M1 bars efficiently."""
    if path.suffix.lower() == ".bin":
        return load_m1_tail_bin(path, conv, recent_days)
    data = M1Data()
    if not path.exists():
        return data
    size = path.stat().st_size
    if size <= 0:
        return data
    with path.open("rb") as f:
        # last line timestamp
        tail_len = min(size, 65536)
        f.seek(size - tail_len)
        tail = f.read(tail_len).decode("utf-8", errors="replace")
        lines = [ln for ln in tail.splitlines() if ln.strip()]
        last_ts = 0
        for ln in reversed(lines):
            parts = ln.split(",")
            if parts and parts[0].replace(".", "").replace("-", "").isdigit():
                last_ts = _parse_ts(parts[0])
                if last_ts > 0:
                    break
        if last_ts <= 0:
            return data
        cutoff_ts = last_ts - recent_days * 86400
        # estimate byte offset; line length ~ 55-75 bytes
        est = max(0, size - int(recent_days * 1440 * 75 * 1.3))
        start = est
        while True:
            f.seek(start)
            chunk = f.read()
            text = chunk.decode("utf-8", errors="replace")
            if start > 0:
                # drop partial first line
                nl = text.find("\n")
                text = text[nl + 1:] if nl >= 0 else ""
            parsed = text.splitlines()
            first_ts = 0
            for ln in parsed:
                if not ln or ln[0] == "t":
                    continue
                first_ts = _parse_ts(ln.split(",")[0])
                break
            if start == 0 or (first_ts and first_ts <= cutoff_ts):
                break
            start = max(0, start - max(1 << 20, (size - start)))
        last_key = -1
        for ln in parsed:
            if not ln or ln[0] == "#" or not ln[0].isdigit():
                continue
            rec = _parse_line(ln, conv)
            if rec is None:
                continue
            ts, o, h, l, c, vol, spread, key = rec
            if ts < cutoff_ts:
                continue
            if key <= last_key:
                continue
            last_key = key
            data.append_row(ts, o, h, l, c, vol, spread, key)
    return data


class M1IncrementalReader:
    """Maintain recent M1 bars from a growing CSV file written by the EA."""

    def __init__(self, path: Path, conv: WallClockConverter, recent_days: int = 60):
        self.path = path
        self.conv = conv
        self.recent_days = recent_days
        self.data = M1Data()
        self.offset = 0
        self.pending = b""
        self.ident: tuple[int, int] | None = None
        self.initialized = False
        self.last_error = ""

    def initialize(self) -> None:
        self.data = load_m1_tail(self.path, self.conv, self.recent_days)
        try:
            st = self.path.stat()
            if self.path.suffix.lower() == ".bin":
                self.offset = st.st_size - (st.st_size % BIN_BAR_SIZE)
            else:
                self.offset = st.st_size
            self.ident = (st.st_ino, st.st_dev)
        except OSError:
            self.offset = 0
            self.ident = None
        self.pending = b""
        self.initialized = True

    def check_replaced(self) -> bool:
        try:
            st = self.path.stat()
        except OSError:
            return False
        if self.ident is None:
            # file appeared after an empty initialization -> reload tail
            return True
        if (st.st_ino, st.st_dev) != self.ident:
            return True
        if st.st_size < self.offset:
            return True
        return False

    def poll_new_bars(self) -> tuple[list[tuple[int, int, float, float, float, float, int, int]], bool]:
        """Returns (new_bars, reloaded)."""
        if not self.initialized:
            self.initialize()
            return [], True
        if not self.path.exists():
            return [], False
        if self.check_replaced():
            self.initialize()
            return [], True
        try:
            st = self.path.stat()
            if st.st_size <= self.offset:
                return [], False
            with self.path.open("rb") as f:
                f.seek(self.offset)
                raw = f.read(st.st_size - self.offset)
        except OSError as e:
            self.last_error = str(e)
            return [], False
        if not raw:
            return [], False
        if self.path.suffix.lower() == ".bin":
            nrec = len(raw) // BIN_BAR_SIZE
            if nrec <= 0:
                return [], False
            complete = raw[:nrec * BIN_BAR_SIZE]
            self.offset += len(complete)
            last_key = int(self.data.keys[-1]) if self.data.keys else -1
            last_key, new_bars = _parse_bin_buffer(complete, self.conv,
                                                   self.data, last_key)
            return new_bars, False
        buf = self.pending + raw
        last_nl = buf.rfind(b"\n")
        if last_nl < 0:
            self.pending = buf
            return [], False
        complete = buf[:last_nl + 1]
        self.pending = buf[last_nl + 1:]
        self.offset += len(complete)
        new_bars = []
        last_key = self.data.keys[-1] if self.data.keys else -1
        for line in complete.decode("utf-8", errors="replace").splitlines():
            if not line or not line[0].isdigit():
                continue
            rec = _parse_line(line, self.conv)
            if rec is None:
                continue
            ts, o, h, l, c, vol, spread, key = rec
            if key <= last_key:
                continue
            last_key = key
            self.data.append_row(ts, o, h, l, c, vol, spread, key)
            new_bars.append(rec)
        return new_bars, False


# ---------------------------------------------------------------------------
# NY-aligned 15m trading-time panel (MR-3 definition)
# ---------------------------------------------------------------------------

class PanelData:
    __slots__ = ("day", "minute", "key", "ret1", "rv1", "ret15", "rv15",
                 "last_close")

    def __init__(self):
        self.day = []
        self.minute = []
        self.key = []
        self.ret1 = []
        self.rv1 = []
        self.ret15 = []
        self.rv15 = []
        self.last_close = None

    def __len__(self):
        return len(self.key)

    def append(self, day_ord: int, minute: int, ret1: float, rv1: float,
               ret15: float, rv15: float, close: float | None = None):
        self.day.append(day_ord)
        self.minute.append(minute)
        self.key.append(day_ord * 1440 + minute)
        self.ret1.append(ret1); self.rv1.append(rv1)
        self.ret15.append(ret15); self.rv15.append(rv15)
        if close is not None:
            self.last_close = close

    def to_recent_rows(self, start: int) -> list[list[float]]:
        rows = []
        for i in range(max(0, start), len(self.key)):
            d = date.fromordinal(self.day[i])
            rows.append([
                int(d.strftime("%Y%m%d")), int(self.minute[i]),
                round(self.ret1[i], 6), round(self.rv1[i], 6),
                round(self.ret15[i], 6), round(self.rv15[i], 6),
            ])
        return rows


def build_panel_from_arrays(keys, o, h, l, c) -> PanelData:
    """Build MR-3 complete-15m trading-time panel from M1 arrays."""
    panel = PanelData()
    n = len(keys)
    i = 0
    prev_close = None
    while i < n:
        b = int(keys[i]) // 15
        j = i + 1
        while j < n and int(keys[j]) // 15 == b:
            j += 1
        cnt = j - i
        if cnt == 15:
            k0 = int(keys[i])
            if k0 == b * 15 and int(keys[j - 1]) - k0 == 14:
                closes = [float(c[t]) for t in range(i, j)]
                if prev_close is None:
                    prev_close = closes[-1]
                else:
                    prev = prev_close
                    r1 = []
                    for cl in closes:
                        if prev > 0 and cl > 0:
                            r1.append(math.log(cl / prev))
                        else:
                            r1.append(0.0)
                        prev = cl
                    rv15 = math.sqrt(sum(x * x for x in r1)) * 1e4
                    ret15 = sum(r1) * 1e4
                    rv1 = sum(abs(x) for x in r1) / 15.0 * 1e4
                    ret1 = r1[-1] * 1e4
                    panel.append(k0 // 1440, k0 % 1440, ret1, rv1, ret15, rv15,
                                 close=closes[-1])
                    prev_close = closes[-1]
        i = j
    return panel


def panel_from_rows(rows: Iterable[list[float]]) -> PanelData:
    p = PanelData()
    for row in rows:
        ds = int(row[0])
        y, mo, da = ds // 10000, (ds // 100) % 100, ds % 100
        day_ord = date(y, mo, da).toordinal()
        p.append(day_ord, int(row[1]), float(row[2]), float(row[3]),
                 float(row[4]), float(row[5]))
    return p


def panel_slice(panel: PanelData, start: int) -> PanelData:
    p = PanelData()
    for i in range(max(0, start), len(panel.key)):
        p.append(panel.day[i], panel.minute[i], panel.ret1[i], panel.rv1[i],
                 panel.ret15[i], panel.rv15[i])
    p.last_close = panel.last_close
    return p


def build_m15_from_arrays(keys, o, h, l, c, vol=None):
    """Aggregate M1 bars into completed NY 15m bars (including partial-tick buckets)."""
    n = len(keys)
    out = []
    if n == 0:
        return out
    last_bucket = int(keys[-1]) // 15
    i = 0
    while i < n:
        b = int(keys[i]) // 15
        j = i + 1
        while j < n and int(keys[j]) // 15 == b:
            j += 1
        if b < last_bucket:
            hi = max(h[t] for t in range(i, j))
            lo = min(l[t] for t in range(i, j))
            vv = sum(vol[t] for t in range(i, j)) if vol is not None else 0
            out.append({
                "key": b * 15,
                "open": float(o[i]),
                "high": float(hi),
                "low": float(lo),
                "close": float(c[j - 1]),
                "volume": int(vv),
            })
        i = j
    return out


def detect_swings(m15: list[dict], lookback: int = 2) -> list[dict]:
    """Fractal swing highs/lows confirmed `lookback` M15 bars later."""
    out = []
    n = len(m15)
    k = max(1, int(lookback))
    for i in range(k, n - k):
        hi = m15[i]["high"]
        lo = m15[i]["low"]
        is_hi = all(hi > m15[i - d]["high"] for d in range(1, k + 1)) and \
            all(hi > m15[i + d]["high"] for d in range(1, k + 1))
        is_lo = all(lo < m15[i - d]["low"] for d in range(1, k + 1)) and \
            all(lo < m15[i + d]["low"] for d in range(1, k + 1))
        confirm_key = m15[i + k]["key"] + 15
        if is_hi:
            out.append({"kind": "high", "bar_key": m15[i]["key"],
                        "price": float(hi), "avail_key": confirm_key,
                        "bar_index": i})
        if is_lo:
            out.append({"kind": "low", "bar_key": m15[i]["key"],
                        "price": float(lo), "avail_key": confirm_key,
                        "bar_index": i})
    return out
