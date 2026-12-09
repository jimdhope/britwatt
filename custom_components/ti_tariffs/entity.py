"""Shared entity base for the TI integration."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import TiTariffCoordinator


class TiTariffEntity(CoordinatorEntity[TiTariffCoordinator]):
    """Base entity for a tariff device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the entity and its device."""
        super().__init__(coordinator)
        entry = coordinator.config_entry
        # One device per property entry. The device is named for the tariff
        # the coordinator polls; entity names carry the fuel.
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"{coordinator.supplier_name} {coordinator.data.name}",
            manufacturer=coordinator.supplier_name,
            model=coordinator.data.name,
            serial_number=coordinator.data.tariff_id,
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=coordinator.supplier_url,
        )
