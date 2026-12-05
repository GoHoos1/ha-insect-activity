"""Reusable permission and schedule entities."""

from homeassistant.components.binary_sensor import BinarySensorEntity
from .entity import InsectEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(InsectBinary(entry.runtime_data, key, name, icon) for key, name, icon in (
        ("low", "Low activity", "mdi:bug-check-outline"),
        ("window", "Lighting window", "mdi:theme-light-dark"),
        ("permitted", "Lighting permitted", "mdi:lightbulb-check-outline"),
    ))


class InsectBinary(InsectEntity, BinarySensorEntity):
    def __init__(self, coordinator, key, name, icon):
        super().__init__(coordinator, key, name, icon)
        self.key = key

    @property
    def is_on(self):
        return self.coordinator.data.get(self.key, False)

