"""Provisional postcode -> electricity supply area (GSP group) mapping.

PROVISIONAL, DELIBERATELY SMALL LOOKUP
======================================

Spec section 13 leaves the production postcode-to-supply-area mapping open:
either reuse the platform's 2,855-outcode DNO polygon data, or ship a smaller
lookup. This slice ships the smaller lookup so the config flow is usable while
the real mapping is decided.

The mapping is keyed by postcode area (the letter prefix) with a handful of
outcode overrides for areas that span distribution boundaries. It covers the
common cases only and is **not** authoritative: boundary outcodes, and areas
absent from this table, may be wrong or rejected. The config flow therefore
lets the user override the detected region before choosing a supplier.

Gas note (step 2): real gas prices vary by LDZ, not electricity GSP group.
The dummy TI API gas tariffs, however, carry a `gsp_group_id` (verified
against the test API on 2026-12-09) and accept the same `gsp_group_id`
filter as electricity. Until real supplier data clarifies the LDZ key, gas
uses this same provisional GSP mapping and is marked provisional in the UI.
Do not treat this as a confirmed LDZ mapping.

Replace this module with the authoritative mapping in a later step.
"""

from __future__ import annotations

import re
from typing import Final

from .const import GSP_GROUP_NAMES

_FULL_POSTCODE_PATTERN: Final = re.compile(
    r"^(?:GIR0AA|[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2})$"
)
_AREA_PATTERN: Final = re.compile(r"^[A-Z]{1,2}")

# PROVISIONAL: postcode area -> GSP group id.
_GSP_GROUP_BY_AREA: Final[dict[str, str]] = {
    # Eastern
    "AL": "_A",
    "CB": "_A",
    "CM": "_A",
    "CO": "_A",
    "HP": "_A",
    "IP": "_A",
    "LU": "_A",
    "NR": "_A",
    "PE": "_A",
    "SG": "_A",
    "SS": "_A",
    "WD": "_A",
    # East Midlands
    "DE": "_B",
    "LE": "_B",
    "LN": "_B",
    "MK": "_B",
    "NG": "_B",
    "NN": "_B",
    # London
    "BR": "_C",
    "CR": "_C",
    "DA": "_C",
    "E": "_C",
    "EC": "_C",
    "EN": "_C",
    "HA": "_C",
    "IG": "_C",
    "KT": "_C",
    "N": "_C",
    "NW": "_C",
    "RM": "_C",
    "SE": "_C",
    "SM": "_C",
    "SW": "_C",
    "TW": "_C",
    "UB": "_C",
    "W": "_C",
    "WC": "_C",
    # Merseyside and North Wales
    "CH": "_D",
    "L": "_D",
    "LL": "_D",
    "WA": "_D",
    "WN": "_D",
    # West Midlands
    "B": "_E",
    "CV": "_E",
    "DY": "_E",
    "HR": "_E",
    "ST": "_E",
    "SY": "_E",
    "TF": "_E",
    "WR": "_E",
    "WS": "_E",
    "WV": "_E",
    # North Eastern
    "DH": "_F",
    "DL": "_F",
    "NE": "_F",
    "SR": "_F",
    "TS": "_F",
    # North Western
    "BB": "_G",
    "BD": "_G",
    "BL": "_G",
    "CA": "_G",
    "FY": "_G",
    "HX": "_G",
    "LA": "_G",
    "M": "_G",
    "OL": "_G",
    "PR": "_G",
    "SK": "_G",
    # Southern
    "BH": "_H",
    "DT": "_H",
    "GU": "_H",
    "OX": "_H",
    "PO": "_H",
    "RG": "_H",
    "SL": "_H",
    "SN": "_H",
    "SO": "_H",
    "SP": "_H",
    # South Eastern
    "BN": "_J",
    "CT": "_J",
    "ME": "_J",
    "RH": "_J",
    "TN": "_J",
    # South Western
    "BA": "_K",
    "BS": "_K",
    "EX": "_K",
    "GL": "_K",
    "PL": "_K",
    "TA": "_K",
    "TQ": "_K",
    "TR": "_K",
    # South Wales
    "CF": "_L",
    "NP": "_L",
    "SA": "_L",
    # Yorkshire
    "DN": "_M",
    "HD": "_M",
    "HG": "_M",
    "HU": "_M",
    "LS": "_M",
    "S": "_M",
    "WF": "_M",
    "YO": "_M",
    # South Scotland
    "DG": "_N",
    "EH": "_N",
    "FK": "_N",
    "G": "_N",
    "KA": "_N",
    "KY": "_N",
    "ML": "_N",
    "TD": "_N",
    # North Scotland
    "AB": "_P",
    "DD": "_P",
    "HS": "_P",
    "IV": "_P",
    "KW": "_P",
    "PA": "_P",
    "PH": "_P",
    "ZE": "_P",
}

# PROVISIONAL: outcode overrides where the area spans distribution boundaries.
_GSP_GROUP_BY_OUTCODE: Final[dict[str, str]] = {
    # Mid-Wales outcodes inside the SY (Shrewsbury) area are SP Manweb, not
    # West Midlands.
    "SY23": "_D",
    "SY24": "_D",
    "SY25": "_D",
    # Llandrindod Wells (Powys) is SP Manweb (Merseyside and North Wales).
    "LD1": "_D",
    "LD2": "_D",
    "LD3": "_D",
    "LD4": "_D",
    "LD5": "_D",
    "LD6": "_D",
    # Crewe / Nantwich are SP Manweb, not North Western.
    "CW1": "_D",
    "CW2": "_D",
    "CW3": "_D",
    "CW5": "_D",
    # Northern Ireland has no GSP group: deliberately absent so setup fails
    # with a clear unsupported-region error instead of picking a tariff for
    # the wrong market. (BT is not in the area table either.)
}


class PostcodeError(ValueError):
    """Base class for postcode mapping errors."""


class InvalidPostcodeError(PostcodeError):
    """The postcode does not look like a UK postcode."""


class UnsupportedRegionError(PostcodeError):
    """The postcode is valid but not covered by the provisional lookup."""


def normalise_postcode(postcode: str) -> str:
    """Return a postcode in canonical upper-case, single-space form."""
    compact = "".join(postcode.split()).upper()
    if not _FULL_POSTCODE_PATTERN.match(compact):
        raise InvalidPostcodeError(postcode)
    return f"{compact[:-3]} {compact[-3:]}"


def region_for_postcode(postcode: str) -> str:
    """Return the provisional GSP group id for a UK postcode."""
    normalised = normalise_postcode(postcode)
    outcode = normalised.split(" ", maxsplit=1)[0]
    area_match = _AREA_PATTERN.match(outcode)
    if area_match is None:  # pragma: no cover - guaranteed by the pattern
        raise InvalidPostcodeError(postcode)
    if (group := _GSP_GROUP_BY_OUTCODE.get(outcode)) is not None:
        return group
    if (group := _GSP_GROUP_BY_AREA.get(area_match.group(0))) is not None:
        return group
    raise UnsupportedRegionError(postcode)


def region_name(gsp_group: str) -> str:
    """Return the human-readable name for a GSP group id."""
    return GSP_GROUP_NAMES.get(gsp_group, gsp_group)
