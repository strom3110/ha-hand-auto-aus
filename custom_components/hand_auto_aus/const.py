"""Konstanten für Hand / Automatik / Aus."""

from __future__ import annotations

DOMAIN = "hand_auto_aus"

# Betriebsarten (Zustandswerte der Select-Entität; Anzeige über Übersetzungen)
MODE_HAND = "hand"
MODE_AUTO = "auto"
MODE_AUS = "aus"
MODE_MANUELL = "manuell"
MODES = [MODE_HAND, MODE_AUTO, MODE_AUS, MODE_MANUELL]
# Ausgang: zusätzlich "wie Gruppe"
MODE_GRUPPE = "gruppe"
OUTPUT_MODES = [MODE_GRUPPE, MODE_HAND, MODE_AUTO, MODE_AUS, MODE_MANUELL]

SUBENTRY_AUSGANG = "ausgang"

# Optionen
CONF_SCHEDULE = "schedule_entity"
CONF_OUTPUT_ENTITIES = "output_entities"
CONF_KNX_ADDRESS = "knx_address"
CONF_KNX_FEEDBACK = "knx_feedback"
CONF_MONTHS = "months"
CONF_CALENDARS = "calendars"
CONF_CALENDAR_LOGIC = "calendar_logic"
CONF_CHECK_FEEDBACK = "check_feedback"
CONF_FEEDBACK_WAIT = "feedback_wait"
CONF_FEEDBACK_RETRIES = "feedback_retries"
CONF_NOTIFY = "notify_on_error"
CONF_RESEND_HAND = "resend_hand"
CONF_RESEND_AUTO = "resend_auto"
CONF_RESEND_AUS = "resend_aus"
CONF_RESEND_MINUTE = "resend_minute"
CONF_ALLOWED_USERS = "erlaubte_benutzer"
CONF_ERROR_STOP = "fehlerstopp"

CAL_LOGIC_BLOCK = "sperren"
CAL_LOGIC_ONLY = "nur_termin"

ALL_MONTHS = [str(m) for m in range(1, 13)]

DEFAULTS: dict = {
    CONF_MONTHS: ALL_MONTHS,
    CONF_CALENDARS: [],
    CONF_CALENDAR_LOGIC: CAL_LOGIC_BLOCK,
    CONF_CHECK_FEEDBACK: True,
    CONF_FEEDBACK_WAIT: 5,
    CONF_FEEDBACK_RETRIES: 2,
    CONF_NOTIFY: True,
    CONF_RESEND_HAND: True,
    CONF_RESEND_AUTO: True,
    CONF_RESEND_AUS: True,
    CONF_RESEND_MINUTE: 0,
    CONF_ALLOWED_USERS: [],
    CONF_ERROR_STOP: 3,
}

STARTUP_DELAY = 30  # Sekunden nach HA-Start, bis KNX verbunden ist

# Eigene Schaltzeiten (wenn kein Zeitplan-Helfer gewählt ist)
# Werktag (Mo–Fr): zeit_*, Wochenende (Sa, So): wochenende_zeit_*
WEEKEND_PREFIX = "wochenende_"
WORKDAY_TIME_KEYS = ["zeit_1_ein", "zeit_1_aus", "zeit_2_ein", "zeit_2_aus"]
WEEKEND_TIME_KEYS = [WEEKEND_PREFIX + k for k in WORKDAY_TIME_KEYS]
TIME_KEYS = WORKDAY_TIME_KEYS + WEEKEND_TIME_KEYS
_DEFAULT_WORKDAY = {
    "zeit_1_ein": "05:30:00",
    "zeit_1_aus": "09:00:00",
    "zeit_2_ein": "16:00:00",
    "zeit_2_aus": "22:30:00",
}
DEFAULT_TIMES = {
    **_DEFAULT_WORKDAY,
    **{WEEKEND_PREFIX + k: v for k, v in _DEFAULT_WORKDAY.items()},
}
WINDOWS = [("zeit_1_ein", "zeit_1_aus"), ("zeit_2_ein", "zeit_2_aus")]
WEEKDAY_KEYS = [
    "montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag",
]
MONTH_KEYS = [
    "januar", "februar", "maerz", "april", "mai", "juni",
    "juli", "august", "september", "oktober", "november", "dezember",
]

# Dashboard-Karte
CARD_FILE = "hand-auto-aus-karten.js"
CARD_URL = f"/{DOMAIN}/{CARD_FILE}"
VERSION = "1.7.0b1"

# Protokoll
LOG_MAX = 1000
DATA_LOG = "protokoll"

# Wiederholung (pro Gruppe, gespeichert im Store der Gruppe)
WDH_DEFAULT: dict = {
    "intervall": 1,  # alle N Wochen
    "referenz": None,  # Montag der ersten aktiven Woche (ISO-Datum)
    "ab": None,  # gültig ab (ISO-Datum)
    "bis": None,  # gültig bis (ISO-Datum)
    "ausnahmen": [],  # ausgelassene Tage (ISO-Daten)
}
