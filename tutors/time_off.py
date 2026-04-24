from __future__ import annotations
from datetime import datetime, timedelta, date as date_cls
from typing import List, Tuple
from zoneinfo import ZoneInfo
from django.utils import timezone
from .models import TutorProfile, TutorTimeOff


def get_time_off_ranges(tp: TutorProfile, date_from: date_cls, date_to: date_cls) -> List[Tuple[datetime, datetime]]:
    """Return UTC ranges for time-off items intersecting [date_from, date_to] inclusive."""
    items = TutorTimeOff.objects.filter(tutor=tp, end_date__gte=date_from, start_date__lte=date_to)
    tz = ZoneInfo(tp.timezone or "UTC")
    res: List[Tuple[datetime, datetime]] = []
    for it in items:
        # full days: cover from 00:00 start_date to 23:59:59 end_date in tutor TZ
        start_local = datetime.combine(max(it.start_date, date_from), datetime.min.time(), tzinfo=tz)
        end_local = datetime.combine(min(it.end_date, date_to), datetime.max.time(), tzinfo=tz)
        res.append((start_local.astimezone(ZoneInfo("UTC")), end_local.astimezone(ZoneInfo("UTC"))))
    return res
