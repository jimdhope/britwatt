# Contributing to BritWatt

BritWatt is a Home Assistant custom integration (domain `ti_tariffs`) that
reads RECCo Tariff Interoperability (TI) Phase 1a tariff data. User-facing
documentation — installation, set-up, Energy Dashboard wiring, entities,
automations and troubleshooting — lives in [README.md](README.md). This file
is for working on the code.

## Development setup

```sh
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest --cov=custom_components.ti_tariffs --cov-report=term-missing
.venv/bin/python -m mypy custom_components/ti_tariffs tests
```

The integration has no third-party runtime dependencies beyond what Home
Assistant ships (standard library plus aiohttp, using Home Assistant's web
session). `requirements_test.txt` contains only the development and test
dependencies (pytest-homeassistant-custom-component, strict mypy and its
types). Strict mypy is configured in `pyproject.toml`.

## Checks

Run the same checks CI runs before pushing:

```sh
.venv/bin/python -m pytest --cov=custom_components.ti_tariffs --cov-report=term-missing
.venv/bin/python -m mypy custom_components/ti_tariffs tests
```

CI (`.github/workflows/ci.yml`) runs the test suite with coverage and strict
mypy on every push and pull request, plus hassfest validation and the HACS
validation action (category: integration).

## Repository layout

- `custom_components/ti_tariffs/` — the integration code (domain
  `ti_tariffs`): API client, coordinator, config flow, sensors, diagnostics,
  region mapping, strings/translations and icons.
- `tests/` — the test suite. `tests/fixtures/` contains real captured
  payloads from the dummy TI API.
- `blueprints/automation/ti_tariffs/cheapest_window_run.yaml` — the
  cheapest-window automation blueprint linked from the README.
- `brand/` — brand artwork (`brand/icon.png`, `brand/logo.png`), also
  mirrored inside the integration for Home Assistant/HACS use.
- `docs/decisions.md` — records the provisional mapping, gas LDZ and other
  design decisions.
- `docs/quality-scale.md` — the full Home Assistant quality scale checklist
  (Bronze/Silver/Gold/Platinum). The manifest stays `"quality_scale":
  "custom"` while this is a HACS integration.
- `CHANGELOG.md` — records user-visible changes.

## Documentation and changelog conventions

- Keep user-facing material (install, set-up, Energy Dashboard wiring,
  entities/automations, troubleshooting) in `README.md`; keep
  contributor-only material (development setup, tests, repo layout) here.
- Add user-visible changes to `CHANGELOG.md` under **Unreleased**.
- Record non-obvious design decisions in `docs/decisions.md`. Do not add
  change-history notes as comments in code — history belongs in the git
  commit message and in `CHANGELOG.md`.
