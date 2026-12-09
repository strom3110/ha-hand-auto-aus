"""Schalter für Wochentage und Monate der Automatik."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import STATE_OFF, STATE_ON, EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HandAutoAusConfigEntry
from .const import MONTH_KEYS, WEEKDAY_KEYS
from .entity import HandAutoAusEntity, _user


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HandAutoAusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    controller = entry.runtime_data
    entities: list[SwitchEntity] = []
    if controller.uses_own_times:
        entities += [TagSchalter(controller, key, "weekday") for key in WEEKDAY_KEYS]
    entities += [TagSchalter(controller, key, "month") for key in MONTH_KEYS]
    async_add_entities(entities)


class TagSchalter(HandAutoAusEntity, SwitchEntity, RestoreEntity):
    """Wochentag oder Monat für die Automatik freigeben."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller, key: str, kind: str) -> None:
        super().__init__(controller, key)
        self._key = key
        self._kind = kind
        self._attr_icon = "mdi:calendar-week" if kind == "weekday" else "mdi:calendar-month"

    def _set(self, value: bool, apply: bool = True, user_id: str | None = None) -> None:
        if self._kind == "weekday":
            self.controller.set_weekday(self._key, value, apply, user_id)
        else:
            self.controller.set_month(self._key, value, apply, user_id)

    async def _set_checked(self, value: bool) -> None:
        user_id = _user(self)
        await self.controller.async_check_user(user_id)
        self._set(value, user_id=user_id)

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and last.state in (STATE_ON, STATE_OFF):
            self._set(last.state == STATE_ON, apply=False)

    @property
    def is_on(self) -> bool:
        store = self.controller.weekdays if self._kind == "weekday" else self.controller.months
        return store[self._key]

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set_checked(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set_checked(False)
