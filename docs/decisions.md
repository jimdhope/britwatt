# Design decisions

Short records of decisions that are not obvious from the code, including the
reasoning that used to live in source comments. Dates are the decision dates,
not a changelog; user-visible changes are in `CHANGELOG.md`.

## Data source: production register, dummy data until February 2027

The integration reads the RECCo TI **production** register at
`https://api.retailenergycode.co.uk/supplier-register`. The production
register is live and currently returns the same dummy data as the test
register (7 suppliers, 2 active: BGAS, 0005); live supplier data is
expected 17-18 February 2027, and the integration will pick real suppliers
up with no further code change. The active suppliers' tariff endpoints
still point at the test host, so tariff data is unchanged; only the
register read moves to production. The register is read on demand during
setup/reconfigure; it is not polled.

## Polling intervals

An entry polls every supply it holds, together:

- Static tariffs rarely change: poll every 6 hours.
- Dynamic tariffs publish half-hour windows for the day: poll every hour and compute the current window locally, with a timer at each window boundary. This avoids polling every 30 minutes and keeps the price change exact.
- The entry interval is hourly when any held supply is dynamic and six-hourly otherwise, and it follows the supplies currently held (including after reconfigure).
- The register is not polled after setup. The platform's separate sync service does a daily register sync; this integration does not depend on it.

## VAT

The TI APIs publish prices **ex-VAT**. The Energy Dashboard price must include
VAT, so the integration applies a VAT multiplier (default 0.05) and exposes the
ex-VAT value in the `price_ex_vat` attribute. The rate is per entry in the
options flow, so a user with a different VAT treatment can change it without
re-adding the entry.

## Provisional postcode-to-supply-area mapping

The authoritative postcode-to-supply-area mapping is still an open decision:
either reuse the platform's 2,855-outcode DNO polygon data, or ship a smaller
lookup. The integration currently ships a deliberately small lookup keyed by
postcode area with a handful of outcode overrides, so the config flow is usable
while that decision is made.

It is **not** authoritative: boundary outcodes, and areas absent from the
table, may be wrong or rejected. The config flow therefore shows the detected
area and lets the user override it before choosing a supplier. Replacing
`region_map.py` with the authoritative mapping is a later change; the rest of
the flow does not need to change.

Northern Ireland is deliberately absent: it has no GSP group, so setup fails
with a clear unsupported-region error instead of choosing a tariff for the
wrong market.

## Gas uses the provisional GSP mapping (no LDZ yet)

Real gas prices vary by Local Distribution Zone (LDZ), not electricity GSP
group. The dummy TI gas data carries no LDZ field; it carries a `gsp_group_id`
(verified against the test API on 2026-12-09) and accepts the same
`gsp_group_id` filter as electricity. Until real supplier data exposes an LDZ
key, gas uses the same provisional mapping as electricity and the UI marks the
region step as provisional. This is not a confirmed LDZ mapping and must be
revisited when real gas data is available.

## Tariff identity

TI tariff names are not unique. Within a supply, the tariff identity is **(MPID, tariff_id)**, so the tariff picker is keyed by tariff ID, and duplicate summary rows are collapsed by tariff ID. Payment method and tariff type are shown in the picker label because names alone are not distinctive.

Within an entry, a supply is identified by its **(fuel, flow)** pair — for example (E, I) for electricity import — under the entry's `supplies` list. An entry holds at most one supply per pair, so gas and electricity imports from the same supplier, even on tariffs with the same name, stay distinct supplies with distinct entities.

## Export tariffs

Export tariffs are separate tariff data in the same API, held as the electricity export supply of a property entry (`electricity_export`). That supply exposes the **Electricity export unit rate** sensor (and its own **Electricity export standing charge**), which plugs into the Energy Dashboard's return-to-grid price. Gas export is not offered or stored, because it does not exist.

## Tariff metadata as attributes, not diagnostic entities

Supplier, tariff ID, payment method, green percentage and validity dates are exposed as attributes of each supply's rate sensors rather than as separate diagnostic entities. That keeps the device focused on prices, avoids rows of low-value entities per supply, and means there are no configuration/diagnostic entities to categorise. The metadata is still available to templates and the diagnostics download.

## Dynamic window end time offset

For static time-of-use segments, `time_to` is treated as inclusive (a window
ending at 04:59:59 covers that second), so the price actually changes one
second after `time_to`. Boundary scheduling keeps that one-second offset so a
sensor does not refresh early at the end of a window. Dynamic windows use their
real start/end datetimes directly.

## No discovery and no reauthentication

There is no local device or network address to discover, and the TI data is
public with no credentials. The config flow does the equivalent discovery by
reading the supplier register and the supplier's tariff list. These are
recorded as justified Quality Scale exemptions in
[`quality-scale.md`](quality-scale.md); the spec agreed the discovery
exemption in advance.

## Cheapest-window blueprint

The cheapest-window routine ships as a blueprint
(`blueprints/automation/ti_tariffs/cheapest_window_run.yaml`) with a
my.home-assistant.io import URL pointing at the raw file in the public
repository. It triggers on the fuel-labelled cheapest-window-today sensor's (the **Electricity cheapest window today** sensor, or the matching gas/export equivalent for that supply)
`window_start` attribute and confirms the current window really is the
cheapest, with a ten-minute guard so a restart mid-window does not rerun it.
Inputs are the two window sensors and the appliance switch; no template
licence or extra service is involved.

## Display name and brand assets

The display name is **BritWatt** (manifest `name`, `hacs.json`, README and
docs). The integration domain stays `ti_tariffs`: config entries, unique IDs
and entity IDs are keyed to it, so renaming it would invalidate existing
setups for no user benefit.

Brand artwork is Jim's chosen final artwork (gradient UK map with lightning
bolt), used unchanged. The HACS validation action checks brand assets at
`custom_components/ti_tariffs/brand/` (`icon.png`, `logo.png`); the same
files also sit in the repository-root `brand/` directory and as
`icon.png`/`logo.png` in the integration folder, so a manually installed
copy shows the same branding in Home Assistant without the HACS store.

## Quality scale stays `custom`

Formal tier grading is a core-repository/hassfest process. This remains a HACS
custom integration, so `manifest.json` keeps `"quality_scale": "custom"` even
though the Gold rules are worked through here.

## One entry per property (decided 9 Dec 2026)

One config entry covers one property (postcode), not one fuel. Postcode and supply area are held at entry level; each supply — fuel, flow, supplier (MPID, name, URL), tariff ID and name, payment method and tariff type — is a dict in the entry's `supplies` list. The entry unique ID is the postcode without spaces, so a second entry for a postcode that already has one is blocked in favour of reconfiguring the existing entry. Multiple entries remain allowed for different properties.

## Entry title and device identity (decided where the spec was silent)

The entry title is the postcode followed by the deduplicated supplier names across the entry's supplies, joined with `, `: `{postcode} — {supplier names}`, for example `YO16 4RS — Sample Supplier - BGAS`, or `YO16 4RS — Sample Supplier - BGAS, Sample Supplier` when supplies come from different suppliers. There is one device per property entry, named with that title and with no fuel suffix. The device manufacturer is the deduplicated supplier names, the model is the deduplicated tariff names, and the serial number is the deduplicated tariff IDs.

## Multi-fuel setup flow (decided 9 Dec 2026)

One setup workflow per property: postcode, then a chance to correct the detected supply area, then tick the supplies wanted — gas, electricity import, electricity export, at least one — then pick the supplier and tariff for each ticked supply in turn. Suppliers and tariffs are chosen independently per supply, so gas and electricity may come from different suppliers.

## Coordinator keyed by (fuel, flow) (decided where the spec was silent)

Each entry has one coordinator whose data is keyed by supply key `(fuel_type, energy_flow)`. It polls every held supply, marks availability per supply (a failed supply's entities go unavailable while the others stay live), and raises at most one open repair issue per supply, with the supply slug in the issue ID. Repair-issue text names the affected supply, for example `Electricity import` or `Gas import`.

## Fuel-labelled entities

Entities are created per supply and named in the context of the property device (`has_entity_name`), with the fuel in every name — **Electricity unit rate** / **Gas unit rate**, **Electricity standing charge** / **Gas standing charge**, the dynamic-window entities likewise, and **Electricity export unit rate** / **Electricity export standing charge** for the export supply. Unique IDs include the supply slug (for example `electricity_import` or `gas_import`) and the entity role, so two supplies sharing a tariff name still get distinct entities.

## Per-supply reconfigure and repairs

Changing supplier or tariff, and adding or removing a supply, happens through reconfigure rather than removing and re-adding the entry. In reconfigure the user ticks the supplies the entry should hold (unticking every supply is rejected); a **Change supplies** step then lets the user tick kept supplies to re-pick their supplier and tariff, while kept supplies not ticked there retain their stored supplier and tariff. Newly ticked supplies are picked next. The entry title is rebuilt from the new supply set, polling follows the remaining mix, entities the reloaded entry no longer creates are removed, and kept or changed supplies keep their entity IDs. Removing or changing a supply deletes its stale repair issues; a changed supply raises a fresh issue only if the new tariff still has a problem.

## Backwards compatibility for 0.1.x entries

Version 0.1.x entries stored one supply as flat keys at entry level (config-entry version 1). `async_migrate_entry` converts them to version 2, moving the per-supply keys into a one-item `supplies` list while postcode and supply area stay at entry level. Loading is also normalised by `entry_supplies()` in `const.py`, which reads the flat shape as a one-item supplies list, so an entry that has not been migrated still sets up (the coordinator and reconfigure both load supplies through it). A migrated entry keeps working as a single-supply entry and can gain further supplies through reconfigure. Entity names pick up their fuel labels from the translations on upgrade; unique IDs changed to include fuel and flow, so entities are recreated and the Energy Dashboard price entity may need re-selecting.

## Price-change events for static tariffs (12 Dec 2026)

Each supply on a static tariff gets an event entity that fires `prices_changed` when the tariff's prices differ from the previous successful fetch. "Prices" means the standing charge and, for every rate, its price and conditions (type of use, days, times, kWh bands); window start and end times are left out, so rates that only move forward in time do not count. A change in `last_modified` alone is not a price change.

- **Static only.** Dynamic tariffs publish new window prices every day by design, so an event there would fire on every publication and tell the user nothing.
- **Compared in memory.** The coordinator keeps the last good tariff per static supply, across failed fetches, and the first fetch after setup has nothing to compare with. A change published while Home Assistant is stopped is therefore not reported. Persisting the previous prices would close that gap but adds storage for a rare case; it is listed under *Known limitations* instead.
- **No replay on reload.** Each detected change has a serial number, and an event entity only fires for changes newer than the one it saw when it was created.
- **An event entity, not a bus event.** It shows in the UI and history, works with the ordinary state trigger, and carries the old and new prices (including VAT) as event attributes.
- **Each platform cleans up its own orphans.** The sensor platform's orphan clean-up is limited to sensors, and the event platform removes its own entities for supplies that were removed or changed to a dynamic tariff.
