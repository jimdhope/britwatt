"""Data update coordinator for a TI static electricity tariff."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import Tariff, TariffNotFoundError, TiApiError, TiTariffClient
from .const import (
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_SUPPLIER_NAME,
    CONF_SUPPLIER_URL,
    CONF_TARIFF_ID,
    CONF_TARIFF_NAME,
    CONF_VAT_RATE,
    DEFAULT_VAT_RATE,
    DOMAIN,
    ENERGY_FLOW_IMPORT,
    FUEL_ELECTRICITY,
    TARIFF_TYPE_STATIC,
    UPDATE_INTERVAL,
)
from .region_map import region_name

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
        # Read now so a future options flow only needs to write the option.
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
            update_interval=UPDATE_INTERVAL,
        )

    @property
    def region(self) -> str:
        """Return the GSP group id this entry was set up for."""
        return str(self.config_entry.data[CONF_GSP_GROUP])

    @property
    def region_label(self) -> str:
        """Return the human-readable supply area name."""
        return region_name(self.region)

    async def _async_update_data(self) -> Tariff:
        """Fetch the tariff, failing the update when it cannot be used."""
        try:
            tariff = await self.client.async_get_tariff(
                self.supplier_url, self.mpid, self.tariff_id
            )
        except TariffNotFoundError as err:
            raise UpdateFailed(
                f"Tariff {self.tariff_id} is no longer published by {self.mpid}"
            ) from err
        except TiApiError as err:
            raise UpdateFailed(str(err)) from err

        if tariff.tariff_type != TARIFF_TYPE_STATIC:
            raise UpdateFailed(
                f"Tariff {self.tariff_id} is not a static tariff "
                f"({tariff.tariff_type}); this entry only supports static"
            )
        if tariff.fuel_type != FUEL_ELECTRICITY or tariff.energy_flow != (
            ENERGY_FLOW_IMPORT
        ):
            raise UpdateFailed(
                f"Tariff {self.tariff_id} is not an import electricity tariff"
            )
        if tariff.gsp_group_id is not None and tariff.gsp_group_id != self.region:
            raise UpdateFailed(
                f"Tariff {self.tariff_id} is for GSP group "
                f"{tariff.gsp_group_id}, not {self.region}"
            )
        return tariff
