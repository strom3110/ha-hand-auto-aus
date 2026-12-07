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
