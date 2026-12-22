"""Run with python -m unittest discover -s tests."""

import sys
import unittest
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from zmanim.util.geo_location import GeoLocation

sys.path.append("custom_components/yidcal")

from yidcal_lib.fast_calendar import FAST_FLAGS, fast_events  # noqa: E402

TZ = ZoneInfo("America/New_York")
GEO = GeoLocation("New York", 40.7, -74, "America/New_York")


def events(start, end, **options):
    return fast_events(FAST_FLAGS, start, end, GEO, TZ, True, {"havdalah_offset": 50, **options})


class FastCalendarTests(unittest.TestCase):
    def test_minor_fast_settings_and_range_edges(self):
        day = datetime(2026, 12, 20, tzinfo=TZ)
        tomorrow = day + timedelta(days=1)
        name = "צום עשרה בטבת"
        start, end = events(day, tomorrow)[name][0]
        options = dict(fast_minor_tzeis="fixed_40", fast_minor_alos="fixed_90")
        earlier = events(day, tomorrow, **options)[name][0]
        self.assertEqual(earlier, (start - timedelta(minutes=18), end - timedelta(minutes=10)))
        self.assertEqual(events(earlier[0], start, **options)[name], [earlier])
        self.assertEqual(events(earlier[1], end, **options), {})
        later = events(end, tomorrow, fast_minor_tzeis="fixed_60")
        self.assertEqual(later[name], [(start, end + timedelta(minutes=10))])

    def test_postponed_tisha_bav_on_previous_evening(self):
        evening = datetime(2022, 8, 6, 21, tzinfo=TZ)
        midnight = datetime(2022, 8, 7, tzinfo=TZ)
        start, end = events(evening, midnight)["תשעה באב"][0]
        result = events(evening, midnight, fast_minor_tzeis="fixed_40",
                        fast_tisha_bav_tzeis="fixed_60")
        self.assertEqual(start.date(), evening.date())
        self.assertEqual(end.date(), midnight.date())
        self.assertEqual(result["תשעה באב"], [(start, end + timedelta(minutes=10))])
        self.assertEqual(result["תשעה באב נדחה"], result["תשעה באב"])

    def test_early_esther(self):
        day = datetime(2024, 3, 21, tzinfo=TZ)
        result = events(day, day + timedelta(days=1), fast_minor_tzeis="fixed_40")
        self.assertEqual(result["תענית אסתר מוקדם"], result["תענית אסתר"])
        self.assertNotIn("יום הכיפורים", FAST_FLAGS)
