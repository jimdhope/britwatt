"""Tests for the postcode -> region -> supplies -> supplier/tariff config flow."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast

import aiohttp
import pytest
from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.selector import SelectOptionDict
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.const import (
    CONF_ENERGY_FLOW,
    CONF_FUEL_TYPE,
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_PAYMENT_METHOD,
    CONF_POSTCODE,
    CONF_SUPPLIER_NAME,
    CONF_SUPPLIES,
    CONF_SUPPLIER_URL,
    CONF_TARIFF_ID,
    CONF_TARIFF_NAME,
    CONF_TARIFF_TYPE,
    CONF_VAT_RATE,
    DEFAULT_VAT_RATE,
    DOMAIN,
    ENERGY_FLOW_EXPORT,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    REGISTER_URL,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
)
from tests.helpers import (
    MPID,
    OTHER_MPID,
    OTHER_SUPPLIER_NAME,
    REGISTER_SUPPLIERS_URL,
    SUPPLIER_URL,
    entry_data,
    entry_unique_id,
    load_fixture,
    mock_register,
    mock_tariff_detail,
    mock_tariff_list,
    property_entry_data,
    supply_data,
)

CONFIG_ENTRY_DATA = property_entry_data()


def _tariff_options(result: ConfigFlowResult) -> set[str]:
    """Extract the tariff select options from a flow form result."""
    data_schema = result["data_schema"]
    assert data_schema is not None
    selector = next(iter(data_schema.schema.values()))
    return {
        option["value"]
        for option in cast(Sequence[SelectOptionDict], selector.config["options"])
    }


async def _advance_to_tariff(
    hass: HomeAssistant,
    flow_id: str,
    *,
    supplies: Sequence[str] = ("electricity_import",),
    mpid: str = MPID,
) -> ConfigFlowResult:
    """Drive the flow from the region step to the first tariff form."""
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_GSP_GROUP: "a"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplies"

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_SUPPLIES: list(supplies)}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"

    result = await hass.config_entries.flow.async_configure(flow_id, {CONF_MPID: mpid})
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tariff"
    return result


async def test_full_flow_creates_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A postcode, region, one ticked supply, supplier and tariff create one entry."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock, gsp_group="_A")
    mock_tariff_detail(aioclient_mock)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "nr1 1aa"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "region"
    placeholders = result["description_placeholders"]
    assert placeholders is not None
    assert placeholders["postcode"] == "NR1 1AA"
    assert placeholders["detected_gsp_group"] == "_A"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplies"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MPID: MPID}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tariff"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TARIFF_ID: "12750_A_DD_E"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "NR1 1AA \u2014 Sample Supplier - BGAS"
    assert result["data"] == CONFIG_ENTRY_DATA

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].unique_id == "NR11AA"


async def test_tariff_list_is_filtered(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Only matching import electricity tariffs for the chosen region are offered."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock, gsp_group="_A")

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )
    assert result["step_id"] == "region"
    result = await _advance_to_tariff(hass, result["flow_id"])

    options = _tariff_options(result)
    # Includes static and dynamic import electricity tariffs for _A.
    assert "12704_A_DD_E" in options
    assert "12750_A_DD_E" in options
    assert "13337_A_DD_E-2026-07-31T00:00:00Z" in options
    # Export and gas not included.
    assert "33350_A_DD_E" not in options
    assert "12704_A_DD_G" not in options
    # Duplicate names are disambiguated with the tariff id.
    assert result["data_schema"] is not None
    labels = [
        option["label"]
        for option in cast(
            Sequence[SelectOptionDict],
            next(iter(result["data_schema"].schema.values())).config["options"],
        )
    ]
    assert any("Longer Fix May28 v2" in l and "12750_A_DD_E" in l for l in labels)
    assert any("Longer Fix May28 v2" in l and "12751_A_DD_E" in l for l in labels)


async def test_invalid_postcode(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A malformed postcode returns a form error and does not call the API."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "not a postcode"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "invalid_postcode"}
    assert aioclient_mock.call_count == 0


async def test_unsupported_region(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A valid postcode outside the provisional lookup is rejected clearly."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "ZZ1 1ZZ"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "unsupported_region"}


async def test_register_unreachable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A dead register shows cannot_connect and the form can be retried."""
    aioclient_mock.get(
        REGISTER_SUPPLIERS_URL,
        params={"active": "true"},
        exc=aiohttp.ClientConnectionError("register down"),
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "region"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    assert result["step_id"] == "supplies"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplies"
    assert result["errors"] == {"base": "cannot_connect"}

    # Error recovery: the register comes back.
    aioclient_mock.clear_requests()
    mock_register(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"


async def test_register_has_no_active_suppliers(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An empty register is reported rather than showing an empty dropdown."""
    mock_register(aioclient_mock, {"data": []})

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplies"
    assert result["errors"] == {"base": "no_suppliers"}


async def test_supplier_endpoint_unreachable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A dead supplier endpoint returns to the supplier step."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock, status=500)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MPID: MPID}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_supplier_has_no_static_tariffs(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A region with no static import electricity tariffs is reported."""
    mock_register(aioclient_mock)
    payload = {
        "data": [
            {
                "tariff_id": "gas-only",
                "name": "Gas only",
                "last_modified": "2026-05-10T00:00:00Z",
                "tariff_type": "static",
                "fuel_type": "G",
                "payment_method": "direct_debit",
                "metering_point_energy_flow": "I",
                "gsp_group_id": "_A",
            }
        ]
    }
    mock_tariff_list(aioclient_mock, payload=payload)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MPID: MPID}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"
    assert result["errors"] == {"base": "no_tariffs"}


async def test_tariff_detail_missing(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A tariff that disappears between list and detail is reported."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock)
    mock_tariff_detail(aioclient_mock, "12750_A_DD_E", status=404)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )
    result = await _advance_to_tariff(hass, result["flow_id"])
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TARIFF_ID: "12750_A_DD_E"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tariff"
    assert result["errors"] == {"base": "tariff_not_found"}


async def test_duplicate_entry_is_blocked(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A second entry for the same postcode is blocked at the postcode step."""
    existing = MockConfigEntry(
        domain=DOMAIN,
        title="Existing",
        # A legacy flat-shape entry still blocks its postcode.
        data=entry_data(),
        unique_id=entry_unique_id(),
    )
    existing.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "nr1 1aa"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert aioclient_mock.call_count == 0


async def test_region_override_is_used(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The user can correct the provisional region before choosing a tariff."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock, gsp_group="_B")
    mock_tariff_detail(
        aioclient_mock, "12704_B_DD_E", payload=load_fixture("tariff_ev.json")
    )

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "b"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MPID: MPID}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TARIFF_ID: "12704_B_DD_E"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_GSP_GROUP] == "_B"
    assert result["data"][CONF_SUPPLIES][0][CONF_TARIFF_ID] == "12704_B_DD_E"


async def test_all_three_supplies_in_one_setup(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Ticking gas, electricity import and export creates one entry with three supplies."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock, fuel_type=FUEL_GAS, energy_flow=ENERGY_FLOW_IMPORT)
    mock_tariff_list(aioclient_mock)
    mock_tariff_list(aioclient_mock, energy_flow=ENERGY_FLOW_EXPORT)
    mock_tariff_detail(
        aioclient_mock, "12704_A_DD_G", payload=load_fixture("tariff_gas.json")
    )
    mock_tariff_detail(aioclient_mock)
    mock_tariff_detail(
        aioclient_mock, "33350_A_DD_E", payload=load_fixture("tariff_export.json")
    )

    flow_id = (await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"}))["flow_id"]
    await hass.config_entries.flow.async_configure(flow_id, {CONF_POSTCODE: "NR1 1AA"})
    await hass.config_entries.flow.async_configure(flow_id, {CONF_GSP_GROUP: "a"})
    # Ticked in reverse order; supplies are still picked in canonical order.
    result = await hass.config_entries.flow.async_configure(
        flow_id,
        {CONF_SUPPLIES: ["electricity_export", "electricity_import", "gas"]},
    )

    expected_supplies = [
        supply_data(
            tariff_id="12704_A_DD_G",
            tariff_name="EV Power Jun27 v1",
            fuel_type=FUEL_GAS,
        ),
        supply_data(),
        supply_data(
            tariff_id="33350_A_DD_E",
            tariff_name="Export Tariff Dummy",
            energy_flow=ENERGY_FLOW_EXPORT,
        ),
    ]
    expected_labels = ["Gas", "Electricity import", "Electricity export"]
    for supply, label in zip(expected_supplies, expected_labels, strict=True):
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "supplier"
        placeholders = result["description_placeholders"]
        assert placeholders is not None
        assert placeholders["supply"] == label
        result = await hass.config_entries.flow.async_configure(flow_id, {CONF_MPID: MPID})
        assert result["step_id"] == "tariff"
        result = await hass.config_entries.flow.async_configure(
            flow_id, {CONF_TARIFF_ID: supply[CONF_TARIFF_ID]}
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "NR1 1AA \u2014 Sample Supplier - BGAS"
    assert result["data"] == property_entry_data(supplies=expected_supplies)
    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].unique_id == "NR11AA"


async def test_supplies_can_come_from_different_suppliers(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Gas and electricity supplies pick their suppliers independently."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock, fuel_type=FUEL_GAS, energy_flow=ENERGY_FLOW_IMPORT)
    mock_tariff_list(aioclient_mock, mpid=OTHER_MPID)
    mock_tariff_detail(
        aioclient_mock, "12704_A_DD_G", payload=load_fixture("tariff_gas.json")
    )
    mock_tariff_detail(aioclient_mock, mpid=OTHER_MPID)

    flow_id = (await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"}))["flow_id"]
    await hass.config_entries.flow.async_configure(flow_id, {CONF_POSTCODE: "NR1 1AA"})
    await hass.config_entries.flow.async_configure(flow_id, {CONF_GSP_GROUP: "a"})
    await hass.config_entries.flow.async_configure(
        flow_id, {CONF_SUPPLIES: ["gas", "electricity_import"]}
    )
    await hass.config_entries.flow.async_configure(flow_id, {CONF_MPID: MPID})
    await hass.config_entries.flow.async_configure(
        flow_id, {CONF_TARIFF_ID: "12704_A_DD_G"}
    )
    await hass.config_entries.flow.async_configure(flow_id, {CONF_MPID: OTHER_MPID})
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_TARIFF_ID: "12750_A_DD_E"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == (
        "NR1 1AA \u2014 Sample Supplier - BGAS, Sample Supplier"
    )
    supplies = result["data"][CONF_SUPPLIES]
    assert supplies[0][CONF_MPID] == MPID
    assert supplies[0][CONF_FUEL_TYPE] == FUEL_GAS
    assert supplies[1][CONF_MPID] == OTHER_MPID
    assert supplies[1][CONF_SUPPLIER_NAME] == OTHER_SUPPLIER_NAME
    assert supplies[1][CONF_FUEL_TYPE] == FUEL_ELECTRICITY


async def test_no_supply_ticked_is_an_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Ticking nothing stays on the supplies step with an error, then recovers."""
    flow_id = (await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"}))["flow_id"]
    await hass.config_entries.flow.async_configure(flow_id, {CONF_POSTCODE: "NR1 1AA"})
    await hass.config_entries.flow.async_configure(flow_id, {CONF_GSP_GROUP: "a"})
    result = await hass.config_entries.flow.async_configure(flow_id, {CONF_SUPPLIES: []})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplies"
    assert result["errors"] == {"base": "no_supplies_selected"}
    assert aioclient_mock.call_count == 0

    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock, fuel_type=FUEL_GAS, energy_flow=ENERGY_FLOW_IMPORT)
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_SUPPLIES: ["gas"]}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"


def test_register_url_is_the_production_register() -> None:
    """The integration reads suppliers from the production register."""
    assert REGISTER_URL == "https://api.retailenergycode.co.uk/supplier-register"
    assert load_fixture("suppliers.json")["data"]
