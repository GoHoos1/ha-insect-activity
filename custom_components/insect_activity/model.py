"""Dependency-free, deterministic heuristic. Scores are not probabilities."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time
import math

DAY = 86400
MAX_GAP = 90  # Never fill an unobserved outage with the previous temperature.


def clamp(value: float, low: float = 0, high: float = 1) -> float:
    return max(low, min(high, value))


def numeric(value) -> float | None:
    try:
        result = float(value)
        return result if math.isfinite(result) else None
    except (TypeError, ValueError):
        return None


def temperature_c(value, unit: str | None) -> float | None:
    value = numeric(value)
    if value is None:
        return None
    if unit in ("°F", "F", "fahrenheit"):
        value = (value - 32) * 5 / 9
    elif unit in ("K", "kelvin"):
        value -= 273.15
    elif unit not in ("°C", "C", "celsius"):
        return None
    return value if -70 <= value <= 65 else None


def wind_mps(value, unit: str | None) -> float | None:
    value = numeric(value)
    factors = {"m/s": 1, "km/h": 1 / 3.6, "mph": 0.44704,
               "kn": 0.514444, "kt": 0.514444, "knot": 0.514444,
               "knots": 0.514444, "ft/s": 0.3048}
    if value is None or unit not in factors:
        return None
    result = value * factors[unit]
    return result if 0 <= result <= 100 else None


@dataclass(frozen=True)
class HistoryStats:
    mean7: float | None
    mean14: float | None
    coverage7: float
    coverage14: float
    warm_hours7: float
    freeze_age_days: float | None


class TemperatureHistory:
    """UTC minute samples with time-weighted means and explicit missing intervals."""

    def __init__(self, samples=None):
        self.samples: list[list[float | None]] = []
        for sample in samples or []:
            if not isinstance(sample, (list, tuple)) or len(sample) != 2:
                continue
            stamp, value = numeric(sample[0]), numeric(sample[1])
            if stamp is not None and (value is None or -70 <= value <= 65):
                self.samples.append([stamp, value])
        self.samples.sort(key=lambda sample: sample[0])
        self.samples = self.samples[-21000:]

    def add(self, now: float, value: float | None) -> bool:
        # No interpolation across restarts or missing observations.
        self.samples = [s for s in self.samples if now - 14 * DAY - MAX_GAP <= s[0] <= now]
        if self.samples and now - self.samples[-1][0] < 59:
            # An unavailable reading must immediately terminate the last interval.
            if value is None and self.samples[-1][1] is not None:
                self.samples.append([now, None])
                return True
            return False
        self.samples.append([now, value])
        return True

    def stats(self, now: float) -> HistoryStats:
        sums, seconds = {7: 0.0, 14: 0.0}, {7: 0.0, 14: 0.0}
        warm_seconds = 0.0
        freeze = None
        for index, (stamp, value) in enumerate(self.samples):
            if stamp > now or value is None:
                continue
            end = min(now, stamp + MAX_GAP,
                      self.samples[index + 1][0] if index + 1 < len(self.samples) else now)
            for days in (7, 14):
                start = max(stamp, now - days * DAY)
                duration = max(0.0, end - start)
                sums[days] += value * duration
                seconds[days] += duration
                if days == 7 and value >= 12:
                    warm_seconds += duration
            if value <= 0 and stamp >= now - 7 * DAY:
                freeze = stamp
        return HistoryStats(
            *(sums[d] / seconds[d] if seconds[d] else None for d in (7, 14)),
            *(clamp(seconds[d] / (d * DAY)) for d in (7, 14)),
            warm_seconds / 3600,
            (now - freeze) / DAY if freeze is not None else None,
        )


@dataclass(frozen=True)
class Estimate:
    score: float
    level: str
    confidence: str
    factors: dict[str, float]


def estimate(local_now: datetime, latitude: float, temperature: float,
             history: HistoryStats, wind: float | None = None,
             humidity: float | None = None, raining: bool | None = None,
             sensitivity: float = 1, climate: str = "auto") -> Estimate:
    """Temperate baseline; southern hemisphere shifted; tropics skip dormancy."""
    day = local_now.timetuple().tm_yday
    if latitude < 0:
        day = (day + 182.625) % 365.25
    tropical = climate == "tropical" or (climate == "auto" and abs(latitude) < 23.5)
    season = 1.0 if tropical else 0.08 + 0.92 * (
        (1 - math.cos(2 * math.pi * (day - 15) / 365.25)) / 2
    ) ** 1.2
    flight = clamp((temperature - 7) / 17)
    ready = history.coverage7 >= .70 and history.coverage14 >= .70
    if ready and history.mean7 is not None and history.mean14 is not None:
        sustained = .6 * clamp((history.mean7 - 5) / 15) + .4 * clamp((history.mean14 - 5) / 15)
        warmth = clamp(history.warm_hours7 / 96)
        # A prolonged winter warm spell can lift the baseline; a single day cannot.
        population = max(season, .65 * sustained * warmth)
        persistence = .25 + .75 * sustained
        freeze = (1 if history.freeze_age_days is None else
                  .55 + .45 * clamp(history.freeze_age_days / 7))
    else:
        # No unsupported winter/freezing discount while history is incomplete.
        population, persistence, freeze = max(season, .75), 1, 1
    # Weak, bounded weather discounts: high wind/rain never imply zero insects.
    wind_factor = 1 if wind is None else 1 - .30 * clamp((wind - 1.5) / 6.5)
    humidity_factor = 1 if humidity is None else .95 + .10 * clamp((humidity - 40) / 50)
    rain_factor = .85 if raining else 1
    factors = {"flight": flight, "season": season, "population": population,
               "persistence": persistence, "recent_freeze": freeze,
               "wind": wind_factor, "humidity": humidity_factor, "rain": rain_factor}
    score = round(clamp(100 * flight * population * persistence * freeze *
                        wind_factor * humidity_factor * rain_factor * sensitivity, 0, 100), 1)
    level = "minimal" if score < 10 else "low" if score < 25 else "moderate" if score < 50 else "high"
    return Estimate(score, level, "established" if ready else "warming_up",
                    {key: round(value, 3) for key, value in factors.items()})


def low_activity(score: float | None, previous: bool, threshold: float,
                 hysteresis: float, ready_at: float | None, now: float,
                 minimum_on_seconds: float) -> tuple[bool, float | None]:
    """Delay low-risk permission; revoke immediately for high score or bad data."""
    if score is None or score >= threshold + hysteresis:
        return False, None
    if previous:
        return True, ready_at
    if score > threshold:
        return False, None
    ready_at = now if ready_at is None else ready_at
    return now - ready_at >= minimum_on_seconds, ready_at


def schedule_open(local_now: datetime, elevation: float | None,
                  dusk_elevation: float, off_time: str) -> bool:
    """Allow evening darkness until a same-day or next-morning local cutoff."""
    try:
        cutoff = time.fromisoformat(off_time)
    except (ValueError, TypeError):
        return False
    if cutoff.tzinfo is not None or elevation is None or not elevation <= dusk_elevation:
        return False
    noon = time(12)
    now = local_now.time()
    if cutoff <= noon:
        # Midnight ends the evening window; other AM times include overnight.
        if now >= noon:
            return True
        if now >= cutoff:
            return False
        if local_now.fold and local_now.tzinfo is not None:
            first_cutoff = datetime.combine(local_now.date(), cutoff, local_now.tzinfo)
            return local_now.timestamp() < first_cutoff.timestamp()
        return True
    return noon <= now < cutoff

