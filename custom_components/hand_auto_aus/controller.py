"""Schaltlogik: Gruppe (Zeitplan, Hauptbetriebsart) mit mehreren Ausgängen."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from datetime import date, datetime, time, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_NAME, EVENT_HOMEASSISTANT_STARTED, STATE_ON
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

from .const import (
    CAL_LOGIC_ONLY,
    CONF_CALENDAR_LOGIC,
    CONF_ALLOWED_USERS,
    CONF_CALENDARS,
    CONF_CHECK_FEEDBACK,
    CONF_ERROR_STOP,
    CONF_FEEDBACK_RETRIES,
    CONF_FEEDBACK_WAIT,
    CONF_KNX_ADDRESS,
    CONF_KNX_FEEDBACK,
    CONF_MONTHS,
    CONF_NOTIFY,
    CONF_OUTPUT_ENTITIES,
    CONF_RESEND_AUS,
    CONF_RESEND_AUTO,
    CONF_RESEND_HAND,
    CONF_RESEND_MINUTE,
    CONF_SCHEDULE,
    DEFAULT_TIMES,
    DEFAULTS,
    DOMAIN,
    MODE_AUS,
    MODE_AUTO,
    MODE_GRUPPE,
    MODE_HAND,
    MODE_MANUELL,
    MODES,
    MONTH_KEYS,
    OUTPUT_MODES,
    STARTUP_DELAY,
    SUBENTRY_AUSGANG,
    WDH_DEFAULT,
    WEEKDAY_KEYS,
    WEEKEND_PREFIX,
    WEEKEND_TIME_KEYS,
    WINDOWS,
)
from .protokoll import (
    TYP_EINSTELLUNG,
    TYP_FEHLER,
    TYP_INFO,
    TYP_MODUS,
    TYP_SCHALTEN,
    TYP_STOPP,
    get_protokoll,
    group_store,
)

MODE_TEXT = {
    MODE_GRUPPE: "Wie Gruppe",
    MODE_HAND: "Hand Ein",
    MODE_AUTO: "Automatik",
    MODE_AUS: "Aus",
    MODE_MANUELL: "Manuell",
}
DAY_TEXT = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
NEXT_CHANGE_DAYS = 400  # reicht auch für „alle 52 Wochen“

_LOGGER = logging.getLogger(__name__)


def parse_knx_addresses(raw: str | None) -> list[str]:
    """'1/2/3, 1/2/4; 5/0/1' -> ['1/2/3', '1/2/4', '5/0/1']."""
    if not raw:
        return []
    return [a.strip() for a in str(raw).replace(";", ",").split(",") if a.strip()]


def _as_list(value: Any) -> list[str]:
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return list(value)


class _Listeners:
    """Einfache Listener-Liste für Entitäten."""

    def __init__(self) -> None:
        self._listeners: list[CALLBACK_TYPE] = []

    @callback
    def async_add_listener(self, update_callback: CALLBACK_TYPE) -> CALLBACK_TYPE:
        self._listeners.append(update_callback)

        @callback
        def remove() -> None:
            if update_callback in self._listeners:
                self._listeners.remove(update_callback)

        return remove

    @callback
    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()


_TRIGGER_TEXT = {
    "start": "Start",
    "modus": "Modus geändert",
    "gruppenmodus": "Betriebsart der Gruppe",
    "zeitplan": "Zeitplan",
    "fortsetzen": "fortgesetzt",
}


def _iso(value: Any) -> date | None:
    if not value:
        return None
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


# =============================================================================
# Ausgang
# =============================================================================
class OutputController(_Listeners):
    """Ein Ausgang (Steckdose) mit eigener Adresse, Rückmeldung und eigenem Modus."""

    def __init__(self, group: HandAutoAusController, subentry: ConfigSubentry) -> None:
        super().__init__()
        self.group = group
        self.hass = group.hass
        self.subentry = subentry
        self.own_mode: str = MODE_GRUPPE
        self.desired: bool | None = None
        self.reason: str = ""
        self.feedback_problem: bool = False
        self.last_sent: datetime | None = None
        self._last_applied: bool | None = None
        self._fb_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    # ------------------------------------------------------------- Konfiguration
    @property
    def subentry_id(self) -> str:
        return self.subentry.subentry_id

    @property
    def name(self) -> str:
        return self.subentry.data.get(CONF_NAME) or self.subentry.title

    @property
    def output_entities(self) -> list[str]:
        return _as_list(self.subentry.data.get(CONF_OUTPUT_ENTITIES))

    @property
    def knx_addresses(self) -> list[str]:
        return parse_knx_addresses(self.subentry.data.get(CONF_KNX_ADDRESS))

    @property
    def feedback_entity(self) -> str | None:
        fb = _as_list(self.subentry.data.get(CONF_KNX_FEEDBACK))
        return fb[0] if fb else None

    @property
    def feedback_state(self) -> str | None:
        if not self.feedback_entity:
            return None
        state = self.hass.states.get(self.feedback_entity)
        return state.state if state else None

    # --------------------------------------------------------------------- Modus
    @property
    def effective_mode(self) -> str:
        return self.group.mode if self.own_mode == MODE_GRUPPE else self.own_mode

    @callback
    def restore_mode(self, mode: str) -> None:
        if mode in OUTPUT_MODES:
            self.own_mode = mode

    async def async_set_mode(self, mode: str, user_id: str | None = None) -> None:
        if mode not in OUTPUT_MODES:
            raise ValueError(mode)
        await self.group.async_check_user(user_id)
        if mode != self.own_mode:
            self.group.log(TYP_MODUS, f"Modus → {MODE_TEXT[mode]}", self.name, user_id)
        self.own_mode = mode
        await self.async_apply("modus")

    def compute(self) -> bool | None:
        mode = self.effective_mode
        suffix = " (Gruppe)" if self.own_mode == MODE_GRUPPE else ""
        if self.group.halted and mode != MODE_MANUELL:
            self.reason = "Angehalten nach Fehlern – HA schaltet nicht"
            return None
        if mode == MODE_HAND:
            self.desired, self.reason = True, "Hand Ein" + suffix
        elif mode == MODE_AUS:
            self.desired, self.reason = False, "Aus" + suffix
        elif mode == MODE_AUTO:
            self.desired, self.reason = self.group.auto_desired, self.group.auto_reason
        else:
            self.reason = "Manuell – HA schaltet nicht" + suffix
            return None
        return self.desired

    @property
    def needs_apply(self) -> bool:
        """Automatik-Ausgang, dessen Sollzustand sich geändert hat."""
        return self.effective_mode == MODE_AUTO and self.compute() != self._last_applied

    @property
    def resend_wanted(self) -> bool:
        flags = {
            MODE_HAND: self.group.opt(CONF_RESEND_HAND),
            MODE_AUTO: self.group.opt(CONF_RESEND_AUTO),
            MODE_AUS: self.group.opt(CONF_RESEND_AUS),
        }
        return bool(self.knx_addresses) and bool(flags.get(self.effective_mode))

    # ------------------------------------------------------------------ Schalten
    async def async_apply(self, trigger: str, resend: bool = False) -> None:
        async with self._lock:
            desired = self.compute()
            self._notify()
            self.group._notify()
            if desired is None:  # Manuell oder angehalten
                return
            changed = desired != self._last_applied
            self._last_applied = desired
            _LOGGER.debug("%s: %s -> %s (%s)", self.name, trigger, desired, self.reason)
            if not resend and (changed or trigger != "zeitplan"):
                self.group.log(
                    TYP_SCHALTEN,
                    f"{'Ein' if desired else 'Aus'} – {self.reason} ({_TRIGGER_TEXT.get(trigger, trigger)})",
                    self.name,
                )

            ok = True
            if not resend and self.output_entities:
                try:
                    await self.hass.services.async_call(
                        "homeassistant",
                        "turn_on" if desired else "turn_off",
                        {"entity_id": self.output_entities},
                        blocking=True,
                    )
                except Exception as err:  # noqa: BLE001
                    _LOGGER.exception("%s: Schalten der Entitäten fehlgeschlagen", self.name)
                    ok = False
                    await self.group.async_report_error(self, f"Entitäten schalten fehlgeschlagen: {err}")

            addresses = self.knx_addresses
            if addresses:
                if self._fb_task and not self._fb_task.done():
                    self._fb_task.cancel()
                if await self._knx_send(addresses, desired):
                    if self.feedback_entity and self.group.opt(CONF_CHECK_FEEDBACK):
                        self._fb_task = self.group.entry.async_create_background_task(
                            self.hass,
                            self._check_feedback(addresses, desired),
                            f"{DOMAIN}_feedback_{self.subentry_id}",
                        )
                        return
                else:
                    ok = False
                    await self.group.async_report_error(
                        self, f"KNX-Senden an {', '.join(addresses)} fehlgeschlagen"
                    )
            if ok:
                self.group.report_ok()

    async def _knx_send(self, addresses: list[str], desired: bool) -> bool:
        if not self.hass.services.has_service("knx", "send"):
            _LOGGER.warning("%s: KNX-Integration nicht verfügbar", self.name)
            return False
        try:
            await self.hass.services.async_call(
                "knx",
                "send",
                {"address": addresses, "payload": 1 if desired else 0},
                blocking=True,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("%s: knx.send fehlgeschlagen", self.name)
            return False
        self.last_sent = dt_util.now()
        self._notify()
        return True

    async def _wait_for_state(self, entity_id: str, target: str, timeout: float) -> bool:
        if self.hass.states.is_state(entity_id, target):
            return True
        reached = asyncio.Event()

        @callback
        def _changed(event: Event[EventStateChangedData]) -> None:
            new = event.data["new_state"]
            if new is not None and new.state == target:
                reached.set()

        unsub = async_track_state_change_event(self.hass, [entity_id], _changed)
        try:
            async with asyncio.timeout(timeout):
                await reached.wait()
            return True
        except TimeoutError:
            return self.hass.states.is_state(entity_id, target)
        finally:
            unsub()

    @callback
    def _set_problem(self, value: bool) -> None:
        if self.feedback_problem != value:
            self.feedback_problem = value
            self._notify()
            self.group._notify()

    async def _check_feedback(self, addresses: list[str], desired: bool) -> None:
        fb = self.feedback_entity
        if not fb or not self.group.opt(CONF_CHECK_FEEDBACK):
            return
        target = STATE_ON if desired else "off"
        wait = float(self.group.opt(CONF_FEEDBACK_WAIT) or 5)
        retries = int(self.group.opt(CONF_FEEDBACK_RETRIES) or 0)
        notification_id = f"{DOMAIN}_{self.subentry_id}"

        for attempt in range(retries + 1):
            if await self._wait_for_state(fb, target, wait):
                self.group.report_ok()
                if self.feedback_problem:
                    self._set_problem(False)
                    self.group.log(TYP_INFO, "Rückmeldung wieder in Ordnung", self.name)
                    await self.hass.services.async_call(
                        "persistent_notification", "dismiss",
                        {"notification_id": notification_id},
                    )
                return
            if attempt < retries:
                _LOGGER.info("%s: Rückmeldung fehlt, sende erneut", self.name)
                await self._knx_send(addresses, desired)

        self._set_problem(True)
        state = self.hass.states.get(fb)
        _LOGGER.warning("%s: Rückmeldung %s blieb %s", self.name, fb, state and state.state)
        await self.group.async_report_error(
            self,
            f"Rückmeldung fehlt: Soll {'EIN' if desired else 'AUS'}, "
            f"{fb} = {state.state if state else 'unbekannt'}",
        )
        if self.group.opt(CONF_NOTIFY):
            await self.hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "title": "KNX-Rückmeldung fehlt",
                    "message": (
                        f"{self.group.entry.title} / {self.name}: Soll "
                        f"{'EIN' if desired else 'AUS'} an {', '.join(addresses)}, "
                        f"Rückmeldung {fb} = {state.state if state else 'unbekannt'}."
                    ),
                    "notification_id": notification_id,
                },
            )

    @callback
    def stop(self) -> None:
        if self._fb_task and not self._fb_task.done():
            self._fb_task.cancel()


# =============================================================================
# Gruppe
# =============================================================================
class HandAutoAusController(_Listeners):
    """Gruppe: gemeinsamer Zeitplan und Hauptbetriebsart für alle Ausgänge."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        super().__init__()
        self.hass = hass
        self.entry = entry
        self.mode: str = MODE_AUTO
        self.auto_desired: bool = False
        self.auto_reason: str = ""
        self.desired: bool | None = None
        self.reason: str = ""
        self._unsubs: list[CALLBACK_TYPE] = []
        self._started_unsub: CALLBACK_TYPE | None = None
        self._running = False  # erst nach der Startverzögerung schalten
        self.times: dict[str, time] = {
            k: dt_util.parse_time(v) for k, v in DEFAULT_TIMES.items()
        }
        self._restored_times: set[str] = set()
        self.weekdays: dict[str, bool] = {k: True for k in WEEKDAY_KEYS}
        # Startwerte aus dem Einrichtungs-Assistenten (gelten, bis Entitäten eigene Werte haben)
        for key, value in (entry.data.get("start_zeiten") or {}).items():
            if key in self.times and (parsed := dt_util.parse_time(str(value))) is not None:
                self.times[key] = parsed
                self._restored_times.add(key)
        if start_days := entry.data.get("start_wochentage"):
            self.weekdays = {k: k in start_days for k in WEEKDAY_KEYS}
        if entry.data.get("start_modus") in MODES:
            self.mode = entry.data["start_modus"]
        opt_months = [str(m) for m in (entry.options.get(CONF_MONTHS) or DEFAULTS[CONF_MONTHS])]
        self.months: dict[str, bool] = {
            k: str(i + 1) in opt_months for i, k in enumerate(MONTH_KEYS)
        }
        self.wdh: dict[str, Any] = dict(WDH_DEFAULT)
        self.halted: bool = False
        self.error_count: int = 0
        self._store = group_store(hass, entry.entry_id)
        self._log = get_protokoll(hass)
        self._next_cache: tuple[Any, Any] | None = None
        self.outputs: dict[str, OutputController] = {
            sid: OutputController(self, sub)
            for sid, sub in entry.subentries.items()
            if sub.subentry_type == SUBENTRY_AUSGANG
        }

    # ------------------------------------------------------------------ Optionen
    def opt(self, key: str) -> Any:
        return self.entry.options.get(key, DEFAULTS.get(key))

    # ------------------------------------------------------- Speicher, Protokoll
    async def async_load_store(self) -> None:
        data = await self._store.async_load() or {}
        wdh = {**WDH_DEFAULT, **(data.get("wiederholung") or {})}
        wdh["ausnahmen"] = sorted(set(wdh.get("ausnahmen") or []))
        self.wdh = wdh
        self.halted = bool(data.get("angehalten"))
        self.error_count = int(data.get("fehler") or 0)

    @callback
    def _save(self) -> None:
        self._store.async_delay_save(
            lambda: {
                "wiederholung": self.wdh,
                "angehalten": self.halted,
                "fehler": self.error_count,
            },
            1,
        )

    @callback
    def log(
        self, typ: str, text: str, ausgang: str | None = None, user_id: str | None = None
    ) -> None:
        self._log.add(self.entry.entry_id, self.entry.title, typ, text, ausgang, user_id)

    # ------------------------------------------------------------------ Rechte
    @property
    def allowed_users(self) -> list[str]:
        return _as_list(self.opt(CONF_ALLOWED_USERS))

    async def async_check_user(self, user_id: str | None) -> None:
        """Änderung erlaubt? System/Automationen (ohne Benutzer) und Admins immer."""
        allowed = self.allowed_users
        if user_id is None or not allowed or user_id in allowed:
            return
        user = await self.hass.auth.async_get_user(user_id)
        if user is not None and user.is_admin:
            return
        name = user.name if user else user_id
        self.log(TYP_FEHLER, f"Änderung abgelehnt: {name} hat keine Berechtigung", user_id=user_id)
        raise HomeAssistantError(
            f"Keine Berechtigung: {name} darf die Gruppe „{self.entry.title}“ nicht ändern."
        )

    # -------------------------------------------------------------- Fehlerstopp
    @callback
    def report_ok(self) -> None:
        if self.error_count:
            self.error_count = 0
            self._save()

    async def async_report_error(self, out: OutputController, text: str) -> None:
        self.error_count += 1
        self.log(TYP_FEHLER, f"{text} (Fehler {self.error_count} in Folge)", out.name)
        limit = int(self.opt(CONF_ERROR_STOP) or 0)
        if limit and self.error_count >= limit and not self.halted:
            self.halted = True
            self.log(
                TYP_STOPP,
                f"Ausführung angehalten nach {self.error_count} Fehlern in Folge",
            )
            for o in self.outputs.values():
                o.compute()
                o._notify()
            await self.hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "title": f"{self.entry.title}: Ausführung angehalten",
                    "message": (
                        f"Nach {self.error_count} Fehlern in Folge schaltet die Gruppe "
                        f"„{self.entry.title}“ nicht mehr. Letzter Fehler ({out.name}): {text}. "
                        "Ursache beheben und in der Karte „Fortsetzen“ drücken."
                    ),
                    "notification_id": f"{DOMAIN}_stopp_{self.entry.entry_id}",
                },
            )
        self._save()
        self._notify()

    async def async_resume(self, user_id: str | None = None) -> None:
        await self.async_check_user(user_id)
        was = self.halted
        self.halted = False
        self.error_count = 0
        self._save()
        if was:
            self.log(TYP_STOPP, "Ausführung fortgesetzt", user_id=user_id)
            await self.hass.services.async_call(
                "persistent_notification",
                "dismiss",
                {"notification_id": f"{DOMAIN}_stopp_{self.entry.entry_id}"},
            )
        self._compute()
        self._notify()
        await asyncio.gather(*(o.async_apply("fortsetzen") for o in self.outputs.values()))

    # -------------------------------------------------------------- Wiederholung
    async def async_set_wiederholung(
        self, user_id: str | None = None, **changes: Any
    ) -> None:
        """intervall, referenz, ab, bis ändern (None/'' löscht ab, bis)."""
        await self.async_check_user(user_id)
        wdh = dict(self.wdh)
        texts = []
        if "intervall" in changes and changes["intervall"] is not None:
            n = max(1, min(52, int(changes["intervall"])))
            if n != wdh["intervall"]:
                wdh["intervall"] = n
                texts.append("jede Woche" if n == 1 else f"alle {n} Wochen")
                if n > 1 and not changes.get("referenz") and not wdh.get("referenz"):
                    wdh["referenz"] = _monday(dt_util.now().date()).isoformat()
        if changes.get("referenz"):
            ref = _iso(changes["referenz"])
            if ref is None:
                raise HomeAssistantError("Ungültiges Datum für die Startwoche")
            wdh["referenz"] = _monday(ref).isoformat()
            texts.append(f"Startwoche {_monday(ref).strftime('%d.%m.%Y')}")
        for key, label in (("ab", "gültig ab"), ("bis", "gültig bis")):
            if key in changes:
                raw = changes[key]
                val = _iso(raw)
                if raw not in (None, "") and val is None:
                    raise HomeAssistantError(f"Ungültiges Datum für {label}")
                new = val.isoformat() if val else None
                if new != wdh.get(key):
                    wdh[key] = new
                    texts.append(f"{label} {val.strftime('%d.%m.%Y') if val else '–'}")
        if wdh.get("ab") and wdh.get("bis") and wdh["ab"] > wdh["bis"]:
            raise HomeAssistantError("„Gültig ab“ liegt nach „Gültig bis“")
        if not texts:
            return
        self.wdh = wdh
        self._save()
        self.log(TYP_EINSTELLUNG, "Wiederholung: " + ", ".join(texts), user_id=user_id)
        self._settings_changed()

    async def async_set_ausnahme(
        self, day: Any, aktion: str = "umschalten", user_id: str | None = None
    ) -> None:
        """Einen Tag auslassen (hinzufuegen), wieder freigeben (entfernen) oder umschalten."""
        await self.async_check_user(user_id)
        d = _iso(day)
        if d is None:
            raise HomeAssistantError("Ungültiges Datum")
        key = d.isoformat()
        current = set(self.wdh.get("ausnahmen") or [])
        add = key not in current if aktion == "umschalten" else aktion == "hinzufuegen"
        if add == (key in current):
            return
        if add:
            current.add(key)
        else:
            current.discard(key)
        # Vergangene Ausnahmen aufräumen (älter als 60 Tage)
        limit = (dt_util.now().date() - timedelta(days=60)).isoformat()
        self.wdh = {**self.wdh, "ausnahmen": sorted(x for x in current if x >= limit)}
        self._save()
        self.log(
            TYP_EINSTELLUNG,
            f"{d.strftime('%d.%m.%Y')} {'ausgelassen' if add else 'wieder freigegeben'}",
            user_id=user_id,
        )
        self._settings_changed()

    @property
    def schedule_entity(self) -> str | None:
        return self.opt(CONF_SCHEDULE) or None

    @property
    def uses_own_times(self) -> bool:
        return self.schedule_entity is None

    @property
    def calendars(self) -> list[str]:
        return _as_list(self.opt(CONF_CALENDARS))

    @property
    def has_feedback(self) -> bool:
        return any(o.feedback_entity for o in self.outputs.values())

    @property
    def feedback_problem(self) -> bool:
        return any(o.feedback_problem for o in self.outputs.values())

    @property
    def problem_outputs(self) -> list[str]:
        return [o.name for o in self.outputs.values() if o.feedback_problem]

    # ------------------------------------------------------------------- Start
    @callback
    def restore_mode(self, mode: str) -> None:
        if mode in MODES:
            self.mode = mode

    @callback
    def set_time(
        self, key: str, value: time, apply: bool = True, user_id: str | None = None
    ) -> None:
        old = self.times.get(key)
        self.times[key] = value
        if apply:
            if old != value:
                profil = "Wochenende" if key.startswith(WEEKEND_PREFIX) else "Werktag"
                nr = key.removeprefix(WEEKEND_PREFIX).split("_")[1]
                art = "Ein" if key.endswith("_ein") else "Aus"
                self.log(
                    TYP_EINSTELLUNG,
                    f"{profil} Zeit {nr} {art}: {old.strftime('%H:%M') if old else '–'} → {value.strftime('%H:%M')}",
                    user_id=user_id,
                )
            self._settings_changed()
        else:
            self._restored_times.add(key)

    @callback
    def set_weekday(
        self, key: str, value: bool, apply: bool = True, user_id: str | None = None
    ) -> None:
        old = self.weekdays.get(key)
        self.weekdays[key] = value
        if apply:
            if old != value:
                self.log(
                    TYP_EINSTELLUNG,
                    f"{key.capitalize()} {'aktiv' if value else 'frei'}",
                    user_id=user_id,
                )
            self._settings_changed()

    @callback
    def set_month(
        self, key: str, value: bool, apply: bool = True, user_id: str | None = None
    ) -> None:
        old = self.months.get(key)
        self.months[key] = value
        if apply:
            if old != value:
                name = "März" if key == "maerz" else key.capitalize()
                self.log(
                    TYP_EINSTELLUNG, f"{name} {'aktiv' if value else 'aus'}", user_id=user_id
                )
            self._settings_changed()

    @callback
    def finish_restore(self) -> None:
        """Wochenendzeiten ohne gespeicherten Wert übernehmen die Werktagszeiten."""
        for key in WEEKEND_TIME_KEYS:
            if key not in self._restored_times:
                self.times[key] = self.times[key.removeprefix(WEEKEND_PREFIX)]
        self._compute()
        for out in self.outputs.values():
            out.compute()
            out._notify()
        self._notify()

    async def async_start(self) -> None:
        hass = self.hass
        watch = [e for e in [self.schedule_entity, *self.calendars] if e]
        if watch:
            self._unsubs.append(async_track_state_change_event(hass, watch, self._on_auto_input))
        for out in self.outputs.values():
            if out.feedback_entity:
                self._unsubs.append(
                    async_track_state_change_event(
                        hass, [out.feedback_entity], self._feedback_cb(out)
                    )
                )
        self._unsubs.append(
            async_track_time_change(hass, self._on_new_day, hour=0, minute=0, second=10)
        )
        if self.uses_own_times:
            self._unsubs.append(async_track_time_change(hass, self._on_tick, second=0))
        self._unsubs.append(
            async_track_time_change(
                hass, self._on_resend, minute=int(self.opt(CONF_RESEND_MINUTE) or 0), second=0
            )
        )

        @callback
        def _start_apply(_now: Any = None) -> None:
            self._running = True
            self._compute()
            for out in self.outputs.values():
                self._schedule(out, "start")

        if hass.is_running:
            _start_apply()
        else:
            @callback
            def _on_started(_event: Event) -> None:
                self._started_unsub = None  # einmaliger Listener ist damit erledigt
                self._unsubs.append(async_call_later(hass, STARTUP_DELAY, _start_apply))

            self._started_unsub = hass.bus.async_listen_once(
                EVENT_HOMEASSISTANT_STARTED, _on_started
            )

    async def async_stop(self) -> None:
        if self._started_unsub is not None:
            self._started_unsub()
            self._started_unsub = None
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        for out in self.outputs.values():
            out.stop()

    @callback
    def _schedule(self, out: OutputController, trigger: str, resend: bool = False) -> None:
        self.entry.async_create_task(
            self.hass, out.async_apply(trigger, resend), f"{DOMAIN}_{trigger}_{out.subentry_id}"
        )

    # ------------------------------------------------------------- Ereignisse
    def _feedback_cb(self, out: OutputController) -> Callable[[Event], None]:
        @callback
        def _cb(_event: Event) -> None:
            out._notify()
            self._notify()

        return _cb

    @callback
    def _on_auto_input(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if old is not None and new is not None and old.state == new.state:
            return  # nur Attribute geändert
        self._settings_changed()

    @callback
    def _on_tick(self, _now: datetime) -> None:
        self._settings_changed()

    @callback
    def _on_new_day(self, _now: datetime) -> None:
        self._settings_changed()

    @callback
    def _settings_changed(self) -> None:
        """Zeitplan neu bewerten; nur Automatik-Ausgänge mit geändertem Soll schalten."""
        self._next_cache = None
        self._compute()
        self._notify()
        for out in self.outputs.values():
            if self._running and out.needs_apply:
                self._schedule(out, "zeitplan")
            else:
                out._notify()

    @callback
    def _on_resend(self, _now: datetime) -> None:
        if not self._running:
            return
        for out in self.outputs.values():
            if out.resend_wanted:
                self._schedule(out, "wiederholung", resend=True)

    async def async_set_mode(self, mode: str, user_id: str | None = None) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        await self.async_check_user(user_id)
        if mode != self.mode:
            self.log(TYP_MODUS, f"Betriebsart → {MODE_TEXT[mode]}", user_id=user_id)
        self.mode = mode
        self._compute()
        self._notify()
        await asyncio.gather(
            *(o.async_apply("gruppenmodus") for o in self.outputs.values() if o.own_mode == MODE_GRUPPE)
        )

    # ------------------------------------------------------------------ Logik
    def _windows(self, weekday: int) -> list[tuple[time, time]]:
        """Zeitfenster des Tages: Mo–Fr Werktag, Sa/So Wochenende."""
        prefix = WEEKEND_PREFIX if weekday % 7 >= 5 else ""
        return [(self.times[prefix + a], self.times[prefix + b]) for a, b in WINDOWS]

    def day_reason(self, d: date, weekdays: bool = True) -> str | None:
        """Warum ist der Tag gesperrt? None = Tag ist frei für die Automatik."""
        w = self.wdh
        if (ab := _iso(w.get("ab"))) and d < ab:
            return f"gültig erst ab {ab.strftime('%d.%m.%Y')}"
        if (bis := _iso(w.get("bis"))) and d > bis:
            return f"Gültigkeit endete am {bis.strftime('%d.%m.%Y')}"
        if d.isoformat() in (w.get("ausnahmen") or []):
            return "Tag ausgelassen"
        n = int(w.get("intervall") or 1)
        if n > 1:
            ref = _iso(w.get("referenz")) or _monday(d)
            if ((_monday(d) - _monday(ref)).days // 7) % n:
                return f"Woche ausgelassen (alle {n} Wochen)"
        if weekdays and self.uses_own_times and not self.weekdays[WEEKDAY_KEYS[d.weekday()]]:
            return f"{DAY_TEXT[d.weekday()]} ist frei"
        return None

    def _window_active(self, now: datetime) -> bool:
        """Liegt 'now' in einem Zeitfenster? Fenster über Mitternacht gehören zum Starttag."""
        t = now.time().replace(tzinfo=None)
        today = now.date()
        if self.day_reason(today) is None:
            for on, off in self._windows(today.weekday()):
                if on == off:
                    continue
                if (on < off and on <= t < off) or (on > off and t >= on):
                    return True
        prev = today - timedelta(days=1)
        if self.day_reason(prev) is None:
            for on, off in self._windows(prev.weekday()):
                if on > off and t < off:
                    return True
        return False

    def _auto_at(self, now: datetime | None = None) -> tuple[bool, str]:
        hass = self.hass
        now = now or dt_util.now()
        if not self.months[MONTH_KEYS[now.month - 1]]:
            return False, "Monat nicht aktiv"
        cals = self.calendars
        if cals:
            active = any(hass.states.is_state(c, STATE_ON) for c in cals)
            if self.opt(CONF_CALENDAR_LOGIC) == CAL_LOGIC_ONLY and not active:
                return False, "kein Kalendertermin"
            if self.opt(CONF_CALENDAR_LOGIC) != CAL_LOGIC_ONLY and active:
                return False, "durch Kalender gesperrt"
        if self.uses_own_times:
            if self._window_active(now):
                return True, "Schaltzeit aktiv"
            return False, self.day_reason(now.date()) or "außerhalb der Schaltzeit"
        if reason := self.day_reason(now.date()):
            return False, reason
        if hass.states.is_state(self.schedule_entity, STATE_ON):
            return True, "Zeitplan aktiv"
        return False, "außerhalb der Schaltzeit"

    def _compute(self) -> None:
        self.auto_desired, self.auto_reason = self._auto_at()
        if self.mode == MODE_HAND:
            self.desired, self.reason = True, "Hand Ein"
        elif self.mode == MODE_AUS:
            self.desired, self.reason = False, "Aus"
        elif self.mode == MODE_AUTO:
            self.desired, self.reason = self.auto_desired, self.auto_reason
        else:
            self.desired, self.reason = None, "Manuell – HA schaltet nicht"
        if self.halted and self.mode != MODE_MANUELL:
            self.desired, self.reason = None, "Angehalten nach Fehlern – HA schaltet nicht"

    # --------------------------------------------------------------- Anzeige
    @property
    def next_change(self) -> Any:
        """Nächster Schaltwechsel im Automatikbetrieb (ohne Kalender-Prognose)."""
        if not self.uses_own_times:
            state = self.hass.states.get(self.schedule_entity)
            return state.attributes.get("next_event") if state else None
        now = dt_util.now().replace(second=0, microsecond=0)
        if self._next_cache and self._next_cache[0] == now:
            return self._next_cache[1]
        result = self._next_change(now)
        self._next_cache = (now, result)
        return result

    def _next_change(self, now: datetime) -> Any:
        current, _ = self._auto_at(now)
        candidates: set[datetime] = set()
        for day in range(NEXT_CHANGE_DAYS):
            date = (now + timedelta(days=day)).date()
            candidates.add(dt_util.as_local(dt_util.start_of_local_day(date)))
            for t in self.times.values():
                candidates.add(
                    dt_util.as_local(
                        datetime.combine(date, t, tzinfo=dt_util.get_default_time_zone())
                    )
                )
        for cand in sorted(c for c in candidates if c > now):
            if self._auto_at(cand)[0] != current:
                return cand.isoformat()
        return None
