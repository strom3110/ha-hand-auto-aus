"""Binärsensoren: Sollzustand des Ausgangs und Rückmeldestörung."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import HandAutoAusConfigEntry
from .entity import HandAutoAusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HandAutoAusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    controller = entry.runtime_data
    entities: list[BinarySensorEntity] = [SollSensor(controller)]
    if controller.feedback_entity:
        entities.append(RueckmeldungSensor(controller))
    async_add_entities(entities)


class SollSensor(HandAutoAusEntity, BinarySensorEntity):
    """Sollzustand: was die Zeitschaltung gerade vorgibt."""

    _attr_device_class = BinarySensorDeviceClass.POWER

    def __init__(self, controller) -> None:
        super().__init__(controller, "soll")

    @property
    def is_on(self) -> bool | None:
        return self.controller.desired

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        c = self.controller
        return {
            "betriebsart": c.mode,
            "grund": c.reason,
            "naechster_wechsel": c.next_change,
            "knx_adressen": c.knx_addresses,
            "rueckmeldung": c.feedback_state,
            "zuletzt_gesendet": c.last_sent.isoformat() if c.last_sent else None,
        }


class RueckmeldungSensor(HandAutoAusEntity, BinarySensorEntity):
    """Störung: KNX-Rückmeldung passt nicht zum Sollzustand."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, controller) -> None:
        super().__init__(controller, "rueckmeldung_stoerung")

    @property
    def is_on(self) -> bool:
        return self.controller.feedback_problem
