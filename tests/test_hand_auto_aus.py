"""Tests für Hand / Automatik / Aus."""
import asyncio
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hand_auto_aus.const import DOMAIN, DEFAULTS

SEL = "select.steckdose_mode"
SOLL = "binary_sensor.steckdose_output_target"
STOER = "binary_sensor.steckdose_feedback_fault"


async def test_config_flow(hass: HomeAssistant) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    r = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "Steckdose", "schedule_entity": "schedule.plan"})
    assert r["errors"] == {"base": "no_output"}
    r = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "Steckdose", "schedule_entity": "schedule.plan", "knx_address": "0/3/x"})
    assert r["errors"] == {"knx_address": "invalid_address"}
    with patch("custom_components.hand_auto_aus.async_setup_entry", return_value=True):
        r = await hass.config_entries.flow.async_configure(result["flow_id"], {"name": "Steckdose", "schedule_entity": "schedule.plan", "knx_address": "0/3/1", "knx_feedback": "switch.rm"})
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["title"] == "Steckdose"
    assert r["options"]["knx_address"] == "0/3/1"
    assert r["options"]["resend_hand"] is True


async def _setup(hass, **opts):
    hass.states.async_set("schedule.plan", "off")
    entry = MockConfigEntry(domain=DOMAIN, title="Steckdose", data={}, options={**DEFAULTS, "schedule_entity": "schedule.plan", **opts})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_entity_output(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"out": {}}})
    await _setup(hass, output_entities=["input_boolean.out"])
    sel = lambda o: hass.services.async_call("select", "select_option", {"entity_id": SEL, "option": o}, blocking=True)

    await sel("hand"); await hass.async_block_till_done()
    assert hass.states.get("input_boolean.out").state == "on"
    assert hass.states.get(SOLL).state == "on"

    await sel("aus"); await hass.async_block_till_done()
    assert hass.states.get("input_boolean.out").state == "off"

    await sel("auto"); await hass.async_block_till_done()
    assert hass.states.get("input_boolean.out").state == "off"
    hass.states.async_set("schedule.plan", "on"); await hass.async_block_till_done()
    assert hass.states.get("input_boolean.out").state == "on"
    assert hass.states.get(SOLL).attributes["grund"] == "Zeitplan aktiv"
    hass.states.async_set("schedule.plan", "off"); await hass.async_block_till_done()
    assert hass.states.get("input_boolean.out").state == "off"

    # Manuell: Zeitplan wirkt nicht
    await sel("manuell"); await hass.async_block_till_done()
    hass.states.async_set("schedule.plan", "on"); await hass.async_block_till_done()
    assert hass.states.get("input_boolean.out").state == "off"
    assert hass.states.get(SEL).state == "manuell"


async def test_months_and_calendar(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"out": {}}})
    hass.states.async_set("calendar.urlaub", "off")
    entry = await _setup(hass, output_entities=["input_boolean.out"], calendars=["calendar.urlaub"])
    await hass.services.async_call("select", "select_option", {"entity_id": SEL, "option": "auto"}, blocking=True)
    hass.states.async_set("schedule.plan", "on"); await hass.async_block_till_done()
    assert hass.states.get("input_boolean.out").state == "on"
    hass.states.async_set("calendar.urlaub", "on"); await hass.async_block_till_done()
    assert hass.states.get("input_boolean.out").state == "off"
    assert hass.states.get(SOLL).attributes["grund"] == "durch Kalender gesperrt"


async def test_knx_feedback_and_resend(hass: HomeAssistant) -> None:
    sent = []
    async def knx_send(call: ServiceCall):
        sent.append((call.data["address"], call.data["payload"]))
        # Aktor meldet nur beim 2. Telegramm zurück
        if len(sent) >= 2:
            hass.states.async_set("switch.rm", "on" if call.data["payload"] else "off")
    hass.services.async_register("knx", "send", knx_send)
    assert await async_setup_component(hass, "persistent_notification", {})
    hass.states.async_set("switch.rm", "off")
    entry = await _setup(hass, knx_address="0/3/1", knx_feedback="switch.rm", feedback_wait=1, feedback_retries=2)
    sent.clear()
    await hass.services.async_call("select", "select_option", {"entity_id": SEL, "option": "hand"}, blocking=True)
    await asyncio.sleep(1.5); await hass.async_block_till_done()
    assert sent == [(["0/3/1"], 1), (["0/3/1"], 1)]
    assert hass.states.get(STOER).state == "off"

    # stündliches Senden
    ctrl = entry.runtime_data
    sent.clear()
    ctrl._on_resend(None); await hass.async_block_till_done()
    assert sent == [(["0/3/1"], 1)]

    # stündlich in Hand deaktiviert -> nichts
    hass.config_entries.async_update_entry(entry, options={**entry.options, "resend_hand": False})
    await hass.async_block_till_done()
    ctrl = entry.runtime_data
    sent.clear()
    ctrl._on_resend(None); await hass.async_block_till_done()
    assert sent == []


async def test_knx_feedback_missing(hass: HomeAssistant) -> None:
    sent = []
    async def knx_send(call):
        sent.append(call.data["payload"])
    hass.services.async_register("knx", "send", knx_send)
    assert await async_setup_component(hass, "persistent_notification", {})
    hass.states.async_set("switch.rm", "off")
    await _setup(hass, knx_address="0/3/1", knx_feedback="switch.rm", feedback_wait=1, feedback_retries=1)
    sent.clear()
    await hass.services.async_call("select", "select_option", {"entity_id": SEL, "option": "hand"}, blocking=True)
    await asyncio.sleep(2.5); await hass.async_block_till_done()
    assert sent == [1, 1]
    assert hass.states.get(STOER).state == "on"


async def test_restore_mode(hass: HomeAssistant) -> None:
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache
    mock_restore_cache(hass, [State(SEL, "manuell")])
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"out": {}}})
    await _setup(hass, output_entities=["input_boolean.out"])
    assert hass.states.get(SEL).state == "manuell"


# ---------------------------------------------------------------- v1.1 eigene Zeiten
from datetime import datetime as _dt
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_fire_time_changed


def _eid(hass, entry, domain, key):
    return er.async_get(hass).async_get_entity_id(domain, DOMAIN, f"{entry.entry_id}_{key}")


async def _setup_own(hass, freezer, when):
    freezer.move_to(when)
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"out": {}}})
    entry = MockConfigEntry(domain=DOMAIN, title="Steckdose", data={}, options={**DEFAULTS, "output_entities": ["input_boolean.out"]})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call("select", "select_option", {"entity_id": SEL, "option": "auto"}, blocking=True)
    await hass.async_block_till_done()
    return entry


def _local(*a):
    return _dt(*a, tzinfo=dt_util.get_default_time_zone())


async def test_own_times(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    entry = await _setup_own(hass, freezer, _local(2026, 12, 7, 6, 0))  # Montag 06:00
    out = lambda: hass.states.get("input_boolean.out").state  # noqa: E731
    assert out() == "on"
    assert hass.states.get(_eid(hass, entry, "time", "zeit_1_ein")).state == "05:30:00"
    soll = hass.states.get(_eid(hass, entry, "binary_sensor", "soll"))
    assert soll.attributes["naechster_wechsel"].startswith("2026-12-07T09:00")

    # Minutentakt: 09:00 -> aus
    freezer.move_to(_local(2026, 12, 7, 9, 0, 0))
    async_fire_time_changed(hass, _local(2026, 12, 7, 9, 0, 0))
    await hass.async_block_till_done()
    assert out() == "off"

    # Zeit 1 Aus auf 10:00 verschieben -> wieder ein
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, entry, "time", "zeit_1_aus"), "time": "10:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "on"

    # Montag abschalten -> aus
    await hass.services.async_call("switch", "turn_off", {"entity_id": _eid(hass, entry, "switch", "montag")}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"
    await hass.services.async_call("switch", "turn_on", {"entity_id": _eid(hass, entry, "switch", "montag")}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "on"

    # Dezember abschalten -> aus, Grund Monat
    await hass.services.async_call("switch", "turn_off", {"entity_id": _eid(hass, entry, "switch", "dezember")}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"
    assert hass.states.get(_eid(hass, entry, "binary_sensor", "soll")).attributes["grund"] == "Monat nicht aktiv"


async def test_overnight_window(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    entry = await _setup_own(hass, freezer, _local(2026, 12, 8, 1, 0))  # Dienstag 01:00
    out = lambda: hass.states.get("input_boolean.out").state  # noqa: E731
    assert out() == "off"
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, entry, "time", "zeit_2_aus"), "time": "02:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "on"  # 16:00 Mo bis 02:00 Di
    # Montag (Starttag) aus -> Fenster nach Mitternacht entfällt
    await hass.services.async_call("switch", "turn_off", {"entity_id": _eid(hass, entry, "switch", "montag")}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"


async def test_schedule_mode_has_no_time_entities(hass: HomeAssistant) -> None:
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"out": {}}})
    entry = await _setup(hass, output_entities=["input_boolean.out"])
    assert _eid(hass, entry, "time", "zeit_1_ein") is None
    assert _eid(hass, entry, "switch", "montag") is None
    assert _eid(hass, entry, "switch", "januar") is not None


# ---------------------------------------------------------------- v1.2 Werktag / Wochenende
async def test_weekend_times(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    entry = await _setup_own(hass, freezer, _local(2026, 12, 12, 6, 0))  # Samstag 06:00
    out = lambda: hass.states.get("input_boolean.out").state  # noqa: E731
    assert out() == "on"  # Wochenende übernimmt Standardzeiten
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, entry, "time", "wochenende_zeit_1_ein"), "time": "07:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"  # Samstag erst ab 07:00
    soll = hass.states.get(_eid(hass, entry, "binary_sensor", "soll"))
    assert soll.attributes["naechster_wechsel"].startswith("2026-12-12T07:00")
    # Werktagszeit ändern wirkt am Samstag nicht
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, entry, "time", "zeit_1_ein"), "time": "04:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "off"
    # Montag 06:00 -> Werktag
    freezer.move_to(_local(2026, 12, 14, 6, 0))
    async_fire_time_changed(hass, _local(2026, 12, 14, 6, 0))
    await hass.async_block_till_done()
    assert out() == "on"


async def test_friday_night_uses_workday_window(hass: HomeAssistant, freezer) -> None:
    await hass.config.async_set_time_zone("Europe/Berlin")
    entry = await _setup_own(hass, freezer, _local(2026, 12, 12, 1, 0))  # Samstag 01:00
    out = lambda: hass.states.get("input_boolean.out").state  # noqa: E731
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, entry, "time", "zeit_2_aus"), "time": "02:00:00"}, blocking=True)
    await hass.async_block_till_done()
    assert out() == "on"  # Freitag 16:00 bis Samstag 02:00 (Werktagsfenster)


async def test_update_copies_workday_to_weekend(hass: HomeAssistant, freezer) -> None:
    """Ausgang aus v1.1: nur Werktagszeiten gespeichert -> Wochenende übernimmt sie."""
    from homeassistant.core import State
    from pytest_homeassistant_custom_component.common import mock_restore_cache
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(_local(2026, 12, 12, 12, 0))
    entry = MockConfigEntry(domain=DOMAIN, title="Steckdose", data={}, options={**DEFAULTS, "output_entities": ["input_boolean.out"]}, entry_id="E1")
    mock_restore_cache(hass, [
        State("time.steckdose_time_1_on", "05:00:00"),
        State("time.steckdose_time_2_off", "23:00:00"),
    ])
    reg = er.async_get(hass)
    reg.async_get_or_create("time", DOMAIN, "E1_zeit_1_ein", suggested_object_id="steckdose_time_1_on")
    reg.async_get_or_create("time", DOMAIN, "E1_zeit_2_aus", suggested_object_id="steckdose_time_2_off")
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "input_boolean", {"input_boolean": {"out": {}}})
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(_eid(hass, entry, "time", "zeit_1_ein")).state == "05:00:00"
    assert hass.states.get(_eid(hass, entry, "time", "wochenende_zeit_1_ein")).state == "05:00:00"
    assert hass.states.get(_eid(hass, entry, "time", "wochenende_zeit_2_aus")).state == "23:00:00"
    assert hass.states.get(_eid(hass, entry, "time", "wochenende_zeit_1_aus")).state == "09:00:00"
