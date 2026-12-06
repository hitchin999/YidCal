"""Format the Parsha sensor display state for its language attributes."""

from pyluach import parshios


# Hebrew parsha name (as the state shows it, after the display overrides)
# → English (pyluach's Ashkenazi spelling). "אחרי" is the state's short
# form of "אחרי מות"; "טהרה" is the optional name for "מצורע".
_HEB_TO_ENG_PARSHA: dict[str, str] = dict(
    zip(parshios.PARSHIOS_HEBREW, parshios.PARSHIOS)
)
_HEB_TO_ENG_PARSHA.update({"אחרי": "Acharei Mos", "טהרה": "Tahara"})


# Keys follow pyluach and the two YidCal display overrides.
_HEB_TO_NIKUD = {
    "בראשית": "בְּרֵאשִׁית",
    "נח": "נֹחַ",
    "לך לך": "לֶךְ לְךָ",
    "וירא": "וַיֵּרָא",
    "חיי שרה": "חַיֵּי שָׂרָה",
    "תולדות": "תּוֹלְדוֹת",
    "ויצא": "וַיֵּצֵא",
    "וישלח": "וַיִּשְׁלַח",
    "וישב": "וַיֵּשֶׁב",
    "מקץ": "מִקֵּץ",
    "ויגש": "וַיִּגַּשׁ",
    "ויחי": "וַיְחִי",
    "שמות": "שְׁמוֹת",
    "וארא": "וָאֵרָא",
    "בא": "בֹּא",
    "בשלח": "בְּשַׁלַּח",
    "יתרו": "יִתְרוֹ",
    "משפטים": "מִשְׁפָּטִים",
    "תרומה": "תְּרוּמָה",
    "תצוה": "תְּצַוֶּה",
    "כי תשא": "כִּי תִשָּׂא",
    "ויקהל": "וַיַּקְהֵל",
    "פקודי": "פְּקוּדֵי",
    "ויקרא": "וַיִּקְרָא",
    "צו": "צַו",
    "שמיני": "שְׁמִינִי",
    "תזריע": "תַּזְרִיעַ",
    "מצורע": "מְצֹרָע",
    "אחרי מות": "אַחֲרֵי מוֹת",
    "קדושים": "קְדֹשִׁים",
    "אמור": "אֱמוֹר",
    "בהר": "בְּהַר",
    "בחוקותי": "בְּחֻקֹּתַי",
    "במדבר": "בְּמִדְבַּר",
    "נשא": "נָשֹׂא",
    "בהעלותך": "בְּהַעֲלֹתְךָ",
    "שלח": "שְׁלַח",
    "קרח": "קֹרַח",
    "חקת": "חֻקַּת",
    "בלק": "בָּלָק",
    "פינחס": "פִּינְחָס",
    "מטות": "מַטּוֹת",
    "מסעי": "מַסְעֵי",
    "דברים": "דְּבָרִים",
    "ואתחנן": "וָאֶתְחַנַּן",
    "עקב": "עֵקֶב",
    "ראה": "רְאֵה",
    "שופטים": "שׁוֹפְטִים",
    "כי תצא": "כִּי תֵצֵא",
    "כי תבא": "כִּי תָבוֹא",
    "נצבים": "נִצָּבִים",
    "וילך": "וַיֵּלֶךְ",
    "האזינו": "הַאֲזִינוּ",
    "וזאת הברכה": "וְזֹאת הַבְּרָכָה",
    "אחרי": "אַחֲרֵי",
    "טהרה": "טָהֳרָה",
}


def _format_parsha(state: str, names: dict[str, str], prefix: str, first_week: str) -> str:
    if not state or not state.startswith("פרשת "):
        return ""
    name = state.removeprefix("פרשת ").strip()
    suffix = first_week if name.endswith(" א׳") else ""
    parts = name.removesuffix(" א׳").strip().split("-")
    try:
        reading = "-".join(names[part.strip()] for part in parts)
    except KeyError:
        return ""
    return f"{prefix} {reading}{suffix}"


def parsha_english(state: str) -> str:
    """Translate the final sensor state, including double readings and week I."""
    return _format_parsha(state, _HEB_TO_ENG_PARSHA, "Parshas", " I")


def parsha_hebrew_nikud(state: str) -> str:
    """Point the final Hebrew display name, retaining its separator and week suffix."""
    return _format_parsha(state, _HEB_TO_NIKUD, "פַּרְשַׁת", " א׳")
