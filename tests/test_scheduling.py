import sys
import unittest
from datetime import date, datetime, time
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scheduling import LOCAL_TZ, next_mass  # noqa: E402
from weeks import format_weeks, normalize_weeks, nth_in_month, parse_weeks, weeks_from_note  # noqa: E402


def at(year, month, day, hour=10, minute=0):
    return datetime(year, month, day, hour, minute, tzinfo=LOCAL_TZ)


def timing(day_of_week, hour, minute=0, weeks=None, on_date=None, language="English"):
    return SimpleNamespace(
        day_of_week=day_of_week,
        time=time(hour, minute),
        weeks=weeks,
        date=on_date,
        language=language,
    )


# Calendar reference (2026): Oct Sundays 4, 11, 18, 25; Nov Sundays 1, 8, 15, 22, 29.
# Oct Wednesdays 7, 14, 21, 28; Oct Fridays 2, 9, 16, 23, 30.
class NextMassWeeksTests(unittest.TestCase):
    def occurrence(self, t, now, **kwargs):
        when, _ = next_mass([t], now, **kwargs)
        return when

    def test_every_week_is_unchanged(self):
        t = timing("Sunday", 9, 45)
        self.assertEqual(self.occurrence(t, at(2026, 10, 12)), at(2026, 10, 18, 9, 45))

    def test_skips_sundays_outside_the_allowed_weeks(self):
        t = timing("Sunday", 14, weeks="1,3")
        # Mon 19 Oct: Sun 25 Oct is the 4th Sunday, so the next is Sun 1 Nov (1st).
        self.assertEqual(self.occurrence(t, at(2026, 10, 19)), at(2026, 11, 1, 14))

    def test_picks_an_allowed_week_that_is_still_ahead(self):
        t = timing("Sunday", 14, weeks="1,3")
        self.assertEqual(self.occurrence(t, at(2026, 10, 12)), at(2026, 10, 18, 14))

    def test_fourth_friday_is_not_confused_with_next_friday(self):
        t = timing("Friday", 13, weeks="4")
        self.assertEqual(self.occurrence(t, at(2026, 10, 13)), at(2026, 10, 23, 13))

    def test_third_wednesday(self):
        t = timing("Wednesday", 20, weeks="3")
        self.assertEqual(self.occurrence(t, at(2026, 10, 13)), at(2026, 10, 21, 20))

    def test_fifth_sunday_waits_for_a_month_that_has_one(self):
        t = timing("Sunday", 9, weeks="5")
        self.assertEqual(self.occurrence(t, at(2026, 10, 13)), at(2026, 11, 29, 9))

    def test_allowed_week_today_but_time_already_passed_rolls_to_next_month(self):
        t = timing("Sunday", 14, weeks="3")
        # Sun 18 Oct is the 3rd Sunday but 14:00 has gone; the next 3rd Sunday is 15 Nov.
        self.assertEqual(self.occurrence(t, at(2026, 10, 18, 15)), at(2026, 11, 15, 14))

    def test_today_mode_respects_the_week(self):
        t = timing("Sunday", 14, weeks="1")
        # Sun 18 Oct is the 3rd Sunday, so a "1st only" Mass isn't on today.
        self.assertIsNone(self.occurrence(t, at(2026, 10, 18, 10), when="today"))
        # Sun 1 Nov is the 1st Sunday.
        self.assertEqual(self.occurrence(t, at(2026, 11, 1, 10), when="today"), at(2026, 11, 1, 14))

    def test_specific_day_mode_respects_the_week(self):
        t = timing("Sunday", 14, weeks="1")
        self.assertEqual(self.occurrence(t, at(2026, 10, 13), when="Sunday"), at(2026, 11, 1, 14))

    def test_dated_timings_ignore_weeks(self):
        t = timing("Sunday", 14, weeks="1", on_date=date(2026, 10, 18))
        self.assertEqual(self.occurrence(t, at(2026, 10, 13)), at(2026, 10, 18, 14))

    def test_chooses_the_earliest_across_timings(self):
        monthly = timing("Sunday", 8, weeks="1")
        weekly = timing("Sunday", 18)
        when, chosen = next_mass([monthly, weekly], at(2026, 10, 13))
        self.assertEqual(when, at(2026, 10, 18, 18))
        self.assertIs(chosen, weekly)

    def test_language_filter_uses_the_monthly_schedule(self):
        english = timing("Sunday", 9, language="English")
        burmese = timing("Sunday", 14, weeks="1,3", language="Burmese")
        when, chosen = next_mass([english, burmese], at(2026, 10, 19), language="Burmese")
        self.assertEqual(when, at(2026, 11, 1, 14))
        self.assertIs(chosen, burmese)


class WeeksHelperTests(unittest.TestCase):
    def test_nth_in_month(self):
        self.assertEqual([nth_in_month(date(2026, 10, d)) for d in (1, 7, 8, 14, 15, 28, 29, 31)],
                         [1, 1, 2, 2, 3, 4, 5, 5])

    def test_parse_weeks(self):
        self.assertEqual(parse_weeks("1,3"), {1, 3})
        self.assertIsNone(parse_weeks(None))
        self.assertIsNone(parse_weeks(""))
        self.assertIsNone(parse_weeks("9,x"))

    def test_normalize_weeks(self):
        self.assertEqual(normalize_weeks(["3", "1"]), "1,3")
        self.assertEqual(normalize_weeks(["1", "1", "bad", "9"]), "1")
        self.assertIsNone(normalize_weeks([]))
        self.assertIsNone(normalize_weeks(["1", "2", "3", "4", "5"]))

    def test_format_weeks(self):
        self.assertEqual(format_weeks("1"), "1st")
        self.assertEqual(format_weeks("1,3"), "1st & 3rd")
        self.assertEqual(format_weeks("1,3,5"), "1st, 3rd & 5th")
        self.assertIsNone(format_weeks(None))


class WeeksFromNoteTests(unittest.TestCase):
    CASES = {
        "1st & 3rd Friday of the month only": "1,3",
        "1st & 3rd Sunday of the month only": "1,3",
        "1st & 3rd Sunday only": "1,3",
        "1st Friday of the month only": "1",
        "1st Saturday of the month only, at St Anthony Chapel, Serdang": "1",
        "1st Sunday of the month only": "1",
        "1st Sunday only": "1",
        "2nd & 4th Friday of the month only": "2,4",
        "2nd & 4th Sunday only": "2,4",
        "2nd & 4th Thursday of the month only, at Batang Kali": "2,4",
        "2nd Sunday of the month only": "2",
        "3rd Sunday of the month only": "3",
        "3rd Sunday of the month only, at St. Anne Chapel, Semenyih": "3",
        "3rd Wednesday of the month only": "3",
        "4th Friday of the month only, except during Lent": "4",
    }
    NOT_RESTRICTIONS = [
        None,
        "",
        "Preceded by Rosary at 10:30 am; 2nd Sunday also in Tagalog",
        "8:00 am on public holidays",
        "Preceded by Novena at 5:30 pm",
        "Novena to St. Anthony followed by Mass",
    ]

    def test_real_notes_map_to_the_right_weeks(self):
        for note, expected in self.CASES.items():
            with self.subTest(note=note):
                self.assertEqual(weeks_from_note(note), expected)

    def test_notes_that_are_not_restrictions_are_left_alone(self):
        for note in self.NOT_RESTRICTIONS:
            with self.subTest(note=note):
                self.assertIsNone(weeks_from_note(note))


if __name__ == "__main__":
    unittest.main()
