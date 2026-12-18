"""Per-month Kiddush Levunah data for the luach JSON (``kiddush_levana``).

The same values ``sensor.yidcal_sof_zman_kiddush_levana`` publishes -
molad, ג׳ שלימים, ז׳ שלימים and סוף זמן קידוש לבנה (full precision, no
rounding) - one entry per Hebrew month in the luach's range. Nothing here
depends on a setting: both start opinions are given and the consumer picks.
"""

from __future__ import annotations

from datetime import date as date_cls, timedelta
from zoneinfo import ZoneInfo

from pyluach.hebrewcal import HebrewDate as PHebrewDate

from .halacha_events import rosh_chodesh_civil_days
from .zman_compute import (
    _molad_announcement_naive,
    _molad_clock_local_dst,
    gimmel_shleimim_local,
    sof_zman_kiddush_levana_rama_local,
    zayin_shleimim_local,
)


def build_json_kiddush_levana(start: date_cls, end: date_cls, *, tz: ZoneInfo) -> list[dict]:
    """One dict per Hebrew month whose 1st falls in [start, end]."""
    out: list[dict] = []
    seen: set[tuple[int, int]] = set()
    d = start
    while d <= end:
        h = PHebrewDate.from_pydate(d)
        key = (h.year, h.month)
        if key not in seen and h.day == 1:
            seen.add(key)
            hy, hm = key
            molad = _molad_clock_local_dst(_molad_announcement_naive(hy, hm), tz).replace(tzinfo=tz)
            out.append({
                "hebrew_year": hy,
                "hebrew_month": hm,
                "month_name": PHebrewDate(hy, hm, 1).month_name(True),
                "rosh_chodesh": [x.isoformat() for x in rosh_chodesh_civil_days(hy, hm)],
                "molad": molad.isoformat(),
                "gimmel_shleimim": gimmel_shleimim_local(hy, hm, tz).replace(tzinfo=tz).isoformat(),
                "zayin_shleimim": zayin_shleimim_local(hy, hm, tz).replace(tzinfo=tz).isoformat(),
                "sof_zman_kiddush_levana": sof_zman_kiddush_levana_rama_local(hy, hm, tz).replace(tzinfo=tz).isoformat(),
            })
        d += timedelta(days=1)
    return out
