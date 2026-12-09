"""Config flow: postcode -> region -> fuel -> supplier -> tariff."""

from __future__ import annotations

import logging
from typing import Any, Final

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)
from homeassistant.helpers.translation import async_get_translations

from .api import (
    SupplierEndpoint,
    Tariff,
    TariffNotFoundError,
    TariffSummary,
    TiApiError,
    TiTariffClient,
)
from .const import (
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
    GSP_GROUP_NAMES,
    REGISTER_URL,
    TARIFF_TYPE_DYNAMIC,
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


def _build_unique_id(postcode: str, mpid: str, tariff_id: str) -> str:
    return "|".join((postcode.replace(" ", ""), mpid, tariff_id))


#: Selector option values double as translation keys, so they must be
#: lowercase slugs; the TI API codes are what is stored and sent to suppliers.
_FUEL_BY_SLUG: Final = {"electricity": FUEL_ELECTRICITY, "gas": FUEL_GAS}
_FLOW_BY_SLUG: Final = {"import": ENERGY_FLOW_IMPORT, "export": ENERGY_FLOW_EXPORT}
_SLUG_BY_FUEL: Final = {code: slug for slug, code in _FUEL_BY_SLUG.items()}
_SLUG_BY_FLOW: Final = {code: slug for slug, code in _FLOW_BY_SLUG.items()}


def _gsp_slug(gsp_group: str) -> str:
    """Return the selector slug for a GSP group id (_A becomes a)."""
    return gsp_group.removeprefix("_").lower()


def _gsp_from_slug(slug: str) -> str:
    """Return the GSP group id for a selector slug (a becomes _A)."""
    return f"_{slug.upper()}"


class TiTariffsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow for a tariff entry."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise flow state."""
        self._postcode: str = ""
        self._gsp_group: str = ""
        self._fuel_type: str = FUEL_ELECTRICITY
        self._energy_flow: str = ENERGY_FLOW_IMPORT
        self._suppliers: list[SupplierEndpoint] = []
        self._supplier: SupplierEndpoint | None = None
        self._tariffs: list[TariffSummary] = []
        self._reconfigure_entry: ConfigEntry | None = None
        self._translations: dict[str, str] | None = None

    @property
    def _client(self) -> TiTariffClient:
        return TiTariffClient(async_get_clientsession(self.hass))

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> TiTariffsOptionsFlow:
        """Create the options flow."""
        return TiTariffsOptionsFlow()

    async def _async_selector_labels(self, key: str) -> dict[str, str]:
        """Return translated selector option labels keyed by option value."""
        if self._translations is None:
            self._translations = await async_get_translations(
                self.hass,
                self.hass.config.language,
                "selector",
                [DOMAIN],
            )
        prefix = f"component.{DOMAIN}.selector.{key}.options."
        return {
            name.removeprefix(prefix): label
            for name, label in self._translations.items()
            if name.startswith(prefix)
        }

    async def _async_region_label(self, gsp_group: str) -> str:
        """Return the translated name of a supply area."""
        labels = await self._async_selector_labels("gsp_group")
        return labels.get(_gsp_slug(gsp_group)) or region_name(gsp_group)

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
                return await self.async_step_fuel()

        default_postcode = self._postcode
        if not default_postcode and self._reconfigure_entry is not None:
            default_postcode = str(
                self._reconfigure_entry.data.get(CONF_POSTCODE, "")
            )
        return self.async_show_form(
            step_id="user",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_POSTCODE, default=default_postcode): TextSelector(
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

    async def async_step_fuel(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which fuel and direction this tariff is for."""
        errors: dict[str, str] = {}
        if user_input is not None:
            fuel_type = _FUEL_BY_SLUG[str(user_input[CONF_FUEL_TYPE])]
            energy_flow = _FLOW_BY_SLUG[
                str(user_input.get(CONF_ENERGY_FLOW, "import"))
            ]
            if fuel_type == FUEL_GAS and energy_flow == ENERGY_FLOW_EXPORT:
                errors["base"] = "gas_export_not_supported"
            else:
                self._fuel_type = fuel_type
                self._energy_flow = energy_flow
                try:
                    suppliers = await self._client.async_get_suppliers(REGISTER_URL)
                except TiApiError as err:
                    _LOGGER.warning("Could not read supplier register: %s", err)
                    errors["base"] = "cannot_connect"
                else:
                    self._suppliers = [s for s in suppliers if s.active]
                    if not self._suppliers:
                        errors["base"] = "no_suppliers"
                    else:
                        return await self.async_step_region()

        default_fuel = _SLUG_BY_FUEL[self._fuel_type]
        default_flow = _SLUG_BY_FLOW[self._energy_flow]
        if self._reconfigure_entry is not None:
            default_fuel = _SLUG_BY_FUEL.get(
                str(self._reconfigure_entry.data.get(CONF_FUEL_TYPE, self._fuel_type)),
                default_fuel,
            )
            default_flow = _SLUG_BY_FLOW.get(
                str(
                    self._reconfigure_entry.data.get(
                        CONF_ENERGY_FLOW, self._energy_flow
                    )
                ),
                default_flow,
            )
        return self.async_show_form(
            step_id="fuel",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_FUEL_TYPE, default=default_fuel): SelectSelector(
                        SelectSelectorConfig(
                            options=list(_FUEL_BY_SLUG),
                            mode=SelectSelectorMode.LIST,
                            translation_key="fuel_type",
                        )
                    ),
                    probatio.Required(CONF_ENERGY_FLOW, default=default_flow): SelectSelector(
                        SelectSelectorConfig(
                            options=list(_FLOW_BY_SLUG),
                            mode=SelectSelectorMode.LIST,
                            translation_key="energy_flow",
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={"postcode": self._postcode},
        )

    async def async_step_region(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm (or correct) the detected supply area."""
        if user_input is not None:
            self._gsp_group = _gsp_from_slug(str(user_input[CONF_GSP_GROUP]))
            return await self.async_step_supplier()

        return self.async_show_form(
            step_id="region",
            data_schema=probatio.Schema(
                {
                    probatio.Required(
                        CONF_GSP_GROUP, default=_gsp_slug(self._gsp_group)
                    ): SelectSelector(
                        SelectSelectorConfig(
                            options=[_gsp_slug(group) for group in GSP_GROUP_NAMES],
                            mode=SelectSelectorMode.DROPDOWN,
                            translation_key="gsp_group",
                        )
                    ),
                }
            ),
            description_placeholders={
                "postcode": self._postcode,
                "detected_region": await self._async_region_label(self._gsp_group),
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

        fuel_labels = await self._async_selector_labels("fuel_type")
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
                "region": await self._async_region_label(self._gsp_group),
                "gsp_group": self._gsp_group,
                "fuel": fuel_labels.get(
                    _SLUG_BY_FUEL[self._fuel_type], _SLUG_BY_FUEL[self._fuel_type]
                ),
            },
        )

    async def async_step_tariff(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick one of the supplier's tariffs for the selected fuel/flow."""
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
                    _LOGGER.warning("Could not read tariff %s: %s", tariff_id, err)
                    errors["base"] = "cannot_connect"
                else:
                    if not self._is_supported(tariff):
                        errors["base"] = "not_supported"
                    else:
                        return await self._async_finish(tariff)

        fuel_labels = await self._async_selector_labels("fuel_type")
        flow_labels = await self._async_selector_labels("energy_flow")
        return self.async_show_form(
            step_id="tariff",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_TARIFF_ID): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=tariff_id, label=label)
                                for tariff_id, label in await self._tariff_options()
                            ],
                            mode=SelectSelectorMode.LIST,
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={
                "supplier": (
                    self._supplier.company_legal_name if self._supplier is not None else ""
                ),
                "region": await self._async_region_label(self._gsp_group),
                "count": str(len(self._tariffs)),
                "fuel": fuel_labels.get(
                    _SLUG_BY_FUEL[self._fuel_type], _SLUG_BY_FUEL[self._fuel_type]
                ),
                "flow": flow_labels.get(
                    _SLUG_BY_FLOW[self._energy_flow], _SLUG_BY_FLOW[self._energy_flow]
                ).lower(),
            },
        )

    def _is_supported(self, tariff: Tariff) -> bool:
        return (
            tariff.tariff_type in (TARIFF_TYPE_STATIC, TARIFF_TYPE_DYNAMIC)
            and tariff.fuel_type == self._fuel_type
            and tariff.energy_flow == self._energy_flow
        )

    async def _async_finish(self, tariff: Tariff) -> ConfigFlowResult:
        assert self._supplier is not None
        await self.async_set_unique_id(
            _build_unique_id(self._postcode, self._supplier.mpid, tariff.tariff_id)
        )
        if self._reconfigure_entry is None:
            self._abort_if_unique_id_configured()
        else:
            self._abort_if_unique_id_configured(reload_on_update=False)

        data = {
            CONF_POSTCODE: self._postcode,
            CONF_GSP_GROUP: self._gsp_group,
            CONF_MPID: self._supplier.mpid,
            CONF_SUPPLIER_NAME: self._supplier.company_legal_name,
            CONF_SUPPLIER_URL: self._supplier.url,
            CONF_TARIFF_ID: tariff.tariff_id,
            CONF_TARIFF_NAME: tariff.name,
            CONF_PAYMENT_METHOD: tariff.payment_method,
            CONF_FUEL_TYPE: self._fuel_type,
            CONF_ENERGY_FLOW: self._energy_flow,
            CONF_TARIFF_TYPE: tariff.tariff_type,
        }
        title = (
            f"{self._postcode} {self._supplier.company_legal_name} {tariff.name}"
        )
        if self._reconfigure_entry is not None:
            return self.async_update_reload_and_abort(
                self._reconfigure_entry,
                data_updates=data,
                title=title,
            )
        return self.async_create_entry(title=title, data=data)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure an existing entry."""
        entry_id = self.context.get("entry_id")
        if entry_id is None:
            return self.async_abort(reason="unknown")
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None:
            return self.async_abort(reason="unknown")
        self._reconfigure_entry = entry
        self._postcode = str(entry.data.get(CONF_POSTCODE, ""))
        self._gsp_group = str(entry.data.get(CONF_GSP_GROUP, "_A"))
        self._fuel_type = str(entry.data.get(CONF_FUEL_TYPE, FUEL_ELECTRICITY))
        self._energy_flow = str(entry.data.get(CONF_ENERGY_FLOW, ENERGY_FLOW_IMPORT))
        return await self.async_step_user()

    async def _async_get_tariffs(
        self, supplier: SupplierEndpoint
    ) -> list[TariffSummary]:
        """Fetch and filter the supplier's tariffs for the selected fuel/flow."""
        summaries = await self._client.async_get_tariffs(
            supplier.url,
            supplier.mpid,
            fuel_type=self._fuel_type,
            gsp_group_id=self._gsp_group,
            energy_flow=self._energy_flow,
        )
        filtered = [
            summary
            for summary in summaries
            if summary.tariff_type in (TARIFF_TYPE_STATIC, TARIFF_TYPE_DYNAMIC)
            and summary.fuel_type == self._fuel_type
            and summary.energy_flow == self._energy_flow
            and summary.gsp_group_id in (None, self._gsp_group)
        ]
        # The key is (MPID, tariff_id); suppliers may repeat rows in the summary.
        unique = {summary.tariff_id: summary for summary in filtered}
        return sorted(
            unique.values(),
            key=lambda summary: (summary.name.lower(), summary.tariff_type, summary.tariff_id),
        )

    async def _tariff_options(self) -> list[tuple[str, str]]:
        """Return tariff selector options with unique labels."""
        payment_labels = await self._async_selector_labels("payment_method")
        type_labels = await self._async_selector_labels("tariff_type")
        base_labels: dict[str, str] = {}
        for tariff in self._tariffs:
            payment_method = payment_labels.get(
                tariff.payment_method or "unknown",
                tariff.payment_method or "unknown",
            )
            type_label = type_labels.get(tariff.tariff_type, tariff.tariff_type)
            base_labels[tariff.tariff_id] = (
                f"{tariff.name} ({payment_method}, {type_label})"
            )
        counts: dict[str, int] = {}
        for label in base_labels.values():
            counts[label] = counts.get(label, 0) + 1
        return [
            (tariff_id, label if counts[label] == 1 else f"{label} - {tariff_id}")
            for tariff_id, label in base_labels.items()
        ]


class TiTariffsOptionsFlow(OptionsFlow):
    """Options flow for per-entry VAT."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage options."""
        if user_input is not None:
            return self.async_create_entry(
                title="", data={CONF_VAT_RATE: float(user_input[CONF_VAT_RATE])}
            )

        current = float(self.config_entry.options.get(CONF_VAT_RATE, DEFAULT_VAT_RATE))
        return self.async_show_form(
            step_id="init",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_VAT_RATE, default=current): NumberSelector(
                        NumberSelectorConfig(
                            min=0,
                            max=1,
                            step=0.001,
                            mode=NumberSelectorMode.BOX,
                        )
                    )
                }
            ),
            description_placeholders={"default_vat": "0.05"},
        )
