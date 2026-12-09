"""Sensors for a TI tariff."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, override

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import dt as dt_util

from .const import (
    CONF_GSP_GROUP,
    CONF_POSTCODE,
    ENERGY_FLOW_EXPORT,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    TARIFF_TYPE_DYNAMIC,
    UNIT_GBP_PER_DAY,
    UNIT_GBP_PER_KWH,
    fuel_slug,
)
from .coordinator import TiTariffCoordinator
from .entity import TiTariffEntity

#: All entities share the coordinator's single poll, so the platform adds no
#: per-entity update limit.
PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from homeassistant.core import CALLBACK_TYPE, HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from . import TiTariffsConfigEntry
    from .api import TariffRate

#: TI publishes five-decimal prices; keep the same precision after adding VAT.
_PRICE_QUANTUM = Decimal("0.00001")
_STANDING_QUANTUM = Decimal("0.00001")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TiTariffsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up tariff sensors."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = [
        TiUnitRateSensor(coordinator),
        TiStandingChargeSensor(coordinator),
    ]
    if coordinator.tariff_type == TARIFF_TYPE_DYNAMIC:
        entities.extend(
            [
                TiCurrentWindowPriceSensor(coordinator),
                TiNextWindowPriceSensor(coordinator),
                TiCheapestWindowTodaySensor(coordinator),
                TiCurrentWindowEndSensor(coordinator),
            ]
        )
    async_add_entities(entities)


def _rate_price(rate: TariffRate, vat_rate: float) -> float:
    vat_multiplier = Decimal(1) + Decimal(str(vat_rate))
    return float((rate.unit_price * vat_multiplier).quantize(_PRICE_QUANTUM))


class TiBaseRateSensor(TiTariffEntity, SensorEntity):
    """Shared base for rate sensors."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = UNIT_GBP_PER_KWH
    _attr_suggested_display_precision = 5

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self._unsub_scheduled: CALLBACK_TYPE | None = None

    @property
    def _current_rate(self) -> TariffRate | None:
        return self.coordinator.data.select_rate(dt_util.now())

    @callback
    def _schedule_next_boundary(self) -> None:
        self._cancel_scheduled()
        next_change = self.coordinator.data.next_rate_change(dt_util.now())
        if next_change is None:
            return
        self._unsub_scheduled = async_track_point_in_time(
            self.hass, self._handle_scheduled_update, next_change
        )

    @callback
    def _handle_scheduled_update(self, now: datetime) -> None:
        self._unsub_scheduled = None
        self.async_write_ha_state()
        self._schedule_next_boundary()

    @callback
    def _cancel_scheduled(self) -> None:
        if self._unsub_scheduled is not None:
            self._unsub_scheduled()
            self._unsub_scheduled = None

    @override
    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._schedule_next_boundary()

    @override
    async def async_will_remove_from_hass(self) -> None:
        self._cancel_scheduled()
        await super().async_will_remove_from_hass()

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        super()._handle_coordinator_update()
        self._schedule_next_boundary()

    def _base_attributes(self, rate: TariffRate | None) -> dict[str, Any]:
        tariff = self.coordinator.data
        attributes: dict[str, Any] = {
            "tariff_id": tariff.tariff_id,
            "tariff_name": tariff.name,
            "description": tariff.description,
            "supplier": self.coordinator.supplier_name,
            "supplier_mpid": self.coordinator.mpid,
            "postcode": self.coordinator.config_entry.data[CONF_POSTCODE],
            "gsp_group_id": self.coordinator.config_entry.data[CONF_GSP_GROUP],
            "region": self.coordinator.region_label,
            "fuel_type": (
                "electricity"
                if tariff.fuel_type == FUEL_ELECTRICITY
                else "gas" if tariff.fuel_type == FUEL_GAS else tariff.fuel_type
            ),
            "energy_flow": tariff.energy_flow,
            "tariff_type": tariff.tariff_type,
            "payment_method": tariff.payment_method or self.coordinator.payment_method,
            "vat_rate": self.coordinator.vat_rate,
            "valid_from": tariff.valid_from.isoformat() if tariff.valid_from else None,
            "valid_to": tariff.valid_to.isoformat() if tariff.valid_to else None,
            "last_modified": (
                tariff.last_modified.isoformat() if tariff.last_modified else None
            ),
            "percentage_green": tariff.percentage_green,
        }
        if rate is not None:
            attributes["price_ex_vat"] = float(rate.unit_price)
            attributes["rate_window"] = rate.window_label or rate.dynamic_window_label
            attributes["rate_days"] = list(rate.days)
            attributes["rate_type_of_use"] = rate.type_of_use
            if rate.valid_from is not None:
                attributes["window_start"] = rate.valid_from.isoformat()
            if rate.valid_to is not None:
                attributes["window_end"] = rate.valid_to.isoformat()
        return attributes


class TiUnitRateSensor(TiBaseRateSensor):
    """Current unit price in GBP per kWh, including VAT."""

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        energy_flow = coordinator.energy_flow
        # Translation keys carry the fuel (for example unit_rate_gas) so the
        # entity name says which fuel's price it shows. Unique IDs are the
        # entry id plus the role.
        fuel_suffix = fuel_slug(coordinator.fuel_type)
        if energy_flow == ENERGY_FLOW_EXPORT:
            self._attr_translation_key = f"export_unit_rate_{fuel_suffix}"
            self._attr_unique_id = f"{coordinator.config_entry.entry_id}_export_unit_rate"
        else:
            self._attr_translation_key = f"unit_rate_{fuel_suffix}"
            self._attr_unique_id = f"{coordinator.config_entry.entry_id}_unit_rate"

    @property
    @override
    def native_value(self) -> float | None:
        """Return the current price per kWh including VAT."""
        rate = self._current_rate
        if rate is None:
            return None
        return _rate_price(rate, self.coordinator.vat_rate)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return tariff details that are useful for automations."""
        return self._base_attributes(self._current_rate)


class TiStandingChargeSensor(TiTariffEntity, SensorEntity):
    """Daily standing charge in GBP/day, including VAT."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = UNIT_GBP_PER_DAY
    _attr_suggested_display_precision = 5

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self._attr_translation_key = (
            f"standing_charge_{fuel_slug(coordinator.fuel_type)}"
        )
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_standing_charge"

    @property
    @override
    def native_value(self) -> float | None:
        """Return the standing charge including VAT."""
        charge = self.coordinator.data.standing_charge
        if charge is None:
            return None
        vat_multiplier = Decimal(1) + Decimal(str(self.coordinator.vat_rate))
        return float((charge * vat_multiplier).quantize(_STANDING_QUANTUM))

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return standing charge details."""
        tariff = self.coordinator.data
        return {
            "tariff_id": tariff.tariff_id,
            "tariff_name": tariff.name,
            "supplier": self.coordinator.supplier_name,
            "vat_rate": self.coordinator.vat_rate,
            "standing_charge_ex_vat": (
                float(tariff.standing_charge)
                if tariff.standing_charge is not None
                else None
            ),
        }


class TiCurrentWindowPriceSensor(TiBaseRateSensor):
    """Current dynamic window price (explicit entity for automations)."""

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self._attr_translation_key = (
            f"current_window_price_{fuel_slug(coordinator.fuel_type)}"
        )
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_current_window_price"

    @property
    @override
    def native_value(self) -> float | None:
        """Return the current window's price."""
        rate = self._current_rate
        if rate is None:
            return None
        return _rate_price(rate, self.coordinator.vat_rate)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._base_attributes(self._current_rate)


class TiNextWindowPriceSensor(TiBaseRateSensor):
    """Next dynamic window price."""

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self._attr_translation_key = (
            f"next_window_price_{fuel_slug(coordinator.fuel_type)}"
        )
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_next_window_price"

    @property
    def _next_rate(self) -> TariffRate | None:
        return self.coordinator.data.next_rate(dt_util.now())

    @property
    @override
    def native_value(self) -> float | None:
        """Return the next window's price."""
        rate = self._next_rate
        if rate is None:
            return None
        return _rate_price(rate, self.coordinator.vat_rate)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._base_attributes(self._next_rate)


class TiCheapestWindowTodaySensor(TiBaseRateSensor):
    """Cheapest dynamic window for the current local day."""

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self._attr_translation_key = (
            f"cheapest_window_today_{fuel_slug(coordinator.fuel_type)}"
        )
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_cheapest_window_today"

    @property
    def _cheapest_rate(self) -> TariffRate | None:
        return self.coordinator.data.cheapest_rate_today(dt_util.now())

    @property
    @override
    def native_value(self) -> float | None:
        """Return the cheapest window price today."""
        rate = self._cheapest_rate
        if rate is None:
            return None
        return _rate_price(rate, self.coordinator.vat_rate)

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        attrs = self._base_attributes(self._cheapest_rate)
        attrs["day"] = dt_util.now().date().isoformat()
        return attrs


class TiCurrentWindowEndSensor(TiBaseRateSensor):
    """End time of the current dynamic window."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_native_unit_of_measurement = None  # type: ignore[assignment]
    _attr_suggested_display_precision = None  # type: ignore[assignment]

    def __init__(self, coordinator: TiTariffCoordinator) -> None:
        """Initialise the sensor."""
        super().__init__(coordinator)
        self._attr_translation_key = (
            f"current_window_end_{fuel_slug(coordinator.fuel_type)}"
        )
        self._attr_unique_id = f"{coordinator.config_entry.entry_id}_current_window_end"

    @property
    @override
    def native_value(self) -> datetime | None:
        """Return when the current window ends."""
        rate = self._current_rate
        if rate is None:
            return None
        return rate.valid_to

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        return self._base_attributes(self._current_rate)
