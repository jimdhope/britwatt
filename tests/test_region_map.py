"""Tests for the provisional postcode -> GSP group mapping."""

from __future__ import annotations

import pytest

from custom_components.ti_tariffs.region_map import (
    InvalidPostcodeError,
    UnsupportedRegionError,
    normalise_postcode,
    region_for_postcode,
    region_name,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("sw1a1aa", "SW1A 1AA"),
        ("  SW1A   1AA  ", "SW1A 1AA"),
        ("m1 1ae", "M1 1AE"),
        ("B338TH", "B33 8TH"),
        ("EC1A1BB", "EC1A 1BB"),
        ("GIR 0AA", "GIR 0AA"),
    ],
)
def test_normalise_postcode(raw: str, expected: str) -> None:
    assert normalise_postcode(raw) == expected


@pytest.mark.parametrize(
    "raw", ["", "nope", "SW1A", "1234 567", "SW1A 1A", "ZZ99 9ZZZ"]
)
def test_invalid_postcode(raw: str) -> None:
    with pytest.raises(InvalidPostcodeError):
        normalise_postcode(raw)


@pytest.mark.parametrize(
    ("postcode", "expected"),
    [
        ("SW1A 1AA", "_C"),  # London
        ("NR1 1AA", "_A"),  # Eastern
        ("M1 1AE", "_G"),  # North Western
        ("B1 1AA", "_E"),  # West Midlands
        ("EH1 1YZ", "_N"),  # South Scotland
        ("CF10 1EP", "_L"),  # South Wales
        ("BS1 4DJ", "_K"),  # South Western
        ("LS1 1UR", "_M"),  # Yorkshire
        ("SY23 1AA", "_D"),  # outcode override: mid-Wales is SP Manweb
        ("LD1 5AA", "_D"),  # outcode override: Powys is SP Manweb
        ("CW1 2AA", "_D"),  # outcode override: Crewe is SP Manweb
        ("SY1 1AA", "_E"),  # Shrewsbury stays West Midlands
    ],
)
def test_region_for_postcode(postcode: str, expected: str) -> None:
    assert region_for_postcode(postcode) == expected


@pytest.mark.parametrize(
    "postcode",
    [
        "ZZ1 1ZZ",  # not a real area
        "BT1 1AA",  # Northern Ireland: no GSP group
        "GIR 0AA",  # non-geographic
    ],
)
def test_unsupported_regions_raise(postcode: str) -> None:
    with pytest.raises(UnsupportedRegionError):
        region_for_postcode(postcode)


def test_region_name() -> None:
    assert region_name("_C") == "London"
    assert region_name("_Z") == "_Z"
