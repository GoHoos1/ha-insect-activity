"""Real HA config flow, entity platforms, Store persistence and service routing."""

from datetime import datetime, timedelta, timezone
from types import MappingProxyType
from unittest.mock import AsyncMock

import pytest
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import CoreState
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry

from custom_components.insect_activity.config_flow import (
    InsectConfigFlow, InsectOptionsFlow, source_schema, tuning_schema, validate_sources, validate_tuning,
)
from custom_components.insect_activity.const import DEFAULTS, DOMAIN
from custom_components.insect_activity.coordinator import InsectCoordinator
from custom_components.insect_activity.model import DAY, TemperatureHistory


def make_entry(data=None, options=None, entry_id=None):
    return ConfigEntry(
        domain=DOMAIN, title="Insect Activity", version=1, minor_version=1,
        source="user", unique_id=DOMAIN, entry_id=entry_id,
        data=data or {"temperature_entity": "sensor.outdoor", "light_entity": "light.test_porch"},
        options={**DEFAULTS, "minimum_on_minutes": 0, **(options or {})},
        discovery_keys=MappingProxyType({}), subentries_data=[],
    )


def inputs(env, temperature="40", elevation=-12, light_state="off", unit="°F"):
    env.report("sensor.outdoor", temperature, {"unit_of_measurement": unit})
    env.report("sun.sun", "below_horizon", {"elevation": elevation})
    env.report("light.test_porch", light_state)


async def coordinator(env, **kwargs):
    inputs(env)
    result = InsectCoordinator(env.hass, make_entry(**kwargs))
    await result.async_initialize()
    # The test owns lifecycle when bypassing ConfigEntries for focused adapter tests.
    return result


async def test_real_setup_flow_platforms_and_initial_monitoring(env):
    inputs(env)
    flow = InsectConfigFlow()
    flow.hass = env.hass
    flow.context = {"source": "user"}
    form = await flow.async_step_user()
    assert form["type"] == "form" and form["step_id"] == "user"
    data = {"temperature_entity": "sensor.outdoor", "light_entity": "light.test_porch"}
    created = await flow.async_step_user(data)
    assert created["type"] == "create_entry"
    entry = make_entry(data)
    await env.hass.config_entries.async_add(entry)
    await env.hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    registry = entity_registry.async_get(env.hass)
    entities = [v for v in registry.entities.values() if v.config_entry_id == entry.entry_id]
    assert len(entities) == 16  # 10 sensors, 3 binary sensors, 1 switch, 2 buttons
    dusk = env.hass.states.get("sensor.insect_activity_dusk_today")
    assert dusk.attributes["device_class"] == "timestamp"
    assert datetime.fromisoformat(dusk.state) == entry.runtime_data.data["dusk_today"]
    assert dusk.attributes["dusk_elevation_degrees"] == -6.0
    assert not entry.runtime_data.enabled
    assert env.calls == []
    assert any(env.hass.states.get(v.entity_id) for v in entities)


async def test_setup_with_representative_weather_entity(env):
    env.report("weather.garden", "rainy", {"temperature": 10, "temperature_unit": "°C",
               "wind_speed": 3.6, "wind_speed_unit": "km/h", "humidity": 80})
    assert validate_sources(env.hass, {"temperature_entity": "weather.garden"}) == {}
    c = InsectCoordinator(env.hass, make_entry({"temperature_entity": "weather.garden"}))
    await c.async_initialize()
    assert c.data["temperature_c"] == 10
    assert c.data["wind_mps"] == pytest.approx(1)
    assert c.data["humidity"] == 80 and c.data["raining"] is True
    assert c.data["confidence"] == "warming_up"
    await c.async_shutdown()


async def test_setup_rejects_wrong_entities_units_and_accepts_unavailable(env):
    inputs(env, unit="unknown")
    assert validate_sources(env.hass, {"temperature_entity": "sensor.outdoor"}) == {
        "temperature_entity": "invalid_temperature"}
    assert validate_sources(env.hass, {"temperature_entity": "sensor.missing"})
    env.report("sensor.outdoor", "unavailable")
    assert validate_sources(env.hass, {"temperature_entity": "sensor.outdoor"}) == {}
    env.report("sensor.humidity", "80", {"unit_of_measurement": "ppm"})
    env.report("sensor.wind", "10", {"unit_of_measurement": "bananas"})
    errors = validate_sources(env.hass, {"temperature_entity": "sensor.outdoor",
              "humidity_entity": "sensor.humidity", "wind_entity": "sensor.wind"})
    assert set(errors) == {"humidity_entity", "wind_entity"}


@pytest.mark.parametrize("change,error", [
    ({"off_time": "23:00:00+01:00"}, "off_time"), ({"off_time": "25:00:00"}, "base"),
    ({"off_time": "oops"}, "base"), ({"threshold": 90, "hysteresis": 20}, "hysteresis"),
    ({"sensitivity": float("nan")}, "sensitivity"), ({"climate": "wrong"}, "climate"),
])
def test_bad_options_rejected(change, error):
    assert error in validate_tuning({**DEFAULTS, **change})


def test_schema_validation_and_valid_options():
    assert source_schema()({"temperature_entity": "sensor.outdoor"})["temperature_entity"] == "sensor.outdoor"
    assert tuning_schema()(DEFAULTS)["off_time"] == "23:00:00"
    assert validate_tuning(DEFAULTS) == {}
    for cutoff in ("22:00:00", "23:59:00", "00:00:00", "05:00:00", "12:00:00"):
        assert validate_tuning({**DEFAULTS, "off_time": cutoff}) == {}


@pytest.mark.parametrize(("value", "normalized"), [("22:30", "22:30:00"), ("01:30", "01:30:00"), ("00:00", "00:00:00")])
async def test_options_flow_normalizes_time(env, value, normalized):
    flow = InsectOptionsFlow()
    flow.hass = env.hass
    # HA binds the config entry to options flows; the form needs only its options.
    entry = make_entry()
    env.hass.config_entries._entries[entry.entry_id] = entry
    flow.handler = entry.entry_id
    form = await flow.async_step_init()
    assert form["type"] == "form"
    result = await flow.async_step_init({**DEFAULTS, "off_time": value})
    assert result["data"]["off_time"] == normalized


@pytest.mark.parametrize("bad", ["unavailable", "unknown", "nan", "inf", "oops", "200"])
async def test_missing_and_invalid_temperature_turns_off(env, bad):
    c = await coordinator(env)
    await c.async_set_enabled(True)
    await env.hass.async_block_till_done()
    assert env.hass.states.get("light.test_porch").state == "on"
    env.report("sensor.outdoor", bad, {"unit_of_measurement": "°C"})
    await c.async_tick()
    assert c.data["index"] is None and not c.data["permitted"]
    assert env.hass.states.get("light.test_porch").state == "off"
    await c.async_shutdown()


async def test_removed_temperature_and_sun_fail_closed(env):
    c = await coordinator(env)
    await c.async_set_enabled(True)
    env.hass.states.async_remove("sensor.outdoor")
    await c.async_tick()
    assert not c.data["low"] and env.hass.states.get("light.test_porch").state == "off"
    env.report("sensor.outdoor", "40", {"unit_of_measurement": "°F"})
    env.hass.states.async_remove("sun.sun")
    await c.async_tick()
    assert not c.data["window"] and not c.data["permitted"]
    await c.async_shutdown()


async def test_stale_required_and_unchanged_reporting(env):
    env.clock.now = datetime(2026, 12, 5, 23, 0, tzinfo=timezone.utc)  # 18:00 EST
    c = await coordinator(env)
    await c.async_set_enabled(True)
    env.clock.now += timedelta(minutes=181)
    env.report("sun.sun", "below_horizon", {"elevation": -12})
    await c.async_tick()
    assert c.data["index"] is None
    # Same value still fresh after a new report, despite an old last_changed.
    state = env.report("sensor.outdoor", "40", {"unit_of_measurement": "°F"})
    state.last_changed = env.clock.now - timedelta(days=3)
    await c.async_tick()
    assert c.data["index"] == 0
    assert c.data["permitted"]
    await c.async_shutdown()


async def test_restored_and_stale_sun_close_schedule(env):
    c = await coordinator(env)
    await c.async_set_enabled(True)
    env.report("sensor.outdoor", "40", {"unit_of_measurement": "°F", "restored": True})
    await c.async_tick()
    assert c.data["index"] is None
    inputs(env)
    env.hass.states.get("sun.sun").last_reported -= timedelta(hours=4)
    await c.async_tick()
    assert not c.data["window"]
    await c.async_shutdown()


async def test_optional_missing_stale_and_invalid_have_no_suppressing_discount(env):
    inputs(env, "75")
    data = {"temperature_entity": "sensor.outdoor", "wind_entity": "sensor.wind",
            "humidity_entity": "sensor.humidity", "rain_entity": "binary_sensor.rain"}
    env.report("sensor.wind", "99", {"unit_of_measurement": "mph"})
    env.hass.states.get("sensor.wind").last_reported -= timedelta(hours=4)
    env.report("sensor.humidity", "nan", {"unit_of_measurement": "%"})
    c = InsectCoordinator(env.hass, make_entry(data))
    await c.async_initialize()
    assert c.data["wind_mps"] is None and c.data["humidity"] is None and c.data["raining"] is None
    assert c.data["factors"]["wind"] == c.data["factors"]["humidity"] == c.data["factors"]["rain"] == 1
    assert set(c.data["missing_optional"]) == {"wind", "humidity", "rain"}
    assert c.data["index"] > 35
    await c.async_shutdown()


@pytest.mark.parametrize("hour,elevation", [(0, -30), (5, -20), (12, 5), (17, -5.9), (23, -20)])
async def test_dispatch_cannot_turn_on_outside_window(env, hour, elevation):
    c = await coordinator(env)
    c.enabled = True
    c.low = True  # Even a stale permissive decision must be guarded at dispatch.
    env.clock.now = datetime(2026, 12, 5, hour, tzinfo=timezone(timedelta(hours=-5))).astimezone(timezone.utc)
    inputs(env, elevation=elevation)
    await c._async_control("light.test_porch", True)
    assert not any(service == "turn_on" for _, service, _, _ in env.calls)
    await c.async_shutdown()


async def test_dispatch_rereads_input_changes_and_cutoff(env):
    c = await coordinator(env)
    await env.hass.async_block_till_done()
    # Test dispatch-time guards, not unrelated scheduled evaluation.
    for unsub in c.unsubs:
        unsub()
    c.unsubs.clear()
    c.enabled = c.low = True
    env.report("sensor.outdoor", "90", {"unit_of_measurement": "°F"})
    await c._async_control("light.test_porch", True)
    assert env.calls == []
    inputs(env, "40")
    env.clock.now = datetime(2026, 12, 6, 4, 0, tzinfo=timezone.utc)  # 23:00 local
    inputs(env)
    await c._async_control("light.test_porch", True)
    assert env.calls == []
    await c.async_shutdown()


async def test_evening_on_exact_cutoff_off_and_no_reon(env):
    c = await coordinator(env)
    await c.async_set_enabled(True)
    await env.hass.async_block_till_done()
    assert [call[1] for call in env.calls] == ["turn_on"]
    env.clock.now = datetime(2026, 12, 6, 4, 0, tzinfo=timezone.utc)
    inputs(env, light_state="on")
    await c.async_tick()
    await env.hass.async_block_till_done()
    assert [call[1] for call in env.calls] == ["turn_on", "turn_off"]
    env.report("sensor.outdoor", "30", {"unit_of_measurement": "°F"})
    await c.async_tick()
    assert [call[1] for call in env.calls].count("turn_on") == 1
    await c.async_shutdown()


async def test_real_store_reload_observations_and_no_restored_permission(env):
    c = await coordinator(env, options={"minimum_on_minutes": 10})
    c.history = TemperatureHistory([[env.clock.now.timestamp() - 60, 4]])
    await c.async_set_enabled(True)
    await c.async_observe(True)
    await c.async_observe(False)
    entry = c.entry
    await c.async_shutdown()
    replacement = InsectCoordinator(env.hass, entry)
    await replacement.async_initialize()
    assert replacement.enabled
    assert len(replacement.observations) == 2
    assert replacement.observations[0]["bugs"] is True
    assert replacement.observations[1]["bugs"] is False
    assert len(replacement.history.samples) >= 1
    assert not replacement.low and not replacement.data["permitted"]
    assert not any(call[1] == "turn_on" for call in env.calls)
    await replacement.async_shutdown()


async def test_cold_restart_reads_disk_in_separate_ha_instance(env):
    from homeassistant import loader
    from homeassistant.config_entries import ConfigEntries
    from homeassistant.core import HomeAssistant, callback
    from homeassistant.helpers import frame
    c = await coordinator(env, options={"minimum_on_minutes": 10})
    await c.async_set_enabled(True)
    await c.async_observe(True)
    entry_id = c.entry.entry_id
    await c.async_shutdown()
    env.clock.now = datetime(2026, 12, 6, 4, tzinfo=timezone.utc)  # 23:00 EST
    # Independent object and storage manager, sharing only the serialized config directory.
    other = HomeAssistant(env.hass.config.config_dir)
    loader.async_setup(other)
    frame.async_setup(other)
    other.config_entries = ConfigEntries(other, {})
    await other.config_entries.async_initialize()
    await other.config.async_set_time_zone("America/New_York")
    other.config.latitude = 37.5
    other.set_state(CoreState.running)
    for entity_id, state, attributes in (
        ("sensor.outdoor", "40", {"unit_of_measurement": "°F"}),
        ("sun.sun", "below_horizon", {"elevation": -20}),
        ("light.test_porch", "on", {}),
    ):
        other.states.async_set(entity_id, state, attributes)
        other.states.get(entity_id).last_reported = env.clock.now
    calls = []
    @callback
    def capture(call):
        calls.append(call.service)
    other.services.async_register("light", "turn_on", capture)
    other.services.async_register("light", "turn_off", capture)
    restored = InsectCoordinator(other, make_entry(entry_id=entry_id,
                                                  options={"minimum_on_minutes": 10}))
    try:
        await restored.async_initialize()
        assert restored.enabled and len(restored.observations) == 1
        assert len(restored.history.samples) >= 2
        assert not restored.low and not restored.data["permitted"]
        assert calls == ["turn_off"]
    finally:
        await restored.async_shutdown()
        await other.async_stop(force=True)


@pytest.mark.parametrize("local_hour", [0, 5, 23])
async def test_restart_enabled_outside_schedule_only_turns_off(env, local_hour):
    c = await coordinator(env)
    c.enabled = True
    await c.store.async_save(c._payload())
    await c.async_shutdown()
    env.clock.now = datetime(2026, 12, 5, local_hour,
                             tzinfo=timezone(timedelta(hours=-5))).astimezone(timezone.utc)
    inputs(env, light_state="on")
    replacement = InsectCoordinator(env.hass, c.entry)
    await replacement.async_initialize()
    assert env.hass.states.get("light.test_porch").state == "off"
    assert all(call[1] != "turn_on" for call in env.calls)
    await replacement.async_shutdown()


async def test_observation_buttons_real_entity_services(env):
    inputs(env)
    entry = make_entry()
    await env.hass.config_entries.async_add(entry)
    await env.hass.async_block_till_done()
    registry = entity_registry.async_get(env.hass)
    buttons = [v.entity_id for v in registry.entities.values()
               if v.config_entry_id == entry.entry_id and v.domain == "button"]
    assert len(buttons) == 2
    for entity_id in sorted(buttons):
        await env.hass.services.async_call("button", "press", {"entity_id": entity_id}, blocking=True)
    await env.hass.async_block_till_done()
    assert {item["bugs"] for item in entry.runtime_data.observations} == {True, False}
    assert all("timestamp" in item and "factors" in item for item in entry.runtime_data.observations)
    assert env.calls == []  # Observations do not enable control.


async def test_weather_reconfigure_resets_history_without_changing_old_light(env):
    inputs(env)
    entry = make_entry()
    await env.hass.config_entries.async_add(entry)
    await env.hass.async_block_till_done()
    c = entry.runtime_data
    c.history = TemperatureHistory([[env.clock.now.timestamp() - 60, 4]])
    await c.async_observe(True)
    await c.async_set_enabled(True)
    await env.hass.async_block_till_done()
    env.calls.clear()
    env.report("sensor.other_temperature", "10", {"unit_of_measurement": "°C"})
    env.report("switch.test_other", "off")
    flow = InsectConfigFlow()
    flow.hass = env.hass
    flow.context = {"entry_id": entry.entry_id, "source": "reconfigure"}
    result = await flow.async_step_reconfigure({"temperature_entity": "sensor.other_temperature"})
    await env.hass.async_block_till_done()
    assert result["type"] == "abort" and result["reason"] == "reconfigure_successful"
    assert not entry.runtime_data.enabled and entry.runtime_data.observations == []
    assert len(entry.runtime_data.history.samples) <= 1
    assert entry.runtime_data.light_targets == ("light.test_porch",)
    assert env.calls == []


async def test_service_error_and_unavailable_target_reported(env, monkeypatch):
    c = await coordinator(env)
    c.enabled = c.low = True
    async def fail(call):
        raise HomeAssistantError("test service failure")
    env.hass.services.async_register("light", "turn_on", fail)
    await c.async_tick()
    assert "test service failure" in c.data["control_error"]
    env.report("light.test_porch", "unavailable")
    await c.async_tick()
    assert "unavailable" in c.data["control_error"]
    await c.async_shutdown()


async def test_switch_target_routes_to_switch_service(env):
    inputs(env)
    env.report("switch.test_porch", "off")
    c = InsectCoordinator(env.hass, make_entry({"temperature_entity": "sensor.outdoor",
                                               "light_entity": "switch.test_porch"}))
    await c.async_initialize()
    await c.async_set_enabled(True)
    assert env.calls[-1][:3] == ("switch", "turn_on", "switch.test_porch")
    await c.async_shutdown()


async def test_startup_waits_for_running_state_and_rechecks_cutoff(env):
    from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
    env.hass.set_state(CoreState.starting)
    c = await coordinator(env)
    await c.async_set_enabled(True)
    assert env.calls == []
    env.clock.now = datetime(2026, 12, 6, 4, tzinfo=timezone.utc)
    inputs(env, light_state="on")
    env.hass.set_state(CoreState.running)
    env.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await env.hass.async_block_till_done()
    assert all(call[1] == "turn_off" for call in env.calls)
    assert env.hass.states.get("light.test_porch").state == "off"
    await c.async_shutdown()


async def test_observations_are_bounded_and_written_to_disk(env):
    import json
    from pathlib import Path
    c = await coordinator(env)
    for i in range(103):
        await c.async_observe(bool(i % 2))
    stored = json.loads(Path(c.store.path).read_text(encoding="utf-8"))["data"]
    assert len(stored["observations"]) == 100
    assert stored["observations"][-1]["bugs"] is False
    assert stored["samples"] and stored["enabled"] is False
    await c.async_shutdown()


@pytest.mark.parametrize("utc_hour,local_hour", [(2, 22), (3, 23), (4, 0), (5, 1), (6, 1)])
async def test_dst_fall_back_cannot_reopen_schedule(env, utc_hour, local_hour):
    # New York returns to standard time on November 1, 2026.
    from homeassistant.util import dt as dt_util
    env.clock.now = datetime(2026, 11, 1, utc_hour, tzinfo=timezone.utc)
    assert dt_util.as_local(env.clock.now).hour == local_hour
    c = await coordinator(env)
    await c.async_set_enabled(True)
    assert bool([call for call in env.calls if call[1] == "turn_on"]) is (local_hour == 22)
    await c.async_shutdown()


async def test_monitoring_and_disabled_control_never_operate_light(env):
    c = await coordinator(env)
    await c.async_tick()
    assert env.calls == []
    await c.async_set_enabled(True)
    await env.hass.async_block_till_done()
    assert env.calls[-1][1] == "turn_on"
    await c.async_set_enabled(False)
    env.calls.clear()
    env.clock.now += timedelta(hours=5)
    inputs(env, light_state="on")
    await c.async_tick()
    assert env.calls == [] and env.hass.states.get("light.test_porch").state == "on"
    await c.async_shutdown()



async def test_overnight_keeps_light_until_exact_custom_cutoff(env):
    c = await coordinator(env, options={"off_time": "01:30:00"})
    await c.async_set_enabled(True)
    assert [call[1] for call in env.calls] == ["turn_on"]
    for hour, minute, window in ((4, 59, True), (5, 0, True), (6, 29, True), (6, 30, False)):
        env.clock.now = datetime(2026, 12, 6, hour, minute, tzinfo=timezone.utc)
        inputs(env, light_state="on")
        await c.async_tick()
        assert c.data["window"] is window
    assert [call[1] for call in env.calls] == ["turn_on", "turn_off"]
    await c.async_shutdown()


async def test_dusk_today_rolls_at_local_midnight_not_utc_midnight(env):
    env.clock.now = datetime(2026, 12, 5, 23, 59, tzinfo=timezone.utc)
    c = await coordinator(env, options={"dusk_elevation": -9.5})
    first = c.data["dusk_today"]
    assert first.date().isoformat() == "2026-12-05"
    for hour, minute, day in ((0, 0, "2026-12-05"), (4, 59, "2026-12-05"), (5, 0, "2026-12-06")):
        env.clock.now = datetime(2026, 12, 6, hour, minute, tzinfo=timezone.utc)
        await c.async_tick()
        assert c.data["dusk_today"].date().isoformat() == day
        if day == "2026-12-05":
            assert c.data["dusk_today"] == first
    assert not c.enabled
    assert env.calls == []
    await c.async_shutdown()


def test_solar_forecast_matches_setting_not_rising_and_uses_configured_angle():
    from astral import Observer
    from astral.sun import elevation
    from zoneinfo import ZoneInfo
    from custom_components.insect_activity.solar import dusk_at_angle

    zone = ZoneInfo("America/New_York")
    day = datetime(2026, 12, 5).date()
    a = dusk_at_angle(day, zone, 37.5, -78.5, 0, -6)
    b = dusk_at_angle(day, zone, 37.5, -78.5, 0, -10)
    assert a.date() == b.date() == day
    assert a.utcoffset() == timedelta(hours=-5)
    assert 16 <= a.hour <= 18
    assert b > a
    observer = Observer(37.5, -78.5, 0)
    assert elevation(observer, a) == pytest.approx(-6, abs=0.12)
    assert elevation(observer, b + timedelta(minutes=3)) < -10
    assert elevation(observer, b - timedelta(minutes=3)) > -10
    assert dusk_at_angle(datetime(2026, 6, 21).date(), ZoneInfo("Europe/Oslo"),
                         78.2, 15.6, 0, -6) is None


async def test_real_options_flow_changes_targets_without_reset_or_implicit_takeover(env):
    from homeassistant.core import callback

    inputs(env)
    env.report("switch.path_lights", "off")
    env.report("light.deck", "off")
    entry = make_entry()
    await env.hass.config_entries.async_add(entry)
    await env.hass.async_block_till_done()
    @callback
    def capture_switch(call):
        target = call.data["entity_id"]
        env.calls.append((call.domain, call.service, target, env.clock.now))
        env.report(target, "on" if call.service == "turn_on" else "off")

    # Loading HA's switch platform installs its real services over the fixture's
    # early mocks. Capture this test's synthetic target after platform setup.
    for action in ("turn_on", "turn_off"):
        env.hass.services.async_register("switch", action, capture_switch)
    original = entry.runtime_data
    anchor = [env.clock.now.timestamp() - 3600, 4]
    original.history = TemperatureHistory([anchor])
    await original.async_observe(True)
    await original.async_set_enabled(True)
    await env.hass.async_block_till_done()
    assert env.hass.states.get("light.test_porch").state == "on"
    env.calls.clear()

    manager = env.hass.config_entries.options
    opened = await manager.async_init(entry.entry_id)
    assert opened["type"] == "form"
    suggested = opened["data_schema"]({})
    assert suggested["light_targets"] == ["light.test_porch"]
    saved = await manager.async_configure(opened["flow_id"], {
        **entry.options, "light_targets": ["switch.path_lights", "light.deck", "light.deck"],
    })
    assert saved["type"] == "create_entry"
    await env.hass.async_block_till_done()
    c = entry.runtime_data
    assert c is not original and c.light_targets == ("switch.path_lights", "light.deck")
    assert anchor in c.history.samples and len(c.observations) == 1
    assert not c.enabled and env.calls == []
    assert env.hass.states.get("light.test_porch").state == "on"
    assert env.hass.states.get("binary_sensor.insect_activity_lighting_permitted").state == "on"

    await c.async_set_enabled(True)
    await env.hass.async_block_till_done()
    assert {call[:3] for call in env.calls} == {
        ("switch", "turn_on", "switch.path_lights"), ("light", "turn_on", "light.deck"),
    }
    env.calls.clear()
    env.clock.now = datetime(2026, 12, 6, 4, 0, tzinfo=timezone.utc)
    inputs(env, light_state="on")
    await c.async_tick()
    assert {call[:3] for call in env.calls} == {
        ("switch", "turn_off", "switch.path_lights"), ("light", "turn_off", "light.deck"),
    }
    assert env.hass.states.get("binary_sensor.insect_activity_lighting_permitted").state == "off"
    env.calls.clear()
    opened = await manager.async_init(entry.entry_id)
    await manager.async_configure(opened["flow_id"], {**entry.options, "light_targets": []})
    await env.hass.async_block_till_done()
    assert entry.runtime_data.light_targets == ()
    assert anchor in entry.runtime_data.history.samples
    assert not entry.runtime_data.enabled and env.calls == []


async def test_target_unavailable_does_not_block_other_targets(env):
    inputs(env, light_state="unavailable")
    env.report("switch.path_lights", "off")
    c = InsectCoordinator(env.hass, make_entry(options={
        "light_targets": ["light.test_porch", "switch.path_lights"],
    }))
    await c.async_initialize()
    await c.async_set_enabled(True)
    await env.hass.async_block_till_done()
    assert env.calls[-1][:3] == ("switch", "turn_on", "switch.path_lights")
    assert "light.test_porch:" in c.data["control_error"]
    assert c.data["permitted"]
    await c.async_shutdown()


async def test_options_reject_nonlights_and_own_control_switch(env):
    inputs(env)
    entry = make_entry()
    await env.hass.config_entries.async_add(entry)
    await env.hass.async_block_till_done()
    manager = env.hass.config_entries.options
    opened = await manager.async_init(entry.entry_id)
    own = next(e.entity_id for e in entity_registry.async_get(env.hass).entities.values()
               if e.unique_id == f"{entry.entry_id}_automatic_lighting")
    errors = await manager.async_configure(opened["flow_id"],
                                           {**entry.options, "light_targets": [own]})
    assert errors["errors"] == {"light_targets": "invalid_lighting_target"}
    assert not entry.runtime_data.enabled and env.calls == []


async def test_legacy_target_consent_survives_upgrade(env):
    from homeassistant.helpers.storage import Store
    from custom_components.insect_activity.const import STORAGE_VERSION
    inputs(env)
    entry = make_entry()
    anchor = [env.clock.now.timestamp() - 3600, 4]
    await Store(env.hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_save({
        "enabled": True, "samples": [anchor], "observations": [{"bugs": True}],
    })
    c = InsectCoordinator(env.hass, entry)
    await c.async_initialize()
    assert c.enabled and c.light_targets == ("light.test_porch",)
    assert anchor in c.history.samples and len(c.observations) == 1
    assert env.calls[-1][:3] == ("light", "turn_on", "light.test_porch")
    await c.async_shutdown()
