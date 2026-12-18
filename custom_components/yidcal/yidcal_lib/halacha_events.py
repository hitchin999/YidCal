"""
custom_components/yidcal/yidcal_lib/halacha_events.py

Central module for Jewish-calendar event and date logic.

This module owns "what halachic event applies on date X?" — the pure
calendar-structural logic that is shared by the luach generator, by
date-driven sensors (Tekufah, Behab, Mevorchim, etc.), and (in a
future phase) by the YidCal calendar entity.

Design rules for this module:
  • Pure functions. No Home Assistant imports.
  • No clock-time computation (those live in ``zman_compute.py``).
  • No file/IO/PDF side-effects (those live in luach_yearly_multi_page_pdf.py
    and luach_yearly_sheet_pdf.py).
  • Inputs are civil ``datetime.date`` (or Hebrew year + month/day);
    outputs are dataclasses, primitives, or sets thereof.

What's in here:
  • Hebrew formatting utilities (letter gematria, month names, date
    strings, weekday labels).
  • Tekufos: anchor-based computation of Tekufas Tishrei / Teves /
    Nisan / Tammuz for any Hebrew year, with optional Standard-Time
    display (printed-luach convention ignores DST).
  • Behab: Mon–Thu–Mon fast cycles in Cheshvan and Iyar.
  • Mevorchim: which Shabbos benches which Hebrew month, and which
    Hebrew dates are Rosh Chodesh.
  • Pirkei Avos: chapter for any Shabbos in the Avos season.
  • Sefiras HaOmer: day number for any Hebrew date.
  • Yom Tov classification: major-YT name, Erev-YT detection,
    in-block-day descriptors, no-melacha block boundaries.
  • Parsha resolution with the YidCal display overrides (אחרי מות → אחרי,
    optional מצורע → טהרה).
  • Special-Shabbos labels (delegated to ``specials`` — re-exported here
    so callers have a single import surface).
  • Fast date resolution including נדחה (push from Shabbos to Sunday).
  • Civil-date lookups for Pesach Sheni / Lag BaOmer / 15 Av.
  • Molad short-form Hebrew formatter.
  • Year-cycle helpers: leap year (19-year machzor position, next
    leap year) and shmita cycle (position 1..7, years-until, next
    shmita year).

What's NOT in here (and why):
  • Daily clock-time zmanim → ``zman_compute.py``. Different shape
    (date + location → wall-clock times); different consumers (every
    daily sensor).
  • Lighting events (Erev Shabbos candle-lighting datetime, motzei
    datetime) → currently mirrored from ``zman_sensors.py``. Those
    are clock-time computations, so they belong with ``zman_compute``
    structurally; they're re-exported via ``zman_compute`` shims so
    this module doesn't pull in the zmanim library.
"""
from __future__ import annotations

from functools import lru_cache as _lru_cache

from dataclasses import dataclass, field
from datetime import date as date_cls, datetime, timedelta
from typing import Iterable
from zoneinfo import ZoneInfo

from pyluach import dates as pl_dates, parshios

from .calcache import is_yom_tov as _cached_is_yom_tov
from .molad_text import (
    day_label as _mt_day_label,
    tod_label as _mt_tod_label,
    molad_time_phrase as _mt_time_phrase,
    TOD_DAWN as _TOD_DAWN,
    TOD_MORNING as _TOD_MORNING,
    TOD_LATE_MORNING as _TOD_LATE_MORNING,
    TOD_AFTERNOON as _TOD_AFTERNOON,
    TOD_EVENING as _TOD_EVENING,
    TOD_NIGHT as _TOD_NIGHT,
    TOD_NIGHT_ENTERING as _TOD_NIGHT_ENTERING,
    TOD_FRIDAY_NIGHT as _TOD_FRIDAY_NIGHT,
    TOD_MOTZASH as _TOD_MOTZASH,
)
from pyluach.hebrewcal import HebrewDate as PHebrewDate, Year as PYear


# ────────────────────────────────────────────────────────────────────────
# Hebrew formatting utilities
# ────────────────────────────────────────────────────────────────────────

def int_to_hebrew_letters(n: int) -> str:
    """Standard gematria for 1–999 with proper geresh/gershayim and the
    15→ט״ו, 16→ט״ז special-cases.

    Examples:
      1  → 'א׳'
      15 → 'ט״ו'
      16 → 'ט״ז'
      20 → 'כ׳'
      27 → 'כ״ז'
    """
    if n <= 0 or n >= 1000:
        return str(n)
    mapping = [
        (400, "ת"), (300, "ש"), (200, "ר"), (100, "ק"),
        (90, "צ"), (80, "פ"), (70, "ע"), (60, "ס"), (50, "נ"),
        (40, "מ"), (30, "ל"), (20, "כ"), (10, "י"),
        (9, "ט"), (8, "ח"), (7, "ז"), (6, "ו"), (5, "ה"),
        (4, "ד"), (3, "ג"), (2, "ב"), (1, "א"),
    ]
    if n % 100 == 15:
        prefix = n - 15
        letters = ""
        for value, letter in mapping:
            while prefix >= value:
                letters += letter
                prefix -= value
        letters += "טו"
    elif n % 100 == 16:
        prefix = n - 16
        letters = ""
        for value, letter in mapping:
            while prefix >= value:
                letters += letter
                prefix -= value
        letters += "טז"
    else:
        letters = ""
        temp = n
        for value, letter in mapping:
            while temp >= value:
                letters += letter
                temp -= value
    if len(letters) > 1:
        return f"{letters[:-1]}\u05F4{letters[-1]}"  # gershayim
    return f"{letters}\u05F3"  # geresh


_HEB_MONTHS = {
    1: "ניסן", 2: "אייר", 3: "סיון", 4: "תמוז", 5: "אב", 6: "אלול",
    7: "תשרי", 8: "חשון", 9: "כסלו", 10: "טבת", 11: "שבט",
}


def hebrew_month_name(year: int, month: int) -> str:
    """Hebrew month name, with Adar I/II disambiguation in leap years."""
    if month in (12, 13):
        try:
            is_leap = PYear(year).leap
        except Exception:
            is_leap = False
        if month == 12:
            return "אדר א׳" if is_leap else "אדר"
        return "אדר ב׳"  # month 13
    return _HEB_MONTHS.get(month, str(month))


def hebrew_month_name_for_mevorchim(year: int, month: int) -> str:
    """Hebrew month name in the form used for Mevorchim announcements.

    Most months are identical to ``hebrew_month_name``; the only
    difference is **Av**, which is announced as ``"מנחם אב"`` in the
    Mevorchim line (per Monroe/KJ convention). The Hebrew-date column
    elsewhere on the same row still shows just ``"אב"``, so this is a
    Mevorchim-specific spelling.
    """
    if month == 5:
        return "מנחם אב"
    return hebrew_month_name(year, month)


def hebrew_date_str(d: date_cls, *, rc_emphasis: bool = True) -> str:
    """Format a Gregorian date as 'ב׳ ניסן' (day-letter + Hebrew month).

    When ``rc_emphasis=True`` (default — matches the Monroe/KJ printed
    luach convention), Rosh Chodesh days are rendered in a special form:
      • Day 30 of a 30-day month — which is also the *first* day of a
        two-day Rosh Chodesh — renders as 'א׳ דר״ח [next month]'.
      • Day 1 of a month, when the *previous* month had 30 days —
        which means today is the *second* day of a two-day RC —
        renders as 'ב׳ דר״ח [this month]'.
      • Day 1 of a month, when the previous month had 29 days — the
        single RC day — renders as 'ר״ח [this month]'.
      • 1 Tishrei is RH (the Hebrew new year), handled elsewhere as a
        YT label — we don't apply RC emphasis there.

    When ``rc_emphasis=False`` (matches the South-Fallsburg printed
    convention), all dates are rendered in the plain Hebrew-letter
    form regardless of RC status — e.g. ``ל׳ ניסן`` instead of
    ``א׳ דר״ח אייר`` for 30 Nissan. SF luachs convey the RC info
    via the row's special-Shabbos tag (``שבת ר״ח``) rather than
    encoding it in the date column.
    """
    ph = PHebrewDate.from_pydate(d)
    if rc_emphasis:
        if ph.day == 30:
            ph_next = PHebrewDate.from_pydate(d + timedelta(days=1))
            return f"א׳ דר״ח {hebrew_month_name(ph_next.year, ph_next.month)}"
        if ph.day == 1 and ph.month != 7:
            # Check previous Hebrew month length via the day-of-month of
            # the prior civil day (30 ⇒ 2-day RC, else single-day RC).
            ph_prev = PHebrewDate.from_pydate(d - timedelta(days=1))
            if ph_prev.day == 30:
                return f"ב׳ דר״ח {hebrew_month_name(ph.year, ph.month)}"
            return f"ר״ח {hebrew_month_name(ph.year, ph.month)}"
    return f"{int_to_hebrew_letters(ph.day)} {hebrew_month_name(ph.year, ph.month)}"


# Hebrew weekday labels for non-Shabbos days (Mon=0 .. Sun=6).
# Shabbos (weekday 5) is intentionally absent — callers should use 'שבת'
# or 'שב״ק' depending on context.
HE_WEEKDAY = {
    0: "יום ב׳",  # Monday
    1: "יום ג׳",  # Tuesday
    2: "יום ד׳",  # Wednesday
    3: "יום ה׳",  # Thursday
    4: "יום ו׳",  # Friday
    6: "יום א׳",  # Sunday
}


# ────────────────────────────────────────────────────────────────────────
# Hebrew year helpers
# ────────────────────────────────────────────────────────────────────────

def hebrew_year_from_letters(s: str) -> int | None:
    """Inverse of :func:`hebrew_year_letters` — 'תשפ״ו' → 5786.

    Plain gematria. Tolerates geresh/gershayim in either the Hebrew
    (׳ ״) or ASCII (' ") forms, an optional leading ה׳ for the 5000s,
    and surrounding whitespace. Returns None if it isn't Hebrew at all,
    so callers can fall through to plain-int parsing.

        'תשפ״ו'   → 5786
        'ה׳תשפ״ו' → 5786
        'תשפו'    → 5786   (marks are optional)
    """
    if not s:
        return None
    t = str(s).strip()
    for ch in ("\u05f4", "\u05f3", '"', "'", "\u2019", "\u201d", " "):
        t = t.replace(ch, "")
    if not t or not all("\u05d0" <= c <= "\u05ea" for c in t):
        return None
    vals = {
        "א": 1, "ב": 2, "ג": 3, "ד": 4, "ה": 5, "ו": 6, "ז": 7,
        "ח": 8, "ט": 9, "י": 10, "כ": 20, "ך": 20, "ל": 30,
        "מ": 40, "ם": 40, "נ": 50, "ן": 50, "ס": 60, "ע": 70,
        "פ": 80, "ף": 80, "צ": 90, "ץ": 90, "ק": 100, "ר": 200,
        "ש": 300, "ת": 400,
    }
    # A leading ה׳ spells out the 5000s ('ה׳תשפ״ו'); drop it so the rest
    # is the plain 3-digit remainder, exactly as hebrew_year_letters emits.
    if len(t) > 3 and t[0] == "ה":
        t = t[1:]
    try:
        n = sum(vals[c] for c in t)
    except KeyError:
        return None
    if n <= 0:
        return None
    return n + 5000 if n < 1000 else n


def hebrew_year_letters(hy: int) -> str:
    """Format a 4-digit Hebrew year (e.g. 5787) as letters 'תשפ״ז'.
    Strips the implicit 5000s prefix that's conventionally omitted.
    """
    if hy < 5000 or hy >= 6000:
        return int_to_hebrew_letters(hy)
    return int_to_hebrew_letters(hy - 5000)


# Year-length code letters (the middle letter of the 3-letter kvius).
# Standard year: 353=ח (chesera), 354=כ (kesidra), 355=ש (sheleima).
# Leap year:     383=ח,           384=כ,           385=ש.
_YEAR_LENGTH_LETTER = {
    353: "ח", 354: "כ", 355: "ש",
    383: "ח", 384: "כ", 385: "ש",
}

# Hebrew letters for weekdays 1..7 (pyluach convention: 1=Sunday … 7=Saturday).
# Note: in the kvius the weekday letter for ONE-digit values (1-9) uses just
# the letter without geresh, because it's already part of a 3-letter cluster.
_WEEKDAY_LETTER = {
    1: "א", 2: "ב", 3: "ג", 4: "ד", 5: "ה", 6: "ו", 7: "ז",
}


def kvius_components(hebrew_year: int) -> tuple[str, str, str, bool, int]:
    """Return the components of the year's kvius (calendar pattern).

    Returns ``(rh_letter, length_letter, pesach_letter, is_leap, shmita_year)``:

      * ``rh_letter`` — Hebrew letter for the weekday of Rosh Hashanah day 1
        (e.g. ``"ג"`` for Tuesday). RH never falls on Sun/Wed/Fri, so the
        only valid values are ב, ג, ה, ז.
      * ``length_letter`` — ח/כ/ש per ``_YEAR_LENGTH_LETTER``.
      * ``pesach_letter`` — Hebrew letter for the weekday of 15 Nissan
        (first day of Pesach). Valid values are א, ג, ה, ז.
      * ``is_leap`` — True if this is a 13-month leap year (מעוברת).
      * ``shmita_year`` — Year within the 7-year shmita cycle (1..7),
        where 7 is the שמיטה year itself. Calibrated against the
        well-known shmita year 5782 = year 7.
    """
    y = PYear(hebrew_year)
    days = len(y)
    rh = PHebrewDate(hebrew_year, 7, 1)
    pesach = PHebrewDate(hebrew_year, 1, 15)
    rh_letter = _WEEKDAY_LETTER.get(rh.weekday(), "")
    pesach_letter = _WEEKDAY_LETTER.get(pesach.weekday(), "")
    length_letter = _YEAR_LENGTH_LETTER.get(days, "")
    # Shmita position via the single shared helper (calibration:
    # 5782 mod 7 == 0 was a shmita year = year 7 of the cycle).
    shmita_year = shmita_cycle_year(hebrew_year)
    return rh_letter, length_letter, pesach_letter, y.leap, shmita_year


def format_kvius_line(hebrew_year: int) -> str:
    """Return the Hebrew 'kvius hashanah' descriptor for the given year.

    Format mirrors the South-Fallsburg-style printed luach:
        קביעת השנה: גכ״ה - פשוטה - ד׳ לשמיטה
    breakdown:
      * ``גכ״ה`` — three-letter kvius: RH weekday + year-length code +
        first-day-of-Pesach weekday, with a gershayim ``״`` before the
        last letter.
      * ``פשוטה`` / ``מעוברת`` — regular (12-month) or leap (13-month).
      * ``ד׳ לשמיטה`` — position within the 7-year shmita cycle
        (1..6 = ordinary year of cycle, 7 = שמיטה itself).
    """
    rh_l, len_l, pes_l, is_leap, shmita = kvius_components(hebrew_year)
    # Three-letter kvius cluster with gershayim before the last letter
    kvius_3 = f"{rh_l}{len_l}\u05F4{pes_l}"
    leap_word = "מעוברת" if is_leap else "פשוטה"
    if shmita == 7:
        # The actual shmita year itself — the printed SF sheet writes
        # 'שנת השמיטה' (5782: 'גכ״ז - מעוברת - שנת השמיטה').
        shmita_part = "שנת השמיטה"
    else:
        shmita_part = f"{int_to_hebrew_letters(shmita)} לשמיטה"
    return f"קביעת השנה: {kvius_3} - {leap_word} - {shmita_part}"


# ────────────────────────────────────────────────────────────────────────
# No-melacha block detection and Yom Tov classification
# ────────────────────────────────────────────────────────────────────────
# These functions duplicate the logic in zman_sensors.py intentionally:
# we want halacha_events to be self-contained and the canonical home for
# this logic going forward, while leaving existing sensors untouched
# until they're migrated in a later phase.

def _is_no_mel_internal(d: date_cls, *, diaspora: bool) -> bool:
    """Internal helper: True if ``d`` is Shabbos or YT.

    Imports hdate lazily so this module can be imported in contexts
    that don't need YT classification (e.g. raw Tekufah lookups).
    """
    return d.weekday() == 5 or _cached_is_yom_tov(d, diaspora)


def is_no_melacha(d: date_cls, *, diaspora: bool) -> bool:
    """Public: True if ``d`` is a day on which melacha is forbidden
    (Shabbos or Yom Tov in the given diaspora/Israel convention).
    """
    return _is_no_mel_internal(d, diaspora=diaspora)


def no_melacha_block(
    d: date_cls, *, diaspora: bool,
) -> tuple[date_cls, date_cls] | None:
    """If ``d`` is in a no-melacha block (Shabbos + consecutive YT),
    return ``(start, end)``. Returns None if ``d`` is a weekday.

    Handles the Shemini Atzeres → Simchas Torah bridge in diaspora
    (where the 8th day of Sukkos extends the block by one civil day
    beyond what HDateInfo flags as YT).
    """
    if not _is_no_mel_internal(d, diaspora=diaspora):
        return None
    start = d
    while _is_no_mel_internal(start - timedelta(days=1), diaspora=diaspora):
        start -= timedelta(days=1)
    end = d
    while _is_no_mel_internal(end + timedelta(days=1), diaspora=diaspora):
        end += timedelta(days=1)
    if diaspora:
        name_end = PHebrewDate.from_pydate(end).holiday(hebrew=True, prefix_day=False)
        name_next = PHebrewDate.from_pydate(end + timedelta(days=1)).holiday(
            hebrew=True, prefix_day=False
        )
        if name_end == "שמיני עצרת" and name_next == "שמחת תורה":
            end = end + timedelta(days=1)
    return (start, end)


def major_yt_name(ph: PHebrewDate, *, diaspora: bool) -> str | None:
    """Return the canonical Hebrew name of the major Yom Tov this
    Hebrew date belongs to, or None.

    Returned values: 'פסח', 'שביעי של פסח', 'אחרון של פסח' (diaspora
    only), 'שבועות', 'ראש השנה', 'יום כיפור', 'סוכות', 'שמיני עצרת',
    'שמחת תורה' (diaspora only).
    """
    m, d = ph.month, ph.day
    if m == 1:  # Nisan
        if 15 <= d <= (22 if diaspora else 21):
            if d == 21:
                return "שביעי של פסח"
            if d == 22 and diaspora:
                return "אחרון של פסח"
            return "פסח"
        return None
    if m == 3:  # Sivan
        if d == 6 or (d == 7 and diaspora):
            return "שבועות"
        return None
    if m == 7:  # Tishrei
        if d in (1, 2):
            return "ראש השנה"
        if d == 10:
            return "יום כיפור"
        if 15 <= d <= 21:
            return "סוכות"
        if d == 22:
            return "שמיני עצרת"
        if d == 23 and diaspora:
            return "שמחת תורה"
        return None
    return None


def intra_block_day_label(ph: PHebrewDate, *, diaspora: bool) -> str | None:
    """For a day INSIDE a YT block, return its descriptor like 'ב׳ דפסח'
    or 'הושענא רבה'. Used by callers building Erev-row titles for
    in-block candle events.
    """
    m, d = ph.month, ph.day
    if m == 1 and 15 <= d <= (22 if diaspora else 21):
        if d == 15:
            return "א׳ דפסח"
        if d == 16:
            return "ב׳ דפסח"
        if d == 21:
            return "שביעי של פסח"
        if d == 22 and diaspora:
            return "אחרון של פסח"
        # Chol HaMoed Pesach. First CH day = א׳ דחוה״מ:
        #   diaspora YT = 15,16 → first CH = 17 → 17-16 = 1
        #   E"Y     YT = 15    → first CH = 16 → 16-15 = 1
        # (Verified vs the printed Brooklyn/KY luach.)
        chm_num = d - (16 if diaspora else 15)
        return f"{int_to_hebrew_letters(chm_num)} דחוה״מ פסח"
    if m == 3 and (d == 6 or (d == 7 and diaspora)):
        return "א׳ דשבועות" if d == 6 else "ב׳ דשבועות"
    if m == 7:
        if d == 1:
            return "א׳ דראש השנה"
        if d == 2:
            return "ב׳ דראש השנה"
        if d == 10:
            return "יום כיפור"
        if 15 <= d <= 21:
            if d == 15:
                return "א׳ דסוכות"
            if d == 16 and diaspora:
                return "ב׳ דסוכות"
            if d == 21:
                return "הושענא רבה"
            # Chol HaMoed Sukkos. First CH day = א׳ דחוה״מ:
            #   diaspora YT = 15,16 → first CH = 17 → 17-16 = 1
            #   E"Y     YT = 15    → first CH = 16 → 16-15 = 1
            # (Verified vs the printed Brooklyn/KY Erev-Sukkos card.)
            chm_offset = d - (16 if diaspora else 15)
            return f"{int_to_hebrew_letters(chm_offset)} דחוה״מ סוכות"
        if d == 22:
            return "שמיני עצרת"
        if d == 23 and diaspora:
            return "שמחת תורה"
    return None


# ────────────────────────────────────────────────────────────────────────
# Parsha resolution
# ────────────────────────────────────────────────────────────────────────

def chanukah_day_number(d: date_cls) -> int | None:
    """Which day of Chanukah ``d`` is (1-8), or None.

    Counted as days-from-25-Kislev so that it stays correct in both
    כסלו-29 and כסלו-30 years; never as hardcoded month/day pairs.
    """
    ph = PHebrewDate.from_pydate(d)
    try:
        start = PHebrewDate(ph.year, 9, 25).to_pydate()
    except Exception:
        return None
    n = (d - start).days + 1
    if 1 <= n <= 8:
        return n
    # A date in Teves belongs to the PREVIOUS Kislev's Chanukah.
    try:
        start = PHebrewDate(ph.year, 9, 25).to_pydate()
        n = (d - start).days + 1
    except Exception:
        return None
    return n if 1 <= n <= 8 else None


def parsha_name(
    saturday: date_cls,
    *,
    diaspora: bool,
    metzora_display: str = "metzora",
) -> str:
    """Hebrew parsha name for that Shabbos, with the same overrides
    that the rest of YidCal uses:
      • 'אחרי מות' → 'אחרי' (unconditional shortening)
      • 'מצורע' → 'טהרה' (only when metzora_display=='tahara')

    Returns the empty string when ``saturday`` is a YT-only Shabbos
    (chag) and parshios.getparsha returns no entry.
    """
    greg = pl_dates.GregorianDate(saturday.year, saturday.month, saturday.day)
    idx = parshios.getparsha(greg, israel=not diaspora)
    if not idx:
        return ""
    heb = parshios.getparsha_string(greg, israel=not diaspora, hebrew=True) or ""
    combined = heb.replace(", ", "-").strip()
    if not combined:
        return ""
    combined = combined.replace("אחרי מות", "אחרי")
    if metzora_display == "tahara":
        combined = combined.replace("מצורע", "טהרה")
    return combined


# ────────────────────────────────────────────────────────────────────────
# Pirkei Avos chapter
# ────────────────────────────────────────────────────────────────────────

def avos_skip_reason(shabbos: date_cls, *, diaspora: bool) -> str | None:
    """Skip reason for Pirkei Avos on this Shabbos, else None.
    Canonical port of the audited perek_avot_sensor rules (v0.7.8):
      • Shavuos on Shabbos (6 Sivan; also 7 Sivan in diaspora)
      • 9 Av on Shabbos itself (nidche)
      • 8 Av on Shabbos when 9 Av is Sunday (Erev Tisha b'Av)
    """
    from .helper import int_to_hebrew as _ith
    sh_hd = PHebrewDate.from_pydate(shabbos)
    if sh_hd.month == 3 and (sh_hd.day == 6 or (diaspora and sh_hd.day == 7)):
        return f"הדלגה — שבועות ({_ith(sh_hd.day)} סיון)"
    if sh_hd.month == 5 and sh_hd.day == 9:
        return "הדלגה — תשעה באב נדחה"
    if sh_hd.month == 5 and sh_hd.day == 8:
        if PHebrewDate(sh_hd.year, 5, 9).to_pydate().weekday() == 6:
            return "הדלגה — שבת חזון (ערב תשעה באב)"
    return None


def pirkei_avos_info(
    shabbos: date_cls, *, diaspora: bool,
) -> tuple[str, str | None, int | None, int | None]:
    """Canonical Pirkei Avos computation — THE single source shared by
    perek_avot_sensor and the luach. Returns
    ``(chapter_label, skip_reason, reading_index, reading_total)``:
      • outside the season → ("", None, None, None)
      • on a skipped Shabbos → ("", reason, None, total)
      • else → ("פרק X" / "פרק X-Y", None, index, total)

    Algorithm (audited v0.7.8 sensor): season runs from the first
    Shabbos strictly after the last day of Pesach through the last
    Shabbos before Rosh Hashana. Universal rule: always start at פרק א
    and end at פרק ו; doubles_needed = (6 − total_valid_weeks mod 6)
    mod 6, doubling lands at the END of the season walking the pairs
    (1-2)(3-4)(5-6) backward from (5-6).
    """
    from .helper import int_to_hebrew as _ith
    sh_hd = PHebrewDate.from_pydate(shabbos)
    hyear = sh_hd.year

    pesach_last_day = 22 if diaspora else 21
    pesach_py = PHebrewDate(hyear, 1, pesach_last_day).to_pydate()
    offset = (5 - pesach_py.weekday()) % 7 or 7
    first_shabbos = pesach_py + timedelta(days=offset)

    rh_py = PHebrewDate(hyear + 1, 7, 1).to_pydate()
    prev_day = rh_py - timedelta(days=1)
    last_shabbos = prev_day - timedelta(days=(prev_day.weekday() - 5) % 7)

    if not (first_shabbos <= shabbos <= last_shabbos):
        return ("", None, None, None)

    total = 0
    d = first_shabbos
    while d <= last_shabbos:
        if not avos_skip_reason(d, diaspora=diaspora):
            total += 1
        d += timedelta(days=7)

    reason = avos_skip_reason(shabbos, diaspora=diaspora)
    if reason:
        return ("", reason, None, total)

    valid_week_count = 0
    d = first_shabbos
    while d <= shabbos:
        if not avos_skip_reason(d, diaspora=diaspora):
            valid_week_count += 1
        d += timedelta(days=7)

    valid_remaining = 0
    d = shabbos
    while d <= last_shabbos:
        if not avos_skip_reason(d, diaspora=diaspora):
            valid_remaining += 1
        d += timedelta(days=7)

    doubles_needed = (6 - total % 6) % 6
    if 0 < valid_remaining <= doubles_needed:
        pairs = [(1, 2), (3, 4), (5, 6)]
        n1, n2 = pairs[(3 - valid_remaining) % 3]
        label = f"פרק {_ith(n1)}-{_ith(n2)}"
    else:
        n = ((valid_week_count - 1) % 6) + 1
        label = f"פרק {_ith(n)}"
    return (label, None, valid_week_count, total)


def pirkei_avos_for_shabbos(shabbos: date_cls, *, diaspora: bool) -> str:
    """Luach-facing wrapper: chapter label in season, '' on skipped
    Shabbosos and outside the season. NOW DELEGATES to the canonical
    ``pirkei_avos_info`` (audited sensor algorithm) — the previous
    independent implementation here predated the v0.7.8 doubling-rule
    and Tisha-b'Av-nidche fixes and disagreed with the sensor on ~7%%
    of season Shabbosos (audit bench); the printed luach now matches
    sensor.yidcal_perek_avot exactly.
    """
    label, _reason, _i, _t = pirkei_avos_info(shabbos, diaspora=diaspora)
    return label
def omer_day_for(d: date_cls) -> int:
    """Return the Omer day (1–49) for the GIVEN Hebrew date of ``d``'s
    daytime, or 0 if outside the Omer period.

    Note: this is the day-display value (what should appear on a row
    that's anchored to that calendar day). For the halachic counting
    threshold (which begins at tzeis), see sfirah_helper.py.
    """
    ph = PHebrewDate.from_pydate(d)
    if ph.month == 1 and ph.day >= 16:
        return ph.day - 15
    if ph.month == 2:
        return 15 + ph.day
    if ph.month == 3 and ph.day <= 5:
        return 44 + ph.day
    return 0


# ────────────────────────────────────────────────────────────────────────
# Rosh Chodesh + Mevorchim
# ────────────────────────────────────────────────────────────────────────

def _month_length(year: int, month: int) -> int:
    """Number of days in a Hebrew month (handles 29 vs 30 safely)."""
    try:
        PHebrewDate(year, month, 30)
        return 30
    except Exception:
        return 29


def _prior_month(year: int, month: int) -> tuple[int, int]:
    """Return (prior_year, prior_month) for a given Hebrew (year, month).
    Handles the Nisan/Tishrei year-boundary quirk in pyluach:
    pyluach increments the year number at Tishrei, so Nisan stays in
    the same year as the preceding Adar, but Tishrei is in a year
    number ONE HIGHER than the preceding Elul.
    """
    if month == 1:
        return (year, real_adar_month(year))
    if month == 7:
        return (year - 1, 6)  # Elul of prior year
    return (year, month - 1)


def rosh_chodesh_civil_days(year: int, month: int) -> list[date_cls]:
    """Return the 1 or 2 civil dates that are Rosh Chodesh for the
    given Hebrew month.

    If the prior month has 30 days, RC is a 2-day observance (30th of
    prior month + 1st of this month). Otherwise it's a single day
    (1st of this month).
    """
    out: list[date_cls] = []
    prior_year, prior_month = _prior_month(year, month)
    if _month_length(prior_year, prior_month) == 30:
        out.append(PHebrewDate(prior_year, prior_month, 30).to_pydate())
    out.append(PHebrewDate(year, month, 1).to_pydate())
    return sorted(out)


# Gimatria for small ordinals used in compound labels like
# "ה׳ דחנוכה" / "שבת א׳ דר״ח". Kept local because the only valid
# inputs are 1-8 (Chanukah days) and 1-2 (RC positions).
_SMALL_ORDINAL_HE = {
    1: "א׳", 2: "ב׳", 3: "ג׳", 4: "ד׳",
    5: "ה׳", 6: "ו׳", 7: "ז׳", 8: "ח׳",
}


def chol_hamoed_day(
    month: int, day: int, *, diaspora: bool, include_hoshana_rabbah: bool = True,
) -> tuple[str, int] | None:
    """Canonical Chol-HaMoed rule. Returns (chag, 1-based CHM day) or None.

    Diaspora: Pesach CHM = Nisan 17-20, Sukkos CHM = Tishrei 17-20 (+21
    Hoshana Rabbah when ``include_hoshana_rabbah``).
    Israel:   Pesach CHM = Nisan 16-20, Sukkos CHM = Tishrei 16-20 (+21).
    Verified equivalent to the pyluach-festival derivation used by
    day_type across 5779-5812, both modes (audit bench).
    """
    lo = 17 if diaspora else 16
    if month == 1 and lo <= day <= 20:
        return ("פסח", day - lo + 1)
    hi = 21 if include_hoshana_rabbah else 20
    if month == 7 and lo <= day <= hi:
        return ("סוכות", day - lo + 1)
    return None


def is_chol_hamoed(
    d: date_cls, *, diaspora: bool, include_hoshana_rabbah: bool = True,
) -> bool:
    """Civil-date convenience wrapper around ``chol_hamoed_day``."""
    ph = PHebrewDate.from_pydate(d)
    return chol_hamoed_day(
        ph.month, ph.day, diaspora=diaspora,
        include_hoshana_rabbah=include_hoshana_rabbah,
    ) is not None


def vayehi_noam_omitted(shabbos_date: date_cls, *, diaspora: bool) -> bool:
    """On the Motzei Shabbos following ``shabbos_date`` (a Saturday), is
    ויהי נועם / ואתה קדוש omitted?

    True when the coming week cannot muster ששת ימי המעשה, i.e. EITHER:

      (A) a no-melacha Yom Tov (a full Yom Tov, Yom Kippur included)
          falls Sunday-Thursday of the coming week, OR
      (B) any day Sunday-Friday of the coming week is Chol HaMoed.

    Condition (B) is essential: melacha is (largely) forbidden on Chol
    HaMoed, so ויהי נועם is omitted for the whole Pesach/Sukkos
    intermediate week even when the closing full Yom Tov lands on Friday
    or Shabbos -- where (A), which stops at Thursday, would not fire. A
    stand-alone Yom Tov on Friday/Shabbos with NO Chol HaMoed in the week
    does not omit it.

    This is the pure calendar rule. It does NOT handle the case where the
    Motzei Shabbos is itself Erev Yom Tov (Sunday is a full Yom Tov), in
    which one davens Yom Tov Maariv and the whole ויהי נועם framework is
    moot; the caller suppresses that separately via is_no_melacha(sunday).
    (Sunday CHOL HAMOED is not that case -- that is a weekday Maariv.)
    """
    yt_sun_thu = any(
        is_no_melacha(shabbos_date + timedelta(days=k), diaspora=diaspora)
        for k in range(1, 6)  # Sunday(+1) .. Thursday(+5)
    )
    chm_sun_fri = any(
        is_chol_hamoed(shabbos_date + timedelta(days=k), diaspora=diaspora)
        for k in range(1, 7)  # Sunday(+1) .. Friday(+6)
    )
    return yt_sun_thu or chm_sun_fri


@_lru_cache(maxsize=16384)
def _hebrew_date(d: date_cls) -> PHebrewDate:
    """``PHebrewDate.from_pydate(d)``, memoized. The flag rules convert the same
    few hundred dates once per flag, and the lookahead scans years of days.
    pyluach dates are values (nothing here changes one in place), so sharing
    the converted object is safe."""
    return PHebrewDate.from_pydate(d)


def chanukah_day_for_date(d: date_cls) -> int | None:
    """Return the day of Chanukah (1-8) for a civil date, or None if
    the date is outside Chanukah. Handles both Kislev-30-day and
    Kislev-29-day years correctly by counting forward from 25 Kislev.
    """
    ph = _hebrew_date(d)
    # Quick reject: Chanukah spans 25 Kislev (month 9) through ~2-3 Teves.
    if ph.month == 9 and ph.day >= 25:
        return ph.day - 24  # 25→1 .. 30→6
    if ph.month == 10 and 1 <= ph.day <= 3:
        # Day 7/8 depends on whether Kislev has 30 days. Count forward
        # from 25 Kislev to avoid mis-mapping.
        day1 = PHebrewDate(ph.year, 9, 25).to_pydate()
        diff = (d - day1).days
        if 0 <= diff <= 7:
            return diff + 1
    return None


def chanukah_day_label_he(d: date_cls) -> str | None:
    """Return the SF-style Chanukah-day label (e.g. "ה׳ דחנוכה") for
    the given civil date, or None if d is not within Chanukah.
    """
    n = chanukah_day_for_date(d)
    if n is None:
        return None
    return f"{_SMALL_ORDINAL_HE[n]} דחנוכה"


def is_yom_kippur_katan(d: date_cls) -> bool:
    """True iff the KY luach prints 'יום כפור קטן' on ``d``.

    Rule (sourced from the printed Kiryas-Yoel luach, 5786 - verified
    on כז אייר / כט סיון / כט תמוז / כט אב, and the no-tachanun
    Nisan exclusion verified on כט ניסן):

      • Yom Kippur Katan is Erev Rosh Chodesh - the 29th, i.e. the day
        before Rosh-Chodesh-day-1.
      • When that day is Shabbos it is pulled back to the preceding
        Thursday; when it is Friday, to Thursday as well.
      • NOT observed for Rosh Chodesh Tishrei (its Erev is 29 Elul =
        Erev Rosh Hashana, which carries its own label).
      • NOT observed when the preceding (= current) Hebrew month
        doesn't say tachanun:
          – Erev Rosh Chodesh Iyar (29 Nisan): Nisan is an
            all-no-tachanun month (Pesach prep / Pesach / sefirah
            lead-in) - printed KY luach OMITS YKK on כט ניסן,
            confirmed by Yoel.
          – Erev Rosh Chodesh Teves (29 Kislev, or the Thursday it is
            pulled back to): always inside Chanukah, no tachanun and
            no fasting, and it is NOT moved to before Chanukah.
            Confirmed by Yoel (v0.9.1).

    Erev-RC Cheshvan (29 תשרי) is NOT special-cased.

    Lives here, rather than in ``luach_data``, because both the printed
    luach and ``sensor.yidcal_holiday``'s יום כיפור קטן flag read it -
    one rule, one place.
    """
    rc1 = None
    for delta in (1, 2, 3, 4):
        cand = d + timedelta(days=delta)
        pos = rc_day_position_for_date(cand)
        if pos is not None and pos[0] == 1:    # cand = Rosh-Chodesh day-1
            rc1 = cand
            break
    if rc1 is None:
        return False
    ph_rc = PHebrewDate.from_pydate(rc1)
    # Exclude Rosh Chodesh Tishrei (Erev = 29 Elul = Erev Rosh Hashana).
    # Note: pyluach month numbers run Nisan=1 … Elul=6, Tishrei=7 …
    # Adar=12 (Adar II=13 in leap years). ``rc1`` is the FIRST day of
    # the RC; for a 2-day RC it is day 30 of the PRECEDING month, so
    # ``ph_rc.month`` is the ending month - not necessarily the new
    # month. The Tishrei exclusion is unambiguous here because RC
    # Tishrei is always 1 day (Elul is always 29), so ph_rc is
    # always (7, 1) = 1 Tishrei.
    if ph_rc.month == 7 and ph_rc.day == 1:
        return False
    nominal_erev = rc1 - timedelta(days=1)      # the 29th
    # Exclude Erev Rosh Chodesh Iyar (= 29 Nisan): Nisan is an
    # all-no-tachanun month, so the minhag skips YKK there - matches
    # the printed KY luach. The 29th's own Hebrew month is the
    # unambiguous identifier of the ending month (pyluach Nisan=1).
    # Exclude Erev Rosh Chodesh Teves (= 29 Kislev): it always falls
    # in Chanukah, so there is no YKK that month (pyluach Kislev=9).
    try:
        if PHebrewDate.from_pydate(nominal_erev).month in (1, 9):
            return False
    except Exception:
        pass
    wd = nominal_erev.weekday()                 # Mon=0 … Sat=5, Sun=6
    if wd == 5:                                 # Shabbos → Thursday
        actual = nominal_erev - timedelta(days=2)
    elif wd == 4:                               # Friday → Thursday
        actual = nominal_erev - timedelta(days=1)
    else:
        actual = nominal_erev
    return d == actual


def rc_day_position_for_date(d: date_cls) -> tuple[int, int] | None:
    """If ``d`` is a Rosh Chodesh day, return ``(position, total)``
    where ``total`` is the number of days in this RC (1 or 2) and
    ``position`` is the 1-indexed position of ``d`` within those days.

    Returns ``None`` if ``d`` is not a RC day.

    Examples:
      • RC Teves 5786 = (Sat 30 Kislev, Sun 1 Teves) → Sat returns
        (1, 2); Sun returns (2, 2).
      • RC Shvat 5786 = (Mon 1 Shvat) → returns (1, 1).
    """
    ph = _hebrew_date(d)
    # Case A: day 30 of any month — this is ALWAYS day 1 of a 2-day
    # RC for the next Hebrew month.
    if ph.day == 30:
        return (1, 2)
    # Case B: day 1 of any month — could be the only day of a 1-day
    # RC, or day 2 of a 2-day RC. Decide by checking the prior day.
    if ph.day == 1:
        prev = d - timedelta(days=1)
        ph_prev = _hebrew_date(prev)
        if ph_prev.day == 30:
            return (2, 2)
        return (1, 1)
    return None


def shabbos_rc_label_he(saturday: date_cls) -> str:
    """Return the SF-style "Shabbos that is RC" label, with the
    day-position qualifier added only when it's NOT redundant with
    the row's Hebrew date.

      • 1-day RC                            → 'שבת ר״ח'
      • 2-day RC and Shabbos is day 1      → 'שבת א׳ דר״ח'
        (informative — Friday is the regular 29-of-prev-month, RC
        starts tomorrow)
      • 2-day RC and Shabbos is day 2      → 'שבת ר״ח'
        (omitted — Friday is the 30-of-prev-month, already implying
        Saturday is RC day 2; SF prints just "שבת ר״ח" here)

    Falls back to plain 'שבת ר״ח' if ``saturday`` isn't a RC day
    (defensive — caller should only invoke this when the Shabbos
    actually IS RC).
    """
    pos_info = rc_day_position_for_date(saturday)
    if pos_info is None:
        return "שבת ר״ח"
    pos, total = pos_info
    if total == 2 and pos == 1:
        return f"שבת {_SMALL_ORDINAL_HE[pos]} דר״ח"
    return "שבת ר״ח"


def is_yt_without_shehecheyanu(
    d: date_cls,
    *,
    diaspora: bool,
) -> bool:
    """Return True when ``d`` is a Yom Tov day on which Shehecheyanu
    is NOT recited.

    Shehecheyanu is recited on the FIRST occurrence of a Yom Tov in
    the year — so on the 1st (and 2nd) day of each holiday. The
    blessing is NOT repeated on the 7th and 8th days of Pesach,
    because Pesach is considered one continuous Yom Tov whose
    Shehecheyanu was already said on day 1.

    Yom Tov days on which Shehecheyanu IS recited (RH, YK, Sukkos
    1-2, Shmini Atzeret + Simchas Torah, Pesach 1-2, Shavuos 1-2)
    return False here.

    Coverage:
      • 21 Nissan — Shvii Shel Pesach (diaspora AND Israel)
      • 22 Nissan — Acharon Shel Pesach (diaspora only)

    Designed for re-use by both the luach renderer (which displays
    the "א״א שהחיינו" marker on the Erev row) and a future Erev /
    candle-lighting sensor (which can expose this as a boolean
    attribute like ``Shehecheyanu_Tomorrow``).
    """
    ph = PHebrewDate.from_pydate(d)
    if ph.month == 1:  # Nissan
        if ph.day == 21:
            return True
        if ph.day == 22 and diaspora:
            return True
    return False


def mevorchim_shabbos_for_month(target_year: int, target_month: int) -> date_cls | None:
    """Return the Shabbos on which we bench HaChodesh for the given
    Hebrew month, or None for Tishrei (Tishrei is never benched).

    The rule: the Shabbos immediately preceding the FIRST Rosh
    Chodesh date of the month. When that Shabbos coincides with RC
    itself (i.e., RC is on Shabbos), we bench the PREVIOUS Shabbos.
    """
    if target_month == 7:
        return None
    rc_dates = rosh_chodesh_civil_days(target_year, target_month)
    first_rc = rc_dates[0]
    first_wd = first_rc.weekday()  # Mon=0 .. Sun=6
    if first_wd == 5:
        return first_rc - timedelta(days=7)
    days_back = (first_wd - 5) % 7
    return first_rc - timedelta(days=days_back)


def mevorchim_till_rc_span(rc1: date_cls) -> tuple[date_cls, date_cls] | None:
    """For a Rosh Chodesh whose first day is ``rc1``: (Friday before its
    Shabbos Mevorchim, Erev Rosh Chodesh). The molad sensor's
    ``Is_Shabbos_Mevorchim_Till_Rosh_Chodesh`` runs from chatzos of the
    first to tzeis of the second. None for Tishrei (never benched) or when
    ``rc1`` is not a first Rosh Chodesh day.
    """
    pos = rc_day_position_for_date(rc1)
    if pos is None or pos[0] != 1:
        return None
    last = PHebrewDate.from_pydate(rc1 + timedelta(days=pos[1] - 1))
    mev = mevorchim_shabbos_for_month(last.year, last.month)
    if mev is None:
        return None
    return mev - timedelta(days=1), rc1 - timedelta(days=1)


def format_rc_days_he(rc_days_civil: list[date_cls]) -> str:
    """Format the RC weekdays in Mevorchim phrasing (NO parsha labels):
      • Single weekday: 'ר״ח יום ב׳'
      • Two-day RC, both normal weekdays: 'ר״ח יום ב׳ וג׳'
        (drops the redundant second 'יום' — Monroe/KJ convention).
      • Two-day RC involving Friday/Shabbos: 'ר״ח עש״ק ושב״ק'
        (special weekday names kept verbatim).

    For the WITH-parsha variant used in the Mevorchim announcement,
    see ``format_rc_days_with_parshas_he`` — that one labels each RC
    day with its own parsha when the parsha changes mid-RC (e.g.
    'ר״ח שב״ק מקץ ויום א׳ ויגש').
    """
    wd_names = {
        0: "יום ב׳", 1: "יום ג׳", 2: "יום ד׳", 3: "יום ה׳",
        4: "עש״ק",   5: "שב״ק",   6: "יום א׳",
    }
    parts = [wd_names[rd.weekday()] for rd in rc_days_civil]
    # Two-day RC, both 'יום X׳' weekdays → drop second 'יום' for brevity.
    if (
        len(parts) == 2
        and parts[0].startswith("יום ")
        and parts[1].startswith("יום ")
    ):
        # 'יום ב׳' + 'יום ג׳' → 'יום ב׳ וג׳'
        second_letter = parts[1].split(" ", 1)[1]  # 'ג׳'
        return f"ר״ח {parts[0]} ו{second_letter}"
    return "ר״ח " + " ו".join(parts)


def format_rc_days_with_parshas_he(
    rc_days_civil: list[date_cls],
    rc_parshas: list[str],
) -> str:
    """Format the RC weekdays with per-day parsha labels inlined.

    Each entry of ``rc_parshas`` is the parsha label that applies to
    the matching ``rc_days_civil`` entry (the parsha of the upcoming
    Shabbos for that day's week). Consecutive RC days that share the
    same parsha are grouped together using the standard short forms
    from ``format_rc_days_he`` (e.g., 'יום ב׳ וג׳ <parsha>'); when
    the parsha changes mid-RC, each group is rendered with its own
    parsha tail.

    Examples (Teves 5786 / SF convention):
        rc_days = [Sat 2025-12-20, Sun 2025-12-21]
        rc_parshas = ['מקץ', 'ויגש']
        → 'ר״ח שב״ק מקץ ויום א׳ ויגש'

        rc_days = [Wed, Thu]   (Cheshvan-style)
        rc_parshas = ['נח', 'נח']
        → 'ר״ח יום ד׳ וה׳ נח'

        rc_days = [Mon]
        rc_parshas = ['בא']
        → 'ר״ח יום ב׳ בא'
    """
    assert len(rc_days_civil) == len(rc_parshas)
    if not rc_days_civil:
        return "ר״ח"

    wd_names = {
        0: "יום ב׳", 1: "יום ג׳", 2: "יום ד׳", 3: "יום ה׳",
        4: "עש״ק",   5: "שב״ק",   6: "יום א׳",
    }

    # Group consecutive RC days that share the same parsha label.
    groups: list[tuple[list[date_cls], str]] = []
    for rd, ps in zip(rc_days_civil, rc_parshas):
        if groups and groups[-1][1] == ps:
            groups[-1][0].append(rd)
        else:
            groups.append(([rd], ps))

    def _render_group(days: list[date_cls], parsha: str) -> str:
        names = [wd_names[d.weekday()] for d in days]
        if (
            len(names) == 2
            and names[0].startswith("יום ")
            and names[1].startswith("יום ")
        ):
            # 'יום ב׳' + 'יום ג׳' → 'יום ב׳ וג׳'
            second_letter = names[1].split(" ", 1)[1]
            wd_part = f"{names[0]} ו{second_letter}"
        else:
            wd_part = " ו".join(names)
        if parsha:
            return f"{wd_part} {parsha}"
        return wd_part

    rendered = [_render_group(days, ps) for days, ps in groups]
    # Join groups: first group has "ר״ח " prefix; subsequent groups
    # get a "ו" (vav) prefix on the first character of the group's
    # weekday portion (matching SF: "...שב״ק מקץ ויום א׳ ויגש").
    out = "ר״ח " + rendered[0]
    for r in rendered[1:]:
        out += " ו" + r
    return out


# ────────────────────────────────────────────────────────────────────────
# Molad short-form formatter
# ────────────────────────────────────────────────────────────────────────

def parsha_current_for_date(
    civil: date_cls,
    *,
    diaspora: bool,
    metzora_display: str = "metzora",
) -> str:
    """Return the parsha "currently in effect" for the week containing
    ``civil`` — i.e., the parsha that will be read on the upcoming
    Shabbos (or that day's parsha if ``civil`` IS Shabbos).

    When the upcoming Shabbos falls on a chag (e.g., Shavuos or Yom Tov
    of Pesach in diaspora), ``parsha_name`` returns the empty string;
    in that case we walk backwards a week at a time, up to 6 weeks, to
    find the most recent Shabbos that DID have a parsha reading. That
    parsha is what's "currently in effect" in the weekly reading cycle.

    Returns the empty string when no parsha can be resolved within the
    look-back window (extremely unlikely in practice).
    """
    if civil.weekday() == 5:
        shabbos = civil
    else:
        days_ahead = (5 - civil.weekday()) % 7
        shabbos = civil + timedelta(days=days_ahead)
    probe = shabbos
    # Safety cap at 6 weeks back (Pesach + Shavuos has at most 1-2
    # consecutive parsha-less Shabbosos, so 6 is generous).
    for _ in range(6):
        try:
            p = parsha_name(
                probe, diaspora=diaspora, metzora_display=metzora_display,
            )
        except Exception:
            p = ""
        if p:
            return p
        probe = probe - timedelta(days=7)
    return ""


def parsha_for_mevorchim_rc_day_he(
    rc_day: date_cls,
    *,
    diaspora: bool,
    metzora_display: str = "metzora",
) -> str:
    """Return the parsha label for an RC day in the SF Mevorchim line,
    applying the chag-week disambiguation rule (matches the convention
    used by ``ParshaSensor`` for weekly parsha display):

    1. If the upcoming Shabbos for ``rc_day``'s week IS a parsha
       Shabbos, return that parsha (no suffix).
    2. Otherwise, if the week contains at least one regular weekday
       Mon/Thu (= a day that falls BEFORE Yom Tov starts), scan
       FORWARD for the next Shabbos with a parsha and return it with
       the SF ``א׳`` marker (e.g. ``"נשא א׳"``). The marker indicates
       "this parsha's first Mon/Thu krias has happened, but its
       Shabbos kriah has not — because Shabbos itself is YT".
    3. Otherwise, fall back to ``parsha_current_for_date`` (which
       walks back to the most recent parsha Shabbos) so callers
       always receive a non-empty string when at all possible.

    Concrete example (5786 Sivan):
      RC Sivan = Sun May 17, 2026. The week's Shabbos (May 23) is
      Shavuos day 2 — no parsha. But Mon May 18 and Thu May 21 fall
      before Shavuos starts (Fri May 22 night), so their Mon/Thu
      kriah uses נשא (the next parsha-bearing Shabbos's parsha, Sat
      May 30). This function returns ``"נשא א׳"``.
    """

    # Find the upcoming Shabbos (or rc_day itself if it's Shabbos)
    if rc_day.weekday() == 5:
        shabbos = rc_day
    else:
        days_ahead = (5 - rc_day.weekday()) % 7
        shabbos = rc_day + timedelta(days=days_ahead)

    # Direct hit: that Shabbos has a parsha
    try:
        direct = parsha_name(
            shabbos, diaspora=diaspora, metzora_display=metzora_display,
        )
    except Exception:
        direct = ""
    if direct:
        return direct

    # No parsha on that Shabbos. Are there regular Mon/Thu days in
    # that week? Week = Sunday-through-Friday before ``shabbos`` (we
    # already know Shabbos itself has no krias parsha).
    week_start = shabbos - timedelta(days=6)
    has_regular_mon_thu = False
    for i in range(6):  # Sun=0 .. Fri=5
        d = week_start + timedelta(days=i)
        if d.weekday() not in (0, 3):  # Mon=0, Thu=3
            continue
        try:
            is_yt = _cached_is_yom_tov(d, diaspora)
        except Exception:
            is_yt = False
        if is_yt:
            continue
        has_regular_mon_thu = True
        break

    if has_regular_mon_thu:
        # Forward-scan up to 6 weeks for the next Shabbos with a
        # parsha and tag it with the SF ``א׳`` marker.
        probe = shabbos + timedelta(days=7)
        for _ in range(6):
            try:
                p = parsha_name(
                    probe, diaspora=diaspora, metzora_display=metzora_display,
                )
            except Exception:
                p = ""
            if p:
                return f"{p} א׳"
            probe += timedelta(days=7)

    # Fallback: existing walk-back behavior. Used when there's no
    # weekday krias to "carry" the next parsha forward (rare).
    return parsha_current_for_date(
        rc_day, diaspora=diaspora, metzora_display=metzora_display,
    )


# ────────────────────────────────────────────────────────────────────────
# Molad / Tekufah time-of-day bucketing
# ────────────────────────────────────────────────────────────────────────
# (formerly tod_buckets.py — folded in here, next to its only consumer)
#
# Time-of-day bucketing for the Molad and the Tekufos — ONE source of truth,
# shared by sensor.yidcal_molad, the Shabbos-Mevorchim calendar, and every
# generated luach.
#
# WHY THIS MODULE EXISTS
# ----------------------
# The rule used to live in two places that disagreed with each other and
# with the printed luachs:
#
#   * sensor.py::_molad_tod_key_jerusalem — AM edges at 6:00/9:00, and a PM
#     branch that compared the LOCAL-clock molad against a JERUSALEM tzeis
#     instant. Because get_actual_molad returns the announcement digits on
#     the OBSERVER's clock, that mixed two frames: Shabbos 2:09 PM in New
#     York is 18:09 UTC while Jerusalem tzeis is 17:50 UTC, so the Tammuz
#     5784 molad was announced as "מוצאי שב״ק" in the middle of Shabbos
#     afternoon. Scored 9/13 against the Kiryas Joel 5784 luach it mirrors.
#   * halacha_events.format_molad_short(style="sf") — a separate table with
#     edges at 5/10/12/19/21.
#
# Both are replaced by the table below, verified against the print:
#
#   * Kiryas Joel 5784 .......... 13/13 molad announcements (Yiddish)
#   * South Fallsburg 5781–5787 . 40/41 molad lines (Hebrew)
#
# The lone miss is 5781 Kislev, where the sheet sets the word as "אחצ״ה" —
# the letters of אחה״צ transposed. The two luachs agree on every edge.
#
# THE INPUT IS THE ANNOUNCED DIGITS, NOT A CONVERTED TIME
# -------------------------------------------------------
# ``YidCalHelper.get_actual_molad`` returns pyluach's announcement digits
# stamped on the molad's civil date, shifted +1h when the observer's zone is
# on DST, tagged with the observer's tz. That is exactly what both luachs
# typeset. Do NOT convert to Jerusalem before calling ``classify``.
#
# ZMANIM ARE THE CALLER'S JOB
# ---------------------------
# ``classify`` takes ``plag``/``tzeis`` rather than a GeoLocation, so this
# module stays pure and halacha_events' "no zmanim imports" rule holds.
# Callers pass the OBSERVER's own local zmanim for the moment's civil date,
# which makes the rule correct at any location — there is no diaspora/Israel
# branch here, and there should not be one: is_in_israel is a halachic
# observance flag, not a clock selector.

#: (night|dawn, dawn|morning, morning|late_morning), as clock hours.
#: These are NOT chatzos: KJ 5784 prints the Iyar molad of 12:41 as
#: נאכמיטאג although chatzos that day is 12:53.
MOLAD_EDGES = (3, 5, 11)

#: Tekufos use an earlier late-morning edge: the SF sheet prints 10:00 as
#: לפה״צ where a molad at 10:43/10:44 is בבוקר. That edge is pinned rather
#: than guessed — the tekufah clock is quantised to a 1:30 grid (16
#: reachable values), 08:30 prints בבוקר, 10:00 prints לפה״צ, and 09:00
#: never occurs, so 9 and 10 are behaviourally identical forever.
#: The dawn/morning edges are reused from MOLAD_EDGES: they sit inside the
#: bracket the tekufah data establishes (01:00 night → 04:00 dawn → 07:00
#: morning). The two grid slots with no printed reading are 02:30 and
#: 04:30; if a sheet ever disagrees there, those are the ones to check.
TEKUFAH_EDGES = (3, 5, 10)


def classify_molad_tod(
    dt_local: datetime,
    *,
    plag: datetime,
    tzeis: datetime,
    edges: tuple[int, int, int] = MOLAD_EDGES,
) -> str:
    """Return the time-of-day bucket key for ``dt_local``.

    ``plag``  — plag hamincha GR״A for dt_local's civil date.
    ``tzeis`` — tzeis R״ת (sunset + 72) for dt_local's civil date.
    Both must be in the same clock as ``dt_local``.

    Daytime edges are clock hours; the afternoon/evening and evening/night
    boundaries are zmanim, because that is where the halachic day turns.

    Three molados within two minutes of each other on the clock, two
    different printed words — which is what pins the plag boundary:

        5781 Shevat  5:35 PM mid-Jan   plag 3:45 PM  → לפנות ערב
        5785 Teves   5:33 PM late-Dec  plag 3:25 PM  → לפנות ערב
        5786 Nissan  5:34 PM mid-Mar   plag 5:52 PM  → אחה״צ

    And the pair that pins the tzeis boundary to the minute:

        5784 Cheshvan Sat 7:33 PM, motzaei ש״ק 7:32 → מוצש״ק
        5781 Nissan   Sat 7:03 PM, motzaei ש״ק 7:16 → still Shabbos
    """
    dawn_h, morning_h, late_morning_h = edges
    hour = dt_local.hour
    weekday = dt_local.weekday()          # Mon=0 … Fri=4, Sat=5, Sun=6

    # Pre-dawn. Sunday pre-dawn is still the night of the Shabbos that has
    # just ended, and both luachs label it מוצש״ק rather than by the hour.
    if hour < morning_h:
        if weekday == 6:
            return _TOD_MOTZASH
        return _TOD_NIGHT_ENTERING if hour < dawn_h else _TOD_DAWN

    if hour < late_morning_h:
        return _TOD_MORNING
    if hour < 12:
        return _TOD_LATE_MORNING

    if dt_local < plag:
        return _TOD_AFTERNOON
    if dt_local < tzeis:
        return _TOD_EVENING
    if weekday == 5:
        return _TOD_MOTZASH
    if weekday == 4:
        return _TOD_FRIDAY_NIGHT
    return _TOD_NIGHT


# Wording for each time-of-day bucket, per luach convention. The BUCKET is
# decided once, in classify() above; only the words differ here.
#
# "sf"     — South Fallsburg yearly sheet. Verified 40/41 across 5781-5787.
# "monroe" — Monroe/KJ multi-page luach. The KJ luach announces the molad
#            in Yiddish only, so the Hebrew wording below is unchanged from
#            what YidCal already shipped; what changed is the BUCKET it is
#            selected by, which is now the printed-verified one.
_MOLAD_TOD_WORDS = {
    "sf": {
        _TOD_DAWN:         "באשמורת הבוקר",
        _TOD_MORNING:      "בבוקר",
        _TOD_LATE_MORNING: "לפה״צ",
        _TOD_AFTERNOON:    "אחה״צ",
        _TOD_EVENING:      "לפנות ערב",
    },
    "monroe": {
        _TOD_DAWN:         "באשה״ב",
        _TOD_MORNING:      "בבוקר",
        _TOD_LATE_MORNING: "קודה״צ",
        _TOD_AFTERNOON:    "אחה״צ",
        _TOD_EVENING:      "בערב",
    },
}

_ENG_TO_HE_DAY = {
    "Sunday": "א׳", "Monday": "ב׳", "Tuesday": "ג׳", "Wednesday": "ד׳",
    "Thursday": "ה׳", "Friday": "עש״ק", "Shabbos": "שב״ק", "Saturday": "שב״ק",
}
_NEXT_ENG_DAY = {
    "Sunday": "Monday", "Monday": "Tuesday", "Tuesday": "Wednesday",
    "Wednesday": "Thursday", "Thursday": "Friday",
    "Friday": "Saturday", "Saturday": "Sunday", "Shabbos": "Sunday",
}


def chalakim_phrase_he(parts: int) -> str:
    """The ``ו<n> חלקים`` clause, spelled the way the luachs spell it.

    Chalakim always land in 0-17 (the molad interval advances by exactly
    one chelek a month, and 18 chalakim = 1 minute), so every year contains
    both special cases:

        0  → omitted entirely     (SF 5786 Elul  "בשעה 9:15 בבוקר")
        1  → "וחלק אחד"           (SF 5781/5784/5787 — three sightings)
        6  → "וששה חלקים"         (SF 5783 header; masculine, agreeing
                                   with חלקים. 5787 sets "ושש", which is
                                   the feminine form and the outlier.)
    """
    if not parts:
        return ""
    if parts == 1:
        return " וחלק אחד"
    if parts == 6:
        return " וששה חלקים"
    return f" ו{int_to_hebrew_letters(parts)} חלקים"


def format_molad_short(
    m,
    *,
    diaspora: bool = True,
    metzora_display: str = "metzora",
    style: str = "monroe",
    plag: datetime | None = None,
    tzeis: datetime | None = None,
) -> str:
    """Format a Molad object (from yidcal_lib.helper.Molad) in Hebrew.

    ``plag`` / ``tzeis`` are the OBSERVER's plag hamincha GR״A and tzeis
    R״ת for the molad's civil date, in the molad's own clock. They decide
    the afternoon → evening → night boundaries; see classify_molad_tod. When
    omitted the function falls back to a fixed 12:00/19:00/21:00 split so
    that callers which have not been threaded through yet still produce
    something sane, but every in-tree caller now passes them.

    Day-label forms, both printed-verified:

        אור ליום <day>   — night belonging to <day> (pre-3 AM: the current
                           civil day; after tzeis: the next one)
        ליל ש״ק          — the same, when that day is Shabbos  (SF only)
        מוצש״ק <parsha>  — after Shabbos ends, incl. Sunday pre-dawn
        יום <day> … <tod>
    """
    civil_day = getattr(m, "day", "")
    h12 = getattr(m, "hours", 0)
    mi = getattr(m, "minutes", 0)
    ampm = str(getattr(m, "am_or_pm", "am")).lower()
    parts = getattr(m, "chalakim", 0)
    civil = getattr(m, "date", None)
    dt_local = getattr(m, "dt", None)

    h24 = (0 if h12 == 12 else h12) if ampm == "am" else (12 if h12 == 12 else h12 + 12)

    chal_phrase = chalakim_phrase_he(parts)
    if style == "sf":
        time_phrase = f"בשעה {h12}:{mi:02d}{chal_phrase}"
    else:
        time_phrase = f"{h12}:{mi:02d}{chal_phrase}"

    def _lookup_parsha(d):
        if d is None:
            return ""
        try:
            return parsha_current_for_date(
                d, diaspora=diaspora, metzora_display=metzora_display,
            ) or ""
        except Exception:
            return ""

    # ── Bucket ─────────────────────────────────────────────────────────
    if dt_local is not None and plag is not None and tzeis is not None:
        key = classify_molad_tod(dt_local, plag=plag, tzeis=tzeis)
    else:
        # Zmanim-free fallback (see docstring).
        if h24 < 5:
            key = (_TOD_MOTZASH if civil_day == "Sunday"
                   else (_TOD_NIGHT_ENTERING if h24 < 3 else _TOD_DAWN))
        elif h24 < 11:
            key = _TOD_MORNING
        elif h24 < 12:
            key = _TOD_LATE_MORNING
        elif h24 < 19:
            key = _TOD_AFTERNOON
        elif h24 < 21:
            key = _TOD_EVENING
        elif civil_day in ("Shabbos", "Saturday"):
            key = _TOD_MOTZASH
        elif civil_day == "Friday":
            key = _TOD_FRIDAY_NIGHT
        else:
            key = _TOD_NIGHT

    # ── Render ─────────────────────────────────────────────────────────
    if style == "weekly":
        # The KY WEEKLY card announces the molad in Yiddish and names
        # no parsha: '<day> <time-of-day>, <M> מינוט און <P>
        # חלקים נאך <H>'. Day, time-of-day and the clock
        # phrase all come from molad_text, so the card and
        # sensor.yidcal_molad cannot drift apart.
        #
        # One deliberate divergence: a pre-3 AM molad takes פארטאגס
        # here rather than molad_text's ביינאכט. The printed
        # תשפ״ז booklet sets 'מאנטאג פארטאגס ... 1' for the Adar II
        # molad (and 'דאנערשטאג פארטאגס' for Iyar, which is
        # already DAWN), contradicting the KJ 5784 reading noted at the
        # TOD_NIGHT_ENTERING label. The override lives HERE and not in
        # that shared label so the molad sensor is untouched.
        #
        # The CIVIL day is kept in both cases — a 1:23 AM Monday molad
        # is 'מאנטאג', not 'זונטאג' — matching molad_text's own
        # convention and the printed booklet.
        if key == _TOD_MOTZASH:
            # The day name already carries it: no time-of-day word, and
            # the gershayim form the luach uses everywhere else (rather
            # than molad_text's straight-quote spelling).
            _head = "מוצש״ק"
        else:
            _tod_y = (
                "פארטאגס" if key == _TOD_NIGHT_ENTERING
                else _mt_tod_label(key, "yiddish")
            )
            _head = f"{_mt_day_label(civil_day, 'yiddish')} {_tod_y}".strip()
        return f"{_head}, " + _mt_time_phrase(
            hours=h12, minutes=mi, chalakim=parts, language="yiddish",
        )

    if key == _TOD_MOTZASH:
        # Sunday pre-dawn is still the Shabbos that just ended, so look the
        # parsha up on the Saturday; a Shabbos-evening molad is already on
        # that Saturday's civil date.
        ref = (civil - timedelta(days=1)) if (civil and civil_day == "Sunday") else civil
        parsha = _lookup_parsha(ref)
        return f"מוצש״ק{f' {parsha}' if parsha else ''} {time_phrase}"

    parsha = _lookup_parsha(civil)
    parsha_phrase = f" {parsha}" if parsha else ""

    if key in (_TOD_NIGHT_ENTERING, _TOD_NIGHT, _TOD_FRIDAY_NIGHT):
        # NIGHT_ENTERING anchors on the current civil day, the other two on
        # the next one.
        eng = (civil_day if key == _TOD_NIGHT_ENTERING
               else _NEXT_ENG_DAY.get(civil_day, civil_day))
        day_he = _ENG_TO_HE_DAY.get(eng, "")
        # SF writes ליל ש״ק rather than אור ליום שב״ק (5781 Av 10:59 PM,
        # 5783 Teves tekufah, 5787 header). Monroe keeps the long form.
        if style == "sf" and day_he == "שב״ק":
            return f"ליל ש״ק{parsha_phrase} {time_phrase}"
        return f"אור ליום {day_he}{parsha_phrase} {time_phrase}"

    tod = _MOLAD_TOD_WORDS[style if style in _MOLAD_TOD_WORDS else "monroe"][key]
    day_he = _ENG_TO_HE_DAY.get(civil_day, "")
    if style == "sf":
        return f"יום {day_he}{parsha_phrase} {time_phrase} {tod}"
    return f"יום {day_he}{parsha_phrase} {tod} {time_phrase}"


# ────────────────────────────────────────────────────────────────────────
# Tekufos (תקופות) — solar-quarter dates
# ────────────────────────────────────────────────────────────────────────
# Tekufas Shmuel: each tekufah = 91 days 7.5 hours after the previous.
# The cycle is anchored to a known epoch and projected forward/back.

# Standard Shmuel anchor: Tekufas Tishrei 5786 = Oct 7 2025 09:00 EST
# (Standard Time, not DST) = 14:00 UTC.
# Validated against the printed Kiryas Joel luach 5786.
_TEKUFAS_TISHREI_5786_UTC = datetime(2025, 10, 7, 14, 0, tzinfo=ZoneInfo("UTC"))

# Length of one tekufah (one solar quarter).
_PERIOD = timedelta(days=91, hours=7, minutes=30)

# Names of the four tekufos in Tishrei-year order.
_TEKUFAH_NAMES = ("תשרי", "טבת", "ניסן", "תמוז")


@dataclass(frozen=True)
class TekufahEntry:
    """One computed Tekufah occurrence."""
    name: str                # 'תשרי' / 'טבת' / 'ניסן' / 'תמוז'
    hebrew_year: int         # The Hebrew year this Tekufah belongs to
    dt_utc: datetime         # Aware UTC datetime of the moment
    dt_local: datetime       # Aware datetime in the requested timezone

    @property
    def label_he(self) -> str:
        """Full Hebrew label, e.g. 'תקופת ניסן'."""
        return f"תקופת {self.name}"

    @property
    def dt_announce(self) -> datetime:
        """The clock reading the luachs print — naive, STANDARD time.

        The cycle advances 7½ hours at a time, so every tekufah lands
        on a 1:30 grid anchored on the standard-time epoch below, and
        the printed luachs quote the standard-clock reading all year
        round. Rendering the instant on a DST-aware clock puts the
        three warm-season tekufos an hour late and OFF that grid: the
        printed KJ תשפ״ז sheet sets תקופת ניסן (11:00 UTC) at 6:00,
        where the same instant reads 7:00 on an EDT clock — and 7:00
        is not a reachable value. Confirmed in both directions against
        תשפ״ז: ניסן prints 6:00 (DST, shifted) and טבת prints 10:30
        (standard, unshifted).

        ``dt_local`` stays the true instant and remains what dates,
        weekdays and ordering are taken from. The two can never fall
        on different civil days: that would need a local time of
        00:00-00:59, which requires a standard reading of 23:00-23:59,
        and the grid skips from 22:30 to 00:00.
        """
        return (
            self.dt_local - (self.dt_local.dst() or timedelta(0))
        ).replace(tzinfo=None)


def _tekufas_tishrei_utc(hebrew_year: int) -> datetime:
    """Return the UTC datetime of Tekufas Tishrei for the given
    Hebrew year. Computed by projecting from the 5786 anchor:
    each Hebrew year contains four tekufos, so the next Tishrei
    is 4 periods later (91d 7.5h × 4 = 365.25 days, the Julian year).
    """
    delta_years = hebrew_year - 5786
    return _TEKUFAS_TISHREI_5786_UTC + (4 * delta_years) * _PERIOD


def compute_tekufos_for_hebrew_year(
    hebrew_year: int,
    *,
    tz: ZoneInfo,
) -> list[TekufahEntry]:
    """Return all four Tekufos belonging to ``hebrew_year``, in
    chronological order: Tishrei, Teves, Nisan, Tammuz.

    All four are anchored to Tishrei of the given year (pyluach's
    standard year-numbering convention).
    """
    tishrei_utc = _tekufas_tishrei_utc(hebrew_year)
    out: list[TekufahEntry] = []
    for i, name in enumerate(_TEKUFAH_NAMES):
        utc = tishrei_utc + i * _PERIOD
        out.append(TekufahEntry(
            name=name,
            hebrew_year=hebrew_year,
            dt_utc=utc,
            dt_local=utc.astimezone(tz),
        ))
    return out


def compute_tekufos_in_range(
    *,
    start: date_cls,
    end: date_cls,
    tz: ZoneInfo,
) -> list[TekufahEntry]:
    """Return all Tekufah occurrences whose LOCAL date falls within
    ``[start, end]``. Walks the surrounding Hebrew years generously
    so events near the year-boundary aren't missed.
    """
    start_hy = PHebrewDate.from_pydate(start).year
    end_hy = PHebrewDate.from_pydate(end).year
    out: list[TekufahEntry] = []
    for hy in range(start_hy - 1, end_hy + 2):
        for tk in compute_tekufos_for_hebrew_year(hy, tz=tz):
            if start <= tk.dt_local.date() <= end:
                out.append(tk)
    out.sort(key=lambda t: t.dt_local)
    return out


def format_tekufah_time(dt_local: datetime) -> str:
    """Format a Tekufah's local time in the printed-luach convention:
    'H:MM <tod>' where ``tod`` is one of five MSM-matching labels.

    Time-of-day mapping (matches MSM / KJ printed luach convention):
      • 05:00 – 11:59 → בבוקר   (morning)
      • 12:00 – 16:59 → אחה״צ   (afternoon)
      • 17:00 – 20:59 → בערב    (evening, around/after sunset)
      • 21:00 – 23:59 → בלילה   (late night, post-shkia full dark)
      • 00:00 – 04:59 → באשה״ב  (pre-dawn, אשמורת הבוקר)
    """
    h = dt_local.hour
    mi = dt_local.minute
    h12 = h % 12 or 12
    if 5 <= h <= 11:
        tod = "בבוקר"
    elif 12 <= h <= 16:
        tod = "אחה״צ"
    elif 17 <= h <= 20:
        tod = "בערב"
    elif 21 <= h <= 23:
        tod = "בלילה"
    else:  # 0 <= h <= 4
        tod = "באשה״ב"
    return f"{h12}:{mi:02d} {tod}"


# ────────────────────────────────────────────────────────────────────────
# Behab (ב"ה"ב) — Mon/Thu/Mon fast cycle
# ────────────────────────────────────────────────────────────────────────

# Season identifiers; both follow the same rule shape, only the Hebrew
# month differs:
#   'cheshvan' → after Sukkos (Hebrew month 8)
#   'iyar'     → after Pesach (Hebrew month 2)
BEHAB_SEASON_TO_MONTH = {"cheshvan": 8, "iyar": 2}


@dataclass(frozen=True)
class BehabCycle:
    """One year's Behab cycle in a given season."""
    season: str                       # 'cheshvan' or 'iyar'
    hebrew_year: int                  # Hebrew year of the announcement
    mevorchim_shabbos: date_cls       # Shabbos of 'מברכים בה"ב'
    fast_mon_1: date_cls              # תענית שני קמא
    fast_thu: date_cls                # תענית חמישי
    fast_mon_2: date_cls              # תענית שני תנינא

    @property
    def fasts(self) -> tuple[date_cls, date_cls, date_cls]:
        """Three fast days in chronological order."""
        return (self.fast_mon_1, self.fast_thu, self.fast_mon_2)

    @property
    def fast_labels_he(self) -> tuple[str, str, str]:
        """Hebrew labels for the three fasts."""
        return ("תענית שני קמא", "תענית חמישי", "תענית שני תנינא")


def compute_behab_cycle(hebrew_year: int, season: str) -> BehabCycle:
    """Compute the Behab cycle for a single Hebrew year × season.

    Rule (matches KJ luach 5786 and standard Ashkenazi luach convention):
      1. ``מברכים בה"ב`` is announced on the FIRST Shabbos of the month
         that is NOT itself a Rosh Chodesh date.
      2. The three fasts fall +2, +5, +9 days after that Shabbos.
    """
    if season not in BEHAB_SEASON_TO_MONTH:
        raise ValueError(f"Unknown Behab season: {season!r}")
    month = BEHAB_SEASON_TO_MONTH[season]

    rc_dates = set(rosh_chodesh_civil_days(hebrew_year, month))
    first_of_month = PHebrewDate(hebrew_year, month, 1).to_pydate()

    days_to_sat = (5 - first_of_month.weekday()) % 7
    saturday = first_of_month + timedelta(days=days_to_sat)
    while saturday in rc_dates:
        saturday += timedelta(days=7)

    return BehabCycle(
        season=season,
        hebrew_year=hebrew_year,
        mevorchim_shabbos=saturday,
        fast_mon_1=saturday + timedelta(days=2),
        fast_thu=saturday + timedelta(days=5),
        fast_mon_2=saturday + timedelta(days=9),
    )


def compute_behab_in_range(
    *,
    start: date_cls,
    end: date_cls,
) -> list[BehabCycle]:
    """Return all Behab cycles whose Mevorchim Shabbos falls in
    ``[start, end]``. Walks the surrounding Hebrew years generously.
    """
    start_hy = PHebrewDate.from_pydate(start).year
    end_hy = PHebrewDate.from_pydate(end).year
    out: list[BehabCycle] = []
    for hy in range(start_hy - 1, end_hy + 2):
        for season in ("cheshvan", "iyar"):
            try:
                cyc = compute_behab_cycle(hy, season)
            except Exception:
                continue
            if start <= cyc.mevorchim_shabbos <= end:
                out.append(cyc)
    out.sort(key=lambda c: c.mevorchim_shabbos)
    return out


# ────────────────────────────────────────────────────────────────────────
# Fast date resolution (including נדחה push)
# ────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class FastDay:
    """One occurrence of a fast day."""
    kind: str                  # '17_tammuz' / 'tisha_bav' / 'asara_btevet' / ...
    label_he: str              # 'שבעה עשר בתמוז' / 'תשעה באב' / ...
    nominal_date: date_cls     # Hebrew-calendar nominal date
    actual_date: date_cls      # After נדחה adjustment (push from Shabbos)
    is_nidcheh: bool           # True if nominal_date was Shabbos


# ────────────────────────────────────────────────────────────────────────
# Canonical calendar-rule helpers — THE single source of truth for rules
# that used to be copy-pasted across sensor files (leap-year check, real
# Adar selection, observed/nidcheh fast dates, Purim dates). Sensors must
# import these instead of re-deriving:
#
#     from .yidcal_lib import halacha_events as he
#     he.tisha_bav_observed(hyear), he.real_adar_month(hyear), ...
# ────────────────────────────────────────────────────────────────────────



# ────────────────────────────────────────────────────────────────────────
# Flag timing — single source. A flag listed here is the days it belongs to
# (a date-only rule) plus ONE shape. The holiday sensor turns it on while
# now is inside that shape's window for a day the rule accepts, and
# publishes that same window, so the flag, its Window_Start/Window_End and
# its calendar event cannot disagree. Change a flag's timing here and all
# three move together. (Aggregate flags are derived from their members.)
#
# A shape is (start, end), each an (edge, day offset) from the flag's day:
#   alos     alos, floored
#   candles  shkia minus the candle-lighting offset, half-up
#   tzeis    shkia plus the havdalah offset, ceiled
#   shkia    shkia, floored
#   chatzos  chatzos hayom, half-up
#   alos_hu  alos, half-up (the Erev / Motzei flags' rounding)
#   0200     02:00 local on that day
# (zman_compute.flag_window does the arithmetic.)
#
# FLAG_SPECS: name -> (rule, shape). rule(day, diaspora) -> bool says whether
# the flag belongs to that civil day; shape is a FLAG_SHAPES name, or a
# function (day, diaspora) -> name when the day or the mode changes the edges.
# ────────────────────────────────────────────────────────────────────────
FLAG_SHAPES: dict[str, tuple[tuple[str, int], tuple[str, int]]] = {
    "havdalah_havdalah": (("tzeis", -1), ("tzeis", 0)),
    "havdalah_candle":   (("tzeis", -1), ("candles", 0)),
    "candle_havdalah":   (("candles", -1), ("tzeis", 0)),
    "candle_both":       (("candles", -1), ("tzeis", 1)),
    "havdalah_both":     (("tzeis", -1), ("tzeis", 1)),
    "alos_havdalah":     (("alos", 0), ("tzeis", 0)),
    "alos_candle":       (("alos", 0), ("candles", 0)),
    "havdalah_alos":     (("tzeis", -1), ("alos", 0)),
    "alos_shkia":        (("alos", 0), ("shkia", 0)),
    "shkia_havdalah":    (("shkia", -1), ("tzeis", 0)),
    "chatzos_shkia":     (("chatzos", 0), ("shkia", 0)),
    "alos_hu_candle":    (("alos_hu", 0), ("candles", 0)),
    "alos_hu_havdalah":  (("alos_hu", 0), ("tzeis", 0)),
    "havdalah_0200":     (("tzeis", -1), ("0200", 0)),
    "havdalah_alos_hu":  (("tzeis", -1), ("alos_hu", 0)),
}


def _month_day(d: date_cls) -> tuple[int, int]:
    h = _hebrew_date(d)
    return h.month, h.day


def _is_rosh_chodesh(d: date_cls) -> bool:
    """Day 30 or day 1 of a month, except 1 Tishrei (Rosh Hashanah)."""
    month, day = _month_day(d)
    return day in (1, 30) and (month, day) != (7, 1)


def _first_day_shape(d: date_cls, diaspora: bool = True) -> str:
    """First day of Pesach / Shavuos: from candle-lighting, but from Tzeis when
    it begins Motzei Shabbos (no candle-lighting before it on Shabbos)."""
    if (d - timedelta(days=1)).weekday() == 5:
        return "havdalah_havdalah"
    return "candle_havdalah"


def _pair_shape(d: date_cls, diaspora: bool) -> str:
    """א׳ וב׳ pair: both days in the diaspora; in Israel only the first day."""
    first = _first_day_shape(d, diaspora)
    if not diaspora:
        return first
    return "havdalah_both" if first == "havdalah_havdalah" else "candle_both"


def _erev_or_friday_before(d: date_cls, month: int, erev_day: int) -> bool:
    """ערב פסח (14 Nisan) / ערב שבועות (5 Sivan): the Erev day itself, except when
    it falls on Shabbos. Then the Erev flag is on the Friday before only (until
    candle-lighting); that Shabbos has its own flag (שבת ערב פסח / שבת ערב שבועות),
    and the Full Display shows the Erev all Shabbos."""
    h = _hebrew_date(d)
    if h.month != month:
        return False
    erev_is_shabbos = PHebrewDate(h.year, month, erev_day).to_pydate().weekday() == 5
    return h.day == (erev_day - 1 if erev_is_shabbos else erev_day)


def _chol_hamoed_day(d: date_cls, diaspora: bool, month: int) -> int:
    """1-based day of Chol HaMoed (diaspora 17–20, Israel 16–20), else 0."""
    h = _hebrew_date(d)
    first = 17 if diaspora else 16
    return h.day - first + 1 if h.month == month and first <= h.day <= 20 else 0


def _chm_pesach_shape(d: date_cls, diaspora: bool) -> str:
    """Chol HaMoed Pesach as a whole: in the diaspora its last day (20 Nisan)
    ends at candle-lighting; in Israel it has run to Tzeis."""
    return "havdalah_candle" if diaspora and _month_day(d) == (1, 20) else "havdalah_havdalah"


def _real_adar_day(d: date_cls) -> int:
    """Day of month when ``d`` is in Purim's Adar (Adar II in a leap year), else 0."""
    h = _hebrew_date(d)
    return h.day if h.month == real_adar_month(h.year) else 0


def _purim_katan_day(d: date_cls) -> int:
    """Day of month when ``d`` is in Adar I of a leap year, else 0."""
    h = _hebrew_date(d)
    return h.day if h.month == 12 and is_leap_hebrew_year(h.year) else 0


def _purim_shape(d: date_cls, diaspora: bool) -> str:
    """Purim / Purim Katan end at Tzeis, but at candle-lighting on a Friday."""
    return "havdalah_candle" if d.weekday() == 4 else "havdalah_havdalah"


def _is_shushan_purim(d: date_cls, diaspora: bool) -> bool:
    """15 Adar; when that is Shabbos (Purim Meshulash) the flag is Sunday's,
    Motzei Shabbos to Motzei Sunday."""
    fifteen = shushan_purim_date(PHebrewDate.from_pydate(d).year)
    return d == (fifteen + timedelta(days=1) if fifteen.weekday() == 5 else fifteen)


def _is_shlosh_esrei_middos(d: date_cls, diaspora: bool) -> bool:
    """8 Tishrei on Mon/Tue/Thu; 6 Tishrei when that is a Thursday."""
    month, day = _month_day(d)
    return month == 7 and ((day == 8 and d.weekday() in (0, 1, 3)) or (day == 6 and d.weekday() == 3))


def _chanukah_day(d: date_cls) -> int:
    """1–8 during Chanukah, else 0."""
    return chanukah_day_for_date(d) or 0


_SHOVAVIM = ("SHEMOS", "VA'EIRA", "BO", "BESHALACH", "YISRO", "MISHPATIM")
_SHOVAVIM_TAT = _SHOVAVIM + ("TERUMAH", "TETZAVEH")
_week_parsha_cache: dict[date_cls, str] = {}


def _week_parsha(d: date_cls) -> str:
    """This week's parsha (pyluach, diaspora schedule), upper-case; '' if none."""
    parsha = _week_parsha_cache.get(d)
    if parsha is None:
        parsha = (parshios.getparsha_string(_hebrew_date(d)) or "").upper()
        if len(_week_parsha_cache) > 256:
            _week_parsha_cache.clear()
        _week_parsha_cache[d] = parsha
    return parsha


def _bedikah_night_day(d: date_cls) -> int:
    """Day of Nisan whose night is Bedikas Chametz: 14, or 13 when 14 is Shabbos."""
    year = _hebrew_date(d).year
    return 13 if PHebrewDate(year, 1, 14).to_pydate().weekday() == 5 else 14


def _tisha_bav_fast_day(d: date_cls) -> date_cls:
    """The observed fast day of d's year: 9 Av, or Sunday 10 Av when 9 Av is Shabbos."""
    return tisha_bav_observed(_hebrew_date(d).year)


def _is_yom_tov(d: date_cls, diaspora: bool) -> bool:
    """hdate's Yom Tov test (the one the Erev / Motzei flags have always used),
    answered by the shared fast check in calcache."""
    return _cached_is_yom_tov(d, diaspora)


def shabbos_yt_spans(
    start: date_cls, days: int, diaspora: bool
) -> list[tuple[date_cls, list[date_cls]]]:
    """Every Shabbos / Yom Tov span whose Erev falls in ``start`` ..
    ``start + days - 1``, as ``(erev, [day 1, day 2, day 3])``.

    The Erev is the weekday before the span (Erev Shabbos or Erev Yom Tov);
    the days are the Shabbos and Yom Tov days that follow it back to back,
    so Yom Tov running into Shabbos (or Shabbos into Yom Tov) is one span of
    up to three days. A Friday that is itself Yom Tov is a span day, never
    an Erev.
    """
    def holy(d: date_cls) -> bool:
        return d.weekday() == 5 or _is_yom_tov(d, diaspora)

    out: list[tuple[date_cls, list[date_cls]]] = []
    d = start
    end = start + timedelta(days=days)
    while d < end:
        nxt = d + timedelta(days=1)
        if holy(nxt) and not holy(d):
            span: list[date_cls] = []
            x = nxt
            while holy(x):
                span.append(x)
                x += timedelta(days=1)
            out.append((d, span))
            d = x
        else:
            d = nxt
    return out


def motzi_tonight(d: date_cls, diaspora: bool) -> bool:
    """``d`` is a day whose night is a Motzi - the night
    binary_sensor.yidcal_motzi turns on: Shabbos, or the last day of Yom
    Tov, with no Yom Tov after it, and not a Yom Tov that runs into Shabbos.
    """
    if _is_yom_tov(d + _DAY, diaspora):
        return False
    if d.weekday() == 5:
        return True
    return d.weekday() != 4 and _is_yom_tov(d, diaspora)


def _is_asru_chag_sukkos(d: date_cls, diaspora: bool) -> bool:
    """Israel: 23 Tishrei. Diaspora: 24 Tishrei, or 25 when 24 is Shabbos."""
    h = PHebrewDate.from_pydate(d)
    if h.month != 7:
        return False
    if not diaspora:
        return h.day == 23
    day24 = PHebrewDate(h.year, 7, 24).to_pydate()
    return d == (day24 + timedelta(days=1) if day24.weekday() == 5 else day24)


def _is_erev_yomim_achronim_shel_pesach(d: date_cls, diaspora: bool) -> bool:
    """The day before שביעי של פסח (21 Nisan), like the other Erev flags; when
    שביעי של פסח is on a Sunday (so its Erev would be Shabbos) it is the Friday
    before instead. (With לא בד״ו פסח, 21 Nisan cannot actually fall on a Sunday,
    but the rule is kept explicit to match ערב פסח / ערב שבועות.)"""
    h = _hebrew_date(d)
    if h.month != 1:
        return False
    shviei = PHebrewDate(h.year, 1, 21).to_pydate()
    back = 2 if shviei.weekday() == 6 else 1
    return d == shviei - timedelta(days=back)


def _is_erev_shabbos_chol_hamoed(d: date_cls, diaspora: bool, month: int) -> bool:
    """A Friday whose Shabbos is שבת חול המועד (``month`` 7 = Sukkos, 1 = Pesach),
    only while the Friday itself is a melacha day. When that Friday is Yom Tov it
    is ערב שבת שחל ביום טוב instead, and this flag stays off."""
    return (
        d.weekday() == 4
        and not _is_yom_tov(d, diaspora)
        and _chol_hamoed_day(d + timedelta(days=1), diaspora, month) > 0
    )


FLAG_SPECS: dict[str, tuple] = {
    "א׳ סליחות":       (lambda d, diaspora: _month_day(d)[0] == 6 and 21 <= _month_day(d)[1] <= 26
                                            and d.weekday() == 6, "havdalah_candle"),
    "ערב ראש השנה":    (lambda d, diaspora: _month_day(d) == (6, 29), "havdalah_candle"),
    "עשרת ימי תשובה":  (lambda d, diaspora: _month_day(d)[0] == 7 and 3 <= _month_day(d)[1] <= 9,
                        lambda d, diaspora: "havdalah_candle" if _month_day(d) == (7, 9) else "havdalah_havdalah"),
    "ראש השנה א׳":     (lambda d, diaspora: _month_day(d) == (7, 1), "candle_havdalah"),
    "ראש השנה ב׳":     (lambda d, diaspora: _month_day(d) == (7, 2), "havdalah_havdalah"),
    "ראש השנה א׳ וב׳": (lambda d, diaspora: _month_day(d) == (7, 1), "candle_both"),
    "צום גדליה":       (lambda d, diaspora: d == tzom_gedaliah_observed(PHebrewDate.from_pydate(d).year), "alos_havdalah"),
    "שלוש עשרה מדות":  (_is_shlosh_esrei_middos, "alos_havdalah"),
    "ערב יום כיפור":   (lambda d, diaspora: _month_day(d) == (7, 9), "havdalah_candle"),
    "יום הכיפורים":     (lambda d, diaspora: _month_day(d) == (7, 10), "candle_havdalah"),
    "ערב סוכות":       (lambda d, diaspora: _month_day(d) == (7, 14), "havdalah_candle"),
    "סוכות א׳":        (lambda d, diaspora: _month_day(d) == (7, 15), "candle_havdalah"),
    "סוכות ב׳":        (lambda d, diaspora: diaspora and _month_day(d) == (7, 16), "havdalah_havdalah"),
    "סוכות א׳ וב׳":    (lambda d, diaspora: _month_day(d) == (7, 15), _pair_shape),
    "א׳ דחול המועד סוכות": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 7) == 1, "havdalah_havdalah"),
    "ב׳ דחול המועד סוכות": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 7) == 2, "havdalah_havdalah"),
    "ג׳ דחול המועד סוכות": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 7) == 3, "havdalah_havdalah"),
    "ד׳ דחול המועד סוכות": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 7) == 4, "havdalah_havdalah"),
    "ה׳ דחול המועד סוכות": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 7) == 5, "havdalah_havdalah"),
    "חול המועד סוכות": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 7) > 0, "havdalah_havdalah"),
    "הושענא רבה":      (lambda d, diaspora: _month_day(d) == (7, 21), "havdalah_candle"),
    "שמיני עצרת":      (lambda d, diaspora: _month_day(d) == (7, 22), "candle_havdalah"),
    # in Israel שמחת תורה is שמיני עצרת's day, with its window
    "שמחת תורה":       (lambda d, diaspora: _month_day(d) == (7, 23 if diaspora else 22),
                        lambda d, diaspora: "havdalah_havdalah" if diaspora else "candle_havdalah"),
    "אסרו חג סוכות":   (_is_asru_chag_sukkos, "havdalah_havdalah"),
    "ערב חנוכה":       (lambda d, diaspora: _month_day(d) == (9, 24), "alos_havdalah"),
    "חנוכה":           (lambda d, diaspora: _chanukah_day(d) > 0, "havdalah_havdalah"),
    "א׳ דחנוכה":       (lambda d, diaspora: _chanukah_day(d) == 1, "havdalah_havdalah"),
    "ב׳ דחנוכה":       (lambda d, diaspora: _chanukah_day(d) == 2, "havdalah_havdalah"),
    "ג׳ דחנוכה":       (lambda d, diaspora: _chanukah_day(d) == 3, "havdalah_havdalah"),
    "ד׳ דחנוכה":       (lambda d, diaspora: _chanukah_day(d) == 4, "havdalah_havdalah"),
    "ה׳ דחנוכה":       (lambda d, diaspora: _chanukah_day(d) == 5, "havdalah_havdalah"),
    "ו׳ דחנוכה":       (lambda d, diaspora: _chanukah_day(d) == 6, "havdalah_havdalah"),
    "ז׳ דחנוכה":       (lambda d, diaspora: _chanukah_day(d) == 7, "havdalah_havdalah"),
    "זאת חנוכה":       (lambda d, diaspora: _chanukah_day(d) == 8, "havdalah_havdalah"),
    # Any Friday of Chanukah, plus ערב חנוכה on a Friday (the menorah is lit
    # before Shabbos then too)
    "ערב שבת חנוכה":   (lambda d, diaspora: d.weekday() == 4 and (_chanukah_day(d) > 0
                         or _month_day(d) == (9, 24)), "alos_candle"),
    "צום עשרה בטבת":   (lambda d, diaspora: _month_day(d) == (10, 10), "alos_havdalah"),
    "חמשה עשר בשבט":   (lambda d, diaspora: _month_day(d) == (11, 15), "havdalah_havdalah"),
    "ערב פסח מוקדם":   (lambda d, diaspora: _month_day(d) == (1, 13) and d.weekday() == 4, "havdalah_candle"),
    "שבת ערב פסח":     (lambda d, diaspora: _month_day(d) == (1, 14) and d.weekday() == 5, "candle_havdalah"),
    # When 14 Nisan is Shabbos, ערב פסח is Friday's alone (until candle-lighting);
    # the Shabbos is שבת ערב פסח, and the Full Display shows ערב פסח all Shabbos.
    "ערב פסח":         (lambda d, diaspora: _erev_or_friday_before(d, 1, 14), "havdalah_candle"),
    "פסח א׳":          (lambda d, diaspora: _month_day(d) == (1, 15), _first_day_shape),
    "פסח ב׳":          (lambda d, diaspora: diaspora and _month_day(d) == (1, 16), "havdalah_havdalah"),
    "פסח א׳ וב׳":      (lambda d, diaspora: _month_day(d) == (1, 15), _pair_shape),
    "א׳ דחול המועד פסח": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 1) == 1, "havdalah_havdalah"),
    "ב׳ דחול המועד פסח": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 1) == 2, "havdalah_havdalah"),
    "ג׳ דחול המועד פסח": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 1) == 3, "havdalah_havdalah"),
    "ד׳ דחול המועד פסח": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 1) == 4, "havdalah_havdalah"),
    "ה׳ דחול המועד פסח": (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 1) == 5, "havdalah_havdalah"),
    "חול המועד פסח":   (lambda d, diaspora: _chol_hamoed_day(d, diaspora, 1) > 0, _chm_pesach_shape),
    "ערב ימים אחרונים של פסח": (_is_erev_yomim_achronim_shel_pesach, "havdalah_candle"),
    "שביעי של פסח":    (lambda d, diaspora: _month_day(d) == (1, 21), "candle_havdalah"),
    "אחרון של פסח":    (lambda d, diaspora: diaspora and _month_day(d) == (1, 22), "havdalah_havdalah"),
    "אסרו חג פסח":     (lambda d, diaspora: _month_day(d) == ((1, 23) if diaspora else (1, 22)), "havdalah_havdalah"),
    "פורים קטן":       (lambda d, diaspora: _purim_katan_day(d) == 14, _purim_shape),
    "שושן פורים קטן":  (lambda d, diaspora: _purim_katan_day(d) == 15, "havdalah_havdalah"),
    "תענית אסתר":      (lambda d, diaspora: d == taanis_esther_observed(PHebrewDate.from_pydate(d).year), "alos_havdalah"),
    "תענית אסתר מוקדם": (lambda d, diaspora: _real_adar_day(d) == 11
                         and d == taanis_esther_observed(PHebrewDate.from_pydate(d).year), "alos_havdalah"),
    "פורים":           (lambda d, diaspora: _real_adar_day(d) == 14, _purim_shape),
    "שושן פורים":      (_is_shushan_purim, "havdalah_havdalah"),
    "פסח שני":          (lambda d, diaspora: _month_day(d) == (2, 14), "havdalah_havdalah"),
    "ל\"ג בעומר":       (lambda d, diaspora: _month_day(d) == (2, 18), "havdalah_havdalah"),
    # When 5 Sivan is Shabbos, ערב שבועות is Friday's alone (until candle-lighting);
    # the Shabbos is שבת ערב שבועות, and the Full Display shows ערב שבועות all Shabbos.
    "ערב שבועות":      (lambda d, diaspora: _erev_or_friday_before(d, 3, 5), "havdalah_candle"),
    "שבת ערב שבועות":  (lambda d, diaspora: _month_day(d) == (3, 5) and d.weekday() == 5, "candle_havdalah"),
    "צום שבעה עשר בתמוז": (lambda d, diaspora: d == shiva_asar_btamuz_observed(PHebrewDate.from_pydate(d).year),
                           "alos_havdalah"),
    "ט\"ו באב":         (lambda d, diaspora: _month_day(d) == (5, 15), "havdalah_havdalah"),
    "שבועות א׳":       (lambda d, diaspora: _month_day(d) == (3, 6), _first_day_shape),
    "שבועות ב׳":       (lambda d, diaspora: diaspora and _month_day(d) == (3, 7), "havdalah_havdalah"),
    "שבועות א׳ וב׳":   (lambda d, diaspora: _month_day(d) == (3, 6), _pair_shape),
    "אסרו חג שבועות":  (lambda d, diaspora: _month_day(d) == ((3, 8) if diaspora else (3, 7)), "havdalah_havdalah"),
    "ראש חודש":         (lambda d, diaspora: _is_rosh_chodesh(d), "havdalah_havdalah"),
    "שבת ראש חודש":     (lambda d, diaspora: d.weekday() == 5 and _is_rosh_chodesh(d), "candle_havdalah"),
    "שבת חנוכה":        (lambda d, diaspora: d.weekday() == 5 and _chanukah_day(d) > 0, "candle_havdalah"),
    "שבת חנוכה ראש חודש": (lambda d, diaspora: d.weekday() == 5 and _chanukah_day(d) > 0 and _is_rosh_chodesh(d),
                          "candle_havdalah"),
    "שבת חול המועד סוכות": (lambda d, diaspora: d.weekday() == 5 and _chol_hamoed_day(d, diaspora, 7) > 0,
                           "candle_havdalah"),
    "שבת חול המועד פסח":  (lambda d, diaspora: d.weekday() == 5 and _chol_hamoed_day(d, diaspora, 1) > 0,
                           "candle_havdalah"),
    # Friday before שבת חול המועד, only when that Friday is not Yom Tov
    # (otherwise it is ערב שבת שחל ביום טוב)
    "ערב שבת חול המועד סוכות": (lambda d, diaspora: _is_erev_shabbos_chol_hamoed(d, diaspora, 7), "alos_candle"),
    "ערב שבת חול המועד פסח":   (lambda d, diaspora: _is_erev_shabbos_chol_hamoed(d, diaspora, 1), "alos_candle"),
    "שובבים":           (lambda d, diaspora: _week_parsha(d) in _SHOVAVIM
                         or (is_leap_hebrew_year(PHebrewDate.from_pydate(d).year) and _week_parsha(d) in _SHOVAVIM_TAT),
                         "havdalah_havdalah"),
    "שובבים ת\"ת":       (lambda d, diaspora: is_leap_hebrew_year(PHebrewDate.from_pydate(d).year)
                         and _week_parsha(d) in _SHOVAVIM_TAT, "havdalah_havdalah"),
    "ערב בדיקת חמץ":    (lambda d, diaspora: _month_day(d) == (1, _bedikah_night_day(d) - 1), "alos_havdalah"),
    "ליל בדיקת חמץ":    (lambda d, diaspora: _month_day(d) == (1, _bedikah_night_day(d)), "havdalah_alos"),
    "ערב תשעה באב":     (lambda d, diaspora: d == _tisha_bav_fast_day(d) - timedelta(days=1), "alos_shkia"),
    "ערב תשעה באב שחל בשבת": (lambda d, diaspora: d.weekday() == 5 and _month_day(d) == (5, 9), "chatzos_shkia"),
    "תשעה באב":         (lambda d, diaspora: d == _tisha_bav_fast_day(d), "shkia_havdalah"),
    "תשעה באב נדחה":    (lambda d, diaspora: d == _tisha_bav_fast_day(d) and _month_day(d) == (5, 10), "shkia_havdalah"),
    # scope option: only Erev RC Elul (always in Av), every Erev Rosh Chodesh,
    # or every one except Erev RC Cheshvan (always in Tishrei)
    "יום כיפור קטן":    (lambda d, diaspora, ykk_scope="elul": is_yom_kippur_katan(d)
                         and ykk_in_scope(d, ykk_scope), "alos_havdalah"),
}

# Rules that also need a config option get it as this keyword argument; the
# sensor supplies the value.
FLAG_RULE_OPTIONS: dict[str, str] = {
    "יום כיפור קטן": "ykk_scope",
}


def chanukah_shabbos_dates(d: date_cls) -> tuple[list[date_cls], list[date_cls]]:
    """Fridays that are ערב שבת חנוכה and Saturdays that are שבת חנוכה, for
    the Chanukah that is current or next as of ``d`` (ערב חנוכה through
    זאת חנוכה counts as current). Uses the flag rules themselves, so the
    count always agrees with the flags: 1 or 2 of each.
    """
    erev = PHebrewDate(PHebrewDate.from_pydate(d).year, 9, 24).to_pydate()
    if d > erev + timedelta(days=8):
        erev = PHebrewDate(PHebrewDate.from_pydate(d).year + 1, 9, 24).to_pydate()
    days = [erev + timedelta(days=i) for i in range(9)]
    fri_rule = FLAG_SPECS["ערב שבת חנוכה"][0]
    sat_rule = FLAG_SPECS["שבת חנוכה"][0]
    return (
        [x for x in days if fri_rule(x, True)],
        [x for x in days if sat_rule(x, True)],
    )


def ykk_in_scope(d: date_cls, scope: str) -> bool:
    """Whether a Yom Kippur Katan day ``d`` is covered by the sensor's
    ``yom_kippur_katan_scope`` option: ``elul`` (Erev RC Elul only),
    ``all`` (every Erev RC it is said) or ``all_but_cheshvan`` (every one
    except Erev RC Cheshvan - a machlokes haminhagim). The YKK day itself
    is always in the ending month: Av for Elul, Tishrei for Cheshvan."""
    month = _month_day(d)[0]
    if scope == "all":
        return True
    if scope == "all_but_cheshvan":
        return month != 7
    return month == 5

_DAY = timedelta(days=1)
FLAG_SPECS.update({
    # Erev / Motzei flags (formerly erev_motzei_extra)
    "ערב שבת":               (lambda d, diaspora: d.weekday() == 4 and not _is_yom_tov(d, diaspora), "alos_hu_candle"),
    "ערב יום טוב":           (lambda d, diaspora: d.weekday() != 5 and not _is_yom_tov(d, diaspora)
                              and _is_yom_tov(d + _DAY, diaspora), "alos_hu_candle"),
    "ערב שבת שחל ביום טוב":  (lambda d, diaspora: d.weekday() == 4 and _is_yom_tov(d, diaspora), "alos_hu_candle"),
    "ערב יום טוב שחל בשבת":  (lambda d, diaspora: d.weekday() == 5 and _is_yom_tov(d + _DAY, diaspora), "alos_hu_havdalah"),
    "מוצאי שבת":             (lambda d, diaspora: d.weekday() == 6 and not _is_yom_tov(d, diaspora), "havdalah_0200"),
    "מוצאי יום טוב":         (lambda d, diaspora: d.weekday() != 5 and _is_yom_tov(d - _DAY, diaspora)
                              and not _is_yom_tov(d, diaspora), "havdalah_0200"),
    "מוצאי שבת שחל ביום טוב": (lambda d, diaspora: d.weekday() == 6 and _is_yom_tov(d, diaspora), "havdalah_0200"),
    "מוצאי יום טוב שחל בשבת": (lambda d, diaspora: d.weekday() == 5 and _is_yom_tov(d - _DAY, diaspora)
                               and not _is_yom_tov(d, diaspora), "havdalah_0200"),
    "שבת ערב פורים":         (lambda d, diaspora: d.weekday() == 5 and _real_adar_day(d) == 13, "alos_hu_havdalah"),
})


def _motzei_day(d: date_cls, target, defer_for_shabbos: bool) -> bool:
    """``d`` is the morning a מוצאי window ends on (Tzeis of the last day → Alos).
    A last day on Friday runs into Shabbos: a Yom Tov מוצאי moves to Motzei
    Shabbos (ending Sunday's Alos); any other מוצאי is skipped."""
    last = d - _DAY
    if target(last) and last.weekday() != 4:
        return True
    return defer_for_shabbos and d.weekday() == 6 and target(d - 2 * _DAY)


# name -> (last day of the holiday (day, diaspora) -> bool, moves to Motzei Shabbos when that is Friday)
_MOTZEI_TARGETS = {
    "מוצאי ראש השנה":           (lambda d, dia: _month_day(d) == (7, 2), True),
    "מוצאי יום הכיפורים":        (lambda d, dia: _month_day(d) == (7, 10), True),
    "מוצאי סוכות ימים ראשונים":   (lambda d, dia: _month_day(d) == (7, 16 if dia else 15), True),
    "מוצאי סוכות":              (lambda d, dia: _month_day(d) == (7, 23 if dia else 22), True),
    "מוצאי חנוכה":              (lambda d, dia: _chanukah_day(d) == 8, False),
    "מוצאי צום עשרה בטבת":      (lambda d, dia: _month_day(d) == (10, 10), False),
    "מוצאי שושן פורים":          (lambda d, dia: d.weekday() != 5
                                 and d == shushan_purim_observed(PHebrewDate.from_pydate(d).year), False),
    "מוצאי פסח ימים ראשונים":    (lambda d, dia: _month_day(d) == (1, 16 if dia else 15), True),
    "מוצאי פסח":                (lambda d, dia: _month_day(d) == (1, 22 if dia else 21), True),
    "מוצאי ל\"ג בעומר":         (lambda d, dia: _month_day(d) == (2, 18) and d.weekday() != 5, False),
    "מוצאי שבועות":             (lambda d, dia: _month_day(d) == (3, 7 if dia else 6), True),
    "מוצאי צום שבעה עשר בתמוז":  (lambda d, dia: d == shiva_asar_btamuz_observed(PHebrewDate.from_pydate(d).year), False),
    "מוצאי תשעה באב":           (lambda d, dia: d == tisha_bav_observed(PHebrewDate.from_pydate(d).year), False),
}
for _name, (_target, _defer) in _MOTZEI_TARGETS.items():
    FLAG_SPECS[_name] = (
        lambda d, diaspora, _t=_target, _df=_defer: _motzei_day(d, lambda x: _t(x, diaspora), _df),
        "havdalah_alos_hu",
    )


# Aggregate flags: on while any member is on, so their windows are the union of
# the members'. (The holiday sensor publishes שביעי/אחרון של פסח and א׳/ב׳ דיום
# טוב in the diaspora only.)
FLAG_AGGREGATES: dict[str, tuple[str, ...]] = {
    "סוכות (כל חג)": ("סוכות א׳", "סוכות ב׳", "א׳ דחול המועד סוכות", "ב׳ דחול המועד סוכות",
                      "ג׳ דחול המועד סוכות", "ד׳ דחול המועד סוכות", "ה׳ דחול המועד סוכות", "הושענא רבה"),
    "שמיני עצרת/שמחת תורה": ("שמיני עצרת", "שמחת תורה"),
    "פסח (כל חג)": ("פסח א׳", "פסח ב׳", "א׳ דחול המועד פסח", "ב׳ דחול המועד פסח", "ג׳ דחול המועד פסח",
                    "ד׳ דחול המועד פסח", "ה׳ דחול המועד פסח", "שביעי של פסח", "אחרון של פסח"),
    "שביעי/אחרון של פסח": ("שביעי של פסח", "אחרון של פסח"),
    "ערב שבת חול המועד": ("ערב שבת חול המועד סוכות", "ערב שבת חול המועד פסח"),
    "א׳ דיום טוב": ("ראש השנה א׳", "סוכות א׳", "שמיני עצרת", "פסח א׳", "שביעי של פסח", "שבועות א׳"),
    "ב׳ דיום טוב": ("ראש השנה ב׳", "סוכות ב׳", "שמחת תורה", "פסח ב׳", "אחרון של פסח", "שבועות ב׳"),
}


def evaluate_flag_specs(*, now, tz, geo, diaspora: bool, candle_offset: int, havdalah_offset: int,
                        options: dict | None = None, names=None) -> dict:
    """{flag: (start, end)} for every spec flag that is on at ``now``.

    A flag is on while ``now`` is inside its shape's window for a day its rule
    accepts, and that window is the one returned, so a flag and its published
    edges come from the same place. A window reaches at most from the day
    before to the day after, so yesterday, today and tomorrow are the only
    candidate days. ``options`` supplies FLAG_RULE_OPTIONS values; ``names``
    limits the evaluation to some flags.
    """
    from .zman_compute import flag_window
    options = options or {}
    on: dict = {}
    for name in (FLAG_SPECS if names is None else names):
        rule, shape = FLAG_SPECS[name]
        option = FLAG_RULE_OPTIONS.get(name)
        kwargs = {option: options[option]} if option in options else {}
        for offset in (-1, 0, 1):
            day = now.date() + timedelta(days=offset)
            if not rule(day, diaspora, **kwargs):
                continue
            shape_name = shape(day, diaspora) if callable(shape) else shape
            start, end = flag_window(geo=geo, tz=tz, day=day, shape=FLAG_SHAPES[shape_name],
                                     candle_offset=candle_offset, havdalah_offset=havdalah_offset)
            if start <= now < end:
                on[name] = (start, end)
                break
    return on


def is_leap_hebrew_year(hyear: int) -> bool:
    """True for a 13-month (מעוברת) Hebrew year.

    Uses the 19-year-cycle formula ((7y+1) mod 19) < 7 — identical to
    ``PYear(hyear).leap`` (asserted by the audit harness across 5779-5812)
    but allocation-free for hot loops.
    """
    return ((7 * hyear + 1) % 19) < 7


def real_adar_month(hyear: int) -> int:
    """The pyluach month number of the "real" Adar — the one Purim,
    Ta'anis Esther and Shushan Purim fall in: Adar II (13) in leap
    years, Adar (12) otherwise.
    """
    return 13 if is_leap_hebrew_year(hyear) else 12


def year_in_cycle(hyear: int) -> int:
    """1-based position of *hyear* within the 19-year machzor.

    Leap years fall on cycle years 3, 6, 8, 11, 14, 17 and 19.
    """
    return ((hyear - 1) % 19) + 1


def next_leap_year(hyear: int) -> int:
    """First leap (מעוברת) year strictly after *hyear*."""
    y = hyear + 1
    while not is_leap_hebrew_year(y):
        y += 1
    return y


# The נוסח printed at the foot of the sheet whenever a pruzbol note appears.
# Lives HERE, not in the renderer, so the sheet and the sensors quote the
# identical text.
PRUZBOL_FOOTNOTE_HE = (
    "*נוסח הפרוזבול: במותב תלתא כחדא הוינא ואתא פלוני המלוה ואמר "
    "לפנינו: מוסרני לכם פלוני ופלוני הדיינים שבמקום פלוני שכל חוב "
    "שיש לי שאגבנו כל זמן שארצה (הדיינים צריכים לחתום)"
)


def pruzbol_note(
    hebrew_year_incoming: int, kind: str, *, star: bool = False,
) -> str:
    """The printed-luach line for a pruzbol day.

    ``hebrew_year_incoming`` is the year Rosh Hashana brings IN (the one the
    line names). ``kind`` comes from :func:`pruzbol_kind`.

        required → בער״ה תשפ״ג צריכין לעשות פרוזבול
        chumra   → בער״ה תשפ״ב יש מחמירים לעשות פרוזבול (לכתחלה)

    ``star`` adds the footnote marker (the sheet stars only the FIRST note
    on the page; a sensor has no footnote to tie, so it passes False).
    """
    body = (
        "יש מחמירים לעשות פרוזבול (לכתחלה)" if kind == "chumra"
        else "צריכין לעשות פרוזבול"
    )
    return f"בער״ה {hebrew_year_letters(hebrew_year_incoming)} {body}" + (
        "*" if star else ""
    )


def pruzbol_shmita_year(d: date_cls) -> int | None:
    """The SHMITA year this pruzbol day brackets (same year either way).

    29 Elul 5781 (chumra, entering) and 29 Elul 5782 (required, leaving)
    both bracket shmita year 5782.
    """
    kind = pruzbol_kind(d)
    if not kind:
        return None
    ph = PHebrewDate.from_pydate(d)
    return ph.year + 1 if kind == "chumra" else ph.year


def pruzbol_kind(d: date_cls) -> str | None:
    """Which pruzbol note (if any) belongs on ``d`` — 29 Elul.

    The printed SF sheets carry TWO different notes, because the two
    Erev-RH days that bracket a shmita year are not the same halacha:

      * ``"chumra"``  — Erev RH ENTERING shmita (29 Elul of cycle
        year 6). 'יש מחמירים לעשות פרוזבול (לכתחלה)'.
      * ``"required"`` — Erev RH LEAVING shmita (29 Elul of the
        shmita year itself, cycle year 7): shevi'is has just ended
        and the debts are about to be cancelled.
        'צריכין לעשות פרוזבול'.

    A shmita-year sheet therefore shows BOTH — one at the top, one
    near the bottom (verified against the printed SF 5782 sheet).

    SINGLE SOURCE OF TRUTH: the yearly luach's notes/footnote and any
    future binary_sensor.yidcal_pruzbol both read from HERE.
    """
    try:
        ph = PHebrewDate.from_pydate(d)
        if not (ph.month == 6 and ph.day == 29):   # 29 Elul
            return None
        cyc = shmita_cycle_year(ph.year)
        if cyc == 7:
            return "required"
        if cyc == 6:
            return "chumra"
        return None
    except Exception:
        return None


def needs_pruzbol(d: date_cls, *, diaspora: bool = True) -> bool:
    """True on any Erev-RH that carries a pruzbol note (either kind).

    Pruzbol is written at the END of the shevi'is year — i.e. on
    29 Elul of the shmita year, which is Erev RH of the NEXT year.
    (Printed SF 5783 sheet: "בער״ה תשפ״ג צריכין לעשות פרוזבול" —
    5782 was shmita.)

    Thin wrapper over ``pruzbol_kind()`` — use that when the
    distinction (chumra vs required) matters.
    """
    return pruzbol_kind(d) is not None


def shmita_cycle_year(hyear: int) -> int:
    """Position of *hyear* within the 7-year shmita cycle (1..7).

    Calibration: 5782 mod 7 == 0 was a shmita year, so shmita ==
    cycle year 7. ``kvius_components`` delegates here.
    """
    return ((hyear - 1) % 7) + 1


def is_shmita_year(hyear: int) -> bool:
    """True when *hyear* is a Shmita year (year 7 of the cycle)."""
    return shmita_cycle_year(hyear) == 7


def years_until_shmita(hyear: int) -> int:
    """Whole years from *hyear* until the next Shmita; 0 during
    Shmita itself."""
    return 7 - shmita_cycle_year(hyear)


def next_shmita_year(hyear: int) -> int:
    """The Shmita year being counted down to (== *hyear* during
    Shmita)."""
    return hyear + years_until_shmita(hyear)


def _push_from_shabbos(d: date_cls) -> date_cls:
    """Push a date forward by 1 day if it falls on Shabbos. Used for
    fasts that move from their nominal date to Sunday."""
    return d + timedelta(days=1) if d.weekday() == 5 else d


def tzom_gedaliah_observed(hyear: int) -> date_cls:
    """Observed civil date of Tzom Gedaliah in ``hyear``:
    3 Tishrei, pushed to Sunday 4 Tishrei when 3 Tishrei is Shabbos
    (which happens when Rosh Hashana day 1 falls on Thursday).
    """
    return _push_from_shabbos(PHebrewDate(hyear, 7, 3).to_pydate())


def asara_bteves_observed(hyear: int) -> date_cls:
    """Observed civil date of Asara B'Teves — always 10 Teves (the
    fixed calendar never puts it on Shabbos, so no push rule exists).
    """
    return PHebrewDate(hyear, 10, 10).to_pydate()


def shiva_asar_btamuz_observed(hyear: int) -> date_cls:
    """Observed civil date of Shiva Asar B'Tammuz: 17 Tammuz, pushed
    to Sunday 18 Tammuz when it falls on Shabbos.
    """
    return _push_from_shabbos(PHebrewDate(hyear, 4, 17).to_pydate())


def tisha_bav_observed(hyear: int) -> date_cls:
    """Observed civil date of Tisha B'Av: 9 Av, pushed (nidche) to
    Sunday 10 Av when 9 Av falls on Shabbos.
    """
    return _push_from_shabbos(PHebrewDate(hyear, 5, 9).to_pydate())


def is_tisha_bav_nidche(hyear: int) -> bool:
    """True when 9 Av falls on Shabbos and the fast is observed Sunday."""
    return PHebrewDate(hyear, 5, 9).to_pydate().weekday() == 5


def erev_pesach_on_shabbos(hyear: int) -> bool:
    """True when 14 Nisan falls on Shabbos, so the chometz deadlines
    split across two days.
    """
    return PHebrewDate(hyear, 1, 14).to_pydate().weekday() == 5


def chometz_deadline_days(hyear: int) -> dict[str, date_cls]:
    """Which civil day each Erev-Pesach chometz deadline is computed on.

    Normal year — everything is 14 Nisan:
        achilas   eating,  end of the 4th hour
        sriefes   burning, end of the 5th hour

    14 Nisan on Shabbos — the burning moves back to Friday, while
    eating stays on Shabbos morning and a separate biur (bitul)
    deadline sits at the 5th hour of Shabbos:
        achilas   14 Nisan (Shabbos)
        sriefes   13 Nisan (Friday)
        biur      14 Nisan (Shabbos)

    ``biur`` is absent in a normal year, where it coincides with
    sriefes. Times come from ``zman_compute.compute_chametz_zmanim``;
    this answers only WHICH DAY each is computed on. Mirrors the rules
    in zman_chumetz.py, which is where these deadlines were first
    implemented.
    """
    fourteen = PHebrewDate(hyear, 1, 14).to_pydate()
    if fourteen.weekday() != 5:
        return {"achilas": fourteen, "sriefes": fourteen}
    return {
        "achilas": fourteen,
        "sriefes": PHebrewDate(hyear, 1, 13).to_pydate(),
        "biur": fourteen,
    }


def taanis_esther_observed(hyear: int) -> date_cls:
    """Observed civil date of Ta'anis Esther: 13 of the real Adar,
    moved BACKWARD to Thursday 11 Adar when 13 Adar is Shabbos (the
    only fast that moves back — Friday would interfere with Shabbos
    preparations).
    """
    nominal = PHebrewDate(hyear, real_adar_month(hyear), 13).to_pydate()
    return nominal - timedelta(days=2) if nominal.weekday() == 5 else nominal


def purim_date(hyear: int) -> date_cls:
    """Civil date of Purim: 14 of the real Adar (never on Shabbos)."""
    return PHebrewDate(hyear, real_adar_month(hyear), 14).to_pydate()


def shushan_purim_date(hyear: int) -> date_cls:
    """Nominal civil date of Shushan Purim: 15 of the real Adar."""
    return PHebrewDate(hyear, real_adar_month(hyear), 15).to_pydate()


def shushan_purim_observed(hyear: int) -> date_cls:
    """Observed civil date of Shushan Purim for motzei purposes:
    15 of the real Adar, deferred to Sunday 16 Adar when 15 Adar is
    Shabbos (Purim Meshulash).
    """
    return _push_from_shabbos(shushan_purim_date(hyear))


def fasts_in_range(
    *,
    start: date_cls,
    end: date_cls,
) -> list[FastDay]:
    """Return the post-Sinai-prophetic fasts (excluding Yom Kippur)
    whose actual date falls in ``[start, end]``.

    Covers 17 Tammuz, Tisha B'Av, Tzom Gedaliah, Asara B'Teves,
    Ta'anis Esther. Same dates and nidcheh rules apply in diaspora
    and Israel for all five.
    """
    start_hy = PHebrewDate.from_pydate(start).year
    end_hy = PHebrewDate.from_pydate(end).year

    fast_specs = [
        ("17_tammuz",      "שבעה עשר בתמוז",   4, 17),
        ("tisha_bav",      "תשעה באב",          5, 9),
        ("tzom_gedaliah",  "צום גדלי׳",        7, 3),
        ("asara_btevet",   "עשרה בטבת",         10, 10),
    ]

    out: list[FastDay] = []
    for hy in range(start_hy - 1, end_hy + 2):
        for kind, label, month, day in fast_specs:
            try:
                nominal = PHebrewDate(hy, month, day).to_pydate()
            except Exception:
                continue
            # Asara B'Teves is the one fast that is NOT pushed from
            # Shabbos (it can never fall on Shabbos by the fixed
            # calendar's structure anyway). All others are pushed.
            # (Same rule as the canonical *_observed helpers above.)
            actual = _push_from_shabbos(nominal) if kind != "asara_btevet" else nominal
            if start <= actual <= end:
                out.append(FastDay(
                    kind=kind, label_he=label,
                    nominal_date=nominal, actual_date=actual,
                    is_nidcheh=(actual != nominal),
                ))
        # Ta'anis Esther: 13 of the LAST Adar (Adar II in leap years).
        # Unique nidcheh rule among the post-Sinai fasts: when 13 Adar
        # falls on Shabbos, the fast is pushed BACKWARD to Thursday
        # 11 Adar (not forward to Sunday like the others), because
        # Friday 12 Adar is Erev Shabbos and fasting would interfere
        # with Shabbos preparations.
        try:
            te_nominal = PHebrewDate(hy, real_adar_month(hy), 13).to_pydate()
            te_actual = taanis_esther_observed(hy)
            if start <= te_actual <= end:
                out.append(FastDay(
                    kind="taanis_esther",
                    label_he="תענית אסתר",
                    nominal_date=te_nominal,
                    actual_date=te_actual,
                    is_nidcheh=(te_actual != te_nominal),
                ))
        except Exception:
            pass
    out.sort(key=lambda f: f.actual_date)
    return out


# ────────────────────────────────────────────────────────────────────────
# Minor days: Pesach Sheni, Lag BaOmer, 15 Av
# ────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class MinorDay:
    """One minor calendar day (not a YT, not a fast)."""
    kind: str                  # 'pesach_sheni' / 'lag_baomer' / 'tu_bav'
    label_he: str
    civil_date: date_cls


def minor_days_in_range(
    *,
    start: date_cls,
    end: date_cls,
) -> list[MinorDay]:
    """Return Pesach Sheni / Lag BaOmer / 15 Av / Purim / Shushan Purim
    occurrences in range.

    Helper is location-neutral — emits ALL kinds as raw data. Each
    consumer filters by its own observance.

    Kinds and their observance:
      • ``pesach_sheni``, ``lag_baomer``, ``tu_bav`` — same date for
        diaspora and Israel.
      • ``purim`` (14 Adar) — observed in diaspora.
      • ``shushan_purim`` (15 Adar) — observed in Israel / Jerusalem.

    Recommended diaspora-vs-Israel filter (mirrors the integration's
    ``is_in_israel`` flag, where ``diaspora = not is_in_israel``):

        skip = {"shushan_purim"} if diaspora else {"purim"}
        for m in minor_days_in_range(start=..., end=...):
            if m.kind in skip:
                continue
            ...
    """
    start_hy = PHebrewDate.from_pydate(start).year
    end_hy = PHebrewDate.from_pydate(end).year
    specs = [
        ("pesach_sheni",     "פסח שני",        2, 14),  # Iyar 14
        ("lag_baomer",       "ל״ג בעומר",      2, 18),  # Iyar 18
        ("tu_bav",           "ט״ו באב",        5, 15),  # Av 15
        ("chanukah_night_1", "ליל א׳ דחנוכה",  9, 25),  # Kislev 25 = Day 1 daytime
        ("tu_bishvat",       "ט״ו בשבט",      11, 15),  # Shvat 15
    ]
    out: list[MinorDay] = []
    for hy in range(start_hy - 1, end_hy + 2):
        for kind, label, month, day in specs:
            try:
                d = PHebrewDate(hy, month, day).to_pydate()
            except Exception:
                continue
            if start <= d <= end:
                out.append(MinorDay(kind=kind, label_he=label, civil_date=d))
        # Purim + Shushan Purim: 14 and 15 of the LAST Adar (Adar II in
        # leap years). Both are emitted; consumers filter by observance.
        try:
            adar_last = 13 if PYear(hy).leap else 12
            purim_d = PHebrewDate(hy, adar_last, 14).to_pydate()
            if start <= purim_d <= end:
                out.append(MinorDay(
                    kind="purim", label_he="פורים", civil_date=purim_d,
                ))
            shushan_d = PHebrewDate(hy, adar_last, 15).to_pydate()
            if start <= shushan_d <= end:
                out.append(MinorDay(
                    kind="shushan_purim", label_he="שושן פורים",
                    civil_date=shushan_d,
                ))
            # Purim Katan / Shushan Purim Katan: 14 and 15 of Adar I,
            # leap years only. No mitzvos attach to them, but the printed
            # luachs announce them, so they are emitted as raw data on the
            # same footing as Purim itself.
            if PYear(hy).leap:
                pk_d = PHebrewDate(hy, 12, 14).to_pydate()
                if start <= pk_d <= end:
                    out.append(MinorDay(
                        kind="purim_katan", label_he="פורים קטן",
                        civil_date=pk_d,
                    ))
                spk_d = PHebrewDate(hy, 12, 15).to_pydate()
                if start <= spk_d <= end:
                    out.append(MinorDay(
                        kind="shushan_purim_katan",
                        label_he="שושן פורים קטן", civil_date=spk_d,
                    ))
        except Exception:
            pass
    out.sort(key=lambda m: m.civil_date)
    return out


# ────────────────────────────────────────────────────────────────────────
# DST (Daylight Saving Time) transitions
# ────────────────────────────────────────────────────────────────────────
# Tz-aware (independent of the Hebrew calendar). Intended as the single
# canonical source for DST events across YidCal — usable by sensors,
# the luach generator, and the planned calendar entity. Works for any
# IANA tz that observes DST (not US-specific).

@dataclass(frozen=True)
class DstChange:
    """One DST transition.

    Attributes:
        kind:        ``'dst_start'`` (spring forward) or ``'dst_end'``
                     (fall back).
        civil_date:  The civil date on which the transition took effect
                     (typically a Sunday in the US, but any weekday is
                     possible for other timezones).
    """
    kind: str
    civil_date: date_cls


def dst_changes_in_range(
    *,
    start: date_cls,
    end: date_cls,
    tz: ZoneInfo,
) -> list[DstChange]:
    """Return all DST transitions in ``[start, end]`` for the given tz.

    Detects transitions by comparing the UTC offset at noon on each
    day against noon on the preceding day. Spring-forward (offset
    moves closer to UTC, i.e. utcoffset increases) is ``'dst_start'``;
    fall-back is ``'dst_end'``. Returns an empty list for timezones
    that don't observe DST.
    """
    out: list[DstChange] = []
    d = start
    while d <= end:
        prev = d - timedelta(days=1)
        off_prev = datetime(
            prev.year, prev.month, prev.day, 12, tzinfo=tz,
        ).utcoffset()
        off_curr = datetime(
            d.year, d.month, d.day, 12, tzinfo=tz,
        ).utcoffset()
        if off_prev != off_curr:
            kind = "dst_start" if off_curr > off_prev else "dst_end"
            out.append(DstChange(kind=kind, civil_date=d))
        d += timedelta(days=1)
    return out


def is_dst_in_effect(d: date_cls, *, tz: ZoneInfo) -> bool:
    """True if DST is in effect at noon on ``d`` in ``tz``.

    Convenience helper for sensors / calendar consumers that need a
    point-in-time check rather than a range scan.
    """
    dt = datetime(d.year, d.month, d.day, 12, tzinfo=tz)
    dst_offset = dt.dst()
    return dst_offset is not None and dst_offset.total_seconds() != 0


# ────────────────────────────────────────────────────────────────────────
# Tal U'Matar (השאלה) recitation starts
# ────────────────────────────────────────────────────────────────────────
# Two distinct observances:
#   • Diaspora:  start at Maariv of day 60 after Tekufas Tishrei
#                (= Tekufas Tishrei civil date + 59 days).
#   • Israel:    start at Maariv of 7 Cheshvan.
# Helper is location-neutral — emits BOTH as raw data; consumers
# filter by their config (matches the Purim/Shushan Purim pattern).

@dataclass(frozen=True)
class TalUmatarStart:
    """One Tal U'Matar / Hashalah recitation start.

    Attributes:
        observance:  ``'diaspora'`` or ``'israel'``.
        civil_date:  The civil day on which Tal U'Matar is first
                     recited in the daytime tefilos. (Recitation
                     actually begins at Maariv of the prior evening,
                     since Hebrew night starts at sunset.)
        hebrew_year: The Hebrew year this event belongs to.
    """
    observance: str
    civil_date: date_cls
    hebrew_year: int


def tal_umatar_start_dates(gregorian_year: int) -> tuple[date_cls, date_cls]:
    """Diaspora Tal U'Matar start for the winter beginning in
    ``gregorian_year``, as ``(maariv_evening, first_full_day)``.

    ``maariv_evening`` is the civil date whose Ma'ariv is the first
    recitation; ``first_full_day`` is the Hebrew day that Ma'ariv begins
    (i.e. evening + 1). Callers that need a moment want the first; callers
    that print "אור ליום <weekday>" want the second.

    Dec 4, or Dec 5 when the FOLLOWING February has 29 days.

    This replaces a ``Tekufas Tishrei + 59 days`` computation that silently
    produced Dec 5 every single year: the tekufah moment advances six hours
    annually and wraps every four, so once every four years it falls at
    22:00 — already past nightfall, making day 1 the next civil day and the
    sixtieth day Dec 6. 5784 and 5788 are those years. The two live sensors
    already used the Gregorian rule and were correct; only the luach was
    wrong, and only in one year of four.
    """
    import calendar as _calendar
    day = 5 if _calendar.isleap(gregorian_year + 1) else 4
    evening = date_cls(gregorian_year, 12, day)
    return evening, evening + timedelta(days=1)


def tal_umatar_starts_in_range(
    *,
    start: date_cls,
    end: date_cls,
    tz: ZoneInfo,
) -> list[TalUmatarStart]:
    """Return all Tal U'Matar recitation-start occurrences whose
    civil date falls in ``[start, end]``. Emits BOTH diaspora and
    Israel observances as raw data — consumers filter.

    Recommended diaspora-vs-Israel filter:

        wanted = "diaspora" if diaspora else "israel"
        for s in tal_umatar_starts_in_range(...):
            if s.observance != wanted: continue
            ...
    """
    start_hy = PHebrewDate.from_pydate(start).year
    end_hy = PHebrewDate.from_pydate(end).year
    out: list[TalUmatarStart] = []
    for hy in range(start_hy - 1, end_hy + 2):
        # Diaspora: Dec 4/5 Ma'ariv — see tal_umatar_start_dates.
        # civil_date is the DAY the recitation belongs to, so the luach's
        # "אור ליום <weekday>" names the night entering it.
        try:
            gy = PHebrewDate(hy, 9, 1).to_pydate().year
            _evening, diaspora_start = tal_umatar_start_dates(gy)
            if start <= diaspora_start <= end:
                out.append(TalUmatarStart(
                    observance="diaspora",
                    civil_date=diaspora_start,
                    hebrew_year=hy,
                ))
        except Exception:
            pass
        # Israel: 7 Cheshvan (month 8, day 7).
        try:
            israel_start = PHebrewDate(hy, 8, 7).to_pydate()
            if start <= israel_start <= end:
                out.append(TalUmatarStart(
                    observance="israel",
                    civil_date=israel_start,
                    hebrew_year=hy,
                ))
        except Exception:
            pass
    out.sort(key=lambda t: t.civil_date)
    return out


# ────────────────────────────────────────────────────────────────────────
# Erev Yom Tov detection
# ────────────────────────────────────────────────────────────────────────

def erev_yt_name(d: date_cls, *, diaspora: bool) -> str | None:
    """If ``d`` is the day BEFORE a major Yom Tov (and not itself a
    YT/Shabbos), return the YT's display name. Returns None otherwise.

    This is the structural "Erev YT" predicate — for candle-lighting
    purposes the lighting event itself is computed by zman_compute /
    zman_sensors.lighting_event_for_day.
    """
    if _is_no_mel_internal(d, diaspora=diaspora):
        return None
    tom = d + timedelta(days=1)
    ph = PHebrewDate.from_pydate(tom)
    m, dd = ph.month, ph.day
    if m == 1 and dd == 15:
        return "פסח"
    if m == 3 and dd == 6:
        return "שבועות"
    if m == 7 and dd == 1:
        return "ראש השנה"
    if m == 7 and dd == 10:
        return "יום כיפור"
    if m == 7 and dd == 15:
        return "סוכות"
    if m == 1 and dd == 21 and not _is_no_mel_internal(d, diaspora=diaspora):
        return "שביעי של פסח"
    return None


# ────────────────────────────────────────────────────────────────────────
# Special Shabbos labels — re-export from the existing ``specials`` module
# ────────────────────────────────────────────────────────────────────────

def special_shabbos_labels(
    saturday: date_cls,
    *,
    diaspora: bool,
) -> list[str]:
    """Return any special-Shabbos labels for ``saturday`` (a list,
    since multiple can apply on the same Shabbos — e.g. שבת ר״ח plus
    שבת שובה in some years).

    Thin wrapper around the existing ``specials.get_special_shabbos_name``
    that splits the dash-joined result and handles signature variants
    across versions.

    Note: the Chanukah qualifier is NOT injected here. The day-of-
    Chanukah label depends on the ROW's civil date (the Erev/Friday),
    not the Saturday's date, so it must be added by the caller using
    ``chanukah_day_label_he(row.civil_date)``.
    """
    from . import specials
    try:
        spec = specials.get_special_shabbos_name(
            today=saturday, is_in_israel=not diaspora
        )
    except TypeError:
        spec = specials.get_special_shabbos_name(today=saturday)
    labels = (
        [s.strip() for s in spec.split("-") if s.strip()]
        if spec else []
    )
    return labels


# ────────────────────────────────────────────────────────────────────────
# Mevorchim announcement events (for date ranges)
# ────────────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class MevorchimEvent:
    """One Mevorchim HaChodesh announcement."""
    civil_date: date_cls       # The Mevorchim Shabbos
    hebrew_year: int           # Year of the month being benched
    hebrew_month: int          # Month being benched (1=Nisan .. 13=Adar II)
    month_name_he: str         # Display name ('אייר', 'אדר א׳', etc.)
    rc_civil_days: list[date_cls]  # 1 or 2 dates of RC
    rc_phrase_he: str          # 'ר״ח יום ב׳' / 'ר״ח עש״ק ושב״ק'


def mevorchim_in_range(
    *,
    start: date_cls,
    end: date_cls,
) -> list[MevorchimEvent]:
    """Return all Mevorchim Shabbosos whose date falls in ``[start, end]``.
    Tishrei is excluded (we never bench Tishrei).
    """
    start_hy = PHebrewDate.from_pydate(start).year
    end_hy = PHebrewDate.from_pydate(end).year
    out: list[MevorchimEvent] = []
    for hy in range(start_hy - 1, end_hy + 2):
        max_month = 13 if PYear(hy).leap else 12
        for tm in range(1, max_month + 1):
            if tm == 7:
                continue
            try:
                sb = mevorchim_shabbos_for_month(hy, tm)
            except Exception:
                sb = None
            if sb is None or not (start <= sb <= end):
                continue
            rc = rosh_chodesh_civil_days(hy, tm)
            out.append(MevorchimEvent(
                civil_date=sb,
                hebrew_year=hy,
                hebrew_month=tm,
                month_name_he=hebrew_month_name(hy, tm),
                rc_civil_days=rc,
                rc_phrase_he=format_rc_days_he(rc),
            ))
    out.sort(key=lambda m: m.civil_date)
    return out
