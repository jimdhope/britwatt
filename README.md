<p align="center">
  <img src="brand/logo.png" alt="BritWatt logo" width="200">
</p>

# BritWatt

> **Currently showing dummy data:** BritWatt currently shows dummy/test tariff data. When the TI endpoint goes live on **18 February 2027**, it will automatically show real supplier tariffs — no update needed.

BritWatt gets every UK energy supplier's unit rates and standing charges into your Home Assistant Energy Dashboard, so your energy costs are always based on your real tariff instead of a price you typed in by hand.

It works through Tariff Interoperability, a new standard that means every UK supplier publishes their tariffs in the same format, from one public list. BritWatt reads that list, finds your supplier and tariff, and keeps your prices up to date automatically — including half-hourly prices if you're on a dynamic tariff like Octopus Agile, and what you're paid for electricity you send back to the grid.

Set it up once with your postcode, pick your gas and electricity tariffs, and the Energy Dashboard does the rest.

> **Work in progress:** Until suppliers go live, BritWatt is still classed as a work in progress, but it should work based on the test API.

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

> **Status.** Published as a public GitHub repository; add it in HACS as a custom repository (see *Installation*). Submitted to the HACS default store and awaiting review.

---

## What it connects to

- **RECCo TI Supplier Register** at
  `https://api.retailenergycode.co.uk/supplier-register` — the list of
  suppliers and their tariff endpoint URLs. The production register
  currently returns the same dummy data as the test register; live
  supplier data is expected 17-18 February 2027 and will be picked up
  with no further code change.
- **The chosen supplier's TI endpoint** — tariff summaries and full tariff
  pricing.
- **Your Home Assistant Energy Dashboard** — through the price sensors this
  integration creates.

The integration is a **cloud-polling service integration**. It does not talk
to a meter, a hub, a bridge or any hardware in your home.

---

## Supported functions

Each entry is one property (one postcode) and creates **one device**. An entry can hold up to three supplies — gas, electricity import and electricity export — and creates the entities for each supply it holds. Every entity name carries its fuel, so gas and electricity are easy to tell apart.

Prices come from the supplier in **ex-VAT** form and the integration applies VAT (5% by default) before exposing them.

| Entity | Unit | Supplies | What it is |
| --- | --- | --- | --- |
| **Electricity unit rate** / **Gas unit rate** | `GBP/kWh` | electricity import / gas | Current import price including VAT. Use this as the Energy Dashboard grid price entity. |
| **Electricity export unit rate** | `GBP/kWh` | electricity export | Current export price including VAT. Use this as the Energy Dashboard return-to-grid price entity. |
| **Electricity standing charge** / **Gas standing charge** / **Electricity export standing charge** | `GBP/day` | all supplies, each with its own standing-charge entity | Daily standing charge including VAT. The Energy Dashboard does not use it; it is for templates, automations and your own dashboards. |
| **Electricity current window price** / **Gas current window price** (and **Electricity export current window price** for an export supply) | `GBP/kWh` | dynamic only | The price of the half-hour window that is active now. |
| **Electricity next window price** / **Gas next window price** (and **Electricity export next window price**) | `GBP/kWh` | dynamic only | The price of the next published half-hour window. |
| **Electricity cheapest window today** / **Gas cheapest window today** (and **Electricity export cheapest window today**) | `GBP/kWh` | dynamic only | The lowest priced window published for today (local date). |
| **Electricity current window end** / **Gas current window end** (and **Electricity export current window end**) | timestamp | dynamic only | When the current window ends, so an automation can stop or start equipment precisely. |
| **Electricity price change** / **Gas price change** / **Electricity export price change** | event | static only | Fires a `prices_changed` event when the supplier publishes new prices for the tariff: a new unit price, standing charge or rate condition. The event carries the old and new unit rate and standing charge, including VAT. |

For example, a property with gas and electricity import on static tariffs gets six entities: **Electricity unit rate**, **Electricity standing charge**, **Electricity price change**, **Gas unit rate**, **Gas standing charge** and **Gas price change**. Gas and electricity can come from different suppliers, and even from tariffs with the same name — the fuel-labelled names (and the underlying unique IDs) keep them distinct.

Rate sensors update at static time-of-use boundaries and at dynamic window boundaries even between polls, so a 30-minute window changes on time.

### Entity attributes

The rate sensors carry the tariff metadata as attributes, which makes it
available to templates and automations without extra entities:

`tariff_id`, `tariff_name`, `description`, `supplier`, `supplier_mpid`,
`postcode`, `gsp_group_id`, `region`, `fuel_type`, `energy_flow`,
`tariff_type`, `payment_method`, `vat_rate`, `valid_from`, `valid_to`,
`last_modified`, `percentage_green`, and, for the rate that the sensor is
showing: `price_ex_vat`, `rate_window`, `rate_days`, `rate_type_of_use`,
`window_start` and `window_end` where the supplier publishes them.

The **Electricity cheapest window today** sensor (or **Gas cheapest window today**, or **Electricity export cheapest window today**) also has a `day` attribute. Use
`window_start` on that sensor for "run at the cheapest time" automations.

### Actions, conditions and triggers

This integration provides **no actions (services), conditions or triggers of
its own**. Tariff data is exposed as ordinary entities, so you use the standard
Home Assistant state, numeric-state, time and template triggers and conditions
with them. The examples below show the pattern. For a static tariff, the
price-change event entity is the way to react when the supplier changes its
prices (example 3).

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

- Gas export — it does not exist, so it is never offered as a supply.
- Block-tariff consumption accounting and standing-charge cost in the
  Energy Dashboard — see *Known limitations*.
- Meter reading, device discovery or local hardware — see *What it
  connects to*.

---

## Installation

### Prerequisites

- Home Assistant **2026.10.0 or newer**.
- Internet access to the RECCo supplier register and the supplier endpoints.
- No account, API key or credential of any kind.
- Optional: an Energy Dashboard with a grid consumption and/or return-to-grid
  energy sensor.

### Install with one click

These buttons work for a custom repository — BritWatt does not need to be
in the HACS default store.

[![Open your Home Assistant instance and open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=jimdhope&repository=britwatt&category=integration)
Installs BritWatt from this repository in HACS (Home Assistant 2026.10).

[![Open this repository in the Marketplace on your Home Assistant.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=jimdhope&repository=britwatt&category=integration)
Installs BritWatt from this repository in the Marketplace (Home Assistant 2026.11 and newer, where HACS was renamed Marketplace).

[![Open your Home Assistant instance and start setting up a new integration.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=ti_tariffs)
Starts the BritWatt set-up (config) flow after install.

Or install manually:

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

There is one setup per property (postcode). You tick the supplies the property has, then pick a supplier and tariff for each ticked supply:

1. **Postcode** — enter the postcode of the property (for example `SW1A 1AA`). Spaces and letter case do not matter.
2. **Supply area** — the postcode lookup proposes a supply area. Check it and correct it if needed (see *Known limitations* — the lookup is provisional).
3. **Supplies** — tick the supplies this property has: **Gas**, **Electricity import** and/or **Electricity export**. At least one must be ticked. Gas export is not offered because it does not exist.
4. **Supplier and tariff, per supply** — for each ticked supply in turn, pick the supplier named on your bill, then the tariff named on your bill. Gas and electricity may come from different suppliers. Static and dynamic tariffs are both listed; payment method and tariff type are shown because TI tariff names are not unique.
5. The entry is created: one device for the property, with the fuel-labelled entities for each supply. The entry (and device) is named for the postcode and supplier, for example `YO16 4RS — Sample Supplier`.

To set up another property, add another entry with that postcode. You do **not** need a separate entry for gas, electricity import or electricity export — add or remove supplies on the existing property entry with **Reconfigure** (see *Reconfigure and removal*). A second entry for a postcode that already has one is blocked.

### Setup fields (installation parameters)

| Field | Required | Description |
| --- | --- | --- |
| **Postcode** | yes | UK postcode of the property. Used only to choose a supply area; it stays in Home Assistant and is not sent to the API. |
| **Supply area** | yes | One of the 14 GSP distribution groups (`_A`–`_P`). Pre-filled from the postcode; change it if the lookup is wrong. |
| **Supplies** | yes, at least one | The supplies this property has, ticked from **Gas**, **Electricity import** and **Electricity export**. |
| **Supplier** (for each ticked supply) | yes | Active supplier from the RECCo TI register (MPID and legal name) for that supply. Suppliers may differ per supply. |
| **Tariff** (for each ticked supply) | yes | A tariff published by that supplier for that supply (fuel and direction) and area. The choice is keyed by tariff ID, not name. |

All of these can be changed later with **Reconfigure**; you do not need to remove the entry.

### Upgrading from 0.1.x

Entries created by version 0.1.x — one entry per fuel — keep working after upgrading. They are migrated automatically and stay as single-supply entries until you add supplies with **Reconfigure**. Entity names pick up their fuel labels automatically on upgrade. Because unique IDs now include the fuel and flow, entities are recreated on upgrade, so you may need to re-select the price entity in the Energy Dashboard.

---

## Options

Open the entry and choose **Configure** (the options flow).

| Option | Default | Description |
| --- | --- | --- |
| **VAT rate** | `0.05` | Decimal rate applied to the supplier's ex-VAT prices (0.05 = 5%). Use `0` if VAT does not apply to you. The entry reloads when you save. Sensor states are inc-VAT; the `price_ex_vat` attribute shows the ex-VAT price. |

---

## Energy Dashboard wiring

1. Open **Settings → Dashboards → Energy**.
2. Under **Grid consumption**, choose your import energy sensor and set its price entity to the **Electricity unit rate** sensor (or the **Gas unit rate** sensor for a gas meter).
3. If you have solar/export, under **Return to grid** choose the export energy sensor and set its price entity to the **Electricity export unit rate** sensor.
4. Leave any fixed price fields empty.

The dashboard uses the price entity's value at each metered interval. The **standing charges are not modelled by the Energy Dashboard**, so they do not appear in the dashboard cost figures. Use the standing-charge sensor for that supply (**Electricity standing charge**, **Gas standing charge** or **Electricity export standing charge**) if you want to include it yourself.

If you upgraded from 0.1.x, entities were recreated with new unique IDs — check that the dashboard still points at the right price entity (see *Upgrading from 0.1.x*).

---

## How data updates

An entry polls every supply it holds, together, from its chosen supplier endpoints:

| Data | When it is read | How often |
| --- | --- | --- |
| Supplier register | During setup and reconfigure | On demand only; not polled |
| Supplies on a static entry | On entry setup, then polled | Every **6 hours** |
| Supplies on an entry with any dynamic supply | On entry setup, then polled | Every **1 hour** |
| Current / next / cheapest window | Calculated locally from the published windows | Updated at every window boundary, and on each poll |

In other words: hourly when any supply held by the entry is dynamic, otherwise six-hourly. The interval follows the supplies currently held, including after a reconfigure that adds, removes or changes a supply.

Dynamic tariffs publish a day's half-hour windows rather than one price. The integration fetches the published windows and works out the current price locally, so it does not need to poll every 30 minutes; a timer refreshes the sensors exactly when the current window ends.

If one supply's endpoint fails, or its tariff is withdrawn, only that supply's entities become unavailable and a repair issue names the affected supply; the other supplies in the entry stay live. The issue clears when the supply recovers. There is no push/webhook. Failure behaviour is covered under *Troubleshooting* and *Known limitations*.

The platform's separate TI sync service uses a daily register sync; that is not this integration. This integration reads the register only when you set up or reconfigure an entry.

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
      {{ state_attr('sensor.<your_device>_electricity_cheapest_window_today', 'window_start') is not none
         and now() >= state_attr('sensor.<your_device>_electricity_cheapest_window_today', 'window_start') | as_datetime }}
condition:
  - condition: template
    value_template: >-
      {{ states('sensor.<your_device>_electricity_current_window_price') | float(1)
         <= states('sensor.<your_device>_electricity_cheapest_window_today') | float(0) }}
  - condition: template
    value_template: >-
      {{ now() - (state_attr('sensor.<your_device>_electricity_cheapest_window_today', 'window_start') | as_datetime)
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
**Electricity cheapest window today** sensor (or the gas or export equivalent for that supply).

### 2. Do something when the price falls below a threshold

Works for static and dynamic tariffs. The numeric-state trigger fires when the
import unit rate crosses below 20p/kWh and stays there for five minutes.

```yaml
alias: Cheap electricity - charge the car
description: Start charging when the import unit rate is below 20p/kWh
mode: single
trigger:
  - platform: numeric_state
    entity_id: sensor.<your_device>_electricity_unit_rate
    below: 0.20
    for: "00:05:00"
action:
  - service: notify.mobile_app_phone
    data:
      message: >-
        Electricity is cheap now:
        {{ states('sensor.<your_device>_electricity_unit_rate') }} GBP/kWh.
  - service: switch.turn_on
    target:
      entity_id: switch.car_charger
```

For gas, use the **Gas unit rate** sensor instead. For export, use `sensor.<your_device>_electricity_export_unit_rate` and trigger `above` your
chosen price instead.

### 3. Get told when your supplier changes its prices

Works for static tariffs. The price-change event entity's state is the time
of the last change, so a state trigger fires once per change; the old and
new prices are attributes of the event.

```yaml
alias: Tariff prices changed
description: Tell me when the supplier changes my electricity prices
mode: queued
trigger:
  - platform: state
    entity_id: event.<your_device>_electricity_price_change
    not_from: unavailable
action:
  - service: notify.mobile_app_phone
    data:
      title: Electricity prices changed
      message: >-
        Unit rate {{ trigger.to_state.attributes.previous_unit_rate }} →
        {{ trigger.to_state.attributes.unit_rate }} GBP/kWh, standing charge
        {{ trigger.to_state.attributes.previous_standing_charge }} →
        {{ trigger.to_state.attributes.standing_charge }} GBP/day.
```

The event compares each fetch with the previous successful one, so the first
fetch after Home Assistant starts never fires it.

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
| **Cheapest window today sensor** | The **Electricity cheapest window today** sensor (or the gas or export equivalent) for the dynamic supply. |
| **Current window price sensor** | The **Electricity current window price** sensor (or the matching gas/export equivalent) for the same dynamic supply. |
| **Appliance to run** | The switch to turn on when the cheapest window starts. |

The blueprint automates Example 1 above. The blueprint file lives at
`blueprints/automation/ti_tariffs/cheapest_window_run.yaml` in this repository.

---

## Use cases

- **Energy Dashboard cost** — use the supplier price instead of a manual fixed price (see *Energy Dashboard wiring*).
- **Cheap-window routines** — dishwasher, washing machine, tumble dryer, immersion heater, EV charging, heat-pump boost (see *Examples* and *Blueprint*).
- **Price-threshold routines** — notify, pre-heat, charge a battery or pause a load when the price crosses a limit (see Example 2 under *Examples*).
- **Gas and electricity together** — tick both supplies on the one property entry, even if they come from different suppliers; each supply keeps its own fuel-labelled sensors.
- **A second property** — add a second entry with the other postcode. Each entry has its own device, supplies, sensors and VAT setting.
- **Export / solar** — the electricity export supply gives you the price paid for exported energy, ready for the dashboard's return-to-grid price (see *Energy Dashboard wiring*).
- **Standing-charge tracking** — the standing-charge sensors let you build a daily/monthly cost template or dashboard that the Energy Dashboard cannot.
- **Tariff comparison / record keeping** — the attributes (tariff ID, supplier, green percentage, validity dates, last modified) are useful in history, templates and the diagnostics download.
- **Data export** — download diagnostics for a snapshot of the entry and its fetched supplies (postcode redacted), for support or record keeping (see *Troubleshooting → Download diagnostics*).

---

## Known limitations

- **Standing charges are not in the Energy Dashboard cost.** The dashboard prices consumption only. The standing-charge sensors are separate.
- **Postcode-to-region mapping is provisional.** It is a deliberately small table keyed by postcode area, with a few outcode overrides — not the authoritative DNO polygon data. Boundary outcodes and some areas may be wrong or rejected; the config flow lets you correct the supply area.
- **Dummy data until February 2027.** See the dummy-data banner at the top of this README: you can complete setup end to end, but the prices are not your real bill until live supplier data exists.
- **Gas has no LDZ in the dummy data.** Real gas prices vary by Local Distribution Zone. The dummy gas API carries `gsp_group_id` instead, so gas currently uses the same provisional supply-area mapping as electricity. Treat gas region mapping as provisional until real data clarifies the LDZ.
- **Dynamic windows come from the day's published data.** At the end of the published windows the dynamic sensors are unknown until the supplier publishes the next day. There is no forecasting.
- **Block tariffs are simplified.** The cheapest applicable band is used as the current price; the integration does not track consumption across bands.
- **Price changes while Home Assistant is off are not reported.** The price-change event compares each fetch with the previous one held in memory, so a change published while Home Assistant was stopped shows up in the price sensors but does not fire the event.
- **Prices are prices, not costs.** There are no cumulative cost sensors and no standing-charge accrual. Use the Energy Dashboard or your own templates.
- **Prepayment is a payment method, not a price shape.** Prepayment tariffs are listed and labelled, but there are no prepayment-specific features.
- **One supplier and tariff per supply.** Each ticked supply has its own supplier and tariff; changing any of them uses Reconfigure. It does not automatically follow a supplier's best tariff.
- **English only.** Translations exist as the source strings; no other language files are shipped yet.
- **Not in the HACS default store yet.** Add BritWatt as a custom repository (see *Installation*).
- **Region-wide tariffs.** A tariff with no region in the API is accepted for the entry's area, which is normally correct but is a data-dependent choice.

---

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **"That does not look like a UK postcode"** | Use a normal UK postcode, for example `SW1A 1AA`. Spaces and case are ignored; very short or non-UK formats are rejected. |
| **"That postcode is not covered … yet"** | The provisional area table has no match (for example Northern Ireland, which is deliberately unsupported because it has no GSP group). Check the postcode; if it is valid, the mapping needs extending (see Known limitations). |
| **"The TI supplier register returned no active suppliers"** | The supplier register is unreachable or has changed. Check internet access and try again; this is not an authentication problem. |
| **"Tick at least one supply"** | Tick at least one of gas, electricity import or electricity export. In reconfigure, unticking every supply is rejected. |
| **"That supplier publishes no matching tariffs …"** | Check the supply being picked (gas, electricity import or electricity export). Not every supplier sells every supply in every area. Compare with the tariff name on your bill. |
| **Supplier endpoint down / "Could not reach the supplier"** | That supply's supplier endpoint is unavailable. Only that supply's entities become unavailable and a **Supplier endpoint unreachable** repair issue naming the supply appears; the entry's other supplies stay live. They recover on the next poll. Check Home Assistant's internet access, then wait or reconfigure. |
| **Tariff withdrawn** | The supplier stopped publishing that supply's tariff. A **Tariff no longer published** repair issue naming the supply appears. Open the entry → **Reconfigure** and choose a current tariff for that supply. |
| **Region mismatch** | That supply's tariff is published for a different supply area than the entry. A **Tariff region mismatch** repair issue naming the supply appears. Reconfigure and correct the supply area or pick a tariff for your area. |
| **Sensors show unknown** | For dynamic tariffs, the published windows may have run out; wait for the next day's data. For any tariff, the supplier may have returned no rate matching now. Check the entry attributes and the Home Assistant log, then reload the entry. |
| **Sensors unavailable after a restart** | The first fetch failed. Check the log for the connection or HTTP error; the entry retries on its poll interval. A failed supply does not take down the entry's other supplies. |
| **The price does not match my bill** | The sensor is inc-VAT (check the options VAT rate), excludes the standing charge, and uses the tariff you selected for that supply. Check the tariff ID in the attributes, the supply area and whether the bill is for a different payment method or time window. |
| **Duplicate entry blocked** | This postcode already has a BritWatt entry (one entry per property). Use the existing entry's **Reconfigure** to add, remove or change supplies instead of adding a second entry for the same postcode. |
| **Rate limited** | The supplier asked the integration to slow down. Wait for the next scheduled poll; repeated rate limiting is a supplier-side issue. |
| **"Unexpected response from the supplier"** | The supplier returned a payload the integration could not parse. Reload the entry; if it persists, download diagnostics and open an issue. |

### Download diagnostics

Open the entry → **Download diagnostics**. The download contains the entry data (with the **postcode, unique ID and supplier URLs redacted**, and the postcode scrubbed from the entry title), the options, coordinator status and the fetched tariff for each supply. It is safe to attach to a support issue; review it before sharing anyway. The postcode is never sent to the TI APIs — only the derived supply area, and each supply's fuel and direction, are.

---

## Reconfigure and removal

### Reconfigure an entry

Open the entry → **Reconfigure**. Reconfigure works supply by supply, without removing and re-adding the entry:

1. **Postcode and supply area** — with the current values prefilled. Saving reloads the entry and keeps its identity; use this when you move house or need to correct the supply area.
2. **Supplies** — tick a supply the entry does not have to add it, and untick a supply to remove it. Unticking every supply is rejected (at least one must stay ticked).
3. **Change supplies** — tick any kept supply you want to change supplier or tariff for, and you will re-pick them next. Kept supplies you do not tick here keep their stored supplier and tariff; newly added supplies are picked next too.
4. **Supplier and tariff** — for each new or changed supply, in turn.

The entry title is rebuilt from the new supply set, polling follows the remaining mix (hourly when any remaining supply is dynamic, otherwise six-hourly), entities for removed supplies are removed, and entities for kept or changed supplies keep their entity ids. Repair issues for removed or changed supplies are cleared, so a changed supply only raises a fresh issue if the new tariff still has a problem.

This works for entries created by 0.1.x as well: a migrated single-supply entry can gain further supplies the same way. You cannot reconfigure an entry into a duplicate of another property's entry.

### Remove an entry

1. **Settings → Devices & services**.
2. Open **BritWatt**.
3. Open the entry's menu → **Delete**.
4. Confirm. The property device and all of its entities are removed.

To remove the integration completely, delete
`<config>/custom_components/ti_tariffs/` and restart Home Assistant.

---

## Quality scale status

Built to the Home Assistant Gold quality scale rules — see [`docs/quality-scale.md`](docs/quality-scale.md) for the full checklist.

---

## Contributing

Development setup, tests and repository layout for contributors are in
[CONTRIBUTING.md](CONTRIBUTING.md).

## Contributors

BritWatt is built in the open, and contributions are welcome (see [CONTRIBUTING.md](CONTRIBUTING.md)). Thanks to:

- [@Thenewmanator15](https://github.com/Thenewmanator15) — the price-change event entity for static tariffs, so you can be told when your supplier changes its prices.
