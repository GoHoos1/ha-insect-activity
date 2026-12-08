"""Seed the temperature buffer from bounded spans of recorded observations."""

import asyncio
from datetime import timedelta
import logging
from math import ceil

from homeassistant.helpers.recorder import DATA_INSTANCE

from .model import temperature_c

_LOGGER = logging.getLogger(__name__)
RETRY_DELAY = 2


def recorder_samples(states, start, end, max_gap):
    """Convert short spans bounded by Recorder rows into complete UTC minutes."""
    points = {}
    for state in states:
        stamp = state.last_updated.timestamp()
        if not start <= stamp < end:
            continue
        attrs = state.attributes
        weather = state.entity_id.startswith("weather.")
        value = None
        if state.state not in ("unknown", "unavailable") and not attrs.get("restored"):
            value = temperature_c(
                attrs.get("temperature") if weather else state.state,
                attrs.get("temperature_unit") if weather else attrs.get("unit_of_measurement"),
            )
        points[stamp] = value

    samples = {}
    ordered = sorted(points.items())
    for (left, value), (right, _) in zip(ordered, ordered[1:]):
        if value is None or right - left > max_gap:
            continue
        first = ceil(left / 60) * 60
        last = int(right // 60) * 60
        for stamp in range(first, last, 60):
            samples[stamp] = value
        if first < last:
            samples.setdefault(last, None)
    return [[stamp, value] for stamp, value in sorted(samples.items())]


async def async_read_history(hass, entity_id, start, end, max_age_minutes):
    """Wait for Recorder, then read a single entity in one-day chunks."""
    recorder = hass.data.get(DATA_INSTANCE)
    if recorder is None or not await asyncio.shield(recorder.async_db_ready):
        return []

    from homeassistant.components.recorder.history import get_significant_states

    def _read_chunk(left, right):
        # Recorder excludes both endpoints. Include a row exactly at the
        # lower boundary without requesting a synthetic start state.
        return get_significant_states(
            hass, left - timedelta(microseconds=1), right, [entity_id], include_start_time_state=False,
            significant_changes_only=False,
        ).get(entity_id, [])

    states = []
    left = start
    while left < end:
        right = min(left + timedelta(days=1), end)
        for attempt in range(2):
            try:
                states.extend(await recorder.async_add_executor_job(_read_chunk, left, right))
                break
            except Exception:
                if attempt == 0:
                    await asyncio.sleep(RETRY_DELAY)
                else:
                    _LOGGER.warning("Skipping Recorder temperatures for %s from %s to %s",
                                    entity_id, left, right, exc_info=True)
        left = right

    return await hass.async_add_executor_job(
        recorder_samples, states, start.timestamp(), end.timestamp(), min(15, max_age_minutes) * 60,
    )
