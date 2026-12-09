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
| `appropriate-polling` | Closed | An entry polls every supply it holds together: hourly when any supply is dynamic, otherwise every 6 hours; dynamic window selection is local (`const.py`, `coordinator.py`). |
| `brands` | Closed | `brand/icon.png` (256x256) and `brand/logo.png` (256x256) at `custom_components/ti_tariffs/brand/` (the path the HACS action checks), mirrored in the repository-root `brand/` directory and as `icon.png`/`logo.png` inside the integration for local Home Assistant use. |
| `common-modules` | Closed | Coordinator in `coordinator.py`, shared entity base in `entity.py`, API client in `api.py`, constants in `const.py`. |
| `config-flow` | Closed | UI config flow for one entry per property: postcode → supply area → tick supplies (gas, electricity import/export, at least one) → supplier → tariff per ticked supply (`config_flow.py`). Descriptions explain each field. |
| `config-flow-test-coverage` | Closed | 100% statement coverage of `config_flow.py`, including every error and abort path (`tests/test_config_flow.py`, `tests/test_config_flow_edges.py`). |
| `dependency-transparency` | Closed | No third-party runtime requirement (`"requirements": []`); the HTTP client uses Home Assistant's aiohttp session. Test dependencies are on PyPI. |
| `docs-actions` | Closed | README, *Actions, conditions and triggers*: states there are none and points to standard triggers. |
| `docs-conditions` | Closed | Same section. |
| `docs-high-level-description` | Closed | README, *What it connects to*. |
| `docs-installation-instructions` | Closed | README, *Installation*, with prerequisites and step-by-step setup. |
| `docs-removal-instructions` | Closed | README, *Reconfigure and removal*. |
| `docs-triggers` | Closed | README, *Actions, conditions and triggers*. |
| `entity-event-setup` | Closed | Sensors subscribe to the coordinator timer in `async_added_to_hass` and unsubscribe in `async_will_remove_from_hass` (`sensor.py`); the coordinator entity handles coordinator subscriptions. |
| `entity-unique-id` | Closed | Every entity sets `_attr_unique_id` from the entry ID, its supply key (fuel, flow) and its role, so supplies sharing a tariff name stay distinct (`sensor.py`, `const.py`). |
| `has-entity-name` | Closed | `TiTariffEntity` sets `_attr_has_entity_name = True` and creates device info (`entity.py`). |
| `runtime-data` | Closed | The multi-supply coordinator is stored in `ConfigEntry.runtime_data`, keyed by supply (fuel, flow) (`__init__.py`, `coordinator.py`, typed as `TiTariffsConfigEntry`). |
| `test-before-configure` | Closed | The flow reads the register, each picked supplier's tariff list and the full tariff detail for each ticked supply before creating the entry. Failures surface as translated form errors. |
| `test-before-setup` | Closed | `async_setup_entry` performs `async_config_entry_first_refresh()`; unusable data raises `UpdateFailed`/`ConfigEntryNotReady` (`__init__.py`, `coordinator.py`). |
| `unique-config-entry` | Closed | Unique ID is the postcode without spaces — one entry per property postcode, so a second entry for the same property aborts in favour of reconfiguring the existing one (`config_flow.py`). |

## Silver (10 rules)

| Rule | Status | Where / why |
| --- | --- | --- |
| `action-exceptions` | Exempt | No actions exist, so there are no service exceptions to raise. |
| `config-entry-unloading` | Closed | `async_unload_entry` unloads the sensor platform; reload is used after options changes (`__init__.py`). |
| `docs-configuration-parameters` | Closed | README, *Options*: the VAT rate, its range, default and effect. |
| `docs-installation-parameters` | Closed | README, *Setup fields (installation parameters)*: postcode, supply area, the ticked supplies, and the supplier and tariff picked per ticked supply. |
| `entity-unavailable` | Closed | All entities derive from `CoordinatorEntity`; availability is per supply, so a failed supply's entities become unavailable while the entry's other supplies stay live (`entity.py`, `coordinator.py`). |
| `integration-owner` | Closed | `codeowners` contains `@jim` (`manifest.json`). |
| `log-when-unavailable` | Closed | Home Assistant's `DataUpdateCoordinator` logs the first failure and logs recovery once; per supply, the integration logs only on the loss transition and raises `UpdateFailed`/`_SupplyFailure` instead of logging per poll (`coordinator.py`). |
| `parallel-updates` | Closed | `PARALLEL_UPDATES = 0` in `sensor.py`: all entities share one coordinator poll. |
| `reauthentication-flow` | Exempt | The TI APIs are public tariff data with no credentials, so there is no authentication and nothing to reauthenticate. This exemption was agreed in the spec. |
| `test-coverage` | Closed | 100% statement coverage of every module (full suite run with coverage; see `CONTRIBUTING.md` for the commands). |

## Gold (21 rules)

| Rule | Status | Where / why |
| --- | --- | --- |
| `devices` | Closed | One service device per property entry, with identifiers, deduplicated supplier names as manufacturer, deduplicated tariff names as model, tariff IDs as serial number, and configuration URL (`entity.py`, `const.py`). |
| `diagnostics` | Closed | Config-entry diagnostics download redacts the postcode, unique ID and per-supply supplier URLs, and scrubs the postcode from the title (`diagnostics.py`). |
| `discovery` | Exempt | There is no local device or network address to discover. The equivalent discovery happens in the config flow, which reads suppliers and tariffs from the register; the spec agreed this exemption in advance. |
| `discovery-update-info` | Exempt | Follows from `discovery`: no discovered device, so no address to refresh. Each supply's supplier endpoint URL is stored from the register at setup and can be changed with per-supply Reconfigure. |
| `docs-data-update` | Closed | README, *How data updates*: per-supply polling from the register and supplier endpoints, the hourly/six-hourly entry interval, local dynamic windows, and per-supply failure/recovery behaviour. |
| `docs-examples` | Closed | README, *Examples*: cheapest-window routine and price-below-threshold routine, with full YAML. The cheapest-window routine also ships as an importable blueprint (`blueprints/automation/ti_tariffs/cheapest_window_run.yaml`). |
| `docs-known-limitations` | Closed | README, *Known limitations*. |
| `docs-supported-devices` | Closed | README, *Supported devices*: no hardware; one device per property entry; any TI supplier per supply; dummy supplier list. |
| `docs-supported-functions` | Closed | README, *Supported functions*: every fuel-labelled entity per supply, units, per-supply availability, attributes and unsupported cases. |
| `docs-troubleshooting` | Closed | README, *Troubleshooting*: per-supply endpoint down, withdrawn tariff, region mismatch, postcode not recognised, no tariffs, no supplies ticked, rate limiting and price mismatches. |
| `docs-use-cases` | Closed | README, *Use cases*. |
| `dynamic-devices` | Exempt | Devices are created only with their user-created config entry (one per property). Nothing can appear later without a reload; adding or changing a supply via Reconfigure reloads the same property entry and its existing device. |
| `entity-category` | Exempt | There are no configuration or diagnostic entities. Every entity is primary price/window data required by the dashboard or automations; tariff metadata is attributes rather than diagnostic entities. |
| `entity-device-class` | Closed | Price sensors use `SensorDeviceClass.MONETARY`; window end uses `SensorDeviceClass.TIMESTAMP` (`sensor.py`). |
| `entity-disabled-by-default` | Exempt | All entities are core, frequently used price and window data; there is no noisy or rarely needed entity to disable. |
| `entity-translations` | Closed | Fuel-labelled entity names (for example **Electricity unit rate** / **Gas unit rate**, **Electricity export unit rate**) live in `strings.json`/`translations/en.json` and are referenced by translation key (`sensor.py`). |
| `exception-translations` | Closed | Config-flow errors, abort reasons and repair issues come from `strings.json`. Coordinator update failures are developer/log text and no action or entity raises a user-facing exception. |
| `icon-translations` | Closed | `icons.json` defines an icon for every entity translation key. |
| `reconfiguration-flow` | Closed | Per-supply reconfigure: tick to add a supply, untick to remove one (unticking all is rejected), and tick a kept supply on the **Change supplies** step to re-pick its supplier and tariff; removed supplies' entities and stale issues are cleared (`config_flow.py`). |
| `repair-issues` | Closed | Per-supply withdrawn-tariff, unreachable-supplier and region-mismatch issues name the supply, carry the supply slug in their ID, allow at most one open issue per supply, and clear on recovery, removal or change (`coordinator.py`, `strings.json`). |
| `stale-devices` | Closed | Each device belongs to exactly one property config entry and is removed with it. Entities for supplies an entry no longer holds are removed on setup, so reconfigure cannot leave orphans (`sensor.py`). There are no discovered devices that can outlive their source. |

No Gold rule is open. Five rules are exempt with the reasons above:
`discovery`, `discovery-update-info`, `dynamic-devices`, `entity-category`
and `entity-disabled-by-default`.

## Platinum (3 rules, stretch)

| Rule | Status | Where / why |
| --- | --- | --- |
| `async-dependency` | Closed | The API client is fully async and uses aiohttp (`api.py`); there is no external synchronous library. |
| `inject-websession` | Closed | `TiTariffClient` accepts an `aiohttp.ClientSession`; the integration injects Home Assistant's session (`__init__.py`). |
| `strict-typing` | Closed | `mypy --strict` (configured in `pyproject.toml`) passes for `custom_components/ti_tariffs` and `tests`. |