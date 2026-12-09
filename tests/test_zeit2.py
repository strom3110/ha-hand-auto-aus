"""Tests: Wiederholung, Ausnahmetage, Gültigkeit, Rechte, Fehlerstopp, Protokoll, Kalender."""
import asyncio
from datetime import datetime, timezone

ECHTZEIT = datetime.now(timezone.utc)  # vor dem Einfrieren der Uhr

import pytest
from homeassistant.core import Context, HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError
from homeassistant.setup import async_setup_component
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from .test_hand_auto_aus import _base, _eid, _local, _select, _setup, _st, _sub


async def _own(hass, freezer, when, **opts):
    await hass.config.async_set_time_zone("Europe/Berlin")
    freezer.move_to(_local(*when))
    await _base(hass)
    entry = await _setup(hass, [_sub("S1", "Dose A", output_entities=["input_boolean.a"])], **opts)
    await _select(hass, _eid(hass, "G1", "select", "betriebsart"), "auto")
    return entry


async def _svc(hass, service, context=None, **data):
    await hass.services.async_call(
        "hand_auto_aus", service, {"eintrag_id": "G1", **data}, blocking=True, context=context
    )
    await hass.async_block_till_done()


def _grund(hass):
    return hass.states.get(_eid(hass, "G1", "binary_sensor", "soll")).attributes["zeitplan_grund"]


async def test_ausnahme_und_gueltigkeit(hass: HomeAssistant, freezer) -> None:
    await _own(hass, freezer, (2026, 12, 7, 6, 0))  # Montag 06:00
    assert _st(hass, "input_boolean.a") == "on"

    await _svc(hass, "tag_auslassen", datum="2026-12-07")
    assert _st(hass, "input_boolean.a") == "off"
    assert _grund(hass) == "Tag ausgelassen"
    await _svc(hass, "tag_auslassen", datum="2026-12-07")  # umschalten = wieder frei
    assert _st(hass, "input_boolean.a") == "on"

    await _svc(hass, "wiederholung_setzen", gueltig_ab="2026-12-08")
    assert _st(hass, "input_boolean.a") == "off"
    assert _grund(hass) == "gültig erst ab 08.12.2026"
    await _svc(hass, "wiederholung_setzen", gueltig_ab="", gueltig_bis="2026-12-06")
    assert _grund(hass) == "Gültigkeit endete am 06.12.2026"
    await _svc(hass, "wiederholung_setzen", gueltig_bis="")
    assert _st(hass, "input_boolean.a") == "on"

    with pytest.raises(HomeAssistantError):
        await _svc(hass, "wiederholung_setzen", gueltig_ab="2026-12-10", gueltig_bis="2026-12-01")


async def test_alle_zwei_wochen(hass: HomeAssistant, freezer) -> None:
    await _own(hass, freezer, (2026, 12, 7, 6, 0))
    await _svc(hass, "wiederholung_setzen", intervall=2, startwoche="2026-12-02")  # Woche ab 30.11.
    assert _st(hass, "input_boolean.a") == "off"
    assert _grund(hass) == "Woche ausgelassen (alle 2 Wochen)"
    soll = hass.states.get(_eid(hass, "G1", "binary_sensor", "soll"))
    assert soll.attributes["wiederholung"]["referenz"] == "2026-11-30"
    # Nächster Wechsel liegt in der übernächsten Woche (Mo 14.12. 05:30)
    assert soll.attributes["naechster_wechsel"].startswith("2026-12-14T05:30")

    freezer.move_to(_local(2026, 12, 14, 6, 0))
    async_fire_time_changed(hass, _local(2026, 12, 14, 6, 0)); await hass.async_block_till_done()
    assert _st(hass, "input_boolean.a") == "on"


async def test_rechte(hass: HomeAssistant, freezer, hass_admin_user) -> None:
    await _own(hass, freezer, (2026, 12, 7, 6, 0))
    entry = hass.config_entries.async_get_entry("G1")
    user = await hass.auth.async_create_user("Gast", group_ids=["system-users"])
    fremd = await hass.auth.async_create_user("Fremd", group_ids=["system-users"])
    hass.config_entries.async_update_entry(entry, options={**entry.options, "erlaubte_benutzer": [user.id]})
    await hass.async_block_till_done()
    sel = _eid(hass, "G1", "select", "betriebsart")

    # Erlaubter Benutzer
    await hass.services.async_call("select", "select_option", {"entity_id": sel, "option": "aus"}, blocking=True, context=Context(user_id=user.id))
    assert _st(hass, sel) == "aus"
    # Nicht erlaubt
    with pytest.raises(HomeAssistantError, match="Keine Berechtigung"):
        await hass.services.async_call("select", "select_option", {"entity_id": sel, "option": "hand"}, blocking=True, context=Context(user_id=fremd.id))
    assert _st(hass, sel) == "aus"
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, "G1", "time", "zeit_1_ein"), "time": "04:00:00"}, blocking=True, context=Context(user_id=fremd.id))
    with pytest.raises(HomeAssistantError):
        await _svc(hass, "tag_auslassen", context=Context(user_id=fremd.id), datum="2026-12-08")
    # Admin und Automation (ohne Benutzer) dürfen immer
    await hass.services.async_call("select", "select_option", {"entity_id": sel, "option": "hand"}, blocking=True, context=Context(user_id=hass_admin_user.id))
    assert _st(hass, sel) == "hand"
    await _select(hass, sel, "auto")
    assert _st(hass, sel) == "auto"


async def test_fehlerstopp_und_protokoll(hass: HomeAssistant, hass_ws_client) -> None:
    calls = []

    async def knx_send(call: ServiceCall):
        calls.append(call.data["payload"])
        raise HomeAssistantError("Bus nicht erreichbar")

    hass.services.async_register("knx", "send", knx_send)
    await _base(hass)
    assert await async_setup_component(hass, "websocket_api", {})
    await _setup(hass, [_sub("S1", "Fenster", knx_address="0/3/1")], schedule_entity="schedule.plan", fehlerstopp=3)
    sel = _eid(hass, "G1", "select", "betriebsart")
    stopp = _eid(hass, "G1", "binary_sensor", "angehalten")
    for mode in ("hand", "aus", "hand"):
        await _select(hass, sel, mode)
    assert _st(hass, stopp) == "on"
    soll = hass.states.get(_eid(hass, "S1", "binary_sensor", "ausgang_soll"))
    assert soll.attributes["grund"].startswith("Angehalten")
    n = len(calls)
    await _select(hass, sel, "aus")  # angehalten: nichts senden
    hass.config_entries.async_get_entry("G1").runtime_data._on_resend(None)
    await hass.async_block_till_done()
    assert len(calls) == n

    # Fortsetzen: sendet wieder (schlägt erneut fehl, Zähler beginnt bei 1)
    async def knx_ok(call: ServiceCall):
        calls.append(call.data["payload"])

    hass.services.async_register("knx", "send", knx_ok)
    await _svc(hass, "fortsetzen")
    assert _st(hass, stopp) == "off"
    assert calls[-1] == 0  # Betriebsart steht auf Aus

    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "hand_auto_aus/protokoll", "eintrag_id": "G1"})
    res = (await client.receive_json())["result"]
    typen = [e["typ"] for e in res["eintraege"]]
    assert "stopp" in typen and "fehler" in typen and "modus" in typen
    assert res["eintraege"][0]["n"] > res["eintraege"][-1]["n"]  # neueste zuerst
    assert any("angehalten nach 3 Fehlern" in e["text"] for e in res["eintraege"])
    # Nur neue Einträge seit einer Nummer
    await client.send_json_auto_id({"type": "hand_auto_aus/protokoll", "seit": res["seq"]})
    assert (await client.receive_json())["result"]["eintraege"] == []


async def test_kalender_ws(hass: HomeAssistant, freezer, hass_ws_client) -> None:
    await _own(hass, freezer, (2026, 12, 7, 6, 0))
    assert await async_setup_component(hass, "websocket_api", {})
    await _svc(hass, "tag_auslassen", datum="2026-12-08")
    await hass.services.async_call("time", "set_value", {"entity_id": _eid(hass, "G1", "time", "wochenende_zeit_2_aus"), "time": "01:00:00"}, blocking=True)
    freezer.move_to(ECHTZEIT)  # Anmeldung am Websocket braucht die echte Uhrzeit
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": "hand_auto_aus/kalender", "eintrag_id": "G1", "start": "2026-12-07", "tage": 8})
    res = (await client.receive_json())["result"]
    tage = {t["datum"]: t for t in res["tage"]}
    assert tage["2026-12-07"]["fenster"] == [[0, 1.0], [5.5, 9.0], [16.0, 22.5]]  # Sonntagsfenster reicht in den Montag
    assert tage["2026-12-08"]["ausnahme"] and tage["2026-12-08"]["fenster"] == []
    assert tage["2026-12-12"]["fenster"] == [[5.5, 9.0], [16.0, 24]]  # Samstag bis Mitternacht
    assert tage["2026-12-13"]["fenster"][0] == [0, 1.0]  # Rest am Sonntag früh
    assert res["darf_aendern"] is True
