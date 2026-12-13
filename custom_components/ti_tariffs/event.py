"""Price-change event entities for static tariffs, one per supply."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING, Any, Final, override

from homeassistant.components.event import EventEntity
from homeassistant.core import callback
from homeassistant.helpers.entity_registry import async_get as async_get_entity_registry
from homeassistant.util import dt as dt_util

from .const import (
    CONF_SUPPLIER_NAME,
    CONF_TARIFF_TYPE,
    DOMAIN,
    TARIFF_TYPE_STATIC,
    supply_unique_id,
)
from .coordinator import TiTariffCoordinator
from .entity import TiTariffEntity

#: All entities share the coordinator's single poll.
PARALLEL_UPDATES = 0

#: The only event type: the tariff's prices differ from the previous fetch.
EVENT_PRICES_CHANGED: Final = "prices_changed"

#: Same precision the price sensors use after adding VAT.
_QUANTUM: Final = Decimal("0.00001")

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from . import TiTariffsConfigEntry
    from .api import Tariff


async def async_setup_entry(
    hass: HomeAssistant,
    entry: TiTariffsConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up a price-change event entity for every static supply."""
    coordinator = entry.runtime_data
    entities = [
        TiPriceChangeEvent(coordinator, supply)
        for supply in coordinator.supplies
        if str(supply.get(CONF_TARIFF_TYPE, TARIFF_TYPE_STATIC)) == TARIFF_TYPE_STATIC
    ]
    # Remove event entities for supplies removed in reconfigure or changed
    # to a dynamic tariff, as the sensor platform does for its own entities.
    registry = async_get_entity_registry(hass)
    expected_unique_ids = {entity.unique_id for entity in entities}
    for registry_entry in list(registry.entities.values()):
        orphaned = (
            registry_entry.config_entry_id == entry.entry_id
            and registry_entry.platform == DOMAIN
            and registry_entry.domain == "event"
            and registry_entry.unique_id not in expected_unique_ids
        )
        if orphaned:
            registry.async_remove(registry_entry.entity_id)
    async_add_entities(entities)


def _with_vat(value: Decimal | None, vat_rate: float) -> float | None:
    if value is None:
        return None
    return float((value * (Decimal(1) + Decimal(str(vat_rate)))).quantize(_QUANTUM))


class TiPriceChangeEvent(TiTariffEntity, EventEntity):
    """Fires when a static tariff's published prices change.

    Comparing against the previous successful fetch, a change to the
    standing charge or to any rate's price or conditions fires one
    ``prices_changed`` event, carrying the old and new prices including VAT.
    """

    _attr_event_types = [EVENT_PRICES_CHANGED]

    def __init__(
        self, coordinator: TiTariffCoordinator, supply: dict[str, Any]
    ) -> None:
        """Initialise the event entity for one static supply."""
        super().__init__(coordinator, supply)
        self._attr_translation_key = self._translation_key_for("price_change")
        self._attr_unique_id = supply_unique_id(
            coordinator.config_entry.entry_id, self._supply_key, "price_change"
        )
        # Only changes detected after this entity was created are reported,
        # so reloading the entry does not replay an old change.
        existing = coordinator.price_change_for(self._supply_key)
        self._seen_serial = existing.serial if existing is not None else 0

    def _unit_rate(self, tariff: Tariff) -> float | None:
        rate = tariff.select_rate(dt_util.now())
        return _with_vat(rate.unit_price if rate is not None else None, self.coordinator.vat_rate)

    @callback
    @override
    def _handle_coordinator_update(self) -> None:
        change = self.coordinator.price_change_for(self._supply_key)
        if change is not None and change.serial > self._seen_serial:
            self._seen_serial = change.serial
            vat_rate = self.coordinator.vat_rate
            current = change.current
            self._trigger_event(
                EVENT_PRICES_CHANGED,
                {
                    "tariff_id": current.tariff_id,
                    "tariff_name": current.name,
                    "supplier": str(self._supply[CONF_SUPPLIER_NAME]),
                    "previous_unit_rate": self._unit_rate(change.previous),
                    "unit_rate": self._unit_rate(current),
                    "previous_standing_charge": _with_vat(
                        change.previous.standing_charge, vat_rate
                    ),
                    "standing_charge": _with_vat(current.standing_charge, vat_rate),
                    "valid_from": current.valid_from.isoformat()
                    if current.valid_from
                    else None,
                    "last_modified": current.last_modified.isoformat()
                    if current.last_modified
                    else None,
                },
            )
        super()._handle_coordinator_update()
