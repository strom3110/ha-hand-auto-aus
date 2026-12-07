"""Hand / Automatik / Aus – Zeitschaltung für mehrere Ausgänge (Entitäten und KNX)."""

from __future__ import annotations

import logging
from types import MappingProxyType

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_NAME, Platform
from homeassistant.core import HomeAssistant

from .const import CONF_KNX_ADDRESS, CONF_KNX_FEEDBACK, CONF_OUTPUT_ENTITIES, SUBENTRY_AUSGANG
from .controller import HandAutoAusController

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SELECT,
    Platform.BINARY_SENSOR,
    Platform.TIME,
    Platform.SWITCH,
]

type HandAutoAusConfigEntry = ConfigEntry[HandAutoAusController]

_OUTPUT_KEYS = (CONF_OUTPUT_ENTITIES, CONF_KNX_ADDRESS, CONF_KNX_FEEDBACK)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """v1 (ein Ausgang in den Optionen) -> v2 (Gruppe mit Ausgängen als Subentries)."""
    if entry.version > 2:
        return False
    if entry.version == 1:
        options = dict(entry.options)
        data = {k: options.pop(k) for k in _OUTPUT_KEYS if options.get(k)}
        for k in _OUTPUT_KEYS:
            options.pop(k, None)
        hass.config_entries.async_update_entry(entry, options=options, version=2)
        if data:
            data[CONF_NAME] = entry.title
            hass.config_entries.async_add_subentry(
                entry,
                ConfigSubentry(
                    data=MappingProxyType(data),
                    subentry_type=SUBENTRY_AUSGANG,
                    title=entry.title,
                    unique_id=None,
                ),
            )
        _LOGGER.info("%s: auf Version 2 (Gruppe mit Ausgängen) migriert", entry.title)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> bool:
    """Gruppe einrichten."""
    controller = HandAutoAusController(hass, entry)
    entry.runtime_data = controller
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    controller.finish_restore()
    await controller.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> bool:
    """Gruppe entladen."""
    await entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> None:
    """Nach Änderung von Optionen oder Ausgängen neu laden."""
    await hass.config_entries.async_reload(entry.entry_id)
