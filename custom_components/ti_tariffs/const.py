"""Constants for the SSES Tariff Interoperability (TI) integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "ti_tariffs"
NAME: Final = "Tariff Interoperability"

#: Base URL of the RECCo TI Supplier Register.
#:
#: The test register is the only register with data until supplier endpoints
#: carry production data (go-live 18 February 2027). When that happens, switch
#: this to https://api.retailenergycode.co.uk/supplier-register.
REGISTER_URL: Final = "https://api-test.retailenergycode.co.uk/supplier-register"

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

PAYMENT_METHOD_NAMES: Final[dict[str, str]] = {
    "direct_debit": "direct debit",
    "prepayment": "prepayment",
    "monthly_cash": "monthly cash",
    "quarterly_cash": "quarterly cash",
    "other": "other",
}

FUEL_TYPE_NAMES: Final[dict[str, str]] = {
    FUEL_ELECTRICITY: "Electricity",
    FUEL_GAS: "Gas",
}

ENERGY_FLOW_NAMES: Final[dict[str, str]] = {
    ENERGY_FLOW_IMPORT: "Import",
    ENERGY_FLOW_EXPORT: "Export",
}

TARIFF_TYPE_NAMES: Final[dict[str, str]] = {
    TARIFF_TYPE_STATIC: "Static",
    TARIFF_TYPE_DYNAMIC: "Dynamic",
}

ISSUE_TARIFF_WITHDRAWN: Final = "tariff_withdrawn"
ISSUE_SUPPLIER_UNREACHABLE: Final = "supplier_unreachable"
ISSUE_REGION_MISMATCH: Final = "region_mismatch"
