"""Einrichtungs- und Optionsdialog."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import (
    ALL_MONTHS,
    CAL_LOGIC_BLOCK,
    CAL_LOGIC_ONLY,
    CONF_CALENDAR_LOGIC,
    CONF_CALENDARS,
    CONF_CHECK_FEEDBACK,
    CONF_FEEDBACK_RETRIES,
    CONF_FEEDBACK_WAIT,
    CONF_KNX_ADDRESS,
    CONF_KNX_FEEDBACK,
    CONF_MONTHS,
    CONF_NOTIFY,
    CONF_OUTPUT_ENTITIES,
    CONF_RESEND_AUS,
    CONF_RESEND_AUTO,
    CONF_RESEND_HAND,
    CONF_RESEND_MINUTE,
    CONF_SCHEDULE,
    DEFAULTS,
    DOMAIN,
)
from .controller import parse_knx_addresses

OUTPUT_DOMAINS = ["switch", "light", "input_boolean", "fan"]
FEEDBACK_DOMAINS = ["binary_sensor", "switch", "light"]


def _output_schema() -> dict:
    return {
        vol.Required(CONF_SCHEDULE): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="schedule")
        ),
        vol.Optional(CONF_OUTPUT_ENTITIES): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=OUTPUT_DOMAINS, multiple=True)
        ),
        vol.Optional(CONF_KNX_ADDRESS): selector.TextSelector(),
        vol.Optional(CONF_KNX_FEEDBACK): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=FEEDBACK_DOMAINS)
        ),
    }


def _settings_schema() -> dict:
    return {
        vol.Optional(CONF_MONTHS, default=ALL_MONTHS): selector.SelectSelector(
            selector.SelectSelectorConfig(
                options=ALL_MONTHS,
                multiple=True,
                mode=selector.SelectSelectorMode.LIST,
                translation_key="months",
            )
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


def _validate(user_input: dict[str, Any]) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not user_input.get(CONF_OUTPUT_ENTITIES) and not parse_knx_addresses(
        user_input.get(CONF_KNX_ADDRESS)
    ):
        errors["base"] = "no_output"
    for addr in parse_knx_addresses(user_input.get(CONF_KNX_ADDRESS)):
        parts = addr.split("/")
        if len(parts) not in (2, 3) or not all(p.isdigit() for p in parts):
            errors[CONF_KNX_ADDRESS] = "invalid_address"
    return errors


def _clean(user_input: dict[str, Any]) -> dict[str, Any]:
    data = dict(user_input)
    for key in (CONF_FEEDBACK_WAIT, CONF_FEEDBACK_RETRIES, CONF_RESEND_MINUTE):
        if key in data:
            data[key] = int(data[key])
    return data


class HandAutoAusConfigFlow(ConfigFlow, domain=DOMAIN):
    """Neuen Ausgang einrichten."""

    VERSION = 1

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(user_input)
            if not errors:
                name = user_input.pop(CONF_NAME)
                return self.async_create_entry(
                    title=name, data={}, options={**DEFAULTS, **_clean(user_input)}
                )
        schema = vol.Schema({vol.Required(CONF_NAME): selector.TextSelector(), **_output_schema()})
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or {}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return HandAutoAusOptionsFlow()


class HandAutoAusOptionsFlow(OptionsFlow):
    """Ausgang und Einstellungen ändern."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            errors = _validate(user_input)
            if not errors:
                return self.async_create_entry(data=_clean(user_input))
        schema = vol.Schema({**_output_schema(), **_settings_schema()})
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                schema, user_input or dict(self.config_entry.options)
            ),
            errors=errors,
        )
