"""Run with: python -m unittest discover -s tests
(custom_components/yidcal is appended to sys.path below, after the standard
library, because it holds calendar.py / select.py that would shadow it.)"""

import re
import sys
import unittest

from pyluach import parshios

sys.path.append("custom_components/yidcal")

from parsha_names import parsha_english, parsha_hebrew_nikud  # noqa: E402


class ParshaNameTests(unittest.TestCase):
    def test_all_54_parshiyos(self):
        # A pointed form can omit a mater lectionis used in pyluach's spelling.
        pointed_spellings = {
            "מצורע": "מצרע", "קדושים": "קדשים", "בחוקותי": "בחקתי",
            "בהעלותך": "בהעלתך", "כי תבא": "כי תבוא",
        }
        self.assertEqual(len(parshios.PARSHIOS_HEBREW), 54)
        for name, english in zip(parshios.PARSHIOS_HEBREW, parshios.PARSHIOS):
            with self.subTest(name=name):
                state = f"פרשת {name}"
                result = parsha_hebrew_nikud(state)
                self.assertTrue(result.startswith("פַּרְשַׁת "))
                pointed_name = result.removeprefix("פַּרְשַׁת ")
                for word in pointed_name.split():
                    self.assertRegex(word, r"[\u05b0-\u05bb]")
                self.assertEqual(
                    re.sub(r"[\u0591-\u05bd\u05bf-\u05c7]", "", pointed_name),
                    pointed_spellings.get(name, name),
                )
                self.assertEqual(parsha_english(state), f"Parshas {english}")

    def test_all_seven_double_readings(self):
        readings = {
            "ויקהל-פקודי": "וַיַּקְהֵל-פְּקוּדֵי",
            "תזריע-מצורע": "תַּזְרִיעַ-מְצֹרָע",
            "אחרי-קדושים": "אַחֲרֵי-קְדֹשִׁים",
            "בהר-בחוקותי": "בְּהַר-בְּחֻקֹּתַי",
            "חקת-בלק": "חֻקַּת-בָּלָק",
            "מטות-מסעי": "מַטּוֹת-מַסְעֵי",
            "נצבים-וילך": "נִצָּבִים-וַיֵּלֶךְ",
        }
        for raw, pointed in readings.items():
            with self.subTest(reading=raw):
                self.assertEqual(parsha_hebrew_nikud(f"פרשת {raw}"), f"פַּרְשַׁת {pointed}")

    def test_special_display_forms(self):
        cases = {
            "פרשת מקץ": "פַּרְשַׁת מִקֵּץ",
            "פרשת טהרה": "פַּרְשַׁת טָהֳרָה",
            "פרשת תזריע-טהרה": "פַּרְשַׁת תַּזְרִיעַ-טָהֳרָה",
            "פרשת שמיני א׳": "פַּרְשַׁת שְׁמִינִי א׳",
            "פרשת וזאת הברכה": "פַּרְשַׁת וְזֹאת הַבְּרָכָה",
        }
        for state, expected in cases.items():
            with self.subTest(state=state):
                self.assertEqual(parsha_hebrew_nikud(state), expected)
        self.assertEqual(parsha_english("פרשת תזריע-טהרה א׳"), "Parshas Tazria-Tahara I")

    def test_blank_and_unrecognized_states(self):
        for state in ("", "unavailable", "פרשת ", "פרשת נח-?"):
            with self.subTest(state=state):
                self.assertEqual(parsha_hebrew_nikud(state), "")
                self.assertEqual(parsha_english(state), "")
