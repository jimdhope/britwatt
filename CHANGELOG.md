# Changelog

All notable user-visible changes to BritWatt, the Tariff Interoperability
(TI) integration.

## 0.3.0 — 13 Dec 2026

### Added

- A price-change event entity for each supply on a static tariff: **Electricity price change**, **Gas price change** and **Electricity export price change**. It fires a `prices_changed` event when the supplier publishes new prices for the tariff (a new unit price, standing charge or rate condition), carrying the old and new unit rate and standing charge including VAT. Use it to get told when your supplier changes its prices; see example 3 in the README. Dynamic tariffs get no price-change entity, because their window prices change every day by design.

## 0.2.0 — 9 Dec 2026

### Changed

- The README now opens with a plain-English introduction to what BritWatt does and how Tariff Interoperability works, plus a work-in-progress line noting that, until suppliers go live, BritWatt is still classed as work in progress but should work based on the test API. The README and docs were rewritten for the one-entry-per-property design below.
- One BritWatt entry now covers a whole property instead of one fuel. Setup
  asks for the postcode, lets you correct the supply area, then asks you to
  tick the supplies the property has — gas, electricity import and/or
  electricity export (at least one). You then pick the supplier and tariff
  for each ticked supply in turn, and gas and electricity may come from
  different suppliers. The entry title is the postcode followed by the
  supplier names, for example `YO16 4RS — Sample Supplier`, or
  `YO16 4RS — Sample Supplier, Other Supplier` when the supplies come from
  different suppliers. Because an entry now covers a whole property, a
  second entry for a postcode that already has one is blocked; reconfigure
  the existing entry to add or remove supplies.
- Every entity name carries its fuel: **Electricity unit rate** /
  **Gas unit rate**, **Electricity standing charge** /
  **Gas standing charge**, the dynamic-window entities likewise
  (**Electricity current window price**, **Gas next window price**,
  **Electricity cheapest window today**, **Gas current window end**, and
  so on), and **Electricity export unit rate** and
  **Electricity export standing charge** for the electricity export supply. The
  suggested entity ids for new entries include the fuel too. Device names
  no longer carry a fuel suffix: there is one device per property entry. The
  device's manufacturer is the deduplicated supplier name(s), its model is the
  deduplicated tariff name(s), and its serial number is the deduplicated
  tariff ID(s).
- Existing entries pick up the new entity names automatically on upgrade
  (entity names come from translations). Unique ids now include the fuel
  and flow (for example `electricity_import` or `gas_import`), so entities
  are recreated on upgrade from 0.1.x and you may need to re-select the
  price entity in the Energy Dashboard. Entries from 0.1.x are migrated to
  the new data shape automatically and keep working as single-supply
  entries.
- An entry polls every supply it holds: hourly when any supply is dynamic,
  otherwise every six hours. If one supply's endpoint fails or its tariff
  is withdrawn, only that supply's entities become unavailable and a repair
  issue names the affected supply; the other supplies in the entry stay
  live, and the issue is cleared when the supply recovers.
- Reconfiguring an entry now works supply by supply, without removing and
  re-adding it: tick a supply the entry does not have to add it, untick a
  supply to remove it (unticking every supply is rejected), and tick a kept
  supply on the new **Change supplies** step to re-pick its supplier and
  tariff — kept supplies you do not tick there keep their stored supplier
  and tariff. This works for entries created by 0.1.x as well: a migrated
  single-supply entry can gain further supplies the same way. The entry
  title is rebuilt from the new supply set, polling follows the remaining
  mix (hourly when any remaining supply is dynamic, otherwise six-hourly),
  entities for removed supplies are removed (including a changed supply's
  dynamic-window entities if it is no longer dynamic), and entities for kept
  or changed supplies keep their entity ids.

### Fixed

- Reconfiguring a current (v2) entry no longer aborts with "already
  configured" when the postcode is unchanged.
- Removing or changing a supply in reconfigure deletes its stale repair
  issues; a changed supply gets a fresh issue only if the new tariff still
  has a problem, and a supply keeps at most one open issue at a time.
- The diagnostics download no longer leaks the postcode through the entry
  title, and supplier URLs stored on each supply are redacted alongside
  the postcode.

## 0.1.1 — 9 Dec 2026

### Changed

- The integration now reads suppliers from the production RECCo TI Supplier
  Register (https://api.retailenergycode.co.uk/supplier-register) instead of
  the test register. The production register currently returns the same dummy
  data as the test register (7 suppliers, 2 active: BGAS, 0005); live
  supplier data is expected 17-18 February 2027 and will be picked up with no
  further code change. Supplier tariff endpoints are unchanged.
- Added a prominent banner at the top of the README explaining that the
  integration currently shows dummy/test tariff data and will automatically
  show real supplier tariffs when the TI endpoint goes live on
  18 February 2027, with no update needed.
- Cleaned up the README: added My Home Assistant install and set-up buttons
  (HACS for Home Assistant 2026.10, Marketplace for 2026.11 and newer, and a
  config-flow start button) with the manual install steps kept underneath,
  trimmed the Quality scale status section to a link to
  `docs/quality-scale.md`, condensed sections that duplicated other sections,
  and moved contributor development instructions to a new `CONTRIBUTING.md`.

### Fixed

- Resized the logo.png brand artwork from 1024x1024 to 256x256 in every
  location, so hassfest's 128-256px shortest-side rule for brand logos is met.
  britwatt-icon.png (already 256x256) is unchanged.

## 0.1.0 — 9 Dec 2026

### Added

- Config flow: postcode → fuel/direction → supply area → supplier → tariff,
  with a supplier list from the RECCo TI Supplier Register and a tariff picker
  keyed by tariff ID (TI names are not unique).
- Import and export electricity tariffs, gas import tariffs, static and
  dynamic price shapes, and prepayment tariffs (labelled by payment method).
- Energy Dashboard price entities: **Unit rate**, **Export unit rate** and
  **Standing charge**, with VAT applied to the ex-VAT API prices.
- Dynamic-tariff entities: **Current window price**, **Next window price**,
  **Cheapest window today** and **Current window end**, updated locally at
  window boundaries between polls.
- Reconfigure flow for postcode, fuel, direction, supplier and tariff without
  removing the entry.
- Options flow for the per-entry VAT rate (default 5%).
- Repair issues for a withdrawn tariff, an unreachable supplier endpoint and a
  tariff/region mismatch.
- Diagnostics download with the postcode and unique ID redacted.
- Entity names, selector labels, config-flow errors/aborts and repair-issue
  text in `strings.json` and `translations/en.json`.
- `icons.json` with an icon for every entity.
- Full user documentation in `README.md` and `docs/`: installation, removal,
  setup and option parameters, supported functions and devices, data update
  cadence, automation examples, use cases, known limitations, troubleshooting,
  and the Quality Scale checklist.
- `docs/decisions.md` recording the provisional postcode mapping, gas LDZ
  limitation, VAT and polling decisions.
- BritWatt branding: display name in the manifest, `hacs.json` and docs,
  plus brand artwork in `brand/` (and inside the integration) for HACS and
  Home Assistant.
- Public GitHub repository with CI running the test suite (with coverage),
  strict mypy, hassfest validation and the HACS validation action on every
  push and pull request.
- Cheapest-window automation blueprint
  (`blueprints/automation/ti_tariffs/cheapest_window_run.yaml`) with a
  one-click import button in the README.
- HACS custom-repository installation instructions in the README.
- MIT licence (`LICENSE`).

### Changed

- Price sensor names are translated instead of hardcoded; the selector labels
  for fuel, direction, supply area, payment method and tariff type come from
  `strings.json`.
- The Energy Dashboard, polling, limitation and troubleshooting guidance was
  rewritten for non-technical users.

### Fixed

- Reconfiguring an entry whose stored data has no postcode no longer raises
  `KeyError`; the postcode form opens with an empty default.
- Removed unused hardcoded label tables from `const.py` that duplicated the
  translation files.

### Internal

- Test suite grew from 73 to 115 tests, with 100% statement coverage of every
  module; strict mypy remains clean.
- `tests/test_step2.py` renamed to `tests/test_integration.py` and its
  build-step docstring replaced with a description of what it tests.
- Change-history notes were moved out of source comments into this changelog
  and `docs/decisions.md`.