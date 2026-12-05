"""Resolve built-in control targets without changing forecast/permission entities."""

from homeassistant.helpers import entity_registry

from .const import DOMAIN

TARGETS_OPTION = "light_targets"
TARGET_DOMAINS = ("light", "switch")


def valid_target_id(value):
    return isinstance(value, str) and "." in value and value.split(".", 1)[0] in TARGET_DOMAINS


def legacy_targets(entry):
    old = entry.data.get("light_entity")
    return (old,) if valid_target_id(old) else ()


def configured_targets(entry):
    values = entry.options.get(TARGETS_OPTION, legacy_targets(entry))
    if not isinstance(values, (list, tuple)):
        return ()
    return tuple(dict.fromkeys(value for value in values if valid_target_id(value)))


def own_switch_id(hass, entry):
    return entity_registry.async_get(hass).async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_automatic_lighting"
    )
