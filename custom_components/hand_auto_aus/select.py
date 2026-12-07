"""Betriebsart-Auswahl: Hand Ein / Automatik / Aus / Manuell."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HandAutoAusConfigEntry
from .const import MODES
from .entity import HandAutoAusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HandAutoAusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    async_add_entities([BetriebsartSelect(entry.runtime_data)])


class BetriebsartSelect(HandAutoAusEntity, SelectEntity, RestoreEntity):
    """Betriebsartenschalter."""

    _attr_options = MODES
    _attr_icon = "mdi:toggle-switch-variant"

    def __init__(self, controller) -> None:
        super().__init__(controller, "betriebsart")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        last = await self.async_get_last_state()
        if last is not None:
            self.controller.restore_mode(last.state)

    @property
    def current_option(self) -> str:
        return self.controller.mode

    async def async_select_option(self, option: str) -> None:
        await self.controller.async_set_mode(option)
