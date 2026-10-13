"""Helpers for timings that only happen on certain weeks of the month.

A timing's `weeks` value is a comma-separated string of ordinals, e.g. "1,3"
for the 1st and 3rd occurrence of its weekday in a month. None means every week.
"""
import re

ORDINALS = {1: "1st", 2: "2nd", 3: "3rd", 4: "4th", 5: "5th"}

_DAY_NAMES = "Sunday|Monday|Tuesday|Wednesday|Thursday|Friday|Saturday"
_NOTE_PATTERN = re.compile(
    rf"\b((?:\d(?:st|nd|rd|th)\s*(?:&|,|and)?\s*)+)(?:{_DAY_NAMES})?\s*(?:of the month\s*)?only\b",
    re.IGNORECASE,
)


def nth_in_month(day):
    """Which occurrence of its weekday a date is within its month (1-5)."""
    return (day.day - 1) // 7 + 1


def parse_weeks(weeks):
    """'1,3' -> {1, 3}. Empty/None -> None (meaning every week)."""
    if not weeks:
        return None
    parsed = {int(part) for part in weeks.split(",") if part.strip().isdigit()}
    parsed &= set(ORDINALS)
    return parsed or None


def normalize_weeks(values):
    """Turn form/list input into a stored string, or None for 'every week'."""
    chosen = set()
    for value in values:
        try:
            number = int(value)
        except (TypeError, ValueError):
            continue
        if number in ORDINALS:
            chosen.add(number)
    if not chosen or chosen == set(ORDINALS):
        return None
    return ",".join(str(n) for n in sorted(chosen))


def format_weeks(weeks):
    """'1,3' -> '1st & 3rd'. None -> None."""
    parsed = parse_weeks(weeks)
    if not parsed:
        return None
    labels = [ORDINALS[n] for n in sorted(parsed)]
    if len(labels) == 1:
        return labels[0]
    return ", ".join(labels[:-1]) + " & " + labels[-1]


def weeks_from_note(note):
    """Read a restriction like '1st & 3rd Sunday of the month only' out of a note."""
    if not note:
        return None
    match = _NOTE_PATTERN.search(note)
    if not match:
        return None
    return normalize_weeks(re.findall(r"(\d)(?:st|nd|rd|th)", match.group(1)))
