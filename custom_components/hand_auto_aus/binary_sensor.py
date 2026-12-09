"""Binärsensoren: Sollzustände und Rückmeldestörungen."""

from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import dt as dt_util

from . import HandAutoAusConfigEntry
from .const import DOMAIN, MONTH_KEYS, TIME_KEYS, WEEKDAY_KEYS, WEEKEND_PREFIX, WINDOWS
from .entity import AusgangEntity, HandAutoAusEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: HandAutoAusConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    group = entry.runtime_data
    entities: list[BinarySensorEntity] = [GruppeSollSensor(group), AngehaltenSensor(group)]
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
            **self._card_attributes(),
        }

    def _eid(self, domain: str, unique_id: str) -> str | None:
        return er.async_get(self.hass).async_get_entity_id(domain, DOMAIN, unique_id)

    def _card_attributes(self) -> dict[str, Any]:
        """Daten für die Dashboard-Karte custom:hand-auto-aus-card."""
        c = self.controller
        entry_id = c.entry.entry_id
        zeiten = None
        if c.uses_own_times:
            fmt = lambda t: t.strftime("%H:%M")  # noqa: E731
            zeiten = {
                profil: [[fmt(c.times[prefix + a]), fmt(c.times[prefix + b])] for a, b in WINDOWS]
                for profil, prefix in (("werktag", ""), ("wochenende", WEEKEND_PREFIX))
            }
        return {
            "karte": 1,
            "gruppe": c.entry.title,
            "betriebsart_entitaet": self._eid("select", f"{entry_id}_betriebsart"),
            "zeitplan_helfer": c.schedule_entity,
            "zeiten": zeiten,
            "wochentage": [c.weekdays[k] for k in WEEKDAY_KEYS],
            "monate": [c.months[k] for k in MONTH_KEYS],
            "eintrag_id": entry_id,
            "zeit_entitaeten": (
                {k: self._eid("time", f"{entry_id}_{k}") for k in TIME_KEYS}
                if c.uses_own_times
                else None
            ),
            "wochentag_entitaeten": (
                [self._eid("switch", f"{entry_id}_{k}") for k in WEEKDAY_KEYS]
                if c.uses_own_times
                else None
            ),
            "monat_entitaeten": [self._eid("switch", f"{entry_id}_{k}") for k in MONTH_KEYS],
            "wiederholung": c.wdh,
            "angehalten": c.halted,
            "fehler_in_folge": c.error_count,
            "erlaubte_benutzer": c.allowed_users,
            "heute_grund": c.day_reason(dt_util.now().date()),
            "ausgaenge_details": [
                {
                    "name": o.name,
                    "modus": o.own_mode,
                    "wirksam": o.effective_mode,
                    "soll": o.desired,
                    "stoerung": o.feedback_problem,
                    "modus_entitaet": self._eid("select", f"{o.subentry_id}_modus"),
                    "soll_entitaet": self._eid("binary_sensor", f"{o.subentry_id}_ausgang_soll"),
                    "stoerung_entitaet": self._eid("binary_sensor", f"{o.subentry_id}_ausgang_stoerung"),
                    "rueckmeldung_entitaet": o.feedback_entity,
                    "knx_adressen": o.knx_addresses,
                }
                for o in c.outputs.values()
            ],
        }


class AngehaltenSensor(HandAutoAusEntity, BinarySensorEntity):
    """Ein: Ausführung nach Fehlern in Folge angehalten, HA schaltet nicht."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    def __init__(self, controller) -> None:
        super().__init__(controller, "angehalten")

    @property
    def is_on(self) -> bool:
        return self.controller.halted

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        return {"fehler_in_folge": self.controller.error_count}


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
