"""Tests for the tariff coordinator's defensive update checks."""

from __future__ import annotations

from dataclasses import replace
from typing import cast

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import UpdateFailed
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ti_tariffs import TiTariffsConfigEntry
from custom_components.ti_tariffs.api import (
    Tariff,
    TariffNotFoundError,
    TiApiConnectionError,
    TiTariffClient,
)
from custom_components.ti_tariffs.const import (
    CONF_FUEL_TYPE,
    FUEL_GAS,
    ISSUE_REGION_MISMATCH,
    ISSUE_SUPPLIER_UNREACHABLE,
    ISSUE_TARIFF_WITHDRAWN,
    DOMAIN,
)
from custom_components.ti_tariffs.coordinator import TiTariffCoordinator
from tests.helpers import entry_data, load_fixture


class _FakeClient:
    """Minimal client that returns one fixed tariff or raises a fixed error."""

    def __init__(self, tariff: Tariff | Exception) -> None:
        self._tariff = tariff

    async def async_get_tariff(
        self, endpoint_url: str, mpid: str, tariff_id: str
    ) -> Tariff:
        if isinstance(self._tariff, Exception):
            raise self._tariff
        return self._tariff


def _coordinator(
    hass: HomeAssistant,
    tariff: Tariff | Exception,
    **entry_overrides: str,
) -> tuple[TiTariffCoordinator, MockConfigEntry]:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Coordinator test",
        data=entry_data(**entry_overrides),
        entry_id="entry_coordinator",
    )
    coordinator = TiTariffCoordinator(
        hass,
        cast(TiTariffsConfigEntry, entry),
        cast(TiTariffClient, _FakeClient(tariff)),
    )
    return coordinator, entry


async def test_fuel_and_flow_must_match_the_entry(hass: HomeAssistant) -> None:
    """A tariff for a different fuel fails the update instead of mispricing it."""
    from custom_components.ti_tariffs.api import parse_tariff

    tariff = parse_tariff("12750_A_DD_E", load_fixture("tariff_single.json"))
    coordinator, _ = _coordinator(hass, tariff, **{CONF_FUEL_TYPE: FUEL_GAS})

    with pytest.raises(UpdateFailed, match="fuel/flow"):
        await coordinator._async_update_data()


async def test_unsupported_tariff_type_fails_the_update(hass: HomeAssistant) -> None:
    """A tariff shape this integration cannot price is rejected."""
    from custom_components.ti_tariffs.api import parse_tariff

    tariff = replace(
        parse_tariff("12750_A_DD_E", load_fixture("tariff_single.json")),
        tariff_type="block",
    )
    coordinator, _ = _coordinator(hass, tariff)

    with pytest.raises(UpdateFailed, match="unsupported type"):
        await coordinator._async_update_data()


async def test_region_mismatch_raises_an_issue(hass: HomeAssistant) -> None:
    """A tariff published for another region is reported as a repair issue."""
    from custom_components.ti_tariffs.api import parse_tariff

    tariff = replace(
        parse_tariff("12750_A_DD_E", load_fixture("tariff_single.json")),
        gsp_group_id="_B",
    )
    coordinator, entry = _coordinator(hass, tariff)

    with pytest.raises(UpdateFailed, match="GSP group"):
        await coordinator._async_update_data()

    issues = ir.async_get(hass).issues
    assert any(
        issue[1] == f"{entry.entry_id}_electricity_import_{ISSUE_REGION_MISMATCH}" for issue in issues
    )


async def test_withdrawn_and_unreachable_issues_are_created(
    hass: HomeAssistant,
) -> None:
    """Client failures are surfaced as the matching repair issues."""
    withdrawn, entry = _coordinator(hass, TariffNotFoundError("gone"))
    with pytest.raises(UpdateFailed):
        await withdrawn._async_update_data()
    assert any(
        issue[1] == f"{entry.entry_id}_electricity_import_{ISSUE_TARIFF_WITHDRAWN}"
        for issue in ir.async_get(hass).issues
    )

    unreachable, entry = _coordinator(hass, TiApiConnectionError("slow"))
    with pytest.raises(UpdateFailed):
        await unreachable._async_update_data()
    assert any(
        issue[1] == f"{entry.entry_id}_electricity_import_{ISSUE_SUPPLIER_UNREACHABLE}"
        for issue in ir.async_get(hass).issues
    )
