"""Config-flow error paths and translation coverage."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any, cast

from homeassistant.config_entries import ConfigFlowResult
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.selector import SelectOptionDict
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
)

from custom_components.ti_tariffs.config_flow import TiTariffsConfigFlow
from custom_components.ti_tariffs.const import (
    CONF_ENERGY_FLOW,
    CONF_FUEL_TYPE,
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_POSTCODE,
    CONF_SUPPLIES,
    CONF_TARIFF_ID,
    DOMAIN,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
)
from tests.helpers import (
    MPID,
    entry_data,
    entry_unique_id,
    load_fixture,
    mock_register,
    mock_tariff_detail,
    mock_tariff_list,
)


async def _start(hass: HomeAssistant) -> ConfigFlowResult:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "NR1 1AA"}
    )


async def _advance_to_tariff(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> ConfigFlowResult:
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock)
    result = await _start(hass)
    assert result["step_id"] == "region"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    assert result["step_id"] == "supplies"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    assert result["step_id"] == "supplier"
    return await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MPID: MPID}
    )


async def test_unknown_supplier_selection_is_rejected(
    hass: HomeAssistant,
) -> None:
    """A supplier missing from the in-memory register is rejected defensively."""
    flow = TiTariffsConfigFlow()
    flow.hass = hass
    flow.flow_id = "test-supplier"
    flow.context = cast(Any, {"source": "user", "flow_id": "test-supplier"})

    result = await flow.async_step_supplier({CONF_MPID: "NOPE"})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplier"
    assert result["errors"] == {"base": "unknown"}


async def test_unknown_tariff_selection_is_rejected(
    hass: HomeAssistant,
) -> None:
    """A tariff id missing from the offered list is rejected defensively."""
    flow = TiTariffsConfigFlow()
    flow.hass = hass
    flow.flow_id = "test-tariff"
    flow.context = cast(Any, {"source": "user", "flow_id": "test-tariff"})

    result = await flow.async_step_tariff({CONF_TARIFF_ID: "not-offered"})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tariff"
    assert result["errors"] == {"base": "unknown"}



async def test_unknown_supply_slug_is_rejected(hass: HomeAssistant) -> None:
    """A supply slug outside the offered three ticks nothing valid."""
    flow = TiTariffsConfigFlow()
    flow.hass = hass
    flow.flow_id = "test-supplies"
    flow.context = cast(Any, {"source": "user", "flow_id": "test-supplies"})

    result = await flow.async_step_supplies({CONF_SUPPLIES: ["gas_export"]})

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "supplies"
    assert result["errors"] == {"base": "no_supplies_selected"}


async def test_tariff_detail_server_error_is_reported(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A supplier error while reading the detail returns cannot_connect."""
    result = await _advance_to_tariff(hass, aioclient_mock)
    mock_tariff_detail(aioclient_mock, "12750_A_DD_E", status=500)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TARIFF_ID: "12750_A_DD_E"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tariff"
    assert result["errors"] == {"base": "cannot_connect"}


async def test_tariff_with_the_wrong_fuel_is_rejected(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A detail payload that does not match the chosen fuel is not supported."""
    result = await _advance_to_tariff(hass, aioclient_mock)
    mock_tariff_detail(
        aioclient_mock, "12750_A_DD_E", payload=load_fixture("tariff_gas.json")
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_TARIFF_ID: "12750_A_DD_E"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "tariff"
    assert result["errors"] == {"base": "not_supported"}


async def test_reconfigure_invalid_postcode_falls_back_to_entry_postcode(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A failed reconfigure keeps the entry postcode as the form default."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Existing",
        data=entry_data(),
        unique_id=entry_unique_id(),
        entry_id="reconfigure_entry",
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "reconfigure", "entry_id": entry.entry_id},
    )
    assert result["step_id"] == "user"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_POSTCODE: "nope"}
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"
    assert result["errors"] == {"base": "invalid_postcode"}


async def test_reconfigure_entry_without_postcode_shows_empty_default(
    hass: HomeAssistant,
) -> None:
    """An entry that lost its stored postcode still opens the postcode form."""
    data = entry_data()
    data.pop(CONF_POSTCODE)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="No postcode",
        data=data,
        unique_id=entry_unique_id(),
        entry_id="reconfigure_no_postcode",
    )
    entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "reconfigure", "entry_id": entry.entry_id},
    )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"


async def test_reconfigure_without_an_entry_id_aborts(hass: HomeAssistant) -> None:
    """A reconfigure flow without an entry id aborts defensively."""
    flow = TiTariffsConfigFlow()
    flow.hass = hass
    flow.flow_id = "test-reconfigure"
    flow.context = cast(Any, {"source": "reconfigure", "flow_id": "test-reconfigure"})

    result = await flow.async_step_reconfigure()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unknown"


async def test_reconfigure_with_an_unknown_entry_aborts(
    hass: HomeAssistant,
) -> None:
    """A reconfigure flow for a missing entry aborts cleanly."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "reconfigure", "entry_id": "does-not-exist"},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "unknown"


async def test_flow_labels_are_translated(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Fuel, direction, region and tariff labels come from strings.json."""
    mock_register(aioclient_mock)
    mock_tariff_list(aioclient_mock)

    result = await _start(hass)
    placeholders = result["description_placeholders"]
    assert placeholders is not None
    assert placeholders["detected_region"] == "Eastern"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_GSP_GROUP: "a"}
    )
    assert result["step_id"] == "supplies"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_SUPPLIES: ["electricity_import"]}
    )
    placeholders = result["description_placeholders"]
    assert placeholders is not None
    assert placeholders["supply"] == "Electricity import"

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_MPID: MPID}
    )
    data_schema = result["data_schema"]
    assert data_schema is not None
    options = cast(
        Sequence[SelectOptionDict],
        next(iter(data_schema.schema.values())).config["options"],
    )
    labels = [option["label"] for option in options]
    assert any("(direct debit, static)" in label for label in labels)
