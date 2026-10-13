from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from models import DAYS_OF_WEEK
from weeks import nth_in_month, parse_weeks

LOCAL_TZ = ZoneInfo("Asia/Kuala_Lumpur")

# A "5th Sunday only" Mass can be several months away, so look well ahead.
MAX_WEEKS_AHEAD = 26


def now_local():
    return datetime.now(LOCAL_TZ)


def _runs_on(timing, day):
    allowed = parse_weeks(getattr(timing, "weeks", None))
    return allowed is None or nth_in_month(day) in allowed


def _occurrence_for_mode(timing, now, when):
    if timing.date:
        occurrence = datetime.combine(timing.date, timing.time, tzinfo=now.tzinfo)
        if when == "today":
            if occurrence.date() != now.date():
                return None
        elif when != "any":
            if DAYS_OF_WEEK[(occurrence.weekday() + 1) % 7] != when:
                return None
        return occurrence if occurrence >= now else None

    day_index = DAYS_OF_WEEK.index(timing.day_of_week)
    today_index = (now.weekday() + 1) % 7  # Python: Mon=0..Sun=6 -> ours: Sun=0..Sat=6

    if when == "today":
        if day_index != today_index:
            return None
        occurrence = datetime.combine(now.date(), timing.time, tzinfo=now.tzinfo)
        if occurrence < now or not _runs_on(timing, occurrence.date()):
            return None
        return occurrence

    if when != "any" and timing.day_of_week != when:
        return None

    candidate = now.date() + timedelta(days=(day_index - today_index) % 7)
    for _ in range(MAX_WEEKS_AHEAD):
        occurrence = datetime.combine(candidate, timing.time, tzinfo=now.tzinfo)
        if occurrence >= now and _runs_on(timing, candidate):
            return occurrence
        candidate += timedelta(days=7)
    return None


def next_mass(timings, now=None, language=None, when="any"):
    now = now or now_local()
    candidates = timings
    if language:
        candidates = [t for t in candidates if t.language.lower() == language.lower()]
    upcoming = []
    for t in candidates:
        occurrence = _occurrence_for_mode(t, now, when)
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
