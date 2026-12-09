"""Tests for the postcode -> region -> supplier -> tariff config flow."""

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
    REGISTER_SUPPLIERS_URL,
    SUPPLIER_URL,
    entry_unique_id,
    load_fixture,
    mock_register,
    mock_tariff_detail,
    mock_tariff_list,
)

CONFIG_ENTRY_DATA = {
    CONF_POSTCODE: "NR1 1AA",
    CONF_GSP_GROUP: "_A",
    CONF_MPID: MPID,
    CONF_SUPPLIER_NAME: "Sample Supplier - BGAS",
    CONF_SUPPLIER_URL: SUPPLIER_URL,
    CONF_TARIFF_ID: "12750_A_DD_E",
    CONF_TARIFF_NAME: "Longer Fix May28 v2",
    CONF_PAYMENT_METHOD: "direct_debit",
    CONF_FUEL_TYPE: FUEL_ELECTRICITY,
    CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT,
    CONF_TARIFF_TYPE: TARIFF_TYPE_STATIC,
}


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
    hass: HomeAssistant, flow_id: str
) -> ConfigFlowResult:
    """Drive the flow from fuel step to the tariff form."""
    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_FUEL_TYPE: FUEL_ELECTRICITY, CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "region"

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_GSP_GROUP: "_A"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"

    result = await hass.config_entries.flow.async_configure(
        flow_id, {CONF_MPID: MPID}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tariff"
    return result


async def test_full_flow_creates_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A postcode, fuel, region, supplier and tariff create one config entry."""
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
    assert result["step_id"] == "fuel"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_FUEL_TYPE: FUEL_ELECTRICITY, CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "region"
    placeholders = result["description_placeholders"]
    assert placeholders is not None
    assert placeholders["postcode"] == "NR1 1AA"
    assert placeholders["detected_gsp_group"] == "_A"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "_A"}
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
    assert result["title"] == "NR1 1AA Sample Supplier - BGAS Longer Fix May28 v2"
    assert result["data"] == CONFIG_ENTRY_DATA

    entries = hass.config_entries.async_entries(DOMAIN)
    assert len(entries) == 1
    assert entries[0].unique_id == entry_unique_id()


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
    assert result["step_id"] == "fuel"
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
    assert result["step_id"] == "fuel"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_FUEL_TYPE: FUEL_ELECTRICITY, CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "fuel"
    assert result["errors"] == {"base": "cannot_connect"}

    # Error recovery: the register comes back.
    aioclient_mock.clear_requests()
    mock_register(aioclient_mock)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_FUEL_TYPE: FUEL_ELECTRICITY, CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "region"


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
        result["flow_id"], {CONF_FUEL_TYPE: FUEL_ELECTRICITY, CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "fuel"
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
        result["flow_id"], {CONF_FUEL_TYPE: FUEL_ELECTRICITY, CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "_A"}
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
        result["flow_id"], {CONF_FUEL_TYPE: FUEL_ELECTRICITY, CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "_A"}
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
    """The same postcode + supplier + tariff cannot be added twice."""
    existing = MockConfigEntry(
        domain=DOMAIN,
        title="Existing",
        data=CONFIG_ENTRY_DATA,
        unique_id=entry_unique_id(),
    )
    existing.add_to_hass(hass)

    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock)
    mock_tariff_detail(aioclient_mock)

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

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1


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
        result["flow_id"], {CONF_FUEL_TYPE: FUEL_ELECTRICITY, CONF_ENERGY_FLOW: ENERGY_FLOW_IMPORT}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "_B"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MPID: MPID}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TARIFF_ID: "12704_B_DD_E"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_GSP_GROUP] == "_B"
    assert result["data"][CONF_TARIFF_ID] == "12704_B_DD_E"


def test_register_url_is_the_test_register() -> None:
    """The integration targets the dummy register until live data exists."""
    assert REGISTER_URL == "https://api-test.retailenergycode.co.uk/supplier-register"
    assert load_fixture("suppliers.json")["data"]
