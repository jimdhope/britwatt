<p align="center">
  <img src="brand/logo.png" alt="BritWatt logo" width="200">
</p>

# BritWatt

> **Currently showing dummy data:** BritWatt currently shows dummy/test tariff data. When the TI endpoint goes live on **18 February 2027**, it will automatically show real supplier tariffs — no update needed.

**Tariff Interoperability (TI) for Home Assistant.**

[![CI](https://github.com/jimdhope/britwatt/actions/workflows/ci.yml/badge.svg)](https://github.com/jimdhope/britwatt/actions/workflows/ci.yml)
[![HACS](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz)

A Home Assistant custom integration that reads standardised tariff data from
the RECCo **Tariff Interoperability (TI) Phase 1a** APIs and exposes the
current price to Home Assistant. It is aimed at the **Energy Dashboard**, so
the dashboard can cost your energy using the price from your supplier instead
of a price you typed in by hand.

One integration covers every TI supplier: the supplier list comes from the
RECCo TI Supplier Register, and each supplier publishes its tariffs through
the same standard API. There is no per-supplier integration, no account and no
API key.

> **Status.** Version 0.1.0, published as a public GitHub repository with
> CI (tests, strict mypy, hassfest and HACS validation). Add it in HACS as a
> custom repository (see *Installation*); it is not in the HACS default store
> yet.

---

## What it connects to

- **RECCo TI Supplier Register** at
  `https://api.retailenergycode.co.uk/supplier-register` — the list of
  suppliers and their tariff endpoint URLs. The production register
  currently returns the same dummy data as the test register (7 suppliers,
  2 active: BGAS, 0005); live supplier data is expected 17-18 February
  2027 and will be picked up with no further code change.
- **The chosen supplier's TI endpoint** — tariff summaries and full tariff
  pricing.
- **Your Home Assistant Energy Dashboard** — through the price sensors this
  integration creates.

The integration is a **cloud-polling service integration**. It does not talk
to a meter, a hub, a bridge or any hardware in your home.

---

## Supported functions

Each config entry creates **one device** (one tariff) and the entities below.
Prices come from the supplier in **ex-VAT** form and the integration applies
VAT (5% by default) before exposing them.

| Entity | Unit | Entries | What it is |
| --- | --- | --- | --- |
| **Unit rate** | `GBP/kWh` | import | Current import price including VAT. Use this as the Energy Dashboard grid price entity. |
| **Export unit rate** | `GBP/kWh` | export | Current export price including VAT. Use this as the Energy Dashboard return-to-grid price entity. |
| **Standing charge** | `GBP/day` | import and export | Daily standing charge including VAT. The Energy Dashboard does not use it; it is for templates, automations and your own dashboards. |
| **Current window price** | `GBP/kWh` | dynamic only | The price of the half-hour window that is active now. |
| **Next window price** | `GBP/kWh` | dynamic only | The price of the next published half-hour window. |
| **Cheapest window today** | `GBP/kWh` | dynamic only | The lowest priced window published for today (local date). |
| **Current window end** | timestamp | dynamic only | When the current window ends, so an automation can stop or start equipment precisely. |

An entry is either an **import** entry (entities: Unit rate, Standing charge,
plus the dynamic four) or an **export** entry (entities: Export unit rate,
Standing charge, plus the dynamic four). The unit-rate entity changes its name
and unique ID based on the direction.

Rate sensors update at static time-of-use boundaries and at dynamic window
boundaries even between polls, so a 30-minute window changes on time.

### Entity attributes

The rate sensors carry the tariff metadata as attributes, which makes it
available to templates and automations without extra entities:

`tariff_id`, `tariff_name`, `description`, `supplier`, `supplier_mpid`,
`postcode`, `gsp_group_id`, `region`, `fuel_type`, `energy_flow`,
`tariff_type`, `payment_method`, `vat_rate`, `valid_from`, `valid_to`,
`last_modified`, `percentage_green`, and, for the rate that the sensor is
showing: `price_ex_vat`, `rate_window`, `rate_days`, `rate_type_of_use`,
`window_start` and `window_end` where the supplier publishes them.

The **Cheapest window today** sensor also has a `day` attribute. Use
`window_start` on that sensor for "run at the cheapest time" automations.

### Actions, conditions and triggers

This integration provides **no actions (services), conditions or triggers of
its own**. Tariff data is exposed as ordinary entities, so you use the standard
Home Assistant state, numeric-state, time and template triggers and conditions
with them. The examples below show the pattern.

### Supported devices

There is no hardware to support. The integration works with any supplier that
publishes TI Phase 1a tariff endpoints in the RECCo register. In the dummy test
register the active suppliers are:

- **Sample Supplier - BGAS** (MPID `BGAS`)
- **Sample Supplier** (MPID `0005`)

The other dummy register rows (MPIDs `0000`–`0004`) are marked inactive and
are not offered in the config flow. When live supplier data arrives, the list
will be whatever the production register reports — no integration change is
needed. It works with any consumption sensor you already use in the Energy
Dashboard; it does not read your meter itself.

### Not supported

- Gas export tariffs (rejected during setup).
- Multi-band/block consumption accounting. For block tariffs the cheapest
  applicable band is used as the current price.
- Standing-charge cost in the Energy Dashboard (a Home Assistant limitation,
  not a data limitation).
- Any form of meter reading, device discovery or local hardware.

---

## Installation

### Prerequisites

- Home Assistant **2026.10.0 or newer**.
- Internet access to the RECCo supplier register and the supplier endpoints.
- No account, API key or credential of any kind.
- Optional: an Energy Dashboard with a grid consumption and/or return-to-grid
  energy sensor.

### Install with HACS (custom repository)

BritWatt is not in the HACS default store yet, so add it as a custom
repository:

1. Open **HACS → Integrations**.
2. Open the menu (⋮, top right) → **Custom repositories**.
3. Repository: `https://github.com/jimdhope/britwatt`
   Category: **Integration**. Choose **Add**.
4. Search for **BritWatt**, open it and choose **Download**.
5. Restart Home Assistant if HACS asks you to.
6. Go to **Settings → Devices & services → Add integration** and search for
   **BritWatt**.

### Install the files manually

Alternatively, copy the files yourself:

1. Copy the folder `custom_components/ti_tariffs` from this repository into
   your Home Assistant configuration folder, so you have
   `<config>/custom_components/ti_tariffs/`.
2. Restart Home Assistant.
3. Go to **Settings → Devices & services → Add integration**.
4. Search for **BritWatt** and select it.

### Setup steps

1. **Postcode** — enter the postcode of the property (for example
   `SW1A 1AA`). Spaces and letter case do not matter.
2. **Fuel and direction** — choose Electricity or Gas, and Import (buying) or
   Export (selling). Gas + Export is rejected.
3. **Supply area** — the postcode lookup proposes a supply area. Check it and
   correct it if needed (see *Known limitations* — the lookup is provisional).
4. **Supplier** — pick the supplier named on your bill from the active
   register list.
5. **Tariff** — pick the tariff named on your bill. Static and dynamic tariffs
   are both listed; payment method and tariff type are shown because TI tariff
   names are not unique.
6. The entry is created. One device with the entities above appears.

Repeat **Add integration** for another property, another fuel, or an export
tariff. Exact duplicates (same postcode + supplier + tariff) are blocked.

### Setup fields (installation parameters)

| Field | Required | Description |
| --- | --- | --- |
| **Postcode** | yes | UK postcode of the property. Used only to choose a supply area; it stays in Home Assistant and is not sent to the API. |
| **Fuel** | yes | Electricity (`E`) or Gas (`G`). |
| **Direction** | yes | Import (`I`) for energy you buy, Export (`E`) for energy you sell. Gas export is not supported. |
| **Supply area** | yes | One of the 14 GSP distribution groups (`_A`–`_P`). Pre-filled from the postcode; change it if the lookup is wrong. |
| **Supplier** | yes | Active supplier from the RECCo TI register (MPID and legal name). |
| **Tariff** | yes | A tariff published by that supplier for the fuel, direction and area. The choice is keyed by tariff ID, not name. |

All of these can be changed later with **Reconfigure**; you do not need to
remove the entry.

---

## Options

Open the entry and choose **Configure** (the options flow).

| Option | Default | Description |
| --- | --- | --- |
| **VAT rate** | `0.05` | Decimal rate applied to the supplier's ex-VAT prices (0.05 = 5%). Use `0` if VAT does not apply to you. The entry reloads when you save. |

The VAT rate is applied to every price sensor and is included in the
`price_ex_vat` attribute's counterpart (the sensor state itself is inc-VAT).

---

## Energy Dashboard wiring

1. Open **Settings → Dashboards → Energy**.
2. Under **Grid consumption**, choose your import energy sensor and set its
   price entity to the integration's **Unit rate** sensor.
3. If you have solar/export, under **Return to grid** choose the export energy
   sensor and set its price entity to the **Export unit rate** sensor.
4. Leave any fixed price fields empty.

The dashboard uses the price entity's value at each metered interval. The
**standing charge is not modelled by the Energy Dashboard**, so it does not
appear in the dashboard cost figures. Use the Standing charge sensor if you
want to include it yourself.

---

## How data updates

| Data | When it is read | How often |
| --- | --- | --- |
| Supplier register | During setup and reconfigure | On demand only; not polled |
| Static tariff | On entry setup, then polled | Every **6 hours** |
| Dynamic tariff | On entry setup, then polled | Every **1 hour** |
| Current / next / cheapest window | Calculated locally from the published windows | Updated at every window boundary, and on each poll |

Dynamic tariffs publish a day's half-hour windows rather than one price. The
integration fetches the published windows and works out the current price
locally, so it does not need to poll every 30 minutes. A timer refreshes the
sensors exactly when the current window ends.

There is no push/webhook. When the supplier cannot be reached, the entities
become unavailable and a repair issue is raised; they recover on the next
successful poll. If a dynamic tariff's published windows run out before the
supplier publishes the next day, the window sensors are unknown until the new
data arrives.

The platform's separate TI sync service uses a daily register sync; that is
not this integration. This integration reads the register only when you set up
or reconfigure an entry.

---

## Examples

These are ordinary automations. Replace the example entity IDs with the ones
on your own device (find them under **Settings → Devices & services →
Entities**, or on the device page). YAML goes in `automations.yaml` or through
the automation editor's **Edit in YAML**.

### 1. Run an appliance at the cheapest dynamic window today

This fires when the cheapest window's `window_start` is reached, and only if
the current window really is the cheapest one. The ten-minute guard stops it
re-running after a restart in the middle of the window.

```yaml
alias: Run the dishwasher in the cheapest window
description: Start when today's cheapest dynamic window begins
mode: single
trigger:
  - platform: template
    value_template: >-
      {{ state_attr('sensor.home_cheapest_window_today', 'window_start') is not none
         and now() >= state_attr('sensor.home_cheapest_window_today', 'window_start') | as_datetime }}
condition:
  - condition: template
    value_template: >-
      {{ states('sensor.home_current_window_price') | float(1)
         <= states('sensor.home_cheapest_window_today') | float(0) }}
  - condition: template
    value_template: >-
      {{ now() - (state_attr('sensor.home_cheapest_window_today', 'window_start') | as_datetime)
         < timedelta(minutes=10) }}
action:
  - service: switch.turn_on
    target:
      entity_id: switch.dishwasher
  - service: notify.mobile_app_phone
    data:
      message: "Dishwasher started in the cheapest window today."
```

If you would rather block a fixed appliance (for example an immersion heater)
and only allow it inside the cheapest window, invert it: turn the switch on at
`window_start` and off at `window_end` using the same attributes on the
**Cheapest window today** sensor.

### 2. Do something when the price falls below a threshold

Works for static and dynamic tariffs. The numeric-state trigger fires when the
import unit rate crosses below 20p/kWh and stays there for five minutes.

```yaml
alias: Cheap electricity - charge the car
description: Start charging when the import unit rate is below 20p/kWh
mode: single
trigger:
  - platform: numeric_state
    entity_id: sensor.home_unit_rate
    below: 0.20
    for: "00:05:00"
action:
  - service: notify.mobile_app_phone
    data:
      message: >-
        Electricity is cheap now:
        {{ states('sensor.home_unit_rate') }} GBP/kWh.
  - service: switch.turn_on
    target:
      entity_id: switch.car_charger
```

For export, use `sensor.home_export_unit_rate` and trigger `above` your
chosen price instead.

### Blueprint

The cheapest-window routine ships as a Home Assistant blueprint. Import it
with one click, then pick your BritWatt sensors and the appliance switch:

[![Import the BritWatt cheapest-window blueprint](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2Fjimdhope%2Fbritwatt%2Fmain%2Fblueprints%2Fautomation%2Fti_tariffs%2Fcheapest_window_run.yaml)

Import URL (for manual import via **Settings → Automations & scenes →
Blueprints → Import blueprint**):

`https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fraw.githubusercontent.com%2Fjimdhope%2Fbritwatt%2Fmain%2Fblueprints%2Fautomation%2Fti_tariffs%2Fcheapest_window_run.yaml`

Inputs:

| Input | What to pick |
| --- | --- |
| **Cheapest window today sensor** | The dynamic tariff's **Cheapest window today** sensor. |
| **Current window price sensor** | The same tariff's **Current window price** sensor. |
| **Appliance to run** | The switch to turn on when the cheapest window starts. |

The blueprint fires when the cheapest window's `window_start` is reached,
checks that the current window really is the cheapest one, and ignores
triggers more than ten minutes into the window (so a restart mid-window does
not rerun it). The blueprint file lives at
`blueprints/automation/ti_tariffs/cheapest_window_run.yaml` in this repository.

---

## Use cases

- **Energy Dashboard cost** — stop maintaining a manual price. Use the Unit
  rate sensor for grid import and the Export unit rate sensor for return to
  grid. Both already include VAT.
- **Cheap-window routines** — dishwasher, washing machine, tumble dryer,
  immersion heater, EV charging, heat-pump boost. Use the dynamic window
  entities and their `window_start`/`window_end` attributes.
- **Price-threshold routines** — notify, pre-heat, charge a battery or pause a
  load when the price crosses a limit.
- **A second property** — add a second config entry with the other postcode.
  Each entry has its own device, tariff, sensors and VAT setting.
- **Export / solar** — an export entry gives you the price paid for exported
  energy, ready for the dashboard's return-to-grid price.
- **Standing-charge tracking** — the Standing charge sensor lets you build a
  daily/monthly cost template or dashboard that the Energy Dashboard cannot.
- **Tariff comparison / record keeping** — the attributes (tariff ID, supplier,
  green percentage, validity dates, last modified) are useful in history,
  templates and the diagnostics download.
- **Data export** — download diagnostics for a snapshot of the entry and the
  parsed tariff (postcode redacted), for support or record keeping.

---

## Known limitations

- **Standing charge is not in the Energy Dashboard cost.** The dashboard
  prices consumption only. The Standing charge sensor is separate.
- **Postcode-to-region mapping is provisional.** It is a deliberately small
  table keyed by postcode area, with a few outcode overrides — not the
  authoritative DNO polygon data. Boundary outcodes and some areas may be
  wrong or rejected; the config flow lets you correct the supply area.
- **Dummy data until February 2027.** The production register currently
  returns the same dummy data as the test register, and the sample
  suppliers do not contain real tariffs. You can complete setup end to
  end, but the prices are not your real bill until live supplier data
  exists.
- **Gas has no LDZ in the dummy data.** Real gas prices vary by Local
  Distribution Zone. The dummy gas API carries `gsp_group_id` instead, so gas
  currently uses the same provisional supply-area mapping as electricity.
  Treat gas region mapping as provisional until real data clarifies the LDZ.
- **Dynamic windows come from the day's published data.** At the end of the
  published windows the dynamic sensors are unknown until the supplier
  publishes the next day. There is no forecasting.
- **Block tariffs are simplified.** The cheapest applicable band is used as
  the current price; the integration does not track consumption across bands.
- **Prices are prices, not costs.** There are no cumulative cost sensors and no
  standing-charge accrual. Use the Energy Dashboard or your own templates.
- **Prepayment is a payment method, not a price shape.** Prepayment tariffs are
  listed and labelled, but there are no prepayment-specific features.
- **One tariff per entry.** Changing supplier or tariff uses Reconfigure; it
  does not automatically follow a supplier's best tariff.
- **English only.** Translations exist as the source strings; no other
  language files are shipped yet.
- **Not in the HACS default store yet.** Add BritWatt as a custom repository
  in HACS (see *Installation*). Brand assets ship with the repository
  (`brand/icon.png`, `brand/logo.png`).
- **Region-wide tariffs.** A tariff with no region in the API is accepted for
  the entry's area, which is normally correct but is a data-dependent choice.

---

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **"That does not look like a UK postcode"** | Use a normal UK postcode, for example `SW1A 1AA`. Spaces and case are ignored; very short or non-UK formats are rejected. |
| **"That postcode is not covered … yet"** | The provisional area table has no match (for example Northern Ireland, which is deliberately unsupported because it has no GSP group). Check the postcode; if it is valid, the mapping needs extending (see Known limitations). |
| **"The TI supplier register returned no active suppliers"** | The supplier register is unreachable or has changed. Check internet access and try again; this is not an authentication problem. |
| **"That supplier publishes no matching tariffs …"** | Check the fuel and direction. Not every supplier sells gas, export or a tariff in every area. Compare with the tariff name on your bill. |
| **Supplier endpoint down / "Could not reach the supplier"** | The supplier's TI endpoint is unavailable. Entities become unavailable and a **Supplier endpoint unreachable** repair issue appears; they recover on the next poll. Check Home Assistant's internet access, then wait or reconfigure. |
| **Tariff withdrawn** | The supplier stopped publishing the tariff. A **Tariff no longer published** repair issue appears. Open the entry → **Reconfigure** and choose a current tariff. |
| **Region mismatch** | The tariff is published for a different supply area than the entry. A **Tariff region mismatch** repair issue appears. Reconfigure and correct the supply area or pick a tariff for your area. |
| **Sensors show unknown** | For dynamic tariffs, the published windows may have run out; wait for the next day's data. For any tariff, the supplier may have returned no rate matching now. Check the entry attributes and the Home Assistant log, then reload the entry. |
| **Sensors unavailable after a restart** | The first fetch failed. Check the log for the connection or HTTP error; the entry retries on its poll interval. |
| **The price does not match my bill** | The sensor is inc-VAT (check the options VAT rate), excludes the standing charge, and uses the tariff you selected. Check the tariff ID in the attributes, the supply area and whether the bill is for a different payment method or time window. |
| **Duplicate entry blocked** | The same postcode + supplier + tariff is already set up. Use the existing entry's **Reconfigure** instead. |
| **Rate limited** | The supplier asked the integration to slow down. Wait for the next scheduled poll; repeated rate limiting is a supplier-side issue. |
| **"Unexpected response from the supplier"** | The supplier returned a payload the integration could not parse. Reload the entry; if it persists, download diagnostics and open an issue. |

### Download diagnostics

Open the entry → **Download diagnostics**. The download contains the entry
data (with the **postcode and unique ID redacted**), the options, coordinator
status and the parsed tariff. It is safe to attach to a support issue; review
it before sharing anyway. The postcode is never sent to the TI APIs — only the
derived supply area, fuel and direction are.

---

## Reconfigure and removal

### Reconfigure an entry

Open the entry → **Reconfigure**. Walk the same postcode → fuel → area →
supplier → tariff steps with the current values prefilled. Saving reloads the
entry and keeps its identity; use this when you move house, change tariff, or
need to correct the supply area. You cannot reconfigure an entry into an exact
duplicate of another entry.

### Remove an entry

1. **Settings → Devices & services**.
2. Open **BritWatt**.
3. Open the entry's menu → **Delete**.
4. Confirm. The device and all of its entities are removed.

To remove the integration completely, delete
`<config>/custom_components/ti_tariffs/` and restart Home Assistant.

---

## Quality scale status

The integration targets Home Assistant **Gold** rules. This table records the
Gold rules and their status; the full Bronze/Silver/Gold checklist, code
references and the reasoning behind each exemption live in
[`docs/quality-scale.md`](docs/quality-scale.md).

| Gold rule | Status |
| --- | --- |
| `devices` | Closed — one service device per entry, with identifiers, manufacturer, model, serial and configuration URL. |
| `diagnostics` | Closed — diagnostics download; postcode and unique ID redacted. |
| `discovery` | **Exempt** — there is no local device or network address to discover. The equivalent is the config flow discovering suppliers and tariffs from the register, and the spec agreed this exemption. |
| `discovery-update-info` | **Exempt** — same reason; there is no discovered address to keep up to date. |
| `docs-data-update` | Closed — see *How data updates*. |
| `docs-examples` | Closed — two automation examples above, plus the cheapest-window automation blueprint with a one-click import button. |
| `docs-known-limitations` | Closed — see *Known limitations*. |
| `docs-supported-devices` | Closed — see *Supported devices*. |
| `docs-supported-functions` | Closed — see *Supported functions*. |
| `docs-troubleshooting` | Closed — see *Troubleshooting*. |
| `docs-use-cases` | Closed — see *Use cases*. |
| `dynamic-devices` | **Exempt** — a device is created only with its user-created config entry; no device can appear later without a reload. A new property or tariff is a new entry and a new device. |
| `entity-category` | **Exempt** — there are no configuration or diagnostic entities; every entity is primary price data needed by the dashboard or automations. Tariff metadata is exposed as attributes, not extra entities. |
| `entity-device-class` | Closed — monetary sensors use `monetary`; the window-end sensor uses `timestamp`. |
| `entity-disabled-by-default` | **Exempt** — every entity is core, frequently used price/window data; there is no noisy or rarely needed entity to disable. |
| `entity-translations` | Closed — entity names come from `strings.json` via translation keys. |
| `exception-translations` | Closed — config-flow errors, aborts and repair issues come from `strings.json`. Coordinator update failures are developer/log text; there are no user-facing actions that raise exceptions. |
| `icon-translations` | Closed — `icons.json` defines an icon for every entity. |
| `reconfiguration-flow` | Closed — full reconfigure flow. |
| `repair-issues` | Closed — withdrawn tariff, unreachable supplier and region mismatch. |
| `stale-devices` | Closed — every device is owned by its config entry and is removed with it. There are no discovered devices that can go stale. |

No Gold rule is left open. Formal hassfest grading and the `quality_scale`
manifest value remain a core-repository step; the manifest stays `custom`
while this is a HACS integration.

---

## Development

```sh
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest --cov=custom_components.ti_tariffs --cov-report=term-missing
.venv/bin/python -m mypy custom_components/ti_tariffs tests
```

- `tests/fixtures/` contains real captured payloads from the dummy TI API.
- `docs/decisions.md` records the provisional mapping, gas LDZ and other
  design decisions.
- `CHANGELOG.md` records user-visible changes.
