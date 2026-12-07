"""Konstanten für Hand / Automatik / Aus."""

from __future__ import annotations

DOMAIN = "hand_auto_aus"

# Betriebsarten (Zustandswerte der Select-Entität; Anzeige über Übersetzungen)
MODE_HAND = "hand"
MODE_AUTO = "auto"
MODE_AUS = "aus"
MODE_MANUELL = "manuell"
MODES = [MODE_HAND, MODE_AUTO, MODE_AUS, MODE_MANUELL]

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
}

STARTUP_DELAY = 30  # Sekunden nach HA-Start, bis KNX verbunden ist

# Eigene Schaltzeiten (wenn kein Zeitplan-Helfer gewählt ist)
TIME_KEYS = ["zeit_1_ein", "zeit_1_aus", "zeit_2_ein", "zeit_2_aus"]
DEFAULT_TIMES = {
    "zeit_1_ein": "05:30:00",
    "zeit_1_aus": "09:00:00",
    "zeit_2_ein": "16:00:00",
    "zeit_2_aus": "22:30:00",
}
WINDOWS = [("zeit_1_ein", "zeit_1_aus"), ("zeit_2_ein", "zeit_2_aus")]
WEEKDAY_KEYS = [
    "montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag",
]
MONTH_KEYS = [
    "januar", "februar", "maerz", "april", "mai", "juni",
    "juli", "august", "september", "oktober", "november", "dezember",
]
