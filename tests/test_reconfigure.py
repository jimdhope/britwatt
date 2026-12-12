"""Per-supply reconfigure tests: add, remove and change supplies on an entry."""

from __future__ import annotations

from datetime import UTC, datetime
from collections.abc import Sequence
from typing import Any, cast

import aiohttp
import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ti_tariffs import async_migrate_entry
from custom_components.ti_tariffs.const import (
    CONF_CHANGE_SUPPLIES,
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_POSTCODE,
    CONF_SUPPLIER_NAME,
    CONF_SUPPLIER_URL,
    CONF_SUPPLIES,
    CONF_TARIFF_ID,
    CONF_TARIFF_NAME,
    CONF_VAT_RATE,
    DOMAIN,
    ENERGY_FLOW_EXPORT,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
    UPDATE_INTERVAL_DYNAMIC,
    UPDATE_INTERVAL_STATIC,
    entry_title,
)
from custom_components.ti_tariffs.api import (
    Tariff,
    TariffNotFoundError,
    TiApiConnectionError,
    TiTariffClient,
    parse_tariff,
)
from custom_components.ti_tariffs.coordinator import TiTariffCoordinator
from tests.helpers import (
    MPID,
    REGISTER_SUPPLIERS_URL,
    OTHER_MPID,
    entry_data,
    entry_unique_id,
    load_fixture,
    mock_register,
    mock_tariff_detail,
    mock_tariff_list,
    property_entry_data,
    supply_data,
    tariff_detail_url,
)

ELEC_TARIFF = "12750_A_DD_E"
ELEC_EV_TARIFF = "12704_A_DD_E"
GAS_TARIFF = "12704_A_DD_G"
EXPORT_TARIFF = "33350_A_DD_E"
DYNAMIC_TARIFF = "13337_A_DD_E-2026-07-31T00:00:00Z"


def _mock_flow_apis(aioclient_mock: AiohttpClientMocker) -> None:
    """Mock the register and tariff lists the reconfigure flow reads."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock, fuel_type=FUEL_GAS)
    mock_tariff_list(aioclient_mock)
    mock_tariff_list(aioclient_mock, energy_flow=ENERGY_FLOW_EXPORT)


async def _setup_entry(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    supplies: list[dict[str, Any]],
    payloads: dict[str, Any],
    *,
    entry_id: str = "entry_reconfigure",
) -> MockConfigEntry:
    """Set up one loaded v2 property entry holding the given supplies."""
    for tariff_id, payload in payloads.items():
        mock_tariff_detail(aioclient_mock, tariff_id, payload=payload)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=entry_title("NR1 1AA", supplies),
        data=property_entry_data(supplies=supplies),
        unique_id="NR11AA",
        entry_id=entry_id,
        version=2,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entity_id(hass: HomeAssistant, entry: MockConfigEntry, suffix: str) -> str:
    """Return the entity id registered for one supply-and-role suffix."""
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_{suffix}"
    )
    assert entity_id is not None
    return entity_id


def _entry_entity_count(hass: HomeAssistant, entry: MockConfigEntry) -> int:
    """Return how many registry sensors belong to one config entry.

    Static supplies also get one price-change event entity each; those are
    counted separately by _entry_event_count.
    """
    return sum(
        1
        for item in er.async_get(hass).entities.values()
        if item.config_entry_id == entry.entry_id and item.domain == "sensor"
    )


def _entry_event_count(hass: HomeAssistant, entry: MockConfigEntry) -> int:
    """Return how many price-change event entities belong to one entry."""
    return sum(
        1
        for item in er.async_get(hass).entities.values()
        if item.config_entry_id == entry.entry_id and item.domain == "event"
    )


async def _drive_reconfigure(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    *,
    ticked: Sequence[str],
    picks: Sequence[tuple[str, str]],
    existing: Sequence[str] = (),
    change: Sequence[str] = (),
) -> ConfigFlowResult:
    """Drive a reconfigure flow: postcode, region, supplies, change, picks.

    ``existing`` names the supplies the entry already holds and ``change``
    the kept supplies to re-pick on the change step. When a ticked supply
    is already held, the flow shows the change step before any picks.
    """
    _mock_flow_apis(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )
    assert result["step_id"] == "region"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    assert result["step_id"] == "supplies"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: list(ticked)}
    )
    if set(ticked) & set(existing):
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "change_supplies"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_CHANGE_SUPPLIES: list(change)}
        )
    for mpid, tariff_id in picks:
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "supplier"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_MPID: mpid}
        )
        assert result["step_id"] == "tariff"
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_TARIFF_ID: tariff_id}
        )
    await hass.async_block_till_done()
    return result


async def test_add_supply_to_migrated_entry_via_reconfigure(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A migrated v0.1.1 single-supply entry gains a gas supply by reconfigure."""
    mock_tariff_detail(
        aioclient_mock, ELEC_TARIFF, payload=load_fixture("tariff_single.json")
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="NR1 1AA Sample Supplier - BGAS Longer Fix May28 v2",
        data=entry_data(),
        unique_id=entry_unique_id(),
        entry_id="entry_migrated",
        version=1,
    )
    entry.add_to_hass(hass)
    assert await async_migrate_entry(hass, entry) is True
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    electricity_entity_id = _entity_id(hass, entry, "electricity_import_unit_rate")
    assert _entry_entity_count(hass, entry) == 2

    mock_tariff_detail(
        aioclient_mock, GAS_TARIFF, payload=load_fixture("tariff_gas.json")
    )
    result = await _drive_reconfigure(
        hass,
        aioclient_mock,
        entry,
        ticked=["electricity_import", "gas"],
        picks=[(MPID, GAS_TARIFF)],
        existing=["electricity_import"],
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    # The flat single-supply shape is replaced by the supplies shape.
    assert set(entry.data) == {CONF_POSTCODE, CONF_GSP_GROUP, CONF_SUPPLIES}
    expected_supplies = [
        supply_data(
            tariff_id=GAS_TARIFF, tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS
        ),
        supply_data(),
    ]
    assert entry.data[CONF_SUPPLIES] == expected_supplies
    assert entry.title == entry_title("NR1 1AA", expected_supplies)
    # The pre-existing supply keeps its entity id; the new one appears.
    assert _entity_id(hass, entry, "electricity_import_unit_rate") == electricity_entity_id
    assert _entity_id(hass, entry, "gas_import_unit_rate") == (
        "sensor.nr1_1aa_sample_supplier_bgas_gas_unit_rate"
    )
    assert _entry_entity_count(hass, entry) == 4
    # Both supplies are static, so each has a price-change event entity.
    assert _entry_event_count(hass, entry) == 2
    gas_state = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_gas_unit_rate")
    assert gas_state is not None
    assert float(gas_state.state) == pytest.approx(0.0699195, abs=5e-6)


async def test_remove_supply_removes_entities_interval_and_issue(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Removing the dynamic electricity supply drops its entities and issue.

    Polling falls back to six-hourly, following the remaining static gas.
    """
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 7, 31, 1, 10, tzinfo=UTC))
    supplies = [
        supply_data(
            tariff_id=GAS_TARIFF, tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS
        ),
        supply_data(
            tariff_id=DYNAMIC_TARIFF,
            tariff_name="Dynamic Test v1",
            tariff_type=TARIFF_TYPE_DYNAMIC,
        ),
    ]
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        supplies,
        {GAS_TARIFF: load_fixture("tariff_gas.json"), DYNAMIC_TARIFF: load_fixture("tariff_dynamic.json")},
    )
    coordinator = entry.runtime_data
    assert isinstance(coordinator, TiTariffCoordinator)
    assert coordinator.update_interval == UPDATE_INTERVAL_DYNAMIC
    gas_entity_id = _entity_id(hass, entry, "gas_import_unit_rate")
    electricity_entity_id = "sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate"
    assert hass.states.get(electricity_entity_id) is not None

    # Give the electricity supply an open repair issue before removing it.
    aioclient_mock.clear_requests()
    mock_tariff_detail(aioclient_mock, GAS_TARIFF, payload=load_fixture("tariff_gas.json"))
    aioclient_mock.get(tariff_detail_url(DYNAMIC_TARIFF), status=500)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    issue_id = f"{entry.entry_id}_electricity_import_supplier_unreachable"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert (issue.translation_placeholders or {}).get("supply") == "Electricity import"

    mock_tariff_detail(aioclient_mock, GAS_TARIFF, payload=load_fixture("tariff_gas.json"))
    result = await _drive_reconfigure(
        hass,
        aioclient_mock,
        entry,
        ticked=["gas"],
        picks=[],
        existing=["gas", "electricity_import"],
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert [s[CONF_TARIFF_ID] for s in entry.data[CONF_SUPPLIES]] == [GAS_TARIFF]
    new_coordinator = entry.runtime_data
    assert isinstance(new_coordinator, TiTariffCoordinator)
    assert new_coordinator.update_interval == UPDATE_INTERVAL_STATIC
    # Removed supply: entities and registry entries are gone, issue deleted.
    assert hass.states.get(electricity_entity_id) is None
    assert er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_electricity_import_unit_rate"
    ) is None
    assert er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.entry_id}_electricity_import_current_window_price"
    ) is None
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None
    # Remaining supply keeps its entity id.
    assert _entity_id(hass, entry, "gas_import_unit_rate") == gas_entity_id
    assert _entry_entity_count(hass, entry) == 2
    # The static gas supply keeps its price-change event entity.
    assert _entry_event_count(hass, entry) == 1


async def test_change_supply_supplier_and_tariff_keeps_entity_ids(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Changing supplier and tariff rebuilds the title, keeps entity ids.

    The withdrawn-tariff issue for the old tariff is cleared and no fresh
    issue is raised for the healthy new supply.
    """
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        [supply_data()],
        {ELEC_TARIFF: load_fixture("tariff_single.json")},
    )
    unit_entity_id = _entity_id(hass, entry, "electricity_import_unit_rate")
    standing_entity_id = _entity_id(hass, entry, "electricity_import_standing_charge")

    aioclient_mock.clear_requests()
    aioclient_mock.get(tariff_detail_url(ELEC_TARIFF), status=404)
    coordinator = entry.runtime_data
    assert isinstance(coordinator, TiTariffCoordinator)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    issue_id = f"{entry.entry_id}_electricity_import_tariff_withdrawn"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None

    mock_tariff_list(aioclient_mock, mpid=OTHER_MPID)
    mock_tariff_detail(
        aioclient_mock, ELEC_EV_TARIFF, payload=load_fixture("tariff_ev.json"), mpid=OTHER_MPID
    )
    result = await _drive_reconfigure(
        hass,
        aioclient_mock,
        entry,
        ticked=["electricity_import"],
        picks=[(OTHER_MPID, ELEC_EV_TARIFF)],
        existing=["electricity_import"],
        change=["electricity_import"],
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    supply = entry.data[CONF_SUPPLIES][0]
    assert supply[CONF_MPID] == OTHER_MPID
    assert supply[CONF_SUPPLIER_NAME] == "Sample Supplier"
    assert supply[CONF_TARIFF_ID] == ELEC_EV_TARIFF
    assert supply[CONF_TARIFF_NAME] == "EV Power Jun27 v1"
    assert entry.title == "NR1 1AA \u2014 Sample Supplier"
    assert _entity_id(hass, entry, "electricity_import_unit_rate") == unit_entity_id
    assert _entity_id(hass, entry, "electricity_import_standing_charge") == standing_entity_id
    state = hass.states.get(unit_entity_id)
    assert state is not None
    assert float(state.state) == pytest.approx(0.3182235, abs=5e-6)
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_change_to_problem_tariff_raises_only_the_fresh_issue(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Re-picking a tariff for the wrong region replaces the stale issue.

    The old unreachable-supplier issue is cleared on reconfigure and the
    reloaded coordinator raises a fresh region-mismatch issue naming the
    supply.
    """
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        [supply_data()],
        {ELEC_TARIFF: load_fixture("tariff_single.json")},
    )
    aioclient_mock.clear_requests()
    aioclient_mock.get(tariff_detail_url(ELEC_TARIFF), status=500)
    coordinator = entry.runtime_data
    assert isinstance(coordinator, TiTariffCoordinator)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    unreachable_id = f"{entry.entry_id}_electricity_import_supplier_unreachable"
    assert ir.async_get(hass).async_get_issue(DOMAIN, unreachable_id) is not None

    wrong_region = load_fixture("tariff_single.json")
    wrong_region["gsp_group_id"] = "_B"
    aioclient_mock.clear_requests()
    mock_tariff_detail(aioclient_mock, ELEC_TARIFF, payload=wrong_region)
    result = await _drive_reconfigure(
        hass,
        aioclient_mock,
        entry,
        ticked=["electricity_import"],
        picks=[(MPID, ELEC_TARIFF)],
        existing=["electricity_import"],
        change=["electricity_import"],
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    registry = ir.async_get(hass)
    fresh = registry.async_get_issue(
        DOMAIN, f"{entry.entry_id}_electricity_import_region_mismatch"
    )
    assert fresh is not None
    assert (fresh.translation_placeholders or {}).get("supply") == "Electricity import"
    assert registry.async_get_issue(DOMAIN, unreachable_id) is None
    assert (
        registry.async_get_issue(
            DOMAIN, f"{entry.entry_id}_electricity_import_tariff_withdrawn"
        )
        is None
    )


async def test_removing_the_last_supply_is_an_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Unticking every supply is rejected and the entry data is untouched."""
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        [supply_data()],
        {ELEC_TARIFF: load_fixture("tariff_single.json")},
    )
    original_data = dict(entry.data)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    flow_id = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_POSTCODE: "NR1 1AA"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    assert result["step_id"] == "supplies"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: []}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplies"
    assert result["errors"] == {"base": "no_supplies_selected"}
    assert entry.data == original_data

    # The flow recovers when a supply is ticked again: keeping it without
    # ticking it for change finishes with the stored supply unchanged.
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "change_supplies"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_CHANGE_SUPPLIES: []}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert entry.data == original_data


async def test_reconfigure_v2_multi_supply_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A v2 entry gains export and changes its electricity tariff in one go."""
    supplies = [
        supply_data(
            tariff_id=GAS_TARIFF, tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS
        ),
        supply_data(),
    ]
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        supplies,
        {
            GAS_TARIFF: load_fixture("tariff_gas.json"),
            ELEC_TARIFF: load_fixture("tariff_single.json"),
        },
    )
    gas_entity_id = _entity_id(hass, entry, "gas_import_unit_rate")
    electricity_entity_id = _entity_id(hass, entry, "electricity_import_unit_rate")

    mock_tariff_detail(aioclient_mock, GAS_TARIFF, payload=load_fixture("tariff_gas.json"))
    mock_tariff_detail(aioclient_mock, ELEC_EV_TARIFF, payload=load_fixture("tariff_ev.json"))
    mock_tariff_detail(aioclient_mock, EXPORT_TARIFF, payload=load_fixture("tariff_export.json"))
    result = await _drive_reconfigure(
        hass,
        aioclient_mock,
        entry,
        ticked=["gas", "electricity_import", "electricity_export"],
        picks=[(MPID, ELEC_EV_TARIFF), (MPID, EXPORT_TARIFF)],
        existing=["gas", "electricity_import"],
        change=["electricity_import"],
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert [s[CONF_TARIFF_ID] for s in entry.data[CONF_SUPPLIES]] == [
        GAS_TARIFF,
        ELEC_EV_TARIFF,
        EXPORT_TARIFF,
    ]
    assert entry.title == "NR1 1AA \u2014 Sample Supplier - BGAS"
    assert _entity_id(hass, entry, "gas_import_unit_rate") == gas_entity_id
    assert _entity_id(hass, entry, "electricity_import_unit_rate") == electricity_entity_id
    assert _entity_id(hass, entry, "electricity_export_unit_rate") == (
        "sensor.nr1_1aa_sample_supplier_bgas_electricity_export_unit_rate"
    )
    assert _entry_entity_count(hass, entry) == 6
    export_state = hass.states.get(
        "sensor.nr1_1aa_sample_supplier_bgas_electricity_export_unit_rate"
    )
    assert export_state is not None
    assert float(export_state.state) == pytest.approx(0.1575, abs=5e-6)


async def test_entry_reloads_cleanly_after_reconfigure(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """After reconfigure the entry unloads and sets up again without duplicates."""
    await hass.config.async_set_time_zone("Europe/London")
    freezer.move_to(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        [supply_data()],
        {ELEC_TARIFF: load_fixture("tariff_single.json")},
    )
    unit_entity_id = _entity_id(hass, entry, "electricity_import_unit_rate")
    mock_tariff_detail(aioclient_mock, ELEC_EV_TARIFF, payload=load_fixture("tariff_ev.json"))
    result = await _drive_reconfigure(
        hass,
        aioclient_mock,
        entry,
        ticked=["electricity_import"],
        picks=[(MPID, ELEC_EV_TARIFF)],
        existing=["electricity_import"],
        change=["electricity_import"],
    )
    assert result["reason"] == "reconfigure_successful"

    assert await hass.config_entries.async_unload(entry.entry_id) is True
    await hass.async_block_till_done()
    assert await hass.config_entries.async_setup(entry.entry_id) is True
    await hass.async_block_till_done()

    assert _entity_id(hass, entry, "electricity_import_unit_rate") == unit_entity_id
    assert not unit_entity_id.endswith("_2")
    assert _entry_entity_count(hass, entry) == 2
    state = hass.states.get(unit_entity_id)
    assert state is not None
    assert float(state.state) == pytest.approx(0.3182235, abs=5e-6)


async def test_reconfigure_to_another_entry_postcode_is_blocked(
    hass: HomeAssistant,
) -> None:
    """Reconfiguring onto a different entry's postcode aborts as a duplicate."""
    first = MockConfigEntry(
        domain=DOMAIN,
        title="First",
        data=property_entry_data(),
        unique_id="NR11AA",
        entry_id="entry_first",
        version=2,
    )
    second = MockConfigEntry(
        domain=DOMAIN,
        title="Second",
        data=property_entry_data(postcode="NR1 2BB"),
        unique_id="NR12BB",
        entry_id="entry_second",
        version=2,
    )
    first.add_to_hass(hass)
    second.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": first.entry_id}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "nr1 2bb"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_diagnostics_redacts_multi_supply_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Diagnostics for gas + import + export leaks no postcode or supplier URL.

    Each fetched tariff is listed per supply, the postcode-shaped entry
    title is scrubbed, and supplier URLs stored on each supply are redacted.
    """
    from custom_components.ti_tariffs.diagnostics import (
        async_get_config_entry_diagnostics,
    )

    supplies = [
        supply_data(
            tariff_id=GAS_TARIFF, tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS
        ),
        supply_data(),
        supply_data(
            tariff_id=EXPORT_TARIFF,
            tariff_name="Export Tariff Dummy",
            energy_flow=ENERGY_FLOW_EXPORT,
        ),
    ]
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        supplies,
        {
            GAS_TARIFF: load_fixture("tariff_gas.json"),
            ELEC_TARIFF: load_fixture("tariff_single.json"),
            EXPORT_TARIFF: load_fixture("tariff_export.json"),
        },
        entry_id="entry_diagnostics",
    )

    diag = await async_get_config_entry_diagnostics(hass, entry)

    assert {item["supply"] for item in diag["tariffs"]} == {
        "gas_import",
        "electricity_import",
        "electricity_export",
    }
    by_supply = {item["supply"]: item for item in diag["tariffs"]}
    assert by_supply["gas_import"]["tariff_id"] == GAS_TARIFF
    assert by_supply["gas_import"]["fuel_type"] == FUEL_GAS
    assert by_supply["electricity_import"]["tariff_id"] == ELEC_TARIFF
    assert by_supply["electricity_export"]["tariff_id"] == EXPORT_TARIFF
    assert by_supply["electricity_export"]["energy_flow"] == ENERGY_FLOW_EXPORT
    assert diag["entry"]["title"] == "**REDACTED** \u2014 Sample Supplier - BGAS"
    assert diag["entry"]["data"][CONF_POSTCODE] == "**REDACTED**"
    for supply in diag["entry"]["data"][CONF_SUPPLIES]:
        assert supply[CONF_SUPPLIER_URL] == "**REDACTED**"
    assert "NR1 1AA" not in str(diag)
    assert "NR11AA" not in str(diag)

    # Error text is scrubbed too once the coordinator has a failure stored.
    aioclient_mock.clear_requests()
    for tariff_id in (GAS_TARIFF, ELEC_TARIFF, EXPORT_TARIFF):
        aioclient_mock.get(tariff_detail_url(tariff_id), status=500)
    coordinator = entry.runtime_data
    assert isinstance(coordinator, TiTariffCoordinator)
    await coordinator.async_refresh()
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["coordinator"]["last_update_success"] is False
    assert diag["coordinator"]["last_exception"] is not None
    assert "NR1 1AA" not in str(diag)
    assert "NR11AA" not in str(diag)


async def test_vat_change_applies_to_every_supply(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Changing VAT in options reprices every supply's entities in place."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 7, 31, 1, 10, tzinfo=UTC))
    supplies = [
        supply_data(
            tariff_id=GAS_TARIFF, tariff_name="EV Power Jun27 v1", fuel_type=FUEL_GAS
        ),
        supply_data(
            tariff_id=DYNAMIC_TARIFF,
            tariff_name="Dynamic Test v1",
            tariff_type=TARIFF_TYPE_DYNAMIC,
        ),
        supply_data(
            tariff_id=EXPORT_TARIFF,
            tariff_name="Export Tariff Dummy",
            energy_flow=ENERGY_FLOW_EXPORT,
        ),
    ]
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        supplies,
        {
            GAS_TARIFF: load_fixture("tariff_gas.json"),
            DYNAMIC_TARIFF: load_fixture("tariff_dynamic.json"),
            EXPORT_TARIFF: load_fixture("tariff_export.json"),
        },
        entry_id="entry_vat",
    )
    price_suffixes = [
        "gas_import_unit_rate",
        "gas_import_standing_charge",
        "electricity_import_unit_rate",
        "electricity_import_standing_charge",
        "electricity_import_current_window_price",
        "electricity_import_next_window_price",
        "electricity_import_cheapest_window_today",
        "electricity_export_unit_rate",
        "electricity_export_standing_charge",
    ]
    entity_ids = {suffix: _entity_id(hass, entry, suffix) for suffix in price_suffixes}
    for entity_id in entity_ids.values():
        assert hass.states.get(entity_id) is not None

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_VAT_RATE: 0.2}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    # Still the same single entry; only its options changed.
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert entry.options[CONF_VAT_RATE] == 0.2
    for suffix, entity_id in entity_ids.items():
        assert _entity_id(hass, entry, suffix) == entity_id
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.attributes["vat_rate"] == 0.2
        ex_vat = state.attributes.get("price_ex_vat")
        if ex_vat is None:
            ex_vat = state.attributes["standing_charge_ex_vat"]
        assert float(state.state) == pytest.approx(float(ex_vat) * 1.2, abs=0.00001)


class _SwitchableClient:
    """Fake tariff client whose failure mode the test switches between refreshes."""

    def __init__(self) -> None:
        self.mode = "withdrawn"
        self._tariff = parse_tariff(ELEC_TARIFF, load_fixture("tariff_single.json"))

    async def async_get_tariff(self, endpoint_url: str, mpid: str, tariff_id: str) -> Tariff:
        if self.mode == "withdrawn":
            raise TariffNotFoundError(f"Not found: {tariff_id}")
        if self.mode == "unreachable":
            raise TiApiConnectionError("supplier down")
        return self._tariff


async def test_coordinator_replaces_stale_issue_and_clears_on_recovery(
    hass: HomeAssistant,
) -> None:
    """A supply keeps at most one open issue, cleared when it recovers."""
    client = _SwitchableClient()
    mock_entry = MockConfigEntry(
        domain=DOMAIN,
        title="Direct",
        data=property_entry_data(supplies=[supply_data()]),
        entry_id="entry_switchable",
        version=2,
    )
    coordinator = TiTariffCoordinator(
        hass, cast(Any, mock_entry), cast(TiTariffClient, client)
    )
    registry = ir.async_get(hass)
    withdrawn_id = "entry_switchable_electricity_import_tariff_withdrawn"
    unreachable_id = "entry_switchable_electricity_import_supplier_unreachable"
    region_id = "entry_switchable_electricity_import_region_mismatch"

    await coordinator.async_refresh()
    issue = registry.async_get_issue(DOMAIN, withdrawn_id)
    assert issue is not None
    assert (issue.translation_placeholders or {}).get("supply") == "Electricity import"
    assert registry.async_get_issue(DOMAIN, unreachable_id) is None

    client.mode = "unreachable"
    await coordinator.async_refresh()
    assert registry.async_get_issue(DOMAIN, unreachable_id) is not None
    assert registry.async_get_issue(DOMAIN, withdrawn_id) is None

    client.mode = "ok"
    await coordinator.async_refresh()
    assert registry.async_get_issue(DOMAIN, unreachable_id) is None
    assert registry.async_get_issue(DOMAIN, withdrawn_id) is None
    assert registry.async_get_issue(DOMAIN, region_id) is None
    assert coordinator.is_supply_available((FUEL_ELECTRICITY, ENERGY_FLOW_IMPORT))


async def test_change_step_register_failure_can_be_retried(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A dead register on the change step errors there and can be retried."""
    entry = await _setup_entry(
        hass,
        aioclient_mock,
        [supply_data()],
        {ELEC_TARIFF: load_fixture("tariff_single.json")},
    )
    mock_tariff_detail(aioclient_mock, GAS_TARIFF, payload=load_fixture("tariff_gas.json"))
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    flow_id = result["flow_id"]
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_POSTCODE: "NR1 1AA"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["gas", "electricity_import"]}
    )
    assert result["step_id"] == "change_supplies"

    aioclient_mock.get(
        REGISTER_SUPPLIERS_URL,
        params={"active": "true"},
        exc=aiohttp.ClientConnectionError("register down"),
    )
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_CHANGE_SUPPLIES: []}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "change_supplies"
    assert result["errors"] == {"base": "cannot_connect"}

    aioclient_mock.clear_requests()
    _mock_flow_apis(aioclient_mock)
    mock_tariff_detail(aioclient_mock, GAS_TARIFF, payload=load_fixture("tariff_gas.json"))
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_CHANGE_SUPPLIES: []}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"
    result = await hass.config_entries.flow.async_configure(flow_id, {CONF_MPID: MPID})
    assert result["step_id"] == "tariff"
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_TARIFF_ID: GAS_TARIFF}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert [s[CONF_TARIFF_ID] for s in entry.data[CONF_SUPPLIES]] == [
        GAS_TARIFF,
        ELEC_TARIFF,
    ]
