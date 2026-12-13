"""Tests for the price-change event entity."""

from __future__ import annotations

from typing import Any

from homeassistant.const import STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.const import DOMAIN, TARIFF_TYPE_DYNAMIC
from custom_components.ti_tariffs.coordinator import price_signature
from tests.helpers import (
    entry_unique_id,
    load_fixture,
    mock_tariff_detail,
    property_entry_data,
    supply_data,
)

ENTRY_ID = "entry_event"
TARIFF_ID = "12750_A_DD_E"


async def _setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    payload: dict[str, Any],
    *,
    tariff_type: str = "static",
) -> MockConfigEntry:
    mock_tariff_detail(aioclient_mock, TARIFF_ID, payload=payload)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="NR1 1AA — Sample Supplier",
        data=property_entry_data(supplies=[supply_data(tariff_type=tariff_type)]),
        unique_id=entry_unique_id(TARIFF_ID),
        entry_id=ENTRY_ID,
        version=2,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


async def _refetch(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    entry: MockConfigEntry,
    payload: dict[str, Any],
) -> None:
    aioclient_mock.clear_requests()
    mock_tariff_detail(aioclient_mock, TARIFF_ID, payload=payload)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


def _event_entity_id(hass: HomeAssistant) -> str | None:
    return er.async_get(hass).async_get_entity_id(
        "event", DOMAIN, f"{ENTRY_ID}_electricity_import_price_change"
    )


async def test_static_supply_gets_an_event_entity_that_starts_quiet(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The first fetch has nothing to compare with, so no event fires."""
    await _setup(hass, aioclient_mock, load_fixture("tariff_single.json"))

    entity_id = _event_entity_id(hass)
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNKNOWN
    assert state.attributes["event_types"] == ["prices_changed"]
    assert state.attributes["friendly_name"].endswith("Electricity price change")


async def test_price_change_fires_one_event_with_old_and_new_prices(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A new unit price fires prices_changed, with prices including VAT."""
    entry = await _setup(hass, aioclient_mock, load_fixture("tariff_single.json"))
    entity_id = _event_entity_id(hass)
    assert entity_id is not None

    changed = load_fixture("tariff_single.json")
    changed["rates"][0]["unit_price"] = "0.26000"
    changed["standing_charge"] = "0.55000"
    await _refetch(hass, aioclient_mock, entry, changed)

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state != STATE_UNKNOWN
    assert state.attributes["event_type"] == "prices_changed"
    assert state.attributes["tariff_id"] == TARIFF_ID
    assert state.attributes["previous_unit_rate"] == 0.25788  # 0.24560 * 1.05
    assert state.attributes["unit_rate"] == 0.273  # 0.26000 * 1.05
    assert state.attributes["previous_standing_charge"] == 0.54214  # 0.51632 * 1.05
    assert state.attributes["standing_charge"] == 0.5775  # 0.55000 * 1.05
    fired_at = state.state

    # Fetching the same prices again does not fire a second event.
    await _refetch(hass, aioclient_mock, entry, changed)
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == fired_at


async def test_unchanged_prices_do_not_fire(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A new last_modified alone, with the same prices, is not a change."""
    entry = await _setup(hass, aioclient_mock, load_fixture("tariff_single.json"))
    entity_id = _event_entity_id(hass)
    assert entity_id is not None

    touched = load_fixture("tariff_single.json")
    touched["last_modified"] = "2026-06-01T00:00:00Z"
    await _refetch(hass, aioclient_mock, entry, touched)

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == STATE_UNKNOWN


async def test_a_failed_fetch_in_between_still_reports_the_change(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The comparison is with the last good fetch, not the failed one."""
    entry = await _setup(hass, aioclient_mock, load_fixture("tariff_single.json"))
    entity_id = _event_entity_id(hass)
    assert entity_id is not None

    aioclient_mock.clear_requests()
    mock_tariff_detail(aioclient_mock, TARIFF_ID, status=500)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()

    changed = load_fixture("tariff_single.json")
    changed["rates"][0]["unit_price"] = "0.20000"
    await _refetch(hass, aioclient_mock, entry, changed)

    state = hass.states.get(entity_id)
    assert state is not None
    assert state.attributes["event_type"] == "prices_changed"
    assert state.attributes["unit_rate"] == 0.21


async def test_dynamic_supply_has_no_event_entity(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Dynamic tariffs publish new window prices daily, so no event entity."""
    await _setup(
        hass,
        aioclient_mock,
        load_fixture("tariff_dynamic.json"),
        tariff_type=TARIFF_TYPE_DYNAMIC,
    )
    assert _event_entity_id(hass) is None


async def test_event_entity_is_removed_when_the_supply_turns_dynamic(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A supply changed to a dynamic tariff loses its event entity."""
    entry = await _setup(hass, aioclient_mock, load_fixture("tariff_single.json"))
    assert _event_entity_id(hass) is not None

    aioclient_mock.clear_requests()
    mock_tariff_detail(aioclient_mock, TARIFF_ID, payload=load_fixture("tariff_dynamic.json"))
    hass.config_entries.async_update_entry(
        entry,
        data=property_entry_data(supplies=[supply_data(tariff_type=TARIFF_TYPE_DYNAMIC)]),
    )
    await hass.async_block_till_done()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()

    assert _event_entity_id(hass) is None


def test_missing_standing_charge_is_reported_as_none() -> None:
    """A tariff that publishes no standing charge reports None, not 0."""
    from custom_components.ti_tariffs.event import _with_vat  # noqa: PLC0415

    assert _with_vat(None, 0.05) is None


def test_signature_ignores_window_times_but_not_prices() -> None:
    """Moving rate windows forward is not a price change; a new price is."""
    from custom_components.ti_tariffs.api import parse_tariff  # noqa: PLC0415

    base = load_fixture("tariff_single.json")
    moved = load_fixture("tariff_single.json")
    moved["rates"][0]["valid_from"] = "2026-07-01T00:00:00Z"
    repriced = load_fixture("tariff_single.json")
    repriced["rates"][0]["unit_price"] = "0.30000"

    def sig(payload: dict[str, Any]) -> Any:
        return price_signature(parse_tariff(TARIFF_ID, payload))

    assert sig(base) == sig(moved)
    assert sig(base) != sig(repriced)
