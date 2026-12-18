"""Run with: python -m unittest discover -s tests
(custom_components/yidcal is appended to sys.path below, after the standard
library, because it holds calendar.py / select.py that would shadow it.)"""

import sys
import unittest
from datetime import date, timedelta

sys.path.append("custom_components/yidcal")

from yidcal_lib.halacha_events import shabbos_yt_spans  # noqa: E402


def spans(start, days, diaspora=True):
    return {erev: span for erev, span in shabbos_yt_spans(start, days, diaspora)}


class ShkiaSpanTests(unittest.TestCase):
    def test_plain_shabbos(self):
        s = spans(date(2026, 12, 14), 7)
        self.assertEqual(s, {date(2026, 12, 18): [date(2026, 12, 19)]})

    def test_pesach_three_days_diaspora(self):
        # Pesach 5786: Thu 2026-04-02, Fri 04-03 Yom Tov, then Shabbos.
        # Wednesday is the Erev; Friday is a span day, not an Erev.
        s = spans(date(2026, 3, 29), 7)
        self.assertEqual(
            s, {date(2026, 4, 1): [date(2026, 4, 2), date(2026, 4, 3), date(2026, 4, 4)]}
        )

    def test_pesach_israel(self):
        # Israel: one Yom Tov day, then Friday (Chol HaMoed) is Erev Shabbos.
        s = spans(date(2026, 3, 29), 7, diaspora=False)
        self.assertEqual(
            s,
            {
                date(2026, 4, 1): [date(2026, 4, 2)],
                date(2026, 4, 3): [date(2026, 4, 4)],
            },
        )

    def test_rosh_hashana_shabbos_then_yom_tov(self):
        # Rosh Hashana 5787: Shabbos 2026-09-12, Sunday 09-13.
        for diaspora in (True, False):
            s = spans(date(2026, 9, 7), 7, diaspora)
            self.assertEqual(
                s[date(2026, 9, 11)], [date(2026, 9, 12), date(2026, 9, 13)]
            )

    def test_yom_kippur_weekday(self):
        s = spans(date(2026, 9, 19), 3)
        self.assertEqual(s, {date(2026, 9, 20): [date(2026, 9, 21)]})

    def test_years_shape(self):
        for diaspora in (True, False):
            all_spans = shabbos_yt_spans(date(2026, 1, 1), 3 * 365, diaspora)
            for erev, span in all_spans:
                with self.subTest(erev=erev, diaspora=diaspora):
                    self.assertTrue(1 <= len(span) <= 3)
                    self.assertEqual(span[0], erev + timedelta(days=1))
                    for a, b in zip(span, span[1:]):
                        self.assertEqual(b, a + timedelta(days=1))
            # Every Shabbos belongs to exactly one span.
            covered = [d for _, span in all_spans for d in span]
            self.assertEqual(len(covered), len(set(covered)))
            d = date(2026, 1, 3)
            while d < date(2028, 12, 1):
                self.assertIn(d, covered)
                d += timedelta(days=7)


if __name__ == "__main__":
    unittest.main()
