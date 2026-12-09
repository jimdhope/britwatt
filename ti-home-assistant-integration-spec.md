# TI Home Assistant Integration — Spec (draft for approval)

**Goal:** `goal_078f594dd7f3` — TI Home Assistant plugin for Energy Dashboard
**Status:** Revised 9 Dec 2026 — v0.2 redesign (one entry per property, multi-fuel
setup). v0.1.1 was built to the original spec; the redesign below is not yet built.
**Source of the idea:** the smart-appliance section of the TI blog post — appliances don't know the price; TI fixes that.

## 1. Purpose

A Home Assistant custom integration that reads standardised tariff data from the
SSES Tariff Interoperability (TI) Phase 1a APIs and exposes it as entities,
so the Energy Dashboard (and automations) can use real tariff prices instead
of a price typed in by hand or a supplier-specific integration.

One integration, any supplier. No per-supplier connection.

## 2. Background — TI Phase 1a in brief

- Standardised public REST/JSON API (OpenAPI 3.0, TI API Spec v1.0).
- Each supplier hosts its own tariff API. RECCo's central TI Supplier Register
  (`GET /suppliers`) lists suppliers, their MPIDs and endpoints.
- No auth, registration, licence or fee to read the public data.
- In the Retail Energy Code since 6 Nov 2026.
- Supplier endpoints due 31 Dec 2026. Live production data 17 Feb 2027.
  Go-live 18 Feb 2027.
- Live today: dummy/test APIs only. Test register at
  `https://d4c64908e821.eu.kongportals.com/` with 7 dummy entries (checked
  9 Dec 2026). RECCo contact: TariffInteroperability@retailenergycode.co.uk.

### Data quirks (verified against the dummy API, 9 Dec 2026)

From the Jabi Platform TI sync live test (53 tariffs imported, zero failures):

- Field names are snake_case.
- `percentage_green` can arrive as the text `"N/A"` where a number is expected.
- Fuel codes can be single letters (`E` / `G`).
- Export tariffs exist in the data and must not be misread as import.
- Prices are ex-VAT strings.
- No exit-fee field, no fixed-vs-variable flag, no VAT field.
- Tariff names are not unique — the key is (MPID, tariff_id).
- Dynamic tariffs come as time windows, not a single price.
- Dummy gas data carries no LDZ region — open question for real supplier data.

The platform's TI sync service (register daily, suppliers six-hourly,
auto-publish) is the reference implementation for parsing. The integration
itself polls the register and supplier endpoints directly and does not
depend on the platform being up.

## 3. Decisions (agreed 9 Dec 2026)

- **Shape:** full custom integration, HACS-style (option 1). Not a bridge to
  the platform, not a minimal slice, not waiting for go-live.
- **Setup:** postcode in the config flow. One config entry per property
  (address), not per fuel. A single entry can hold gas, electricity import
  and electricity export — gas export does not exist. Multiple entries
  allowed — e.g. a second property. Exact duplicates blocked.
- **Multi-fuel setup (decided 9 Dec 2026):** one setup workflow per property.
  The user ticks which supplies they want — gas, electricity import,
  electricity export (checkboxes, at least one) — then picks the supplier
  and tariff for each ticked supply. Suppliers may differ per fuel. This
  replaces going through setup three times for the same property.
- **Fuels:** both gas and electricity, from v1.
- **Dynamic pricing:** in v1, not deferred.
- **Quality target:** meet Home Assistant Gold, stretch to Platinum (see §11).
- **Prepayment:** included. Prepayment tariffs appear in the tariff picker,
  with the payment method shown alongside each tariff so users can tell
  them apart. (TI treats prepayment as a payment method, not a price shape.)
- **VAT:** user-settable, default 5%. Domestic rate is 5%, but a user on a
  different rate can change it; it lives in the options flow so it can be
  changed without re-adding the entry.
- **Export tariffs:** included in v1 if at all possible. Export tariffs exist
  in the TI data and the platform's sync already handles them, so the
  feasibility question is about the entities and dashboard wiring, not the data.

## 4. Assumptions to confirm (not yet decided)

None outstanding — the three open items from the first draft (prepayment,
VAT, export) are now decided above, in §3.

## 5. Setup flow

1. User adds the integration and enters a postcode.
2. Postcode maps to a region (electricity supply area / gas LDZ).
3. Integration fetches the supplier list from the RECCo register.
4. User ticks which supplies they want: gas, electricity import,
   electricity export. At least one must be ticked.
5. For each ticked supply, in turn: user picks a supplier, then a tariff
   for that supply. Suppliers and tariffs are chosen independently per
   supply, so gas and electricity may come from different suppliers.
6. Integration creates the entities (§6) and the entry is saved — one
   entry, one device, per property.

Changing supplier or tariff later, or adding/removing a supply, happens
through a reconfiguration flow — no removing and re-adding the entry.

## 6. Entities

One device per property entry, with complete device info. Entities are
created per supply held by the entry, and every entity name carries its
fuel so gas and electricity are distinguishable at a glance — e.g.
"Electricity unit rate" / "Gas unit rate", "Electricity standing charge" /
"Gas standing charge". Unique IDs include the fuel, so two supplies sharing
a tariff name still get distinct entities.

- **Unit rate sensor** — the key entity. State is the current price per kWh
  (inc. VAT), unit `GBP/kWh`, device class monetary. This is what the Energy
  Dashboard plugs in as the price entity.
- **Standing charge sensor** — £/day. Not usable as a dashboard price
  (the dashboard prices consumption only), but available as its own entity
  and for templates/automations.
- **Export unit rate sensor** (export tariffs only) — price per kWh paid
  for exported electricity, unit `GBP/kWh`. Plugs into the dashboard's
  return-to-grid price.
- **Dynamic extras** (dynamic tariffs only):
  - current window price, next window price, cheapest window today,
    current window end time.
- **Tariff info** — supplier, tariff name, fuel, payment method, as
  attributes or diagnostic sensors.
- Configuration and diagnostic entities get an entity category. Noisy or
  rarely-needed entities are disabled by default.

Every entity has a unique ID and `has_entity_name` set, named in the context
of its device.

## 7. Energy Dashboard wiring

- The dashboard tracks grid consumption from an energy sensor; cost comes
  from either a fixed price or "an entity with the current price" — the unit
  rate sensor (§6).
- Static tariff: one sensor, one price, rarely changes.
- Dynamic tariff: the sensor's value follows the current half-hour window;
  the dashboard handles changing prices natively.
- Gas works the same way for gas consumption.
- Export tariffs: the export price sensor plugs into the dashboard's
  return-to-grid price, same pattern as import.
- Known limitation: the dashboard does not do standing charges, so the
  daily standing charge is shown via its own sensor, not in the dashboard's
  cost figures.

## 8. Dynamic tariffs

- The integration fetches the day's price windows and works out the current
  price locally, rather than polling every half hour.
- Polling: supplier data is re-fetched on a schedule that fits the data —
  static tariffs rarely, dynamic windows when they change, register daily.
- The dynamic entities (§6) double as automation triggers: price below a
  threshold, cheapest window starting, and similar.

## 9. Automations / routines

Dynamic prices are useful beyond the dashboard — people already build
routines on them (run the dishwasher, charge the car, run the heat pump
when it's cheap). Entities must be designed with that in mind: stable
unique IDs, sensible device classes, and the window entities in §6 so a
routine can ask "what's the cheapest window today" without extra templates.

## 10. Data & polling

- Sources: RECCo register, then the chosen supplier's endpoint directly.
- Client library: async, built on aiohttp, accepting Home Assistant's web
  session (required for Platinum, §11).
- Polling through a DataUpdateCoordinator at an interval that fits the data.
- Entities become unavailable when the service can't be reached, with a
  single log line on loss and one on recovery.
- Repair issues raised for problems the user can fix: supplier endpoint
  down, tariff withdrawn, region mismatch.

## 11. Quality target — Gold, stretch Platinum

Checked live against the Home Assistant contributor docs, 9 Dec 2026.
The scale has 54 rules: 20 Bronze, 10 Silver, 21 Gold, 3 Platinum. A tier
needs every rule of that tier and the tiers below it.

- **Gold (21 rules):** devices; diagnostics (downloadable, sensitive data
  redacted — the postcode must be stripped); discovery; reconfiguration
  flow; repair issues; entity/device-class/category/translations
  (names, icons, errors in strings files); extensive user documentation
  (supported functions, examples/blueprints, use cases, known limitations,
  troubleshooting, how data updates); dynamic and stale device handling.
- **Silver (10 rules) underneath:** >95% test coverage of every module,
  config entry unloading, entity unavailable handling, integration owner,
  parallel updates, re-authentication flow, documented options.
- **Bronze (20 rules) underneath:** UI config flow with full test coverage
  including error recovery, unique config entries, unique entity IDs,
  connection tested before the entry is created, documented setup/removal,
  brand assets, dependencies open source on PyPI.
- **Platinum stretch (3 rules):** async dependency, inject the web session,
  strict mypy typing. Cheap if the client is written async and typed from
  day one; painful to retrofit.

Honest notes:

- Formal grading is a core-repo thing (tier in `manifest.json`,
  checked by hassfest). A HACS custom integration builds to the same rules;
  if it ever goes to core, the work transfers directly.
- Two rules will likely need justified exemptions, which the checklist
  allows: **discovery** (there is no local device to discover — the
  equivalent is the config flow discovering suppliers/tariffs from the
  register) and **reauthentication** (public TI data has no credentials).
- Gold roughly doubles the work versus a quick integration. Most of the
  extra is tests, translations and docs.

## 12. Distribution

- HACS custom integration, in its own public repo.
- Brand assets (logo/icon) in the repo.
- Documentation aimed at non-technical users, with setup steps, examples,
  blueprints and troubleshooting.

## 13. Open questions

- Migration of v0.1.x single-fuel entries: proposed — no forced migration.
  An entry holds a list of fuel configs, so an old entry is simply a
  property entry with one fuel. It keeps working as-is and can gain fuels
  via the reconfigure flow. (Jim to confirm.)
- Gas LDZ region: dummy gas data carries none. Confirm what real supplier
  data carries before finalising gas region mapping.
- Export feasibility: dummy data includes export tariffs and the platform
  sync already handles them, but confirm the export entities work
  end-to-end against the dummy API in the thin slice.
- Discovery exemption wording for the Gold checklist.
- Whether the postcode-to-region mapping reuses the platform's DNO polygon
  data (2,855 outcodes, 14 polygons, proven 36/36 on outcode centroids) or
  a smaller lookup shipped with the integration.

## 14. Build sequence (proposal, not yet agreed)

1. **Thin slice:** config flow (postcode → supplier → tariff) + static
   electricity + unit rate sensor + Energy Dashboard wiring, with tests.
2. **Full scope:** gas, dynamic windows and entities, export tariffs,
   standing charge, reconfiguration flow, repair issues, diagnostics.
3. **Quality pass:** translations, docs, >95% test coverage, strict typing.
4. **HACS:** repo, brand assets, submission.
5. **Redesign (v0.2, not yet built):** one entry per property, multi-fuel
   setup with checkboxes, fuel-labelled entities, per-supply reconfigure,
   backwards-compatible single-fuel entries. Build route as before:
   OpenCode builds, Monty supervises and verifies.

Build route when agreed: spec → OpenCode thin slice (Monty plans, OpenCode
builds, per the token slowdown) → review against this spec.
