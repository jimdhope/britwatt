"""Config flow: postcode -> region -> supplies -> supplier/tariff per supply."""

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
from homeassistant.helpers.issue_registry import async_delete_issue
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
    CONF_CHANGE_SUPPLIES,
    CONF_ENERGY_FLOW,
    CONF_FUEL_TYPE,
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_POSTCODE,
    CONF_SUPPLIES,
    CONF_TARIFF_ID,
    CONF_VAT_RATE,
    DEFAULT_VAT_RATE,
    DOMAIN,
    ENERGY_FLOW_EXPORT,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    GSP_GROUP_NAMES,
    ISSUE_TYPES,
    REGISTER_URL,
    SupplyKey,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
    build_supply,
    entry_supplies,
    entry_title,
    supply_issue_id,
    supply_key,
)
from .region_map import (
    InvalidPostcodeError,
    UnsupportedRegionError,
    normalise_postcode,
    region_for_postcode,
    region_name,
)

_LOGGER = logging.getLogger(__name__)


def _build_unique_id(postcode: str) -> str:
    """Return the unique id for a property entry: the postcode without spaces."""
    return postcode.replace(" ", "")


#: Selector option values double as translation keys, so they must be
#: lowercase slugs; the TI API codes are what is stored and sent to suppliers.
#: Gas export is not offered because it does not exist.
_SUPPLY_BY_SLUG: Final = {
    "gas": (FUEL_GAS, ENERGY_FLOW_IMPORT),
    "electricity_import": (FUEL_ELECTRICITY, ENERGY_FLOW_IMPORT),
    "electricity_export": (FUEL_ELECTRICITY, ENERGY_FLOW_EXPORT),
}
_SLUG_BY_SUPPLY: Final = {pair: slug for slug, pair in _SUPPLY_BY_SLUG.items()}


def _gsp_slug(gsp_group: str) -> str:
    """Return the selector slug for a GSP group id (_A becomes a)."""
    return gsp_group.removeprefix("_").lower()


def _gsp_from_slug(slug: str) -> str:
    """Return the GSP group id for a selector slug (a becomes _A)."""
    return f"_{slug.upper()}"


class TiTariffsConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the config flow for a property entry."""

    VERSION = 2

    def __init__(self) -> None:
        """Initialise flow state."""
        self._postcode: str = ""
        self._gsp_group: str = ""
        self._fuel_type: str = FUEL_ELECTRICITY
        self._energy_flow: str = ENERGY_FLOW_IMPORT
        self._suppliers: list[SupplierEndpoint] = []
        self._supplier: SupplierEndpoint | None = None
        self._tariffs: list[TariffSummary] = []
        self._pending_supplies: list[tuple[str, str]] = []
        self._current_supply: int = 0
        self._completed_supplies: list[dict[str, Any]] = []
        self._default_supply_slugs: list[str] = []
        self._existing_supplies: list[dict[str, Any]] = []
        self._selected_supplies: list[tuple[str, str]] = []
        self._kept_supplies: list[dict[str, Any]] = []
        self._removed_supply_keys: list[SupplyKey] = []
        self._changed_supply_keys: list[SupplyKey] = []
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

    async def _async_supply_label(self) -> str:
        """Return the translated label of the supply currently being picked."""
        labels = await self._async_selector_labels("supplies")
        slug = _SLUG_BY_SUPPLY[(self._fuel_type, self._energy_flow)]
        return labels.get(slug, slug)

    def _async_postcode_in_use(
        self, postcode: str, *, exclude_entry_id: str | None = None
    ) -> bool:
        """Return True when another entry already covers this postcode."""
        normalised = postcode.replace(" ", "").upper()
        return any(
            existing.entry_id != exclude_entry_id
            and str(existing.data.get(CONF_POSTCODE, "")).replace(" ", "").upper()
            == normalised
            for existing in self.hass.config_entries.async_entries(DOMAIN)
        )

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
                exclude_entry_id = (
                    self._reconfigure_entry.entry_id
                    if self._reconfigure_entry is not None
                    else None
                )
                if self._async_postcode_in_use(
                    postcode, exclude_entry_id=exclude_entry_id
                ):
                    return self.async_abort(reason="already_configured")
                self._postcode = postcode
                self._gsp_group = gsp_group
                return await self.async_step_region()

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

    async def async_step_region(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Confirm (or correct) the detected supply area."""
        if user_input is not None:
            self._gsp_group = _gsp_from_slug(str(user_input[CONF_GSP_GROUP]))
            return await self.async_step_supplies()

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

    async def async_step_supplies(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask which supplies the property has, then load the supplier register."""
        errors: dict[str, str] = {}
        defaults = list(self._default_supply_slugs)
        if user_input is not None:
            ticked = user_input.get(CONF_SUPPLIES) or []
            selected = [slug for slug in _SUPPLY_BY_SLUG if slug in ticked]
            if not selected:
                errors["base"] = "no_supplies_selected"
            else:
                defaults = selected
                self._selected_supplies = [_SUPPLY_BY_SLUG[slug] for slug in selected]
                if self._reconfigure_entry is not None:
                    # Reconfigure: added supplies are picked next, kept
                    # supplies may be re-picked, unticked ones are removed.
                    existing_keys = {
                        supply_key(supply) for supply in self._existing_supplies
                    }
                    if any(
                        pair in existing_keys for pair in self._selected_supplies
                    ):
                        return await self.async_step_change_supplies()
                    return await self.async_step_change_supplies(
                        {CONF_CHANGE_SUPPLIES: []}
                    )
                error = await self._async_load_register()
                if error is not None:
                    errors["base"] = error
                else:
                    self._pending_supplies = list(self._selected_supplies)
                    self._current_supply = 0
                    self._completed_supplies = []
                    self._activate_current_supply()
                    return await self.async_step_supplier()

        return self.async_show_form(
            step_id="supplies",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_SUPPLIES, default=defaults): SelectSelector(
                        SelectSelectorConfig(
                            options=list(_SUPPLY_BY_SLUG),
                            mode=SelectSelectorMode.LIST,
                            multiple=True,
                            translation_key="supplies",
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={
                "postcode": self._postcode,
                "region": await self._async_region_label(self._gsp_group),
            },
        )

    async def _async_load_register(self) -> str | None:
        """Load the active suppliers; return a form error key on failure."""
        try:
            suppliers = await self._client.async_get_suppliers(REGISTER_URL)
        except TiApiError as err:
            _LOGGER.warning("Could not read supplier register: %s", err)
            return "cannot_connect"
        self._suppliers = [supplier for supplier in suppliers if supplier.active]
        if not self._suppliers:
            return "no_suppliers"
        return None

    async def async_step_change_supplies(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure only: choose which kept supplies to re-pick.

        Supplies still ticked but not chosen here keep their stored
        supplier and tariff; chosen and newly ticked supplies go through
        the supplier and tariff steps; unticked supplies are removed.
        """
        errors: dict[str, str] = {}
        existing_by_key = {
            supply_key(supply): supply for supply in self._existing_supplies
        }
        changeable = [
            pair for pair in self._selected_supplies if pair in existing_by_key
        ]
        if user_input is not None:
            ticked = user_input.get(CONF_CHANGE_SUPPLIES) or []
            changed_pairs = [
                _SUPPLY_BY_SLUG[slug]
                for slug in _SUPPLY_BY_SLUG
                if slug in ticked and _SUPPLY_BY_SLUG[slug] in changeable
            ]
            self._changed_supply_keys = list(changed_pairs)
            self._kept_supplies = [
                dict(existing_by_key[pair])
                for pair in self._selected_supplies
                if pair in existing_by_key and pair not in changed_pairs
            ]
            self._removed_supply_keys = [
                supply_key(supply)
                for supply in self._existing_supplies
                if supply_key(supply) not in self._selected_supplies
            ]
            self._pending_supplies = [
                pair
                for pair in self._selected_supplies
                if pair not in existing_by_key or pair in changed_pairs
            ]
            self._current_supply = 0
            self._completed_supplies = []
            if not self._pending_supplies:
                return await self._async_finish_entry()
            error = await self._async_load_register()
            if error is None:
                self._activate_current_supply()
                return await self.async_step_supplier()
            errors["base"] = error

        return self.async_show_form(
            step_id="change_supplies",
            data_schema=probatio.Schema(
                {
                    probatio.Required(CONF_CHANGE_SUPPLIES, default=[]): SelectSelector(
                        SelectSelectorConfig(
                            options=[_SLUG_BY_SUPPLY[pair] for pair in changeable],
                            mode=SelectSelectorMode.LIST,
                            multiple=True,
                            translation_key="supplies",
                        )
                    ),
                }
            ),
            errors=errors,
            description_placeholders={
                "postcode": self._postcode,
                "region": await self._async_region_label(self._gsp_group),
            },
        )

    def _activate_current_supply(self) -> None:
        """Point the supplier/tariff steps at the pending supply being picked."""
        self._fuel_type, self._energy_flow = self._pending_supplies[
            self._current_supply
        ]
        self._supplier = None
        self._tariffs = []

    async def async_step_supplier(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick a supplier from the register for the current supply."""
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
                "region": await self._async_region_label(self._gsp_group),
                "gsp_group": self._gsp_group,
                "supply": await self._async_supply_label(),
            },
        )

    async def async_step_tariff(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Pick one of the supplier's tariffs for the current supply."""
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
                "supply": await self._async_supply_label(),
            },
        )

    def _is_supported(self, tariff: Tariff) -> bool:
        return (
            tariff.tariff_type in (TARIFF_TYPE_STATIC, TARIFF_TYPE_DYNAMIC)
            and tariff.fuel_type == self._fuel_type
            and tariff.energy_flow == self._energy_flow
        )

    async def _async_finish(self, tariff: Tariff) -> ConfigFlowResult:
        """Store the finished supply, then move to the next ticked supply."""
        assert self._supplier is not None
        self._completed_supplies.append(
            build_supply(
                fuel_type=self._fuel_type,
                energy_flow=self._energy_flow,
                mpid=self._supplier.mpid,
                supplier_name=self._supplier.company_legal_name,
                supplier_url=self._supplier.url,
                tariff_id=tariff.tariff_id,
                tariff_name=tariff.name,
                payment_method=tariff.payment_method,
                tariff_type=tariff.tariff_type,
            )
        )
        if self._current_supply + 1 < len(self._pending_supplies):
            self._current_supply += 1
            self._activate_current_supply()
            return await self.async_step_supplier()
        return await self._async_finish_entry()

    async def _async_finish_entry(self) -> ConfigFlowResult:
        """Create or update the entry from kept and newly picked supplies.

        Supplies kept unchanged in reconfigure contribute their stored
        dicts; added and changed supplies contribute the dicts built from
        the supplier/tariff picks. The result holds one supply per ticked
        supply, in ticked order, and nothing else.
        """
        picked_by_key = {
            supply_key(supply): supply for supply in self._completed_supplies
        }
        kept_by_key = {
            supply_key(supply): supply for supply in self._kept_supplies
        }
        supplies: list[dict[str, Any]] = []
        for pair in self._selected_supplies:
            if pair in picked_by_key:
                supplies.append(picked_by_key[pair])
            elif pair in kept_by_key:
                supplies.append(kept_by_key[pair])

        unique_id = _build_unique_id(self._postcode)
        await self.async_set_unique_id(unique_id)
        if self._reconfigure_entry is None:
            self._abort_if_unique_id_configured()
        # When reconfiguring, the entry holding this unique id is the entry
        # being reconfigured, so the check above would always abort. The
        # postcode step has already rejected postcodes held by other entries.

        data = {
            CONF_POSTCODE: self._postcode,
            CONF_GSP_GROUP: self._gsp_group,
            CONF_SUPPLIES: supplies,
        }
        title = entry_title(self._postcode, supplies)
        if self._reconfigure_entry is not None:
            # Clear repair issues for supplies being removed or changed.
            # Removed supplies keep no issue; changed supplies get a fresh
            # issue from the reloaded coordinator only when the new
            # supplier/tariff still has a problem; kept supplies keep
            # whatever issue state they already have.
            for old_key in [*self._removed_supply_keys, *self._changed_supply_keys]:
                for issue in ISSUE_TYPES:
                    async_delete_issue(
                        self.hass,
                        DOMAIN,
                        supply_issue_id(
                            self._reconfigure_entry.entry_id, old_key, issue
                        ),
                    )
            return self.async_update_reload_and_abort(
                self._reconfigure_entry,
                unique_id=unique_id,
                title=title,
                data=data,
            )
        return self.async_create_entry(title=title, data=data)

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Reconfigure an existing entry per supply.

        The supplies step starts ticked with the supplies the entry holds.
        Ticking a new supply adds it and unticking removes it (at least one
        must stay ticked). Kept supplies then appear on the change step:
        ticking one there re-picks its supplier and tariff, leaving it
        unticked keeps its stored supplier and tariff as they are.
        """
        entry_id = self.context.get("entry_id")
        if entry_id is None:
            return self.async_abort(reason="unknown")
        entry = self.hass.config_entries.async_get_entry(entry_id)
        if entry is None:
            return self.async_abort(reason="unknown")
        self._reconfigure_entry = entry
        self._postcode = str(entry.data.get(CONF_POSTCODE, ""))
        self._gsp_group = str(entry.data.get(CONF_GSP_GROUP, "_A"))
        self._default_supply_slugs = []
        self._existing_supplies = entry_supplies(entry.data)
        for supply in self._existing_supplies:
            slug = _SLUG_BY_SUPPLY.get(
                (
                    str(supply.get(CONF_FUEL_TYPE, "")),
                    str(supply.get(CONF_ENERGY_FLOW, "")),
                )
            )
            if slug is not None:
                self._default_supply_slugs.append(slug)
        return await self.async_step_user()

    async def _async_get_tariffs(
        self, supplier: SupplierEndpoint
    ) -> list[TariffSummary]:
        """Fetch and filter the supplier's tariffs for the current supply."""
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
