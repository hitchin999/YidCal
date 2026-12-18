# custom_components/yidcal/shkia_span_sensors.py
"""
Timestamp sensors (Special Sensors): the Shkia of one fixed day of a
Shabbos / Yom Tov span, so an automation with a time trigger on the
sensor only runs on that day.

  Erev Shkia            (sensor.yidcal_erev_shkia)           the weekday
                        before a Shabbos / Yom Tov span (only one Erev)
  Shabbos Shkia         (sensor.yidcal_shabbos_shkia)        every Shabbos
  Yom Tov Day 1 Shkia   (sensor.yidcal_yom_tov_day_1_shkia)  day 1 of a
  Yom Tov Day 2 Shkia   (sensor.yidcal_yom_tov_day_2_shkia)  span that has
  Yom Tov Day 3 Shkia   (sensor.yidcal_yom_tov_day_3_shkia)  Yom Tov in it

The Yom Tov Day N sensors count the whole span from its first day, Shabbos
included (like the Night 2 / Night 3 candle sensors): Thu-Fri Yom Tov then
Shabbos is Day 1 / 2 / 3, and Shabbos then Sun-Mon Yom Tov is too. A plain
Shabbos is not a Yom Tov span. Yom Kippur counts as Yom Tov. A Shabbos that
is in a Yom Tov span fires both Shabbos Shkia and its Yom Tov Day sensor.

Yom Tov Day 2 / Day 3 are created with the "separate candle lighting
sensors for Night 2 / Night 3" option, like the Night 2 / Night 3 sensors.

Each sensor stays on its own day: the state is the Shkia of that day in
the current or next span that has it, and moves on to the next span one
minute after that Shkia (so the time trigger has already fired). The
Shkia is the same value as sensor.yidcal_shkia (geometric sunset, rounded
half-up to the minute). Which days count: halacha_events.shabbos_yt_spans.

Attributes:
  Shkia_With_Seconds  - unrounded Shkia, local ISO
  Shkia_Simple        - Shkia honoring the 12/24 option
  Shkia_Date          - civil date of that Shkia
  Day_Type            - Erev Shabbos / Erev Yom Tov / Shabbos / Yom Tov /
                        Shabbos Yom Tov
  Span_Days           - how many Shabbos / Yom Tov days the span has
  Window_Start        - candle lighting that starts the span, ISO
  Window_End          - havdalah that ends the span, ISO
  Activation_Logic    - human-readable description
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_change
import homeassistant.util.dt as dt_util

from .const import DOMAIN
from .device import YidCalSpecialDevice
from .yidcal_lib.calcache import is_yom_tov
from .yidcal_lib.halacha_events import _is_yom_tov, shabbos_yt_spans
from .yidcal_lib.zman_compute import round_ceil, round_half_up, sunset_for_date
from .zman_sensors import get_geo

# Look back far enough to still see a span we are inside of, and forward
# past a full year so every day index always finds a next occurrence.
_LOOK_BACK_DAYS = 5
_LOOK_AHEAD_DAYS = 420


class _ShkiaSpanSensorBase(YidCalSpecialDevice, SensorEntity):
    """Shkia of the next day picked by ``_targets`` (subclasses)."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_icon = "mdi:weather-sunset-down"
    _slug: str
    _logic: str

    def _targets(self, erev: date, span: list[date]) -> list[date]:
        """This sensor's days within one span, in order."""
        raise NotImplementedError

    def __init__(
        self, hass: HomeAssistant, candle_offset: int, havdalah_offset: int
    ) -> None:
        super().__init__()
        self._attr_unique_id = f"yidcal_{self._slug}"
        self.entity_id = f"sensor.yidcal_{self._slug}"
        self.hass = hass
        self._added = False

        cfg = hass.data[DOMAIN]["config"]
        self._candle = cfg.get("candlelighting_offset", candle_offset)
        self._havdalah = cfg.get("havdalah_offset", havdalah_offset)
        self._diaspora: bool = cfg.get("diaspora", True)
        self._tz = ZoneInfo(cfg.get("tzname", hass.config.time_zone))
        self._geo = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._added = True
        self._geo = await get_geo(self.hass)
        await self.async_update()
        self._register_listener(
            async_track_time_change(self.hass, self.async_update, second=0)
        )

    def _shkia(self, d: date) -> tuple[datetime, datetime]:
        raw = sunset_for_date(geo=self._geo, tz=self._tz, base_date=d)
        return raw, round_half_up(raw)

    def _day_type(self, d: date, erev: date) -> str:
        # For the Erev, name it after the day it leads into.
        is_erev = d == erev
        day = d + timedelta(days=1) if is_erev else d
        prefix = "Erev " if is_erev else ""
        shabbos = day.weekday() == 5
        yt = is_yom_tov(day, self._diaspora)
        if shabbos and yt:
            return prefix + "Shabbos Yom Tov"
        return prefix + ("Shabbos" if shabbos else "Yom Tov")

    async def async_update(self, now=None) -> None:
        if not self._geo:
            return

        now_local = (now or dt_util.now()).astimezone(self._tz)
        today = now_local.date()

        found = None
        for erev, span in shabbos_yt_spans(
            today - timedelta(days=_LOOK_BACK_DAYS),
            _LOOK_BACK_DAYS + _LOOK_AHEAD_DAYS,
            self._diaspora,
        ):
            for target in self._targets(erev, span):
                raw, rounded = self._shkia(target)
                # Move on one minute after the Shkia, once the trigger has fired.
                if now_local < rounded + timedelta(minutes=1):
                    found = (erev, span, target, raw, rounded)
                    break
            if found:
                break

        old_value = getattr(self, "_attr_native_value", None)
        old_attrs = getattr(self, "_attr_extra_state_attributes", None)

        if found is None:
            self._attr_native_value = None
            self._attr_extra_state_attributes = {"Activation_Logic": self._logic}
        else:
            erev, span, target, raw, rounded = found
            candle = round_half_up(
                sunset_for_date(geo=self._geo, tz=self._tz, base_date=erev)
                - timedelta(minutes=self._candle)
            )
            havdalah = round_ceil(
                sunset_for_date(geo=self._geo, tz=self._tz, base_date=span[-1])
                + timedelta(minutes=self._havdalah)
            )
            self._attr_native_value = rounded.astimezone(timezone.utc)
            self._attr_extra_state_attributes = {
                "Shkia_With_Seconds": raw.isoformat(),
                "Shkia_Simple": self._format_simple_time(rounded),
                "Shkia_Date": target.isoformat(),
                "Day_Type": self._day_type(target, erev),
                "Span_Days": len(span),
                "Window_Start": candle.isoformat(),
                "Window_End": havdalah.isoformat(),
                "Activation_Logic": self._logic,
            }

        if self._added and (
            old_value != self._attr_native_value
            or old_attrs != self._attr_extra_state_attributes
        ):
            self.async_write_ha_state()


def _has_yom_tov(span: list[date], diaspora: bool) -> bool:
    return any(_is_yom_tov(d, diaspora) for d in span)


class ErevShkiaSensor(_ShkiaSpanSensorBase):
    _attr_name = "Erev Shkia"
    _slug = "erev_shkia"
    _logic = (
        "Shkia of Erev Shabbos or Erev Yom Tov: the weekday before the "
        "Shabbos / Yom Tov span, only one Erev per span (a Yom Tov Friday is "
        "a span day, not an Erev). Moves to the next Erev one minute after "
        "this Shkia."
    )

    def _targets(self, erev, span):
        return [erev]


class ShabbosShkiaSensor(_ShkiaSpanSensorBase):
    _attr_name = "Shabbos Shkia"
    _slug = "shabbos_shkia"
    _logic = (
        "Shkia of every Shabbos, including a Shabbos that is Yom Tov or in a "
        "Yom Tov span. Moves to the next Shabbos one minute after this Shkia."
    )

    def _targets(self, erev, span):
        return [d for d in span if d.weekday() == 5]


class _YomTovDayShkiaSensor(_ShkiaSpanSensorBase):
    """Day ``_n`` of a span that has Yom Tov in it, counted from the span's
    first day (Shabbos included), like the Night 2 / Night 3 candles."""

    _n: int

    def _targets(self, erev, span):
        if len(span) >= self._n and _has_yom_tov(span, self._diaspora):
            return [span[self._n - 1]]
        return []


class YomTovDay1ShkiaSensor(_YomTovDayShkiaSensor):
    _attr_name = "Yom Tov Day 1 Shkia"
    _slug = "yom_tov_day_1_shkia"
    _n = 1
    _logic = (
        "Shkia of day 1 of a Yom Tov span (Yom Kippur included). Moves to "
        "the next Yom Tov span one minute after this Shkia."
    )


class YomTovDay2ShkiaSensor(_YomTovDayShkiaSensor):
    _attr_name = "Yom Tov Day 2 Shkia"
    _slug = "yom_tov_day_2_shkia"
    _n = 2
    _logic = (
        "Shkia of day 2 of a Yom Tov span, counted from its first day "
        "(Shabbos included): Yom Tov day 2, Shabbos after Yom Tov, or Yom Tov "
        "after Shabbos. Moves on one minute after this Shkia."
    )


class YomTovDay3ShkiaSensor(_YomTovDayShkiaSensor):
    _attr_name = "Yom Tov Day 3 Shkia"
    _slug = "yom_tov_day_3_shkia"
    _n = 3
    _logic = (
        "Shkia of day 3 of a three-day Yom Tov span (two days of Yom Tov and "
        "Shabbos, in either order). Moves on one minute after this Shkia."
    )
