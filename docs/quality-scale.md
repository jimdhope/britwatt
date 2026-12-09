# Quality scale checklist

This file records the integration's status against the Home Assistant
Integration Quality Scale, with the code or documentation that satisfies each
rule. It is the working checklist for the Gold target, not a claim that the
integration has been formally graded: `manifest.json` stays
`"quality_scale": "custom"` while this is a HACS integration. Formal grading
is a core-repository/hassfest step.

Status values:

- **Closed** — implemented and tested or documented.
- **Exempt** — the rule cannot apply to this integration; the reason is given.
- **Open** — deliberately deferred, with the step that will close it.

Everything below Gold also matters, because Gold requires the tiers beneath it.
Bronze and Silver are included for completeness.

## Bronze (20 rules)

| Rule | Status | Where / why |
| --- | --- | --- |
| `action-setup` | Exempt | The integration provides no actions (services), so there is nothing to register. |
| `appropriate-polling` | Closed | Static tariffs poll every 6 hours, dynamic tariffs every hour; dynamic window selection is local (`const.py`, `coordinator.py`). |
| `brands` | Closed | `brand/icon.png` (256x256) and `brand/logo.png` (1024x1024) at `custom_components/ti_tariffs/brand/` (the path the HACS action checks), mirrored in the repository-root `brand/` directory and as `icon.png`/`logo.png` inside the integration for local Home Assistant use. |
| `common-modules` | Closed | Coordinator in `coordinator.py`, shared entity base in `entity.py`, API client in `api.py`, constants in `const.py`. |
| `config-flow` | Closed | UI config flow: postcode → fuel/direction → supply area → supplier → tariff (`config_flow.py`). Descriptions explain each field. |
| `config-flow-test-coverage` | Closed | 100% statement coverage of `config_flow.py`, including every error and abort path (`tests/test_config_flow.py`, `tests/test_config_flow_edges.py`). |
| `dependency-transparency` | Closed | No third-party runtime requirement (`"requirements": []`); the HTTP client uses Home Assistant's aiohttp session. Test dependencies are on PyPI. |
| `docs-actions` | Closed | README, *Actions, conditions and triggers*: states there are none and points to standard triggers. |
| `docs-conditions` | Closed | Same section. |
| `docs-high-level-description` | Closed | README, *What it connects to*. |
| `docs-installation-instructions` | Closed | README, *Installation*, with prerequisites and step-by-step setup. |
| `docs-removal-instructions` | Closed | README, *Reconfigure and removal*. |
| `docs-triggers` | Closed | README, *Actions, conditions and triggers*. |
| `entity-event-setup` | Closed | Sensors subscribe to the coordinator timer in `async_added_to_hass` and unsubscribe in `async_will_remove_from_hass` (`sensor.py`); the coordinator entity handles coordinator subscriptions. |
| `entity-unique-id` | Closed | Every entity sets `_attr_unique_id` from the entry ID and entity role (`sensor.py`). |
| `has-entity-name` | Closed | `TiTariffEntity` sets `_attr_has_entity_name = True` and creates device info (`entity.py`). |
| `runtime-data` | Closed | The coordinator is stored in `ConfigEntry.runtime_data` (`__init__.py`, typed as `TiTariffsConfigEntry`). |
| `test-before-configure` | Closed | The flow reads the register, the supplier tariff list and the full tariff detail before creating the entry. Failures surface as translated form errors. |
| `test-before-setup` | Closed | `async_setup_entry` performs `async_config_entry_first_refresh()`; unusable data raises `UpdateFailed`/`ConfigEntryNotReady` (`__init__.py`, `coordinator.py`). |
| `unique-config-entry` | Closed | Unique ID is postcode + MPID + tariff ID; exact duplicates abort (`config_flow.py`). |

## Silver (10 rules)

| Rule | Status | Where / why |
| --- | --- | --- |
| `action-exceptions` | Exempt | No actions exist, so there are no service exceptions to raise. |
| `config-entry-unloading` | Closed | `async_unload_entry` unloads the sensor platform; reload is used after options changes (`__init__.py`). |
| `docs-configuration-parameters` | Closed | README, *Options*: the VAT rate, its range, default and effect. |
| `docs-installation-parameters` | Closed | README, *Setup fields (installation parameters)*: every field asked during setup. |
| `entity-unavailable` | Closed | All entities derive from `CoordinatorEntity`, so they become unavailable when the coordinator's update fails (`entity.py`). |
| `integration-owner` | Closed | `codeowners` contains `@jim` (`manifest.json`). |
| `log-when-unavailable` | Closed | Home Assistant's `DataUpdateCoordinator` logs the first failure and logs recovery once; the integration raises `UpdateFailed` instead of logging per poll (`coordinator.py`). |
| `parallel-updates` | Closed | `PARALLEL_UPDATES = 0` in `sensor.py`: all entities share one coordinator poll. |
| `reauthentication-flow` | Exempt | The TI APIs are public tariff data with no credentials, so there is no authentication and nothing to reauthenticate. This exemption was agreed in the spec. |
| `test-coverage` | Closed | 100% statement coverage of every module (see the test run in the step-3 report). |

## Gold (21 rules)

| Rule | Status | Where / why |
| --- | --- | --- |
| `devices` | Closed | One service device per entry with identifiers, manufacturer, model, serial number and configuration URL (`entity.py`). |
| `diagnostics` | Closed | Config-entry diagnostics download redacts the postcode and unique ID (`diagnostics.py`). |
| `discovery` | Exempt | There is no local device or network address to discover. The equivalent discovery happens in the config flow, which reads suppliers and tariffs from the register; the spec agreed this exemption in advance. |
| `discovery-update-info` | Exempt | Follows from `discovery`: no discovered device, so no address to refresh. The supplier endpoint URL is stored from the register at setup and can be changed with Reconfigure. |
| `docs-data-update` | Closed | README, *How data updates*: what is polled, the intervals, local dynamic windows, and failure/recovery behaviour. |
| `docs-examples` | Closed | README, *Examples*: cheapest-window routine and price-below-threshold routine, with full YAML. The cheapest-window routine also ships as an importable blueprint (`blueprints/automation/ti_tariffs/cheapest_window_run.yaml`). |
| `docs-known-limitations` | Closed | README, *Known limitations*. |
| `docs-supported-devices` | Closed | README, *Supported devices*: no hardware; any TI supplier; dummy supplier list. |
| `docs-supported-functions` | Closed | README, *Supported functions*: every entity, units, availability, attributes and unsupported cases. |
| `docs-troubleshooting` | Closed | README, *Troubleshooting*: endpoint down, withdrawn tariff, region mismatch, postcode not recognised, no tariffs, rate limiting and price mismatches. |
| `docs-use-cases` | Closed | README, *Use cases*. |
| `dynamic-devices` | Exempt | Devices are created only with their user-created config entry. Nothing can appear later without a reload; another property or tariff is a new entry and a new device. |
| `entity-category` | Exempt | There are no configuration or diagnostic entities. Every entity is primary price/window data required by the dashboard or automations; tariff metadata is attributes rather than diagnostic entities. |
| `entity-device-class` | Closed | Price sensors use `SensorDeviceClass.MONETARY`; window end uses `SensorDeviceClass.TIMESTAMP` (`sensor.py`). |
| `entity-disabled-by-default` | Exempt | All entities are core, frequently used price and window data; there is no noisy or rarely needed entity to disable. |
| `entity-translations` | Closed | Entity names live in `strings.json`/`translations/en.json` and are referenced by translation key (`sensor.py`). |
| `exception-translations` | Closed | Config-flow errors, abort reasons and repair issues come from `strings.json`. Coordinator update failures are developer/log text and no action or entity raises a user-facing exception. |
| `icon-translations` | Closed | `icons.json` defines an icon for every entity translation key. |
| `reconfiguration-flow` | Closed | Reconfigure walks the same steps with current values and updates the entry in place (`config_flow.py`). |
| `repair-issues` | Closed | Withdrawn tariff, unreachable supplier and region mismatch raise translated repair issues (`coordinator.py`, `strings.json`). |
| `stale-devices` | Closed | Each device belongs to exactly one config entry and is removed with it. There are no discovered devices that can outlive their source. |

No Gold rule is open. Five rules are exempt with the reasons above:
`discovery`, `discovery-update-info`, `dynamic-devices`, `entity-category`
and `entity-disabled-by-default`.

## Platinum (3 rules, stretch)

| Rule | Status | Where / why |
| --- | --- | --- |
| `async-dependency` | Closed | The API client is fully async and uses aiohttp (`api.py`); there is no external synchronous library. |
| `inject-websession` | Closed | `TiTariffClient` accepts an `aiohttp.ClientSession`; the integration injects Home Assistant's session (`__init__.py`). |
| `strict-typing` | Closed | `mypy --strict` (configured in `pyproject.toml`) passes for `custom_components/ti_tariffs` and `tests`. |