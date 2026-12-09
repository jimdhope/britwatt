# Design decisions

Short records of decisions that are not obvious from the code, including the
reasoning that used to live in source comments. Dates are the decision dates,
not a changelog; user-visible changes are in `CHANGELOG.md`.

## Data source: dummy TI APIs until February 2027

The integration reads the RECCo TI **test** register at
`https://api-test.retailenergycode.co.uk/supplier-register`, not the production
URL. Live supplier data does not exist until 18 February 2027, so the test
register and the sample supplier endpoints are the only data available for
development and verification. Switching to the production register is a
one-line change in `const.py` when that data exists. The register is read on
demand during setup/reconfigure; it is not polled.

## Polling intervals

- Static tariffs rarely change: poll every 6 hours.
- Dynamic tariffs publish half-hour windows for the day: poll every hour and
  compute the current window locally, with a timer at each window boundary.
  This avoids polling every 30 minutes and keeps the price change exact.
- The register is not polled after setup. The platform's separate sync service
  does a daily register sync; this integration does not depend on it.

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

TI tariff names are not unique. The identity is **(MPID, tariff_id)**, so the
unique ID and the tariff picker are keyed by tariff ID, and duplicate summary
rows are collapsed by tariff ID. Payment method and tariff type are shown in
the picker label because names alone are not distinctive.

## Export tariffs

Export tariffs are separate tariff data in the same API. The direction is part
of the config entry and the unique ID; an export entry exposes the
**Export unit rate** sensor, which plugs into the Energy Dashboard's
return-to-grid price. Gas export is rejected because it is not in scope.

## Tariff metadata as attributes, not diagnostic entities

Supplier, tariff ID, payment method, green percentage and validity dates are
exposed as attributes of the rate sensors rather than as separate diagnostic
entities. That keeps the device focused on prices, avoids a row of
low-value entities, and means there are no configuration/diagnostic entities to
categorise. The metadata is still available to templates and the diagnostics
download.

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

## Blueprint deferred

The documented automations are complete YAML. A blueprint is deliberately not
shipped yet: importing a blueprint by URL needs the public repository that
step 4 creates. Once that exists, the cheapest-window automation is the
obvious blueprint, with the price sensor and target appliance as inputs.

## Quality scale stays `custom`

Formal tier grading is a core-repository/hassfest process. This remains a HACS
custom integration, so `manifest.json` keeps `"quality_scale": "custom"` even
though the Gold rules are worked through here.