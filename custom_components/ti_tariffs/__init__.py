"""The SSES Tariff Interoperability (TI) integration."""

from __future__ import annotations

from typing import Final

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import TiTariffClient
from .const import (
    CONF_GSP_GROUP,
    CONF_POSTCODE,
    CONF_SUPPLIES,
    DOMAIN,
    entry_supplies,
)
from .coordinator import TiTariffCoordinator

PLATFORMS: Final = [Platform.EVENT, Platform.SENSOR]

CONFIG_SCHEMA: Final = cv.config_entry_only_config_schema(DOMAIN)

TiTariffsConfigEntry = ConfigEntry[TiTariffCoordinator]


async def async_migrate_entry(
    hass: HomeAssistant, entry: TiTariffsConfigEntry
) -> bool:
    """Migrate an entry to the current config-entry version.

    Version 1 entries stored one supply as flat keys at entry level. They
    become one-item supplies lists, with postcode and GSP group kept at
    entry level. Loading also reads the flat shape, so an entry that has
    not been migrated still sets up.
    """
    if entry.version == 2:
        return True
    if entry.version != 1:
        return False
    data = {
        CONF_POSTCODE: entry.data.get(CONF_POSTCODE, ""),
        CONF_GSP_GROUP: entry.data.get(CONF_GSP_GROUP, ""),
        CONF_SUPPLIES: entry_supplies(entry.data),
    }
    hass.config_entries.async_update_entry(entry, data=data, version=2)
    return True


async def async_setup_entry(
    hass: HomeAssistant, entry: TiTariffsConfigEntry
) -> bool:
    """Set up one tariff config entry."""
    client = TiTariffClient(async_get_clientsession(hass))
    coordinator = TiTariffCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))
    return True


async def async_unload_entry(
    hass: HomeAssistant, entry: TiTariffsConfigEntry
) -> bool:
    """Unload a tariff config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def _async_update_listener(
    hass: HomeAssistant, entry: TiTariffsConfigEntry
) -> None:
    """Reload the entry when options change (e.g. VAT rate)."""
    await hass.config_entries.async_reload(entry.entry_id)
