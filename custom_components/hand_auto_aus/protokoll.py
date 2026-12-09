"""Ausführungsprotokoll (letzte Einträge aller Gruppen) und Store je Gruppe."""

from __future__ import annotations

from collections import deque
from typing import Any

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DATA_LOG, DOMAIN, LOG_MAX

SAVE_DELAY = 10

# Arten der Einträge (Anzeige in der Protokoll-Karte)
TYP_SCHALTEN = "schalten"
TYP_MODUS = "modus"
TYP_EINSTELLUNG = "einstellung"
TYP_FEHLER = "fehler"
TYP_STOPP = "stopp"
TYP_INFO = "info"


class Protokoll:
    """Gemeinsames Protokoll, hält die letzten LOG_MAX Einträge."""

    def __init__(self, hass: HomeAssistant) -> None:
        self.hass = hass
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.protokoll")
        self.entries: deque[dict[str, Any]] = deque(maxlen=LOG_MAX)
        self._seq = 0

    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.entries.extend(data.get("eintraege", [])[-LOG_MAX:])
        self._seq = int(data.get("seq", len(self.entries)))

    @callback
    def add(
        self,
        gruppe_id: str,
        gruppe: str,
        typ: str,
        text: str,
        ausgang: str | None = None,
        user_id: str | None = None,
    ) -> None:
        self._seq += 1
        self.entries.append(
            {
                "n": self._seq,
                "t": dt_util.now().isoformat(timespec="seconds"),
                "gid": gruppe_id,
                "g": gruppe,
                "a": ausgang,
                "typ": typ,
                "text": text,
                "u": user_id,
            }
        )
        self._store.async_delay_save(self._data, SAVE_DELAY)

    @callback
    def _data(self) -> dict[str, Any]:
        return {"seq": self._seq, "eintraege": list(self.entries)}

    @property
    def seq(self) -> int:
        return self._seq


def get_protokoll(hass: HomeAssistant) -> Protokoll:
    """Protokoll aus hass.data (wird in async_setup angelegt)."""
    data = hass.data.setdefault(DOMAIN, {})
    if DATA_LOG not in data:
        data[DATA_LOG] = Protokoll(hass)
    return data[DATA_LOG]


def group_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, Any]]:
    """Gespeicherte Daten einer Gruppe: Wiederholung, Fehlerstopp."""
    return Store(hass, 1, f"{DOMAIN}.gruppe_{entry_id}")
