"""Diagnostics support for TI tariffs."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import TiTariffsConfigEntry
from .const import CONF_POSTCODE, CONF_SUPPLIER_URL, supply_slug

#: Entry-data keys whose values must never leave the instance. Redaction
#: recurses into the nested per-supply dicts, so supplier URLs stored on
#: each supply are covered as well as the entry-level postcode.
TO_REDACT = {CONF_POSTCODE, "postcode", "unique_id", CONF_SUPPLIER_URL, "supplier_url"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: TiTariffsConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry, listing each fetched supply."""
    coordinator = entry.runtime_data
    tariffs: list[dict[str, Any]] = []
    for key, tariff in (coordinator.data or {}).items():
        tariffs.append({
            "supply": supply_slug(key),
            "tariff_id": tariff.tariff_id,
            "name": tariff.name,
            "tariff_type": tariff.tariff_type,
            "fuel_type": tariff.fuel_type,
            "energy_flow": tariff.energy_flow,
            "gsp_group_id": tariff.gsp_group_id,
            "payment_method": tariff.payment_method,
            "standing_charge_ex_vat": str(tariff.standing_charge) if tariff.standing_charge is not None else None,
            "rate_count": len(tariff.rates),
            "valid_from": tariff.valid_from.isoformat() if tariff.valid_from else None,
            "valid_to": tariff.valid_to.isoformat() if tariff.valid_to else None,
            "last_modified": tariff.last_modified.isoformat() if tariff.last_modified else None,
        })
    # The entry title is built from the postcode and supplier names, so
    # scrub the postcode out of it (and out of any error text) as well.
    postcode = str(entry.data.get(CONF_POSTCODE, ""))
    title = entry.title.replace(postcode, "**REDACTED**") if postcode else entry.title
    last_exception = str(coordinator.last_exception) if coordinator.last_exception else None
    if last_exception is not None and postcode:
        last_exception = last_exception.replace(postcode, "**REDACTED**")
    return {
        "entry": {
            "title": title,
            "entry_id": entry.entry_id,
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "coordinator": {
            "last_update_success": coordinator.last_update_success,
            "last_exception": last_exception,
        },
        "tariffs": tariffs,
    }
