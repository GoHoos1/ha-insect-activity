"""Disposable real HA core; fake weather states and captured light services only."""

import asyncio
from datetime import datetime, timezone
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest_asyncio
from homeassistant import loader
from homeassistant.config_entries import ConfigEntries
from homeassistant.core import CoreState, HomeAssistant, callback
from homeassistant.helpers import (
    area_registry, category_registry, condition, device_registry, entity, entity_registry,
    floor_registry, frame, issue_registry, label_registry, template, translation, trigger,
)
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util


@pytest_asyncio.fixture
async def env(tmp_path, monkeypatch):
    source = Path(__file__).parents[1] / "custom_components" / "insect_activity"
    shutil.copytree(source, tmp_path / "custom_components" / "insect_activity",
                    ignore=shutil.ignore_patterns("__pycache__"))
    hass = HomeAssistant(str(tmp_path))
    loader.async_setup(hass)
    frame.async_setup(hass)
    entity.async_setup(hass)
    template.async_setup(hass)
    translation.async_setup(hass)
    hass.config_entries = ConfigEntries(hass, {})
    await hass.config_entries.async_initialize()
    await hass.config.async_set_time_zone("America/New_York")
    hass.config.latitude = 37.5
    hass.config.longitude = -78.5
    device_registry.async_setup(hass)
    await asyncio.gather(*(registry.async_load(hass) for registry in (
        area_registry, category_registry, device_registry, entity_registry,
        floor_registry, issue_registry, label_registry,
    )))
    await condition.async_setup(hass)
    await trigger.async_setup(hass)
    assert await async_setup_component(hass, "homeassistant", {})
    hass.set_state(CoreState.running)
    clock = SimpleNamespace(now=datetime(2026, 12, 6, 1, 0, tzinfo=timezone.utc))  # 20:00 EST
    monkeypatch.setattr(dt_util, "utcnow", lambda: clock.now)
    calls = []

    @callback
    def report(entity_id, state, attributes=None):
        hass.states.async_set(entity_id, state, attributes or {})
        item = hass.states.get(entity_id)
        item.last_reported = item.last_updated = clock.now
        return item

    @callback
    def capture(call):
        calls.append((call.domain, call.service, call.data["entity_id"], clock.now))
        ids = call.data["entity_id"]
        for entity_id in ids if isinstance(ids, list) else [ids]:
            report(entity_id, "on" if call.service == "turn_on" else "off")

    # These are in-memory service handlers. They cannot reach hardware.
    for domain in ("light", "switch"):
        for service in ("turn_on", "turn_off"):
            hass.services.async_register(domain, service, capture)
    result = SimpleNamespace(hass=hass, clock=clock, report=report, calls=calls)
    yield result
    await hass.async_block_till_done()
    await hass.async_stop(force=True)

