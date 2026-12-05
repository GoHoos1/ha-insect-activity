"""Constants for the Insect Activity integration."""

DOMAIN = "insect_activity"
NAME = "Insect Activity"
VERSION = "0.1.0"
PLATFORMS = ["sensor", "binary_sensor", "switch", "button"]
DEFAULTS = {
    "threshold": 25.0,
    "hysteresis": 10.0,
    "sensitivity": 1.0,
    "dusk_elevation": -6.0,
    "off_time": "23:00:00",
    "max_age_minutes": 180,
    "minimum_on_minutes": 10,
    "climate": "auto",
}
STORAGE_VERSION = 1

