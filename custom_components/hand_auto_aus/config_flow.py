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
    SUBENTRY_AUSGANG,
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


class HandAutoAusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Neue Gruppe (gemeinsamer Zeitplan) einrichten."""

    VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            name = user_input.pop(CONF_NAME)
            return self.async_create_entry(title=name, data={}, options={**DEFAULTS, **user_input})
        schema = vol.Schema({vol.Required(CONF_NAME): selector.TextSelector(), **_schedule_schema()})
        return self.async_show_form(step_id="user", data_schema=schema)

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
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate_ausgang(user_input)
            if not errors:
                return self.async_create_entry(title=user_input[CONF_NAME], data=user_input)
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(_ausgang_schema(), user_input or {}),
            errors=errors,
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
