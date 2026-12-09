"""Fuel labelling tests: entity names carry the fuel; device names do not."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.const import (
    DOMAIN,
    ENERGY_FLOW_EXPORT,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
    fuel_name,
    fuel_slug,
)
from tests.helpers import (
    entry_data,
    entry_unique_id,
    load_fixture,
    mock_tariff_detail,
)


async def _setup_entry(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    *,
    tariff_id: str,
    payload: dict[str, Any],
    fuel_type: str,
    entry_id: str,
    energy_flow: str = ENERGY_FLOW_IMPORT,
    tariff_type: str = TARIFF_TYPE_STATIC,
) -> MockConfigEntry:
    """Set up one tariff entry from a dummy-API payload."""
    mock_tariff_detail(aioclient_mock, tariff_id, payload=payload)
    entry = MockConfigEntry(
        domain=DOMAIN,
        # The same entry title for both fuels here is deliberate: the
        # regression case is entries that look identical apart from fuel.
        title="NR1 1AA Sample Supplier - BGAS EV Power Jun27 v1",
        data=entry_data(
            tariff_id=tariff_id,
            tariff_name=str(payload["name"]),
            fuel_type=fuel_type,
            energy_flow=energy_flow,
            tariff_type=tariff_type,
        ),
        unique_id=entry_unique_id(tariff_id),
        entry_id=entry_id,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _registry_entry(
    hass: HomeAssistant, entry: MockConfigEntry, unique_suffix: str
) -> er.RegistryEntry:
    """Return the registry entry for one of an entry's sensors, by unique id."""
    registry = er.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_{unique_suffix}"
    )
    assert entity_id is not None
    registry_entry = registry.async_get(entity_id)
    assert registry_entry is not None
    return registry_entry


def _device_name(hass: HomeAssistant, entry: MockConfigEntry) -> str:
    """Return the device registry name for one entry."""
    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, entry.entry_id), entry.entry_id
    )
    assert device is not None
    device_name = device.name
    assert device_name is not None
    return device_name


def test_fuel_name_and_slug() -> None:
    """Fuel codes map to display names and translation-key slugs."""
    assert fuel_name(FUEL_ELECTRICITY) == "Electricity"
    assert fuel_name(FUEL_GAS) == "Gas"
    assert fuel_slug(FUEL_ELECTRICITY) == "electricity"
    assert fuel_slug(FUEL_GAS) == "gas"
    # Unknown codes pass through unchanged rather than raising.
    assert fuel_name("X") == "X"
    assert fuel_slug("X") == "x"


async def test_same_tariff_name_gas_and_electricity_are_distinguishable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Gas and electricity tariffs with the same name stay distinguishable.

    The dummy supplier publishes gas and electricity tariffs under the
    identical name "EV Power Jun27 v1"; the entity names and suggested
    entity ids must still tell the fuels apart without any automatic
    numeric suffix. Device names carry no fuel suffix.
    """
    electricity = await _setup_entry(
        hass,
        aioclient_mock,
        tariff_id="12704_A_DD_E",
        payload=load_fixture("tariff_ev.json"),
        fuel_type=FUEL_ELECTRICITY,
        entry_id="entry_fuel_electricity",
    )
    gas = await _setup_entry(
        hass,
        aioclient_mock,
        tariff_id="12704_A_DD_G",
        payload=load_fixture("tariff_gas.json"),
        fuel_type=FUEL_GAS,
        entry_id="entry_fuel_gas",
    )

    # The dummy data really does give both tariffs the same name.
    assert electricity.title == gas.title

    expected: dict[str, dict[str, str]] = {
        "entry_fuel_electricity": {
            "electricity_import_unit_rate": "Electricity unit rate",
            "electricity_import_standing_charge": "Electricity standing charge",
        },
        "entry_fuel_gas": {
            "gas_import_unit_rate": "Gas unit rate",
            "gas_import_standing_charge": "Gas standing charge",
        },
    }
    entries = {
        "entry_fuel_electricity": electricity,
        "entry_fuel_gas": gas,
    }
    entity_ids: set[str] = set()
    for entry_id, names_by_suffix in expected.items():
        for suffix, expected_name in names_by_suffix.items():
            registry_entry = _registry_entry(hass, entries[entry_id], suffix)
            assert registry_entry.original_name == expected_name
            assert registry_entry.has_entity_name
            assert not registry_entry.entity_id.endswith("_2")
            entity_ids.add(registry_entry.entity_id)
    # No two of the four entities share an entity id.
    assert len(entity_ids) == 4

    assert _registry_entry(hass, electricity, "electricity_import_unit_rate").entity_id == (
        "sensor.nr1_1aa_sample_supplier_bgas_electricity_"
        "unit_rate"
    )
    assert _registry_entry(hass, gas, "gas_import_unit_rate").entity_id == (
        "sensor.nr1_1aa_sample_supplier_bgas_gas_unit_rate"
    )
    assert _registry_entry(hass, electricity, "electricity_import_standing_charge").entity_id == (
        "sensor.nr1_1aa_sample_supplier_bgas_electricity_"
        "standing_charge"
    )
    assert _registry_entry(hass, gas, "gas_import_standing_charge").entity_id == (
        "sensor.nr1_1aa_sample_supplier_bgas_gas_standing_charge"
    )

    # One device per property: device names carry no fuel suffix, so the
    # two legacy entries share a device name and are told apart by their
    # entity names.
    assert _device_name(hass, electricity) == "NR1 1AA \u2014 Sample Supplier - BGAS"
    assert _device_name(hass, gas) == _device_name(hass, electricity)


async def test_dynamic_entity_names_carry_fuel_for_both_fuels(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Every dynamic-window entity name carries its fuel, gas included."""
    electricity_payload: dict[str, Any] = load_fixture("tariff_dynamic.json")
    gas_payload: dict[str, Any] = {**electricity_payload, "fuel_type": FUEL_GAS}
    electricity = await _setup_entry(
        hass,
        aioclient_mock,
        tariff_id="13337_A_DD_E-2026-07-31T00:00:00Z",
        payload=electricity_payload,
        fuel_type=FUEL_ELECTRICITY,
        entry_id="entry_dynamic_electricity",
        tariff_type=TARIFF_TYPE_DYNAMIC,
    )
    gas = await _setup_entry(
        hass,
        aioclient_mock,
        tariff_id="13337_A_DD_G-2026-07-31T00:00:00Z",
        payload=gas_payload,
        fuel_type=FUEL_GAS,
        entry_id="entry_dynamic_gas",
        tariff_type=TARIFF_TYPE_DYNAMIC,
    )

    role_labels: dict[str, str] = {
        "unit_rate": "unit rate",
        "standing_charge": "standing charge",
        "current_window_price": "current window price",
        "next_window_price": "next window price",
        "cheapest_window_today": "cheapest window today",
        "current_window_end": "current window end",
    }
    cases: tuple[tuple[MockConfigEntry, str, str], ...] = (
        (electricity, FUEL_ELECTRICITY, "Electricity"),
        (gas, FUEL_GAS, "Gas"),
    )
    entity_ids: set[str] = set()
    for entry, fuel_type, fuel_label in cases:
        for suffix, role_label in role_labels.items():
            unique_suffix = f"{fuel_slug(fuel_type)}_import_{suffix}"
            registry_entry = _registry_entry(hass, entry, unique_suffix)
            assert registry_entry.original_name == f"{fuel_label} {role_label}"
            assert registry_entry.translation_key == f"{suffix}_{fuel_slug(fuel_type)}"
            assert registry_entry.has_entity_name
            assert not registry_entry.entity_id.endswith("_2")
            entity_ids.add(registry_entry.entity_id)
    assert len(entity_ids) == 2 * len(role_labels)


async def test_export_entity_name_carries_electricity(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The export unit rate entity is named for electricity export."""
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        tariff_id="33350_A_DD_E",
        payload=load_fixture("tariff_export.json"),
        fuel_type=FUEL_ELECTRICITY,
        entry_id="entry_export_electricity",
        energy_flow=ENERGY_FLOW_EXPORT,
    )

    registry_entry = _registry_entry(hass, entry, "electricity_export_unit_rate")
    assert registry_entry.original_name == "Electricity export unit rate"
    assert registry_entry.translation_key == "export_unit_rate_electricity"
    assert registry_entry.entity_id == (
        "sensor.nr1_1aa_sample_supplier_bgas_electricity_"
        "export_unit_rate"
    )
    assert _device_name(hass, entry) == "NR1 1AA \u2014 Sample Supplier - BGAS"
