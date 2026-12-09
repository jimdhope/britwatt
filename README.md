# Tariff Interoperability (TI) for Home Assistant

A Home Assistant custom integration that reads standardised electricity tariff
data from the SSES Tariff Interoperability (TI) Phase 1a APIs and exposes the
unit rate to Home Assistant, so the **Energy Dashboard** can use the real price
from your supplier instead of a price typed in by hand.

One integration, any supplier: the supplier list comes from the RECCo TI
Supplier Register, and each supplier publishes its own tariffs through a
standard API. No per-supplier integration and no account or API key.

> **Status: Step 1 (thin slice).** Static **electricity import** tariffs only.
> Gas, dynamic tariffs, export tariffs, standing-charge entities,
> reconfiguration, repair issues, diagnostics and full translations are
> planned for later steps (spec section 14). Live supplier data does not exist
> until February 2027, so everything is built and verified against the dummy
> TI API.

## What you get

One device per config entry, with one entity:

| Entity | Unit | Description |
| --- | --- | --- |
| **Unit rate** | `GBP/kWh` | Current price per kWh **including VAT** (5% by default). Device class `monetary`. This is the Energy Dashboard price entity. |

The state follows time-of-use bands (for example a cheap overnight window) at
their boundaries, not only at the six-hourly poll.

Tariff details are exposed as entity attributes for templates and automations:
supplier, MPID, tariff id/name, region, payment method, ex-VAT price, VAT rate,
standing charge (ex-VAT), green percentage, validity dates and the active rate
window.

## Requirements

- Home Assistant 2026.10 or newer (developed against 2026.10.4).
- No extra Python packages: the integration uses the standard library and
  `aiohttp`, injected as Home Assistant's shared web session.

## Installation

HACS custom repository (once the repo is published):

1. HACS -> Integrations -> three-dot menu -> **Custom repositories**.
2. Add `https://github.com/jim/ti-home-assistant` as an **Integration**.
3. Install **Tariff Interoperability** and restart Home Assistant.

Manual install:

1. Copy `custom_components/ti_tariffs` into your Home Assistant
   `config/custom_components/` directory.
2. Restart Home Assistant.

## Setup

1. **Settings -> Devices & services -> Add integration -> Tariff
   Interoperability**.
2. Enter the property **postcode** (for example `SW1A 1AA`).
3. Confirm the **electricity supply area**. The postcode-to-area lookup in this
   slice is **provisional** (a small area table with a few outcode overrides),
   so the detected area is shown and can be corrected here.
4. Pick a **supplier** from the RECCo TI Supplier Register.
5. Pick the **tariff** from that supplier's static import electricity tariffs
   for the area. Payment method is shown next to each name because TI names are
   not unique and the same name can exist on several tariffs.

Duplicate entries are blocked: the same postcode, supplier and tariff cannot be
added twice. Add a second entry for another property or another tariff.

## Wire it into the Energy Dashboard

1. **Settings -> Dashboards -> Energy**.
2. Under **Electricity grid**, choose your grid consumption energy sensor.
3. Under **Cost**, select **Use an entity with the current price** (the exact
   wording varies by version; it is the option that is not "fixed price" and
   not "none").
4. Pick the integration's **Unit rate** sensor (for example
   `sensor.sample_supplier_bgas_longer_fix_may28_v2_unit_rate`).
5. Save. The dashboard multiplies consumption by the sensor's state at the time
   of consumption; price changes are picked up automatically.

The standing charge is not part of the dashboard's cost figures (Home Assistant
does not model standing charges) and is not exposed as a sensor in this slice.

## Where the data comes from

- Supplier list: RECCo TI Supplier Register
  `https://api-test.retailenergycode.co.uk/supplier-register/suppliers`
  (the test register until live data lands; the production register is
  `https://api.retailenergycode.co.uk/supplier-register`).
- Tariffs: the chosen supplier's endpoint, `{url}/tariffs/{MPID}` (filtered by
  fuel `E`, import flow `I` and GSP group) and
  `{url}/tariff/{MPID}/{tariff_id}` for pricing.
- Prices in the API are **ex-VAT**; the integration applies VAT itself. Domestic
  VAT defaults to 5% and is read from entry options so a future options flow can
  change it without re-adding the entry.

Polling uses a `DataUpdateCoordinator` every **6 hours** (static tariffs rarely
change). The sensor becomes **unavailable** when the supplier endpoint cannot be
reached, and comes back on the next successful poll. Home Assistant logs one
error on the loss and one "recovered" line on recovery.

## Troubleshooting

- **"That postcode is not covered by ... provisional supply-area lookup"** -
  the provisional mapping only covers common postcode areas. This is a known
  limitation of this slice (spec section 13); use a postcode in a covered area
  for now.
- **"Could not reach the supplier or the TI register"** - the dummy API is
  rate-limited. Wait a minute and retry; the integration only calls it during
  setup and every six hours.
- **Sensor unavailable** - the supplier endpoint returned an error or the
  tariff is no longer published. Check Home Assistant's log for the
  `ti_tariffs` entry; the sensor recovers automatically.
- **Wrong price for a two-rate tariff** - the sensor follows local time bands.
  Check the `rate_window` attribute and your Home Assistant time zone.

## Limitations (this slice)

- Electricity import only; static tariffs only.
- One sensor per entry (unit rate). No standing charge, export or dynamic
  entities yet.
- The postcode-to-region mapping is provisional, not the authoritative DNO
  polygon data.
- No options flow yet: VAT is 5%.
- No reconfiguration flow, repair issues or diagnostics yet.
- Tested against the dummy API only; live supplier endpoints do not exist yet.

## Development

Requires Python 3.14 (Home Assistant 2026.10 requires it).

```sh
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
```

Run the tests:

```sh
.venv/bin/python -m pytest
```

Run strict typing:

```sh
.venv/bin/python -m mypy custom_components/ti_tariffs tests
```

The tests use captured dummy-API responses in `tests/fixtures/` and the
Home Assistant test harness (`pytest-homeassistant-custom-component`).

## Layout

```
custom_components/ti_tariffs/
  __init__.py       entry setup/unload, runtime data
  api.py            aiohttp client + typed parsers + rate selection
  config_flow.py    postcode -> region -> supplier -> tariff
  const.py          constants, GSP group names
  coordinator.py    6-hourly polling, availability
  entity.py         shared device/entity base
  region_map.py     PROVISIONAL postcode -> supply area lookup
  sensor.py         unit rate sensor (incl. VAT, TOU boundaries)
  manifest.json
  strings.json / translations/en.json
tests/              config flow, client/parser, sensor, region map
```
