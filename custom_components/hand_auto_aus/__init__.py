"""Hand / Automatik / Aus – Zeitschaltung für mehrere Ausgänge (Entitäten und KNX)."""

from __future__ import annotations

import logging
from pathlib import Path
from types import MappingProxyType

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_NAME, Platform
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    CARD_FILE,
    CARD_URL,
    CONF_KNX_ADDRESS,
    CONF_KNX_FEEDBACK,
    CONF_OUTPUT_ENTITIES,
    DOMAIN,
    SUBENTRY_AUSGANG,
    VERSION,
)
from .api import async_register
from .controller import HandAutoAusController
from .protokoll import get_protokoll, group_store

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [
    Platform.SELECT,
    Platform.BINARY_SENSOR,
    Platform.TIME,
    Platform.SWITCH,
]

type HandAutoAusConfigEntry = ConfigEntry[HandAutoAusController]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Protokoll laden, Dienste registrieren, Dashboard-Karten bereitstellen."""
    await get_protokoll(hass).async_load()
    async_register(hass)
    if getattr(hass, "http", None) is None:  # z. B. in Tests ohne HTTP
        return True
    from homeassistant.components.http import StaticPathConfig  # noqa: PLC0415

    path = Path(__file__).parent / "frontend" / CARD_FILE
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL, str(path), False)])

    @callback
    def _add_card(_event: Event | None = None) -> bool:
        """Kartendatei in jede Seite einbinden, sobald das Frontend bereit ist."""
        from homeassistant.components.frontend import (  # noqa: PLC0415
            DATA_EXTRA_MODULE_URL,
            add_extra_js_url,
        )

        if DATA_EXTRA_MODULE_URL not in hass.data:
            return False
        add_extra_js_url(hass, f"{CARD_URL}?v={VERSION}")
        return True

    if not _add_card():
        _LOGGER.debug("Frontend noch nicht bereit, Karte wird nach dem Start eingebunden")
        hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _add_card)
    return True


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
    await controller.async_load_store()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    controller.finish_restore()
    await controller.async_start()
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> bool:
    """Gruppe entladen."""
    await entry.runtime_data.async_stop()
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> None:
    """Gespeicherte Daten der Gruppe löschen."""
    await group_store(hass, entry.entry_id).async_remove()


async def _async_update_listener(hass: HomeAssistant, entry: HandAutoAusConfigEntry) -> None:
    """Nach Änderung von Optionen oder Ausgängen neu laden."""
    await hass.config_entries.async_reload(entry.entry_id)
