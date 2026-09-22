from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from models import DAYS_OF_WEEK

LOCAL_TZ = ZoneInfo("Asia/Kuala_Lumpur")


def now_local():
    return datetime.now(LOCAL_TZ)


def _next_occurrence(timing, now):
    if timing.date:
        occurrence = datetime.combine(timing.date, timing.time, tzinfo=now.tzinfo)
        return occurrence if occurrence >= now else None

    day_index = DAYS_OF_WEEK.index(timing.day_of_week)
    today_index = (now.weekday() + 1) % 7  # Python: Mon=0..Sun=6 -> ours: Sun=0..Sat=6
    days_ahead = (day_index - today_index) % 7
    occurrence = datetime.combine(now.date() + timedelta(days=days_ahead), timing.time, tzinfo=now.tzinfo)
    if occurrence < now:
        occurrence += timedelta(days=7)
    return occurrence


def next_mass(timings, now=None):
    now = now or now_local()
    upcoming = []
    for t in timings:
        occurrence = _next_occurrence(t, now)
        if occurrence is not None:
            upcoming.append((occurrence, t))
    if not upcoming:
        return None, None
    upcoming.sort(key=lambda pair: pair[0])
    return upcoming[0]


def format_relative(occurrence, now):
    if occurrence is None:
        return None
    delta_days = (occurrence.date() - now.date()).days
    if delta_days == 0:
        day_label = "Today"
    elif delta_days == 1:
        day_label = "Tomorrow"
    else:
        day_label = occurrence.strftime("%A, %d %b")
    return f"{day_label} at {occurrence.strftime('%I:%M %p').lstrip('0')}"
