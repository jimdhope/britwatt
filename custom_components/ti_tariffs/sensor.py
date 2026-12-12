"""Sensors for a TI property entry, created per supply."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING, Any, override

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.core import callback
from homeassistant.helpers.entity_registry import async_get as async_get_entity_registry
from homeassistant.helpers.event import async_track_point_in_time
from homeassistant.util import dt as dt_util

from .const import (
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_PAYMENT_METHOD,
    CONF_POSTCODE,
    CONF_SUPPLIER_NAME,
    CONF_TARIFF_ID,
    CONF_TARIFF_NAME,
    CONF_TARIFF_TYPE,
    DOMAIN,
    FUEL_ELECTRICITY,
    FUEL_GAS,
    TARIFF_TYPE_DYNAMIC,
    UNIT_GBP_PER_DAY,
    UNIT_GBP_PER_KWH,
    supply_unique_id,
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
    from .api import Tariff, TariffRate

#: TI publishes five-decimal prices; keep the same precision after adding VAT.
_PRICE_QUANTUM = Decimal("0.00001")
_STANDING_QUANTUM = Decimal("0.00001")


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TiTariffsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up tariff sensors for every supply held by the entry."""
    coordinator = entry.runtime_data
    entities: list[SensorEntity] = []
    for supply in coordinator.supplies:
        entities.append(TiUnitRateSensor(coordinator, supply))
        entities.append(TiStandingChargeSensor(coordinator, supply))
        if str(supply.get(CONF_TARIFF_TYPE, "")) == TARIFF_TYPE_DYNAMIC:
            entities.extend([
                TiCurrentWindowPriceSensor(coordinator, supply),
                TiNextWindowPriceSensor(coordinator, supply),
                TiCheapestWindowTodaySensor(coordinator, supply),
                TiCurrentWindowEndSensor(coordinator, supply),
            ])
    # Remove registry entries for entities this entry no longer creates:
    # supplies removed in reconfigure, and dynamic extras of a supply
    # changed to a static tariff. Without this they linger as orphans
    # beside the entities the entry now holds.
    registry = async_get_entity_registry(hass)
    expected_unique_ids = {entity.unique_id for entity in entities}
    for registry_entry in list(registry.entities.values()):
        orphaned = (
            registry_entry.config_entry_id == entry.entry_id
            and registry_entry.platform == DOMAIN
            and registry_entry.domain == "sensor"
            and registry_entry.unique_id not in expected_unique_ids
        )
        if orphaned:
            registry.async_remove(registry_entry.entity_id)
    async_add_entities(entities)


def _rate_price(rate: TariffRate, vat_rate: float) -> float:
    vat_multiplier = Decimal(1) + Decimal(str(vat_rate))
    return float((rate.unit_price * vat_multiplier).quantize(_PRICE_QUANTUM))


class TiBaseRateSensor(TiTariffEntity, SensorEntity):
    """Shared base for rate sensors of one supply."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = UNIT_GBP_PER_KWH
    _attr_suggested_display_precision = 5

    def __init__(
        self, coordinator: TiTariffCoordinator, supply: dict[str, Any]
    ) -> None:
        """Initialise the sensor for one supply."""
        super().__init__(coordinator, supply)
        self._unsub_scheduled: CALLBACK_TYPE | None = None

    @property
    def _tariff(self) -> Tariff | None:
        """Return this supply's fetched tariff, or None when unavailable."""
        return self.coordinator.tariff_for(self._supply_key)

    @property
    def _current_rate(self) -> TariffRate | None:
        tariff = self._tariff
        return tariff.select_rate(dt_util.now()) if tariff is not None else None

    @callback
    def _schedule_next_boundary(self) -> None:
        self._cancel_scheduled()
        tariff = self._tariff
        next_change = tariff.next_rate_change(dt_util.now()) if tariff is not None else None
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
        tariff = self._tariff
        fuel_type = self._supply_key[0]
        fuel_label = "electricity" if fuel_type == FUEL_ELECTRICITY else "gas" if fuel_type == FUEL_GAS else fuel_type
        tariff_type = tariff.tariff_type if tariff is not None else str(self._supply.get(CONF_TARIFF_TYPE, ""))
        payment_method = (tariff.payment_method if tariff is not None else None) or self._supply.get(CONF_PAYMENT_METHOD)
        attributes: dict[str, Any] = {
            "tariff_id": tariff.tariff_id if tariff is not None else str(self._supply[CONF_TARIFF_ID]),
            "tariff_name": tariff.name if tariff is not None else str(self._supply[CONF_TARIFF_NAME]),
            "description": tariff.description if tariff is not None else "",
            "supplier": str(self._supply[CONF_SUPPLIER_NAME]),
            "supplier_mpid": str(self._supply[CONF_MPID]),
            "postcode": self.coordinator.config_entry.data[CONF_POSTCODE],
            "gsp_group_id": self.coordinator.config_entry.data[CONF_GSP_GROUP],
            "region": self.coordinator.region_label,
            "fuel_type": fuel_label,
            "energy_flow": self._supply_key[1],
            "tariff_type": tariff_type,
            "payment_method": payment_method,
            "vat_rate": self.coordinator.vat_rate,
            "valid_from": tariff.valid_from.isoformat() if tariff is not None and tariff.valid_from else None,
            "valid_to": tariff.valid_to.isoformat() if tariff is not None and tariff.valid_to else None,
            "last_modified": tariff.last_modified.isoformat() if tariff is not None and tariff.last_modified else None,
            "percentage_green": tariff.percentage_green if tariff is not None else None,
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
    """Current unit price in GBP per kWh, including VAT, for one supply."""

    def __init__(
        self, coordinator: TiTariffCoordinator, supply: dict[str, Any]
    ) -> None:
        """Initialise the sensor; the export supply uses the export key."""
        super().__init__(coordinator, supply)
        self._attr_translation_key = self._translation_key_for("unit_rate")
        self._attr_unique_id = supply_unique_id(
            coordinator.config_entry.entry_id, self._supply_key, "unit_rate"
        )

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
    """Daily standing charge in GBP/day, including VAT, for one supply."""

    _attr_device_class = SensorDeviceClass.MONETARY
    _attr_native_unit_of_measurement = UNIT_GBP_PER_DAY
    _attr_suggested_display_precision = 5

    def __init__(
        self, coordinator: TiTariffCoordinator, supply: dict[str, Any]
    ) -> None:
        """Initialise the sensor for one supply."""
        super().__init__(coordinator, supply)
        self._attr_translation_key = self._translation_key_for("standing_charge")
        self._attr_unique_id = supply_unique_id(
            coordinator.config_entry.entry_id, self._supply_key, "standing_charge"
        )

    @property
    def _tariff(self) -> Tariff | None:
        """Return this supply's fetched tariff, or None when unavailable."""
        return self.coordinator.tariff_for(self._supply_key)

    @property
    @override
    def native_value(self) -> float | None:
        """Return the standing charge including VAT."""
        tariff = self._tariff
        charge = tariff.standing_charge if tariff is not None else None
        if charge is None:
            return None
        vat_multiplier = Decimal(1) + Decimal(str(self.coordinator.vat_rate))
        return float((charge * vat_multiplier).quantize(_STANDING_QUANTUM))

    @property
    @override
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return standing charge details."""
        tariff = self._tariff
        charge = tariff.standing_charge if tariff is not None else None
        return {
            "tariff_id": tariff.tariff_id if tariff is not None else str(self._supply[CONF_TARIFF_ID]),
            "tariff_name": tariff.name if tariff is not None else str(self._supply[CONF_TARIFF_NAME]),
            "supplier": str(self._supply[CONF_SUPPLIER_NAME]),
            "vat_rate": self.coordinator.vat_rate,
            "standing_charge_ex_vat": float(charge) if charge is not None else None,
        }


class TiCurrentWindowPriceSensor(TiBaseRateSensor):
    """Current dynamic window price (explicit entity for automations)."""

    def __init__(
        self, coordinator: TiTariffCoordinator, supply: dict[str, Any]
    ) -> None:
        """Initialise the sensor for one dynamic supply."""
        super().__init__(coordinator, supply)
        self._attr_translation_key = self._translation_key_for("current_window_price")
        self._attr_unique_id = supply_unique_id(
            coordinator.config_entry.entry_id, self._supply_key, "current_window_price"
        )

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

    def __init__(
        self, coordinator: TiTariffCoordinator, supply: dict[str, Any]
    ) -> None:
        """Initialise the sensor for one dynamic supply."""
        super().__init__(coordinator, supply)
        self._attr_translation_key = self._translation_key_for("next_window_price")
        self._attr_unique_id = supply_unique_id(
            coordinator.config_entry.entry_id, self._supply_key, "next_window_price"
        )

    @property
    def _next_rate(self) -> TariffRate | None:
        tariff = self._tariff
        return tariff.next_rate(dt_util.now()) if tariff is not None else None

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

    def __init__(
        self, coordinator: TiTariffCoordinator, supply: dict[str, Any]
    ) -> None:
        """Initialise the sensor for one dynamic supply."""
        super().__init__(coordinator, supply)
        self._attr_translation_key = self._translation_key_for("cheapest_window_today")
        self._attr_unique_id = supply_unique_id(
            coordinator.config_entry.entry_id, self._supply_key, "cheapest_window_today"
        )

    @property
    def _cheapest_rate(self) -> TariffRate | None:
        tariff = self._tariff
        return tariff.cheapest_rate_today(dt_util.now()) if tariff is not None else None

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

    def __init__(
        self, coordinator: TiTariffCoordinator, supply: dict[str, Any]
    ) -> None:
        """Initialise the sensor for one dynamic supply."""
        super().__init__(coordinator, supply)
        self._attr_translation_key = self._translation_key_for("current_window_end")
        self._attr_unique_id = supply_unique_id(
            coordinator.config_entry.entry_id, self._supply_key, "current_window_end"
        )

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
