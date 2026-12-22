"""Holiday calendar events that follow the Fast Day Times options."""

from datetime import timedelta

from .halacha_events import FLAG_SPECS
from .zman_compute import configured_fast_window, round_ceil

MINOR_FAST_FLAGS = ("צום גדליה", "תענית אסתר", "צום עשרה בטבת", "צום שבעה עשר בתמוז")
_TISHA_BAV = ("תשעה באב", "תשעה באב נדחה")
FAST_FLAGS = (*MINOR_FAST_FLAGS, "תענית אסתר מוקדם", *_TISHA_BAV)


def fast_events(flags, start, end, geo, tz, diaspora, cfg):
    """Return whole fast events overlapping [start, end) in local time."""
    events = {}
    # Include the following civil date for Tisha B'Av's evening start
    # and the preceding one for late tzeis after midnight.
    first = start.date() - timedelta(days=1)
    last = end.date() + timedelta(days=1)
    for flag in FAST_FLAGS:
        if flag not in flags:
            continue
        observed, _ = FLAG_SPECS[flag]
        tisha_bav = flag in _TISHA_BAV
        option = "fast_tisha_bav_tzeis" if tisha_bav else "fast_minor_tzeis"
        for offset in range((last - first).days + 1):
            day = first + timedelta(days=offset)
            if not observed(day, diaspora):
                continue
            onset, finish = configured_fast_window(
                geo=geo, tz=tz, day=day, tisha_bav=tisha_bav,
                alos=cfg.get("fast_minor_alos", "fixed_72"),
                tzeis=cfg.get(option, "havdalah"),
                havdalah_offset=int(cfg.get("havdalah_offset", 72)),
            )
            finish = round_ceil(finish)
            if finish > start and onset < end:
                events.setdefault(flag, []).append((onset, finish))
    return events
