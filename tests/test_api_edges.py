"""Edge-case tests for the TI API client, parsers and rate selection."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, time
from decimal import Decimal
from typing import Any

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.api import (
    Tariff,
    TariffRate,
    TiApiConnectionError,
    TiApiResponseError,
    TiTariffClient,
    parse_rate,
    parse_suppliers,
    parse_tariff,
    parse_tariff_summary,
    parse_tariffs,
)
from tests.helpers import (
    MPID,
    SUPPLIER_URL,
    load_fixture,
    tariff_detail_url,
)


def _dynamic_tariff() -> Tariff:
    return parse_tariff("dyn", load_fixture("tariff_dynamic.json"))


def test_static_rate_matches_listed_day_and_ignores_missing_times() -> None:
    """A day-of-week segment applies only on its days, even without a time."""
    rate = TariffRate(
        type_of_use="all", unit_price=Decimal("0.10"), days=("Monday",)
    )

    assert rate.applies_at(datetime(2026, 12, 7, 12, 0, tzinfo=UTC))
    assert not rate.applies_at(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))


def test_static_rate_without_days_or_times_applies_all_day() -> None:
    """A segment with neither days nor times covers every moment."""
    rate = TariffRate(type_of_use="all", unit_price=Decimal("0.10"))

    assert rate.applies_at(datetime(2026, 12, 9, 3, 0, tzinfo=UTC))


def test_static_rate_window_wraps_midnight() -> None:
    """A 23:00-06:00 window is active on both sides of midnight."""
    rate = TariffRate(
        type_of_use="all",
        unit_price=Decimal("0.10"),
        time_from=time(23, 0),
        time_to=time(6, 0),
    )

    assert rate.applies_at(datetime(2026, 12, 9, 23, 30, tzinfo=UTC))
    assert rate.applies_at(datetime(2026, 12, 9, 5, 30, tzinfo=UTC))
    assert not rate.applies_at(datetime(2026, 12, 9, 12, 0, tzinfo=UTC))


def test_dynamic_window_label_is_absent_for_static_segments() -> None:
    """A segment with no validity dates has no dynamic window label."""
    rate = TariffRate(type_of_use="all", unit_price=Decimal("0.10"))

    assert rate.dynamic_window_label is None


def test_dynamic_window_label_tolerates_a_missing_end() -> None:
    """A one-sided validity window still renders a readable label."""
    rate = TariffRate(
        type_of_use="dynamic",
        unit_price=Decimal("0.10"),
        valid_from=datetime(2026, 7, 31, 0, 0, tzinfo=UTC),
    )

    assert rate.dynamic_window_label == "2026-07-31T00:00:00+00:00 to ?"


def test_select_rate_returns_none_when_no_segment_applies() -> None:
    """Past the end of the published windows there is no current price."""
    tariff = _dynamic_tariff()

    assert tariff.select_rate(datetime(2026, 8, 2, 12, 0, tzinfo=UTC)) is None


def test_next_rate_is_only_defined_for_dynamic_tariffs() -> None:
    """Static tariffs have no next-window concept."""
    tariff = parse_tariff("static", load_fixture("tariff_single.json"))

    assert tariff.next_rate(datetime(2026, 12, 9, 12, 0, tzinfo=UTC)) is None


def test_next_rate_returns_none_after_the_last_window() -> None:
    """After the final published window there is nothing upcoming."""
    tariff = _dynamic_tariff()

    assert tariff.next_rate(datetime(2026, 8, 2, 12, 0, tzinfo=UTC)) is None


def test_cheapest_rate_is_only_defined_for_dynamic_tariffs() -> None:
    """The cheapest-window lookup is a dynamic-tariff feature."""
    tariff = parse_tariff("static", load_fixture("tariff_single.json"))

    assert tariff.cheapest_rate_today(datetime(2026, 12, 9, 12, 0, tzinfo=UTC)) is None


def test_cheapest_rate_returns_none_for_a_day_without_windows() -> None:
    """A day with no published windows has no cheapest window."""
    tariff = _dynamic_tariff()

    assert (
        tariff.cheapest_rate_today(datetime(2026, 8, 2, 12, 0, tzinfo=UTC)) is None
    )


def test_next_rate_change_without_rates_returns_none() -> None:
    """A tariff with no segments has no boundary to schedule."""
    tariff = Tariff(
        tariff_id="empty",
        name="Empty",
        description="",
        tariff_type="static",
        fuel_type="E",
        energy_flow="I",
        payment_method=None,
        gsp_group_id=None,
        standing_charge=None,
        rates=(),
    )

    assert tariff.next_rate_change(datetime(2026, 12, 9, 12, 0, tzinfo=UTC)) is None


def test_next_rate_change_requires_an_aware_datetime() -> None:
    """Scheduling against a naive datetime would silently use the wrong zone."""
    tariff = parse_tariff("static", load_fixture("tariff_single.json"))

    with pytest.raises(ValueError, match="aware datetime"):
        tariff.next_rate_change(datetime(2026, 12, 9, 12, 0))


def test_parse_suppliers_rejects_a_non_object_payload() -> None:
    """The register root must be a JSON object."""
    with pytest.raises(TiApiResponseError, match="expected a JSON object"):
        parse_suppliers([])


def test_parse_supplier_requires_a_non_empty_mpid() -> None:
    """An entry with an empty required string is skipped as malformed."""
    suppliers = parse_suppliers(
        {
            "data": [
                {
                    "supplier_mpid": "",
                    "company_legal_name": "No MPID",
                    "url": "https://example.invalid",
                }
            ]
        }
    )

    assert suppliers == []


def test_parse_suppliers_skips_malformed_entries() -> None:
    """One malformed row does not discard the rest of the register."""
    suppliers = parse_suppliers(
        {
            "data": [
                {"supplier_mpid": "OK", "company_legal_name": "Good", "url": "u"},
                {"supplier_mpid": "BAD"},
            ]
        }
    )

    assert [supplier.mpid for supplier in suppliers] == ["OK"]


def test_optional_string_absent_is_none_and_wrong_type_is_rejected() -> None:
    """Optional summary fields tolerate absence but not a non-string value."""
    summary = parse_tariff_summary(
        {
            "tariff_id": "t",
            "name": "Tariff",
            "tariff_type": "static",
            "fuel_type": "E",
        }
    )
    assert summary.gsp_group_id is None

    with pytest.raises(TiApiResponseError, match="gsp_group_id"):
        parse_tariff_summary(
            {
                "tariff_id": "t",
                "name": "Tariff",
                "tariff_type": "static",
                "fuel_type": "E",
                "gsp_group_id": 1,
            }
        )


def test_parse_tariffs_skips_malformed_summaries() -> None:
    """A malformed row is logged and skipped rather than failing the list."""
    tariffs = parse_tariffs({"data": [{"name": "Missing id and type"}]})

    assert tariffs == []


def test_parse_decimal_rejects_booleans_and_invalid_strings() -> None:
    """Booleans are not prices, and non-numeric text is a response error."""
    with pytest.raises(TiApiResponseError, match="numeric value"):
        parse_rate({"unit_price": True}, "rate")

    with pytest.raises(TiApiResponseError, match="invalid numeric value"):
        parse_rate({"unit_price": "not-a-price"}, "rate")


def test_parse_rate_rejects_a_non_string_time() -> None:
    """A time field must be a string."""
    with pytest.raises(TiApiResponseError, match="time_from"):
        parse_rate({"unit_price": "0.10", "time_from": 60}, "rate")


def test_parse_rate_rejects_an_invalid_time() -> None:
    """Unparseable clock values are response errors."""
    with pytest.raises(TiApiResponseError, match="time_from"):
        parse_rate({"unit_price": "0.10", "time_from": "25:00:00"}, "rate")


def test_parse_tariff_summary_rejects_a_non_string_datetime() -> None:
    """A timestamp field must be a string."""
    with pytest.raises(TiApiResponseError, match="last_modified"):
        parse_tariff_summary(
            {
                "tariff_id": "t",
                "name": "Tariff",
                "tariff_type": "static",
                "fuel_type": "E",
                "last_modified": 123,
            }
        )


def test_parse_tariff_summary_rejects_an_invalid_datetime() -> None:
    """Unparseable timestamps are response errors."""
    with pytest.raises(TiApiResponseError, match="last_modified"):
        parse_tariff_summary(
            {
                "tariff_id": "t",
                "name": "Tariff",
                "tariff_type": "static",
                "fuel_type": "E",
                "last_modified": "not-a-date",
            }
        )


def test_parse_tariff_summary_treats_naive_datetimes_as_utc() -> None:
    """A timestamp without a zone is interpreted as UTC."""
    summary = parse_tariff_summary(
        {
            "tariff_id": "t",
            "name": "Tariff",
            "tariff_type": "static",
            "fuel_type": "E",
            "last_modified": "2026-05-10T00:00:00",
        }
    )

    assert summary.last_modified == datetime(2026, 5, 10, 0, 0, tzinfo=UTC)


@pytest.mark.parametrize("green", [{}, "not-a-number"])
def test_parse_percentage_green_treats_unusable_values_as_unknown(
    green: Any,
) -> None:
    """Text and objects are not a usable green percentage."""
    payload = copy.deepcopy(load_fixture("tariff_single.json"))
    payload["percentage_green"] = green

    tariff = parse_tariff("green", payload)

    assert tariff.percentage_green is None


def test_parse_tariff_keeps_only_string_meter_types() -> None:
    """The meter type list is filtered to strings."""
    payload = copy.deepcopy(load_fixture("tariff_single.json"))
    payload["meter_type"] = ["credit", 1, "prepayment"]

    tariff = parse_tariff("meter", payload)

    assert tariff.meter_type == ("credit", "prepayment")


async def test_client_timeout_is_a_connection_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A request that times out is surfaced as a connection error."""
    aioclient_mock.get(
        tariff_detail_url("12750_A_DD_E"), exc=TimeoutError("request timed out")
    )
    client = TiTariffClient(async_get_clientsession(hass))

    with pytest.raises(TiApiConnectionError, match="Timeout"):
        await client.async_get_tariff(SUPPLIER_URL, MPID, "12750_A_DD_E")
