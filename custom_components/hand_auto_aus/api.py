"""Dienste und Websocket-Befehle: Wiederholung, Ausnahmetage, Fortsetzen, Protokoll, Kalender."""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .const import DOMAIN, LOG_MAX, MONTH_KEYS, WEEKEND_PREFIX, WINDOWS
from .controller import HandAutoAusController
from .protokoll import get_protokoll

ATTR_EINTRAG = "eintrag_id"


def _controller(hass: HomeAssistant, entry_id: str) -> HandAutoAusController:
    entry = hass.config_entries.async_get_entry(entry_id)
    if entry is None or entry.domain != DOMAIN or entry.state is not ConfigEntryState.LOADED:
        raise ServiceValidationError(f"Gruppe {entry_id} nicht gefunden oder nicht geladen")
    return entry.runtime_data


def _hours(t: Any) -> float:
    return t.hour + t.minute / 60


# ============================================================================ Dienste
SCHEMA_WDH = vol.Schema(
    {
        vol.Required(ATTR_EINTRAG): cv.string,
        vol.Optional("intervall"): vol.All(vol.Coerce(int), vol.Range(min=1, max=52)),
        vol.Optional("startwoche"): vol.Any(None, cv.string),
        vol.Optional("gueltig_ab"): vol.Any(None, cv.string),
        vol.Optional("gueltig_bis"): vol.Any(None, cv.string),
    }
)
SCHEMA_TAG = vol.Schema(
    {
        vol.Required(ATTR_EINTRAG): cv.string,
        vol.Required("datum"): cv.string,
        vol.Optional("aktion", default="umschalten"): vol.In(
            ["hinzufuegen", "entfernen", "umschalten"]
        ),
    }
)
SCHEMA_FORTSETZEN = vol.Schema({vol.Required(ATTR_EINTRAG): cv.string})


@callback
def async_register(hass: HomeAssistant) -> None:
    """Dienste und Websocket-Befehle einmalig registrieren."""
    if hass.services.has_service(DOMAIN, "fortsetzen"):
        return

    async def wiederholung(call: ServiceCall) -> None:
        c = _controller(hass, call.data[ATTR_EINTRAG])
        changes: dict[str, Any] = {}
        if "intervall" in call.data:
            changes["intervall"] = call.data["intervall"]
        if call.data.get("startwoche"):
            changes["referenz"] = call.data["startwoche"]
        if "gueltig_ab" in call.data:
            changes["ab"] = call.data["gueltig_ab"]
        if "gueltig_bis" in call.data:
            changes["bis"] = call.data["gueltig_bis"]
        await c.async_set_wiederholung(call.context.user_id, **changes)

    async def tag(call: ServiceCall) -> None:
        c = _controller(hass, call.data[ATTR_EINTRAG])
        await c.async_set_ausnahme(call.data["datum"], call.data["aktion"], call.context.user_id)

    async def fortsetzen(call: ServiceCall) -> None:
        await _controller(hass, call.data[ATTR_EINTRAG]).async_resume(call.context.user_id)

    hass.services.async_register(DOMAIN, "wiederholung_setzen", wiederholung, SCHEMA_WDH)
    hass.services.async_register(DOMAIN, "tag_auslassen", tag, SCHEMA_TAG)
    hass.services.async_register(DOMAIN, "fortsetzen", fortsetzen, SCHEMA_FORTSETZEN)

    websocket_api.async_register_command(hass, ws_protokoll)
    websocket_api.async_register_command(hass, ws_kalender)


# ========================================================================= Websocket
@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/protokoll",
        vol.Optional(ATTR_EINTRAG): vol.Any(None, str),
        vol.Optional("anzahl", default=200): vol.All(int, vol.Range(min=1, max=LOG_MAX)),
        vol.Optional("seit"): int,
    }
)
@websocket_api.async_response
async def ws_protokoll(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Protokolleinträge, neueste zuerst, mit Benutzernamen."""
    log = get_protokoll(hass)
    gid = msg.get(ATTR_EINTRAG)
    seit = msg.get("seit")
    entries = [
        e
        for e in reversed(log.entries)
        if (not gid or e["gid"] == gid) and (seit is None or e["n"] > seit)
    ][: msg["anzahl"]]
    names: dict[str, str] = {}
    for e in entries:
        uid = e.get("u")
        if uid and uid not in names:
            user = await hass.auth.async_get_user(uid)
            names[uid] = user.name if user and user.name else "unbekannt"
    connection.send_result(
        msg["id"],
        {
            "seq": log.seq,
            "gesamt": len(log.entries),
            "eintraege": [{**e, "benutzer": names.get(e.get("u") or "")} for e in entries],
        },
    )


@websocket_api.websocket_command(
    {
        vol.Required("type"): f"{DOMAIN}/kalender",
        vol.Required(ATTR_EINTRAG): str,
        vol.Required("start"): str,
        vol.Optional("tage", default=42): vol.All(int, vol.Range(min=1, max=93)),
    }
)
@callback
def ws_kalender(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Je Tag: gesperrt (Grund), Ausnahme, Monat aktiv und Einschaltfenster (Stunden)."""
    try:
        c = _controller(hass, msg[ATTR_EINTRAG])
        start = date.fromisoformat(msg["start"][:10])
    except (ServiceValidationError, ValueError) as err:
        connection.send_error(msg["id"], "invalid", str(err))
        return

    def windows(d: date) -> list[tuple[Any, Any]]:
        prefix = WEEKEND_PREFIX if d.weekday() >= 5 else ""
        return [(c.times[prefix + a], c.times[prefix + b]) for a, b in WINDOWS]

    tage = []
    for i in range(msg["tage"]):
        d = start + timedelta(days=i)
        grund = c.day_reason(d)
        fenster: list[list[float]] | None = None
        if c.uses_own_times:
            fenster = []
            if grund is None:
                for on, off in windows(d):
                    if on == off:
                        continue
                    fenster.append([_hours(on), _hours(off) if on < off else 24])
            prev = d - timedelta(days=1)
            if c.day_reason(prev) is None:
                for on, off in windows(prev):
                    if on > off and off != on:
                        fenster.append([0, _hours(off)])
            fenster.sort()
        tage.append(
            {
                "datum": d.isoformat(),
                "grund": grund,
                "ausnahme": d.isoformat() in (c.wdh.get("ausnahmen") or []),
                "monat_aktiv": c.months[MONTH_KEYS[d.month - 1]],
                "fenster": fenster,
            }
        )
    user = connection.user
    allowed = c.allowed_users
    connection.send_result(
        msg["id"],
        {
            "gruppe": c.entry.title,
            "wiederholung": c.wdh,
            "angehalten": c.halted,
            "darf_aendern": bool(user and (user.is_admin or not allowed or user.id in allowed)),
            "tage": tage,
        },
    )
