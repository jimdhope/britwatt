"""Shared helpers for the TI integration tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Final

from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.const import (
    CONF_ENERGY_FLOW,
    CONF_SUPPLIES,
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
    DOMAIN,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    REGISTER_URL,
    TARIFF_TYPE_STATIC,
)

FIXTURES: Final = Path(__file__).parent / "fixtures"

REGISTER_SUPPLIERS_URL: Final = f"{REGISTER_URL}/suppliers"
SUPPLIER_URL: Final = "https://api-test.retailenergycode.co.uk/sample-supplier"
MPID: Final = "BGAS"
OTHER_MPID: Final = "0005"
OTHER_SUPPLIER_NAME: Final = "Sample Supplier"


def load_fixture(name: str) -> Any:
    """Load a captured dummy-API response."""
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def tariff_list_url(mpid: str = MPID) -> str:
    """Return the supplier tariff list URL."""
    return f"{SUPPLIER_URL}/tariffs/{mpid}"


def tariff_detail_url(tariff_id: str, mpid: str = MPID) -> str:
    """Return the supplier tariff detail URL."""
    return f"{SUPPLIER_URL}/tariff/{mpid}/{tariff_id}"


def mock_register(
    aioclient_mock: AiohttpClientMocker, payload: Any | None = None
) -> None:
    """Mock the central register."""
    aioclient_mock.get(
        REGISTER_SUPPLIERS_URL,
        params={"active": "true"},
        json=load_fixture("suppliers.json") if payload is None else payload,
    )


def mock_tariff_list(
    aioclient_mock: AiohttpClientMocker,
    *,
    gsp_group: str = "_A",
    payload: Any | None = None,
    status: int = 200,
    fuel_type: str = FUEL_ELECTRICITY,
    energy_flow: str = ENERGY_FLOW_IMPORT,
    mpid: str = MPID,
) -> None:
    """Mock the supplier tariff list."""
    aioclient_mock.get(
        tariff_list_url(mpid),
        params={
            "fuel_type": fuel_type,
            "gsp_group_id": gsp_group,
            "metering_point_energy_flow": energy_flow,
        },
        json=load_fixture("tariffs.json") if payload is None else payload,
        status=status,
    )


def mock_tariff_detail(
    aioclient_mock: AiohttpClientMocker,
    tariff_id: str = "12750_A_DD_E",
    *,
    payload: Any | None = None,
    status: int = 200,
    mpid: str = MPID,
) -> None:
    """Mock the supplier tariff detail."""
    aioclient_mock.get(
        tariff_detail_url(tariff_id, mpid),
        json=payload if payload is not None else load_fixture("tariff_single.json"),
        status=status,
    )


def supply_data(
    *,
    tariff_id: str = "12750_A_DD_E",
    tariff_name: str = "Longer Fix May28 v2",
    fuel_type: str = FUEL_ELECTRICITY,
    energy_flow: str = ENERGY_FLOW_IMPORT,
    tariff_type: str = TARIFF_TYPE_STATIC,
    mpid: str = MPID,
    supplier_name: str = "Sample Supplier - BGAS",
    supplier_url: str = SUPPLIER_URL,
    payment_method: str = "direct_debit",
) -> dict[str, Any]:
    """Return one supply dict for a dummy-API tariff."""
    return {
        CONF_FUEL_TYPE: fuel_type,
        CONF_ENERGY_FLOW: energy_flow,
        CONF_MPID: mpid,
        CONF_SUPPLIER_NAME: supplier_name,
        CONF_SUPPLIER_URL: supplier_url,
        CONF_TARIFF_ID: tariff_id,
        CONF_TARIFF_NAME: tariff_name,
        CONF_PAYMENT_METHOD: payment_method,
        CONF_TARIFF_TYPE: tariff_type,
    }


def property_entry_data(
    *,
    postcode: str = "NR1 1AA",
    gsp_group: str = "_A",
    supplies: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Return current-shape config entry data holding the given supplies."""
    return {
        CONF_POSTCODE: postcode,
        CONF_GSP_GROUP: gsp_group,
        CONF_SUPPLIES: list(supplies) if supplies is not None else [supply_data()],
    }


def entry_data(
    *,
    postcode: str = "NR1 1AA",
    gsp_group: str = "_A",
    tariff_id: str = "12750_A_DD_E",
    tariff_name: str = "Longer Fix May28 v2",
    fuel_type: str = FUEL_ELECTRICITY,
    energy_flow: str = ENERGY_FLOW_IMPORT,
    tariff_type: str = TARIFF_TYPE_STATIC,
) -> dict[str, Any]:
    """Return legacy flat single-supply entry data (the v1 shape)."""
    return {
        CONF_POSTCODE: postcode,
        CONF_GSP_GROUP: gsp_group,
        CONF_MPID: MPID,
        CONF_SUPPLIER_NAME: "Sample Supplier - BGAS",
        CONF_SUPPLIER_URL: SUPPLIER_URL,
        CONF_TARIFF_ID: tariff_id,
        CONF_TARIFF_NAME: tariff_name,
        CONF_PAYMENT_METHOD: "direct_debit",
        CONF_FUEL_TYPE: fuel_type,
        CONF_ENERGY_FLOW: energy_flow,
        CONF_TARIFF_TYPE: tariff_type,
    }


def entry_unique_id(tariff_id: str = "12750_A_DD_E") -> str:
    """Return the config entry unique id the flow would produce."""
    return f"NR11AA|{MPID}|{tariff_id}"


__all__ = [
    "DOMAIN",
    "FIXTURES",
    "MPID",
    "OTHER_MPID",
    "OTHER_SUPPLIER_NAME",
    "REGISTER_SUPPLIERS_URL",
    "SUPPLIER_URL",
    "entry_data",
    "entry_unique_id",
    "load_fixture",
    "mock_register",
    "mock_tariff_detail",
    "mock_tariff_list",
    "property_entry_data",
    "supply_data",
    "tariff_detail_url",
    "tariff_list_url",
]
