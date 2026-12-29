"""New York / broker-server clock helpers and D1.2 session clock.

Fast server-wall-clock -> NY-clock conversion is needed for million-row M1
files. MQL5 server timestamps are broker wall-clock values encoded as epoch
seconds; we treat them as naive local wall time in the configured server zone.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time as dtime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

EPOCH_ORD = date(1970, 1, 1).toordinal()
SEC_DAY = 86400
SEC_HOUR = 3600


class WallClockConverter:
    def __init__(self, server_tz_name: str = "Europe/Athens",
                 ny_tz_name: str = "America/New_York"):
        self.server_tz_name = server_tz_name
        self.ny_tz_name = ny_tz_name
        self.server_tz = ZoneInfo(server_tz_name)
        self.ny_tz = ZoneInfo(ny_tz_name)
        self._srv_hour_cache: dict[int, int] = {}
        self._ny_hour_cache: dict[int, int] = {}

    def _server_offset(self, ts: int) -> int:
        h = (ts // SEC_HOUR) * SEC_HOUR
        off = self._srv_hour_cache.get(h)
        if off is not None:
            return off
        wall = datetime.fromtimestamp(h, tz=timezone.utc).replace(tzinfo=None)
        off = int(wall.replace(tzinfo=self.server_tz).utcoffset().total_seconds())
        self._srv_hour_cache[h] = off
        return off

    def _ny_offset(self, utc_ts: int) -> int:
        h = (utc_ts // SEC_HOUR) * SEC_HOUR
        off = self._ny_hour_cache.get(h)
        if off is not None:
            return off
        dt = datetime.fromtimestamp(h, tz=timezone.utc).astimezone(self.ny_tz)
        off = int(dt.utcoffset().total_seconds())
        self._ny_hour_cache[h] = off
        return off

    def server_to_utc_epoch(self, srv_ts: int) -> int:
        return int(srv_ts) - self._server_offset(int(srv_ts))

    def server_to_ny_epoch(self, srv_ts: int) -> int:
        u = self.server_to_utc_epoch(srv_ts)
        # NY offset is constant within an hour except at exact DST hour edges
        return u + self._ny_offset(u)

    def server_to_ny_parts(self, srv_ts: int) -> tuple[int, int]:
        """Return (NY day ordinal, NY minute of day)."""
        ny_epoch = self.server_to_ny_epoch(srv_ts)
        day_ord = EPOCH_ORD + ny_epoch // SEC_DAY
        minute = (ny_epoch % SEC_DAY) // 60
        return day_ord, minute

    def server_to_ny_key(self, srv_ts: int) -> int:
        day_ord, minute = self.server_to_ny_parts(srv_ts)
        return day_ord * 1440 + minute

    def utc_dt_to_ny_key(self, dt_utc: datetime) -> int:
        ny = dt_utc.astimezone(self.ny_tz)
        return ny.date().toordinal() * 1440 + ny.hour * 60 + ny.minute

    def ny_key_to_parts(self, key: int) -> tuple[int, int]:
        return key // 1440, key % 1440

    def ny_key_to_dt(self, key: int) -> datetime:
        day_ord, minute = self.ny_key_to_parts(key)
        d = date.fromordinal(day_ord)
        return datetime(d.year, d.month, d.day, minute // 60, minute % 60,
                        tzinfo=self.ny_tz)

    def ny_key_to_utc_epoch(self, key: int) -> int:
        return int(self.ny_key_to_dt(key).astimezone(timezone.utc).timestamp())

    def ny_key_str(self, key: int) -> str:
        day_ord, minute = self.ny_key_to_parts(key)
        d = date.fromordinal(day_ord)
        return f"{d.year:04d}-{d.month:02d}-{d.day:02d} {minute // 60:02d}:{minute % 60:02d}"

    def server_ts_str(self, srv_ts: int) -> str:
        d = datetime.fromtimestamp(int(srv_ts), tz=timezone.utc)
        return d.strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class D12Clock:
    ny_iso: str
    ny_hhmm: str
    weekday: str
    minute_of_day: int
    session: str
    session_date: str
    in_rth: bool
    rth_state: str
    rollover: bool
    rollover_window: str
    in_rollover: bool
    market_open: bool
    market_state: str
    minutes_to_next_session: int
    next_session: str
    next_session_ny: str
    minutes_to_rollover: int
    range_vs_spread_note: str


SESSIONS = [
    # (name, start_min, end_min) — end may exceed 1440 for next day
    ("asia", 1020, 1440 + 60),
    ("london", 60, 480),
    ("ny", 480, 1020),
]


def session_of_minute(minute: int) -> str:
    if minute >= 1020 or minute < 60:
        return "asia"
    if minute < 480:
        return "london"
    return "ny"


def session_date_ord(day_ord: int, minute: int) -> int:
    return day_ord + 1 if minute >= 1020 else day_ord


def _weekday_name(wd: int) -> str:
    return ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"][wd]


def compute_d12_clock(now_utc: datetime, symbol_class: str,
                      cfg_raw: dict, conv: WallClockConverter) -> D12Clock:
    ny = now_utc.astimezone(conv.ny_tz)
    d = ny.date()
    minute = ny.hour * 60 + ny.minute
    wd = d.weekday()
    sess = session_of_minute(minute)
    sdate = session_date_ord(d.toordinal(), minute)
    rth_cfg = cfg_raw.get("rth", {})
    rth_start = int(rth_cfg.get("index_start_min", 570))
    rth_end = int(rth_cfg.get("index_end_min", 960))
    is_index = symbol_class == "index"
    in_rth = bool(is_index and wd < 5 and rth_start <= minute < rth_end)
    prev_minute = minute - 1 if minute > 0 else 1439
    prev_in_rth = bool(is_index and wd < 5 and rth_start <= prev_minute < rth_end)
    if not is_index:
        rth_state = "n/a"
    elif in_rth and not prev_in_rth:
        rth_state = "OPEN (just opened)"
    elif in_rth:
        rth_state = "OPEN"
    elif prev_in_rth:
        rth_state = "CLOSED (just closed)"
    else:
        rth_state = "CLOSED"

    roll_cfg = cfg_raw.get("rollover", {})
    if symbol_class == "fx":
        rs = int(roll_cfg.get("fx_start_min", 1020))
        re_ = int(roll_cfg.get("fx_end_min", 1140))
    else:
        rs = int(roll_cfg.get("default_start_min", 1020))
        re_ = int(roll_cfg.get("default_end_min", 1080))
    in_roll = rs <= minute < re_

    # Weekend / market open approximation using NY clock
    if symbol_class == "fx":
        weekend = (wd == 5) or (wd == 6 and minute < 1020) or (wd == 4 and minute >= 1020)
    else:
        # Broker index/oil/metal CFDs generally reopen Sunday ~18:00 NY
        weekend = (wd == 5) or (wd == 6 and minute < 1080) or (wd == 4 and minute >= 1020)
    market_open = not weekend
    market_state = "OPEN" if market_open else "CLOSED (weekend/maintenance)"

    # Next NY session boundary among 01:00, 08:00, 17:00 (and 00:00 for date change is internal)
    boundaries = [60, 480, 1020]
    next_name = None
    next_dt = None
    for b in boundaries:
        if minute < b:
            nd = d
            nb = b
            break
    else:
        nd = d + timedelta(days=1)
        nb = 60
    if minute < 60:
        next_name = "asia"  # 00:00 is still Asia; next session is london at 01:00
        nd = d
        nb = 60
    elif minute < 480:
        next_name = "london"
        nd = d
        nb = 480
    elif minute < 1020:
        next_name = "ny"
        nd = d
        nb = 1020
    else:
        next_name = "asia"
        nd = d + timedelta(days=1)
        nb = 60
    next_dt = datetime(nd.year, nd.month, nd.day, nb // 60, nb % 60, tzinfo=conv.ny_tz)
    minutes_to_next = max(0, int((next_dt - ny).total_seconds() // 60))
    # Next daily rollover 17:00 NY
    roll_dt = datetime(d.year, d.month, d.day, 17, 0, tzinfo=conv.ny_tz)
    if minute >= 1020:
        roll_dt = roll_dt + timedelta(days=1)
    minutes_to_roll = max(0, int((roll_dt - ny).total_seconds() // 60))

    return D12Clock(
        ny_iso=ny.strftime("%Y-%m-%d %H:%M:%S"),
        ny_hhmm=ny.strftime("%H:%M"),
        weekday=_weekday_name(wd),
        minute_of_day=minute,
        session=sess,
        session_date=date.fromordinal(sdate).isoformat(),
        in_rth=in_rth,
        rth_state=rth_state,
        rollover=in_roll,
        rollover_window=f"{rs // 60:02d}:{rs % 60:02d}-{re_ // 60:02d}:{re_ % 60:02d} NY",
        in_rollover=in_roll,
        market_open=market_open,
        market_state=market_state,
        minutes_to_next_session=minutes_to_next,
        next_session=next_name,
        next_session_ny=next_dt.strftime("%Y-%m-%d %H:%M"),
        minutes_to_rollover=minutes_to_roll,
        range_vs_spread_note="",
    )


def fmt_duration(minutes: float) -> str:
    if minutes is None:
        return ""
    m = int(round(minutes))
    sign = "-" if m < 0 else ""
    m = abs(m)
    if m >= 1440:
        d, rem = divmod(m, 1440)
        h = rem // 60
        return f"{sign}{d}d {h}h"
    if m >= 60:
        h, rem = divmod(m, 60)
        return f"{sign}{h}h {rem:02d}m"
    return f"{sign}{m}m"


def parse_ny_key(s: str) -> int | None:
    """Parse 'YYYY.MM.DD HH:MM:SS' or 'YYYY-MM-DD HH:MM:SS' into NY minute key."""
    try:
        s = s.strip().replace("-", ".")
        y = int(s[0:4]); mo = int(s[5:7]); da = int(s[8:10])
        hh = int(s[11:13]); mm = int(s[14:16])
        return date(y, mo, da).toordinal() * 1440 + hh * 60 + mm
    except Exception:
        return None


def parse_utc_dt(s: str) -> datetime | None:
    s = s.strip().replace(".", "-").replace("T", " ")
    if s.endswith("Z"):
        s = s[:-1]
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.strptime(s[:19], fmt).replace(tzinfo=timezone.utc)
        except Exception:
            continue
    return None
