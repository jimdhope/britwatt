"""Tests for the TI API client, parsers and rate selection."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

import aiohttp
import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.api import (
    TariffNotFoundError,
    TiApiConnectionError,
    TiApiRateLimitError,
    TiApiResponseError,
    TiTariffClient,
    parse_suppliers,
    parse_tariff,
    parse_tariffs,
)
from tests.helpers import (
    MPID,
    SUPPLIER_URL,
    load_fixture,
    mock_register,
    mock_tariff_detail,
    mock_tariff_list,
    tariff_detail_url,
)


def test_parse_suppliers() -> None:
    """The register parses, including inactive suppliers."""
    suppliers = parse_suppliers(load_fixture("suppliers.json"))

    assert len(suppliers) == 7
    assert {supplier.mpid for supplier in suppliers} == {
        "0000",
        "0001",
        "0002",
        "0003",
        "0004",
        "0005",
        "BGAS",
    }
    active = [supplier for supplier in suppliers if supplier.active]
    assert {supplier.mpid for supplier in active} == {"0005", "BGAS"}
    assert all(supplier.url.startswith("https://") for supplier in suppliers)
    assert all(not supplier.url.endswith("/") for supplier in suppliers)


def test_parse_tariff_summaries() -> None:
    """The summary list keeps gas, dynamic and export rows for filtering."""
    tariffs = parse_tariffs(load_fixture("tariffs.json"))
    by_id = {tariff.tariff_id: tariff for tariff in tariffs}

    assert len(tariffs) == 9
    assert by_id["12704_A_DD_E"].tariff_type == "static"
    assert by_id["12704_A_DD_E"].fuel_type == "E"
    assert by_id["12704_A_DD_G"].fuel_type == "G"
    assert by_id["12704_A_DD_E"].energy_flow == "I"
    assert by_id["33350_A_DD_E"].energy_flow == "E"
    assert by_id["13337_A_DD_E-2026-07-31T00:00:00Z"].tariff_type == "dynamic"

    # Tariff names are not unique: the key is (MPID, tariff_id).
    assert by_id["12750_A_DD_E"].name == by_id["12751_A_DD_E"].name
    assert by_id["12750_A_DD_E"].tariff_id != by_id["12751_A_DD_E"].tariff_id


def test_parse_static_tariff_with_quirk_fields() -> None:
    """Ex-VAT string prices become Decimals; "N/A" green percentage is None."""
    tariff = parse_tariff("12704_A_DD_E", load_fixture("tariff_ev.json"))

    assert tariff.tariff_id == "12704_A_DD_E"
    assert tariff.name == "EV Power Jun27 v1"
    assert tariff.tariff_type == "static"
    assert tariff.fuel_type == "E"
    assert tariff.energy_flow == "I"
    assert tariff.percentage_green is None
    assert tariff.standing_charge == Decimal("0.48752")
    assert tariff.gsp_group_id == "_A"
    assert len(tariff.rates) == 2
    assert all(isinstance(rate.unit_price, Decimal) for rate in tariff.rates)
    assert tariff.rates[0].unit_price == Decimal("0.08571")
    assert tariff.rates[0].window_label == "00:00-04:59"
    assert not tariff.rates[0].is_dynamic

    # Static segments in the dummy data carry the dynamic fields as nulls.
    assert tariff.rates[0].valid_from is None
    assert tariff.rates[0].valid_to is None


def test_parse_block_tariff() -> None:
    """Block bands are parsed with min/max kWh."""
    tariff = parse_tariff("22250_A_DD_E", load_fixture("tariff_block.json"))

    assert len(tariff.rates) == 2
    assert tariff.rates[0].min_kwh == Decimal("0")
    assert tariff.rates[0].max_kwh == Decimal("100")
    assert tariff.rates[1].min_kwh == Decimal("100")


def test_parse_tariff_rejects_missing_fields() -> None:
    """Malformed payloads raise a response error instead of crashing later."""
    with pytest.raises(TiApiResponseError):
        parse_tariff("bad", {"name": "x"})


def test_select_rate_time_of_use() -> None:
    """The applicable time-of-use band is chosen from the local clock."""
    tariff = parse_tariff("12704_A_DD_E", load_fixture("tariff_ev.json"))
    off_peak = datetime(2026, 12, 9, 2, 30, tzinfo=UTC)
    peak = datetime(2026, 12, 9, 12, 0, tzinfo=UTC)

    off_peak_rate = tariff.select_rate(off_peak)
    peak_rate = tariff.select_rate(peak)

    assert off_peak_rate is not None
    assert peak_rate is not None
    assert off_peak_rate.unit_price == Decimal("0.08571")
    assert peak_rate.unit_price == Decimal("0.30307")
    assert tariff.select_rate(
        datetime(2026, 12, 9, 4, 59, 59, tzinfo=UTC)
    ) == off_peak_rate
    assert tariff.select_rate(datetime(2026, 12, 9, 5, 0, 0, tzinfo=UTC)) == peak_rate


def test_select_rate_picks_first_block() -> None:
    """Block tariffs resolve to their first (cheapest) band."""
    tariff = parse_tariff("22250_A_DD_E", load_fixture("tariff_block.json"))

    rate = tariff.select_rate(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))

    assert rate is not None
    assert rate.min_kwh == Decimal("0")
    assert rate.unit_price == Decimal("0.24560")


def test_next_rate_change() -> None:
    """Time-of-use boundaries are found for the schedule callback."""
    tariff = parse_tariff("12704_A_DD_E", load_fixture("tariff_ev.json"))

    assert tariff.next_rate_change(
        datetime(2026, 12, 9, 2, 30, tzinfo=UTC)
    ) == datetime(2026, 12, 9, 5, 0, tzinfo=UTC)
    assert tariff.next_rate_change(
        datetime(2026, 12, 9, 12, 0, tzinfo=UTC)
    ) == datetime(2026, 12, 10, 0, 0, tzinfo=UTC)


async def test_client_gets_suppliers(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The client sends the active filter to the register."""
    mock_register(aioclient_mock)
    client = TiTariffClient(async_get_clientsession(hass))

    suppliers = await client.async_get_suppliers(
        "https://api-test.retailenergycode.co.uk/supplier-register"
    )

    assert [supplier.mpid for supplier in suppliers if supplier.active] == [
        "BGAS",
        "0005",
    ]


async def test_client_gets_tariffs_with_region_parameters(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The client sends the region, fuel and flow filters the API accepts."""
    mock_tariff_list(aioclient_mock, gsp_group="_C")
    client = TiTariffClient(async_get_clientsession(hass))

    tariffs = await client.async_get_tariffs(
        SUPPLIER_URL,
        MPID,
        fuel_type="E",
        gsp_group_id="_C",
        energy_flow="I",
    )

    assert len(tariffs) == 9
    url = aioclient_mock.mock_calls[0][1]
    assert url.path == "/sample-supplier/tariffs/BGAS"
    assert dict(url.query) == {
        "fuel_type": "E",
        "gsp_group_id": "_C",
        "metering_point_energy_flow": "I",
    }


async def test_client_gets_tariff_detail(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The client fetches and parses one tariff."""
    mock_tariff_detail(aioclient_mock)
    client = TiTariffClient(async_get_clientsession(hass))

    tariff = await client.async_get_tariff(SUPPLIER_URL, MPID, "12750_A_DD_E")

    assert tariff.name == "Longer Fix May28 v2"
    assert tariff.rates[0].unit_price == Decimal("0.24560")
    assert aioclient_mock.mock_calls[0][1].path == (
        "/sample-supplier/tariff/BGAS/12750_A_DD_E"
    )


async def test_client_404_means_tariff_not_found(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A 404 is surfaced as a withdrawn tariff."""
    mock_tariff_detail(aioclient_mock, "gone", status=404)
    client = TiTariffClient(async_get_clientsession(hass))

    with pytest.raises(TariffNotFoundError):
        await client.async_get_tariff(SUPPLIER_URL, MPID, "gone")


async def test_client_429_is_a_rate_limit_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A 429 is surfaced distinctly so the coordinator can back off."""
    mock_tariff_detail(aioclient_mock, "12750_A_DD_E", status=429)
    client = TiTariffClient(async_get_clientsession(hass))

    with pytest.raises(TiApiRateLimitError):
        await client.async_get_tariff(SUPPLIER_URL, MPID, "12750_A_DD_E")


async def test_client_500_is_a_response_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Other non-200 statuses are response errors."""
    mock_tariff_detail(aioclient_mock, "12750_A_DD_E", status=500)
    client = TiTariffClient(async_get_clientsession(hass))

    with pytest.raises(TiApiResponseError):
        await client.async_get_tariff(SUPPLIER_URL, MPID, "12750_A_DD_E")


async def test_client_connection_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Transport failures are surfaced as connection errors."""
    aioclient_mock.get(
        tariff_detail_url("12750_A_DD_E"),
        exc=aiohttp.ClientConnectionError("endpoint down"),
    )
    client = TiTariffClient(async_get_clientsession(hass))

    with pytest.raises(TiApiConnectionError):
        await client.async_get_tariff(SUPPLIER_URL, MPID, "12750_A_DD_E")


async def test_client_invalid_json(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A non-JSON body is a response error, not a crash."""
    aioclient_mock.get(tariff_detail_url("12750_A_DD_E"), text="<html>not json")
    client = TiTariffClient(async_get_clientsession(hass))

    with pytest.raises(TiApiResponseError):
        await client.async_get_tariff(SUPPLIER_URL, MPID, "12750_A_DD_E")
