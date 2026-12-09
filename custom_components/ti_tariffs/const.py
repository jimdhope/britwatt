"""Constants for the SSES Tariff Interoperability (TI) integration."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import timedelta
from typing import Any, Final

DOMAIN: Final = "ti_tariffs"
NAME: Final = "BritWatt"

#: Base URL of the RECCo TI Supplier Register (production host).
#:
#: The production register currently returns the same dummy data as the
#: test register (7 suppliers, 2 active: BGAS, 0005); live supplier data
#: is expected 17-18 February 2027, and the integration will pick real
#: suppliers up with no further code change. The active suppliers' tariff
#: endpoints still point at the test host, so tariff data is unchanged.
REGISTER_URL: Final = "https://api.retailenergycode.co.uk/supplier-register"

#: Static tariffs rarely change and the spec asks for six-hourly supplier polls.
UPDATE_INTERVAL_STATIC: Final = timedelta(hours=6)
#: Dynamic tariffs have half-hour windows; poll hourly to pick up refreshed
#: windows while keeping the local window calculation as the source of truth.
UPDATE_INTERVAL_DYNAMIC: Final = timedelta(hours=1)

#: Domestic VAT rate. The TI API publishes ex-VAT prices only; the spec says the
#: dashboard price must include VAT. Overridable per entry via options.
DEFAULT_VAT_RATE: Final = 0.05

FUEL_ELECTRICITY: Final = "E"
FUEL_GAS: Final = "G"

#: Human-readable fuel names, keyed by TI fuel code.
#: The lowercase form doubles as the suffix in fuel-specific entity translation keys.
FUEL_NAMES: Final[dict[str, str]] = {
    FUEL_ELECTRICITY: "Electricity",
    FUEL_GAS: "Gas",
}
ENERGY_FLOW_IMPORT: Final = "I"
ENERGY_FLOW_EXPORT: Final = "E"
TARIFF_TYPE_STATIC: Final = "static"
TARIFF_TYPE_DYNAMIC: Final = "dynamic"

CONF_POSTCODE: Final = "postcode"
CONF_GSP_GROUP: Final = "gsp_group"
CONF_MPID: Final = "mpid"
CONF_SUPPLIER_NAME: Final = "supplier_name"
CONF_SUPPLIER_URL: Final = "supplier_url"
CONF_TARIFF_ID: Final = "tariff_id"
CONF_TARIFF_NAME: Final = "tariff_name"
CONF_PAYMENT_METHOD: Final = "payment_method"
CONF_VAT_RATE: Final = "vat_rate"
CONF_FUEL_TYPE: Final = "fuel_type"
CONF_ENERGY_FLOW: Final = "energy_flow"
CONF_TARIFF_TYPE: Final = "tariff_type"

#: One entry holds a list of supplies under this key. Each supply is a dict
#: keyed by the CONF_* constants above (fuel_type, energy_flow, mpid,
#: supplier_name, supplier_url, tariff_id, tariff_name, payment_method and
#: tariff_type). Postcode and GSP group stay at entry level because they
#: describe the property, not one supply.
CONF_SUPPLIES: Final = "supplies"

#: Reconfigure-only field naming the existing supplies to re-pick.
CONF_CHANGE_SUPPLIES: Final = "change_supplies"

UNIT_GBP_PER_KWH: Final = "GBP/kWh"
UNIT_GBP_PER_DAY: Final = "GBP/day"

#: GSP electricity distribution groups. Human names for the config flow and
#: device attributes; the ids are what the TI supplier endpoints accept.
GSP_GROUP_NAMES: Final[dict[str, str]] = {
    "_A": "Eastern",
    "_B": "East Midlands",
    "_C": "London",
    "_D": "Merseyside and North Wales",
    "_E": "West Midlands",
    "_F": "North Eastern",
    "_G": "North Western",
    "_H": "Southern",
    "_J": "South Eastern",
    "_K": "South Western",
    "_L": "South Wales",
    "_M": "Yorkshire",
    "_N": "South Scotland",
    "_P": "North Scotland",
}

ISSUE_TARIFF_WITHDRAWN: Final = "tariff_withdrawn"
ISSUE_SUPPLIER_UNREACHABLE: Final = "supplier_unreachable"
ISSUE_REGION_MISMATCH: Final = "region_mismatch"

#: Every repair-issue type the coordinator can raise, one at a time per supply.
ISSUE_TYPES: Final = (
    ISSUE_TARIFF_WITHDRAWN,
    ISSUE_SUPPLIER_UNREACHABLE,
    ISSUE_REGION_MISMATCH,
)


def fuel_name(fuel_type: str) -> str:
    """Return the display name for a TI fuel code, or the code itself if it is unknown."""
    return FUEL_NAMES.get(fuel_type, fuel_type)


def fuel_slug(fuel_type: str) -> str:
    """Return the lowercase fuel slug used at the end of entity translation keys."""
    return fuel_name(fuel_type).lower()


#: Stable per-supply key inside one entry: (fuel_type, energy_flow), for
#: example ("E", "I") for electricity import. An entry holds at most one
#: supply per fuel/flow pair, so the pair identifies a supply.
SupplyKey = tuple[str, str]


def supply_key(supply: Mapping[str, Any]) -> SupplyKey:
    """Return the stable key for one supply dict: (fuel_type, energy_flow)."""
    return (
        str(supply.get(CONF_FUEL_TYPE, FUEL_ELECTRICITY)),
        str(supply.get(CONF_ENERGY_FLOW, ENERGY_FLOW_IMPORT)),
    )


def _flow_word(energy_flow: str) -> str:
    """Return the lowercase word for an energy-flow code."""
    if energy_flow == ENERGY_FLOW_EXPORT:
        return "export"
    if energy_flow == ENERGY_FLOW_IMPORT:
        return "import"
    return energy_flow.lower()


def supply_slug(key: SupplyKey) -> str:
    """Return the slug for one supply, for example electricity_import."""
    return f"{fuel_slug(key[0])}_{_flow_word(key[1])}"


def supply_label(key: SupplyKey) -> str:
    """Return the display label for one supply, for example Electricity import."""
    return f"{fuel_name(key[0])} {_flow_word(key[1])}"


def supply_issue_id(entry_id: str, key: SupplyKey, issue: str) -> str:
    """Return the repair-issue id for one supply and issue type.

    The supply slug is part of the id, so the issue registry shows which
    supply (fuel and flow) a problem belongs to.
    """
    return f"{entry_id}_{supply_slug(key)}_{issue}"


def supply_unique_id(entry_id: str, key: SupplyKey, role: str) -> str:
    """Return the unique id for one sensor of one supply.

    The fuel and flow are part of the id, so supplies that share a tariff
    name still get distinct entities.
    """
    return f"{entry_id}_{supply_slug(key)}_{role}"


def _deduplicated_values(supplies: Sequence[Mapping[str, Any]], conf_key: str) -> list[str]:
    """Return the non-empty values of one supply key, deduplicated in order."""
    values: list[str] = []
    for supply in supplies:
        value = str(supply.get(conf_key, ""))
        if value and value not in values:
            values.append(value)
    return values


def supplier_names(supplies: Sequence[Mapping[str, Any]]) -> list[str]:
    """Return the deduplicated supplier names held by an entry's supplies."""
    return _deduplicated_values(supplies, CONF_SUPPLIER_NAME)


def tariff_names(supplies: Sequence[Mapping[str, Any]]) -> list[str]:
    """Return the deduplicated tariff names held by an entry's supplies."""
    return _deduplicated_values(supplies, CONF_TARIFF_NAME)


def tariff_ids(supplies: Sequence[Mapping[str, Any]]) -> list[str]:
    """Return the deduplicated tariff ids held by an entry's supplies."""
    return _deduplicated_values(supplies, CONF_TARIFF_ID)


def build_supply(
    *,
    fuel_type: str,
    energy_flow: str,
    mpid: str,
    supplier_name: str,
    supplier_url: str,
    tariff_id: str,
    tariff_name: str,
    payment_method: str | None,
    tariff_type: str,
) -> dict[str, Any]:
    """Return one supply dict for a config entry.

    Gas export does not exist, so a gas/export combination is rejected here
    rather than stored.
    """
    if fuel_type == FUEL_GAS and energy_flow == ENERGY_FLOW_EXPORT:
        raise ValueError("Gas export supplies do not exist")
    return {
        CONF_FUEL_TYPE: fuel_type,
        CONF_ENERGY_FLOW: energy_flow,
        CONF_MPID: mpid,
        CONF_SUPPLIER_NAME: supplier_name,
        CONF_SUPPLIER_URL: supplier_url,
        CONF_TARIFF_ID: tariff_id,
        CONF_TARIFF_NAME: tariff_name,
        CONF_PAYMENT_METHOD: payment_method,
        CONF_TARIFF_TYPE: tariff_type,
    }


def _is_supported_supply(supply: Mapping[str, Any]) -> bool:
    """Return False for supplies that cannot exist (gas export)."""
    return not (
        supply.get(CONF_FUEL_TYPE) == FUEL_GAS
        and supply.get(CONF_ENERGY_FLOW) == ENERGY_FLOW_EXPORT
    )


def entry_supplies(data: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Return the supplies held by a config entry.

    Entries store their supplies under CONF_SUPPLIES. An entry stored in the
    flat single-supply shape (per-supply keys at entry level) is read as a
    one-item list, so loading works whether or not its data has been
    migrated to the supplies shape.
    """
    raw = data.get(CONF_SUPPLIES)
    supplies: list[dict[str, Any]]
    if isinstance(raw, list):
        supplies = [dict(item) for item in raw if isinstance(item, Mapping)]
    elif CONF_TARIFF_ID in data:
        supplies = [
            {
                CONF_FUEL_TYPE: data.get(CONF_FUEL_TYPE, FUEL_ELECTRICITY),
                CONF_ENERGY_FLOW: data.get(CONF_ENERGY_FLOW, ENERGY_FLOW_IMPORT),
                CONF_MPID: data.get(CONF_MPID),
                CONF_SUPPLIER_NAME: data.get(CONF_SUPPLIER_NAME),
                CONF_SUPPLIER_URL: data.get(CONF_SUPPLIER_URL),
                CONF_TARIFF_ID: data.get(CONF_TARIFF_ID),
                CONF_TARIFF_NAME: data.get(CONF_TARIFF_NAME),
                CONF_PAYMENT_METHOD: data.get(CONF_PAYMENT_METHOD),
                CONF_TARIFF_TYPE: data.get(CONF_TARIFF_TYPE, TARIFF_TYPE_STATIC),
            }
        ]
    else:
        supplies = []
    return [supply for supply in supplies if _is_supported_supply(supply)]


def entry_title(postcode: str, supplies: Sequence[Mapping[str, Any]]) -> str:
    """Return the entry title: postcode, then deduplicated supplier names."""
    return f"{postcode} \u2014 {', '.join(supplier_names(supplies))}"
