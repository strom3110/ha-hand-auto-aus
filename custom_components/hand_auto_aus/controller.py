"""Schaltlogik: Hand Ein / Automatik / Aus / Manuell."""

from __future__ import annotations

import asyncio
from datetime import datetime, time, timedelta
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, STATE_ON
from homeassistant.core import (
    CALLBACK_TYPE,
    Event,
    EventStateChangedData,
    HomeAssistant,
    callback,
)
from homeassistant.helpers.event import (
    async_call_later,
    async_track_state_change_event,
    async_track_time_change,
)
from homeassistant.util import dt as dt_util

from .const import (
    CAL_LOGIC_ONLY,
    CONF_CALENDAR_LOGIC,
    CONF_CALENDARS,
    CONF_CHECK_FEEDBACK,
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
    MONTH_KEYS,
    WEEKDAY_KEYS,
    WEEKEND_PREFIX,
    WEEKEND_TIME_KEYS,
    WINDOWS,
    MODE_AUS,
    MODE_AUTO,
    MODE_HAND,
    MODE_MANUELL,
    MODES,
    STARTUP_DELAY,
)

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


class HandAutoAusController:
    """Hält den Zustand eines Ausgangs und schaltet ihn."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        self.entry = entry
        self.mode: str = MODE_AUTO
        self.desired: bool | None = None
        self.reason: str = ""
        self.feedback_problem: bool = False
        self.last_sent: datetime | None = None
        self._listeners: list[CALLBACK_TYPE] = []
        self._unsubs: list[CALLBACK_TYPE] = []
        self._fb_task: asyncio.Task | None = None
        self._lock = asyncio.Lock()
        self._last_applied: bool | None = None
        # Eigene Schaltzeiten, Wochentage und Monate (von den Entitäten wiederhergestellt)
        self.times: dict[str, time] = {
            k: dt_util.parse_time(v) for k, v in DEFAULT_TIMES.items()
        }
        self._restored_times: set[str] = set()
        self.weekdays: dict[str, bool] = {k: True for k in WEEKDAY_KEYS}
        opt_months = [str(m) for m in (entry.options.get(CONF_MONTHS) or DEFAULTS[CONF_MONTHS])]
        self.months: dict[str, bool] = {
            k: str(i + 1) in opt_months for i, k in enumerate(MONTH_KEYS)
        }

    # ------------------------------------------------------------------ Optionen
    def opt(self, key: str) -> Any:
        return self.entry.options.get(key, DEFAULTS.get(key))

    @property
    def schedule_entity(self) -> str | None:
        return self.opt(CONF_SCHEDULE) or None

    @property
    def uses_own_times(self) -> bool:
        return self.schedule_entity is None

    @property
    def output_entities(self) -> list[str]:
        return _as_list(self.opt(CONF_OUTPUT_ENTITIES))

    @property
    def knx_addresses(self) -> list[str]:
        return parse_knx_addresses(self.opt(CONF_KNX_ADDRESS))

    @property
    def feedback_entity(self) -> str | None:
        fb = _as_list(self.opt(CONF_KNX_FEEDBACK))
        return fb[0] if fb else None

    @property
    def calendars(self) -> list[str]:
        return _as_list(self.opt(CONF_CALENDARS))

    # ---------------------------------------------------------------- Listener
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

    # ------------------------------------------------------------------- Start
    @callback
    def restore_mode(self, mode: str) -> None:
        if mode in MODES:
            self.mode = mode

    async def async_start(self) -> None:
        hass = self.hass
        watch = [e for e in [self.schedule_entity, *self.calendars] if e]
        if watch:
            self._unsubs.append(
                async_track_state_change_event(hass, watch, self._on_auto_input)
            )
        if self.feedback_entity:
            self._unsubs.append(
                async_track_state_change_event(
                    hass, [self.feedback_entity], self._on_feedback
                )
            )
        self._unsubs.append(
            async_track_time_change(hass, self._on_new_day, hour=0, minute=0, second=10)
        )
        if self.uses_own_times:
            self._unsubs.append(async_track_time_change(hass, self._on_tick, second=0))
        self._unsubs.append(
            async_track_time_change(
                hass,
                self._on_resend,
                minute=int(self.opt(CONF_RESEND_MINUTE) or 0),
                second=0,
            )
        )

        @callback
        def _start_apply(_now: Any = None) -> None:
            self.entry.async_create_task(
                self.hass, self.async_apply("start"), f"{DOMAIN}_start"
            )

        if hass.is_running:
            # Neu geladen (z. B. nach Optionsänderung): sofort Sollzustand setzen
            _start_apply()
        else:
            @callback
            def _on_started(_event: Event) -> None:
                self._unsubs.append(async_call_later(hass, STARTUP_DELAY, _start_apply))

            self._unsubs.append(
                hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, _on_started)
            )

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        if self._fb_task and not self._fb_task.done():
            self._fb_task.cancel()

    # ------------------------------------------------------------- Ereignisse
    @callback
    def _on_auto_input(self, event: Event[EventStateChangedData]) -> None:
        old, new = event.data["old_state"], event.data["new_state"]
        if old is not None and new is not None and old.state == new.state:
            return  # nur Attribute geändert
        self._compute()
        self._notify()
        if self.mode == MODE_AUTO:
            self.entry.async_create_task(
                self.hass, self.async_apply("zeitplan"), f"{DOMAIN}_auto"
            )

    @callback
    def _on_tick(self, _now: datetime) -> None:
        """Minutentakt für eigene Schaltzeiten: nur bei Änderung schalten."""
        self._settings_changed()

    @callback
    def _settings_changed(self) -> None:
        self._compute()
        self._notify()
        if self.mode == MODE_AUTO and self.desired != self._last_applied:
            self.entry.async_create_task(
                self.hass, self.async_apply("einstellung"), f"{DOMAIN}_setting"
            )

    @callback
    def set_time(self, key: str, value: time, apply: bool = True) -> None:
        self.times[key] = value
        if apply:
            self._settings_changed()
        else:
            self._restored_times.add(key)

    @callback
    def finish_restore(self) -> None:
        """Wochenendzeiten ohne gespeicherten Wert übernehmen die Werktagszeiten.

        So behält ein Ausgang aus einer älteren Version nach dem Update seine
        Schaltzeiten auch am Wochenende.
        """
        for key in WEEKEND_TIME_KEYS:
            if key not in self._restored_times:
                self.times[key] = self.times[key.removeprefix(WEEKEND_PREFIX)]
        self._compute()
        self._notify()

    @callback
    def set_weekday(self, key: str, value: bool, apply: bool = True) -> None:
        self.weekdays[key] = value
        if apply:
            self._settings_changed()

    @callback
    def set_month(self, key: str, value: bool, apply: bool = True) -> None:
        self.months[key] = value
        if apply:
            self._settings_changed()

    @callback
    def _on_feedback(self, event: Event[EventStateChangedData]) -> None:
        self._notify()

    @callback
    def _on_new_day(self, _now: datetime) -> None:
        self._compute()
        self._notify()
        if self.mode == MODE_AUTO:
            self.entry.async_create_task(
                self.hass, self.async_apply("tageswechsel"), f"{DOMAIN}_day"
            )

    @callback
    def _on_resend(self, _now: datetime) -> None:
        if not self.knx_addresses:
            return
        flags = {
            MODE_HAND: self.opt(CONF_RESEND_HAND),
            MODE_AUTO: self.opt(CONF_RESEND_AUTO),
            MODE_AUS: self.opt(CONF_RESEND_AUS),
        }
        if flags.get(self.mode):
            self.entry.async_create_task(
                self.hass, self.async_apply("wiederholung", resend=True), f"{DOMAIN}_resend"
            )

    # ------------------------------------------------------------------ Logik
    def _windows(self, weekday: int) -> list[tuple[time, time]]:
        """Zeitfenster des Tages: Mo–Fr Werktag, Sa/So Wochenende."""
        prefix = WEEKEND_PREFIX if weekday % 7 >= 5 else ""
        return [(self.times[prefix + a], self.times[prefix + b]) for a, b in WINDOWS]

    def _window_active(self, now: datetime) -> bool:
        """Liegt 'now' in einem eigenen Zeitfenster eines aktiven Wochentags?

        Ein Fenster über Mitternacht gehört zu dem Tag, an dem es beginnt.
        """
        t = now.time().replace(tzinfo=None)
        wd = now.weekday()
        day_ok = lambda d: self.weekdays[WEEKDAY_KEYS[d % 7]]  # noqa: E731
        if day_ok(wd):
            for on, off in self._windows(wd):
                if on == off:
                    continue  # Fenster deaktiviert
                if (on < off and on <= t < off) or (on > off and t >= on):
                    return True
        prev = (wd - 1) % 7
        if day_ok(prev):
            for on, off in self._windows(prev):
                if on > off and t < off:
                    return True
        return False

    def _auto_desired(self, now: datetime | None = None) -> tuple[bool, str]:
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
            return False, "außerhalb der Schaltzeit"
        if hass.states.is_state(self.schedule_entity, STATE_ON):
            return True, "Zeitplan aktiv"
        return False, "außerhalb der Schaltzeit"

    def _compute(self) -> bool | None:
        if self.mode == MODE_HAND:
            self.desired, self.reason = True, "Hand Ein"
        elif self.mode == MODE_AUS:
            self.desired, self.reason = False, "Aus"
        elif self.mode == MODE_AUTO:
            self.desired, self.reason = self._auto_desired()
        else:
            self.reason = "Manuell – HA schaltet nicht"
            return None
        return self.desired

    async def async_set_mode(self, mode: str) -> None:
        if mode not in MODES:
            raise ValueError(mode)
        self.mode = mode
        await self.async_apply("modus")

    async def async_apply(self, trigger: str, resend: bool = False) -> None:
        """Sollzustand berechnen und Ausgang schalten."""
        async with self._lock:
            desired = self._compute()
            self._notify()
            if desired is None:  # Manuell
                return
            self._last_applied = desired
            _LOGGER.debug("%s: %s -> %s (%s)", self.entry.title, trigger, desired, self.reason)

            if not resend and self.output_entities:
                service = "turn_on" if desired else "turn_off"
                try:
                    await self.hass.services.async_call(
                        "homeassistant",
                        service,
                        {"entity_id": self.output_entities},
                        blocking=True,
                    )
                except Exception:  # noqa: BLE001
                    _LOGGER.exception("%s: Schalten der Entitäten fehlgeschlagen", self.entry.title)

            addresses = self.knx_addresses
            if addresses:
                if self._fb_task and not self._fb_task.done():
                    self._fb_task.cancel()
                if await self._knx_send(addresses, desired):
                    self._fb_task = self.entry.async_create_background_task(
                        self.hass,
                        self._check_feedback(addresses, desired),
                        f"{DOMAIN}_feedback",
                    )

    async def _knx_send(self, addresses: list[str], desired: bool) -> bool:
        if not self.hass.services.has_service("knx", "send"):
            _LOGGER.warning("%s: KNX-Integration nicht verfügbar", self.entry.title)
            return False
        try:
            await self.hass.services.async_call(
                "knx",
                "send",
                {"address": addresses, "payload": 1 if desired else 0},
                blocking=True,
            )
        except Exception:  # noqa: BLE001
            _LOGGER.exception("%s: knx.send fehlgeschlagen", self.entry.title)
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

    async def _check_feedback(self, addresses: list[str], desired: bool) -> None:
        fb = self.feedback_entity
        if not fb or not self.opt(CONF_CHECK_FEEDBACK):
            return
        target = STATE_ON if desired else "off"
        wait = float(self.opt(CONF_FEEDBACK_WAIT) or 5)
        retries = int(self.opt(CONF_FEEDBACK_RETRIES) or 0)
        notification_id = f"{DOMAIN}_{self.entry.entry_id}"

        for attempt in range(retries + 1):
            if await self._wait_for_state(fb, target, wait):
                if self.feedback_problem:
                    self.feedback_problem = False
                    self._notify()
                    await self.hass.services.async_call(
                        "persistent_notification", "dismiss",
                        {"notification_id": notification_id},
                    )
                return
            if attempt < retries:
                _LOGGER.info("%s: Rückmeldung fehlt, sende erneut", self.entry.title)
                await self._knx_send(addresses, desired)

        self.feedback_problem = True
        self._notify()
        state = self.hass.states.get(fb)
        _LOGGER.warning("%s: Rückmeldung %s blieb %s", self.entry.title, fb, state and state.state)
        if self.opt(CONF_NOTIFY):
            await self.hass.services.async_call(
                "persistent_notification",
                "create",
                {
                    "title": "KNX-Rückmeldung fehlt",
                    "message": (
                        f"{self.entry.title}: Soll {'EIN' if desired else 'AUS'} an "
                        f"{', '.join(addresses)}, Rückmeldung {fb} = "
                        f"{state.state if state else 'unbekannt'}."
                    ),
                    "notification_id": notification_id,
                },
            )

    # --------------------------------------------------------------- Anzeige
    @property
    def next_change(self) -> Any:
        """Nächster Schaltwechsel im Automatikbetrieb (ohne Kalender-Prognose)."""
        if not self.uses_own_times:
            state = self.hass.states.get(self.schedule_entity)
            return state.attributes.get("next_event") if state else None
        now = dt_util.now().replace(second=0, microsecond=0)
        current, _ = self._auto_desired(now)
        candidates: set[datetime] = set()
        for day in range(9):
            date = (now + timedelta(days=day)).date()
            candidates.add(dt_util.as_local(dt_util.start_of_local_day(date)))
            for t in self.times.values():
                candidates.add(
                    dt_util.as_local(
                        datetime.combine(date, t, tzinfo=dt_util.get_default_time_zone())
                    )
                )
        for cand in sorted(c for c in candidates if c > now):
            if self._auto_desired(cand)[0] != current:
                return cand.isoformat()
        return None

    @property
    def feedback_state(self) -> str | None:
        if not self.feedback_entity:
            return None
        state = self.hass.states.get(self.feedback_entity)
        return state.state if state else None
