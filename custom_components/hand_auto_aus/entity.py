"""Gemeinsame Basis der Entitäten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from .const import DOMAIN
from .controller import HandAutoAusController, OutputController


def _user(entity: Entity) -> str | None:
    """Benutzer des laufenden Dienstaufrufs (None = System, Automation)."""
    context = entity._context  # noqa: SLF001 – vom Dienstaufruf gesetzt
    return context.user_id if context else None


class HandAutoAusEntity(Entity):
    """Entität der Gruppe (Zeitplan, Hauptbetriebsart)."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, controller: HandAutoAusController, key: str) -> None:
        self.controller = controller
        entry = controller.entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Hand Automatik Aus",
            model="Gruppe / Zeitplan",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.controller.async_add_listener(self.async_write_ha_state))


class AusgangEntity(Entity):
    """Entität eines Ausgangs – eigenes Gerät je Ausgang."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, output: OutputController, key: str) -> None:
        self.output = output
        self._attr_unique_id = f"{output.subentry_id}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, output.subentry_id)},
            name=output.name,
            manufacturer="Hand Automatik Aus",
            model="Ausgang",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.output.async_add_listener(self.async_write_ha_state))
