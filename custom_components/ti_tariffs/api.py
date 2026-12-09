"""Async client for the SSES Tariff Interoperability (TI) Phase 1a APIs.

The client is deliberately usable without Home Assistant: it takes an
`aiohttp.ClientSession` (the integration injects Home Assistant's web session)
and returns typed dataclasses. Parsing functions are public so they can be
tested against captured API payloads.

Data quirks handled here (spec section 2, verified against the dummy API):
- snake_case field names;
- `percentage_green` may be the text "N/A" instead of a number;
- fuel is a single-letter code ("E" electricity, "G" gas);
- prices and standing charges are ex-VAT strings and are kept as `Decimal`;
- static rate segments may include the dynamic fields as JSON nulls;
- tariff names are not unique, so callers key on (MPID, tariff_id).
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any, Final
from urllib.parse import quote

import aiohttp

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT: Final = aiohttp.ClientTimeout(total=30)


class TiApiError(Exception):
    """Base error for the TI API client."""


class TiApiConnectionError(TiApiError):
    """The endpoint could not be reached."""


class TiApiResponseError(TiApiError):
    """The endpoint returned an unexpected response."""


class TiApiRateLimitError(TiApiResponseError):
    """The endpoint asked us to slow down."""


class TariffNotFoundError(TiApiResponseError):
    """The supplier does not publish the requested tariff."""


@dataclass(frozen=True, slots=True)
class SupplierEndpoint:
    """An entry from the RECCo TI Supplier Register."""

    mpid: str
    company_legal_name: str
    url: str
    active: bool


@dataclass(frozen=True, slots=True)
class TariffSummary:
    """A tariff as listed by `GET {endpoint}/tariffs/{mpid}`."""

    tariff_id: str
    name: str
    tariff_type: str
    fuel_type: str
    gsp_group_id: str | None = None
    payment_method: str | None = None
    energy_flow: str | None = None
    last_modified: datetime | None = None


@dataclass(frozen=True, slots=True)
class TariffRate:
    """One price segment of a tariff."""

    type_of_use: str
    unit_price: Decimal
    days: tuple[str, ...] = ()
    time_from: time | None = None
    time_to: time | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    min_kwh: Decimal | None = None
    max_kwh: Decimal | None = None

    @property
    def is_dynamic(self) -> bool:
        """Return True for a half-hourly (dynamic) segment."""
        return self.valid_from is not None or self.valid_to is not None

    def applies_at(self, when: datetime) -> bool:
        """Return True if this segment covers the given time."""
        if self.is_dynamic:
            if self.valid_from is not None and when < self.valid_from:
                return False
            return not (self.valid_to is not None and when >= self.valid_to)
        if self.days and "All" not in self.days and when.strftime("%A") not in self.days:
            return False
        if self.time_from is None or self.time_to is None:
            return True
        local = when.time().replace(microsecond=0)
        if self.time_from <= self.time_to:
            return self.time_from <= local <= self.time_to
        # Segment wraps over midnight, e.g. 23:00:00 - 06:00:00.
        return local >= self.time_from or local <= self.time_to

    @property
    def window_label(self) -> str | None:
        """Return a human-readable time window, if this is a timed segment."""
        if self.time_from is None or self.time_to is None:
            return None
        return f"{self.time_from.strftime('%H:%M')}-{self.time_to.strftime('%H:%M')}"

    @property
    def dynamic_window_label(self) -> str | None:
        """Return a human-readable datetime window for a dynamic segment."""
        if self.valid_from is None and self.valid_to is None:
            return None
        start = self.valid_from.isoformat() if self.valid_from is not None else "?"
        end = self.valid_to.isoformat() if self.valid_to is not None else "?"
        return f"{start} to {end}"


@dataclass(frozen=True, slots=True)
class Tariff:
    """Full tariff pricing data from `GET {endpoint}/tariff/{mpid}/{id}`."""

    tariff_id: str
    name: str
    description: str
    tariff_type: str
    fuel_type: str
    energy_flow: str | None
    payment_method: str | None
    gsp_group_id: str | None
    standing_charge: Decimal | None
    rates: tuple[TariffRate, ...]
    last_modified: datetime | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    percentage_green: float | None = None
    comments: str | None = None
    meter_type: tuple[str, ...] = ()

    def select_rate(self, when: datetime) -> TariffRate | None:
        """Return the price segment that applies at `when`.

        For static tariffs, block tariffs publish several bands with the same
        time window; the cheapest/first band (lowest `min_kwh`) is returned.
        Time-of-use tariffs return the band active at `when`. For dynamic
        tariffs, the window matching `when` is returned.
        """
        applicable = [rate for rate in self.rates if rate.applies_at(when)]
        if not applicable:
            return None
        if self.tariff_type == "dynamic":
            # Dynamic windows should not overlap; pick the one starting latest.
            return max(
                applicable,
                key=lambda rate: rate.valid_from or datetime.min.replace(tzinfo=UTC),
            )
        return min(
            applicable,
            key=lambda rate: (
                rate.type_of_use.lower() != "all",
                rate.min_kwh if rate.min_kwh is not None else Decimal(0),
            ),
        )

    def next_rate(self, when: datetime) -> TariffRate | None:
        """Return the next dynamic price segment after `when`."""
        if self.tariff_type != "dynamic":
            return None
        upcoming = [
            rate
            for rate in self.rates
            if rate.valid_from is not None and rate.valid_from > when
        ]
        if not upcoming:
            return None
        return min(upcoming, key=lambda rate: rate.valid_from or datetime.max.replace(tzinfo=UTC))

    def cheapest_rate_today(self, when: datetime) -> TariffRate | None:
        """Return the cheapest dynamic segment for the local day of `when`."""
        if self.tariff_type != "dynamic":
            return None
        day = when.date()
        same_day = [
            rate
            for rate in self.rates
            if rate.valid_from is not None and rate.valid_from.date() == day
        ]
        if not same_day:
            return None
        return min(same_day, key=lambda rate: rate.unit_price)

    def next_rate_change(self, after: datetime) -> datetime | None:
        """Return the next local time a segment could start or end.

        Used to refresh the sensor at time-of-use boundaries between polls.
        Only segment boundaries and midnight are considered; days are scanned
        for the next week so day-of-week segments are covered.
        """
        if not self.rates:
            return None
        if after.tzinfo is None:
            raise ValueError("next_rate_change() requires an aware datetime")
        if self.tariff_type == "dynamic":
            boundaries = [
                boundary
                for rate in self.rates
                for boundary in (rate.valid_from, rate.valid_to)
                if boundary is not None and boundary > after
            ]
            return min(boundaries) if boundaries else None
        # applies_at() treats time_to as inclusive (04:59:59 still belongs to
        # the 00:00-04:59:59 window), so a window actually changes one second
        # after time_to. Keep the offset with each boundary.
        boundary_offsets: dict[time, int] = {time(0, 0): 0}
        for rate in self.rates:
            if rate.time_from is not None:
                boundary_offsets.setdefault(rate.time_from, 0)
            if rate.time_to is not None:
                boundary_offsets[rate.time_to] = 1
        candidates: set[datetime] = set()
        for day_offset in range(8):
            day: date = (after + timedelta(days=day_offset)).date()
            for boundary, extra_seconds in boundary_offsets.items():
                candidate = datetime.combine(
                    day, boundary, tzinfo=after.tzinfo
                ) + timedelta(seconds=extra_seconds)
                if candidate > after:
                    candidates.add(candidate)
        return min(candidates) if candidates else None


def _as_mapping(value: object, context: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TiApiResponseError(f"{context}: expected a JSON object")
    return value


def _as_sequence(value: object, context: str) -> list[Any]:
    if not isinstance(value, list):
        raise TiApiResponseError(f"{context}: expected a JSON array")
    return value


def _require_str(data: Mapping[str, Any], key: str, context: str) -> str:
    value = data.get(key)
    if not isinstance(value, str) or not value:
        raise TiApiResponseError(f"{context}: missing or invalid '{key}'")
    return value


def _optional_str(data: Mapping[str, Any], key: str, context: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise TiApiResponseError(f"{context}: invalid '{key}'")
    return value or None


def _parse_decimal(value: object, context: str) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise TiApiResponseError(f"{context}: expected a numeric value")
    try:
        return Decimal(str(value))
    except InvalidOperation as err:
        raise TiApiResponseError(f"{context}: invalid numeric value") from err


def _optional_decimal(
    data: Mapping[str, Any], key: str, context: str
) -> Decimal | None:
    value = data.get(key)
    if value is None or value == "":
        return None
    return _parse_decimal(value, f"{context}.{key}")


def _optional_datetime(
    data: Mapping[str, Any], key: str, context: str
) -> datetime | None:
    value = data.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise TiApiResponseError(f"{context}: invalid '{key}'")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as err:
        raise TiApiResponseError(f"{context}: invalid '{key}'") from err
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed


def _optional_time(data: Mapping[str, Any], key: str, context: str) -> time | None:
    value = data.get(key)
    if value is None or value == "":
        return None
    if not isinstance(value, str):
        raise TiApiResponseError(f"{context}: invalid '{key}'")
    try:
        return time.fromisoformat(value)
    except ValueError as err:
        raise TiApiResponseError(f"{context}: invalid '{key}'") from err


def _parse_percentage_green(data: Mapping[str, Any]) -> float | None:
    """Return green percentage, treating the API's "N/A" text as unknown."""
    raw = data.get("percentage_green")
    if raw is None or raw == "N/A":
        return None
    if not isinstance(raw, (int, float, str)):
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def parse_supplier(data: Mapping[str, Any]) -> SupplierEndpoint:
    """Parse one supplier register entry."""
    context = "supplier"
    return SupplierEndpoint(
        mpid=_require_str(data, "supplier_mpid", context),
        company_legal_name=_require_str(data, "company_legal_name", context),
        url=_require_str(data, "url", context).rstrip("/"),
        active=data.get("active") is True,
    )


def parse_suppliers(payload: object) -> list[SupplierEndpoint]:
    """Parse the supplier register response."""
    root = _as_mapping(payload, "supplier register")
    suppliers: list[SupplierEndpoint] = []
    for item in _as_sequence(root.get("data"), "supplier register.data"):
        try:
            suppliers.append(parse_supplier(_as_mapping(item, "supplier")))
        except TiApiResponseError as err:
            _LOGGER.warning("Skipping malformed supplier entry: %s", err)
    return suppliers


def parse_tariff_summary(data: Mapping[str, Any]) -> TariffSummary:
    """Parse one tariff summary entry."""
    context = "tariff summary"
    return TariffSummary(
        tariff_id=_require_str(data, "tariff_id", context),
        name=_require_str(data, "name", context),
        tariff_type=_require_str(data, "tariff_type", context),
        fuel_type=_require_str(data, "fuel_type", context),
        gsp_group_id=_optional_str(data, "gsp_group_id", context),
        payment_method=_optional_str(data, "payment_method", context),
        energy_flow=_optional_str(data, "metering_point_energy_flow", context),
        last_modified=_optional_datetime(data, "last_modified", context),
    )


def parse_tariffs(payload: object) -> list[TariffSummary]:
    """Parse the tariff summary list response."""
    root = _as_mapping(payload, "tariff list")
    tariffs: list[TariffSummary] = []
    for item in _as_sequence(root.get("data"), "tariff list.data"):
        try:
            tariffs.append(parse_tariff_summary(_as_mapping(item, "tariff summary")))
        except TiApiResponseError as err:
            _LOGGER.warning("Skipping malformed tariff summary: %s", err)
    return tariffs


def parse_rate(data: Mapping[str, Any], context: str) -> TariffRate:
    """Parse one rate segment.

    Static segments in the dummy data also carry `valid_from`/`valid_to` as
    nulls, and dynamic segments carry `time_from`/`time_to` as nulls. Both are
    tolerated; a segment with dynamic validity is treated as dynamic.
    """
    raw_days = data.get("tariff_days")
    days: tuple[str, ...] = ()
    if isinstance(raw_days, list):
        days = tuple(day for day in raw_days if isinstance(day, str))
    return TariffRate(
        type_of_use=_optional_str(data, "type_of_use", context) or "all",
        unit_price=_parse_decimal(data.get("unit_price"), f"{context}.unit_price"),
        days=days,
        time_from=_optional_time(data, "time_from", context),
        time_to=_optional_time(data, "time_to", context),
        valid_from=_optional_datetime(data, "valid_from", context),
        valid_to=_optional_datetime(data, "valid_to", context),
        min_kwh=_optional_decimal(data, "min_kWh", context),
        max_kwh=_optional_decimal(data, "max_kWh", context),
    )


def parse_tariff(tariff_id: str, payload: object) -> Tariff:
    """Parse the tariff detail response."""
    data = _as_mapping(payload, "tariff")
    context = "tariff"
    rates = tuple(
        parse_rate(_as_mapping(item, context), context)
        for item in _as_sequence(data.get("rates"), "tariff.rates")
    )
    meter_type: tuple[str, ...] = ()
    if isinstance(raw_meter_type := data.get("meter_type"), list):
        meter_type = tuple(item for item in raw_meter_type if isinstance(item, str))
    return Tariff(
        tariff_id=tariff_id,
        name=_require_str(data, "name", context),
        description=_optional_str(data, "description", context) or "",
        tariff_type=_require_str(data, "tariff_type", context),
        fuel_type=_require_str(data, "fuel_type", context),
        energy_flow=_optional_str(data, "metering_point_energy_flow", context),
        payment_method=_optional_str(data, "payment_method", context),
        gsp_group_id=_optional_str(data, "gsp_group_id", context),
        standing_charge=_optional_decimal(data, "standing_charge", context),
        rates=rates,
        last_modified=_optional_datetime(data, "last_modified", context),
        valid_from=_optional_datetime(data, "valid_from", context),
        valid_to=_optional_datetime(data, "valid_to", context),
        percentage_green=_parse_percentage_green(data),
        comments=_optional_str(data, "comments", context),
        meter_type=meter_type,
    )


class TiTariffClient:
    """Client for the central register and an individual supplier endpoint."""

    def __init__(self, session: aiohttp.ClientSession) -> None:
        """Initialise the client with an aiohttp session (Home Assistant's)."""
        self._session = session

    async def async_get_suppliers(self, register_url: str) -> list[SupplierEndpoint]:
        """Return the suppliers published by the central register."""
        payload = await self._async_get_json(
            f"{register_url.rstrip('/')}/suppliers", params={"active": "true"}
        )
        return parse_suppliers(payload)

    async def async_get_tariffs(
        self,
        endpoint_url: str,
        mpid: str,
        *,
        fuel_type: str,
        gsp_group_id: str,
        energy_flow: str,
    ) -> list[TariffSummary]:
        """Return tariff summaries filtered by fuel, region and flow."""
        payload = await self._async_get_json(
            f"{endpoint_url.rstrip('/')}/tariffs/{quote(mpid, safe='')}",
            params={
                "fuel_type": fuel_type,
                "gsp_group_id": gsp_group_id,
                "metering_point_energy_flow": energy_flow,
            },
        )
        return parse_tariffs(payload)

    async def async_get_tariff(
        self, endpoint_url: str, mpid: str, tariff_id: str
    ) -> Tariff:
        """Return full pricing data for one tariff."""
        payload = await self._async_get_json(
            f"{endpoint_url.rstrip('/')}/tariff/{quote(mpid, safe='')}"
            f"/{quote(tariff_id, safe='')}"
        )
        return parse_tariff(tariff_id, payload)

    async def _async_get_json(
        self,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
    ) -> Any:
        """GET a JSON document, translating transport and status errors."""
        try:
            async with self._session.get(
                url,
                params=params,
                headers={"Accept": "application/json"},
                timeout=REQUEST_TIMEOUT,
            ) as response:
                if response.status == 404:
                    raise TariffNotFoundError(f"Not found: {response.url}")
                if response.status == 429:
                    raise TiApiRateLimitError(
                        f"Rate limited by {response.url.host}"
                    )
                if response.status != 200:
                    raise TiApiResponseError(
                        f"Unexpected status {response.status} from {response.url}"
                    )
                try:
                    return await response.json(content_type=None)
                except ValueError as err:
                    raise TiApiResponseError(
                        f"Invalid JSON from {response.url}"
                    ) from err
        except TimeoutError as err:
            raise TiApiConnectionError(f"Timeout talking to {url}") from err
        except aiohttp.ClientError as err:
            raise TiApiConnectionError(f"Error talking to {url}: {err}") from err
