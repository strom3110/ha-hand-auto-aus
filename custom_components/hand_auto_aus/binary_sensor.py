"""Binärsensoren: Sollzustände und Rückmeldestörungen."""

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
from .entity import AusgangEntity, HandAutoAusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HandAutoAusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    group = entry.runtime_data
    entities: list[BinarySensorEntity] = [GruppeSollSensor(group)]
    if group.has_feedback:
        entities.append(GruppeStoerungSensor(group))
    async_add_entities(entities)
    for out in group.outputs.values():
        out_entities: list[BinarySensorEntity] = [AusgangSollSensor(out)]
        if out.feedback_entity:
            out_entities.append(AusgangStoerungSensor(out))
        async_add_entities(out_entities, config_subentry_id=out.subentry_id)


class GruppeSollSensor(HandAutoAusEntity, BinarySensorEntity):
    """Sollzustand nach Hauptbetriebsart und Zeitplan der Gruppe."""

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
            "zeitplan_soll": c.auto_desired,
            "zeitplan_grund": c.auto_reason,
            "naechster_wechsel": c.next_change,
            "ausgaenge": [o.name for o in c.outputs.values()],
        }


class GruppeStoerungSensor(HandAutoAusEntity, BinarySensorEntity):
    """Störung, sobald bei einem Ausgang der Gruppe die Rückmeldung fehlt."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, controller) -> None:
        super().__init__(controller, "rueckmeldung_stoerung")

    @property
    def is_on(self) -> bool:
        return self.controller.feedback_problem

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"ausgaenge_mit_stoerung": self.controller.problem_outputs}


class AusgangSollSensor(AusgangEntity, BinarySensorEntity):
    """Sollzustand eines Ausgangs."""

    _attr_device_class = BinarySensorDeviceClass.POWER

    def __init__(self, output) -> None:
        super().__init__(output, "ausgang_soll")

    @property
    def is_on(self) -> bool | None:
        return self.output.desired

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        o = self.output
        return {
            "ausgang": o.name,
            "gruppe": o.group.entry.title,
            "modus": o.own_mode,
            "wirksame_betriebsart": o.effective_mode,
            "grund": o.reason,
            "naechster_wechsel": o.group.next_change,
            "knx_adressen": o.knx_addresses,
            "entitaeten": o.output_entities,
            "rueckmeldung_entitaet": o.feedback_entity,
            "rueckmeldung": o.feedback_state,
            "stoerung": o.feedback_problem,
            "zuletzt_gesendet": o.last_sent.isoformat() if o.last_sent else None,
        }


class AusgangStoerungSensor(AusgangEntity, BinarySensorEntity):
    """Störung: Rückmeldung dieses Ausgangs passt nicht zum Sollzustand."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, output) -> None:
        super().__init__(output, "ausgang_stoerung")

    @property
    def is_on(self) -> bool:
        return self.output.feedback_problem
