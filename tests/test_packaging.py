"""Tests for the BritWatt packaging: manifest, brands, blueprint and CI."""

from __future__ import annotations

import json
import struct
from pathlib import Path
from typing import Any

import yaml

from custom_components.ti_tariffs.const import DOMAIN, NAME

ROOT: Path = Path(__file__).resolve().parent.parent
REPO_URL: str = "https://github.com/jimdhope/britwatt"
BLUEPRINT_REL: str = "blueprints/automation/ti_tariffs/cheapest_window_run.yaml"
IMPORT_URL: str = (
    "https://my.home-assistant.io/redirect/blueprint_import/"
    "?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2F"
    "jimdhope%2Fbritwatt%2Fmain%2Fblueprints%2Fautomation%2F"
    "ti_tariffs%2Fcheapest_window_run.yaml"
)


def _png_size(data: bytes) -> tuple[int, int]:
    """Return the (width, height) from a PNG IHDR chunk."""
    return struct.unpack(">II", data[16:24])


def _load_json(relative: str) -> dict[str, Any]:
    """Load a JSON file from the repository root."""
    loaded: Any = json.loads((ROOT / relative).read_text(encoding="utf-8"))
    assert isinstance(loaded, dict)
    return loaded


def test_manifest_branding() -> None:
    """The manifest carries the BritWatt display name on the ti_tariffs domain."""
    manifest = _load_json("custom_components/ti_tariffs/manifest.json")
    assert manifest["domain"] == "ti_tariffs"
    assert manifest["name"] == "BritWatt"
    assert manifest["version"] == "0.1.0"
    assert manifest["documentation"] == REPO_URL
    assert manifest["issue_tracker"] == f"{REPO_URL}/issues"
    assert manifest["codeowners"] == ["@jimdhope"]
    assert manifest["categories"] == ["energy"]
    assert manifest["config_flow"] is True


def test_domain_and_display_name_constants() -> None:
    """The domain is unchanged; only the display name is BritWatt."""
    assert DOMAIN == "ti_tariffs"
    assert NAME == "BritWatt"


def test_hacs_json() -> None:
    """hacs.json names BritWatt and targets the supported HA version."""
    hacs = _load_json("hacs.json")
    assert hacs["name"] == "BritWatt"
    assert hacs["country"] == "GB"
    assert hacs["render_readme"] is True
    assert hacs["homeassistant"] == "2026.10.0"


def test_brand_assets_are_jims_originals() -> None:
    """Brand images match the supplied artwork and sit where tools expect them."""
    icon = (ROOT / "brand" / "icon.png").read_bytes()
    logo = (ROOT / "brand" / "logo.png").read_bytes()
    assert _png_size(icon) == (256, 256)
    assert _png_size(logo) == (1024, 1024)
    # The supplied files in the repository root are the source of truth.
    assert (ROOT / "britwatt-icon.png").read_bytes() == icon
    assert (ROOT / "britwatt-logo.png").read_bytes() == logo
    # Local Home Assistant use: the same images inside the integration,
    # both at its root and in the brand/ folder the HACS action checks.
    component = ROOT / "custom_components" / "ti_tariffs"
    assert (component / "icon.png").read_bytes() == icon
    assert (component / "logo.png").read_bytes() == logo
    assert (component / "brand" / "icon.png").read_bytes() == icon
    assert (component / "brand" / "logo.png").read_bytes() == logo


def test_licence_present() -> None:
    """An OSI licence file exists for the HACS/store checks."""
    text = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "MIT License" in text


def test_blueprint_structure() -> None:
    """The cheapest-window blueprint is a valid automation blueprint."""
    document: Any = yaml.load(
        (ROOT / BLUEPRINT_REL).read_text(encoding="utf-8"),
        Loader=yaml.BaseLoader,
    )
    blueprint = document["blueprint"]
    assert blueprint["domain"] == "automation"
    assert "BritWatt" in blueprint["name"]
    assert REPO_URL in blueprint["source_url"]
    inputs = blueprint["input"]
    assert set(inputs) >= {
        "cheapest_window_sensor",
        "current_window_price_sensor",
        "target_switch",
    }
    assert len(document["trigger"]) == 1
    assert document["action"][0]["service"] == "switch.turn_on"


def test_readme_installation_and_blueprint() -> None:
    """The README documents HACS custom-repository install and the blueprint."""
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert readme.startswith("<p align=")
    assert "# BritWatt" in readme
    assert "brand/logo.png" in readme
    assert "Custom repositories" in readme
    assert REPO_URL in readme
    assert IMPORT_URL in readme
    assert "A blueprint is not shipped yet" not in readme
    assert "HACS publishing is step 4" not in readme


def test_ci_workflow_covers_checks() -> None:
    """CI runs pytest, strict mypy, hassfest and the HACS action."""
    workflow = (ROOT / ".github" / "workflows" / "ci.yml").read_text(
        encoding="utf-8"
    )
    assert "pull_request" in workflow
    assert "pytest" in workflow
    assert "mypy" in workflow
    assert "hassfest" in workflow
    assert "hacs/action" in workflow


def test_hacs_default_submission_prepared() -> None:
    """The default-store submission is prepared on paper, not submitted."""
    note = (ROOT / "docs" / "hacs-default-pr.md").read_text(encoding="utf-8")
    assert '"jimdhope/britwatt"' in note
    assert "not submitted" in note
