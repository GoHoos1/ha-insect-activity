"""Recorder backfill, storage and frontend registration in an isolated HA instance."""

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.components import frontend
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, State
from homeassistant.helpers.recorder import DATA_INSTANCE

from custom_components.insect_activity import CARD_PATH, async_register_card
from custom_components.insect_activity.backfill import async_read_history, merge_recorder_samples, recorder_samples
from custom_components.insect_activity.const import VERSION
from custom_components.insect_activity.model import DAY
from test_integration import coordinator, make_entry


def row(stamp, value, unit="°F", **attrs):
    return State("sensor.outdoor", str(value), {"unit_of_measurement": unit, **attrs},
                 last_updated=datetime.fromtimestamp(stamp, timezone.utc))


def test_preload_keeps_gaps_and_end_boundary():
    rows = [row(0, 32), row(180, "unavailable"), row(600, 50), row(720, 50, restored=True),
            row(900, 10, "°C"), row(3600, 50), row(3720, 50)]
    assert recorder_samples(rows, 0, 3800, 900) == [
        [0, 0.0], [60, 0.0], [120, 0.0], [180, None], [600, 10.0], [660, 10.0],
        [720, None], [3600, 10.0], [3660, 10.0], [3720, None],
    ]


def test_weather_attributes_recorded_even_with_same_condition():
    def weather(stamp, temp):
        return State("weather.garden", "cloudy", {"temperature": temp, "temperature_unit": "°C"},
                     last_updated=datetime.fromtimestamp(stamp, timezone.utc))
    assert recorder_samples([weather(0, 8), weather(120, 9), weather(240, 10)], 0, 300, 900) == [
        [0, 8.0], [60, 8.0], [120, 9.0], [180, 9.0], [240, None],
    ]


def test_off_minute_reports_count_when_adjacent_spans_cover_full_minutes():
    rows = [row(40, 32), row(100, 50), row(160, 68), row(220, "unavailable"), row(280, 50)]
    assert recorder_samples(rows, 0, 300, 900) == [
        [60, pytest.approx(10 / 3)], [120, pytest.approx(40 / 3)], [180, None],
    ]


def test_merge_fills_old_import_holes_without_overwriting_live_temperatures():
    existing = [[120, 15], [180, None], [300, 16]]
    rows = [[60, 4], [120, 5], [180, 6], [240, 7], [300, 8], [360, None]]
    assert merge_recorder_samples(existing, rows) == (
        [[60, 4], [120, 15], [180, 6], [240, 7], [300, 16]], 3,
    )


def install_recorder(env, monkeypatch, callback):
    future = env.hass.loop.create_future()
    future.set_result(True)
    executor = AsyncMock(side_effect=lambda job, *args: job(*args))
    env.hass.data[DATA_INSTANCE] = SimpleNamespace(async_db_ready=future, async_add_executor_job=executor)
    monkeypatch.setattr("homeassistant.components.recorder.history.get_significant_states", callback)
    return executor


async def test_preload_establishes_history_and_persists_without_actuating(env, monkeypatch):
    end = int(env.clock.now.timestamp())
    rows = [row(stamp, 35) for stamp in range(end - 10 * DAY, end, 300)]

    def fetch(hass, start, until, entities, **kwargs):
        assert entities == ["sensor.outdoor"] and until - start <= timedelta(days=1, microseconds=1)
        assert kwargs == {"include_start_time_state": False, "significant_changes_only": False}
        return {"sensor.outdoor": [state for state in rows if start < state.last_updated < until]}

    executor = install_recorder(env, monkeypatch, fetch)
    c = await coordinator(env)
    await c.preload_task
    assert c.data["confidence"] == "established"
    assert c.data["backfill_status"] == "imported" and c.data["backfilled_minutes"] > 0
    assert c.data["coverage14"] > 70
    assert (await c.store.async_load())["samples"][0] == [rows[0].last_updated.timestamp(), pytest.approx(5 / 3)]
    assert env.calls == []
    assert executor.await_count == 14
    await c.async_shutdown()


@pytest.mark.parametrize("failure", [False, True])
async def test_empty_or_failed_recorder_preserves_existing_samples(env, monkeypatch, failure):
    now = env.clock.now
    calls = 0

    def fetch(*args, **kwargs):
        nonlocal calls
        calls += 1
        if failure:
            raise RuntimeError("Recorder unavailable")
        return {}

    install_recorder(env, monkeypatch, fetch)
    monkeypatch.setattr("custom_components.insect_activity.backfill.RETRY_DELAY", 0)
    assert await async_read_history(env.hass, "sensor.outdoor", now - timedelta(hours=1), now, 180) == (
        [], int(failure),
    )
    assert calls == (2 if failure else 1)


async def test_recorder_can_appear_during_ha_startup(env, monkeypatch):
    env.hass.set_state(CoreState.starting)
    c = await coordinator(env)
    assert c.data["coverage14"] == 0

    end = int(env.clock.now.timestamp())
    rows = [row(stamp, 35) for stamp in range(end - 10 * DAY, end, 300)]
    executor = install_recorder(env, monkeypatch, lambda *args, **kwargs: {"sensor.outdoor": rows})
    env.hass.set_state(CoreState.running)
    env.hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
    await env.hass.async_block_till_done()
    await c.preload_task
    assert executor.await_count == 14
    assert c.data["confidence"] == "established"
    assert c.history.samples[-1] == [end, pytest.approx(40 / 9)]
    assert env.calls == []
    await c.async_shutdown()


async def test_waits_in_background_for_slow_recorder_without_blocking_updates(env, monkeypatch):
    query_started, release_query = asyncio.Event(), asyncio.Event()
    now = int(env.clock.now.timestamp())
    db_ready = env.hass.loop.create_future()

    async def read(job, *args):
        query_started.set()
        await release_query.wait()
        return job(*args)

    env.hass.data[DATA_INSTANCE] = SimpleNamespace(async_db_ready=db_ready, async_add_executor_job=read)
    rows = [row(now - 600, 35), row(now - 300, 35)]
    monkeypatch.setattr("homeassistant.components.recorder.history.get_significant_states",
                        lambda hass, start, end, *a, **kw: {
                            "sensor.outdoor": [r for r in rows if start < r.last_updated < end],
                        })
    async with asyncio.timeout(5):
        c = await coordinator(env)
        assert not query_started.is_set()
        db_ready.set_result(True)
        await query_started.wait()
        env.report("sensor.outdoor", "50", {"unit_of_measurement": "°F"})
        env.clock.now += timedelta(minutes=1)
        await c.async_tick()
        assert c.data["temperature_c"] == 10
        live_samples = c.history.samples.copy()
        assert [now + 60, 10] in live_samples
        assert not c.preload_task.done()
        release_query.set()
        await c.preload_task
    assert c.history.samples[0] == [now - 600, pytest.approx(5 / 3)]
    merged = dict(c.history.samples)
    assert all(merged[stamp] == value for stamp, value in dict(live_samples).items())
    await c.async_shutdown()


async def test_unload_cancels_backfill_without_cancelling_shared_recorder_readiness(env):
    db_ready = env.hass.loop.create_future()
    env.hass.data[DATA_INSTANCE] = SimpleNamespace(async_db_ready=db_ready)
    c = await coordinator(env)
    await asyncio.sleep(0)
    await c.async_shutdown()
    with pytest.raises(asyncio.CancelledError):
        await c.preload_task
    assert not db_ready.done()


async def test_card_registers_asset_once_and_publishes_index_link(env, monkeypatch):
    env.report("sensor.outdoor", "40", {"unit_of_measurement": "°F"})
    entry = make_entry(options={"sensitivity": 1.25})
    await env.hass.config_entries.async_add(entry)
    await env.hass.async_block_till_done()
    status = env.hass.states.get("sensor.insect_activity_lighting_status")
    index = env.hass.states.get(status.attributes["insect_activity_index"])
    assert index.attributes["sensitivity"] == 1.25
    assert set(("coverage7", "coverage14", "confidence")) <= index.attributes.keys()

    paths = AsyncMock()
    fake_hass = SimpleNamespace(data={frontend.DATA_EXTRA_MODULE_URL: set()},
                                config=SimpleNamespace(components={"frontend"}),
                                http=SimpleNamespace(async_register_static_paths=paths))
    await async_register_card(fake_hass)
    await async_register_card(fake_hass)
    paths.assert_awaited_once()
    path = paths.await_args.args[0][0]
    assert path.url_path == CARD_PATH and Path(path.path).is_file()
    assert fake_hass.data[frontend.DATA_EXTRA_MODULE_URL] == {f"{CARD_PATH}?v={VERSION}"}
