"""Local-date estimates for the dashboard, independent of light control."""

from datetime import date, datetime, timedelta, tzinfo
from functools import lru_cache

from astral import Observer, SunDirection
from astral.sun import time_at_elevation


@lru_cache(maxsize=32)
def dusk_at_angle(
    day: date, zone: tzinfo, latitude: float, longitude: float, altitude: float, angle: float,
) -> datetime | None:
    """Return today's descending crossing, or None if the Sun never crosses."""
    observer = Observer(latitude, longitude, altitude)
    # Astral can calculate a UTC date that maps to an adjacent local day.
    for offset in (0, -1, 1):
        try:
            crossing = time_at_elevation(
                observer, angle, day + timedelta(days=offset),
                direction=SunDirection.SETTING, tzinfo=zone,
            )
        except ValueError:
            continue
        if crossing.date() == day:
            return crossing.replace(microsecond=0)
    return None
