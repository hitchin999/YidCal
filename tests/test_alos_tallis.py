"""Regression tests for the display settings shared by zmanim consumers."""

import sys
import unittest
from datetime import date, timedelta
from zoneinfo import ZoneInfo

from zmanim.util.geo_location import GeoLocation

sys.path.append("custom_components/yidcal")

from yidcal_lib.zman_compute import (  # noqa: E402
    alos_for_date,
    alos_tallis_options,
    compute_zmanim_for_date,
    round_half_up,
)

LOCATION = dict(
    geo=GeoLocation("New York", 40.7, -74, "America/New_York"),
    tz=ZoneInfo("America/New_York"),
)
ALOS = "עלות השחר"
TALIS = "זמן טלית ותפילין"


def times(day, **options):
    entries = compute_zmanim_for_date(**LOCATION, base_date=day, **options)
    return {entry.label: entry.dt_local for entry in entries}


class AlosTallisTests(unittest.TestCase):
    def test_defaults_match_existing_calculation(self):
        day = date(2026, 12, 20)
        self.assertEqual(times(day), times(day, **alos_tallis_options({})))

    def test_follow_primary_and_independent_base(self):
        for day in (date(2026, 6, 21), date(2026, 12, 20)):
            for method, base in (("fixed_90", "primary"), ("deg_16_1", "zmanis_72")):
                with self.subTest(day=day, method=method, base=base):
                    options = alos_tallis_options({
                        "alos_method": method,
                        "tallis_tefilin_base": base,
                        "tallis_tefilin_offset": "25",
                    })
                    expected = times(day)
                    expected[ALOS] = round_half_up(alos_for_date(
                        **LOCATION, base_date=day, option=method,
                    ))
                    anchor = alos_for_date(
                        **LOCATION, base_date=day,
                        option=method if base == "primary" else base,
                    )
                    expected[TALIS] = round_half_up(anchor + timedelta(minutes=25))
                    self.assertEqual(times(day, **options), expected)
