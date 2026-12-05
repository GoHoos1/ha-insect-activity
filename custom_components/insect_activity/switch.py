"""Explicit opt-in to changing the selected exterior light."""

from homeassistant.components.switch import SwitchEntity
from homeassistant.helpers.entity import EntityCategory
from .entity import InsectEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([InsectControl(entry.runtime_data)])


class InsectControl(InsectEntity, SwitchEntity):
    _attr_entity_category = EntityCategory.CONFIG

    def __init__(self, coordinator):
        super().__init__(coordinator, "automatic_lighting", "Automatic lighting", "mdi:lightbulb-auto")

    @property
    def is_on(self):
        return self.coordinator.enabled

    async def async_turn_on(self, **kwargs):
        await self.coordinator.async_set_enabled(True)

    async def async_turn_off(self, **kwargs):
        await self.coordinator.async_set_enabled(False)

