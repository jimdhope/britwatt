"""Config flow: postcode -> supply area -> supplier -> static tariff."""

from __future__ import annotations

import logging
from typing import Any

import probatio

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    SupplierEndpoint,
    TariffSummary,
    TariffNotFoundError,
    TiApiError,
    TiTariffClient,
)
from .const import (
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_PAYMENT_METHOD,
    CONF_POSTCODE,
    CONF_SUPPLIER_NAME,
    CONF_SUPPLIER_URL,
    CONF_TARIFF_ID,
    CONF_TARIFF_NAME,
    DOMAIN,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    GSP_GROUP_NAMES,
    PAYMENT_METHOD_NAMES,
    REGISTER_URL,
    TARIFF_TYPE_STATIC,
)
from .region_map import (
    InvalidPostcodeError,
    UnsupportedRegionError,
    normalise_postcode,
    region_for_postcode,
    region_name,
)

_LOGGER = logging.getLogger(__name__)


class TiTariffsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow for a static electricity tariff."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise flow state."""
        self._postcode: str = ""
        self._gsp_group: str = ""
        self._suppliers: list[SupplierEndpoint] = []
        self._supplier: SupplierEndpoint | None = None
        self._tariffs: list[TariffSummary] = []

    @property
    def _client(self) -> TiTariffClient:
        return TiTariffClient(async_get_clientsession(self.hass))

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for the property postcode."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                postcode = normalise_postcode(str(user_input[CONF_POSTCODE]))
                gsp_group = region_for_postcode(postcode)
            except InvalidPostcodeError:
                errors["base"] = "invalid_postcode"
            except UnsupportedRegionError:
                errors["base"] = "unsupported_region"
            else:
                self._postcode = postcode
                self._gsp_group = gsp_group
                try:
                    suppliers = await self._client.async_get_suppliers(REGISTER_URL)
                except TiApiError as err:
                    _LOGGER.warning("Could not read supplier register: %s", err)
                    errors["base"] = "cannot_connect"
                else:
                    self._suppliers = [supplier for supplier in suppliers if supplier.active]
                    if not self._suppliers:
                        errors["base"] = "no_suppliers"
                    else:
                        return await self.async_step_region()

        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_POSTCODE, default=self._postcode): TextSelector(
                        TextSelectorConfig(
                            type=TextSelectorType.TEXT,
                            autocomplete="postal-code",
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={"example": "SW1A 1AA"},
        )

    async def async_step_region(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm (or correct) the detected electricity supply area."""
        if user_input is not None:
            self._gsp_group = str(user_input[CONF_GSP_GROUP])
            return await self.async_step_supplier()

        return self.async_show_form(
            step_id="region",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_GSP_GROUP, default=self._gsp_group
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(
                                    value=gsp_group, label=f"{name} ({gsp_group})"
                                )
                                for gsp_group, name in GSP_GROUP_NAMES.items()
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            ),
            description_placeholders={
                "postcode": self._postcode,
                "detected_region": region_name(self._gsp_group),
                "detected_gsp_group": self._gsp_group,
            },
        )

    async def async_step_supplier(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a supplier from the register."""
        errors: dict[str, str] = {}
        if user_input is not None:
            mpid = str(user_input[CONF_MPID])
            supplier = next(
                (candidate for candidate in self._suppliers if candidate.mpid == mpid),
                None,
            )
            if supplier is None:
                errors["base"] = "unknown"
            else:
                try:
                    tariffs = await self._async_get_tariffs(supplier)
                except TiApiError as err:
                    _LOGGER.warning(
                        "Could not read tariffs from %s: %s", supplier.mpid, err
                    )
                    errors["base"] = "cannot_connect"
                else:
                    if not tariffs:
                        errors["base"] = "no_tariffs"
                    else:
                        self._supplier = supplier
                        self._tariffs = tariffs
                        return await self.async_step_tariff()

        return self.async_show_form(
            step_id="supplier",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_MPID): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(
                                    value=supplier.mpid,
                                    label=(
                                        f"{supplier.company_legal_name} "
                                        f"({supplier.mpid})"
                                    ),
                                )
                                for supplier in self._suppliers
                            ],
                            mode=SelectSelectorMode.DROPDOWN,
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={
                "region": region_name(self._gsp_group),
                "gsp_group": self._gsp_group,
            },
        )

    async def async_step_tariff(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick one of the supplier's static import electricity tariffs."""
        errors: dict[str, str] = {}
        if user_input is not None:
            tariff_id = str(user_input[CONF_TARIFF_ID])
            summary = next(
                (tariff for tariff in self._tariffs if tariff.tariff_id == tariff_id),
                None,
            )
            if summary is None or self._supplier is None:
                errors["base"] = "unknown"
            else:
                try:
                    tariff = await self._client.async_get_tariff(
                        self._supplier.url, self._supplier.mpid, tariff_id
                    )
                except TariffNotFoundError:
                    errors["base"] = "tariff_not_found"
                except TiApiError as err:
                    _LOGGER.warning(
                        "Could not read tariff %s: %s", tariff_id, err
                    )
                    errors["base"] = "cannot_connect"
                else:
                    if (
                        tariff.tariff_type != TARIFF_TYPE_STATIC
                        or tariff.fuel_type != FUEL_ELECTRICITY
                        or tariff.energy_flow != ENERGY_FLOW_IMPORT
                    ):
                        errors["base"] = "not_supported"
                    else:
                        await self.async_set_unique_id(
                            "|".join(
                                (
                                    self._postcode.replace(" ", ""),
                                    self._supplier.mpid,
                                    tariff_id,
                                )
                            )
                        )
                        self._abort_if_unique_id_configured()
                        return self.async_create_entry(
                            title=(
                                f"{self._postcode} "
                                f"{self._supplier.company_legal_name} "
                                f"{tariff.name}"
                            ),
                            data={
                                CONF_POSTCODE: self._postcode,
                                CONF_GSP_GROUP: self._gsp_group,
                                CONF_MPID: self._supplier.mpid,
                                CONF_SUPPLIER_NAME: self._supplier.company_legal_name,
                                CONF_SUPPLIER_URL: self._supplier.url,
                                CONF_TARIFF_ID: tariff_id,
                                CONF_TARIFF_NAME: tariff.name,
                                CONF_PAYMENT_METHOD: tariff.payment_method,
                            },
                        )

        return self.async_show_form(
            step_id="tariff",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_TARIFF_ID): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(
                                    value=tariff_id, label=label
                                )
                                for tariff_id, label in self._tariff_options()
                            ],
                            mode=SelectSelectorMode.LIST,
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={
                "supplier": (
                    self._supplier.company_legal_name
                    if self._supplier is not None
                    else ""
                ),
                "region": region_name(self._gsp_group),
                "count": str(len(self._tariffs)),
            },
        )

    async def _async_get_tariffs(
        self, supplier: SupplierEndpoint
    ) -> list[TariffSummary]:
        """Fetch and filter the supplier's static import electricity tariffs."""
        summaries = await self._client.async_get_tariffs(
            supplier.url,
            supplier.mpid,
            fuel_type=FUEL_ELECTRICITY,
            gsp_group_id=self._gsp_group,
            energy_flow=ENERGY_FLOW_IMPORT,
        )
        filtered = [
            summary
            for summary in summaries
            if summary.tariff_type == TARIFF_TYPE_STATIC
            and summary.fuel_type == FUEL_ELECTRICITY
            and summary.energy_flow == ENERGY_FLOW_IMPORT
            and summary.gsp_group_id in (None, self._gsp_group)
        ]
        # Defensive de-duplication: the key is (MPID, tariff_id), and some
        # suppliers repeat rows in the summary.
        unique = {summary.tariff_id: summary for summary in filtered}
        return sorted(unique.values(), key=lambda summary: summary.name.lower())

    def _tariff_options(self) -> list[tuple[str, str]]:
        """Return tariff selector options with unique labels.

        Names are not unique in TI data, so the tariff id is appended when the
        name plus payment method would otherwise collide.
        """
        base_labels: dict[str, str] = {}
        for tariff in self._tariffs:
            payment_method = (
                PAYMENT_METHOD_NAMES.get(tariff.payment_method, tariff.payment_method)
                if tariff.payment_method is not None
                else "unknown payment"
            )
            base_labels[tariff.tariff_id] = f"{tariff.name} ({payment_method})"
        counts: dict[str, int] = {}
        for label in base_labels.values():
            counts[label] = counts.get(label, 0) + 1
        return [
            (
                tariff_id,
                label if counts[label] == 1 else f"{label} - {tariff_id}",
            )
            for tariff_id, label in base_labels.items()
        ]
