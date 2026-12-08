"""Render the bundled Lovelace card with Home Assistant's template engine."""

import re
from pathlib import Path

from homeassistant.helpers.template import Template
import yaml

from test_integration import make_entry

CARD = Path(__file__).parents[1] / "examples" / "insect_activity_card.yaml"


def card_template(env, **options):
    config = yaml.safe_load(CARD.read_text(encoding="utf-8"))
    assert config["type"] == "markdown" and config["title"] == "Insect Activity"
    content = config["content"]
    for before, after in options.values():
        content = content.replace(before, after)
    return Template(content, env.hass)


async def test_card_renders_actual_integration_entities_and_tracks_lights(env):
    env.report("weather.garden", "rainy", {
        "temperature": 22, "temperature_unit": "°C", "humidity": 80,
        "wind_speed": 5, "wind_speed_unit": "m/s",
    })
    env.report("light.porch", "on", {"friendly_name": "Front porch"})
    env.report("switch.garden", "unavailable", {"friendly_name": "Garden lights"})
    entry = make_entry({"temperature_entity": "weather.garden"},
                       {"light_targets": ["light.porch", "switch.garden"]})
    await env.hass.config_entries.async_add(entry)
    await env.hass.async_block_till_done()

    template = card_template(env)
    for entity_id in re.findall(r"'((?:sensor)\.insect_activity_\w+)'", template.template):
        assert env.hass.states.get(entity_id) is not None, entity_id

    render = template.async_render_to_info()
    result = render.result()
    assert "Front porch · **On**" in result
    assert "Garden lights · **Unavailable**" in result
    assert "Automatic lighting is off" in result
    assert {"light.porch", "switch.garden"} <= render.entities
    assert f"**{env.hass.states.get('sensor.insect_activity_index').state} / 100**" in result
    assert "History is still building" in result
    assert "Humidity · 80%" in result
    assert "Rain · raining | ×0.850" in result
    assert "Wind · 5.0 m/s" in result
    assert sum(line.startswith("| ") for line in result.splitlines()) == 10
    assert "Seasonal baseline" in result

    env.report("light.porch", "off", {"friendly_name": "Front porch"})
    assert "Front porch · **Off**" in template.async_render()
    assert env.calls == []


async def test_card_handles_missing_data_and_no_selected_light(env):
    template = card_template(env)
    result = template.async_render()
    assert "Index unavailable" in result
    assert "No lights to display" in result
    assert "Status unavailable" in result
    assert "Recent freeze · unavailable | —" in result
    assert "Rain · no current reading | —" in result


async def test_card_distinguishes_zero_from_unavailable_and_supports_external_light(env):
    env.report("light.external", "off")
    env.report("sensor.insect_activity_index", "0", {"raining": False, "temperature_c": 0,
        "humidity": 0, "wind_mps": 0, "freeze_age_days": 0,
        "factors": {"flight": 0, "season": .1, "rain": 1}})
    env.report("sensor.insect_activity_temperature_7_day_mean", "32", {"unit_of_measurement": "°F"})
    template = card_template(env, lights=("extra_lights = []", "extra_lights = ['light.external']"),
                             sensitivity=("sensitivity = 1.0", "sensitivity = 1.25"))
    result = template.async_render()
    assert "**0 / 100** · Minimal" in result
    assert "light.external · **Off**" in result
    assert "Flight temperature · 32.0 °F | ×0.000" in result
    assert "Humidity · 0%" in result
    assert "Recent freeze · 0 days ago" in result or "Recent freeze · 0.0 days ago" in result
    assert "Rain · dry | ×1.000" in result
    assert "Sensitivity · set in Configure | ×1.25" in result
    assert env.calls == []
