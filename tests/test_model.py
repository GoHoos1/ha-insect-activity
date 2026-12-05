"""Deterministic model tests; no network or Home Assistant hardware."""

from datetime import datetime, timedelta, timezone
import math

import pytest

from custom_components.insect_activity.model import (
    DAY, HistoryStats, TemperatureHistory, estimate, low_activity,
    numeric, schedule_open, temperature_c, wind_mps,
)


def history_for(now, values):
    """Create one-minute readings over the preceding fourteen days."""
    stamp = now.timestamp()
    return TemperatureHistory([[stamp - (14 * DAY - i * 60), values(i / 1440)]
                               for i in range(14 * 1440 + 1)])


@pytest.mark.parametrize("value,unit,expected", [
    (32, "°F", 0), (68, "°F", 20), (20, "°C", 20), (293.15, "K", 20),
    ("nan", "°C", None), ("inf", "°C", None), ("unavailable", "°F", None),
    (20, None, None), (200, "°C", None),
])
def test_temperature_units(value, unit, expected):
    actual = temperature_c(value, unit)
    assert actual is None if expected is None else actual == pytest.approx(expected)


@pytest.mark.parametrize("value,unit,expected", [
    (10, "mph", 4.4704), (36, "km/h", 10), (3, "m/s", 3),
    (10, "kn", 5.14444), (-1, "m/s", None), ("nan", "mph", None),
    (10, "bananas", None), (None, "mph", None),
])
def test_wind_units(value, unit, expected):
    actual = wind_mps(value, unit)
    assert actual is None if expected is None else actual == pytest.approx(expected)


def test_time_weighted_history_and_outage():
    history = TemperatureHistory([[0, 0], [60, 10], [120, None], [3600, 20]])
    stats = history.stats(3660)
    assert stats.mean7 == pytest.approx(10)
    assert stats.coverage7 == pytest.approx(180 / (7 * DAY))
    assert stats.warm_hours7 == pytest.approx(60 / 3600)
    assert stats.freeze_age_days == pytest.approx(3660 / DAY)


def test_single_old_reading_never_becomes_two_weeks_history():
    stats = TemperatureHistory([[0, 20]]).stats(14 * DAY)
    assert stats.coverage14 == pytest.approx(90 / (14 * DAY))
    assert stats.coverage7 == 0


def test_missing_interrupts_history_immediately():
    history = TemperatureHistory([[0, 20]])
    assert history.add(30, None)
    stats = history.stats(90)
    assert stats.coverage7 == pytest.approx(30 / (7 * DAY))


def test_pruning_and_future_samples():
    history = TemperatureHistory([[-20 * DAY, 20], [10000, 5], ["bad", 1], [1, 200], [2]])
    history.add(100, 4)
    assert history.samples == [[100, 4]]


def test_winter_warm_day_vs_sustained_warmth():
    now = datetime(2026, 12, 5, 20)
    cold = history_for(now, lambda day: 18 if day >= 13 else 2)
    warm = history_for(now, lambda day: 20)
    winter = estimate(now, 37.5, 20, cold.stats(now.timestamp()))
    sustained = estimate(now, 37.5, 20, warm.stats(now.timestamp()))
    summer_now = now.replace(month=7)
    summer = estimate(summer_now, 37.5, 20, warm.stats(now.timestamp()))
    assert winter.confidence == "established"
    assert winter.score < 25 < sustained.score < summer.score


def test_spring_emergence_requires_sustained_warmth():
    now = datetime(2026, 4, 5, 20)
    cold = history_for(now, lambda day: 3)
    warm = history_for(now, lambda day: 18)
    assert estimate(now, 37.5, 20, cold.stats(now.timestamp())).score < estimate(
        now, 37.5, 20, warm.stats(now.timestamp())).score


def test_freeze_discount_recovers_and_expires():
    now = datetime(2026, 7, 5, 20)
    base = HistoryStats(20, 20, 1, 1, 120, None)
    freeze = HistoryStats(20, 20, 1, 1, 120, 0)
    old = HistoryStats(20, 20, 1, 1, 120, 7)
    assert estimate(now, 37.5, 22, freeze).score < estimate(now, 37.5, 22, base).score
    assert estimate(now, 37.5, 22, old).score == estimate(now, 37.5, 22, base).score


def test_incomplete_history_gets_no_winter_discount():
    result = estimate(datetime(2026, 12, 5), 37.5, 20,
                      HistoryStats(0, 0, .05, .025, 0, 0))
    assert result.confidence == "warming_up"
    assert result.factors["population"] >= .75
    assert result.factors["recent_freeze"] == 1
    assert result.score > 35


def test_hemisphere_and_tropical_baselines():
    history = HistoryStats(20, 20, 1, 1, 120, None)
    now = datetime(2026, 1, 15)
    north = estimate(now, 37, 22, history)
    south = estimate(now, -37, 22, history)
    tropical = estimate(now, 10, 22, history)
    assert north.score < south.score
    assert tropical.factors["season"] == 1


def test_weather_discounts_are_bounded_and_missing_neutral():
    history = HistoryStats(24, 24, 1, 1, 168, None)
    now = datetime(2026, 7, 15)
    baseline = estimate(now, 37.5, 24, history)
    wet_windy = estimate(now, 37.5, 24, history, wind=30, humidity=90, raining=True)
    assert 35 < wet_windy.score < baseline.score
    assert baseline.factors["wind"] == baseline.factors["rain"] == 1


def test_sensitivity_monotonic_and_score_bounded():
    history = HistoryStats(20, 20, 1, 1, 120, None)
    now = datetime(2026, 7, 15)
    scores = [estimate(now, 37.5, 30, history, sensitivity=s).score for s in (.5, 1, 2)]
    assert 0 <= scores[0] <= scores[1] <= scores[2] <= 100


def test_hysteresis_settling_and_immediate_revoke():
    assert low_activity(25, False, 25, 10, None, 0, 600) == (False, 0)
    assert low_activity(25, False, 25, 10, 0, 600, 600) == (True, 0)
    assert low_activity(34.9, True, 25, 10, 0, 601, 600) == (True, 0)
    assert low_activity(35, True, 25, 10, 0, 602, 600) == (False, None)
    assert low_activity(None, True, 25, 10, 0, 602, 600) == (False, None)
    assert low_activity(26, False, 25, 10, 0, 20, 600) == (False, None)


@pytest.mark.parametrize("hour,minute,elevation,allowed", [
    (0, 0, -30, False), (5, 0, -10, False), (12, 0, 30, False),
    (17, 0, -5.9, False), (18, 0, -6, True), (22, 59, -30, True),
    (23, 0, -30, False), (23, 59, -30, False), (20, 0, None, False),
])
def test_schedule_boundaries(hour, minute, elevation, allowed):
    assert schedule_open(datetime(2026, 12, 5, hour, minute), elevation, -6, "23:00:00") is allowed


def test_schedule_never_opens_outside_window_whole_year():
    for day in range(366):
        date = datetime(2026, 1, 1) + timedelta(days=day)
        for hour in range(24):
            for elevation in (-40, -6, 5, None):
                now = date.replace(hour=hour)
                result = schedule_open(now, elevation, -6, "23:00:00")
                assert not result or (12 <= hour < 23 and elevation is not None and elevation <= -6)


@pytest.mark.parametrize("hour,minute,elevation,cutoff,allowed", [
    (23, 10, -30, "23:30:00", True),
    (23, 30, -30, "23:30:00", False),
    (23, 59, -30, "00:00:00", True),
    (0, 0, -30, "00:00:00", False),
    (18, 30, -30, "01:30:00", True),
    (0, 0, -30, "01:30:00", True),
    (1, 29, -30, "01:30:00", True),
    (1, 30, -30, "01:30:00", False),
    (2, 0, -30, "01:30:00", False),
    (5, 0, -30, "23:30:00", False),
    (7, 0, 0, "09:30:00", False),
    (7, 0, None, "09:30:00", False),
    (11, 59, -30, "12:00:00", True),
    (18, 0, -30, "12:00:00", True),
    (16, 0, -30, "15:30:00", False),
])
def test_schedule_custom_cutoffs(hour, minute, elevation, cutoff, allowed):
    assert schedule_open(datetime(2026, 12, 5, hour, minute), elevation, -6, cutoff) is allowed


def test_schedule_invalid_cutoffs():
    assert not schedule_open(datetime(2026, 12, 5, 20), -30, -6, "broken")
    assert not schedule_open(datetime(2026, 12, 5, 20), -30, -6, "22:00:00+01:00")



def test_overnight_cutoff_does_not_reopen_during_repeated_fall_back_hour():
    from zoneinfo import ZoneInfo
    zone = ZoneInfo("America/New_York")
    for minute, fold, open_ in ((15, 0, True), (30, 0, False), (15, 1, False), (30, 1, False)):
        local = datetime(2026, 11, 1, 1, minute, tzinfo=zone, fold=fold)
        assert schedule_open(local, -30, -6, "01:30:00") is open_
