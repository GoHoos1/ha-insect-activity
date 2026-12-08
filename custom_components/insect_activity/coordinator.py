"""HA adapter, durable observed weather history, and opt-in light controller."""

from __future__ import annotations

import asyncio
from datetime import timedelta
import logging

from homeassistant.const import EVENT_HOMEASSISTANT_STARTED, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import CoreState, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import (
    async_track_state_change_event, async_track_time_change, async_track_time_interval,
)
from homeassistant.helpers.recorder import DATA_INSTANCE
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import DEFAULTS, DOMAIN, STORAGE_VERSION
from .backfill import async_read_history, merge_recorder_samples
from .model import TemperatureHistory, estimate, low_activity, numeric, schedule_open, temperature_c, wind_mps
from .solar import dusk_at_angle
from .targets import configured_targets, legacy_targets, own_switch_id

_LOGGER = logging.getLogger(__name__)


class InsectCoordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(hass, _LOGGER, name=DOMAIN, config_entry=entry)
        self.entry = entry
        self.settings = {**DEFAULTS, **entry.options}
        self.light_targets = configured_targets(entry)
        self.store = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self.history = TemperatureHistory()
        self.enabled = False
        self.observations = []
        self.low = False
        self.ready_at = None
        self.unsubs = []
        self.stop_unsub = None
        self.start_unsub = None
        self.preload_task = None
        self.backfill_status = "waiting"
        self.backfilled_minutes = 0
        self.lock = asyncio.Lock()
        self.closed = False
        self.control_error = None
        self.data = {}
        self.last_save = 0.0

    def _payload(self):
        return {"samples": self.history.samples, "enabled": self.enabled,
                "light_targets": list(self.light_targets),
                "observations": self.observations[-100:]}

    async def async_initialize(self):
        stored = await self.store.async_load() or {}
        self.history = TemperatureHistory(stored.get("samples"))
        # Consent is scoped to the exact set of targets. Legacy single-target
        # installations keep their previous opt-in if the target is unchanged.
        consent_targets = stored.get("light_targets", legacy_targets(self.entry))
        if not isinstance(consent_targets, (list, tuple)) or not all(
            isinstance(target, str) for target in consent_targets
        ):
            consent_targets = ()
        self.enabled = (stored.get("enabled") is True
                        and set(consent_targets) == set(self.light_targets))
        self.observations = stored.get("observations", [])[-100:]
        watched = {v for k, v in self.entry.data.items()
                   if k.endswith("_entity") and k != "light_entity" and v}
        watched.update(self.light_targets)
        watched.add("sun.sun")
        self.unsubs.append(async_track_state_change_event(self.hass, watched, self._async_changed))
        self.unsubs.append(async_track_time_interval(self.hass, self.async_tick, timedelta(minutes=1)))
        h, m, s = (int(part) for part in self.settings["off_time"].split(":"))
        self.unsubs.append(async_track_time_change(self.hass, self.async_tick, hour=h, minute=m, second=s))
        if (h, m, s) != (0, 0, 0):
            self.unsubs.append(async_track_time_change(self.hass, self.async_tick, hour=0, minute=0, second=0))
        self.stop_unsub = self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._async_stop)
        if self.hass.state is not CoreState.running:
            self.start_unsub = self.hass.bus.async_listen_once(EVENT_HOMEASSISTANT_STARTED, self._async_started)
        else:
            self._async_start_preload()
        await self.async_tick()

    @callback
    def _async_changed(self, event):
        if not self.closed:
            self.hass.async_create_task(self.async_tick())

    def _fresh(self, entity_id, now):
        state = self.hass.states.get(entity_id) if entity_id else None
        if state is None or state.state in ("unknown", "unavailable") or state.attributes.get("restored"):
            return None
        # last_changed would wrongly reject a sensor reporting an unchanged value.
        reported = getattr(state, "last_reported", state.last_updated)
        age = (now - reported).total_seconds()
        return state if 0 <= age <= self.settings["max_age_minutes"] * 60 else None

    def _weather(self, now):
        source = self._fresh(self.entry.data["temperature_entity"], now)
        weather = source is not None and source.entity_id.startswith("weather.")
        attrs = source.attributes if source else {}
        temp = temperature_c(attrs.get("temperature") if weather else source.state if source else None,
                             attrs.get("temperature_unit") if weather else attrs.get("unit_of_measurement"))
        humidity = numeric(attrs.get("humidity")) if weather else None
        wind = wind_mps(attrs.get("wind_speed"), attrs.get("wind_speed_unit")) if weather else None
        raining = (source.state in ("rainy", "pouring", "lightning-rainy") if weather else None)
        missing = []
        for kind in ("humidity", "wind", "rain"):
            entity_id = self.entry.data.get(f"{kind}_entity")
            if not entity_id:
                continue
            state = self._fresh(entity_id, now)
            value = None
            if state is not None:
                if kind == "humidity":
                    value = numeric(state.state) if state.attributes.get("unit_of_measurement") == "%" else None
                elif kind == "wind":
                    value = wind_mps(state.state, state.attributes.get("unit_of_measurement"))
                elif state.state in ("on", "off"):
                    value = state.state == "on"
            if kind == "humidity":
                humidity = value
            elif kind == "wind":
                wind = value
            else:
                raining = value
            if value is None:
                missing.append(kind)
        if humidity is not None and not 0 <= humidity <= 100:
            humidity = None
        return temp, humidity, wind, raining, missing

    async def async_tick(self, _event=None):
        async with self.lock:
            if self.closed:
                return
            now = dt_util.utcnow()
            local = dt_util.as_local(now)
            stamp = now.timestamp()
            temp, humidity, wind, raining, missing = self._weather(now)
            changed = self.history.add(stamp, temp)
            stats = self.history.stats(stamp)
            result = (estimate(local, self.hass.config.latitude, temp, stats, wind, humidity,
                               raining, self.settings["sensitivity"], self.settings["climate"])
                      if temp is not None else None)
            score = result.score if result else None
            self.low, self.ready_at = low_activity(
                score, self.low, self.settings["threshold"], self.settings["hysteresis"],
                self.ready_at, stamp, self.settings["minimum_on_minutes"] * 60)
            sun = self._fresh("sun.sun", now)
            elevation = numeric(sun.attributes.get("elevation")) if sun else None
            window = schedule_open(local, elevation, self.settings["dusk_elevation"], self.settings["off_time"])
            config = self.hass.config
            dusk_today = dusk_at_angle(
                local.date(), local.tzinfo, config.latitude, config.longitude,
                config.elevation, self.settings["dusk_elevation"],
            )
            permitted = window and self.low and temp is not None
            status = ("monitoring_only" if not self.enabled else "no_light_selected" if not self.light_targets else
                      "outside_schedule" if not window else "temperature_unavailable" if temp is None else
                      "light_allowed" if permitted else "insects_or_settling")
            errors = []
            if self.enabled and self.hass.state is CoreState.running:
                own_switch = (own_switch_id(self.hass, self.entry)
                              if any(target.startswith("switch.") for target in self.light_targets) else None)
                for target in self.light_targets:
                    if target == own_switch:
                        errors.append(f"{target}: cannot control the integration's own switch")
                        continue
                    error = await self._async_control(target, permitted)
                    if error:
                        errors.append(f"{target}: {error}")
            self.control_error = "; ".join(errors) or None
            self.async_set_updated_data({
                "index": score, "level": result.level if result else None,
                "confidence": result.confidence if result else "unavailable",
                "factors": result.factors if result else {}, "temperature_c": temp,
                "humidity": humidity, "wind_mps": wind, "raining": raining,
                "missing_optional": missing,
                "mean7": stats.mean7, "mean14": stats.mean14,
                "coverage7": round(stats.coverage7 * 100, 1),
                "coverage14": round(stats.coverage14 * 100, 1),
                "warm_hours7": round(stats.warm_hours7, 1),
                "freeze_age_days": stats.freeze_age_days,
                "low": self.low, "window": window, "permitted": permitted, "dusk_today": dusk_today,
                "control_status": status, "control_error": self.control_error,
                "backfill_status": self.backfill_status, "backfilled_minutes": self.backfilled_minutes,
                "light_targets": list(self.light_targets),
                "last_observation": self.observations[-1] if self.observations else None,
            })
            if changed and stamp - self.last_save >= 300:
                await self.store.async_save(self._payload())
                self.last_save = stamp

    async def _async_control(self, entity_id, turn_on):
        if not self.enabled or self.hass.state is not CoreState.running:
            return
        if turn_on:
            # Recheck at dispatch: storage/service work may have crossed the cutoff
            # or input events may have arrived while a previous await was pending.
            now = dt_util.utcnow()
            sun = self._fresh("sun.sun", now)
            elevation = numeric(sun.attributes.get("elevation")) if sun else None
            temp, humidity, wind, raining, _ = self._weather(now)
            fresh_score = (estimate(dt_util.as_local(now), self.hass.config.latitude, temp,
                                   self.history.stats(now.timestamp()), wind, humidity, raining,
                                   self.settings["sensitivity"], self.settings["climate"]).score
                           if temp is not None else None)
            turn_on = (self.low and fresh_score is not None and
                       fresh_score < self.settings["threshold"] + self.settings["hysteresis"] and schedule_open(
                dt_util.as_local(now), elevation, self.settings["dusk_elevation"], self.settings["off_time"])
                       )
        state = self.hass.states.get(entity_id)
        if state is None or state.state not in ("on", "off"):
            return "Selected target is unavailable"
        desired = "on" if turn_on else "off"
        if state.state == desired:
            return
        try:
            await self.hass.services.async_call(entity_id.split(".")[0], f"turn_{desired}",
                                                {"entity_id": entity_id}, blocking=True)
        except (HomeAssistantError, TimeoutError) as err:
            _LOGGER.warning("Cannot control insect activity target %s: %s", entity_id, err)
            return str(err) or type(err).__name__

    async def async_set_enabled(self, enabled):
        async with self.lock:
            self.enabled = enabled
            # Disabling releases control; it intentionally does not change the physical light.
            await self.store.async_save(self._payload())
        await self.async_tick()

    async def async_observe(self, bugs):
        self.observations.append({"timestamp": dt_util.utcnow().isoformat(), "bugs": bugs,
                                  "index": self.data.get("index"),
                                  "temperature_c": self.data.get("temperature_c"),
                                  "coverage14": self.data.get("coverage14"),
                                  "factors": self.data.get("factors"),
                                  "humidity": self.data.get("humidity"),
                                  "wind_mps": self.data.get("wind_mps"),
                                  "raining": self.data.get("raining")})
        self.observations = self.observations[-100:]
        await self.store.async_save(self._payload())
        await self.async_tick()

    async def _async_stop(self, _event):
        self.stop_unsub = None
        await self.async_shutdown()

    async def _async_started(self, _event):
        self.start_unsub = None
        self._async_start_preload()
        await self.async_tick()

    @callback
    def _async_start_preload(self):
        if self.closed or self.preload_task is not None:
            return
        if DATA_INSTANCE not in self.hass.data:
            self.backfill_status = "recorder_unavailable"
            return
        now = dt_util.utcnow()
        start = now - timedelta(days=14)
        stats = self.history.stats(now.timestamp())
        if stats.coverage7 >= .70 and stats.coverage14 >= .70:
            self.backfill_status = "already_established"
            return
        self.backfill_status = "reading"
        self.preload_task = self.hass.async_create_background_task(
            self._async_preload_history(start, now), "Insect Activity Recorder backfill",
        )

    async def _async_preload_history(self, start, end):
        try:
            result = await async_read_history(
                self.hass, self.entry.data["temperature_entity"], start, end,
                self.settings["max_age_minutes"],
            )
            async with self.lock:
                if self.closed:
                    return
                if result is None:
                    self.backfill_status = "recorder_unavailable"
                else:
                    await self._async_merge_backfill(result, end)
        except Exception:
            _LOGGER.warning("Insect Activity Recorder backfill did not finish", exc_info=True)
            self.backfill_status = "failed"
        if self.closed:
            return
        await self.async_tick()

    async def _async_merge_backfill(self, result, end):
        samples, failed_chunks = result
        now = dt_util.utcnow()
        cutoff = (now - timedelta(days=14)).timestamp()
        existing = [sample for sample in self.history.samples if cutoff <= sample[0] <= now.timestamp()]
        samples = [sample for sample in samples if cutoff <= sample[0] < end.timestamp()]
        merged, imported = merge_recorder_samples(existing, samples)
        if imported:
            self.history.samples = merged
            await self.store.async_save(self._payload())
        self.backfilled_minutes = imported
        if failed_chunks:
            self.backfill_status = "partial" if imported else "failed"
        else:
            self.backfill_status = "imported" if imported else "no_additional_history"

    async def async_shutdown(self):
        async with self.lock:
            if self.closed:
                return
            self.closed = True
            if self.preload_task and not self.preload_task.done():
                self.preload_task.cancel()
            for unsub in self.unsubs:
                unsub()
            self.unsubs.clear()
            if self.stop_unsub:
                self.stop_unsub()
                self.stop_unsub = None
            if self.start_unsub:
                self.start_unsub()
                self.start_unsub = None
            await self.store.async_save(self._payload())
        await super().async_shutdown()

