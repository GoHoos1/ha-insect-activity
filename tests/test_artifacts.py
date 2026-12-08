"""Parse deliverables and run Home Assistant's configuration validators."""

import json
from pathlib import Path
import re
import struct

import yaml

ROOT = Path(__file__).parents[1]


def test_all_json_and_yaml_parse():
    json_files = list(ROOT.rglob("*.json"))
    yaml_files = list(ROOT.rglob("*.yaml"))
    assert len(json_files) == 4 and len(yaml_files) == 5
    for path in json_files:
        assert isinstance(json.loads(path.read_text(encoding="utf-8")), dict)
    for path in yaml_files:
        assert isinstance(yaml.safe_load(path.read_text(encoding="utf-8")), dict)
    component = ROOT / "custom_components" / "insect_activity"
    assert json.loads((component / "strings.json").read_text()) == json.loads(
        (component / "translations" / "en.json").read_text())
    manifest = json.loads((component / "manifest.json").read_text())
    assert manifest["domain"] == "insect_activity"
    assert re.fullmatch(r"\d+\.\d+\.\d+", manifest["version"])
    assert manifest["integration_type"] == "service"
    assert f'VERSION = "{manifest["version"]}"' in (component / "const.py").read_text()
    assert sorted(p.name for p in (ROOT / "custom_components").iterdir() if p.is_dir()
                  and p.name != "__pycache__") == ["insect_activity"]


async def test_optional_automation_passes_ha_validation(env):
    from homeassistant.components.automation.config import async_validate_config_item
    text = (ROOT / "examples" / "automation.yaml").read_text(encoding="utf-8")
    # Substitute explicit placeholders only in memory, never a user's config.
    text = re.sub(r"YOUR_[A-Z_]+", lambda match: match[0].lower(), text)
    result = await async_validate_config_item(env.hass, "automation", yaml.safe_load(text))
    assert result is not None


async def test_test_target_passes_ha_template_validation(env):
    from homeassistant.components.template.config import async_validate_config
    config = yaml.safe_load((ROOT / "examples" / "test_target.yaml").read_text())
    result = await async_validate_config(env.hass, config)
    assert result["template"]


def test_insect_activity_brand_png_sizes():
    brand = ROOT / "custom_components" / "insect_activity" / "brand"
    for name, size in (("icon.png", 128), ("icon@2x.png", 256)):
        png = (brand / name).read_bytes()
        assert png[:8] == b"\x89PNG\r\n\x1a\n"
        assert png[12:16] == b"IHDR"
        assert struct.unpack(">II", png[16:24]) == (size, size)
