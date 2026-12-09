"""Betriebsart der Gruppe und Modus je Ausgang."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.restore_state import RestoreEntity

from . import HandAutoAusConfigEntry
from .const import MODES, OUTPUT_MODES
from .entity import AusgangEntity, HandAutoAusEntity, _user


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HandAutoAusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    group = entry.runtime_data
    async_add_entities([BetriebsartSelect(group)])
    for out in group.outputs.values():
        async_add_entities([AusgangModusSelect(out)], config_subentry_id=out.subentry_id)


class BetriebsartSelect(HandAutoAusEntity, SelectEntity, RestoreEntity):
    """Hauptbetriebsart der Gruppe."""

    _attr_options = MODES
    _attr_icon = "mdi:toggle-switch-variant"

    def __init__(self, controller) -> None:
        super().__init__(controller, "betriebsart")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self.controller.restore_mode(last.state)

    @property
    def current_option(self) -> str:
        return self.controller.mode

    async def async_select_option(self, option: str) -> None:
        await self.controller.async_set_mode(option, _user(self))


class AusgangModusSelect(AusgangEntity, SelectEntity, RestoreEntity):
    """Modus eines Ausgangs: wie Gruppe oder eigene Betriebsart."""

    _attr_options = OUTPUT_MODES
    _attr_icon = "mdi:toggle-switch-outline"

    def __init__(self, output) -> None:
        super().__init__(output, "modus")

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            self.output.restore_mode(last.state)

    @property
    def current_option(self) -> str:
        return self.output.own_mode

    async def async_select_option(self, option: str) -> None:
        await self.output.async_set_mode(option, _user(self))
