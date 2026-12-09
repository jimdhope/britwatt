"""Data update coordinator for a TI tariff."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.helpers.issue_registry import (
    IssueSeverity,
    async_create_issue,
    async_delete_issue,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import Tariff, TariffNotFoundError, TiApiConnectionError, TiApiError, TiTariffClient
from .const import (
    CONF_ENERGY_FLOW,
    CONF_FUEL_TYPE,
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_SUPPLIER_NAME,
    CONF_SUPPLIER_URL,
    CONF_TARIFF_ID,
    CONF_TARIFF_NAME,
    CONF_TARIFF_TYPE,
    CONF_VAT_RATE,
    DEFAULT_VAT_RATE,
    DOMAIN,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    ISSUE_REGION_MISMATCH,
    ISSUE_SUPPLIER_UNREACHABLE,
    ISSUE_TARIFF_WITHDRAWN,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
    UPDATE_INTERVAL_DYNAMIC,
    UPDATE_INTERVAL_STATIC,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import TiTariffsConfigEntry

_LOGGER = logging.getLogger(__name__)


class TiTariffCoordinator(DataUpdateCoordinator[Tariff]):
    """Poll a single tariff from one supplier endpoint."""

    config_entry: TiTariffsConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: TiTariffsConfigEntry,
        client: TiTariffClient,
    ) -> None:
        """Initialise the coordinator for the tariff stored in the entry."""
        self.client = client
        self.mpid: str = config_entry.data[CONF_MPID]
        self.supplier_url: str = config_entry.data[CONF_SUPPLIER_URL]
        self.tariff_id: str = config_entry.data[CONF_TARIFF_ID]
        self.fuel_type: str = config_entry.data.get(CONF_FUEL_TYPE, FUEL_ELECTRICITY)
        self.energy_flow: str = config_entry.data.get(CONF_ENERGY_FLOW, ENERGY_FLOW_IMPORT)
        self.tariff_type: str = config_entry.data.get(CONF_TARIFF_TYPE, TARIFF_TYPE_STATIC)
        self.vat_rate: float = float(
            config_entry.options.get(CONF_VAT_RATE, DEFAULT_VAT_RATE)
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=(
                f"{DOMAIN} {config_entry.data[CONF_SUPPLIER_NAME]} "
                f"{config_entry.data[CONF_TARIFF_NAME]}"
            ),
            update_interval=(
                UPDATE_INTERVAL_DYNAMIC
                if self.tariff_type == TARIFF_TYPE_DYNAMIC
                else UPDATE_INTERVAL_STATIC
            ),
        )

    @property
    def region(self) -> str:
        """Return the GSP/region group id this entry was set up for."""
        return str(self.config_entry.data[CONF_GSP_GROUP])

    @property
    def region_label(self) -> str:
        """Return the human-readable supply area name."""
        from .region_map import region_name

        return region_name(self.region)

    def _issue_id(self, issue: str) -> str:
        return f"{self.config_entry.entry_id}_{issue}"

    def _clear_issue(self, issue: str) -> None:
        async_delete_issue(self.hass, DOMAIN, self._issue_id(issue))

    def _create_issue(
        self,
        issue: str,
        *,
        translation_key: str,
        placeholders: dict[str, str],
    ) -> None:
        async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(issue),
            is_fixable=False,
            severity=IssueSeverity.ERROR,
            translation_key=translation_key,
            translation_placeholders=placeholders,
        )

    async def _async_update_data(self) -> Tariff:
        """Fetch the tariff, failing the update when it cannot be used."""
        try:
            tariff = await self.client.async_get_tariff(
                self.supplier_url, self.mpid, self.tariff_id
            )
        except TariffNotFoundError as err:
            self._create_issue(
                ISSUE_TARIFF_WITHDRAWN,
                translation_key="tariff_withdrawn",
                placeholders={
                    "tariff_name": str(self.config_entry.data[CONF_TARIFF_NAME]),
                    "supplier_name": str(self.config_entry.data[CONF_SUPPLIER_NAME]),
                    "tariff_id": self.tariff_id,
                },
            )
            raise UpdateFailed(
                f"Tariff {self.tariff_id} is no longer published by {self.mpid}"
            ) from err
        except (TiApiConnectionError, TiApiError) as err:
            self._create_issue(
                ISSUE_SUPPLIER_UNREACHABLE,
                translation_key="supplier_unreachable",
                placeholders={
                    "supplier_name": str(self.config_entry.data[CONF_SUPPLIER_NAME]),
                    "error": str(err),
                },
            )
            raise UpdateFailed(str(err)) from err

        # Clear connectivity/withdrawn issues on a successful fetch.
        self._clear_issue(ISSUE_TARIFF_WITHDRAWN)
        self._clear_issue(ISSUE_SUPPLIER_UNREACHABLE)

        if tariff.fuel_type != self.fuel_type or tariff.energy_flow != self.energy_flow:
            raise UpdateFailed(
                f"Tariff {self.tariff_id} does not match the configured fuel/flow"
            )
        if tariff.tariff_type not in (TARIFF_TYPE_STATIC, TARIFF_TYPE_DYNAMIC):
            raise UpdateFailed(
                f"Tariff {self.tariff_id} has unsupported type {tariff.tariff_type}"
            )
        if tariff.gsp_group_id is not None and tariff.gsp_group_id != self.region:
            self._create_issue(
                ISSUE_REGION_MISMATCH,
                translation_key="region_mismatch",
                placeholders={
                    "tariff_name": str(self.config_entry.data[CONF_TARIFF_NAME]),
                    "tariff_region": tariff.gsp_group_id,
                    "configured_region": self.region,
                },
            )
            raise UpdateFailed(
                f"Tariff {self.tariff_id} is for GSP group "
                f"{tariff.gsp_group_id}, not {self.region}"
            )
        self._clear_issue(ISSUE_REGION_MISMATCH)
        return tariff
