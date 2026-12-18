# custom_components/yidcal/erev_after_chatzos_sensor.py
"""
Binary sensor: Erev (After Chatzos)

ON when ALL of these are true:
  1. Today is Erev Shabbos or Erev Yom Tov (and not itself Shabbos/YT)
  2. Current time is AFTER chatzos hayom (midday)
  3. Current time is BEFORE the erev window end (candle-lighting / early start)

Attributes:
  Is_Erev_Day         – whether today qualifies as an erev day at all
  Erev_After_Chatzos_Till_Midnight
                      – true from chatzos on an erev day until 12:00 AM
                        that night (runs past candle-lighting)
  Window_Start        – ISO chatzos of the window we're in now ("" when OFF)
  Window_End          – ISO effective candle-lighting cutoff of it ("" when OFF)
  Next_Window_Start   – ISO chatzos of the current or next erev window
  Next_Window_End     – ISO effective candle-lighting cutoff of that window
  Activation_Logic    – human-readable description
"""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import async_track_time_change
import homeassistant.util.dt as dt_util

from .yidcal_lib.calcache import yom_tov_day as _yom_tov_day

from .device import YidCalSpecialDevice
from .const import DOMAIN
from .yidcal_lib.zman_compute import (
    chatzos_hayom_for_date,
    round_half_up as _round_half_up,
    sunset_for_date,
)
from .zman_sensors import get_geo


class ErevAfterChatzosSensor(YidCalSpecialDevice, BinarySensorEntity):
    """ON from chatzos until candle-lighting on Erev Shabbos / Erev Yom Tov."""

    _attr_name = "Erev After Chatzos"
    _attr_icon = "mdi:weather-sunset"

    def __init__(self, hass: HomeAssistant, candle_offset: int) -> None:
        super().__init__()
        slug = "erev_after_chatzos"
        self._attr_unique_id = f"yidcal_{slug}"
        self.entity_id = f"binary_sensor.yidcal_{slug}"

        self.hass = hass
        self._attr_is_on = False
        self._added = False

        self._candle = candle_offset

        cfg = hass.data[DOMAIN]["config"]
        self._tz = ZoneInfo(cfg["tzname"])
        self._diaspora: bool = cfg.get("diaspora", True)

        self._geo = None

    async def async_added_to_hass(self) -> None:
        self._added = True
        self._geo = await get_geo(self.hass)
        await self.async_update()
        # Update every minute (on the :00 second, like other YidCal sensors)
        self._register_listener(
            async_track_time_change(self.hass, self.async_update, second=0)
        )

    # ── helpers ──

    def _chatzos_for(self, d) -> datetime:
        """Compute chatzos hayom (Grossman true solar transit)."""
        # Now the Grossman transit matching the dedicated chatzos sensor (tiny value change, intentional).
        return _round_half_up(
            chatzos_hayom_for_date(geo=self._geo, tz=self._tz, base_date=d)
        )

    def _effective_erev_end(self, d) -> datetime:
        """Candle-lighting time (possibly overridden by early-start maps)."""
        sunset = sunset_for_date(geo=self._geo, tz=self._tz, base_date=d)
        candle_cut = _round_half_up(sunset - timedelta(minutes=self._candle))

        # Respect early-start maps if available
        early_state = self.hass.states.get(
            "sensor.yidcal_early_shabbos_yt_start_time"
        )
        if early_state and early_state.attributes:
            attrs = early_state.attributes
            key = d.isoformat()

            def _pick(*names):
                for n in names:
                    v = attrs.get(n)
                    if isinstance(v, dict):
                        return v
                return {}

            eff_shabbos = _pick(
                "Effective shabbos start by date",
                "Effective_Shabbos_Start_By_Date",
                "effective_shabbos_start_by_date",
            )
            eff_yomtov = _pick(
                "Effective yomtov start by date",
                "Effective_Yomtov_Start_By_Date",
                "effective_yomtov_start_by_date",
            )

            cuts = [candle_cut]
            for m in (eff_shabbos, eff_yomtov):
                val = m.get(key)
                if val:
                    try:
                        dt_local = (
                            val
                            if isinstance(val, datetime)
                            else datetime.fromisoformat(str(val))
                        )
                        if dt_local.tzinfo is None:
                            dt_local = dt_local.replace(tzinfo=self._tz)
                        cuts.append(_round_half_up(dt_local.astimezone(self._tz)))
                    except Exception:
                        pass
            return min(cuts)

        return candle_cut

    def _is_erev_day(self, today) -> bool:
        """True if today is Erev Shabbos (Friday, not YT) or Erev Yom Tov (weekday, not already YT/Shabbos)."""
        hd_today = _yom_tov_day(today, self._diaspora)
        hd_tomorrow = _yom_tov_day(today + timedelta(days=1), self._diaspora)

        is_yomtov_today = hd_today.is_yom_tov
        is_friday = today.weekday() == 4
        is_shabbos = today.weekday() == 5

        # Erev Shabbos: Friday that isn't Yom Tov
        if is_friday and not is_yomtov_today:
            return True

        # Erev Yom Tov: tomorrow is YT, today isn't Shabbos or YT
        if hd_tomorrow.is_yom_tov and not is_shabbos and not is_yomtov_today:
            return True

        return False

    # ── main update ──

    async def async_update(self, now=None) -> None:
        if not self._geo:
            return

        now_local = (now or dt_util.now()).astimezone(self._tz)
        today = now_local.date()

        is_erev = self._is_erev_day(today)

        # The window shown is the current or NEXT real erev window -- today's
        # if today is an erev day and its window hasn't ended yet, otherwise
        # the next erev day's. (Before, a regular weekday published its own
        # chatzos/candle-lighting as if it were an erev window.)
        chatzos = erev_end = None
        for offset in range(0, 15):
            d = today + timedelta(days=offset)
            if not self._is_erev_day(d):
                continue
            c = self._chatzos_for(d)
            e = self._effective_erev_end(d)
            if e <= now_local:
                continue  # today's window already over
            chatzos, erev_end = c, e
            break

        self._attr_is_on = bool(
            is_erev
            and chatzos is not None
            and chatzos.date() == today
            and chatzos <= now_local < erev_end
        )

        # Chatzos of an erev day → 12:00 AM that night (the civil date is
        # still today), regardless of candle-lighting.
        till_midnight = bool(is_erev and self._chatzos_for(today) <= now_local)

        self._attr_extra_state_attributes = {
            "Is_Erev_Day": is_erev,
            "Erev_After_Chatzos_Till_Midnight": till_midnight,
            # Current window -- filled only while ON (like Nine Days).
            "Window_Start": chatzos.isoformat() if self._attr_is_on else "",
            "Window_End": erev_end.isoformat() if self._attr_is_on else "",
            # Current-or-next real erev window.
            "Next_Window_Start": chatzos.isoformat() if chatzos else "",
            "Next_Window_End": erev_end.isoformat() if erev_end else "",
            "Activation_Logic": (
                "ON from chatzos hayom until candle-lighting (or early start) "
                "on Erev Shabbos or Erev Yom Tov. OFF otherwise."
            ),
        }

        if self._added:
            self.async_write_ha_state()
