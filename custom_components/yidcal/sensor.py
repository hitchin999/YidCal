#/config/custom_components/yidcal/sensor.py
from __future__ import annotations
import logging
import homeassistant.util.dt as dt_util
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
from .device import YidCalDevice, YidCalDisplayDevice
from zmanim.util.geo_location import GeoLocation
from .zman_sensors import get_geo

# Shared cached zmanim primitives so every window edge agrees with the
# dedicated zman sensors (Grossman engine, one computation per date).
from .yidcal_lib.zman_compute import (
    round_half_up as _round_half_up,
    round_ceil as _round_ceil,
    sunset_for_date,
    plag_hamincha_gra_for_date,
    nightfall_for_date,
    flag_window,
)

# Fixed Jerusalem location for molad time-of-day labels (same coords the
# old astral-based code used).
from homeassistant.components.binary_sensor import BinarySensorEntity
from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.event import (
    async_track_time_interval,
    async_track_state_change_event,
    async_track_sunset,
    async_track_time_change,
)

from hdate.converters import gdate_to_jdn
from hdate.hebrew_date import HebrewDate as HHebrewDate

import pyluach.dates as pdates
from pyluach.hebrewcal import HebrewDate as PHebrewDate

from .yidcal_lib.helper import YidCalHelper, MoladDetails
from .yidcal_lib import molad_text as MT
from .yidcal_lib.halacha_events import classify_molad_tod
from .yidcal_lib import halacha_events as he
from .yidcal_lib.sfirah_helper import SfirahHelper
from .sfirah_sensor import SefirahCounter, SefirahCounterMiddos, SefirahCounterShort
from .special_shabbos_sensor import SpecialShabbosSensor
from .parsha_sensor import ParshaSensor
from .date_sensor import DateSensor, ChodeshSensor, YomLChodeshSensor
from .perek_avot_sensor import PerekAvotSensor
from .holiday_sensor import HolidaySensor
from .full_display_sensor import FullDisplaySensor
from .fast_timer_sensors import FastStartCountdownSensor, FastEndCountdownSensor
from .morid_tal_sensors import MoridGeshemSensor, TalUMatarSensor
from .season_sensor import SeasonSensor
from .hebrew_year_sensors import YearsUntilShmitaSensor
from .kiddush_levana_sensors import (
    SofZmanKiddushLevanaSensor,
    SofKiddushLevanaDisplaySensor,
)
from .pruzbol_sensors import PruzbolDisplaySensor
from .shehecheyanu_sensor import ShehecheyanuDisplaySensor
from .daf_hayomi_sensor import DafHaYomiSensor
from .amud_hayomi_sensor import AmudHaYomiSensor
from .special_prayer_sensor import SpecialPrayerSensor
from .zman_sensors import ZmanErevSensor, ZmanMotziSensor
from .zman_krias_shma_mga import SofZmanKriasShmaMGASensor
from .zman_chatzos_hayom import ChatzosHayomSensor
from .zman_alos import AlosSensor, AlosVariantSensor
from .zman_tefilah_mga import SofZmanTefilahMGASensor
from .zman_netz import NetzSensor
from .zman_tefilah_gra import SofZmanTefilahGRASensor
from .zman_krias_shma_gra import SofZmanKriasShmaGRASensor
from .zman_talis_tefilin import ZmanTalisTefilinSensor
from .zman_mincha_gedola import MinchaGedolaSensor
from .zman_mincha_ketana import MinchaKetanaSensor
from .zman_plag_hamincha_mga import PlagHaMinchaMGASensor
from .zman_plag_hamincha_gra import PlagHaMinchaGRASensor
from .zman_shkia import ShkiaSensor
from .zman_maariv_60 import ZmanMaariv60Sensor
from .zman_maariv_rt  import ZmanMaarivRTSensor
from .zman_chatzos_haleila import ChatzosHaLailaSensor
from .tehilim_daily_sensor import TehilimDailySensor
from .tehilim_daily_pupa_sensor import TehilimDailyPupaSensor
from .day_label_hebrew import DayLabelHebrewSensor
from .day_label_hebrew_full import DayLabelHebrewFullSensor
from .ishpizin_sensor import IshpizinSensor
from .day_type import DayTypeSensor
from .zman_tzeis import ZmanTziesSensor
from .upcoming_holiday_sensor import UpcomingHolidaySensor
from .friday_is_rosh_chodesh_sensor import FridayIsRoshChodeshSensor
from .early_shabbos_yt_start_time_sensor import EarlyShabbosYtStartTimeSensor
from .haftorah_sensor import HaftorahSensor
from .krias_hatorah_sensor import KriasHaTorahSensor
from .upcoming_shabbos_zmanim_sensor import UpcomingShabbosZmanimSensor
from .upcoming_yomtov_zmanim_sensor import UpcomingYomTovZmanimSensor
from .zmanim_lookup_sensor import ZmanimLookupSensor

from .yurtzeit_sensor import (
    YurtzeitSensor,
    YurtzeitWeeklySensor,
)
from .zman_chumetz import (
    SofZmanAchilasChumetzSensor,
    SofZmanSriefesChumetzSensor,
)
from .const import DOMAIN
from .config_flow import (
    CONF_ENABLE_WEEKLY_YURTZEIT,
    CONF_ENABLE_YURTZEIT_DAILY,
    CONF_YURTZEIT_DATABASES,
    CONF_YAHRTZEIT_DATABASE,   # legacy fallback
    DEFAULT_YAHRTZEIT_DATABASE,
    CONF_ENABLE_EARLY_SHABBOS, DEFAULT_ENABLE_EARLY_SHABBOS,
    CONF_ENABLE_EARLY_YOMTOV,  DEFAULT_ENABLE_EARLY_YOMTOV,
    CONF_ENABLE_DAF_HAYOMI, DEFAULT_ENABLE_DAF_HAYOMI,
    CONF_ENABLE_MULTIDAY_CANDLES, DEFAULT_ENABLE_MULTIDAY_CANDLES,
    CONF_ENABLE_ZMANIM_LOOKUP, DEFAULT_ENABLE_ZMANIM_LOOKUP,
)

_LOGGER = logging.getLogger(__name__)


DAY_MAPPING = {
    "Sunday": "זונטאג",
    "Monday": "מאנטאג",
    "Tuesday": "דינסטאג",
    "Wednesday": "מיטוואך",
    "Thursday": "דאנערשטאג",
    "Friday": "פרייטאג",
    "Shabbos": "שבת",
}

ENG2HEB = {
    "Nisan":   "ניסן",
    "Iyar":    "אייר",
    "Sivan":   "סיון",
    "Tammuz":  "תמוז",
    "Av":      "אב",
    "Elul":    "אלול",
    "Tishrei": "תשרי",
    "Cheshvan":"חשון",
    "Kislev":  "כסלו",
    "Teves":   "טבת",
    "Shvat":   "שבט",
    "Adar":    "אדר",     # when it’s a 12-month year
    "Adar I":  "אדר א",   # leap year month 12
    "Adar II": "אדר ב",   # leap year month 13
}

def molad_context(
    *,
    helper: YidCalHelper,
    havdalah_offset: int,
    today: date,
    geo: GeoLocation,
) -> dict:
    """Every piece the molad sentence needs, for the month announced on ``today``.

    Split out of ``MoladSensor.async_update`` so the Shabbos Mevorchim
    calendar can quote the identical announcement instead of re-deriving
    it. Returns the raw ingredients (English weekday, digits, time-of-day
    key, month names, Rosh Chodesh weekdays) — turning those into a
    sentence is ``yidcal_lib.molad_text``'s job.
    """
    jdn = gdate_to_jdn(today)
    heb = HHebrewDate.from_jdn(jdn)

    # Before the 3rd of the month the announcement still refers to THIS
    # month's molad; from the 3rd on it refers to the next one. The -15d
    # step lands the helper inside the previous month either way.
    base_date = (today - timedelta(days=15)) if heb.day < 3 else today
    details: MoladDetails = helper.get_molad(base_date)
    m = details.molad

    # The bucket is decided on the OBSERVER's clock and the observer's
    # zmanim — get_actual_molad already returns the announcement digits on
    # the local clock, which is what the printed luachs typeset. The old
    # code compared that local timestamp against a Jerusalem tzeis instant,
    # which is why a Shabbos-afternoon molad could come out as מוצש״ק.
    tz = helper.tz
    # Kept for the sensor's attributes: it suppresses the weekday label
    # and the time-of-day in favour of a bare "מוצש״ק". Derived from the
    # bucket rather than recomputed, so the two cannot drift.
    tod_key = classify_molad_tod(
        m.dt,
        plag=plag_hamincha_gra_for_date(geo=geo, tz=tz, base_date=m.date),
        tzeis=nightfall_for_date(geo=geo, tz=tz, base_date=m.date),
    )

    # Which Hebrew month this molad belongs to — same rollover rules the
    # helper uses, so the month name can never disagree with the digits.
    hd = PHebrewDate.from_pydate(today)
    if hd.day < 3:
        target_year, target_month = hd.year, hd.month
    else:
        nxt = helper.get_next_numeric_month_year(today)
        target_year, target_month = nxt["year"], nxt["month"]
    first_of_month = PHebrewDate(target_year, target_month, 1)

    rc = details.rosh_chodesh
    return {
        "details": details,
        "molad": m,
        "day_english": m.day,
        "hours": m.hours,
        "minutes": m.minutes,
        "chalakim": m.chalakim,
        "tod_key": tod_key,
        "is_special": tod_key == MT.TOD_MOTZASH,
        "month_hebrew": first_of_month.month_name(True),
        "month_english": first_of_month.month_name(False),
        "rosh_chodesh_days_english": list(rc.days),
        "rosh_chodesh_gdays": list(rc.gdays),
    }


def molad_texts(ctx: dict) -> dict[str, dict[str, str]]:
    """``{language: {'short', 'full'}}`` for a ``molad_context`` result."""
    return MT.all_languages(
        day_english=ctx["day_english"],
        hours=ctx["hours"],
        minutes=ctx["minutes"],
        chalakim=ctx["chalakim"],
        tod_key=ctx["tod_key"],
        month_hebrew=ctx["month_hebrew"],
        month_english=ctx["month_english"],
        rosh_chodesh_days_english=ctx["rosh_chodesh_days_english"],
    )

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities,
) -> None:
    """Set up YidCal and related sensors with user-configurable offsets."""
    yidcal_helper = YidCalHelper(hass.config)

    # Pull user-configured offsets/options
    opts = hass.data[DOMAIN][entry.entry_id]
    candle_offset   = opts.get("candlelighting_offset", 15)
    havdalah_offset = opts.get("havdalah_offset", 72)

    # Map config-flow option → integration-wide diaspora flag
    from .config_flow import CONF_IS_IN_ISRAEL, DEFAULT_IS_IN_ISRAEL
    is_in_israel = entry.options.get(
        CONF_IS_IN_ISRAEL,
        entry.data.get(CONF_IS_IN_ISRAEL, DEFAULT_IS_IN_ISRAEL),
    )
    diaspora = not bool(is_in_israel)

    # Upcoming-holiday lookahead
    from .config_flow import CONF_UPCOMING_LOOKAHEAD_DAYS, DEFAULT_UPCOMING_LOOKAHEAD_DAYS
    lookahead_days = opts.get(CONF_UPCOMING_LOOKAHEAD_DAYS, DEFAULT_UPCOMING_LOOKAHEAD_DAYS)


    # Don’t overwrite the config prepared in __init__.py; only add missing aliases
    hass.data.setdefault(DOMAIN, {})
    cfg = hass.data[DOMAIN].setdefault("config", {})
    # Keep a single source of truth other sensors can read
    cfg["candlelighting_offset"] = candle_offset
    cfg["havdalah_offset"] = havdalah_offset
    cfg["candle_offset"] = candle_offset
    cfg["havdalah_offset"] = havdalah_offset
    cfg["diaspora"] = diaspora
    cfg["tzname"] = hass.config.time_zone

    # Prepare helpers
    sfirah_helper = await SfirahHelper.async_create(hass, havdalah_offset)
    strip_nikud = entry.options.get("strip_nikud", False)

    # Multi-day candle lighting sensors option
    enable_multiday_candles = entry.options.get(
        CONF_ENABLE_MULTIDAY_CANDLES,
        entry.data.get(CONF_ENABLE_MULTIDAY_CANDLES, DEFAULT_ENABLE_MULTIDAY_CANDLES),
    )

    sensors = [
        MoladSensor(hass, yidcal_helper, candle_offset, havdalah_offset),
        DayLabelYiddishSensor(hass, candle_offset, havdalah_offset),
        SpecialShabbosSensor(),
        SefirahCounter(hass, sfirah_helper, strip_nikud, havdalah_offset),
        SefirahCounterMiddos(hass, sfirah_helper, strip_nikud, havdalah_offset),
        SefirahCounterShort(hass, sfirah_helper, strip_nikud, havdalah_offset),
        RoshChodeshToday(hass, yidcal_helper, havdalah_offset),
        ParshaSensor(hass),
        DateSensor(hass, havdalah_offset),
        ChodeshSensor(hass, havdalah_offset),
        YomLChodeshSensor(hass, havdalah_offset),
        PerekAvotSensor(hass),
        HolidaySensor(hass, candle_offset, havdalah_offset),
        FullDisplaySensor(hass),
        FastStartCountdownSensor(hass),
        FastEndCountdownSensor(hass),
        MoridGeshemSensor(hass, yidcal_helper),
        TalUMatarSensor(hass, yidcal_helper, havdalah_offset),
        SeasonSensor(hass),
        YearsUntilShmitaSensor(hass, havdalah_offset),
        SofZmanKiddushLevanaSensor(hass),
        SofKiddushLevanaDisplaySensor(hass),
        PruzbolDisplaySensor(hass, candle_offset),
        ShehecheyanuDisplaySensor(hass, candle_offset, havdalah_offset, diaspora),
        SpecialPrayerSensor(hass, candle_offset, havdalah_offset),
        ZmanErevSensor(hass, candle_offset, havdalah_offset, static_mode=bool(enable_multiday_candles)),
        ZmanMotziSensor(hass, candle_offset, havdalah_offset),
        SofZmanKriasShmaMGASensor(hass),
        ChatzosHayomSensor(hass),
        AlosSensor(hass),
        SofZmanTefilahMGASensor(hass),
        NetzSensor(hass),
        SofZmanTefilahGRASensor(hass),
        SofZmanKriasShmaGRASensor(hass),
        ZmanTalisTefilinSensor(hass),
        MinchaGedolaSensor(hass),
        MinchaKetanaSensor(hass),
        PlagHaMinchaMGASensor(hass),
        PlagHaMinchaGRASensor(hass),
        ShkiaSensor(hass),
        ZmanMaariv60Sensor(hass),
        ZmanMaarivRTSensor(hass),
        ChatzosHaLailaSensor(hass),
        TehilimDailySensor(hass, yidcal_helper),
        TehilimDailyPupaSensor(hass, yidcal_helper),
        DayLabelHebrewSensor(hass, candle_offset, havdalah_offset),
        DayLabelHebrewFullSensor(hass, candle_offset, havdalah_offset),
        SofZmanAchilasChumetzSensor(hass, candle_offset, havdalah_offset),
        SofZmanSriefesChumetzSensor(hass, candle_offset, havdalah_offset),
        IshpizinSensor(hass, candle_offset, havdalah_offset),
        DayTypeSensor(hass, candle_offset, havdalah_offset),
        ZmanTziesSensor(hass, havdalah_offset),
        UpcomingShabbosZmanimSensor(hass, havdalah_offset),
        UpcomingYomTovZmanimSensor(hass, havdalah_offset),
        FridayIsRoshChodeshSensor(hass, yidcal_helper, havdalah_offset),
        HaftorahSensor(hass),
        KriasHaTorahSensor(hass, candle_offset, havdalah_offset),
        UpcomingHolidaySensor(
            hass,
            candle_offset,
            havdalah_offset,
            lookahead_days=lookahead_days,
            horizon_days=14,
            update_interval_minutes=15,
        ),
    ]

    enable_es = entry.options.get(
        CONF_ENABLE_EARLY_SHABBOS,
        entry.data.get(CONF_ENABLE_EARLY_SHABBOS, DEFAULT_ENABLE_EARLY_SHABBOS),
    )
    enable_ey = entry.options.get(
        CONF_ENABLE_EARLY_YOMTOV,
        entry.data.get(CONF_ENABLE_EARLY_YOMTOV, DEFAULT_ENABLE_EARLY_YOMTOV),
    )

    if enable_es or enable_ey:
        sensors.append(EarlyShabbosYtStartTimeSensor(hass, entry))

    # ─────────────────────────────────────────────────────────────
    # Multi-day candle lighting sensors (optional)
    # ─────────────────────────────────────────────────────────────
    if enable_multiday_candles:
        from .zman_multiday_candle_sensors import (
            Night2CandleLightingSensor,
            Night3CandleLightingSensor,
        )
        sensors.append(Night2CandleLightingSensor(hass, candle_offset, havdalah_offset))
        sensors.append(Night3CandleLightingSensor(hass, candle_offset, havdalah_offset))

    # ─────────────────────────────────────────────────────────────
    # Erev / Shabbos / Yom Tov Day N Shkia (Special Sensors). Day 2 / 3 come
    # with the multi-day candle option, like Night 2 / Night 3.
    # ─────────────────────────────────────────────────────────────
    from .shkia_span_sensors import (
        ErevShkiaSensor,
        ShabbosShkiaSensor,
        YomTovDay1ShkiaSensor,
        YomTovDay2ShkiaSensor,
        YomTovDay3ShkiaSensor,
    )
    sensors.append(ErevShkiaSensor(hass, candle_offset, havdalah_offset))
    sensors.append(ShabbosShkiaSensor(hass, candle_offset, havdalah_offset))
    sensors.append(YomTovDay1ShkiaSensor(hass, candle_offset, havdalah_offset))
    if enable_multiday_candles:
        sensors.append(YomTovDay2ShkiaSensor(hass, candle_offset, havdalah_offset))
        sensors.append(YomTovDay3ShkiaSensor(hass, candle_offset, havdalah_offset))

    # ─────────────────────────────────────────────────────────────
    # Extra Alos sensors (optional, one per opinion picked)
    # ─────────────────────────────────────────────────────────────
    from .config_flow import CONF_ALOS_EXTRA_SENSORS
    from .yidcal_lib.alos_options import ALOS_BY_KEY

    for _alos_key in (opts.get(CONF_ALOS_EXTRA_SENSORS) or []):
        if _alos_key in ALOS_BY_KEY:
            sensors.append(AlosVariantSensor(hass, _alos_key))
        else:
            _LOGGER.warning("YidCal: unknown Alos option %r — skipped", _alos_key)

    # ─────────────────────────────────────────────────────────────
    # Daf HaYomi (optional)
    # ─────────────────────────────────────────────────────────────
    enable_daf = entry.options.get(
        CONF_ENABLE_DAF_HAYOMI, entry.data.get(CONF_ENABLE_DAF_HAYOMI, DEFAULT_ENABLE_DAF_HAYOMI)
    )
    if enable_daf:
        sensors.append(DafHaYomiSensor(hass))

    # ─────────────────────────────────────────────────────────────
    # Amud HaYomi (always on — Dirshu cycle)
    # ─────────────────────────────────────────────────────────────
    sensors.append(AmudHaYomiSensor(hass))

    # ─────────────────────────────────────────────────────────────
    # Yurtzeit sensors (per database, daily/weekly, legacy-safe)
    # ─────────────────────────────────────────────────────────────
    # Determine selected databases (new multi-select or legacy single)
    databases = (
        entry.options.get(CONF_YURTZEIT_DATABASES)
        or entry.data.get(CONF_YURTZEIT_DATABASES)
    )
    if not databases:
        legacy_db = (
            entry.options.get(CONF_YAHRTZEIT_DATABASE)
            or entry.data.get(CONF_YAHRTZEIT_DATABASE)
            or DEFAULT_YAHRTZEIT_DATABASE
        )
        databases = [legacy_db]

    enable_daily = entry.options.get(
        CONF_ENABLE_YURTZEIT_DAILY, entry.data.get(CONF_ENABLE_YURTZEIT_DAILY, True)
    )
    enable_weekly = entry.options.get(
        CONF_ENABLE_WEEKLY_YURTZEIT, entry.data.get(CONF_ENABLE_WEEKLY_YURTZEIT, False)
    )
    if enable_daily or enable_weekly:
        # Always keep legacy IDs for STANDARD, regardless of how many DBs are selected.
        # Satmar (or any other alt DBs) get suffixed entity_ids/unique_ids.
        # Ensure we add standard first (nice ordering) if present.
        ordered_dbs = []
        if "standard" in databases:
            ordered_dbs.append("standard")
        ordered_dbs += [db for db in databases if db != "standard"]

        if enable_daily:
            for db in ordered_dbs:
                sensors.append(
                    YurtzeitSensor(hass, havdalah_offset, database=db, legacy_ids=(db == "standard"))
                )
        if enable_weekly:
            for db in ordered_dbs:
                sensors.append(
                    YurtzeitWeeklySensor(hass, havdalah_offset, database=db, legacy_ids=(db == "standard"))
                )

    # Zmanim Lookup sensor (options-only; paired with yidcal.check_zmanim service)
    enable_zmanim_lookup = entry.options.get(
        CONF_ENABLE_ZMANIM_LOOKUP,
        entry.data.get(CONF_ENABLE_ZMANIM_LOOKUP, DEFAULT_ENABLE_ZMANIM_LOOKUP),
    )
    if enable_zmanim_lookup:
        sensors.append(ZmanimLookupSensor(hass, havdalah_offset))

    async_add_entities(sensors, update_before_add=False)

class MoladSensor(YidCalDisplayDevice, SensorEntity):
    _attr_name = "Molad"

    def __init__(
        self,
        hass: HomeAssistant,
        helper: YidCalHelper,
        candle_offset: int,
        havdalah_offset: int,
    ) -> None:
        super().__init__()
        slug = "molad"
        self._attr_unique_id = f"yidcal_{slug}"
        self.entity_id = f"sensor.yidcal_{slug}"
        self.hass = hass
        self.helper = helper
        self._candle_offset = candle_offset
        self._havdalah_offset = havdalah_offset
        self._attr_native_value = None
        self._attr_extra_state_attributes: dict[str, any] = {}
        self._geo: GeoLocation | None = None

        # Which language the STATE is written in. English and Hebrew are
        # published as attributes regardless, so this only picks the
        # headline. Historical behaviour (and the default) is Yiddish.
        from .config_flow import CONF_MOLAD_LANGUAGE, DEFAULT_MOLAD_LANGUAGE
        cfg = hass.data.get(DOMAIN, {}).get("config", {}) or {}
        lang = cfg.get(CONF_MOLAD_LANGUAGE, DEFAULT_MOLAD_LANGUAGE)
        self._language = lang if lang in MT.LANGUAGES else DEFAULT_MOLAD_LANGUAGE

    async def _handle_minute_tick(self, now):
        """Called every minute by async_track_time_interval."""
        await self.async_update()
        
    async def async_added_to_hass(self) -> None:
        """Register immediate update and once-per-minute polling."""
        await super().async_added_to_hass()

        self._geo = await get_geo(self.hass)

        # Immediate first update
        await self.async_update()

        # Schedule async_update() once per minute via base-class wrapper
        self._register_interval(
            self.hass,
            self._handle_minute_tick,
            timedelta(minutes=1),
        )

    async def async_update(self, now=None) -> None:
        # 1) Use Home Assistant’s clock (aware)
        tz = ZoneInfo(self.hass.config.time_zone)
        now_local = (now or dt_util.now()).astimezone(tz)
        today = now_local.date()

        # Shared geo (lazy fallback for very-early updates)
        if not self._geo:
            self._geo = await get_geo(self.hass)

        try:
            ctx = molad_context(
                helper=self.helper,
                havdalah_offset=self._havdalah_offset,
                today=today,
                geo=self._geo,
            )
        except Exception as e:
            _LOGGER.error("Molad update failed: %s", e)
            self._attr_native_value = None
            return
        details: MoladDetails = ctx["details"]

        # ─── Shabbos Mevorchim: ON for the full Shabbos window (Fri candle → Sat havdalah) ───
        # Identify this Shabbos' Friday/Saturday and the window edges, then ask helper
        # if that Saturday is Mevorchim. Only then keep the flag ON for the whole window.
        is_mev_window = False
        in_shabbos_window = False
        wd = now_local.weekday()  # Mon=0 … Fri=4, Sat=5, Sun=6
        if wd in (4, 5):  # Friday or Saturday
            # Determine the Friday/Saturday pair for *this* Shabbos
            friday = today if wd == 4 else (today - timedelta(days=1))
            saturday = friday + timedelta(days=1)
        
            fri_sunset = sunset_for_date(geo=self._geo, tz=tz, base_date=friday)
            sat_sunset = sunset_for_date(geo=self._geo, tz=tz, base_date=saturday)
            shabbos_on  = fri_sunset - timedelta(minutes=self._candle_offset)
            shabbos_off = sat_sunset + timedelta(minutes=self._havdalah_offset)
        
            if shabbos_on <= now_local < shabbos_off:
                in_shabbos_window = True
                # Ask the helper about THIS Saturday (Gregorian) being Mevorchim
                is_mevorchim_this_week = self.helper.is_shabbos_mevorchim(saturday)
                is_mev_window = bool(is_mevorchim_this_week)
        
        # Forbid "upcoming" during the full Shabbos window; only compute it outside Shabbos
        if in_shabbos_window:
            is_upcoming_today = False
        else:
            is_upcoming_today = self.helper.is_upcoming_shabbos_mevorchim(today)

        # ─── Shabbos Mevorchim till Rosh Chodesh: chatzos Friday before the
        # Mevorchim Shabbos → tzeis when Rosh Chodesh starts (the same tzeis
        # the ראש חודש flag turns on at). No window for Tishrei.
        is_mev_till_rc = False
        for _off in range(0, 45):
            _span = he.mevorchim_till_rc_span(today + timedelta(days=_off))
            if _span is None:
                continue
            _friday, _erev_rc = _span
            _start, _end = flag_window(
                geo=self._geo, tz=tz, day=_friday,
                shape=(("chatzos", 0), ("tzeis", (_erev_rc - _friday).days)),
                candle_offset=self._candle_offset,
                havdalah_offset=self._havdalah_offset,
            )
            if now_local < _end:
                is_mev_till_rc = _start <= now_local
                break

        h, mi, chal = ctx["hours"], ctx["minutes"], ctx["chalakim"]
        is_special = ctx["is_special"]
        molad_month_name = ctx["month_hebrew"]

        # All three renderings, every update. The configured language
        # becomes the state; the other two ride along as attributes, so a
        # dashboard can show English or Hebrew without changing the state
        # anything else is matching on.
        texts = molad_texts(ctx)
        state = texts[self._language]["short"]
        full_molad = texts[self._language]["full"]

        self._attr_native_value = state

        # Yiddish day / time-of-day labels are kept as their own attributes
        # for back-compat — templates were reading them before the sensor
        # learned other languages.
        day_yd = MT.day_label(ctx["day_english"], "yiddish") if not is_special else 'מוצש"ק'
        tod_for_state = MT.tod_label(ctx["tod_key"], "yiddish")

        # 2) Rosh Chodesh attributes (unchanged)
        rc = details.rosh_chodesh
        rc_days = [DAY_MAPPING.get(d, d) for d in rc.days]
        rc_text = rc_days[0] if len(rc_days) == 1 else " & ".join(rc_days)

        self._attr_extra_state_attributes = {
            "Day": day_yd,
            "Hours": h,
            "Minutes": mi,
            "Time_Of_Day": "" if is_special else tod_for_state,
            "Chalakim": chal,
            "Friendly": state,
            "Rosh_Chodesh": rc_text,
            "Rosh_Chodesh_Days": rc_days,
            # True for the ENTIRE Shabbos window only when it's a Mevorchim Shabbos
            "Is_Shabbos_Mevorchim": is_mev_window,
            "Is_Upcoming_Shabbos_Mevorchim": is_upcoming_today,
            # Chatzos Friday before Shabbos Mevorchim → tzeis Rosh Chodesh starts
            "Is_Shabbos_Mevorchim_Till_Rosh_Chodesh": is_mev_till_rc,
            "Month_Name": molad_month_name,
            "Full_Molad": full_molad,
            # The two always-on renderings, whatever the state's language is.
            "English": texts["english"]["short"],
            "Hebrew": texts["hebrew"]["short"],
            "Yiddish": texts["yiddish"]["short"],
            "Full_Molad_English": texts["english"]["full"],
            "Full_Molad_Hebrew": texts["hebrew"]["full"],
            "Full_Molad_Yiddish": texts["yiddish"]["full"],
        }

    def update(self) -> None:
        self.hass.async_create_task(self.async_update())

    @property
    def icon(self) -> str:
        return "mdi:calendar-star"

class DayLabelYiddishSensor(YidCalDevice, SensorEntity):
    """Sensor for standalone day label in Yiddish."""

    _attr_name = "Day Label Yiddish"

    def __init__(
        self,
        hass: HomeAssistant,
        candle_offset: int,
        havdalah_offset: int,
    ) -> None:
        super().__init__()
        slug = "day_label_yiddish"
        self._attr_unique_id = f"yidcal_{slug}"
        self.entity_id       = f"sensor.yidcal_{slug}"
        self.hass = hass
        self._candle = candle_offset
        self._havdalah = havdalah_offset
        self._state: str | None = None
        self._geo = None
        self._tz = ZoneInfo(self.hass.config.time_zone)

    @property
    def native_value(self) -> str | None:
        return self._state

    async def async_update(self, now=None) -> None:
        if not self._geo:
            return

        current = (now or dt_util.now()).astimezone(self._tz)
        today = current.date()

        sunset = sunset_for_date(geo=self._geo, tz=self._tz, base_date=today)

        raw_candle   = sunset - timedelta(minutes=self._candle)
        raw_havdalah = sunset + timedelta(minutes=self._havdalah)

        candle   = _round_half_up(raw_candle)
        havdalah = _round_ceil(raw_havdalah)

        wd = current.weekday()  # Mon=0 … Fri=4, Sat=5, Sun=6
        is_shab = (wd == 4 and current >= candle) or (wd == 5 and current < havdalah)

        if is_shab:
            lbl = "שבת קודש"
        elif wd == 4 and current.hour >= 12:
            # Friday that is also Erev Yom Tov, on the two days whose holiday
            # label doesn't already say ערב: הושענא רבה (21 Tishrei) and
            # ערב שביעי של פסח (20 Nisan, a Chol HaMoed day). The other
            # Erev Yom Tov Fridays show ערב… in the holiday part instead.
            hd = PHebrewDate.from_pydate(today)
            if (hd.month, hd.day) in ((7, 21), (1, 20)):
                lbl = 'ערש\"ק ויו\"ט'
            else:
                lbl = 'ערש\"ק'
        elif wd == 5 and current >= havdalah:
            lbl = 'מוצש\"ק'
        else:
            days = ["זונטאג", "מאנטאג", "דינסטאג", "מיטוואך", "דאנערשטאג", "פרייטאג", "שבת"]
            idx = {6: 0, 0: 1, 1: 2, 2: 3, 3: 4, 4: 5, 5: 6}[wd]
            lbl = days[idx]

        self._state = lbl

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        self._geo = await get_geo(self.hass)

        await self.async_update()

        self._register_sunset(
            self.hass,
            self.async_update,
            offset=timedelta(minutes=self._havdalah),
        )

        self._register_listener(
            async_track_time_change(
                self.hass,
                self._publishing(self.async_update),
                second=0,
            )
        )

class ShabbosMevorchimSensor(YidCalDevice, BinarySensorEntity):
    _attr_name = "Shabbos Mevorchim"

    def __init__(
        self,
        hass: HomeAssistant,
        helper: YidCalHelper,
        candle_offset: int,
        havdalah_offset: int,
    ) -> None:
        super().__init__()
        slug = "shabbos_mevorchim"
        self._attr_unique_id = f"yidcal_{slug}"
        self.entity_id       = f"binary_sensor.yidcal_{slug}"

        self.hass = hass
        self.helper = helper
        self._candle_offset = candle_offset
        self._havdalah_offset = havdalah_offset

        self._attr_is_on = False
        self._geo = None
        self._tz = ZoneInfo(self.hass.config.time_zone)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        self._geo = await get_geo(self.hass)

        await self.async_update()

        # registered for cleanup — bare calls leaked these across reloads
        self._register_interval(
            self.hass,
            self.async_update,
            timedelta(hours=1),
        )

        self._register_sunset(
            self.hass,
            self.async_update,
            offset=timedelta(minutes=-self._candle_offset),
        )

        self._register_sunset(
            self.hass,
            self.async_update,
            offset=timedelta(minutes=self._havdalah_offset),
        )

        # NEW: keep in lockstep on the minute
        self._register_listener(
            async_track_time_change(
                self.hass,
                self._publishing(self.async_update),
                second=0,
            )
        )

    async def async_update(self, now: datetime | None = None) -> None:
        try:
            if not self._geo:
                return

            now_local = (now or dt_util.now()).astimezone(self._tz)
            today = now_local.date()
            wd = today.weekday()  # 0=Mon … 4=Fri, 5=Sat

            def _window(sat):
                fri_sunset = sunset_for_date(geo=self._geo, tz=self._tz, base_date=sat - timedelta(days=1))
                sat_sunset = sunset_for_date(geo=self._geo, tz=self._tz, base_date=sat)
                return (
                    _round_half_up(fri_sunset - timedelta(minutes=self._candle_offset)),
                    _round_ceil(sat_sunset + timedelta(minutes=self._havdalah_offset)),
                )

            # Current-or-next Shabbos Mevorchim window (scan forward from
            # this week's Shabbos; at most ~5 weeks to the next one).
            first_sat = today + timedelta(days=(5 - wd) % 7)
            nxt_s = nxt_e = None
            for k in range(0, 9):
                sat = first_sat + timedelta(days=7 * k)
                if not self.helper.is_shabbos_mevorchim(sat):
                    continue
                s, e = _window(sat)
                if now_local < e:
                    nxt_s, nxt_e = s, e
                    break

            is_on = bool(nxt_s and nxt_s <= now_local < nxt_e)
            self._attr_is_on = is_on
            self._attr_extra_state_attributes = {
                "Window_Start": nxt_s.isoformat() if is_on else "",
                "Window_End": nxt_e.isoformat() if is_on else "",
                "Next_Window_Start": nxt_s.isoformat() if nxt_s else "",
                "Next_Window_End": nxt_e.isoformat() if nxt_e else "",
            }

        except Exception as e:
            _LOGGER.error("ShabbosMevorchim failed: %s", e)
            self._attr_is_on = False

    @property
    def icon(self) -> str:
        return "mdi:star-outline"

class UpcomingShabbosMevorchimSensor(YidCalDevice, BinarySensorEntity):
    _attr_name = "Upcoming Shabbos Mevorchim"

    def __init__(self, hass: HomeAssistant, helper: YidCalHelper, candle_offset: int, havdalah_offset: int) -> None:
        super().__init__()
        slug = "upcoming_shabbos_mevorchim"
        self._attr_unique_id = f"yidcal_{slug}"
        self.entity_id       = f"binary_sensor.yidcal_{slug}"
        self.hass = hass
        self.helper = helper
        self._candle_offset = candle_offset
        self._havdalah_offset = havdalah_offset
        self._attr_is_on = False
        self._geo = None
        self._tz = ZoneInfo(self.hass.config.time_zone)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        self._geo = await get_geo(self.hass)

        await self.async_update()

        # registered for cleanup — bare calls leaked these across reloads
        self._register_interval(self.hass, self.async_update, timedelta(hours=1))

        self._register_sunset(self.hass, self.async_update, offset=timedelta(minutes=-self._candle_offset))
        self._register_sunset(self.hass, self.async_update, offset=timedelta(minutes=self._havdalah_offset))

        # NEW: lockstep minute beat
        self._register_listener(
            async_track_time_change(
                self.hass,
                self._publishing(self.async_update),
                second=0,
            )
        )

    async def async_update(self, now=None) -> None:
        if not self._geo:
            return

        now_local = (now or dt_util.now()).astimezone(self._tz)
        today = now_local.date()
        wd = today.weekday()

        # If we're inside Shabbos window, force OFF
        if wd in (4, 5):
            friday = today if wd == 4 else (today - timedelta(days=1))
            saturday = friday + timedelta(days=1)

            fri_sunset = sunset_for_date(geo=self._geo, tz=self._tz, base_date=friday)
            sat_sunset = sunset_for_date(geo=self._geo, tz=self._tz, base_date=saturday)

            raw_on  = fri_sunset - timedelta(minutes=self._candle_offset)
            raw_off = sat_sunset + timedelta(minutes=self._havdalah_offset)

            shabbos_on  = _round_half_up(raw_on)
            shabbos_off = _round_ceil(raw_off)

            if shabbos_on <= now_local < shabbos_off:
                self._attr_is_on = False
                self._set_window_attrs(now_local)
                return

        flag = self.helper.get_molad(today).is_upcoming_shabbos_mevorchim

        # After candles Friday, must be OFF
        if wd == 4:
            sunset_today = sunset_for_date(geo=self._geo, tz=self._tz, base_date=today)
            candle = _round_half_up(sunset_today - timedelta(minutes=self._candle_offset))
            if now_local >= candle:
                flag = False

        self._attr_is_on = bool(flag)
        self._set_window_attrs(now_local)

    def _set_window_attrs(self, now_local) -> None:
        """Window_* / Next_Window_*: the week before a Shabbos Mevorchim —
        from havdalah of the previous Shabbos until candle-lighting on the
        Friday before Shabbos Mevorchim (the same edges the state uses)."""
        today = now_local.date()
        first_sat = today + timedelta(days=(5 - today.weekday()) % 7)
        nxt_s = nxt_e = None
        for k in range(0, 10):
            sat = first_sat + timedelta(days=7 * k)
            if not self.helper.is_shabbos_mevorchim(sat):
                continue
            prev_sat = sat - timedelta(days=7)
            s = _round_ceil(
                sunset_for_date(geo=self._geo, tz=self._tz, base_date=prev_sat)
                + timedelta(minutes=self._havdalah_offset)
            )
            e = _round_half_up(
                sunset_for_date(geo=self._geo, tz=self._tz, base_date=sat - timedelta(days=1))
                - timedelta(minutes=self._candle_offset)
            )
            if now_local < e:
                nxt_s, nxt_e = s, e
                break
        on = bool(self._attr_is_on and nxt_s)
        self._attr_extra_state_attributes = {
            "Window_Start": nxt_s.isoformat() if on else "",
            "Window_End": nxt_e.isoformat() if on else "",
            "Next_Window_Start": nxt_s.isoformat() if nxt_s else "",
            "Next_Window_End": nxt_e.isoformat() if nxt_e else "",
        }

    @property
    def icon(self) -> str:
        return "mdi:star-outline"

class RoshChodeshToday(YidCalDisplayDevice, SensorEntity):
    """True during each day of Rosh Chodesh; shows א׳/ב׳ when there are two days."""

    _attr_name = "Rosh Chodesh Today"
    _attr_icon = "mdi:calendar-star"

    def __init__(self, hass: HomeAssistant, helper: YidCalHelper, havdalah_offset: int) -> None:
        super().__init__()
        slug = "rosh_chodesh_today"
        self._attr_unique_id = f"yidcal_{slug}"
        self.entity_id = f"sensor.yidcal_{slug}"
        self.hass = hass
        self.helper = helper
        self._havdalah_offset = havdalah_offset
        self._attr_native_value = None

        cfg = hass.data[DOMAIN]["config"]
        self._tz = ZoneInfo(cfg["tzname"])
        self._geo = None

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()

        self._geo = await get_geo(self.hass)

        await self.async_update()

        # Minute lockstep like DayType
        self._register_listener(
            async_track_time_change(
                self.hass, self._publishing(self.async_update), second=0
            )
        )

        # Also re-evaluate at tzeis (sunset + offset)
        self._register_sunset(
            self.hass,
            self.async_update,
            offset=timedelta(minutes=self._havdalah_offset),
        )

        # Molad change can still force refresh
        self._register_listener(
            async_track_state_change_event(
                self.hass,
                ["sensor.yidcal_molad"],
                self._handle_molad_change,
            )
        )

    async def _handle_molad_change(self, event) -> None:
        await self.async_update()

    def _tzeis(self, d: date) -> datetime:
        """Rounded tzeis = sunset(d) + offset, Motzi-style."""
        sunset = sunset_for_date(geo=self._geo, tz=self._tz, base_date=d)
        return _round_ceil(sunset + timedelta(minutes=self._havdalah_offset))

    async def async_update(self, now: datetime | None = None) -> None:
        if not self._geo:
            return

        now_local = (now or dt_util.now()).astimezone(self._tz)
        today = now_local.date()

        # Match your Molad “base_date” rule near month start
        hd_now = PHebrewDate.from_pydate(today)
        base_date = (today - timedelta(days=15)) if hd_now.day < 3 else today

        try:
            rc = self.helper.get_rosh_chodesh_days(base_date)
            rc_gdays = list(rc.gdays or [])
        except Exception:
            rc_gdays = []

        if not rc_gdays:
            self._attr_native_value = "Not Rosh Chodesh Today"
            return

        # Month name from the RC day itself (pyluach Hebrew month name)
        month = PHebrewDate.from_pydate(rc_gdays[-1]).month_name(True)

        active_index: int | None = None

        # Each RC "day" is: tzeis(prev day) -> tzeis(this day)
        for i, gd in enumerate(rc_gdays):
            start = self._tzeis(gd - timedelta(days=1))
            end = self._tzeis(gd)
            if start <= now_local < end:
                active_index = i
                break

        if active_index is not None:
            if len(rc_gdays) == 1:
                val = f"ראש חודש {month}"
            else:
                prefix = ("א", "ב")[active_index] + "׳"
                val = f"{prefix} ד׳ראש חודש {month}"
        else:
            val = "Not Rosh Chodesh Today"

        self._attr_native_value = val

    @property
    def available(self) -> bool:
        return True
