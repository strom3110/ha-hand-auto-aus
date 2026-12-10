"""Einrichtung der Gruppe, Optionen und Ausgänge (Subentries)."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    CAL_LOGIC_BLOCK,
    CAL_LOGIC_ONLY,
    CONF_ALLOWED_USERS,
    CONF_CALENDAR_LOGIC,
    CONF_CALENDARS,
    CONF_CHECK_FEEDBACK,
    CONF_ERROR_STOP,
    CONF_FEEDBACK_RETRIES,
    CONF_FEEDBACK_WAIT,
    CONF_KNX_ADDRESS,
    CONF_KNX_FEEDBACK,
    CONF_NOTIFY,
    CONF_OUTPUT_ENTITIES,
    CONF_RESEND_AUS,
    CONF_RESEND_AUTO,
    CONF_RESEND_HAND,
    CONF_RESEND_MINUTE,
    CONF_SCHEDULE,
    DEFAULTS,
    DOMAIN,
    MODE_AUS,
    MODE_AUTO,
    MODE_HAND,
    MODE_MANUELL,
    SUBENTRY_AUSGANG,
    WEEKDAY_KEYS,
    WEEKEND_PREFIX,
    WINDOWS,
)
from .controller import parse_knx_addresses

OUTPUT_DOMAINS = ["switch", "light", "input_boolean", "fan"]
FEEDBACK_DOMAINS = ["binary_sensor", "switch", "light"]


def _schedule_schema() -> dict:
    return {
        vol.Optional(CONF_SCHEDULE): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="schedule")
        ),
    }


def _ausgang_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_NAME): selector.TextSelector(),
            vol.Optional(CONF_KNX_ADDRESS): selector.TextSelector(),
            vol.Optional(CONF_KNX_FEEDBACK): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=FEEDBACK_DOMAINS)
            ),
            vol.Optional(CONF_OUTPUT_ENTITIES): selector.EntitySelector(
                selector.EntitySelectorConfig(domain=OUTPUT_DOMAINS, multiple=True)
            ),
        }
    )


def _settings_schema(users: list[selector.SelectOptionDict]) -> dict:
    return {
        vol.Optional(CONF_ALLOWED_USERS, default=[]): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=users, multiple=True, mode=selector.SelectSelectorMode.LIST
            )
        ),
        vol.Optional(CONF_ERROR_STOP, default=3): selector.NumberSelector(
            selector.NumberSelectorConfig(min=0, max=10, step=1, mode=selector.NumberSelectorMode.BOX)
        ),
        vol.Optional(CONF_CALENDARS): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="calendar", multiple=True)
        ),
        vol.Optional(CONF_CALENDAR_LOGIC, default=CAL_LOGIC_BLOCK): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=[CAL_LOGIC_BLOCK, CAL_LOGIC_ONLY],
                mode=selector.SelectSelectorMode.LIST,
                translation_key="calendar_logic",
            )
        ),
        vol.Optional(CONF_CHECK_FEEDBACK, default=True): selector.BooleanSelector(),
        vol.Optional(CONF_FEEDBACK_WAIT, default=5): selector.NumberSelector(
            selector.NumberSelectorConfig(
                min=1, max=60, step=1, unit_of_measurement="s",
                mode=selector.NumberSelectorMode.BOX,
            )
        ),
        vol.Optional(CONF_FEEDBACK_RETRIES, default=2): selector.NumberSelector(
            selector.NumberSelectorConfig(min=0, max=5, step=1, mode=selector.NumberSelectorMode.BOX)
        ),
        vol.Optional(CONF_NOTIFY, default=True): selector.BooleanSelector(),
        vol.Optional(CONF_RESEND_HAND, default=True): selector.BooleanSelector(),
        vol.Optional(CONF_RESEND_AUTO, default=True): selector.BooleanSelector(),
        vol.Optional(CONF_RESEND_AUS, default=True): selector.BooleanSelector(),
        vol.Optional(CONF_RESEND_MINUTE, default=0): selector.NumberSelector(
            selector.NumberSelectorConfig(min=0, max=59, step=1, mode=selector.NumberSelectorMode.BOX)
        ),
    }


def _validate_ausgang(user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    addresses = parse_knx_addresses(user_input.get(CONF_KNX_ADDRESS))
    if not user_input.get(CONF_OUTPUT_ENTITIES) and not addresses:
        errors["base"] = "no_output"
    for addr in addresses:
        parts = addr.split("/")
        if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
            errors[CONF_KNX_ADDRESS] = "invalid_address"
    return errors


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    data = dict(user_input)
    for key in (CONF_FEEDBACK_WAIT, CONF_FEEDBACK_RETRIES, CONF_RESEND_MINUTE, CONF_ERROR_STOP):
        if key in data:
            data[key] = int(data[key])
    return data


# ----------------------------------------------------------- Assistent: Zeiten
DAY_LABELS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
START_TIMES = "start_zeiten"
START_WEEKDAYS = "start_wochentage"
START_MODE = "start_modus"
ARTEN = ["knx", "entitaet"]


def _hm(value: Any) -> str:
    return str(value or "")[:5]


def _zeiten_schema(defaults: dict[str, str], wochenende_frage: bool) -> vol.Schema:
    time_sel = selector.TimeSelector()
    fields: dict = {
        vol.Required("zeit_1_ein", default=defaults.get("zeit_1_ein", "05:30:00")): time_sel,
        vol.Required("zeit_1_aus", default=defaults.get("zeit_1_aus", "09:00:00")): time_sel,
        vol.Optional("zeit_2_ein", description={"suggested_value": defaults.get("zeit_2_ein")}): time_sel,
        vol.Optional("zeit_2_aus", description={"suggested_value": defaults.get("zeit_2_aus")}): time_sel,
    }
    if wochenende_frage:
        fields[vol.Required("wochentage", default=list(WEEKDAY_KEYS))] = selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=WEEKDAY_KEYS,
                multiple=True,
                mode=selector.SelectSelectorMode.LIST,
                translation_key="wochentage",
            )
        )
        fields[vol.Optional("wochenende_anders", default=False)] = selector.BooleanSelector()
    return vol.Schema(fields)


def _check_zeiten(user_input: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    """Zeiten prüfen und normalisieren; ein leeres zweites Fenster ist abgeschaltet (00:00–00:00)."""
    errors: dict[str, str] = {}
    times: dict[str, str] = {}
    for on, off in WINDOWS:
        a, b = user_input.get(on), user_input.get(off)
        if on == "zeit_2_ein" and not a and not b:
            times[on] = times[off] = "00:00:00"
            continue
        if not a or not b:
            errors[on if not a else off] = "zeit_fehlt"
            continue
        if _hm(a) == _hm(b):
            errors[off] = "zeit_gleich"
        times[on], times[off] = f"{_hm(a)}:00", f"{_hm(b)}:00"
    return times, errors


def _fenster_text(times: dict[str, str], prefix: str = "") -> str:
    parts = []
    for on, off in WINDOWS:
        a, b = times.get(prefix + on, ""), times.get(prefix + off, "")
        if a and _hm(a) != _hm(b):
            parts.append(f"{_hm(a)}–{_hm(b)}")
    return " und ".join(parts) or "keine Schaltzeit"


def _ausgang_type_schema(art: str) -> vol.Schema:
    """Formular für die erste bzw. eine weitere Steckdose, je nach Art."""
    fields: dict = {vol.Required(CONF_NAME): selector.TextSelector()}
    if art == "knx":
        fields[vol.Required(CONF_KNX_ADDRESS)] = selector.TextSelector()
        fields[vol.Optional(CONF_KNX_FEEDBACK)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=FEEDBACK_DOMAINS)
        )
    else:
        fields[vol.Required(CONF_OUTPUT_ENTITIES)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=OUTPUT_DOMAINS, multiple=True)
        )
    return vol.Schema(fields)


class HandAutoAusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Neue Gruppe Schritt für Schritt einrichten (Assistent)."""

    VERSION = 2

    def __init__(self) -> None:
        self._name = ""
        self._times: dict[str, str] = {}
        self._weekdays: list[str] = list(WEEKDAY_KEYS)
        self._weekend_diff = False
        self._ausgang: dict[str, Any] | None = None

    # Schritt 1 – Name
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            name = user_input[CONF_NAME].strip()
            if any(e.title.lower() == name.lower() for e in self._async_current_entries()):
                errors[CONF_NAME] = "name_vorhanden"
            elif name:
                self._name = name
                return await self.async_step_zeiten()
            else:
                errors[CONF_NAME] = "name_fehlt"
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema({vol.Required(CONF_NAME): selector.TextSelector()}), user_input or {}
            ),
            errors=errors,
        )

    # Schritt 2 – Wann soll eingeschaltet werden?
    async def async_step_zeiten(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            times, errors = _check_zeiten(user_input)
            if not user_input.get("wochentage"):
                errors["wochentage"] = "kein_tag"
            if not errors:
                self._times = times
                self._weekdays = list(user_input["wochentage"])
                self._weekend_diff = bool(user_input.get("wochenende_anders"))
                if self._weekend_diff:
                    return await self.async_step_wochenende()
                self._times.update({WEEKEND_PREFIX + k: v for k, v in times.items()})
                return await self.async_step_steckdose()
        return self.async_show_form(
            step_id="zeiten",
            data_schema=self.add_suggested_values_to_schema(_zeiten_schema({}, True), user_input or {}),
            errors=errors,
            description_placeholders={"name": self._name},
        )

    # Schritt 2b – andere Zeiten am Wochenende
    async def async_step_wochenende(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            times, errors = _check_zeiten(user_input)
            if not errors:
                self._times.update({WEEKEND_PREFIX + k: v for k, v in times.items()})
                return await self.async_step_steckdose()
        return self.async_show_form(
            step_id="wochenende",
            data_schema=self.add_suggested_values_to_schema(
                _zeiten_schema(self._times, False), user_input or {}
            ),
            errors=errors,
            description_placeholders={"werktag": _fenster_text(self._times)},
        )

    # Schritt 3 – erste Steckdose: Art wählen
    async def async_step_steckdose(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return self.async_show_menu(
            step_id="steckdose",
            menu_options=["steckdose_knx", "steckdose_entitaet", "fertig"],
            description_placeholders={"name": self._name},
        )

    async def async_step_steckdose_knx(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        return await self._ausgang_step("steckdose_knx", "knx", user_input)

    async def async_step_steckdose_entitaet(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._ausgang_step("steckdose_entitaet", "entitaet", user_input)

    async def _ausgang_step(
        self, step_id: str, art: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_ausgang(user_input)
            if not errors:
                self._ausgang = user_input
                return await self.async_step_fertig()
        return self.async_show_form(
            step_id=step_id,
            data_schema=self.add_suggested_values_to_schema(_ausgang_type_schema(art), user_input or {}),
            errors=errors,
        )

    # Schritt 4 – Zusammenfassung und Start-Betriebsart
    async def async_step_fertig(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            subentries = []
            if self._ausgang:
                subentries.append(
                    {
                        "subentry_type": SUBENTRY_AUSGANG,
                        "title": self._ausgang[CONF_NAME],
                        "data": dict(self._ausgang),
                        "unique_id": None,
                    }
                )
            return self.async_create_entry(
                title=self._name,
                data={
                    START_TIMES: self._times,
                    START_WEEKDAYS: self._weekdays,
                    START_MODE: user_input.get(START_MODE, MODE_AUTO),
                },
                options=dict(DEFAULTS),
                subentries=subentries,
            )
        tage = (
            "jeden Tag"
            if len(self._weekdays) == 7
            else ", ".join(DAY_LABELS[WEEKDAY_KEYS.index(k)] for k in WEEKDAY_KEYS if k in self._weekdays)
        )
        zeiten = (
            f"Mo–Fr {_fenster_text(self._times)}, Sa/So {_fenster_text(self._times, WEEKEND_PREFIX)}"
            if self._weekend_diff
            else _fenster_text(self._times)
        )
        if self._ausgang:
            a = self._ausgang
            ziel = a.get(CONF_KNX_ADDRESS) or ", ".join(a.get(CONF_OUTPUT_ENTITIES) or [])
            steckdose = f"{a[CONF_NAME]} ({ziel})"
        else:
            steckdose = "noch keine – später über „Steckdose hinzufügen“"
        return self.async_show_form(
            step_id="fertig",
            data_schema=vol.Schema(
                {
                    vol.Required(START_MODE, default=MODE_AUTO): selector.SelectSelector(
                        selector.SelectSelectorConfig(
                            options=[MODE_AUTO, MODE_HAND, MODE_AUS, MODE_MANUELL],
                            mode=selector.SelectSelectorMode.LIST,
                            translation_key="start_modus",
                        )
                    )
                }
            ),
            description_placeholders={
                "name": self._name,
                "zeiten": zeiten,
                "tage": tage,
                "steckdose": steckdose,
            },
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HandAutoAusOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_AUSGANG: AusgangSubentryFlow}


class HandAutoAusOptionsFlow(OptionsFlow):
    """Zeitplan-Quelle, Kalender, Rückmeldung und stündliches Senden der Gruppe."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=_clean(user_input))
        users = [
            selector.SelectOptionDict(value=u.id, label=u.name or u.id)
            for u in await self.hass.auth.async_get_users()
            if not u.system_generated and u.is_active
        ]
        users.sort(key=lambda o: o["label"].lower())
        schema = vol.Schema({**_schedule_schema(), **_settings_schema(users)})
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, dict(self.config_entry.options)),
        )


class AusgangSubentryFlow(ConfigSubentryFlow):
    """Ausgang (Steckdose) hinzufügen oder ändern."""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return self.async_show_menu(
            step_id="user",
            menu_options=["knx", "entitaet"],
            description_placeholders={"gruppe": self._get_entry().title},
        )

    async def async_step_knx(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._add("knx", user_input)

    async def async_step_entitaet(self, user_input: dict[str, Any] | None = None) -> SubentryFlowResult:
        return await self._add("entitaet", user_input)

    async def _add(self, art: str, user_input: dict[str, Any] | None) -> SubentryFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_ausgang(user_input)
            if not errors:
                return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)
        return self.async_show_form(
            step_id=art,
            data_schema=self.add_suggested_values_to_schema(_ausgang_type_schema(art), user_input or {}),
            errors=errors,
            description_placeholders={"gruppe": self._get_entry().title},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_ausgang(user_input)
            if not errors:
                return self.async_update_and_abort(
                    self._get_entry(), subentry, title=user_input[CONF_NAME], data=user_input
                )
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                _ausgang_schema(), user_input or dict(subentry.data)
            ),
            errors=errors,
        )
