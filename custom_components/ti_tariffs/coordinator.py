"""Data update coordinator for a TI property entry."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.issue_registry import (
    IssueSeverity,
    async_create_issue,
    async_delete_issue,
)
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .api import (
    Tariff,
    TariffNotFoundError,
    TiApiConnectionError,
    TiApiError,
    TiTariffClient,
)
from .const import (
    CONF_ENERGY_FLOW,
    CONF_FUEL_TYPE,
    CONF_GSP_GROUP,
    CONF_MPID,
    CONF_POSTCODE,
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
    ISSUE_TYPES,
    SupplyKey,
    TARIFF_TYPE_DYNAMIC,
    TARIFF_TYPE_STATIC,
    UPDATE_INTERVAL_DYNAMIC,
    UPDATE_INTERVAL_STATIC,
    entry_supplies,
    entry_title,
    supply_issue_id,
    supply_key,
    supply_label,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from . import TiTariffsConfigEntry

_LOGGER = logging.getLogger(__name__)


class _SupplyFailure(Exception):
    """One supply could not be fetched or used in this refresh."""


#: What a tariff charges: the standing charge and every rate's price and
#: conditions. Window start/end times are left out, so a tariff whose
#: published rates only move forward in time does not count as changed.
PriceSignature = tuple[Any, ...]


def price_signature(tariff: Tariff) -> PriceSignature:
    """Return the parts of a tariff that decide what the household pays."""
    return (
        tariff.tariff_id,
        tariff.standing_charge,
        tuple(
            (
                rate.type_of_use,
                rate.unit_price,
                rate.days,
                rate.time_from,
                rate.time_to,
                rate.min_kwh,
                rate.max_kwh,
            )
            for rate in tariff.rates
        ),
    )


@dataclass(frozen=True, slots=True)
class PriceChange:
    """One detected change in a static tariff's prices."""

    serial: int
    previous: Tariff
    current: Tariff


class TiTariffCoordinator(DataUpdateCoordinator[dict[SupplyKey, Tariff]]):
    """Poll every supply held by one property entry.

    The coordinator data is a dict keyed by supply key (fuel_type,
    energy_flow), holding the latest fetched Tariff for each supply whose
    most recent fetch succeeded. A supply that fails is absent from the
    dict and marked unavailable, without affecting the other supplies.
    """

    config_entry: TiTariffsConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: TiTariffsConfigEntry,
        client: TiTariffClient,
    ) -> None:
        """Initialise the coordinator for the supplies stored in the entry."""
        self.client = client
        # One supply per fuel/flow pair: later duplicates of a pair already
        # held are dropped so each key maps to exactly one supply. An entry
        # stored in the flat single-supply shape is read as a one-item
        # supplies list by entry_supplies().
        by_key: dict[SupplyKey, dict[str, Any]] = {}
        for supply in entry_supplies(config_entry.data):
            by_key.setdefault(supply_key(supply), supply)
        self.supplies: list[dict[str, Any]] = list(by_key.values())
        if not self.supplies:
            raise ValueError(
                f"Config entry {config_entry.entry_id} holds no supplies"
            )
        self.vat_rate: float = float(
            config_entry.options.get(CONF_VAT_RATE, DEFAULT_VAT_RATE)
        )
        self._available_supplies: set[SupplyKey] = set()
        self._failed_supplies: set[SupplyKey] = set()
        # Last fetched tariff per static supply, kept across failed fetches,
        # and the most recent price change seen for each supply. Held in
        # memory only, so a change that lands while Home Assistant is down
        # is not reported (see docs/decisions.md).
        self._last_static: dict[SupplyKey, Tariff] = {}
        self._price_changes: dict[SupplyKey, PriceChange] = {}
        self._change_serial = 0
        postcode = str(config_entry.data.get(CONF_POSTCODE, ""))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name=f"{DOMAIN} {entry_title(postcode, self.supplies)}",
            update_interval=self._interval_for(self.supplies),
        )

    @staticmethod
    def _interval_for(supplies: list[dict[str, Any]]) -> timedelta:
        """Return hourly when any supply is dynamic, otherwise six-hourly."""
        dynamic = any(
            str(s.get(CONF_TARIFF_TYPE, TARIFF_TYPE_STATIC)) == TARIFF_TYPE_DYNAMIC
            for s in supplies
        )
        return UPDATE_INTERVAL_DYNAMIC if dynamic else UPDATE_INTERVAL_STATIC

    @property
    def region(self) -> str:
        """Return the GSP/region group id this entry was set up for."""
        return str(self.config_entry.data[CONF_GSP_GROUP])

    @property
    def region_label(self) -> str:
        """Return the human-readable supply area name."""
        from .region_map import region_name

        return region_name(self.region)

    def tariff_for(self, key: SupplyKey) -> Tariff | None:
        """Return the fetched tariff for one supply, or None when unavailable."""
        available = key in self._available_supplies and self.data is not None
        return self.data.get(key) if available else None

    def price_change_for(self, key: SupplyKey) -> PriceChange | None:
        """Return the most recent price change seen for one supply, if any."""
        return self._price_changes.get(key)

    def _note_price_change(self, key: SupplyKey, tariff: Tariff) -> None:
        """Record a change when a static tariff's prices differ from last time.

        Dynamic tariffs publish new window prices every day by design, so
        only static tariffs are compared. The first fetch after setup has
        nothing to compare against and never counts as a change.
        """
        if tariff.tariff_type != TARIFF_TYPE_STATIC:
            self._last_static.pop(key, None)
            return
        previous = self._last_static.get(key)
        self._last_static[key] = tariff
        if previous is None or price_signature(previous) == price_signature(tariff):
            return
        self._change_serial += 1
        self._price_changes[key] = PriceChange(
            serial=self._change_serial, previous=previous, current=tariff
        )
        _LOGGER.info(
            "Supply %s (%s) prices changed",
            supply_label(key),
            tariff.tariff_id,
        )

    def is_supply_available(self, key: SupplyKey) -> bool:
        """Return True when the most recent fetch for one supply succeeded."""
        return key in self._available_supplies and self.data is not None and key in self.data

    def _issue_id(self, key: SupplyKey, issue: str) -> str:
        return supply_issue_id(self.config_entry.entry_id, key, issue)

    def _clear_issue(self, key: SupplyKey, issue: str) -> None:
        async_delete_issue(self.hass, DOMAIN, self._issue_id(key, issue))

    def _create_issue(
        self,
        key: SupplyKey,
        issue: str,
        *,
        translation_key: str,
        placeholders: dict[str, str],
    ) -> None:
        # One open issue per supply: raising one type clears the others, so
        # a supply whose failure changes kind does not leave a stale issue.
        for other in ISSUE_TYPES:
            if other != issue:
                self._clear_issue(key, other)
        async_create_issue(
            self.hass,
            DOMAIN,
            self._issue_id(key, issue),
            is_fixable=False,
            severity=IssueSeverity.ERROR,
            translation_key=translation_key,
            translation_placeholders=placeholders,
        )

    async def _async_fetch_supply(self, supply: dict[str, Any]) -> Tariff:
        """Fetch and validate one supply's tariff, raising _SupplyFailure."""
        key = supply_key(supply)
        label = supply_label(key)
        mpid = str(supply[CONF_MPID])
        supplier_url = str(supply[CONF_SUPPLIER_URL])
        supplier_name = str(supply[CONF_SUPPLIER_NAME])
        tariff_id = str(supply[CONF_TARIFF_ID])
        tariff_name = str(supply[CONF_TARIFF_NAME])
        fuel_type = str(supply.get(CONF_FUEL_TYPE, FUEL_ELECTRICITY))
        energy_flow = str(supply.get(CONF_ENERGY_FLOW, ENERGY_FLOW_IMPORT))
        try:
            tariff = await self.client.async_get_tariff(
                supplier_url, mpid, tariff_id
            )
        except TariffNotFoundError as err:
            self._create_issue(
                key,
                ISSUE_TARIFF_WITHDRAWN,
                translation_key="tariff_withdrawn",
                placeholders={
                    "supply": label,
                    "tariff_name": tariff_name,
                    "supplier_name": supplier_name,
                    "tariff_id": tariff_id,
                },
            )
            raise _SupplyFailure(
                f"Tariff {tariff_id} is no longer published by {mpid}"
            ) from err
        except (TiApiConnectionError, TiApiError) as err:
            self._create_issue(
                key,
                ISSUE_SUPPLIER_UNREACHABLE,
                translation_key="supplier_unreachable",
                placeholders={
                    "supply": label,
                    "supplier_name": supplier_name,
                    "error": str(err),
                },
            )
            raise _SupplyFailure(str(err)) from err
        # Clear connectivity/withdrawn issues on a successful fetch.
        self._clear_issue(key, ISSUE_TARIFF_WITHDRAWN)
        self._clear_issue(key, ISSUE_SUPPLIER_UNREACHABLE)
        if tariff.fuel_type != fuel_type or tariff.energy_flow != energy_flow:
            raise _SupplyFailure(
                f"Tariff {tariff_id} does not match the configured fuel/flow"
            )
        if tariff.tariff_type not in (TARIFF_TYPE_STATIC, TARIFF_TYPE_DYNAMIC):
            raise _SupplyFailure(
                f"Tariff {tariff_id} has unsupported type {tariff.tariff_type}"
            )
        if tariff.gsp_group_id is not None and tariff.gsp_group_id != self.region:
            self._create_issue(
                key,
                ISSUE_REGION_MISMATCH,
                translation_key="region_mismatch",
                placeholders={
                    "supply": label,
                    "tariff_name": tariff_name,
                    "tariff_region": tariff.gsp_group_id,
                    "configured_region": self.region,
                },
            )
            raise _SupplyFailure(
                f"Tariff {tariff_id} is for GSP group "
                f"{tariff.gsp_group_id}, not {self.region}"
            )
        self._clear_issue(key, ISSUE_REGION_MISMATCH)
        return tariff

    def _mark_supply_failed(
        self, key: SupplyKey, supply: dict[str, Any], error: str
    ) -> None:
        """Mark one supply unavailable, logging only on the loss transition."""
        self._available_supplies.discard(key)
        if key not in self._failed_supplies:
            self._failed_supplies.add(key)
            _LOGGER.error(
                "Supply %s (%s) failed to update: %s",
                supply_label(key),
                supply[CONF_TARIFF_ID],
                error,
            )

    def _mark_supply_recovered(
        self, key: SupplyKey, supply: dict[str, Any]
    ) -> None:
        """Mark one supply available, logging only on the recovery transition."""
        self._available_supplies.add(key)
        if key in self._failed_supplies:
            self._failed_supplies.discard(key)
            _LOGGER.info(
                "Supply %s (%s) recovered",
                supply_label(key),
                supply[CONF_TARIFF_ID],
            )

    async def _async_update_data(self) -> dict[SupplyKey, Tariff]:
        """Fetch every supply, keeping successes when others fail.

        When every supply fails the update fails as a whole, so a
        single-supply entry behaves as it did before multi-supply support.
        """
        self.update_interval = self._interval_for(self.supplies)
        results: dict[SupplyKey, Tariff] = {}
        failures: list[str] = []
        for supply in self.supplies:
            key = supply_key(supply)
            try:
                tariff = await self._async_fetch_supply(supply)
            except _SupplyFailure as err:
                failures.append(str(err))
                self._mark_supply_failed(key, supply, str(err))
            else:
                results[key] = tariff
                self._mark_supply_recovered(key, supply)
                self._note_price_change(key, tariff)
        if failures and not results:
            raise UpdateFailed("; ".join(failures))
        return results
