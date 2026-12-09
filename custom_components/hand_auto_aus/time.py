"""Schaltzeiten: Zeit 1 Ein/Aus, Zeit 2 Ein/Aus."""

from __future__ import annotations

from datetime import time

from homeassistant.components.time import TimeEntity
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity
from homeassistant.util import dt as dt_util

from . import HandAutoAusConfigEntry
from .const import TIME_KEYS
from .entity import HandAutoAusEntity, _user


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HandAutoAusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    controller = entry.runtime_data
    if controller.uses_own_times:
        async_add_entities(SchaltzeitEntity(controller, key) for key in TIME_KEYS)


class SchaltzeitEntity(HandAutoAusEntity, TimeEntity, RestoreEntity):
    """Eine Ein- oder Ausschaltzeit. Ein = Aus schaltet das Fenster ab."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, controller, key: str) -> None:
        super().__init__(controller, key)
        self._key = key
        self._attr_icon = "mdi:clock-start" if key.endswith("_ein") else "mdi:clock-end"
        self._attr_translation_key = key

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None and (value := dt_util.parse_time(last.state)) is not None:
            self.controller.set_time(self._key, value, apply=False)

    @property
    def native_value(self) -> time:
        return self.controller.times[self._key]

    async def async_set_value(self, value: time) -> None:
        user_id = _user(self)
        await self.controller.async_check_user(user_id)
        self.controller.set_time(self._key, value.replace(second=0, microsecond=0), user_id=user_id)
