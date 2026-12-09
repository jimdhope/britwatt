"""Integration tests: gas, export, dynamic windows, standing charge, options, reconfigure, diagnostics and repairs."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import issue_registry as ir
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.ti_tariffs.const import (
    CONF_ENERGY_FLOW,
    CONF_FUEL_TYPE,
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_POSTCODE,
    CONF_SUPPLIES,
    CONF_SUPPLIER_NAME,
    CONF_SUPPLIER_URL,
    CONF_TARIFF_ID,
    CONF_TARIFF_NAME,
    CONF_TARIFF_TYPE,
    CONF_VAT_RATE,
    DOMAIN,
    ENERGY_FLOW_EXPORT,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
    build_supply,
)
from tests.helpers import (
    MPID,
    REGISTER_SUPPLIERS_URL,
    SUPPLIER_URL,
    entry_data,
    entry_unique_id,
    load_fixture,
    mock_register,
    mock_tariff_detail,
    mock_tariff_list,
    tariff_detail_url,
)


async def _setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    *,
    tariff_id: str,
    fixture: str,
    fuel_type: str = FUEL_ELECTRICITY,
    energy_flow: str = ENERGY_FLOW_IMPORT,
    tariff_type: str = TARIFF_TYPE_STATIC,
    options: dict[str, float] | None = None,
) -> MockConfigEntry:
    mock_tariff_detail(aioclient_mock, tariff_id, payload=load_fixture(fixture))
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Test",
        data=entry_data(
            tariff_id=tariff_id,
            tariff_name=load_fixture(fixture)["name"],
            fuel_type=fuel_type,
            energy_flow=energy_flow,
            tariff_type=tariff_type,
        ),
        options=options or {},
        unique_id=entry_unique_id(tariff_id),
        entry_id=f"entry_{tariff_id.replace('-', '_')}",
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def test_standing_charge_sensor(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Standing charge is exposed as its own sensor with VAT."""
    await _setup(hass, aioclient_mock, tariff_id="12750_A_DD_E", fixture="tariff_single.json")
    state = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_standing_charge")
    assert state is not None
    # 0.51632 * 1.05 = 0.542136 -> quantized 0.54214
    assert float(state.state) == pytest.approx(0.54214, abs=0.00001)
    assert state.attributes["unit_of_measurement"] == "GBP/day"
    assert state.attributes["device_class"] == "monetary"
    assert state.attributes["standing_charge_ex_vat"] == pytest.approx(0.51632)


async def test_export_tariff_creates_export_unit_rate(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Export tariff exposes export unit rate sensor."""
    await _setup(
        hass,
        aioclient_mock,
        tariff_id="33350_A_DD_E",
        fixture="tariff_export.json",
        energy_flow=ENERGY_FLOW_EXPORT,
    )
    # export sensor uses export translation key/unique id
    state = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_export_unit_rate")
    assert state is not None
    assert float(state.state) == pytest.approx(0.1575, abs=0.00001)  # 0.15 * 1.05
    assert state.attributes["energy_flow"] == "E"
    assert state.attributes["unit_of_measurement"] == "GBP/kWh"


async def test_gas_tariff_sensor(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Gas tariff uses the same unit rate/standing charge sensors."""
    await _setup(
        hass,
        aioclient_mock,
        tariff_id="12704_A_DD_G",
        fixture="tariff_gas.json",
        fuel_type=FUEL_GAS,
    )
    rate = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_gas_unit_rate")
    assert rate is not None
    assert float(rate.state) == pytest.approx(0.0699195, abs=0.00001)  # 0.06659*1.05
    assert rate.attributes["fuel_type"] == "gas"
    standing = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_gas_standing_charge")
    assert standing is not None
    assert float(standing.state) == pytest.approx(0.2581005, abs=0.0001)


async def test_dynamic_tariff_sensors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Dynamic tariffs expose current/next/cheapest/end sensors and follow windows."""
    await hass.config.async_set_time_zone("UTC")
    freezer.move_to(datetime(2026, 7, 31, 1, 10, tzinfo=UTC))  # inside 01:00-01:30 window
    await _setup(
        hass,
        aioclient_mock,
        tariff_id="13337_A_DD_E-2026-07-31T00:00:00Z",
        fixture="tariff_dynamic.json",
        tariff_type=TARIFF_TYPE_DYNAMIC,
    )

    unit = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate")
    assert unit is not None
    # 01:00-01:30 price 0.65142 * 1.05 = 0.683991
    assert float(unit.state) == pytest.approx(0.68399, abs=0.0001)
    assert unit.attributes["tariff_type"] == "dynamic"
    assert unit.attributes["window_end"] == "2026-07-31T01:30:00+00:00"

    nxt = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_next_window_price")
    assert nxt is not None
    # next is 01:30-02:00 0.36236
    assert float(nxt.state) == pytest.approx(0.38048, abs=0.0001)
    assert nxt.attributes["window_start"] == "2026-07-31T01:30:00+00:00"

    cheapest = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_cheapest_window_today")
    assert cheapest is not None
    # cheapest is -0.04720 at 06:00
    assert float(cheapest.state) == pytest.approx(-0.04956, abs=0.0001)
    assert cheapest.attributes["window_start"] == "2026-07-31T06:00:00+00:00"

    current = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_current_window_price")
    assert current is not None
    assert float(current.state) == pytest.approx(0.68399, abs=0.0001)

    end = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_current_window_end")
    assert end is not None
    assert end.state.startswith("2026-07-31T01:30:00")

    # boundary update without polling
    freezer.move_to(datetime(2026, 7, 31, 1, 30, 1, tzinfo=UTC))
    async_fire_time_changed(hass, datetime(2026, 7, 31, 1, 30, 1, tzinfo=UTC))
    await hass.async_block_till_done()
    unit = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate")
    assert unit is not None
    assert float(unit.state) == pytest.approx(0.38048, abs=0.0001)  # 0.36236*1.05


async def test_vat_options_flow(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """VAT can be changed via options without re-adding the entry."""
    entry = await _setup(hass, aioclient_mock, tariff_id="12750_A_DD_E", fixture="tariff_single.json")
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_VAT_RATE: 0.2}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    state = hass.states.get("sensor.nr1_1aa_sample_supplier_bgas_electricity_unit_rate")
    assert state is not None
    # 0.24560 * 1.2 = 0.29472
    assert float(state.state) == pytest.approx(0.29472, abs=0.00001)
    assert state.attributes["vat_rate"] == 0.2


async def test_reconfigure_flow_updates_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Reconfigure updates supplier/tariff selection."""
    # existing entry - set up so HA has a real loaded entry to reload/abort on
    entry = await _setup(
        hass,
        aioclient_mock,
        tariff_id="12750_A_DD_E",
        fixture="tariff_single.json",
    )
    # give it the expected entry_id used by setup helper? _setup sets its own; use that.
    mock_register(aioclient_mock)
    aioclient_mock.get(
        f"{SUPPLIER_URL}/tariffs/{MPID}",
        params={"fuel_type": FUEL_GAS, "gsp_group_id": "_A", "metering_point_energy_flow": ENERGY_FLOW_IMPORT},
        json={"data":[{"tariff_id":"12704_A_DD_G","name":"EV Power Jun27 v1","last_modified":"2026-05-10T00:00:00Z","tariff_type":"static","fuel_type":"G","payment_method":"direct_debit","metering_point_energy_flow":"I","gsp_group_id":"_A"}]},
    )
    mock_tariff_detail(aioclient_mock, "12704_A_DD_G", payload=load_fixture("tariff_gas.json"))

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_POSTCODE: "NR1 1AA"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_GSP_GROUP: "a"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_SUPPLIES: ["gas"]})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_MPID: MPID})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_TARIFF_ID: "12704_A_DD_G"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    # Reconfiguring writes the supplies shape and drops the flat keys.
    assert set(entry.data) == {CONF_POSTCODE, CONF_GSP_GROUP, CONF_SUPPLIES}
    supply = entry.data[CONF_SUPPLIES][0]
    assert supply[CONF_TARIFF_ID] == "12704_A_DD_G"
    assert supply[CONF_FUEL_TYPE] == FUEL_GAS


async def test_gas_export_is_not_offered_or_stored(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Gas export cannot be ticked and cannot be built as a supply."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_POSTCODE: "NR1 1AA"})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_GSP_GROUP: "a"})
    assert result["step_id"] == "supplies"
    data_schema = result["data_schema"]
    assert data_schema is not None
    selector = next(iter(data_schema.schema.values()))
    options = set(selector.config["options"])
    assert options == {"gas", "electricity_import", "electricity_export"}

    with pytest.raises(ValueError, match="Gas export"):
        build_supply(
            fuel_type=FUEL_GAS,
            energy_flow=ENERGY_FLOW_EXPORT,
            mpid=MPID,
            supplier_name="Sample Supplier - BGAS",
            supplier_url=SUPPLIER_URL,
            tariff_id="gas-export",
            tariff_name="Gas export",
            payment_method="direct_debit",
            tariff_type=TARIFF_TYPE_STATIC,
        )


async def test_diagnostics_redacts_postcode(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Diagnostics download redacts postcode."""
    from custom_components.ti_tariffs.diagnostics import async_get_config_entry_diagnostics

    entry = await _setup(hass, aioclient_mock, tariff_id="12750_A_DD_E", fixture="tariff_single.json")
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["data"][CONF_POSTCODE] == "**REDACTED**"
    assert diag["tariffs"][0]["tariff_id"] == "12750_A_DD_E"
    assert diag["tariffs"][0]["supply"] == "electricity_import"
    assert "NR1 1AA" not in str(diag)


async def test_repair_issue_on_withdrawn_tariff(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A withdrawn tariff creates a repair issue."""
    entry = await _setup(hass, aioclient_mock, tariff_id="12750_A_DD_E", fixture="tariff_single.json")
    aioclient_mock.clear_requests()
    aioclient_mock.get(tariff_detail_url("12750_A_DD_E"), status=404)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    issues = ir.async_get(hass).issues
    assert any(i[1] == f"{entry.entry_id}_electricity_import_tariff_withdrawn" for i in issues)


async def test_repair_issue_on_unreachable_supplier(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An unreachable supplier creates a repair issue."""
    entry = await _setup(hass, aioclient_mock, tariff_id="12750_A_DD_E", fixture="tariff_single.json")
    aioclient_mock.clear_requests()
    aioclient_mock.get(tariff_detail_url("12750_A_DD_E"), status=500)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    issues = ir.async_get(hass).issues
    assert any(i[1] == f"{entry.entry_id}_electricity_import_supplier_unreachable" for i in issues)
