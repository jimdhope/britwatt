"""Tests for the unit rate sensor and its Energy Dashboard wiring."""

from __future__ import annotations

import logging
from datetime import UTC, datetime

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.const import DOMAIN
from tests.helpers import (
    entry_data,
    entry_unique_id,
    load_fixture,
    mock_tariff_detail,
    tariff_detail_url,
)


async def _setup_entry(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    *,
    tariff_id: str = "12750_A_DD_E",
    fixture: str = "tariff_single.json",
    entry_id: str = "entry_test",
) -> tuple[MockConfigEntry, str]:
    """Add a config entry and return it with the sensor entity id."""
    mock_tariff_detail(
        aioclient_mock,
        tariff_id,
        payload=load_fixture(fixture),
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="NR1 1AA Sample Supplier - BGAS",
        data=entry_data(tariff_id=tariff_id),
        unique_id=entry_unique_id(tariff_id),
        entry_id=entry_id,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_electricity_import_unit_rate"
    )
    assert entity_id is not None
    return entry, entity_id


async def test_sensor_state_includes_vat(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The state is the ex-VAT unit price plus the default 5% VAT."""
    _, entity_id = await _setup_entry(hass, aioclient_mock)

    state = hass.states.get(entity_id)

    assert state is not None
    assert state.state == "0.25788"  # 0.24560 * 1.05
    assert state.attributes["unit_of_measurement"] == "GBP/kWh"
    assert state.attributes["device_class"] == "monetary"
    # No state class: MONETARY only permits TOTAL in Home Assistant 2026.10,
    # and a unit price is not an accumulating amount.
    assert "state_class" not in state.attributes
    assert state.attributes["price_ex_vat"] == pytest.approx(0.24560)
    assert state.attributes["vat_rate"] == 0.05
    assert state.attributes["tariff_id"] == "12750_A_DD_E"
    assert state.attributes["tariff_name"] == "Longer Fix May28 v2"
    assert state.attributes["supplier"] == "Sample Supplier - BGAS"
    assert state.attributes["region"] == "Eastern"
    assert state.attributes["fuel_type"] == "electricity"
    assert state.attributes["percentage_green"] is None


async def test_entity_and_device_registry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The entity has a unique id and has_entity_name; the device is complete."""
    entry, entity_id = await _setup_entry(hass, aioclient_mock)

    entity_entry = er.async_get(hass).async_get(entity_id)
    assert entity_entry is not None
    assert entity_entry.unique_id == "entry_test_electricity_import_unit_rate"
    assert entity_entry.has_entity_name
    assert entity_entry.device_id is not None
    assert entity_entry.original_name == "Electricity unit rate"
    assert entity_entry.translation_key == "unit_rate_electricity"
    assert entity_entry.entity_id == (
        "sensor.nr1_1aa_sample_supplier_bgas_electricity_"
        "unit_rate"
    )

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    assert device is not None
    assert device.name == "NR1 1AA \u2014 Sample Supplier - BGAS"
    assert device.manufacturer == "Sample Supplier - BGAS"
    assert device.model == "Longer Fix May28 v2"
    assert device.serial_number == "12750_A_DD_E"
    assert device.entry_type is dr.DeviceEntryType.SERVICE
    assert device.configuration_url == (
        "https://api-test.retailenergycode.co.uk/sample-supplier"
    )


async def test_sensor_follows_time_of_use_bands(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A two-rate static tariff reports the band that is active now."""
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2026, 12, 9, 2, 30, tzinfo=UTC))
    entry, entity_id = await _setup_entry(
        hass,
        aioclient_mock,
        tariff_id="12704_A_DD_E",
        fixture="tariff_ev.json",
    )

    state = hass.states.get(entity_id)
    assert state is not None
    assert float(state.state) == pytest.approx(0.0899955, abs=5e-6)
    assert state.attributes["rate_window"] == "00:00-04:59"
    assert state.attributes["rate_type_of_use"] == "EV"

    freezer.move_to(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state is not None
    assert float(state.state) == pytest.approx(0.3182235, abs=5e-6)
    assert state.attributes["rate_window"] == "05:00-23:59"


async def test_time_of_use_boundary_updates_without_polling(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """The scheduled boundary callback re-prices the sensor, not just the poll."""
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2026, 12, 9, 4, 59, 0, tzinfo=UTC))
    _, entity_id = await _setup_entry(
        hass,
        aioclient_mock,
        tariff_id="12704_A_DD_E",
        fixture="tariff_ev.json",
    )

    state = hass.states.get(entity_id)
    assert state is not None
    assert float(state.state) == pytest.approx(0.0899955, abs=5e-6)
    assert aioclient_mock.call_count == 1  # the detail fetch only

    # Cross the 05:00 boundary without a coordinator refresh.
    boundary = datetime(2026, 12, 9, 5, 0, 1, tzinfo=UTC)
    freezer.move_to(boundary)
    async_fire_time_changed(hass, boundary)
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state is not None
    assert float(state.state) == pytest.approx(0.3182235, abs=5e-6)
    assert state.attributes["rate_window"] == "05:00-23:59"
    assert aioclient_mock.call_count == 1


async def test_entity_goes_unavailable_and_recovers(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """The sensor is unavailable when the supplier endpoint cannot be reached."""
    entry, entity_id = await _setup_entry(hass, aioclient_mock)
    detail_url = tariff_detail_url("12750_A_DD_E")

    aioclient_mock.clear_requests()
    aioclient_mock.get(detail_url, status=500)

    with caplog.at_level(logging.ERROR, logger="custom_components.ti_tariffs"):
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "unavailable"

    # One log line on loss only, not one per poll.
    failures = [
        record.getMessage()
        for record in caplog.records
        if "Error fetching" in record.getMessage()
    ]
    assert len(failures) == 1
    assert "TI 500" in failures[0] or "Unexpected status 500" in failures[0]

    with caplog.at_level(logging.INFO, logger="homeassistant.helpers.update_coordinator"):
        aioclient_mock.clear_requests()
        mock_tariff_detail(aioclient_mock)
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "0.25788"
    assert any(
        "recovered" in record.getMessage() for record in caplog.records
    )


async def test_withdrawn_tariff_makes_entity_unavailable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A 404 for the tariff (withdrawn) fails the update cleanly."""
    entry, entity_id = await _setup_entry(hass, aioclient_mock)

    aioclient_mock.clear_requests()
    aioclient_mock.get(tariff_detail_url("12750_A_DD_E"), status=404)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "unavailable"
    assert entry.runtime_data.last_exception is not None
    assert "no longer published" in str(entry.runtime_data.last_exception)


async def test_price_entity_passes_energy_dashboard_validation(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The sensor passes Home Assistant's own Energy Dashboard price check."""
    _, entity_id = await _setup_entry(hass, aioclient_mock)

    # Energy dashboard internals, pinned to the Home Assistant version in
    # requirements_test.txt. The check is numeric state + unit ending /kWh.
    from homeassistant.components.energy.validate import (  # noqa: PLC0415
        ENERGY_PRICE_UNITS,
        ENERGY_PRICE_UNIT_ERROR,
        ValidationIssues,
        _async_validate_price_entity,
    )

    issues = ValidationIssues()
    _async_validate_price_entity(
        hass, entity_id, issues, ENERGY_PRICE_UNITS, ENERGY_PRICE_UNIT_ERROR
    )

    assert issues.issues == {}
