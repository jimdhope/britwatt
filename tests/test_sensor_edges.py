"""Sensor edge cases: tariffs without prices or standing charge."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.const import (
    DOMAIN,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
)
from tests.helpers import entry_data, entry_unique_id, mock_tariff_detail


def _empty_tariff(tariff_type: str) -> dict[str, Any]:
    """Return a tariff payload with no rate segments and no standing charge."""
    return {
        "name": f"Empty {tariff_type}",
        "description": "No prices published",
        "tariff_type": tariff_type,
        "fuel_type": "E",
        "metering_point_energy_flow": "I",
        "payment_method": "direct_debit",
        "gsp_group_id": "_A",
        "rates": [],
    }


async def _setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    *,
    tariff_type: str,
) -> MockConfigEntry:
    tariff_id = f"empty_{tariff_type}"
    mock_tariff_detail(
        aioclient_mock, tariff_id, payload=_empty_tariff(tariff_type)
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Empty tariff",
        data=entry_data(
            tariff_id=tariff_id,
            tariff_name=f"Empty {tariff_type}",
            tariff_type=tariff_type,
        ),
        unique_id=entry_unique_id(tariff_id),
        entry_id=f"entry_empty_{tariff_type}",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass: HomeAssistant, entry: MockConfigEntry, suffix: str) -> str:
    from homeassistant.helpers import entity_registry as er

    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_electricity_import_{suffix}"
    )
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    return state.state


async def test_static_tariff_without_rates_or_standing_charge(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Missing prices and standing charge make the sensors unknown, not crash."""
    entry = await _setup(
        hass, aioclient_mock, tariff_type=TARIFF_TYPE_STATIC
    )

    assert _state(hass, entry, "unit_rate") == "unknown"
    assert _state(hass, entry, "standing_charge") == "unknown"


async def test_dynamic_tariff_without_windows(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A dynamic tariff with no published windows has unknown window sensors."""
    entry = await _setup(
        hass, aioclient_mock, tariff_type=TARIFF_TYPE_DYNAMIC
    )

    for suffix in (
        "unit_rate",
        "standing_charge",
        "current_window_price",
        "next_window_price",
        "cheapest_window_today",
        "current_window_end",
    ):
        assert _state(hass, entry, suffix) == "unknown", suffix
