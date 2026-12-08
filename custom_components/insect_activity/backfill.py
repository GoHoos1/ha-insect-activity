"""Seed the temperature buffer from bounded spans of recorded observations."""

import asyncio
from bisect import bisect_left
from datetime import timedelta
import logging
from math import ceil

from homeassistant.helpers.recorder import DATA_INSTANCE

from .model import MAX_GAP, temperature_c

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

    totals = {}
    ordered = sorted(points.items())
    for (left, value), (right, _) in zip(ordered, ordered[1:]):
        if value is None or right - left > max_gap:
            continue
        first = int(left // 60) * 60
        for stamp in range(first, ceil(right / 60) * 60, 60):
            duration = min(right, stamp + 60) - max(left, stamp)
            covered, weighted = totals.get(stamp, (0, 0))
            totals[stamp] = covered + duration, weighted + duration * value

    samples = {}
    for stamp, (covered, weighted) in sorted(totals.items()):
        if covered >= 60 - 1e-6:
            samples[stamp] = weighted / covered
            samples.setdefault(stamp + 60, None)
    return [[stamp, value] for stamp, value in sorted(samples.items())]


def merge_recorder_samples(existing, samples):
    """Fill holes without overwriting local observations or their measured intervals."""
    stamps = [sample[0] for sample in existing]
    merged = {stamp: value for stamp, value in existing}
    imported = 0
    for stamp, value in samples:
        if stamp in merged:
            if merged[stamp] is None and value is not None:
                # Older backfills used null boundary markers even between
                # adjacent valid readings. Fill only when Recorder covers the minute.
                merged[stamp] = value
                imported += 1
            continue
        i = bisect_left(stamps, stamp)
        if i > 0 and existing[i - 1][1] is not None and stamp < stamps[i - 1] + MAX_GAP:
            continue
        merged[stamp] = value
        imported += value is not None
    return [[stamp, value] for stamp, value in sorted(merged.items())], imported


async def async_read_history(hass, entity_id, start, end, max_age_minutes):
    """Wait for Recorder, then read a single entity in one-day chunks."""
    recorder = hass.data.get(DATA_INSTANCE)
    if recorder is None or not await asyncio.shield(recorder.async_db_ready):
        return None

    from homeassistant.components.recorder.history import get_significant_states

    def _read_chunk(left, right):
        # Recorder excludes both endpoints. Include a row exactly at the
        # lower boundary without requesting a synthetic start state.
        return get_significant_states(
            hass, left - timedelta(microseconds=1), right, [entity_id], include_start_time_state=False,
            significant_changes_only=False,
        ).get(entity_id, [])

    states = []
    failed_chunks = 0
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
                    failed_chunks += 1
                    _LOGGER.warning("Skipping Recorder temperatures for %s from %s to %s",
                                    entity_id, left, right, exc_info=True)
        left = right

    samples = await hass.async_add_executor_job(
        recorder_samples, states, start.timestamp(), end.timestamp(), min(15, max_age_minutes) * 60,
    )
    return samples, failed_chunks
