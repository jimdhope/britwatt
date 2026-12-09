"""Unit rate sensor for a static electricity tariff."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, override

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
)
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import dt as dt_util

from .const import (
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_PAYMENT_METHOD,
    CONF_POSTCODE,
    CONF_SUPPLIER_NAME,
    FUEL_ELECTRICITY,
    UNIT_GBP_PER_KWH,
)
from .coordinator import TiTariffCoordinator
from .entity import TiTariffEntity

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from . import TiTariffsConfigEntry
    from .api import TariffRate

#: TI publishes five-decimal prices; keep the same precision after adding VAT.
_PRICE_QUANTUM = Decimal("0.00001")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TiTariffsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the unit rate sensor."""
    async_add_entities([TiUnitRateSensor(entry.runtime_data)])


class TiUnitRateSensor(TiTariffEntity, SensorEntity):
    """Current unit price in GBP per kWh, including VAT.

    This is the entity the Energy Dashboard uses as the grid consumption
    price: numeric state, unit GBP/kWh, device class monetary.
    """

    _attr_device_class = SensorDeviceClass.MONETARY
    # No state_class: Home Assistant only permits TOTAL for MONETARY, and a
    # unit price is not an accumulating amount. The Energy Dashboard price
    # option requires a numeric state and a /kWh unit, not statistics.
    _attr_native_unit_of_measurement = UNIT_GBP_PER_KWH
    _attr_suggested_display_precision = 5
    _attr_translation_key = "unit_rate"

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_unit_rate"
        self._unsub_scheduled: CALLBACK_TYPE | None = None

    @property
    @override
    def native_value(self) -> float | None:
        """Return the current price per kWh including VAT."""
        rate = self._current_rate
        if rate is None:
            return None
        vat_multiplier = Decimal(1) + Decimal(str(self.coordinator.vat_rate))
        return float((rate.unit_price * vat_multiplier).quantize(_PRICE_QUANTUM))

    @property
    def _current_rate(self) -> TariffRate | None:
        """Return the static price segment that applies right now."""
        return self.coordinator.data.select_rate(dt_util.now())

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return tariff details that are useful for automations."""
        tariff = self.coordinator.data
        rate = self._current_rate
        attributes: dict[str, Any] = {
            "tariff_id": tariff.tariff_id,
            "tariff_name": tariff.name,
            "description": tariff.description,
            "supplier": self.coordinator.config_entry.data[CONF_SUPPLIER_NAME],
            "supplier_mpid": self.coordinator.config_entry.data[CONF_MPID],
            "postcode": self.coordinator.config_entry.data[CONF_POSTCODE],
            "gsp_group_id": self.coordinator.config_entry.data[CONF_GSP_GROUP],
            "region": self.coordinator.region_label,
            "fuel_type": (
                "electricity"
                if tariff.fuel_type == FUEL_ELECTRICITY
                else tariff.fuel_type
            ),
            "payment_method": tariff.payment_method
            or self.coordinator.config_entry.data.get(CONF_PAYMENT_METHOD),
            "vat_rate": self.coordinator.vat_rate,
            "valid_from": tariff.valid_from.isoformat() if tariff.valid_from else None,
            "valid_to": tariff.valid_to.isoformat() if tariff.valid_to else None,
            "last_modified": (
                tariff.last_modified.isoformat() if tariff.last_modified else None
            ),
            "percentage_green": tariff.percentage_green,
        }
        if tariff.standing_charge is not None:
            attributes["standing_charge_ex_vat"] = float(tariff.standing_charge)
        if rate is not None:
            attributes["price_ex_vat"] = float(rate.unit_price)
            attributes["rate_window"] = rate.window_label
            attributes["rate_days"] = list(rate.days)
            attributes["rate_type_of_use"] = rate.type_of_use
        return attributes

    @override
    async def async_added_to_hass(self) -> None:
        """Start following time-of-use boundaries."""
        await super().async_added_to_hass()
        self._schedule_next_boundary()

    @override
    async def async_will_remove_from_hass(self) -> None:
        """Cancel the pending boundary callback."""
        self._cancel_scheduled()
        await super().async_will_remove_from_hass()

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        """Re-evaluate the rate and reschedule after a poll."""
        super()._handle_coordinator_update()
        self._schedule_next_boundary()

    @callback
    def _schedule_next_boundary(self) -> None:
        """Refresh the state when the next static price window starts or ends."""
        self._cancel_scheduled()
        next_change = self.coordinator.data.next_rate_change(dt_util.now())
        if next_change is None:
            return
        self._unsub_scheduled = async_track_point_in_time(
            self.hass, self._handle_scheduled_update, next_change
        )

    @callback
    def _handle_scheduled_update(self, now: datetime) -> None:
        """Write the state at a time-of-use boundary."""
        self._unsub_scheduled = None
        self.async_write_ha_state()
        self._schedule_next_boundary()

    @callback
    def _cancel_scheduled(self) -> None:
        """Cancel the pending boundary callback, if any."""
        if self._unsub_scheduled is not None:
            self._unsub_scheduled()
            self._unsub_scheduled = None
