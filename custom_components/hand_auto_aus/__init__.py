"""Hand / Automatik / Aus – Zeitschaltung für Entitäten und KNX."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .controller import HandAutoAusController

PLATFORMS: list[Platform] = [
    Platform.SELECT,
    Platform.BINARY_SENSOR,
    Platform.TIME,
    Platform.SWITCH,
]

type HandAutoAusConfigEntry = ConfigEntry[HandAutoAusController]


async def async_setup_entry(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> bool:
    """Eintrag einrichten."""
    controller = HandAutoAusController(hass, entry)
    entry.runtime_data = controller
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    controller.finish_restore()
    await controller.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> bool:
    """Eintrag entladen."""
    await entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> None:
    """Nach Optionsänderung neu laden."""
    await hass.config_entries.async_reload(entry.entry_id)
