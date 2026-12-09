"""Tests for the property entry data model: supplies lists and migration."""

from __future__ import annotations

from typing import Any, cast

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs import async_migrate_entry
from custom_components.ti_tariffs.const import (
    CONF_ENERGY_FLOW,
    CONF_FUEL_TYPE,
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_POSTCODE,
    CONF_SUPPLIES,
    CONF_TARIFF_ID,
    DOMAIN,
    ENERGY_FLOW_EXPORT,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    TARIFF_TYPE_STATIC,
    build_supply,
    entry_supplies,
    entry_title,
)
from custom_components.ti_tariffs.coordinator import TiTariffCoordinator
from tests.helpers import (
    MPID,
    SUPPLIER_URL,
    entry_data,
    entry_unique_id,
    load_fixture,
    mock_tariff_detail,
    property_entry_data,
    supply_data,
)


def test_build_supply_shape() -> None:
    """A supply dict carries exactly the per-supply keys."""
    assert build_supply(
        fuel_type=FUEL_GAS,
        energy_flow=ENERGY_FLOW_IMPORT,
        mpid=MPID,
        supplier_name="Sample Supplier - BGAS",
        supplier_url=SUPPLIER_URL,
        tariff_id="12704_A_DD_G",
        tariff_name="EV Power Jun27 v1",
        payment_method="direct_debit",
        tariff_type=TARIFF_TYPE_STATIC,
    ) == supply_data(
        tariff_id="12704_A_DD_G",
        tariff_name="EV Power Jun27 v1",
        fuel_type=FUEL_GAS,
    )


def test_build_supply_rejects_gas_export() -> None:
    """Gas export does not exist and must not be stored as a supply."""
    with pytest.raises(ValueError, match="Gas export"):
        build_supply(
            fuel_type=FUEL_GAS,
            energy_flow=ENERGY_FLOW_EXPORT,
            mpid=MPID,
            supplier_name="Sample Supplier - BGAS",
            supplier_url=SUPPLIER_URL,
            tariff_id="gas-export",
            tariff_name="Gas export",
            payment_method=None,
            tariff_type=TARIFF_TYPE_STATIC,
        )


def test_entry_supplies_reads_supplies_list() -> None:
    """The current shape is read as stored, ignoring non-dict rows."""
    data = property_entry_data(
        supplies=[supply_data(tariff_id="a"), cast(Any, "junk"), supply_data(tariff_id="b")]
    )
    supplies = entry_supplies(data)
    assert [supply[CONF_TARIFF_ID] for supply in supplies] == ["a", "b"]


def test_entry_supplies_filters_gas_export() -> None:
    """A stored gas-export supply is dropped when the entry is read."""
    gas_export = supply_data(fuel_type=FUEL_GAS, energy_flow=ENERGY_FLOW_EXPORT)
    data = property_entry_data(supplies=[gas_export, supply_data()])
    supplies = entry_supplies(data)
    assert len(supplies) == 1
    assert supplies[0][CONF_FUEL_TYPE] == FUEL_ELECTRICITY


def test_entry_supplies_reads_legacy_flat_data() -> None:
    """Flat v1 data reads as a one-item supplies list."""
    assert entry_supplies(entry_data()) == [supply_data()]


def test_entry_supplies_filters_flat_gas_export() -> None:
    """Flat v1 gas-export data reads as no supplies."""
    data = entry_data(fuel_type=FUEL_GAS, energy_flow=ENERGY_FLOW_EXPORT)
    assert entry_supplies(data) == []


def test_entry_supplies_empty_without_supply_data() -> None:
    """Entry-level data with no supply at all reads as an empty list."""
    assert entry_supplies({CONF_POSTCODE: "NR1 1AA", CONF_GSP_GROUP: "_A"}) == []


def test_entry_title_deduplicates_suppliers() -> None:
    """The title is postcode, em dash, deduplicated supplier names."""
    supplies = [
        supply_data(),
        supply_data(tariff_id="12704_A_DD_G", fuel_type=FUEL_GAS),
        supply_data(mpid="0005", supplier_name="Sample Supplier"),
        {},
    ]
    assert entry_title("YO16 4RS", supplies) == (
        "YO16 4RS \u2014 Sample Supplier - BGAS, Sample Supplier"
    )
    assert entry_title("YO16 4RS", [supply_data()]) == (
        "YO16 4RS \u2014 Sample Supplier - BGAS"
    )


async def test_migration_converts_legacy_entry(hass: HomeAssistant) -> None:
    """A version 1 flat entry migrates to a one-item supplies list."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="NR1 1AA Sample Supplier - BGAS Longer Fix May28 v2",
        data=entry_data(),
        unique_id=entry_unique_id(),
        version=1,
    )
    entry.add_to_hass(hass)

    assert await async_migrate_entry(hass, entry) is True

    assert entry.version == 2
    assert entry.data == {
        CONF_POSTCODE: "NR1 1AA",
        CONF_GSP_GROUP: "_A",
        CONF_SUPPLIES: [supply_data()],
    }


async def test_migration_accepts_current_and_rejects_unknown(
    hass: HomeAssistant,
) -> None:
    """Version 2 entries pass through; unknown versions are refused."""
    current = MockConfigEntry(
        domain=DOMAIN,
        title="Current",
        data=property_entry_data(),
        version=2,
    )
    current.add_to_hass(hass)
    assert await async_migrate_entry(hass, current) is True
    assert current.data == property_entry_data()

    unknown = MockConfigEntry(
        domain=DOMAIN, title="Unknown", data=property_entry_data(), version=99
    )
    unknown.add_to_hass(hass)
    assert await async_migrate_entry(hass, unknown) is False


async def test_legacy_single_fuel_entry_loads_and_produces_entities(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A v1 single-fuel entry loads and produces its entities unchanged."""
    mock_tariff_detail(aioclient_mock, payload=load_fixture("tariff_single.json"))
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="NR1 1AA Sample Supplier - BGAS Longer Fix May28 v2",
        data=entry_data(),
        unique_id=entry_unique_id(),
        version=1,
    )
    entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    state = hass.states.get(
        "sensor.sample_supplier_bgas_longer_fix_may28_v2_electricity_unit_rate"
    )
    assert state is not None
    assert state.state == "0.25788"
    assert entry_supplies(entry.data) == [supply_data()]


async def test_coordinator_reads_unmigrated_flat_entry(
    hass: HomeAssistant,
) -> None:
    """The coordinator works on flat data even if migration never ran."""
    from typing import cast

    from custom_components.ti_tariffs import TiTariffsConfigEntry
    from custom_components.ti_tariffs.api import TiTariffClient

    entry = MockConfigEntry(
        domain=DOMAIN, title="Legacy", data=entry_data(), version=1
    )
    coordinator = TiTariffCoordinator(
        hass,
        cast(TiTariffsConfigEntry, entry),
        cast(TiTariffClient, object()),
    )
    assert coordinator.mpid == MPID
    assert coordinator.supplier_name == "Sample Supplier - BGAS"
    assert coordinator.tariff_id == "12750_A_DD_E"
    assert coordinator.fuel_type == FUEL_ELECTRICITY
    assert coordinator.supplies == [supply_data()]


async def test_coordinator_rejects_entry_without_supplies(
    hass: HomeAssistant,
) -> None:
    """An entry holding no supplies cannot build a coordinator."""
    from typing import cast

    from custom_components.ti_tariffs import TiTariffsConfigEntry
    from custom_components.ti_tariffs.api import TiTariffClient

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Empty",
        data={CONF_POSTCODE: "NR1 1AA", CONF_GSP_GROUP: "_A"},
    )
    with pytest.raises(ValueError, match="holds no supplies"):
        TiTariffCoordinator(
            hass,
            cast(TiTariffsConfigEntry, entry),
            cast(TiTariffClient, object()),
        )
