"""Multi-supply tests: one property entry holding gas, electricity and export."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from typing import Any, cast

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ti_tariffs import TiTariffsConfigEntry, async_migrate_entry
from custom_components.ti_tariffs.api import Tariff, TiTariffClient, parse_tariff
from custom_components.ti_tariffs.const import (
    CONF_SUPPLIES,
    DOMAIN,
    ENERGY_FLOW_EXPORT,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
    UPDATE_INTERVAL_DYNAMIC,
    UPDATE_INTERVAL_STATIC,
    build_supply,
    entry_supplies,
    supply_key,
    supply_label,
    supply_slug,
    supply_unique_id,
)
from custom_components.ti_tariffs.coordinator import TiTariffCoordinator
from tests.helpers import (
    SUPPLIER_URL,
    entry_data,
    entry_unique_id,
    load_fixture,
    mock_tariff_detail,
    property_entry_data,
    supply_data,
    tariff_detail_url,
)


def _registry_entry(hass: HomeAssistant, entry: MockConfigEntry, unique_suffix: str) -> er.RegistryEntry:
    """Return one registry entry by its supply-and-role unique-id suffix."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{unique_suffix}")
    assert entity_id is not None
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    return registry_entry


async def _setup_property(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    supplies: list[dict[str, Any]],
    payloads: dict[str, Any],
    *,
    entry_id: str = "entry_multi",
) -> MockConfigEntry:
    """Set up one property entry holding the given supplies."""
    for tariff_id, payload in payloads.items():
        mock_tariff_detail(aioclient_mock, tariff_id, payload=payload)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="NR1 1AA \u2014 Sample Supplier - BGAS",
        data=property_entry_data(supplies=supplies),
        unique_id="NR11AA",
        entry_id=entry_id,
        version=2,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def test_supply_key_slug_and_label_helpers() -> None:
    """Supply keys are fuel/flow pairs with readable slugs and labels."""
    assert supply_key(supply_data(fuel_type=FUEL_GAS)) == (FUEL_GAS, ENERGY_FLOW_IMPORT)
    assert supply_slug((FUEL_ELECTRICITY, ENERGY_FLOW_EXPORT)) == "electricity_export"
    assert supply_label((FUEL_GAS, ENERGY_FLOW_IMPORT)) == "Gas import"
    assert supply_unique_id("entry", (FUEL_GAS, ENERGY_FLOW_IMPORT), "unit_rate") == "entry_gas_import_unit_rate"
    assert supply_label(("X", "Z")) == "X z"


async def test_gas_and_electricity_same_tariff_name_one_entry(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory) -> None:
    """Gas and electricity supplies sharing a tariff name stay distinct.

    The dummy supplier publishes both fuels as "EV Power Jun27 v1"; in one
    entry the entities must be fuel-labelled with distinct unique ids and
    entity ids, and no automatic numeric suffix.
    """
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    supplies = [
        supply_data(tariff_id="12704_A_DD_E", tariff_name="EV Power Jun27 v1", fuel_type=FUEL_ELECTRICITY),
        supply_data(tariff_id="12704_A_DD_G", tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS),
    ]
    entry = await _setup_property(hass, aioclient_mock, supplies, {"12704_A_DD_E": load_fixture("tariff_ev.json"), "12704_A_DD_G": load_fixture("tariff_gas.json")})

    expected = {
        "electricity_import_unit_rate": ("Electricity unit rate", "unit_rate_electricity", "sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate"),
        "electricity_import_standing_charge": ("Electricity standing charge", "standing_charge_electricity", "sensor.nr1_1aa_sample_supplier_bgas_electricity_standing_charge"),
        "gas_import_unit_rate": ("Gas unit rate", "unit_rate_gas", "sensor.nr1_1aa_sample_supplier_bgas_gas_unit_rate"),
        "gas_import_standing_charge": ("Gas standing charge", "standing_charge_gas", "sensor.nr1_1aa_sample_supplier_bgas_gas_standing_charge"),
    }
    device_ids: set[str] = set()
    for suffix, (name, translation_key, entity_id) in expected.items():
        registry_entry = _registry_entry(hass, entry, suffix)
        assert registry_entry.original_name == name
        assert registry_entry.translation_key == translation_key
        assert registry_entry.unique_id == f"{entry.entry_id}_{suffix}"
        assert registry_entry.entity_id == entity_id
        assert not registry_entry.entity_id.endswith("_2")
        assert registry_entry.device_id is not None
        device_ids.add(registry_entry.device_id)
    # One device holds both fuels.
    assert len(device_ids) == 1
    device = dr.async_get(hass).async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
    assert device is not None
    assert device.name == "NR1 1AA \u2014 Sample Supplier - BGAS"
    assert device.manufacturer == "Sample Supplier - BGAS"
    assert device.model == "EV Power Jun27 v1"
    assert device.serial_number == "12704_A_DD_E, 12704_A_DD_G"
    assert device.configuration_url == SUPPLIER_URL

    electricity = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate")
    gas = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_gas_unit_rate")
    assert electricity is not None and float(electricity.state) == pytest.approx(0.3182235, abs=5e-6)
    assert gas is not None and float(gas.state) == pytest.approx(0.0699195, abs=5e-6)


async def test_mixed_static_gas_and_dynamic_electricity(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory) -> None:
    """Dynamic extras are created only for the dynamic supply; polling is hourly."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 7, 31, 1, 10, tzinfo=UTC))
    supplies = [
        supply_data(tariff_id="12704_A_DD_G", tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS),
        supply_data(tariff_id="13337_A_DD_E-2026-07-31T00:00:00Z", tariff_name="Dynamic Test v1", tariff_type=TARIFF_TYPE_DYNAMIC),
    ]
    entry = await _setup_property(hass, aioclient_mock, supplies, {"12704_A_DD_G": load_fixture("tariff_gas.json"), "13337_A_DD_E-2026-07-31T00:00:00Z": load_fixture("tariff_dynamic.json")})

    coordinator = cast(TiTariffCoordinator, entry.runtime_data)
    assert coordinator.update_interval == UPDATE_INTERVAL_DYNAMIC
    assert coordinator.tariff_for((FUEL_GAS, ENERGY_FLOW_IMPORT)) is not None
    assert coordinator.tariff_for((FUEL_ELECTRICITY, ENERGY_FLOW_IMPORT)) is not None

    for suffix in ("current_window_price", "next_window_price", "cheapest_window_today", "current_window_end"):
        dynamic = _registry_entry(hass, entry, f"electricity_import_{suffix}")
        assert dynamic.translation_key is not None and dynamic.translation_key.endswith("_electricity")
        assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_gas_import_{suffix}") is None
    _registry_entry(hass, entry, "gas_import_unit_rate")
    _registry_entry(hass, entry, "gas_import_standing_charge")
    count = sum(1 for item in er.async_get(hass).entities.values() if item.config_entry_id == entry.entry_id and item.domain == "sensor")
    assert count == 8
    # Only the static gas supply gets a price-change event entity.
    assert er.async_get(hass).async_get_entity_id("event", DOMAIN, f"{entry.entry_id}_gas_import_price_change") is not None
    assert er.async_get(hass).async_get_entity_id("event", DOMAIN, f"{entry.entry_id}_electricity_import_price_change") is None

    dynamic_unit = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate")
    gas_unit = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_gas_unit_rate")
    assert dynamic_unit is not None and float(dynamic_unit.state) == pytest.approx(0.68399, abs=0.0001)
    assert gas_unit is not None and float(gas_unit.state) == pytest.approx(0.0699195, abs=5e-6)


async def test_export_supply_and_no_gas_export(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """An export supply yields the export unit rate; gas export cannot exist."""
    supplies = [
        supply_data(tariff_id="12750_A_DD_E", tariff_name="Longer Fix May28 v2"),
        supply_data(tariff_id="33350_A_DD_E", tariff_name="Export Tariff Dummy", energy_flow=ENERGY_FLOW_EXPORT),
    ]
    entry = await _setup_property(hass, aioclient_mock, supplies, {"12750_A_DD_E": load_fixture("tariff_single.json"), "33350_A_DD_E": load_fixture("tariff_export.json")})

    export = _registry_entry(hass, entry, "electricity_export_unit_rate")
    assert export.original_name == "Electricity export unit rate"
    assert export.translation_key == "export_unit_rate_electricity"
    assert export.entity_id == "sensor.nr1_1aa_sample_supplier_bgas_electricity_export_unit_rate"
    assert not export.entity_id.endswith("_2")
    import_entry = _registry_entry(hass, entry, "electricity_import_unit_rate")
    assert import_entry.original_name == "Electricity unit rate"
    export_standing = _registry_entry(hass, entry, "electricity_export_standing_charge")
    assert export_standing.original_name == "Electricity export standing charge"
    assert export_standing.entity_id == "sensor.nr1_1aa_sample_supplier_bgas_electricity_export_standing_charge"
    _registry_entry(hass, entry, "electricity_import_standing_charge")
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_gas_import_unit_rate") is None
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_gas_export_unit_rate") is None

    state = hass.states.get(export.entity_id)
    assert state is not None and float(state.state) == pytest.approx(0.1575, abs=5e-6)
    assert state.attributes["energy_flow"] == "E"

    with pytest.raises(ValueError, match="Gas export"):
        build_supply(
            fuel_type=FUEL_GAS,
            energy_flow=ENERGY_FLOW_EXPORT,
            mpid="BGAS",
            supplier_name="Sample Supplier - BGAS",
            supplier_url=SUPPLIER_URL,
            tariff_id="gas-export",
            tariff_name="Gas export",
            payment_method="direct_debit",
            tariff_type=TARIFF_TYPE_STATIC,
        )
    gas_export = supply_data(fuel_type=FUEL_GAS, energy_flow=ENERGY_FLOW_EXPORT)
    assert entry_supplies(property_entry_data(supplies=[gas_export, supplies[0]])) == [supplies[0]]


async def test_one_supply_fails_while_other_stays_live(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """A failing gas supply goes unavailable without touching electricity."""
    supplies = [
        supply_data(tariff_id="12750_A_DD_E", tariff_name="Longer Fix May28 v2"),
        supply_data(tariff_id="12704_A_DD_G", tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS),
    ]
    entry = await _setup_property(hass, aioclient_mock, supplies, {"12750_A_DD_E": load_fixture("tariff_single.json"), "12704_A_DD_G": load_fixture("tariff_gas.json")})
    coordinator = cast(TiTariffCoordinator, entry.runtime_data)
    electric_id = "sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate"
    gas_id = "sensor.nr1_1aa_sample_supplier_bgas_gas_unit_rate"
    electric_before = hass.states.get(electric_id)
    gas_before = hass.states.get(gas_id)
    assert electric_before is not None and electric_before.state == "0.25788"
    assert gas_before is not None and gas_before.state != "unavailable"

    aioclient_mock.clear_requests()
    mock_tariff_detail(aioclient_mock, "12750_A_DD_E", payload=load_fixture("tariff_single.json"))
    aioclient_mock.get(tariff_detail_url("12704_A_DD_G"), status=500)
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    electric = hass.states.get(electric_id)
    gas = hass.states.get(gas_id)
    assert electric is not None and electric.state == "0.25788"
    assert gas is not None and gas.state == "unavailable"
    assert coordinator.is_supply_available((FUEL_ELECTRICITY, ENERGY_FLOW_IMPORT))
    assert not coordinator.is_supply_available((FUEL_GAS, ENERGY_FLOW_IMPORT))
    assert coordinator.tariff_for((FUEL_GAS, ENERGY_FLOW_IMPORT)) is None
    assert coordinator.tariff_for((FUEL_ELECTRICITY, ENERGY_FLOW_IMPORT)) is not None

    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"{entry.entry_id}_gas_import_supplier_unreachable")
    assert issue is not None
    assert (issue.translation_placeholders or {}).get("supply") == "Gas import"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{entry.entry_id}_electricity_import_supplier_unreachable") is None

    aioclient_mock.clear_requests()
    mock_tariff_detail(aioclient_mock, "12750_A_DD_E", payload=load_fixture("tariff_single.json"))
    mock_tariff_detail(aioclient_mock, "12704_A_DD_G", payload=load_fixture("tariff_gas.json"))
    await coordinator.async_refresh()
    await hass.async_block_till_done()

    gas = hass.states.get(gas_id)
    assert gas is not None and float(gas.state) == pytest.approx(0.0699195, abs=5e-6)
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{entry.entry_id}_gas_import_supplier_unreachable") is None
    assert coordinator.is_supply_available((FUEL_GAS, ENERGY_FLOW_IMPORT))


async def test_legacy_flat_entry_produces_its_entities(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """A v0.1.1 flat single-fuel entry migrates and keeps its entities."""
    entry = MockConfigEntry(domain=DOMAIN, title="NR1 1AA Sample Supplier - BGAS Longer Fix May28 v2", data=entry_data(), unique_id=entry_unique_id(), entry_id="entry_legacy", version=1)
    entry.add_to_hass(hass)
    assert await async_migrate_entry(hass, entry) is True
    assert entry.data[CONF_SUPPLIES] == [supply_data()]
    mock_tariff_detail(aioclient_mock, payload=load_fixture("tariff_single.json"))
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    unit = _registry_entry(hass, entry, "electricity_import_unit_rate")
    assert unit.original_name == "Electricity unit rate"
    assert unit.entity_id == "sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate"
    standing = _registry_entry(hass, entry, "electricity_import_standing_charge")
    assert standing.original_name == "Electricity standing charge"
    state = hass.states.get(unit.entity_id)
    assert state is not None and state.state == "0.25788"
    assert er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_electricity_import_current_window_price") is None


class _FakeClient:
    """Client returning canned tariffs by tariff id, for coordinator tests."""

    def __init__(self, tariffs: dict[str, Tariff]) -> None:
        self._tariffs = tariffs

    async def async_get_tariff(self, endpoint_url: str, mpid: str, tariff_id: str) -> Tariff:
        return self._tariffs[tariff_id]


def _direct_coordinator(hass: HomeAssistant, supplies: list[dict[str, Any]], client: _FakeClient) -> TiTariffCoordinator:
    """Build a coordinator over a property entry without setting it up."""
    entry = MockConfigEntry(domain=DOMAIN, title="Direct", data=property_entry_data(supplies=supplies), entry_id="entry_direct", version=2)
    return TiTariffCoordinator(hass, cast(TiTariffsConfigEntry, entry), cast(TiTariffClient, client))


async def test_coordinator_interval_static_only_vs_any_dynamic(hass: HomeAssistant) -> None:
    """Six-hourly for static-only entries, hourly when any supply is dynamic."""
    static_supplies = [supply_data(), supply_data(tariff_id="12704_A_DD_G", fuel_type=FUEL_GAS)]
    static = _direct_coordinator(hass, static_supplies, _FakeClient({}))
    assert static.update_interval == UPDATE_INTERVAL_STATIC

    dynamic_supply = supply_data(tariff_id="13337_A_DD_E-2026-07-31T00:00:00Z", tariff_name="Dynamic Test v1", tariff_type=TARIFF_TYPE_DYNAMIC)
    mixed = _direct_coordinator(hass, [static_supplies[1], dynamic_supply], _FakeClient({}))
    assert mixed.update_interval == UPDATE_INTERVAL_DYNAMIC
    dynamic_only = _direct_coordinator(hass, [dynamic_supply], _FakeClient({}))
    assert dynamic_only.update_interval == UPDATE_INTERVAL_DYNAMIC

    # The interval follows a changed supply mix on the next refresh.
    dynamic_tariff = parse_tariff(dynamic_supply["tariff_id"], load_fixture("tariff_dynamic.json"))
    changing = _direct_coordinator(hass, [supply_data()], _FakeClient({dynamic_supply["tariff_id"]: dynamic_tariff}))
    changing.supplies = [dynamic_supply]
    await changing.async_refresh()
    assert changing.update_interval == UPDATE_INTERVAL_DYNAMIC
    fetched = changing.tariff_for((FUEL_ELECTRICITY, ENERGY_FLOW_IMPORT))
    assert fetched is not None and fetched.tariff_id == dynamic_supply["tariff_id"]


async def test_region_mismatch_is_per_supply(hass: HomeAssistant) -> None:
    """A region-mismatched gas tariff fails only the gas supply."""
    electric_tariff = parse_tariff("12750_A_DD_E", load_fixture("tariff_single.json"))
    gas_tariff = replace(parse_tariff("12704_A_DD_G", load_fixture("tariff_gas.json")), gsp_group_id="_B")
    supplies = [supply_data(), supply_data(tariff_id="12704_A_DD_G", tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS)]
    coordinator = _direct_coordinator(hass, supplies, _FakeClient({"12750_A_DD_E": electric_tariff, "12704_A_DD_G": gas_tariff}))
    entry_id = coordinator.config_entry.entry_id

    await coordinator.async_refresh()

    assert set(coordinator.data or {}) == {(FUEL_ELECTRICITY, ENERGY_FLOW_IMPORT)}
    assert coordinator.is_supply_available((FUEL_ELECTRICITY, ENERGY_FLOW_IMPORT))
    assert not coordinator.is_supply_available((FUEL_GAS, ENERGY_FLOW_IMPORT))
    issue = ir.async_get(hass).async_get_issue(DOMAIN, f"{entry_id}_gas_import_region_mismatch")
    assert issue is not None
    assert (issue.translation_placeholders or {}).get("supply") == "Gas import"
    assert ir.async_get(hass).async_get_issue(DOMAIN, f"{entry_id}_electricity_import_region_mismatch") is None
