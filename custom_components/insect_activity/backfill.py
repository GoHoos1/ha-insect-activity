"""Seed the temperature buffer from bounded spans of recorded observations."""

import asyncio
from datetime import datetime, timedelta, timezone
import logging
from math import ceil

from homeassistant.helpers.recorder import DATA_INSTANCE

from .model import temperature_c

_LOGGER = logging.getLogger(__name__)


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


async def async_preload(hass, entity_id, history, now, max_age_minutes):
    """Fill only the portion before the first locally stored sample."""
    recorder = hass.data.get(DATA_INSTANCE)
    if recorder is None or history.stats(now.timestamp()).coverage14 >= .70:
        return 0

    start = now - timedelta(days=14)
    existing = [sample for sample in history.samples if start.timestamp() <= sample[0] <= now.timestamp()]
    end_stamp = existing[0][0] if existing else now.timestamp()
    if end_stamp <= start.timestamp() + 60:
        return 0

    from homeassistant.components.recorder.history import get_significant_states

    end = datetime.fromtimestamp(end_stamp, timezone.utc)

    def _read_samples():
        states = get_significant_states(
            hass, start, end, [entity_id], include_start_time_state=False,
            significant_changes_only=False,
        )
        return recorder_samples(states.get(entity_id, []), start.timestamp(), end_stamp,
                                min(15, max_age_minutes) * 60)

    try:
        async with asyncio.timeout(15):
            if not await asyncio.shield(recorder.async_db_ready):
                return 0
            samples = await recorder.async_add_executor_job(_read_samples)
    except Exception:
        _LOGGER.warning("Could not preload recorded temperatures for %s", entity_id, exc_info=True)
        return 0
    samples = [sample for sample in samples if sample[0] < end_stamp]
    if samples:
        history.samples = samples + existing
    return sum(value is not None for _, value in samples)
