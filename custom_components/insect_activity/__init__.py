"""Insect activity estimates and opt-in local light control."""

from pathlib import Path

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry
from homeassistant.helpers.start import async_at_started

from .const import DOMAIN, PLATFORMS, VERSION
from .coordinator import InsectCoordinator

CARD_PATH = f"/{DOMAIN}/card.js"


async def async_register_card(hass):
    """Serve the bundled card once per HA process when the dashboard is available."""
    key = f"{DOMAIN}_card_registered"
    if key in hass.data or "frontend" not in hass.config.components:
        return
    from homeassistant.components.frontend import add_extra_js_url
    from homeassistant.components.http import StaticPathConfig

    await hass.http.async_register_static_paths([
        StaticPathConfig(CARD_PATH, str(Path(__file__).with_name("card.js")), False)
    ])
    add_extra_js_url(hass, f"{CARD_PATH}?v={VERSION}")
    hass.data[key] = True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = InsectCoordinator(hass, entry)
    entry.runtime_data = coordinator
    await coordinator.async_initialize()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    registry = entity_registry.async_get(hass)
    for key in ("bugs_observed", "no_bugs_observed"):
        entity_id = registry.async_get_entity_id("button", DOMAIN, f"{entry.entry_id}_{key}")
        if entity_id is not None:
            registry.async_remove(entity_id)
    if "frontend" in hass.config.components or hass.is_running:
        await async_register_card(hass)
    else:
        entry.async_on_unload(async_at_started(hass, async_register_card))
    entry.async_on_unload(entry.add_update_listener(_async_options_updated))
    return True


async def _async_options_updated(hass, entry):
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    if await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        await entry.runtime_data.async_shutdown()
        return True
    return False


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    from homeassistant.helpers.storage import Store
    from .const import DOMAIN, STORAGE_VERSION
    await Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()

