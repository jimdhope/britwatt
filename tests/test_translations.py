"""Translation and icon completeness tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, cast

from homeassistant.core import HomeAssistant
from homeassistant.helpers.icon import async_get_icons
from homeassistant.helpers.translation import async_get_translations
from homeassistant.setup import async_setup_component

import custom_components.ti_tariffs  # noqa: F401  # makes the package findable

BASE = Path(__file__).resolve().parent.parent / "custom_components" / "ti_tariffs"


def _load(name: str) -> dict[str, Any]:
    return cast(dict[str, Any], json.loads((BASE / name).read_text(encoding="utf-8")))


def test_translations_en_matches_strings() -> None:
    """The shipped English translation must match the source strings."""
    assert _load("translations/en.json") == _load("strings.json")


EXPECTED_SENSOR_NAMES: dict[str, str] = {
    "unit_rate_electricity": "Electricity unit rate",
    "unit_rate_gas": "Gas unit rate",
    "export_unit_rate_electricity": "Electricity export unit rate",
    "export_standing_charge_electricity": "Electricity export standing charge",
    "export_current_window_price_electricity": "Electricity export current window price",
    "export_next_window_price_electricity": "Electricity export next window price",
    "export_cheapest_window_today_electricity": "Electricity export cheapest window today",
    "export_current_window_end_electricity": "Electricity export current window end",
    "standing_charge_electricity": "Electricity standing charge",
    "standing_charge_gas": "Gas standing charge",
    "current_window_price_electricity": "Electricity current window price",
    "current_window_price_gas": "Gas current window price",
    "next_window_price_electricity": "Electricity next window price",
    "next_window_price_gas": "Gas next window price",
    "cheapest_window_today_electricity": "Electricity cheapest window today",
    "cheapest_window_today_gas": "Gas cheapest window today",
    "current_window_end_electricity": "Electricity current window end",
    "current_window_end_gas": "Gas current window end",
}


def test_entity_names_carry_the_fuel() -> None:
    """Every sensor name says which fuel it is for, in strings and en.json."""
    for filename in ("strings.json", "translations/en.json"):
        names = _load(filename)["entity"]["sensor"]
        actual = {key: entry["name"] for key, entry in names.items()}
        assert actual == EXPECTED_SENSOR_NAMES, filename


def test_every_entity_has_a_name_and_an_icon() -> None:
    """Every sensor translation key has a name and a matching icon."""
    strings = _load("strings.json")
    icons = _load("icons.json")
    names = strings["entity"]["sensor"]
    icon_keys = icons["entity"]["sensor"]

    assert set(names) == set(icon_keys)
    for key, entry in names.items():
        assert entry["name"], key
        assert icon_keys[key]["default"].startswith("mdi:"), key


def test_every_config_step_has_title_description_and_fields() -> None:
    """Each form step is translated and names its fields."""
    strings = _load("strings.json")
    steps = strings["config"]["step"]
    assert set(steps) >= {"user", "region", "supplies", "supplier", "tariff"}
    for step_id, step in steps.items():
        assert step["title"], step_id
        assert step.get("description"), step_id
        if step_id != "reconfigure":
            assert step["data"], step_id


def test_every_selector_option_is_translated() -> None:
    """Selector options used by the flow have translated labels."""
    strings = _load("strings.json")
    selectors = strings["selector"]
    assert set(selectors) >= {
        "supplies",
        "gsp_group",
        "payment_method",
        "tariff_type",
    }
    for key, selector in selectors.items():
        assert selector["options"], key
        assert all(label for label in selector["options"].values()), key


def test_every_options_field_is_translated() -> None:
    """The options flow has a title, description and field label."""
    strings = _load("strings.json")
    step = strings["options"]["step"]["init"]
    assert step["title"]
    assert step["description"]
    assert step["data"]["vat_rate"]


async def test_home_assistant_loads_entity_names(hass: HomeAssistant) -> None:
    """Home Assistant can resolve every entity name from the translations."""
    assert await async_setup_component(hass, "ti_tariffs", {})
    translations = await async_get_translations(hass, "en", "entity", ["ti_tariffs"])

    for key in _load("strings.json")["entity"]["sensor"]:
        name = translations.get(f"component.ti_tariffs.entity.sensor.{key}.name")
        assert name, key


async def test_home_assistant_loads_every_icon(hass: HomeAssistant) -> None:
    """Home Assistant can resolve the icon for every entity."""
    assert await async_setup_component(hass, "ti_tariffs", {})
    icons = await async_get_icons(hass, "entity", ["ti_tariffs"])

    sensors = icons["ti_tariffs"]["sensor"]
    for key in _load("strings.json")["entity"]["sensor"]:
        assert sensors[key]["default"].startswith("mdi:"), key