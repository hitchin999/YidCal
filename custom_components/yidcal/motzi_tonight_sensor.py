# custom_components/yidcal/motzi_tonight_sensor.py
"""
Binary sensor: Motzi Tonight

ON from chatzos hayom until one minute after havdalah on a day whose night
is a Motzi (Shabbos, or the last day of Yom Tov - the night
binary_sensor.yidcal_motzi turns on). The extra minute overlaps the Motzi
sensor turning on, so an automation can hand over from one to the other.
Which days count: halacha_events.motzi_tonight.

Attributes:
  Window_Start        – ISO chatzos of the window we're in now ("" when OFF)
  Window_End          – ISO havdalah + 1 minute of it ("" when OFF)
  Next_Window_Start   – ISO chatzos of the current or next window
  Next_Window_End     – ISO havdalah + 1 minute of that window
  Activation_Logic    – human-readable description
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_change
import homeassistant.util.dt as dt_util

from .device import YidCalSpecialDevice
from .const import DOMAIN
from .yidcal_lib.halacha_events import motzi_tonight
from .yidcal_lib.zman_compute import (
    chatzos_hayom_for_date,
    round_ceil,
    round_half_up,
    sunset_for_date,
)
from .zman_sensors import get_geo


class MotziTonightSensor(YidCalSpecialDevice, BinarySensorEntity):
    """ON from chatzos until havdalah + 1 min on a day that ends in a Motzi."""

    _attr_name = "Motzi Tonight"
    _attr_icon = "mdi:weather-sunset-down"

    def __init__(self, hass: HomeAssistant, havdalah_offset: int) -> None:
        super().__init__()
        slug = "motzi_tonight"
        self._attr_unique_id = f"yidcal_{slug}"
        self.entity_id = f"binary_sensor.yidcal_{slug}"

        self.hass = hass
        self._attr_is_on = False
        self._added = False
        self._havdalah = havdalah_offset

        cfg = hass.data[DOMAIN]["config"]
        self._tz = ZoneInfo(cfg["tzname"])
        self._diaspora: bool = cfg.get("diaspora", True)
        self._geo = None

    async def async_added_to_hass(self) -> None:
        self._added = True
        self._geo = await get_geo(self.hass)
        await self.async_update()
        self._register_listener(
            async_track_time_change(self.hass, self.async_update, second=0)
        )

    def _window_for(self, d) -> tuple[datetime, datetime]:
        """Chatzos (half-up, like Erev After Chatzos) → havdalah + 1 min.
        Havdalah is rounded up exactly as binary_sensor.yidcal_motzi's start."""
        start = round_half_up(
            chatzos_hayom_for_date(geo=self._geo, tz=self._tz, base_date=d)
        )
        havdalah = round_ceil(
            sunset_for_date(geo=self._geo, tz=self._tz, base_date=d)
            + timedelta(minutes=self._havdalah)
        )
        return start, havdalah + timedelta(minutes=1)

    async def async_update(self, now=None) -> None:
        if not self._geo:
            return

        now_local = (now or dt_util.now()).astimezone(self._tz)
        today = now_local.date()

        # Current or next window (today's, unless it is already over).
        start = end = None
        for offset in range(0, 40):
            d = today + timedelta(days=offset)
            if not motzi_tonight(d, self._diaspora):
                continue
            s, e = self._window_for(d)
            if e <= now_local:
                continue
            start, end = s, e
            break

        self._attr_is_on = bool(start and start <= now_local < end)

        self._attr_extra_state_attributes = {
            "Window_Start": start.isoformat() if self._attr_is_on else "",
            "Window_End": end.isoformat() if self._attr_is_on else "",
            "Next_Window_Start": start.isoformat() if start else "",
            "Next_Window_End": end.isoformat() if end else "",
            "Activation_Logic": (
                "ON from chatzos hayom until one minute after havdalah on "
                "Shabbos or the last day of Yom Tov (any day whose night is "
                "Motzi). OFF otherwise."
            ),
        }

        if self._added:
            self.async_write_ha_state()
