"""Scores, temperature history, and diagnostic sensors."""

from homeassistant.components.sensor import SensorEntity, SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfTemperature
from homeassistant.helpers import entity_registry

from .const import DOMAIN
from .entity import InsectEntity

SENSORS = (
    ("index", "Index", "mdi:moon-waning-crescent"),
    ("level", "Level", "mdi:gauge"),
    ("confidence", "History status", "mdi:weather-night-partly-cloudy"),
    ("mean7", "Temperature 7 day mean", "mdi:thermometer"),
    ("mean14", "Temperature 14 day mean", "mdi:thermometer"),
    ("coverage7", "History coverage 7 days", "mdi:calendar-week"),
    ("coverage14", "History coverage 14 days", "mdi:calendar-range"),
    ("warm_hours7", "Warm hours 7 days", "mdi:sun-thermometer"),
    ("dusk_today", "Dusk today", "mdi:weather-sunset-down"),
    ("control_status", "Lighting status", "mdi:lightbulb-on-outline"),
)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(InsectSensor(entry.runtime_data, *description) for description in SENSORS)


class InsectSensor(InsectEntity, SensorEntity):
    def __init__(self, coordinator, key, name, icon):
        super().__init__(coordinator, key, name, icon)
        self.key = key
        if key == "dusk_today":
            self._attr_device_class = SensorDeviceClass.TIMESTAMP
        elif key in ("mean7", "mean14"):
            self._attr_device_class = SensorDeviceClass.TEMPERATURE
            self._attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key.startswith("coverage"):
            self._attr_native_unit_of_measurement = "%"
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key == "warm_hours7":
            self._attr_native_unit_of_measurement = "h"
            self._attr_state_class = SensorStateClass.MEASUREMENT
        elif key == "index":
            self._attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def native_value(self):
        value = self.coordinator.data.get(self.key)
        return round(value, 2) if isinstance(value, float) else value

    @property
    def available(self):
        return super().available and self.native_value is not None

    @property
    def extra_state_attributes(self):
        if self.key == "index":
            attrs = {key: self.coordinator.data.get(key) for key in (
                "factors", "temperature_c", "humidity", "wind_mps", "raining",
                "freeze_age_days", "missing_optional", "last_observation", "confidence",
                "mean7", "mean14", "coverage7", "coverage14", "warm_hours7")}
            return {**attrs, "sensitivity": self.coordinator.settings["sensitivity"]}
        if self.key == "confidence":
            return {key: self.coordinator.data.get(key) for key in ("backfill_status", "backfilled_minutes")}
        if self.key == "dusk_today":
            return {"dusk_elevation_degrees": self.coordinator.settings["dusk_elevation"]}
        if self.key == "control_status":
            index_id = entity_registry.async_get(self.hass).async_get_entity_id(
                "sensor", DOMAIN, f"{self.coordinator.entry.entry_id}_index"
            )
            return {"error": self.coordinator.data.get("control_error"),
                    "targets": self.coordinator.data.get("light_targets", []),
                    "backfill_status": self.coordinator.data.get("backfill_status"),
                    "backfilled_minutes": self.coordinator.data.get("backfilled_minutes"),
                    "insect_activity_index": index_id}
        return None

