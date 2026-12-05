"""Local observation records; no automatic model training."""

from homeassistant.components.button import ButtonEntity
from .entity import InsectEntity


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([InsectObservation(entry.runtime_data, True),
                        InsectObservation(entry.runtime_data, False)])


class InsectObservation(InsectEntity, ButtonEntity):
    def __init__(self, coordinator, bugs):
        self.bugs = bugs
        super().__init__(coordinator, "bugs_observed" if bugs else "no_bugs_observed",
                         "Bugs observed" if bugs else "No bugs observed",
                         "mdi:bug-check-outline" if bugs else "mdi:bug-stop-outline")

    async def async_press(self):
        await self.coordinator.async_observe(self.bugs)

