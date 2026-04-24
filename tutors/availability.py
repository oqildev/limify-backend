from __future__ import annotations
from datetime import datetime, timedelta, time, date as date_cls
from typing import List, Tuple
from zoneinfo import ZoneInfo
from .models import (
    TutorProfile,
    TutorAvailabilityRule,
    TutorAvailabilityException,
    TutorAvailabilityDay,
    TutorAvailabilitySettings,
)


def _merge_intervals(intervals: List[Tuple[time, time]]) -> List[Tuple[time, time]]:
    if not intervals:
        return []
    intervals = sorted(intervals, key=lambda x: x[0])
    merged = [intervals[0]]
    for s, e in intervals[1:]:
        last_s, last_e = merged[-1]
        if s <= last_e:
            merged[-1] = (last_s, max(last_e, e))
        else:
            merged.append((s, e))
    return merged

def _subtract(base: List[Tuple[time, time]], closes: List[Tuple[time, time]]) -> List[Tuple[time, time]]:
    """base - closes (time-of-day intervals)"""
    if not closes:
        return base
    res = []
    for b_s, b_e in base:
        cur = [(b_s, b_e)]
        for c_s, c_e in closes:
            nxt = []
            for s, e in cur:
                # no overlap
                if e <= c_s or c_e <= s:
                    nxt.append((s, e))
                else:
                    if s < c_s:
                        nxt.append((s, c_s))
                    if c_e < e:
                        nxt.append((c_e, e))
            cur = nxt
        res.extend(cur)
    return res

def day_open_windows(tp: TutorProfile, day: date_cls) -> List[Tuple[time, time]]:
    """Compute open time-of-day windows for a given calendar day, considering template + exceptions."""
    weekday = day.weekday()  # 0..6
    # if day inactive -> no windows regardless of rules unless open-exception exists
    day_flag = TutorAvailabilityDay.objects.filter(tutor=tp, weekday=weekday).first()
    rules_qs = TutorAvailabilityRule.objects.filter(tutor=tp, weekday=weekday)
    rules = list(rules_qs
                 .values_list("start_time", "end_time"))
    rules = _merge_intervals(rules)

    excs = list(TutorAvailabilityException.objects.filter(tutor=tp, date=day))
    if not excs:
        if day_flag and not day_flag.active:
            return []
        return rules

    # if any open-exception exists -> override (use union of open windows only)
    open_excs = [(e.start_time, e.end_time) for e in excs if e.is_open]
    if open_excs:
        # open exceptions override template and day_flag
        return _merge_intervals(open_excs)

    # otherwise: subtract all closed windows (full day close when start/end is None)
    closed = []
    for e in excs:
        if not e.is_open:
            if e.start_time and e.end_time:
                closed.append((e.start_time, e.end_time))
            else:
                # full-day close
                return []
    if day_flag and not day_flag.active:
        return []
    return _subtract(rules, closed)

def generate_slots(tp: TutorProfile, start_date: date_cls, end_date: date_cls,
                   slot_minutes: int | None = None, *, return_local: bool = True) -> list[dict]:
    """Return list of slots [ {start, end} ] for [start_date, end_date).
    - Internally computes in tutor's timezone, enforces min/max advance in UTC.
    - If return_local=True, emits ISO strings with local offset (Asia/Tashkent etc.); else UTC.
    Respects TutorAvailabilitySettings: min/max advance window and break_between_minutes between slots.
    """
    tz = ZoneInfo(tp.timezone or "UTC")
    out = []
    cur = start_date
    settings = getattr(tp, "availability_settings", None)
    if settings is None:
        settings = TutorAvailabilitySettings.objects.create(tutor=tp)
    minutes = slot_minutes or settings.default_lesson_duration
    # Prefer buffer/minAdvanceHours from quick settings if provided
    qs = getattr(tp, "quick_settings", None)
    buffer_min = getattr(qs, "buffer_between_minutes", None)
    if buffer_min is None:
        buffer_min = settings.break_between_minutes
    delta = timedelta(minutes=minutes)
    # advance window
    from django.utils import timezone
    now_utc = timezone.now()
    min_adv_hours = getattr(qs, "min_advance_hours", None)
    if min_adv_hours is None:
        # fallback for compatibility
        min_adv_hours = settings.min_advance_hours
    min_start = now_utc + timedelta(hours=min_adv_hours or 0)
    max_end = now_utc + timedelta(days=settings.max_advance_days)
    while cur < end_date:
        windows = day_open_windows(tp, cur)
        for w_s, w_e in windows:
            dt_s = datetime.combine(cur, w_s, tzinfo=tz)
            dt_e = datetime.combine(cur, w_e, tzinfo=tz)
            t = dt_s
            while t + delta <= dt_e:
                start_local = t
                end_local = t + delta
                start_utc = start_local.astimezone(ZoneInfo("UTC"))
                end_utc = end_local.astimezone(ZoneInfo("UTC"))
                # filter by advance bounds
                if start_utc >= min_start and end_utc <= max_end:
                    out.append({
                        "start": (start_local if return_local else start_utc).isoformat(),
                        "end": (end_local if return_local else end_utc).isoformat(),
                    })
                # add break between lessons (prefer quick-settings buffer)
                t += delta + timedelta(minutes=buffer_min or 0)
        cur += timedelta(days=1)
    return out
