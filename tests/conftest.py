"""Pytest configuration for the TI integration tests."""

from __future__ import annotations

from collections.abc import Generator

import pytest

pytest_plugins = ["pytest_homeassistant_custom_component"]


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    enable_custom_integrations: None,  # noqa: ARG001
) -> Generator[None]:
    """Enable loading this custom integration in every test."""
    yield
