"""Shared entity base for the TI integration."""

from __future__ import annotations

from typing import Any

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    CONF_POSTCODE,
    CONF_SUPPLIER_URL,
    DOMAIN,
    ENERGY_FLOW_EXPORT,
    SupplyKey,
    entry_title,
    fuel_slug,
    supplier_names,
    supply_key,
    tariff_ids,
    tariff_names,
)
from .coordinator import TiTariffCoordinator


class TiTariffEntity(CoordinatorEntity[TiTariffCoordinator]):
    """Base entity for one supply of a property-entry device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TiTariffCoordinator, supply: dict[str, Any]) -> None:
        """Initialise the entity for one supply on the property device."""
        super().__init__(coordinator)
        self._supply: dict[str, Any] = supply
        self._supply_key: SupplyKey = supply_key(supply)
        entry = coordinator.config_entry
        # One device per property entry, holding every supply's entities.
        # The device is named for the property and its suppliers (no fuel
        # suffix); supplier names are the manufacturer, tariff names the
        # model, and tariff ids the serial number, each deduplicated.
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry_title(str(entry.data.get(CONF_POSTCODE, "")), coordinator.supplies),
            manufacturer=", ".join(supplier_names(coordinator.supplies)),
            model=", ".join(tariff_names(coordinator.supplies)),
            serial_number=", ".join(tariff_ids(coordinator.supplies)),
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=str(coordinator.supplies[0][CONF_SUPPLIER_URL]),
        )

    @property
    def available(self) -> bool:
        """Return True when this entity's own supply fetched successfully."""
        return self.coordinator.is_supply_available(self._supply_key)

    def _translation_key_for(self, role: str) -> str:
        """Return the fuel-specific translation key for one sensor role.

        Export supplies prefix the role with export, so an export standing
        charge and an import standing charge stay distinguishable.
        """
        prefix = "export_" if self._supply_key[1] == ENERGY_FLOW_EXPORT else ""
        return f"{prefix}{role}_{fuel_slug(self._supply_key[0])}"
