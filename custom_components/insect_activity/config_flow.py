"""UI setup, reconfiguration, and tuning. No service calls in any flow."""

from __future__ import annotations

from datetime import time
import math

try:
    import probatio as vol  # Current Home Assistant schema library.
except ImportError:
    import voluptuous as vol  # Home Assistant 2025.x compatibility.
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers import selector

from .const import DEFAULTS, DOMAIN, NAME
from .model import temperature_c, wind_mps


def source_schema(current=None):
    current = current or {}
    schema = {}
    for key, domains in (
        ("temperature_entity", ["sensor", "weather"]),
        ("humidity_entity", ["sensor"]),
        ("wind_entity", ["sensor"]),
        ("rain_entity", ["binary_sensor"]),
        ("light_entity", ["light", "switch"]),
    ):
        marker = vol.Required if key == "temperature_entity" else vol.Optional
        kwargs = {"default": current[key]} if current.get(key) else {}
        schema[marker(key, **kwargs)] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain=domains))
    return vol.Schema(schema)


def validate_sources(hass, data):
    errors = {}
    domains = {"temperature_entity": ("sensor", "weather"), "humidity_entity": ("sensor",),
               "wind_entity": ("sensor",), "rain_entity": ("binary_sensor",),
               "light_entity": ("light", "switch")}
    for key, allowed in domains.items():
        entity_id = data.get(key)
        if not entity_id:
            continue
        state = hass.states.get(entity_id)
        if state is None or entity_id.split(".")[0] not in allowed:
            errors[key] = "invalid_entity"
            continue
        # Permit temporarily unavailable devices; the runtime fails closed.
        if state.state in ("unknown", "unavailable"):
            continue
        attrs = state.attributes
        if key == "temperature_entity":
            weather = entity_id.startswith("weather.")
            if temperature_c(attrs.get("temperature") if weather else state.state,
                             attrs.get("temperature_unit") if weather else attrs.get("unit_of_measurement")) is None:
                errors[key] = "invalid_temperature"
        elif key == "wind_entity" and wind_mps(state.state, attrs.get("unit_of_measurement")) is None:
            errors[key] = "invalid_wind"
        elif key == "humidity_entity" and attrs.get("unit_of_measurement") != "%":
            errors[key] = "invalid_humidity"
    return errors


def tuning_schema(current=None):
    current = {**DEFAULTS, **(current or {})}
    schema = {}
    for key, low, high, step in (
        ("threshold", 0, 90, 1), ("hysteresis", 1, 30, 1),
        ("sensitivity", .5, 2, .05), ("dusk_elevation", -12, 0, .5),
        ("max_age_minutes", 5, 360, 5), ("minimum_on_minutes", 0, 60, 1),
    ):
        schema[vol.Required(key, default=current[key])] = selector.NumberSelector(
            selector.NumberSelectorConfig(min=low, max=high, step=step,
                                          mode=selector.NumberSelectorMode.BOX))
    schema[vol.Required("off_time", default=current["off_time"])] = selector.TimeSelector()
    schema[vol.Required("climate", default=current["climate"])] = selector.SelectSelector(
        selector.SelectSelectorConfig(options=["auto", "temperate", "tropical"]))
    return vol.Schema(schema)


def validate_tuning(data):
    try:
        values = {**DEFAULTS, **data}
        cutoff = time.fromisoformat(values["off_time"])
        # The integration's on window can only be narrowed; never extend beyond 23:00.
        if cutoff.tzinfo or not time(12) < cutoff <= time(23):
            return {"off_time": "invalid_off_time"}
        for key, low, high in (("threshold", 0, 90), ("hysteresis", 1, 30),
                              ("sensitivity", .5, 2), ("dusk_elevation", -12, 0),
                              ("max_age_minutes", 5, 360), ("minimum_on_minutes", 0, 60)):
            number = float(values[key])
            if not math.isfinite(number) or not low <= number <= high:
                return {key: "invalid_setting"}
        if values["threshold"] + values["hysteresis"] > 100:
            return {"hysteresis": "threshold_sum"}
        if values["climate"] not in ("auto", "temperate", "tropical"):
            return {"climate": "invalid_setting"}
    except (TypeError, ValueError, KeyError):
        return {"base": "invalid_setting"}
    return {}


class InsectConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        await self.async_set_unique_id(DOMAIN)
        self._abort_if_unique_id_configured()
        errors = {}
        if user_input is not None:
            errors = validate_sources(self.hass, user_input)
            if not errors:
                return self.async_create_entry(title=NAME, data=user_input)
        return self.async_show_form(step_id="user", data_schema=source_schema(user_input), errors=errors)

    async def async_step_reconfigure(self, user_input=None):
        entry = self._get_reconfigure_entry()
        errors = {}
        if user_input is not None:
            errors = validate_sources(self.hass, user_input)
            if not errors:
                # Source or target changes require a fresh explicit control opt-in.
                # Also discard history collected from the old source.
                coordinator = getattr(entry, "runtime_data", None)
                if coordinator is not None:
                    await coordinator.async_set_enabled(False)
                    await coordinator.async_shutdown()
                from homeassistant.helpers.storage import Store
                from .const import STORAGE_VERSION
                await Store(self.hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}").async_remove()
                # Replace, rather than merge, so cleared optional entity pickers stay cleared.
                self.hass.config_entries.async_update_entry(entry, data=user_input)
                await self.hass.config_entries.async_reload(entry.entry_id)
                return self.async_abort(reason="reconfigure_successful")
        return self.async_show_form(step_id="reconfigure",
                                    data_schema=source_schema(user_input if user_input is not None else entry.data),
                                    errors=errors)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return InsectOptionsFlow()


class InsectOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input=None):
        errors = {}
        if user_input is not None:
            errors = validate_tuning(user_input)
            if not errors:
                # Normalize the TimeSelector value for the runtime scheduler.
                user_input = {**user_input, "off_time": time.fromisoformat(user_input["off_time"]).replace(microsecond=0).isoformat()}
                return self.async_create_entry(title="", data=user_input)
        return self.async_show_form(step_id="init", data_schema=tuning_schema(
            user_input if user_input is not None else self.config_entry.options), errors=errors)

