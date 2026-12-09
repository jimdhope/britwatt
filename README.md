# Tariff Interoperability (TI) for Home Assistant

A Home Assistant custom integration that reads standardised tariff data from the
SSES Tariff Interoperability (TI) Phase 1a APIs and exposes prices to Home
Assistant, so the **Energy Dashboard** can use the real price from your supplier
instead of a price typed in by hand.

One integration, any supplier: the supplier list comes from the RECCo TI
Supplier Register, and each supplier publishes its own tariffs through a
standard API. No per-supplier integration and no account or API key.

> **Status: Step 2.** Electricity/gas import tariffs (static and dynamic) and
> electricity export tariffs are supported. Standing charge, dynamic window
> entities, reconfiguration, repair issues, diagnostics download, and VAT options
> are implemented. Translations/docs polish and the >95% coverage push remain
> (step 3). HACS publishing is step 4. Live supplier data does not exist until
> February 2027, so everything is built and verified against the dummy TI API.

## What you get

One device per config entry.

| Entity | Unit | When | Description |
| --- | --- | --- | --- |
| **Unit rate** / **Export unit rate** | `GBP/kWh` | always | Current price per kWh **including VAT** (5% by default). Device class `monetary`. Use as the Energy Dashboard grid/import or export/return price. |
| **Standing charge** | `GBP/day` | always | Daily standing charge **including VAT**. Separate sensor (dashboard does not model standing charges). |
| **Current window price** | `GBP/kWh` | dynamic only | Current half-hour window price including VAT. |
| **Next window price** | `GBP/kWh` | dynamic only | Next half-hour window price including VAT. |
| **Cheapest window today** | `GBP/kWh` | dynamic only | Cheapest window price for the current local day. |
| **Current window end** | timestamp | dynamic only | When the current dynamic window ends (useful for automations). |

Rate sensors follow static time-of-use boundaries and dynamic half-hour windows
locally (scheduled boundary refresh), not only at the poll interval.

## Setup

1. **Settings -> Devices & services -> Add integration -> Tariff Interoperability**.
2. Enter the property **postcode**.
3. Choose **fuel** (electricity/gas) and **direction** (import/export). Gas export is not supported.
4. Confirm the **supply area**. The postcode-to-area lookup is **provisional** (a small area table with outcode overrides) and can be corrected.
5. Pick a **supplier** from the RECCo TI Supplier Register.
6. Pick the **tariff**. Static and dynamic tariffs are shown when available; payment method is shown because TI names are not unique.

One entry per property/fuel/tariff. Duplicates (same postcode + supplier + tariff) are blocked.

## Reconfigure / options

- **Reconfigure** (entry menu): change postcode/supplier/tariff/fuel/direction without removing the entry.
- **Configure/options**: set VAT rate (decimal, default 0.05). Takes effect after reload.

## Energy Dashboard wiring

- Import: select the **Unit rate** sensor as the grid consumption price entity.
- Export: select the **Export unit rate** sensor as the return-to-grid price entity.
- Standing charge is **not** modelled by the Energy Dashboard; use the standing-charge sensor for templates/automations.

## Data source & polling

- Register: `https://api-test.retailenergycode.co.uk/supplier-register` (test register).
- Tariffs: chosen supplier endpoint, `/tariffs/{MPID}` and `/tariff/{MPID}/{tariff_id}`.
- Prices are ex-VAT in the API; VAT is applied by the integration.
- Polling: static every 6 hours; dynamic every 1 hour (window selection is local).
- Entities become unavailable on fetch errors and recover on next success. Repair issues are raised for withdrawn tariff / unreachable supplier / region mismatch.

## Gas region note (provisional)

Real gas prices vary by LDZ. The dummy TI gas API (verified 2026-12-09) carries
`gsp_group_id` and accepts the same `gsp_group_id` filter as electricity, and
returns gas tariffs per `_A`-style region. Because no LDZ key is present in the
dummy data, gas uses the same provisional GSP mapping as electricity for now.
This is clearly provisional and must be revisited when real supplier gas data
clarifies LDZ mapping.

## Diagnostics / privacy

Diagnostics download is supported and **redacts the postcode**. The postcode is
used only to map to a supply area and is sent only to the TI register/supplier
endpoints as part of normal tariff lookup (the API itself does not take postcode;
the integration sends region/fuel/flow filters).

## Limitations

- Dummy test API only; live supplier data not available until Feb 2027.
- Postcode-to-region mapping is provisional (not authoritative DNO polygon/LDZ data).
- Gas LDZ mapping provisional (dummy uses gsp_group_id; no LDZ field observed).
- Standing charge not shown in Energy Dashboard cost (HA limitation).
- No HACS publishing / brand assets yet (step 4). No >95% coverage / full translations polish yet (step 3).

## Development

```sh
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/python -m pytest
.venv/bin/python -m mypy custom_components/ti_tariffs tests
```
