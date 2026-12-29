"""Reference-level generation and causal first-touch/break state machine."""
from __future__ import annotations

import math
from bisect import bisect_left, bisect_right, insort
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from .bars import build_m15_from_arrays, detect_swings
from .config import Config, SymbolCfg
from .timeutil import session_date_ord


@dataclass
class LevelState:
    id: str
    level_type: str
    price: float
    avail_key: int
    scan_start_key: int
    active_start_key: int
    active_end_key: int
    risk_eligible: bool = True
    source_date: str = ""
    info: dict[str, Any] = field(default_factory=dict)
    touches: int = 0
    first_touch_key: int | None = None
    last_touch_key: int | None = None
    wick_count: int = 0
    primary_break: dict[str, Any] | None = None
    break_count: int = 0
    touches_before_break: int | None = None
    touch_on_break: bool | None = None
    first_back_inside_key: int | None = None
    currently_outside: bool = False
    last_close: float = 0.0
    last_processed_idx: int = -1
    risk: dict[str, Any] | None = None
    risk_attempted: bool = False


@dataclass
class BreakEvent:
    id: str
    level_id: str
    level_type: str
    price: float
    side: int
    key: int
    idx: int
    avail_key: int
    close: float
    touches_before_break: int
    touch_on_break: bool
    active_start_key: int
    active_end_key: int
    risk: dict[str, Any] | None = None
    risk_attempted: bool = False


def _st_update(st, h, l, o, c, idx, key):
    if st is None:
        return [h, l, o, c, 1, idx, idx, key, key]
    if h > st[0]:
        st[0] = h
    if l < st[1]:
        st[1] = l
    st[3] = c
    st[4] += 1
    st[6] = idx
    st[8] = key
    return st


def _month_end_key(year: int, month: int) -> int:
    if month == 12:
        ny, nm = year + 1, 1
    else:
        ny, nm = year, month + 1
    first_next = date(ny, nm, 1).toordinal()
    last_day = first_next - 1
    return last_day * 1440 + 1020


class LevelMonitor:
    def __init__(self, cfg: Config, sym: SymbolCfg, conv, bars):
        self.cfg = cfg
        self.sym = sym
        self.conv = conv
        self.bars = bars
        self.lcfg = cfg.section("levels")
        self.levels: dict[str, LevelState] = {}
        self.events: list[BreakEvent] = []
        self.event_by_id: dict[str, BreakEvent] = {}
        self.event_keys: list[int] = []
        self.sess_stats: dict[tuple[str, int], list] = {}
        self.day_stats: dict[int, list] = {}
        self.week_stats: dict[int, list] = {}
        self.month_stats: dict[tuple[int, int], list] = {}
        self.rth_stats: dict[int, list] = {}
        self.swings: list[dict[str, Any]] = []
        self.m15_last_bucket: int | None = None
        self.last_key = 0
        self._init_scan()

    # ------------------------------------------------------------------
    def _update_stats_for_bar(self, idx: int, key: int, h: float, l: float,
                              o: float, c: float):
        day_ord = key // 1440
        minute = key % 1440
        if minute >= 1020:
            sdate = day_ord + 1
            sess = "asia"
        elif minute < 60:
            sdate = day_ord
            sess = "asia"
        elif minute < 480:
            sdate = day_ord
            sess = "london"
        else:
            sdate = day_ord
            sess = "ny"
        wk = date.fromordinal(sdate).weekday()
        wstart = sdate - wk
        dt = date.fromordinal(sdate)
        ym = (dt.year, dt.month)
        sk = (sess, sdate)
        self.sess_stats[sk] = _st_update(self.sess_stats.get(sk), h, l, o, c, idx, key)
        self.day_stats[sdate] = _st_update(self.day_stats.get(sdate), h, l, o, c, idx, key)
        self.week_stats[wstart] = _st_update(self.week_stats.get(wstart), h, l, o, c, idx, key)
        self.month_stats[ym] = _st_update(self.month_stats.get(ym), h, l, o, c, idx, key)
        if self.sym.cls == "index":
            rth_cfg = self.cfg.section("rth")
            rs = int(rth_cfg.get("index_start_min", 570))
            re_ = int(rth_cfg.get("index_end_min", 960))
            if rs <= minute < re_:
                self.rth_stats[day_ord] = _st_update(
                    self.rth_stats.get(day_ord), h, l, o, c, idx, key)

    def _init_scan(self):
        n = len(self.bars.keys)
        for idx in range(n):
            key = int(self.bars.keys[idx])
            self._update_stats_for_bar(
                idx, key, float(self.bars.h[idx]), float(self.bars.l[idx]),
                float(self.bars.o[idx]), float(self.bars.c[idx]))
        if n:
            self.last_key = int(self.bars.keys[-1])
            self.m15_last_bucket = self.last_key // 15
            self._refresh_swings()
            self._sync_candidates(initial=True)

    def _refresh_swings(self):
        self.swings = []
        if len(self.bars.keys) == 0:
            return
        lookback = int(self.lcfg.get("swing_lookback", 2))
        m15 = build_m15_from_arrays(self.bars.keys, self.bars.o, self.bars.h,
                                    self.bars.l, self.bars.c, self.bars.vol)
        self.m15_bars = m15
        self.swings = detect_swings(m15, lookback)

    # ------------------------------------------------------------------
    def _candidate_levels(self, market_key: int) -> list[dict[str, Any]]:
        cands: list[dict[str, Any]] = []
        lcfg = self.lcfg
        min_sess = int(lcfg.get("min_session_bars", 30))
        min_day = int(lcfg.get("min_day_bars", 200))
        min_week = int(lcfg.get("min_week_bars", 500))
        min_month = int(lcfg.get("min_month_bars", 1000))
        day_ord = market_key // 1440
        minute = market_key % 1440
        D = session_date_ord(day_ord, minute)

        def add(lid, lt, price, avail, scan_start, a_start, a_end,
                risk_eligible=True, source_date="", info=None):
            if price is None or not (price > 0):
                return
            if avail > market_key:
                return
            if not (a_start <= market_key < a_end):
                return
            cands.append({
                "id": lid, "level_type": lt, "price": float(price),
                "avail_key": int(avail), "scan_start_key": int(scan_start),
                "active_start_key": int(a_start), "active_end_key": int(a_end),
                "risk_eligible": risk_eligible, "source_date": source_date,
                "info": info or {},
            })

        # Active session levels (RL-1 windows)
        for (sess, sdate), st in self.sess_stats.items():
            if st[4] < min_sess:
                continue
            hi, lo = st[0], st[1]
            if sess == "asia":
                start_key = sdate * 1440 + 60
                end_key = sdate * 1440 + 1020
            elif sess == "london":
                start_key = sdate * 1440 + 480
                end_key = (sdate + 1) * 1440 + 60
            else:
                start_key = sdate * 1440 + 1020
                end_key = (sdate + 1) * 1440 + 480
            sd = date.fromordinal(sdate).isoformat()
            add(f"{sess}_high|{sdate}", f"{sess}_high", hi,
                start_key, start_key, start_key, end_key, source_date=sd)
            add(f"{sess}_low|{sdate}", f"{sess}_low", lo,
                start_key, start_key, start_key, end_key, source_date=sd)

        # Previous-day levels (previous available trading session date)
        day_keys = sorted(self.day_stats)
        prev_D = None
        for dk in reversed(day_keys):
            if dk < D and D - dk <= 7 and self.day_stats[dk][4] >= min_day:
                prev_D = dk
                break
        if prev_D is not None:
            pst = self.day_stats[prev_D]
            p_hi, p_lo, p_op, p_cl = pst[0], pst[1], pst[2], pst[3]
            start_key = (D - 1) * 1440 + 1020
            end_key = D * 1440 + 1020
            sd = date.fromordinal(prev_D).isoformat()
            add(f"prev_day_high|{D}", "prev_day_high", p_hi,
                start_key, start_key, start_key, end_key, source_date=sd)
            add(f"prev_day_low|{D}", "prev_day_low", p_lo,
                start_key, start_key, start_key, end_key, source_date=sd)
            add(f"prev_day_open|{D}", "prev_day_open", p_op,
                start_key, start_key, start_key, end_key, source_date=sd)
            add(f"prev_day_close|{D}", "prev_day_close", p_cl,
                start_key, start_key, start_key, end_key, source_date=sd)

        # Current day open
        if D in self.day_stats:
            st = self.day_stats[D]
            fk, op = st[7], st[2]
            start_key = (D - 1) * 1440 + 1020
            end_key = D * 1440 + 1020
            add(f"day_open|{D}", "day_open", op, fk, fk + 1,
                start_key, end_key, source_date=date.fromordinal(D).isoformat())

        # Weekly levels
        wk = date.fromordinal(D).weekday()
        wstart = D - wk
        wst = self.week_stats.get(wstart)
        if wst is not None:
            start_key = (wstart - 1) * 1440 + 1020
            end_key = (wstart + 4) * 1440 + 1020
            if wstart in self.week_stats and self.week_stats[wstart][4] > 0:
                pass
            prev = self.week_stats.get(wstart - 7)
            if prev is not None and prev[4] >= min_week:
                p_hi, p_lo, p_cl = prev[0], prev[1], prev[3]
                sd = date.fromordinal(wstart - 7).isoformat()
                add(f"prev_week_high|{wstart}", "prev_week_high", p_hi,
                    start_key, start_key, start_key, end_key, source_date=sd)
                add(f"prev_week_low|{wstart}", "prev_week_low", p_lo,
                    start_key, start_key, start_key, end_key, source_date=sd)
                add(f"prev_week_close|{wstart}", "prev_week_close", p_cl,
                    start_key, start_key, start_key, end_key, source_date=sd)
            if wst[4] >= 1:
                fk, op = wst[7], wst[2]
                add(f"week_open|{wstart}", "week_open", op, fk, fk + 1,
                    start_key, end_key,
                    source_date=date.fromordinal(wstart).isoformat())

        # Monthly levels
        dtD = date.fromordinal(D)
        mkey = (dtD.year, dtD.month)
        mst = self.month_stats.get(mkey)
        if mst is not None:
            start_key = mst[7]  # first bar key of current month
            end_key = _month_end_key(dtD.year, dtD.month)
            py, pm = (dtD.year - 1, 12) if dtD.month == 1 else (dtD.year, dtD.month - 1)
            prev = self.month_stats.get((py, pm))
            if prev is not None and prev[4] >= min_month:
                p_hi, p_lo, p_cl = prev[0], prev[1], prev[3]
                sd = f"{py:04d}-{pm:02d}"
                add(f"prev_month_high|{mkey}", "prev_month_high", p_hi,
                    start_key, start_key, start_key, end_key, source_date=sd)
                add(f"prev_month_low|{mkey}", "prev_month_low", p_lo,
                    start_key, start_key, start_key, end_key, source_date=sd)
                add(f"prev_month_close|{mkey}", "prev_month_close", p_cl,
                    start_key, start_key, start_key, end_key, source_date=sd)
            if mst[4] >= 1:
                fk, op = mst[7], mst[2]
                add(f"month_open|{mkey}", "month_open", op, fk, fk + 1,
                    start_key, end_key, source_date=f"{dtD.year:04d}-{dtD.month:02d}")

        # Index RTH open (current session date / calendar day)
        if self.sym.cls == "index":
            rth = self.rth_stats.get(D)
            if rth is None:
                # fall back to latest prior RTH session still recent (for display pre-RTH? keep active window only)
                for dk in reversed(sorted(self.rth_stats)):
                    if dk < D and D - dk <= 3:
                        rth = self.rth_stats[dk]
                        D_rth = dk
                        break
            else:
                D_rth = D
            if rth is not None and rth[4] >= 30:
                fk, op = rth[7], rth[2]
                start_key = fk + 1
                end_key = D_rth * 1440 + 1020
                add(f"rth_open|{D_rth}", "rth_open", op, fk, start_key,
                    fk, end_key, source_date=date.fromordinal(D_rth).isoformat())

        # M15 swings (latest K highs/lows, age bounded)
        keep_each = int(lcfg.get("swing_keep_each", 6))
        max_age_min = int(float(lcfg.get("swing_max_age_hours", 120)) * 60)
        highs = [s for s in self.swings if s["kind"] == "high" and s["avail_key"] <= market_key]
        lows = [s for s in self.swings if s["kind"] == "low" and s["avail_key"] <= market_key]
        highs.sort(key=lambda s: s["bar_index"])
        lows.sort(key=lambda s: s["bar_index"])
        for kind, lst in (("high", highs[-keep_each:]), ("low", lows[-keep_each:])):
            for s in lst:
                avail = int(s["avail_key"])
                if market_key - avail > max_age_min:
                    continue
                lt = f"m15_swing_{kind}"
                lid = f"{lt}|{s['bar_key']}"
                add(lid, lt, s["price"], avail, avail, avail,
                    avail + max_age_min,
                    source_date=self.conv.ny_key_str(s["bar_key"]))
        return cands

    # ------------------------------------------------------------------
    def _new_level_state(self, c: dict[str, Any]) -> LevelState:
        return LevelState(
            id=c["id"], level_type=c["level_type"], price=float(c["price"]),
            avail_key=int(c["avail_key"]), scan_start_key=int(c["scan_start_key"]),
            active_start_key=int(c["active_start_key"]),
            active_end_key=int(c["active_end_key"]),
            risk_eligible=bool(c.get("risk_eligible", True)),
            source_date=str(c.get("source_date", "")),
            info=dict(c.get("info", {})),
        )

    def _scan_level(self, st: LevelState, end_idx: int | None = None):
        keys = self.bars.keys
        n = len(keys)
        if end_idx is None or end_idx > n:
            end_idx = n
        if st.last_processed_idx < -1:
            st.last_processed_idx = -1
        if st.last_processed_idx == -1:
            start_idx = bisect_left(keys, st.scan_start_key)
            st.last_processed_idx = start_idx - 1
        start_idx = st.last_processed_idx + 1
        if start_idx >= end_idx:
            return
        highs = self.bars.h
        lows = self.bars.l
        closes = self.bars.c
        price = st.price
        for idx in range(start_idx, end_idx):
            key = int(keys[idx])
            if key < st.scan_start_key:
                continue
            if key >= st.active_end_key:
                break
            h = float(highs[idx]); l = float(lows[idx]); c = float(closes[idx])
            prev_c = float(closes[idx - 1]) if idx > 0 else c
            touched = (l <= price <= h)
            if touched:
                if st.first_touch_key is None:
                    st.first_touch_key = key
                st.last_touch_key = key
                st.touches += 1
            if st.primary_break is None:
                crossed_up = (c > price and prev_c <= price)
                crossed_dn = (c < price and prev_c >= price)
                if crossed_up or crossed_dn:
                    side = 1 if crossed_up else -1
                    tbb = st.touches - (1 if touched else 0)
                    st.touches_before_break = tbb
                    st.touch_on_break = bool(touched)
                    st.break_count += 1
                    br = {
                        "key": key, "idx": idx, "side": side,
                        "close": c, "prev_close": prev_c,
                        "touch_on_break": bool(touched),
                        "touches_before_break": tbb,
                    }
                    st.primary_break = br
                    st.currently_outside = True
                    ev_id = f"{st.id}|{key}"
                    ev = BreakEvent(
                        id=ev_id, level_id=st.id, level_type=st.level_type,
                        price=price, side=side, key=key, idx=idx,
                        avail_key=st.avail_key, close=c,
                        touches_before_break=tbb,
                        touch_on_break=bool(touched),
                        active_start_key=st.active_start_key,
                        active_end_key=st.active_end_key,
                    )
                    if ev_id not in self.event_by_id:
                        self.event_by_id[ev_id] = ev
                        self.events.append(ev)
                        insort(self.event_keys, key)
                    br["event_id"] = ev_id
            else:
                br = st.primary_break
                side = int(br["side"])
                out = side * (c - price) > 0
                st.currently_outside = out
                if not out and st.first_back_inside_key is None:
                    st.first_back_inside_key = key
                    br["first_back_inside_key"] = key
                    br["first_back_inside_min"] = key - int(br["key"])
            st.last_close = c
            st.last_processed_idx = idx
        if st.last_processed_idx < end_idx - 1:
            # advance pointer past ignored/expired bars
            st.last_processed_idx = end_idx - 1

    def _sync_candidates(self, initial: bool = False):
        keys = self.bars.keys
        if not len(keys):
            return
        market_key = int(keys[-1])
        cands = self._candidate_levels(market_key)
        cand_ids = {c["id"] for c in cands}
        # drop expired levels
        for lid in list(self.levels.keys()):
            if lid not in cand_ids:
                del self.levels[lid]
        new_states = []
        for c in cands:
            st = self.levels.get(c["id"])
            if st is None:
                st = self._new_level_state(c)
                self.levels[c["id"]] = st
                new_states.append(st)
            else:
                st.active_start_key = c["active_start_key"]
                st.active_end_key = c["active_end_key"]
                st.avail_key = c["avail_key"]
                st.scan_start_key = c["scan_start_key"]
                st.risk_eligible = c.get("risk_eligible", True)
        # process all levels to latest index (new levels scan from start; old levels only new bars)
        for st in self.levels.values():
            self._scan_level(st, len(keys))

    def update_new_bars(self, n_new: int):
        """Called after bars were appended (n_new new closed M1 bars)."""
        n = len(self.bars.keys)
        if n == 0 or n_new <= 0:
            return
        start = n - n_new
        bucket_changed = False
        for idx in range(max(0, start), n):
            key = int(self.bars.keys[idx])
            if self.m15_last_bucket is None or key // 15 != self.m15_last_bucket:
                self.m15_last_bucket = key // 15
                bucket_changed = True
            self._update_stats_for_bar(
                idx, key, float(self.bars.h[idx]), float(self.bars.l[idx]),
                float(self.bars.o[idx]), float(self.bars.c[idx]))
        self.last_key = int(self.bars.keys[-1])
        if bucket_changed:
            self._refresh_swings()
        self._sync_candidates(initial=False)

    # ------------------------------------------------------------------
    def count_same_bar(self, key: int) -> int:
        return bisect_right(self.event_keys, key) - bisect_left(self.event_keys, key)

    def count_win15(self, key: int) -> int:
        return bisect_right(self.event_keys, key) - bisect_left(self.event_keys, key - 15)

    def unscored_events(self) -> list[BreakEvent]:
        return [e for e in self.events if e.risk is None and not e.risk_attempted]

    def attach_risk(self, ev_id: str, risk: dict[str, Any]):
        ev = self.event_by_id.get(ev_id)
        if ev is None:
            return
        ev.risk = risk
        ev.risk_attempted = True
        st = self.levels.get(ev.level_id)
        if st is not None:
            st.risk = risk
            st.risk_attempted = True

    def mark_risk_attempted(self, ev_id: str):
        ev = self.event_by_id.get(ev_id)
        if ev is not None:
            ev.risk_attempted = True
        st = self.levels.get(ev.level_id) if ev else None
        if st is not None:
            st.risk_attempted = True

    # ------------------------------------------------------------------
    def post_break_view(self, st: LevelState, market_key: int) -> dict[str, Any] | None:
        br = st.primary_break
        if br is None:
            return None
        bkey = int(br["key"])
        side = int(br["side"])
        age = market_key - bkey
        first_back = st.first_back_inside_key
        offset = (first_back - bkey) if first_back is not None else None
        state = "just_broke"
        if age < 5:
            state = "just_broke"
        elif first_back is None:
            state = "holding_outside" if age <= 30 else "holding_outside_long"
        elif offset is not None and 5 <= offset <= 30:
            state = "back_inside" if not st.currently_outside else "back_inside_then_outside"
        elif offset is not None and offset < 5:
            state = "quick_reclaim" if not st.currently_outside else "quick_reclaim_then_outside"
        elif offset is not None:
            state = "late_reclaim" if not st.currently_outside else "late_reclaim_then_outside"
        label = {
            "just_broke": f"just broke {age}m",
            "holding_outside": f"holding outside {age}m",
            "holding_outside_long": f"holding outside {age}m (>30m)",
            "back_inside": f"back inside {offset}m",
            "back_inside_then_outside": f"back inside {offset}m, outside now",
            "quick_reclaim": f"quick return {offset}m",
            "quick_reclaim_then_outside": f"quick return {offset}m, outside now",
            "late_reclaim": f"reclaimed {offset}m",
            "late_reclaim_then_outside": f"reclaimed {offset}m, outside now",
        }[state]
        return {
            "key": bkey,
            "side": side,
            "age_min": age,
            "state": state,
            "label": label,
            "back_inside_first_min": offset,
            "currently_outside": st.currently_outside,
            "clean_break": st.touches_before_break == 0,
            "was_wicked_before_break": (st.touches_before_break or 0) > 0,
            "touch_on_break": st.touch_on_break,
            "touches_before_break": st.touches_before_break,
            "close": float(br["close"]),
            "event_id": br.get("event_id"),
        }

    def freshness(self, st: LevelState) -> str:
        if st.primary_break is not None:
            if st.first_back_inside_key is not None:
                return "reclaimed" if not st.currently_outside else "reclaimed_outside"
            return "broken"
        if st.touches == 0:
            return "fresh"
        if st.touches == 1:
            return "first_touch"
        return "wicked"

    def level_views(self, market_key: int) -> list[dict[str, Any]]:
        out = []
        for st in self.levels.values():
            pb = self.post_break_view(st, market_key)
            out.append({
                "id": st.id,
                "level_type": st.level_type,
                "price": st.price,
                "family": _family_of(st.level_type),
                "source_date": st.source_date,
                "avail_key": st.avail_key,
                "active_start_key": st.active_start_key,
                "active_end_key": st.active_end_key,
                "risk_eligible": st.risk_eligible,
                "touches": st.touches,
                "first_touch_key": st.first_touch_key,
                "last_touch_key": st.last_touch_key,
                "freshness": self.freshness(st),
                "clean_first_touch": (st.primary_break is None and st.touches == 1)
                                     or (pb is not None and pb.get("clean_break")),
                "already_wicked": (st.primary_break is None and st.touches >= 2)
                                   or (pb is not None and pb.get("was_wicked_before_break")),
                "post_break": pb,
                "primary_break": dict(st.primary_break) if st.primary_break else None,
                "risk": st.risk,
                "break_count": st.break_count,
            })
        return out


def _family_of(lt: str) -> str:
    if "swing" in lt:
        return "swing"
    if "month" in lt:
        return "monthly"
    if "week" in lt:
        return "weekly"
    if "day" in lt or lt.startswith("rth_"):
        return "daily"
    return "session"
