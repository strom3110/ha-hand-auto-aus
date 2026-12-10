"""Tests für Hand / Automatik / Aus (Gruppe mit mehreren Ausgängen)."""
import asyncio
from datetime import datetime as _dt
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, ServiceCall, State
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    mock_restore_cache,
)

from custom_components.hand_auto_aus.const import DEFAULTS, DOMAIN


def _eid(hass, uid_prefix, domain, key):
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{uid_prefix}_{key}")


def _local(*a):
    return _dt(*a, tzinfo=dt_util.get_default_time_zone())


def _sub(sid, name, **data):
    return {"data": {"name": name, **data}, "subentry_id": sid, "subentry_type": "ausgang", "title": name, "unique_id": None}


async def _base(hass):
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "persistent_notification", {})
    assert await async_setup_component(
        hass, "input_boolean", {"input_boolean": {"a": {}, "b": {}}}
    )


async def _setup(hass, subs, **opts):
    entry = MockConfigEntry(
        domain=DOMAIN, title="Gruppe", data={}, version=2, entry_id="G1",
        options={**DEFAULTS, **opts}, subentries_data=subs,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _select(hass, entity_id, option):
    await hass.services.async_call("select", "select_option", {"entity_id": entity_id, "option": option}, blocking=True)
    await hass.async_block_till_done()


def _st(hass, eid):
    return hass.states.get(eid).state


# ------------------------------------------------------------------ Dialoge
async def test_config_flow_and_subentry_flow(hass: HomeAssistant) -> None:
    flow = hass.config_entries.flow
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert r["type"] is FlowResultType.FORM and r["step_id"] == "user"
    # Schritt 1: Name
    r = await flow.async_configure(r["flow_id"], {"name": "Std Fenster"})
    assert r["step_id"] == "zeiten"
    # Schritt 2: Zeiten – gleiche Zeiten werden abgelehnt
    r = await flow.async_configure(r["flow_id"], {"zeit_1_ein": "05:00:00", "zeit_1_aus": "05:00:00", "wochentage": ["montag"]})
    assert r["errors"] == {"zeit_1_aus": "zeit_gleich"}
    r = await flow.async_configure(
        r["flow_id"],
        {"zeit_1_ein": "05:00:00", "zeit_1_aus": "09:00:00", "zeit_2_ein": "16:00:00", "zeit_2_aus": "23:00:00",
         "wochentage": ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag"], "wochenende_anders": True},
    )
    assert r["step_id"] == "wochenende"
    r = await flow.async_configure(r["flow_id"], {"zeit_1_ein": "07:00:00", "zeit_1_aus": "21:00:00"})
    # Schritt 3: Art der Steckdose
    assert r["type"] is FlowResultType.MENU and r["step_id"] == "steckdose"
    r = await flow.async_configure(r["flow_id"], {"next_step_id": "steckdose_knx"})
    r = await flow.async_configure(r["flow_id"], {"name": "Fenster", "knx_address": "0/3/x"})
    assert r["errors"] == {"knx_address": "invalid_address"}
    r = await flow.async_configure(r["flow_id"], {"name": "Fenster", "knx_address": "0/3/1", "knx_feedback": "switch.rm"})
    # Schritt 4: Zusammenfassung
    assert r["step_id"] == "fertig"
    assert "05:00–09:00 und 16:00–23:00" in r["description_placeholders"]["zeiten"]
    assert "Sa/So 07:00–21:00" in r["description_placeholders"]["zeiten"]
    assert r["description_placeholders"]["tage"] == "Mo, Di, Mi, Do, Fr, Sa"
    with patch("custom_components.hand_auto_aus.async_setup_entry", return_value=True):
        r = await flow.async_configure(r["flow_id"], {"start_modus": "aus"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    entry = r["result"]
    assert entry.version == 2 and entry.title == "Std Fenster"
    assert entry.data["start_zeiten"]["wochenende_zeit_2_ein"] == "00:00:00"
    assert entry.data["start_modus"] == "aus"
    sub = next(iter(entry.subentries.values()))
    assert sub.title == "Fenster" and sub.data["knx_address"] == "0/3/1"

    # Gleicher Name wird abgelehnt
    r = await flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    r = await flow.async_configure(r["flow_id"], {"name": "std fenster"})
    assert r["errors"] == {"name": "name_vorhanden"}

    # Weitere Steckdose über das Menü
    with patch("custom_components.hand_auto_aus.async_setup_entry", return_value=True):
        r = await hass.config_entries.subentries.async_init((entry.entry_id, "ausgang"), context={"source": "user"})
        assert r["type"] is FlowResultType.MENU
        r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"next_step_id": "entitaet"})
        assert r["step_id"] == "entitaet"
        r = await hass.config_entries.subentries.async_configure(r["flow_id"], {"name": "TV", "output_entities": ["switch.tv"]})
        assert r["type"] is FlowResultType.CREATE_ENTRY
    assert {s.title for s in entry.subentries.values()} == {"Fenster", "TV"}


async def test_startwerte_aus_assistent(hass: HomeAssistant) -> None:
    await _base(hass)
    entry = MockConfigEntry(
        domain=DOMAIN, title="G", version=2, entry_id="G9", options=dict(DEFAULTS),
        data={"start_zeiten": {"zeit_1_ein": "06:15:00", "wochenende_zeit_1_ein": "08:00:00"},
              "start_wochentage": ["montag"], "start_modus": "aus"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    c = entry.runtime_data
    assert c.times["zeit_1_ein"].strftime("%H:%M") == "06:15"
    assert c.times["wochenende_zeit_1_ein"].strftime("%H:%M") == "08:00"
    assert c.weekdays["montag"] and not c.weekdays["dienstag"]
    assert c.mode == "aus"


# ------------------------------------------------------------------ Migration
async def test_migration_v1_to_v2(hass: HomeAssistant) -> None:
    sent = []

    async def knx_send(call: ServiceCall):
        sent.append((call.data["address"], call.data["payload"]))

    hass.services.async_register("knx", "send", knx_send)
    await _base(hass)
    mock_restore_cache(hass, [State("select.steckdose_fenster_betriebsart", "hand")])
    er.async_get(hass).async_get_or_create("select", DOMAIN, "E1_betriebsart", suggested_object_id="steckdose_fenster_betriebsart")
    entry = MockConfigEntry(
        domain=DOMAIN, title="Steckdose Fenster", data={}, version=1, entry_id="E1",
        options={**DEFAULTS, "knx_address": "0/3/1", "knx_feedback": "switch.rm", "check_feedback": False},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.version == 2
    assert "knx_address" not in entry.options
    (sub,) = entry.subentries.values()
    assert sub.title == "Steckdose Fenster"
    assert sub.data["knx_address"] == "0/3/1" and sub.data["knx_feedback"] == "switch.rm"
    # Gruppenbetriebsart bleibt erhalten, Ausgang folgt der Gruppe
    assert _st(hass, "select.steckdose_fenster_betriebsart") == "hand"
    modus = _eid(hass, sub.subentry_id, "select", "modus")
    assert _st(hass, modus) == "gruppe"
    assert sent and sent[-1] == (["0/3/1"], 1)


# ------------------------------------------------------------------ Mehrere Ausgänge
async def test_multiple_outputs_follow_group(hass: HomeAssistant) -> None:
    await _base(hass)
    hass.states.async_set("schedule.plan", "off")
    await _setup(hass, [_sub("S1", "Dose A", output_entities=["input_boolean.a"]), _sub("S2", "Dose B", output_entities=["input_boolean.b"])], schedule_entity="schedule.plan")
    grp = _eid(hass, "G1", "select", "betriebsart")
    a, b = "input_boolean.a", "input_boolean.b"

    await _select(hass, grp, "hand")
    assert _st(hass, a) == "on" and _st(hass, b) == "on"
    await _select(hass, grp, "auto")
    assert _st(hass, a) == "off" and _st(hass, b) == "off"
    hass.states.async_set("schedule.plan", "on"); await hass.async_block_till_done()
    assert _st(hass, a) == "on" and _st(hass, b) == "on"

    # Dose B eigener Modus Aus -> folgt nicht mehr dem Zeitplan
    await _select(hass, _eid(hass, "S2", "select", "modus"), "aus")
    assert _st(hass, a) == "on" and _st(hass, b) == "off"
    hass.states.async_set("schedule.plan", "off"); await hass.async_block_till_done()
    hass.states.async_set("schedule.plan", "on"); await hass.async_block_till_done()
    assert _st(hass, b) == "off"
    soll_b = hass.states.get(_eid(hass, "S2", "binary_sensor", "ausgang_soll"))
    assert soll_b.state == "off" and soll_b.attributes["wirksame_betriebsart"] == "aus"

    # Gruppe auf Hand: A folgt, B bleibt aus (eigener Modus)
    await _select(hass, grp, "hand")
    assert _st(hass, a) == "on" and _st(hass, b) == "off"
    # Dose A Manuell: Gruppe Aus wirkt nicht auf A
    await _select(hass, _eid(hass, "S1", "select", "modus"), "manuell")
    await _select(hass, grp, "aus")
    assert _st(hass, a) == "on"
    # Zurück auf "Wie Gruppe": A geht aus
    await _select(hass, _eid(hass, "S1", "select", "modus"), "gruppe")
    assert _st(hass, a) == "off"


async def test_knx_each_output_own_feedback(hass: HomeAssistant) -> None:
    sent = []

    async def knx_send(call: ServiceCall):
        sent.append((tuple(call.data["address"]), call.data["payload"]))
        if call.data["address"] == ["0/3/1"]:  # nur Fenster meldet zurück
            hass.states.async_set("switch.rm1", "on" if call.data["payload"] else "off")

    hass.services.async_register("knx", "send", knx_send)
    await _base(hass)
    hass.states.async_set("switch.rm1", "off")
    hass.states.async_set("switch.rm2", "off")
    await _setup(
        hass,
        [_sub("S1", "Fenster", knx_address="0/3/1", knx_feedback="switch.rm1"),
         _sub("S2", "TV", knx_address="0/3/0", knx_feedback="switch.rm2")],
        feedback_wait=1, feedback_retries=1, schedule_entity="schedule.plan",
    )
    hass.states.async_set("schedule.plan", "off")
    sent.clear()
    await _select(hass, _eid(hass, "G1", "select", "betriebsart"), "hand")
    await asyncio.sleep(2.5); await hass.async_block_till_done()
    assert sent.count((("0/3/1",), 1)) == 1   # Rückmeldung kam sofort
    assert sent.count((("0/3/0",), 1)) == 2   # TV: einmal nachgesendet
    assert _st(hass, _eid(hass, "S1", "binary_sensor", "ausgang_stoerung")) == "off"
    assert _st(hass, _eid(hass, "S2", "binary_sensor", "ausgang_stoerung")) == "on"
    grp = hass.states.get(_eid(hass, "G1", "binary_sensor", "rueckmeldung_stoerung"))
    assert grp.state == "on" and grp.attributes["ausgaenge_mit_stoerung"] == ["TV"]

    # Stündliches Senden für beide
    sent.clear()
    entry = hass.config_entries.async_get_entry("G1")
    entry.runtime_data._on_resend(None); await hass.async_block_till_done()
    assert sorted(sent) == [(("0/3/0",), 1), (("0/3/1",), 1)]


# ------------------------------------------------------------------ eigene Zeiten
async def _setup_own(hass, freezer, when, subs=None):
    freezer.move_to(when)
    await _base(hass)
    entry = await _setup(hass, subs or [_sub("S1", "Dose A", output_entities=["input_boolean.a"])])
    await _select(hass, _eid(hass, "G1", "select", "betriebsart"), "auto")
    return entry


async def test_own_times(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    await _setup_own(hass, freezer, _local(2026, 12, 7, 6, 0))  # Montag 06:00
    out = lambda: _st(hass, "input_boolean.a")  # noqa: E731
    assert out() == "on"
    assert _st(hass, _eid(hass, "G1", "time", "zeit_1_ein")) == "05:30:00"
    soll = hass.states.get(_eid(hass, "G1", "binary_sensor", "soll"))
    assert soll.attributes["naechster_wechsel"].startswith("2026-12-07T09:00")

    freezer.move_to(_local(2026, 12, 7, 9, 0, 0))
    async_fire_time_changed(hass, _local(2026, 12, 7, 9, 0, 0)); await hass.async_block_till_done()
    assert out() == "off"
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, "G1", "time", "zeit_1_aus"), "time": "10:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": _eid(hass, "G1", "switch", "montag")}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": _eid(hass, "G1", "switch", "montag")}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "on"
    await hass.services.async_call("switch", "turn_off", {"entity_id": _eid(hass, "G1", "switch", "dezember")}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"
    assert hass.states.get(_eid(hass, "S1", "binary_sensor", "ausgang_soll")).attributes["grund"] == "Monat nicht aktiv"


async def test_weekend_and_overnight(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    await _setup_own(hass, freezer, _local(2026, 12, 12, 6, 0))  # Samstag 06:00
    out = lambda: _st(hass, "input_boolean.a")  # noqa: E731
    assert out() == "on"
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, "G1", "time", "wochenende_zeit_1_ein"), "time": "07:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, "G1", "time", "zeit_1_ein"), "time": "04:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"  # Werktagszeit wirkt am Samstag nicht
    # Freitagsfenster über Mitternacht reicht in den Samstag
    freezer.move_to(_local(2026, 12, 12, 1, 0))
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, "G1", "time", "zeit_2_aus"), "time": "02:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "on"


async def test_restore_output_mode(hass: HomeAssistant) -> None:
    mock_restore_cache(hass, [State("select.dose_a_modus", "manuell"), State("select.gruppe_betriebsart", "aus")])
    reg = er.async_get(hass)
    reg.async_get_or_create("select", DOMAIN, "S1_modus", suggested_object_id="dose_a_modus")
    reg.async_get_or_create("select", DOMAIN, "G1_betriebsart", suggested_object_id="gruppe_betriebsart")
    await _base(hass)
    await _setup(hass, [_sub("S1", "Dose A", output_entities=["input_boolean.a"])])
    assert _st(hass, "select.dose_a_modus") == "manuell"
    assert _st(hass, "select.gruppe_betriebsart") == "aus"


async def test_card_attributes(hass: HomeAssistant) -> None:
    await _base(hass)
    hass.states.async_set("switch.rm", "on")
    await _setup(hass, [_sub("S1", "Fenster", output_entities=["input_boolean.a"], knx_feedback="switch.rm")])
    soll = hass.states.get(_eid(hass, "G1", "binary_sensor", "soll"))
    a = soll.attributes
    assert a["karte"] == 1 and a["gruppe"] == "Gruppe"
    assert a["betriebsart_entitaet"] == _eid(hass, "G1", "select", "betriebsart")
    assert a["zeiten"]["werktag"] == [["05:30", "09:00"], ["16:00", "22:30"]]
    assert len(a["wochentage"]) == 7 and len(a["monate"]) == 12
    (o,) = a["ausgaenge_details"]
    assert o["name"] == "Fenster" and o["modus"] == "gruppe"
    assert o["modus_entitaet"] == _eid(hass, "S1", "select", "modus")
    assert o["rueckmeldung_entitaet"] == "switch.rm"
    assert o["stoerung_entitaet"] == _eid(hass, "S1", "binary_sensor", "ausgang_stoerung")
    assert a["zeit_entitaeten"]["wochenende_zeit_2_aus"] == _eid(hass, "G1", "time", "wochenende_zeit_2_aus")
    assert a["wochentag_entitaeten"][0] == _eid(hass, "G1", "switch", "montag")
    assert a["monat_entitaeten"][11] == _eid(hass, "G1", "switch", "dezember")
