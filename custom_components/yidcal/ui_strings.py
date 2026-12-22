"""Runtime UI language table for the YidCal config & options flows.

Single source of truth for every string the config/options flow shows.
The language is chosen *inside the flow* (see CONF_UI_LANGUAGE) rather
than being dictated by the user's Home Assistant profile language.

How this works
--------------
strings.json / translations/en.json are pure ICU *templates*: every
visible string is a bare "{token}". The real text is supplied at render
time via description_placeholders, built from the tables below. The HA
frontend passes description_placeholders into the lookups for step
title, step description, data.* labels, data_description.* helpers and
error.* messages, so all of them can be swapped at runtime.

Two constraints the frontend imposes -- both are load-bearing:

  1. MENU steps must have NO "title" key in the JSON. renderMenuHeader()
     is the one renderer that does NOT pass description_placeholders, so
     a "{title}" template there would render the literal text
     "Translation Error ...". Menu headings therefore live in
     "description" (which does take placeholders); the header falls back
     to the integration title, "YidCal".

  2. EVERY {token} present in a step's template MUST be supplied on
     EVERY render of that step, including error re-renders. A missing
     placeholder does not fall back -- intl-messageformat throws and the
     frontend prints "Translation Error ..." in place of the label.
     This is why config_flow.py funnels every async_show_form() through
     a single _form() helper that always attaches placeholders(step).

Adding a language: add it to UI_LANGUAGES + LANGUAGE_NAMES, then add the
key to every dict below. Nothing in strings.json needs to change.
"""

from __future__ import annotations

CONF_UI_LANGUAGE = "ui_language"

#: Fallback when the HA language gives us nothing to go on. Historically
#: translations/en.json held Yiddish, so every non-he / non-en-GB user
#: was already seeing Yiddish -- keep that behaviour for existing installs.
DEFAULT_UI_LANGUAGE = "yi"

UI_LANGUAGES = ("yi", "he", "en")

#: Shown in the language picker itself, so each is written in its own language.
LANGUAGE_NAMES = {
    "yi": "אידיש",
    "he": "עברית",
    "en": "English",
}


def guess_ui_language(hass) -> str:
    """Best-effort default for the language picker / pre-existing entries.

    NOTE: hass.config.language is the *server* language. The frontend
    translates against the *user profile* language, which the backend
    cannot see. So this is only a guess -- it decides the pre-selected
    default, never the final answer. The user always overrides it.
    """
    raw = (getattr(hass.config, "language", None) or "").strip().lower().replace("_", "-")
    if raw.startswith("he") or raw.startswith("iw"):   # iw = legacy Hebrew code
        return "he"
    if raw.startswith("yi") or raw.startswith("ji"):   # ji = legacy Yiddish code
        return "yi"
    if raw.startswith("en-gb"):
        # en-GB.json has always carried the English flow; don't flip those
        # users to Yiddish on upgrade.
        return "en"
    return DEFAULT_UI_LANGUAGE


# ---------------------------------------------------------------------------
# Field labels, helper texts, menu labels, errors.
# Extracted verbatim from the previous translations/{en,he,en-GB}.json --
# no wording changed.
# ---------------------------------------------------------------------------
LABELS = {
    "lbl_is_in_israel": {"yi": "אויב איר זענט אין ארץ ישראל, צייכנט דאס", "he": "אם אתה בישראל, סמן אפשרות זו", "en": "If you live in Israel, check this"},
    "lbl_strip_nikud": {"yi": "נעם אראפ די נְקֻודּוֹת", "he": "הסר ניקוד", "en": "Strip vowel points (nikud) from Hebrew text"},
    "lbl_candlelighting_offset": {"yi": "וויפיל מינוט פארן שקיעה איז הדלקת הנרות", "he": "כמה דקות לפני שקיעה להדלקת נרות", "en": "Minutes before sunset for candle lighting"},
    "lbl_havdalah_offset": {"yi": "וויפיל מינוט נאכן שקיעה איז מוצאי", "he": "כמה דקות אחרי שקיעה להבדלה", "en": "Minutes after sunset for Havdalah"},
    "lbl_tallis_tefilin_offset": {"yi": "וויפיל מינוט נאכן עלות איז טלית ותפילין", "he": "כמה דקות אחרי עלות השחר לטלית ותפילין", "en": "Minutes after dawn for tallis & tefilin"},
    "lbl_korbanos_yud_gimmel_midos": {"yi": "?ליינט מען קרבנות אום שלוש עשרה מדות", "he": "האם יש קריאת קרבנות במנחה של שלוש עשרה מידות?", "en": "Is Korbanos read at Mincha on Shlosh Esrei Middos?"},
    "lbl_mishne_torah_hoshana_rabba": {"yi": "?ליינט מען משנה תורה הושענא רבה ביינאכט", "he": "האם יש קריאת משנה תורה בליל הושענא רבה?", "en": "Is Mishneh Torah read on the night of Hoshana Rabba?"},
    "lbl_show_mevorchim_behab": {"yi": "?ווייזן מברכים בה״ב ביים ספעציעלן שבת סענסאר", "he": "האם להציג מברכים בה״ב בחיישן שבת מיוחדת?", "en": "Show מברכים בה״ב on the Special Shabbos sensor?"},
    "lbl_day_label_language": {"yi": "Full Display Sensor וויזוי דו ווילסט זעהן דעם טאג ביי די", "he": "כיצד להציג את שם היום בחיישן התצוגה המלאה (Full Display Sensor)", "en": "Day label language for the Full Display sensor"},
    "lbl_haftorah_minhag": {"yi": "הפטרה סענסאר מנהג", "he": "מנהג ההפטרה", "en": "Haftorah sensor minhag"},
    "dsc_haftorah_minhag": {"yi": "דאס טוישט נאר דעם סטעיט; ביידע מנהגים ווערן אלעמאל געוויזן ביי די אשכנזי / ספרדי אטריביוטן.", "he": "בוחר רק את המצב (state); שני המנהגים תמיד זמינים בתכונות אשכנזי / ספרדי.", "en": "Only picks the sensor's state — both minhagim are always published as the אשכנזי / ספרדי attributes."},
    "lbl_molad_language": {"yi": "אין וועלכע שפראך זאל דער מולד סענסאר ווייזן", "he": "באיזו שפה יוצג חיישן המולד", "en": "Language for the Molad sensor"},
    "dsc_molad_language": {"yi": "דאס טוישט נאר דעם סטעיט; ענגליש און Hebrew זענען אלעמאל דא ביי די English / Hebrew אטריביוטן.", "he": "בוחר רק את המצב (state); אנגלית ועברית תמיד זמינות בתכונות English / Hebrew.", "en": "Only picks the sensor's state — English and Hebrew renderings are always published as the English / Hebrew attributes."},
    "lbl_parsha_metzora_display": {"yi": "פרשת מצורע אדער פרשת טהרה", "he": "כיצד להציג את פרשת מצורע", "en": "How to display parshas Metzora"},
    "lbl_time_format": {"yi": "צייט־פארמאט (נאר פאר Simple Zmanim)", "he": "פורמט שעה (לזמני Simple Zmanim בלבד)", "en": "Time format (For Simple Zmanim only)"},
    "lbl_include_date": {"yi": "Full Display Sensor צולייגען די דעיט - ג׳ תמוז תשפ״ה צום", "he": "להוסיף את התאריך (לדוגמה: ג׳ תמוז תשפ״ה) לחיישן התצוגה המלאה (Full Display Sensor)", "en": "Include Hebrew date on the Full Display sensor"},
    "lbl_include_attribute_sensors": {"yi": "צולייגען באזונדערע סענסאָרס פאר די ימים טובים", "he": "יצירת חיישני־משנה נפרדים עבור ימי החג", "en": "Create separate sensors for holiday attributes"},
    "lbl_include_sefirah_short_in_full": {"yi": "Full Display Sensor צולייגען די קורצע ספירת העומר - ח' בעומר צום", "he": "הוספת ספירת העומר (קצר) לחיישן Full Display", "en": "Include short Sefiras HaOmer count on the Full Display sensor"},
    "lbl_enable_multiday_candles": {"yi": "צולייגען באזונדערע הדלקת הנרות סענסאָרס פאר 2טע/3טע נאכט", "he": "יצירת חיישני הדלקת נרות נפרדים עבור לילה 2/לילה 3", "en": "Create separate candle lighting sensors for Night 2/Night 3"},
    "lbl_enable_daf_hayomi": {"yi": "צולייגען דף היומי סענסאר", "he": "הוספת חיישן דף היומי", "en": "Create Daf HaYomi sensor"},
    "lbl_slichos_label_rollover": {"yi": "ווען זאל זיך די סליחות טאג טוישן", "he": "מתי מתחלף יום הסליחות", "en": "When should the Selichos label roll over"},
    "lbl_kiddush_levana_start": {"yi": "ווען הייבט זיך אן קידוש לבנה - ג' אדער ז' שלימים", "he": "מתי מתחיל זמן קידוש לבנה - ג' או ז' שלמים", "en": "When does Kiddush Levana begin - 3 (Gimmel) or 7 (Zayin) Shleimim"},
    "lbl_yom_kippur_katan_scope": {"yi": "יום כיפור קטן - וועלכע ערב ראש חודש", "he": "יום כיפור קטן - איזה ערב ראש חודש", "en": "Yom Kippur Katan - which Erev Rosh Chodesh"},
    "dsc_yom_kippur_katan_scope": {"yi": "דער יום כיפור קטן אטריביוט ביים יום טוב סענסאר גייט אן ביי עלות השחר און אויס ביי צאת הכוכבים. מען זאגט עס קיינמאל נישט ערב ראש חודש תשרי, כט ניסן, אדער ערב ראש חודש טבת (חנוכה).", "he": "המאפיין יום כיפור קטן בחיישן החגים נדלק בעלות השחר וכבה בצאת הכוכבים. לעולם אינו נאמר בערב ראש חודש תשרי, בכ\"ט ניסן, או בערב ראש חודש טבת (חנוכה).", "en": "The Yom Kippur Katan attribute on the Holiday sensor turns on at alos and off at tzeis. Never said on Erev Rosh Chodesh Tishrei, 29 Nisan, or Erev Rosh Chodesh Teves (Chanukah)."},
    "lbl_upcoming_lookahead_days": {"yi": "Upcoming Holiday Sensor וויפיל טעג פאראויס זאל קוקן די", "he": "כמה ימים קדימה יחפש חיישן 'החג הקרוב' (Upcoming Holiday Sensor)", "en": "Days to look ahead in the Upcoming Holiday sensor"},
    "lbl_enable_zmanim_lookup": {"yi": "צולייגען די זמנים Lookup & service call sensors", "he": "הוספת חיישן Zmanim Lookup ושירות yidcal.check_zmanim", "en": "Create the Zmanim Lookup sensor and yidcal.check_zmanim service"},
    "lbl_enable_luach_pdf": {"yi": "צולייגען די לוח PDF סערוויס", "he": "הוספת שירות יצירת לוח (PDF)", "en": "Create the Generate Luach (PDF) service"},
    "lbl_enable_yurtzeit_daily": {"yi": "צולייגען די טעגליכע יארצייטן סענסאר", "he": "הפעלת חיישן יארצייט יומי", "en": "Create daily Yahrtzeit sensor"},
    "note_setup_wait": {"yi": "נאכן ענדיגן דעם סטעפ ווערן אלע סענסארס אויפגעשטעלט. אויף א ראזבערי פאי קען דאס נעמען א מינוט אדער מער — ביטע ווארט און מאכט נישט צו דעם ווינדאו.", "he": "לאחר סיום שלב זה יוגדרו כל החיישנים. במחשב רספברי פיי זה עלול לקחת דקה או יותר — אנא המתן ואל תסגור את החלון.", "en": "After you finish this step, YidCal sets up all of its sensors. On a Raspberry Pi this can take a minute or more. Please wait and don't close this window."},
    "lbl_enable_weekly_yurtzeit": {"yi": "צולייגען די וועכנטליכע יארצייטן סענסאר", "he": "הפעלת חיישן יארצייט שבועי", "en": "Create weekly Yahrtzeit sensor"},
    "lbl_yurtzeit_databases": {"yi": "וועלכע יארצייטן דאטאבעיס(ן) צו ניצן", "he": "באילו מאגרי יארצייטים להשתמש", "en": "Which Yahrtzeit database(s) to use"},
    "lbl_enable_early_shabbos": {"yi": "עקטיוועט פריער שבת", "he": "הפעלת שבת מוקדמת", "en": "Enable early Shabbos"},
    "lbl_early_shabbos_mode": {"yi": "וויזוי צו רעכענען פריער שבת", "he": "אופן חישוב זמן תחילת שבת מוקדמת", "en": "How to calculate early Shabbos"},
    "lbl_early_shabbos_plag_method": {"yi": "וועלכן פּלג־שיטה צו נוצן", "he": "איזו שיטת פלג המנחה להשתמש", "en": "Which Plag method to use"},
    "lbl_early_shabbos_fixed_time": {"yi": "א געוויסע צייט פאר פריער שבת", "he": "שעת שעון קבועה לשבת מוקדמת", "en": "Fixed clock time for early Shabbos"},
    "lbl_early_shabbos_apply_rule": {"yi": "ווען זאל פריער שבת ווערן אפלייעד", "he": "מתי להחיל שבת מוקדמת", "en": "When should early Shabbos apply"},
    "lbl_early_shabbos_sunset_after": {"yi": "נאר ווען פרייטאג שקיעה איז נאך …", "he": "רק כאשר שקיעת יום שישי אחרי…", "en": "Only when Friday sunset is after…"},
    "lbl_enable_early_yomtov": {"yi": "עקטיוועט פריער יום טוב", "he": "הפעלת יום טוב מוקדם", "en": "Enable early Yom Tov"},
    "lbl_early_yomtov_mode": {"yi": "וויזוי צו רעכענען פריער יום טוב", "he": "אופן חישוב זמן תחילת יום טוב מוקדם", "en": "How to calculate early Yom Tov"},
    "lbl_early_yomtov_plag_method": {"yi": "וועלכן פּלג־שיטה צו נוצן", "he": "איזו שיטת פלג המנחה להשתמש", "en": "Which Plag method to use"},
    "lbl_early_yomtov_fixed_time": {"yi": "א געוויסע צייט פאר פריער יום טוב", "he": "שעת שעון קבועה ליום טוב מוקדם", "en": "Fixed clock time for early Yom Tov"},
    "lbl_early_yomtov_include": {"yi": "אויף וועלכע ימים טובים מעג מען פריער אננעמען", "he": "על אילו חגים להחיל יום טוב מוקדם", "en": "Which Yomim Tovim allow early acceptance"},
    "lbl_early_yomtov_allow_second_days": {"yi": "ערלויבן פריער אננעמען אויך אויף צווייטע טעג יום טוב", "he": "לאפשר יום טוב מוקדם גם ביום השני (בחו״ל)", "en": "Allow early acceptance on second days of Yom Tov"},
    "dsc_enable_multiday_candles": {"yi": "ווען דאס איז אנגעצינדן, בלייבט דער זמן ערב סענסאר אויף די ערשטע נאכט, און טוישט זיך הערשט 12 ביינאכט מוצאי.", "he": "כאשר מופעל, חיישן זמן ערב הופך לסטטי (לילה ראשון בלבד) ומתעדכן רק ב-12:00 AM במוצאי", "en": "When enabled, the Zman Erev sensor becomes static (Night 1 only) and only advances at 12:00 AM on Motzi night"},
    "dsc_enable_zmanim_lookup": {"yi": "צולייגען א sensor.yidcal_zmanim_lookup מיט א סערוויס yidcal.check_zmanim וואס מען קען רופן מיט א דאטום און עס וועט ווייזן די זמנים פון דעם טאג.", "he": "מוסיף את החיישן sensor.yidcal_zmanim_lookup ואת השירות yidcal.check_zmanim. ניתן להפעיל את השירות עם כל תאריך (עד ±100 שנים) והחיישן יתמלא בזמנים של אותו יום ובתווית יום עברית.", "en": "Adds sensor.yidcal_zmanim_lookup plus the yidcal.check_zmanim service. Call the service with any date (±100 years) and the sensor will populate with that day's zmanim and a Hebrew day label."},
    "dsc_enable_luach_pdf": {"yi": "לייגט צו די 'yidcal.generate_luach' סערוויס, וואס מאכט א לוח (PDF) פאר א געוויסע צייט און לייגט עס אריין אלץ א /config/www/yidcal-data/.", "he": "מוסיף את השירות yidcal.generate_luach שיוצר לוח להדפסה (PDF) עבור טווח תאריכים, ושומר אותו תחת /config/www/yidcal-data/.", "en": "Adds the yidcal.generate_luach service, which creates a printable luach (PDF) for a given date range and writes it under /config/www/yidcal-data/."},
    "lbl_luach_json_multiyear": {"yi": "האלטן די לוח JSON פאר עטליכע יארן", "he": "שמירת קובץ JSON של הלוח למספר שנים", "en": "Keep the luach JSON for several years"},
    "dsc_luach_json_multiyear": {"yi": "נארמאל האלט מען איין פייל פונעם יעצטיגן יאר. ווען דאס איז אנגעצינדן האלט מען אויך א באזונדערע פייל פאר איין יאר צוריק, און פאר די יארן פאראויס וואס איר קלויבט אויס דא אונטן. עס ארבעט נאר ווען די לוח סערוויס אויבן איז אנגעצינדן; יעדע פייל נעמט ארום איין מעגאבייט.", "he": "בדרך כלל נשמר קובץ אחד של השנה הנוכחית. כאשר מופעל, נשמר בנוסף קובץ נפרד לשנה אחת אחורה, ולמספר השנים קדימה שתבחר למטה. פועל רק כאשר שירות הלוח שלמעלה מופעל; כל קובץ תופס כמגה־בייט אחד.", "en": "YidCal always keeps one JSON for the current year. Turning this on also keeps a separate JSON for one year back and for the years ahead you pick below. Only works while the Luach PDF service above is enabled; each one is roughly 1MB."},
    "lbl_luach_json_years_ahead": {"yi": "וויפיל יארן פאראויס צו האלטן", "he": "כמה שנים קדימה לשמור", "en": "How many years ahead to keep"},
    "dsc_luach_json_years_ahead": {"yi": "אחוץ די איין יאר צוריק. פינף מיינט: איין יאר צוריק, דאס יעצטיגע יאר, און פינף יארן פאראויס — צוזאמען זיבן פיילס.", "he": "מלבד השנה האחת אחורה. הערך חמש פירושו: שנה אחת אחורה, השנה הנוכחית וחמש שנים קדימה — בסך הכל שבעה קבצים.", "en": "On top of the one year back. 5 means: one year back, the current year, and five years ahead — 7 files in total."},
    # ---- Calendars ----------------------------------------------------
    "lbl_enable_calendars": {"yi": "עקטיוועט די קאלענדערס", "he": "הפעלת לוחות השנה", "en": "Enable calendars"},
    "dsc_enable_calendars": {"yi": "ווען דאס איז אנגעצינדן ווערט געשאפן א באזונדערע דעווייס — YidCal — Calendars — מיט אלע קאלענדערס וואס איר האט אויסגעקליבן דא אונטן. ווען עס איז אויסגעלאשן ווערט די דעווייס נישט אנגעצינדן.", "he": "כאשר מופעל נוצר מכשיר נפרד — YidCal — Calendars — עם כל הלוחות שבחרת למטה. כאשר כבוי, המכשיר אינו נוצר כלל.", "en": "Creates a separate \"YidCal — Calendars\" device holding every calendar you pick below. When off, no calendar entities and no device are created."},
    "lbl_calendars": {"yi": "וועלכע קאלענדערס", "he": "אילו לוחות", "en": "Which calendars"},
    "dsc_calendars": {"yi": "דעיט ווייזט די Hebrew דעיט מיטן יום טוב ווען עס איז דא. יום טוב מאכט פון יעדן יום־טוב אטריביוט אן עווענט מיט די פונקטליכע צייט — פון 9:35 ביז ... — נישט קיין גאנצן־טאג עווענט.", "he": "\"תאריך\" מציג את התאריך העברי ואת החג כשיש. \"חגים\" הופך כל תכונת חג לאירוע בזמן המדויק שבו היא פעילה — מ-9:35 עד ... — ולא אירוע יום־שלם.", "en": "Date shows the Hebrew date plus the holiday when there is one. Holiday turns every holiday attribute into an event spanning exactly the time it is active — from 9:35 until … — not an all-day event."},
    "lbl_calendar_date_extras": {"yi": "צולייגען צו די דעיט קאלענדאר", "he": "תוספות ללוח התאריך", "en": "Add to the Date calendar"},
    "dsc_calendar_date_extras": {"yi": "ביידע צוזאמען גיט: י\"ג אב תשפ\"ו - ג' פרשת צו", "he": "שניהם יחד נותנים: י\"ג אב תשפ\"ו - ג' פרשת צו", "en": "Both together give \"י\"ג אב תשפ\"ו - ג' פרשת צו\"."},
    "lbl_calendar_zmanim": {"yi": "וועלכע זמנים זאלן באקומען א באזונדערן קאלענדאר", "he": "אילו זמנים יקבלו לוח נפרד", "en": "Which zmanim should get their own calendar"},
    "dsc_calendar_zmanim": {"yi": "יעדער זמן וואס איר קלויבט אויס באקומט זיין אייגענעם קאלענדאר מיט א טעגליכן עווענט אויף דער צייט.", "he": "כל זמן שתבחר יקבל לוח משלו עם אירוע יומי בשעה של אותו זמן.", "en": "Each zman you pick gets its own calendar entity with one timed event per day."},
    "menu_calendars": {"yi": "קאלענדערס", "he": "לוחות שנה", "en": "Calendars"},

    # ---- Alos HaShachar -----------------------------------------------
    "menu_zmanim": {"yi": "עלות השחר און טלית ותפילין", "he": "עלות השחר וטלית ותפילין", "en": "Alos HaShachar & Talis/Tefilin"},
    "lbl_alos_method": {"yi": "לויט וועלכע שיטה זאל גערעכנט ווערן עלות השחר", "he": "לפי איזו שיטה לחשב את עלות השחר", "en": "Which opinion Alos HaShachar follows"},
    "dsc_alos_method": {"yi": "דאס טוישט עלות און, אויב עס פאלגט, טלית ותפילין אין די טעגליכע סענסארס, זמני קאלענדערס, קומענדיגע זמני שבת און יום טוב און זמנים זוכן. אלע אנדערע מג\"א זמנים (סוף זמן ק\"ש, תפילה, מנחה גדולה/קטנה, פלג) בלייבן געראכנט פון נץ מינוס 72, אזוי אז די דראפדאון קען נישט אונטערשטעלן דיין לוח. אלע שיטות ווערן סיי ווי געוויזן אלץ אטריביוטן ביים עלות סענסאר.", "he": "משנה את זמן עלות השחר ואת זמן טלית ותפילין (אם הוא תלוי בו) בחיישנים היומיים, בלוחות הזמנים, בזמני שבת וחג ובחיפוש זמנים. כל שאר זמני מג\"א (סוף זמן ק\"ש, תפילה, מנחה גדולה/קטנה, פלג) ממשיכים להיחשב מנץ פחות 72, כך שהבחירה כאן אינה משנה את הלוח. כל השיטות מוצגות בכל מקרה כתכונות בחיישן העלות.", "en": "Applies to Alos and, if linked, Talis & Tefilin in daily sensors, zmanim calendars, upcoming zmanim and Zmanim Lookup. Every other MGA zman (Sof Zman Krias Shma, Tefilah, Mincha Gedola/Ketana, Plag) stays anchored to sunrise minus 72, so this dropdown cannot shift your luach. All opinions are published as attributes on the Alos sensor regardless."},
    "lbl_alos_extra_sensors": {"yi": "צולייגען עקסטערע עלות סענסארס", "he": "הוספת חיישני עלות נוספים", "en": "Extra Alos sensors"},
    "dsc_alos_extra_sensors": {"yi": "יעדע שיטה וואס איר קלויבט אויס באקומט איר א אייגענעם סענסאר, למשל sensor.yidcal_alos_16_1_degrees.", "he": "כל שיטה שתבחר תקבל חיישן משלה, לדוגמה sensor.yidcal_alos_16_1_degrees.", "en": "Each opinion you pick gets its own sensor, e.g. sensor.yidcal_alos_16_1_degrees."},
    "lbl_tallis_tefilin_base": {"yi": "פון וועלכן עלות זאל גערעכנט ווערן טלית ותפילין", "he": "מאיזה עלות לחשב את זמן טלית ותפילין", "en": "Which Alos the Talis & Tefilin offset counts from"},
    "sel_alos_follow_primary": {"yi": "פאלג דעם הויפט עלות", "he": "לפי עלות הראשי", "en": "Follow the main Alos setting"},
    "menu_general": {"yi": "אלגעמיינע סעטינגס", "he": "הגדרות כלליות", "en": "General settings"},
    "menu_yurtzeit": {"yi": "יארצייטן סענסאָרס", "he": "חיישני יארצייט", "en": "Yahrtzeit sensors"},
    "menu_early": {"yi": "פריער שבת / יום טוב", "he": "שבת / יום טוב מוקדמים", "en": "Early Shabbos / Yom Tov"},
    "menu_early_shabbos": {"yi": "פריער שבת", "he": "שבת מוקדמת", "en": "Early Shabbos"},
    "menu_early_yomtov": {"yi": "פריער יום טוב", "he": "יום טוב מוקדם", "en": "Early Yom Tov"},

    # ---- Fast Day Times -----------------------------------------------
    "menu_fast_times": {"yi": "תענית צייטן", "he": "זמני תעניות", "en": "Fast Day Times"},
    "note_fast_times": {"yi": "די צייטן זענען פאר די תענית טיימערס. אונטן קען מען אויסקלויבן אז דער יום טוב קאלענדער זאל זיי אויך נאכגיין. די תענית סענסארס, אנדערע קאלענדערס און לוח בלייבן ווי זיי זענען. יום כיפור טוישט זיך נישט.", "he": "הזמנים הם עבור טיימרי התענית. למטה אפשר לבחור שגם יומן החגים יעקוב אחריהם. חיישני התעניות, שאר היומנים והלוח המודפס נשארים כפי שהם. יום כיפור אינו משתנה.", "en": "These times are for the Fast Starts In / Fast Ends In timers. Below you can have the Holiday calendar follow them too. The fast sensors, other calendars and printed luach stay as they are. Yom Kippur is not affected."},
    "lbl_fast_minor_alos": {"yi": "תענית ציבור – ווען מען הייבט אן (עלות השחר)", "he": "תענית ציבור – תחילת הצום (עלות השחר)", "en": "Short fasts – start (Alos HaShachar)"},
    "lbl_fast_minor_tzeis": {"yi": "תענית ציבור – ווען מען פאסט אויס (צאת הכוכבים)", "he": "תענית ציבור – סוף הצום (צאת הכוכבים)", "en": "Short fasts – end (Tzeis HaKochavim)"},
    "lbl_fast_tisha_bav_tzeis": {"yi": "תשעה באב – ווען מען פאסט אויס (צאת הכוכבים)", "he": "תשעה באב – סוף הצום (צאת הכוכבים)", "en": "Tisha B'Av – end (Tzeis HaKochavim)"},
    "dsc_fast_minor_alos": {"yi": "צום גדליה, עשרה בטבת, תענית אסתר און שבעה עשר בתמוז.", "he": "צום גדליה, עשרה בטבת, תענית אסתר ושבעה עשר בתמוז.", "en": "Tzom Gedalya, Asara B'Teves, Ta'anis Esther and Shiva Asar B'Tamuz."},
    "dsc_fast_tisha_bav_tzeis": {"yi": "תשעה באב הייבט זיך אלעמאל אן ביי שקיעה.", "he": "תשעה באב מתחיל תמיד בשקיעה.", "en": "Tisha B'Av always starts at shkia."},
    "lbl_fast_times_scope": {"yi": "וואס זאל נאכגיין די צייטן", "he": "מה יעקוב אחרי הזמנים האלה", "en": "What follows these times"},
    "dsc_fast_times_scope": {"yi": "די תענית סענסארס (אן/אויס) בלייבן אלעמאל ביי די הבדלה מינוטן פון די אלגעמיינע סעטינגס, סיי וואס מען קלויבט אויס. אויטאמאציעס וואס גייען לויט זיי טוישן זיך נישט.", "he": "חיישני התעניות (פועל/כבוי) נשארים תמיד לפי דקות ההבדלה שבהגדרות הכלליות, בכל בחירה. אוטומציות שמבוססות עליהם אינן משתנות.", "en": "Either way, the fast on/off sensors always stay on the havdalah offset from the General settings. Automations that use them do not change."},
    "sel_fast_tzeis_havdalah": {"yi": "ווי דער הבדלה צייט (אלגעמיינע סעטינגס)", "he": "כמו זמן ההבדלה (הגדרות כלליות)", "en": "Same as the havdalah time (General settings)"},
    "err_select_db_required": {"yi": "אויב איר סעלעקט א יארצייט־סענסאר, דארפט איר אויסוועלן כאטש איין דאטאבעיס", "he": "אם הופעל חיישן יומי או שבועי – יש לבחור לפחות מאגר אחד", "en": "If you enable a Yahrtzeit sensor, you must select at least one database."},
}


# ---------------------------------------------------------------------------
# Step titles. Reuse the menu wording so a step's header matches the row
# that opened it.
# ---------------------------------------------------------------------------
TITLES = {
    "general": LABELS["menu_general"],
    "zmanim": LABELS["menu_zmanim"],
    "calendars": LABELS["menu_calendars"],
    "yurtzeit": LABELS["menu_yurtzeit"],
    "early_shabbos_yt": LABELS["menu_early"],
    "early_shabbos": LABELS["menu_early_shabbos"],
    "early_yomtov": LABELS["menu_early_yomtov"],
    "fast_times": LABELS["menu_fast_times"],
}

#: Menu step headings (menus have no title -- see module docstring).
MENU_DESC = {
    "language": {
        "yi": "**קלויבט אויס א שפראך פאר די סעטינגס**",
        "he": "**בחר שפה עבור מסך ההגדרות**",
        "en": "**Choose the language for these settings**",
    },
    "init": {"yi": "", "he": "", "en": ""},
    "early_shabbos_yt": TITLES["early_shabbos_yt"],
}

#: Label for the new language row in the options menu.
MENU_LANGUAGE = {
    "yi": "שפראך",
    "he": "שפה",
    "en": "Language",
}

#: Unit shown on the upcoming_lookahead_days slider.
UNIT_DAYS = {"yi": "טעג", "he": "ימים", "en": "days"}

#: Unit shown on the luach_json_years_ahead slider.
UNIT_YEARS = {"yi": "יאר", "he": "שנים", "en": "years"}


# ---------------------------------------------------------------------------
# Selector option labels.
#
# These were hard-coded single-language in config_flow.py. The Hebrew /
# Yiddish wording below is carried over verbatim; only the English column
# is new.
#
# >>> TODO(Yoel): the blocks marked NEEDS-YI-HE are English-only today.
# >>> Their yi/he columns currently repeat the English string, so nothing
# >>> changes until you fill them in. Naming is yours, not mine.
# ---------------------------------------------------------------------------
def _same(text: str) -> dict[str, str]:
    """Same string in every language (placeholder until translated)."""
    return {"yi": text, "he": text, "en": text}


SELECTORS: dict[str, list[tuple[str, dict[str, str]]]] = {
    "day_label_language": [
        ("yiddish", {"yi": "זונטאג, מאנטאג", "he": "זונטאג, מאנטאג", "en": "Yiddish — זונטאג, מאנטאג"}),
        ("hebrew",  {"yi": "יום א', יום ב", "he": "יום א', יום ב", "en": "Hebrew — יום א', יום ב"}),
        # Backed by sensor.yidcal_day_label_hebrew_full (full weekday).
        ("hebrew_full", {"yi": "יום ראשון, יום שני", "he": "יום ראשון, יום שני", "en": "Hebrew full — יום ראשון, יום שני"}),
    ],
    "molad_language": [
        ("yiddish", {"yi": "אידיש", "he": "אידיש", "en": "Yiddish"}),
        ("hebrew",  {"yi": "עברית", "he": "עברית", "en": "Hebrew"}),
        ("english", {"yi": "ענגליש", "he": "אנגלית", "en": "English"}),
    ],
    "haftorah_minhag": [
        ("ashkenazi", {"yi": "אשכנזי", "he": "אשכנזי", "en": "Ashkenazi"}),
        ("sephardi",  {"yi": "ספרדי", "he": "ספרדי", "en": "Sephardi"}),
    ],
    "parsha_metzora_display": [
        ("metzora", {"yi": "מצורע", "he": "מצורע", "en": "Metzora (מצורע)"}),
        ("tahara",  {"yi": "טהרה", "he": "טהרה", "en": "Tahara (טהרה)"}),
    ],
    "slichos_label_rollover": [
        ("havdalah", {"yi": "זמן הבדלה", "he": "זמן הבדלה", "en": "Havdalah time"}),
        ("midnight", {"yi": "חצות הלילה (12 AM)", "he": "חצות הלילה (12 AM)", "en": "Midnight (12 AM)"}),
    ],
    "kiddush_levana_start": [
        ("gimmel", {"yi": "ג' שלימים", "he": "ג' שלימים", "en": "3 (Gimmel) Shleimim"}),
        ("zayin",  {"yi": "ז' שלימים", "he": "ז' שלימים", "en": "7 (Zayin) Shleimim"}),
    ],
    "fast_times_scope": [
        ("timers", {"yi": "נאר די טיימערס", "he": "רק הטיימרים", "en": "Timers only"}),
        ("timers_calendar", {"yi": "די טיימערס און דער יום טוב קאלענדער", "he": "הטיימרים ויומן החגים", "en": "Timers + Holiday calendar"}),
    ],
    "yom_kippur_katan_scope": [
        ("elul", {"yi": "נאר ערב ראש חודש אלול", "he": "רק ערב ראש חודש אלול", "en": "Only Erev Rosh Chodesh Elul"}),
        ("all",  {"yi": "יעדע ערב ראש חודש וואס מען זאגט עס", "he": "כל ערב ראש חודש שאומרים אותו", "en": "Every Erev Rosh Chodesh it is said"}),
        ("all_but_cheshvan", {"yi": "יעדע ערב ראש חודש וואס מען זאגט עס, אחוץ חשון", "he": "כל ערב ראש חודש שאומרים אותו, חוץ מחשון", "en": "Every Erev Rosh Chodesh it is said, except Cheshvan"}),
    ],

    # ---- NEEDS-YI-HE --------------------------------------------------
    "time_format": [
        ("12", {"yi": "12 שעה (AM/PM)", "he": "12 שעות (AM/PM)", "en": "12-hour (AM/PM)"}),
        ("24", {"yi": "24 שעה", "he": "24 שעות", "en": "24-hour"}),
    ],
    "yurtzeit_databases": [
        ("standard", {"yi": "סטאנדארד", "he": "רגיל", "en": "Standard"}),
        ("satmar", {"yi": "סאטמאר", "he": "סאטמאר", "en": "Satmar"}),
    ],
    "early_mode": [
        ("plag", {"yi": "לויט פלג המנחה (וועכנטליך)", "he": "לפי פלג המנחה (שבועי)", "en": "By Plag Hamincha (weekly)"}),
        ("fixed", {"yi": "א געוויסע צייט (זייגער)", "he": "שעה קבועה (שעון)", "en": "Fixed time (clock)"}),
        ("disabled", {"yi": "אויסגעלאשן (נאר מאנועל)", "he": "מושבת (ידני בלבד)", "en": "Disabled (manual only)"}),
    ],
    "early_plag_method": [
        ("gra", {"yi": "גר״א (default)", "he": "גר״א (ברירת מחדל)", "en": "GRA (default)"}),
        ("ma", {"yi": "מגן אברהם (advanced)", "he": "מגן אברהם (מתקדם)", "en": "Magen Avraham (advanced)"}),
    ],
    "early_shabbos_apply_rule": [
        ("every_friday", {"yi": "יעדן פרייטאג", "he": "כל יום שישי", "en": "Every Friday"}),
        ("sunset_after", {"yi": "נאר ווען שקיעה איז נאך…", "he": "רק כאשר השקיעה אחרי…", "en": "Only when sunset is after…"}),
    ],
    "early_yomtov_include": [
        ("rosh_hashana", {"yi": "ראש השנה (נאר ערשטן טאג)", "he": "ראש השנה (יום א' בלבד)", "en": "Rosh Hashana (Day 1 only)"}),
        ("yom_kippur", {"yi": "יום כיפור", "he": "יום כיפור", "en": "Yom Kippur"}),
        ("sukkos", {"yi": "סוכות (נאר ערשטן טאג)", "he": "סוכות (יום א' בלבד)", "en": "Sukkos (Day 1 only)"}),
        ("shemini_atzeres", {"yi": "שמיני עצרת (נאר ערשטן טאג)", "he": "שמיני עצרת (יום א' בלבד)", "en": "Shemini Atzeres (first day only)"}),
        ("pesach_last_days", {"yi": "לעצטע טעג פסח (נאר שביעי)", "he": "ימים אחרונים של פסח (שביעי בלבד)", "en": "Last days of Pesach (Shvi'i only)"}),
        ("pesach_first_day", {"yi": "פסח ערשטן טאג (פריער אננעמען; סדר ביינאכט)", "he": "פסח יום א' (לקבל מוקדם; הסדר בלילה)", "en": "Pesach Day 1 (accept early; seder at night)"}),
        ("shavuos", {"yi": "שבועות (advanced)", "he": "שבועות (מתקדם)", "en": "Shavuos (advanced)"}),
    ],
    # -------------------------------------------------------------------
}


# ---------------------------------------------------------------------------
# Which fields live on which step. strings.json is GENERATED from this map
# (tools/build_flow_strings.py), so the templates and the placeholders can
# never drift apart.
# ---------------------------------------------------------------------------
_GENERAL_FIELDS = [
    "is_in_israel", "strip_nikud", "candlelighting_offset", "havdalah_offset",
    "korbanos_yud_gimmel_midos", "mishne_torah_hoshana_rabba",
    "show_mevorchim_behab",
    "day_label_language", "haftorah_minhag", "molad_language",
    "parsha_metzora_display", "time_format",
    "include_date", "include_attribute_sensors", "include_sefirah_short_in_full",
    "enable_multiday_candles", "enable_daf_hayomi", "slichos_label_rollover",
    "kiddush_levana_start", "yom_kippur_katan_scope",
    "upcoming_lookahead_days", "enable_zmanim_lookup",
]
_GENERAL_DESCS = [
    "haftorah_minhag", "molad_language",
    "enable_multiday_candles", "enable_zmanim_lookup",
    "yom_kippur_katan_scope",
]
#: Luach block on the General page — the service toggle plus the rolling
#: multi-year JSON window that rides on it.
_LUACH_FIELDS = [
    "enable_luach_pdf", "luach_json_multiyear", "luach_json_years_ahead",
]
_LUACH_DESCS = [
    "enable_luach_pdf", "luach_json_multiyear", "luach_json_years_ahead",
]
_CALENDAR_FIELDS = [
    "enable_calendars", "calendars", "calendar_date_extras", "calendar_zmanim",
]
_CALENDAR_DESCS = [
    "enable_calendars", "calendars", "calendar_date_extras", "calendar_zmanim",
]
_ZMANIM_FIELDS = [
    "alos_method", "alos_extra_sensors",
    "tallis_tefilin_offset", "tallis_tefilin_base",
]
_ZMANIM_DESCS = ["alos_method", "alos_extra_sensors"]
_YURTZEIT_FIELDS = ["enable_yurtzeit_daily", "enable_weekly_yurtzeit", "yurtzeit_databases"]

#: Every error token, attached to every form step so an error re-render can
#: never be missing its placeholder.
_ERROR_TOKENS = ["err_select_db_required"]

STEPS: dict[str, dict] = {
    # --- config flow ---
    "config.user":     {"kind": "menu", "menu": "language"},
    "config.general":  {"kind": "form", "title": "general",
                        "fields": _GENERAL_FIELDS + _LUACH_FIELDS,
                        "descs": _GENERAL_DESCS + _LUACH_DESCS},
    "config.zmanim":   {"kind": "form", "title": "zmanim",
                        "fields": _ZMANIM_FIELDS, "descs": _ZMANIM_DESCS},
    "config.calendars": {"kind": "form", "title": "calendars",
                         "fields": _CALENDAR_FIELDS, "descs": _CALENDAR_DESCS},
    "config.yurtzeit": {"kind": "form", "title": "yurtzeit",
                        "fields": _YURTZEIT_FIELDS, "descs": [], "note": "setup_wait"},

    # --- options flow ---
    "options.init":     {"kind": "menu", "menu": "init"},
    "options.language": {"kind": "menu", "menu": "language"},
    "options.general":  {"kind": "form", "title": "general",
                         "fields": _GENERAL_FIELDS + _LUACH_FIELDS,
                         "descs": _GENERAL_DESCS + _LUACH_DESCS},
    "options.zmanim":   {"kind": "form", "title": "zmanim",
                         "fields": _ZMANIM_FIELDS, "descs": _ZMANIM_DESCS},
    "options.calendars": {"kind": "form", "title": "calendars",
                          "fields": _CALENDAR_FIELDS, "descs": _CALENDAR_DESCS},
    "options.yurtzeit": {"kind": "form", "title": "yurtzeit",
                         "fields": _YURTZEIT_FIELDS, "descs": []},
    "options.early_shabbos_yt": {"kind": "menu", "menu": "early_shabbos_yt"},
    "options.early_shabbos": {"kind": "form", "title": "early_shabbos",
                              "fields": ["enable_early_shabbos", "early_shabbos_mode",
                                         "early_shabbos_plag_method", "early_shabbos_fixed_time",
                                         "early_shabbos_apply_rule", "early_shabbos_sunset_after"],
                              "descs": []},
    "options.fast_times": {"kind": "form", "title": "fast_times", "note": "fast_times",
                           "fields": ["fast_minor_alos", "fast_minor_tzeis", "fast_tisha_bav_tzeis", "fast_times_scope"],
                           "descs": ["fast_minor_alos", "fast_tisha_bav_tzeis", "fast_times_scope"]},
    "options.early_yomtov": {"kind": "form", "title": "early_yomtov",
                             "fields": ["enable_early_yomtov", "early_yomtov_mode",
                                        "early_yomtov_plag_method", "early_yomtov_fixed_time",
                                        "early_yomtov_include", "early_yomtov_allow_second_days"],
                             "descs": []},
}


# ---------------------------------------------------------------------------
# Public helpers
# ---------------------------------------------------------------------------
def _pick(table: dict[str, str], lang: str) -> str:
    return table.get(lang) or table.get(DEFAULT_UI_LANGUAGE) or ""


def t(token: str, lang: str) -> str:
    """One string, in `lang`."""
    return _pick(LABELS[token], lang)


def sel(key: str, lang: str) -> list[dict[str, str]]:
    """Selector options with explicit labels (bypasses HA translations)."""
    return [{"value": v, "label": _pick(lbl, lang)} for v, lbl in SELECTORS[key]]


def unit_days(lang: str) -> str:
    return _pick(UNIT_DAYS, lang)


def unit_years(lang: str) -> str:
    return _pick(UNIT_YEARS, lang)


def _pair_label(table: dict[str, tuple[str, str]], key: str, lang: str) -> str:
    """Label for a (hebrew, english) pair table keyed by option value.

    These lists live in const.py so the config flow and the platforms can
    share one definition, which is why they are here rather than in
    SELECTORS. yi/he take the Hebrew label as-is; English shows its own
    wording with the Hebrew alongside it.
    """
    heb, eng = table.get(key, (key, key))
    if lang != "en":
        return heb
    return f"{eng} — {heb}" if heb and heb != eng else eng


def zman_label(key: str, lang: str) -> str:
    """Label for one entry of ``const.ZMAN_CALENDAR_CHOICES``."""
    from .const import ZMAN_CALENDAR_BY_KEY

    return _pair_label(ZMAN_CALENDAR_BY_KEY, key, lang)


def calendar_label(key: str, lang: str) -> str:
    """Label for one entry of ``const.CALENDAR_CHOICES``.

    Unlike a zman, a calendar's Hebrew label is a translation rather than
    its canonical name, so the English one stands alone — appending the
    Hebrew would just make an already-descriptive row twice as long.
    """
    from .const import CALENDAR_BY_KEY

    heb, eng = CALENDAR_BY_KEY.get(key, (key, key))
    return eng if lang == "en" else heb


def calendar_extra_label(key: str, lang: str) -> str:
    """Label for one entry of ``const.CALENDAR_DATE_EXTRA_CHOICES``."""
    from .const import CALENDAR_DATE_EXTRA_BY_KEY

    heb, eng = CALENDAR_DATE_EXTRA_BY_KEY.get(key, (key, key))
    return eng if lang == "en" else heb


def alos_label(option, lang: str) -> str:
    """Label for one ``alos_options.AlosOption``."""
    return option.english if lang == "en" else option.hebrew


def fast_tzeis_havdalah(lang: str) -> str:
    """Label for the Fast Day Times 'same as havdalah' tzeis choice."""
    return t("sel_fast_tzeis_havdalah", lang)


def alos_follow_primary(lang: str) -> str:
    """Label for the Talis-base 'follow the main Alos' choice."""
    return t("sel_alos_follow_primary", lang)


def menu_language(lang: str) -> str:
    """Label for the Language row in the options menu."""
    return _pick(MENU_LANGUAGE, lang)


def placeholders(step: str, lang: str) -> dict[str, str]:
    """EVERY token in `step`'s template. Must never omit one."""
    spec = STEPS[step]
    out: dict[str, str] = {}

    if spec["kind"] == "menu":
        out["desc"] = _pick(MENU_DESC[spec["menu"]], lang)
        return out

    out["title"] = _pick(TITLES[spec["title"]], lang) if spec.get("title") else ""
    # A step-level note: the config flow's last step warns that the setup
    # after it can take a while. Empty on every other form step.
    out["desc"] = t(f"note_{spec['note']}", lang) if spec.get("note") else ""
    for f in spec["fields"]:
        out[f"lbl_{f}"] = t(f"lbl_{f}", lang)
    for f in spec["descs"]:
        out[f"dsc_{f}"] = t(f"dsc_{f}", lang)
    for e in _ERROR_TOKENS:
        out[e] = t(e, lang)
    return out


def menu_labels(keys: dict[str, str], lang: str) -> dict[str, str]:
    """{step_id: token} -> {step_id: localized label}. Dict menu_options are
    used verbatim by the frontend, so no translation keys are involved."""
    return {step_id: t(token, lang) for step_id, token in keys.items()}
