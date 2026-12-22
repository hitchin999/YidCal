"""Regression tests for the display settings shared by zmanim consumers."""

import sys
import unittest
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from zmanim.util.geo_location import GeoLocation

sys.path.append("custom_components/yidcal")

from yidcal_lib.zman_compute import (  # noqa: E402
    alos_for_date,
    alos_tallis_options,
    compute_zmanim_for_date,
    misheyakir_for_date,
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

    def test_misheyakir_degrees(self):
        # Published times for 10.2 degrees at this point, to the second.
        tz = ZoneInfo("America/New_York")
        geo = GeoLocation("Suffern", 41.1483, -74.1151, "America/New_York")
        for published in (
            "2026-11-22T05:58:45",
            "2026-12-06T06:12:12",
            "2026-12-21T06:22:39",
            "2026-12-22T06:23:09",
            "2027-01-10T06:26:31",
        ):
            with self.subTest(published=published):
                expected = datetime.fromisoformat(published).replace(tzinfo=tz)
                actual = misheyakir_for_date(
                    geo=geo, tz=tz, base_date=expected.date(),
                    option="misheyakir_10_2",
                )
                self.assertLess(abs((actual - expected).total_seconds()), 3)

    def test_misheyakir_ignores_offset_and_moves_nothing_else(self):
        for day in (date(2026, 6, 21), date(2026, 12, 20)):
            with self.subTest(day=day):
                expected = times(day)
                expected[TALIS] = round_half_up(misheyakir_for_date(
                    **LOCATION, base_date=day, option="misheyakir_10_2",
                ))
                for offset in (0, 22, 60):
                    self.assertEqual(times(day, **alos_tallis_options({
                        "tallis_tefilin_base": "misheyakir_10_2",
                        "tallis_tefilin_offset": offset,
                    })), expected)

    def test_misheyakir_falls_back_to_alos_and_offset(self):
        # In Helsinki in June the sun never gets 10.2 degrees below the horizon.
        place = dict(
            geo=GeoLocation("Helsinki", 60.17, 24.94, "Europe/Helsinki"),
            tz=ZoneInfo("Europe/Helsinki"),
        )
        day = date(2026, 6, 21)
        self.assertIsNone(misheyakir_for_date(
            **place, base_date=day, option="misheyakir_10_2",
        ))
        with_degrees, plain = (
            {e.label: e.dt_local for e in compute_zmanim_for_date(
                **place, base_date=day, tallis_offset=30, tallis_base=base,
            )}
            for base in ("misheyakir_10_2", "primary")
        )
        self.assertEqual(with_degrees, plain)

    def test_other_bases_are_not_misheyakir(self):
        for option in (None, "primary", "deg_16_1", "unknown"):
            self.assertIsNone(misheyakir_for_date(
                **LOCATION, base_date=date(2026, 12, 20), option=option,
            ))
