"""Diagnostics for the Fuel Compare integration.

Provides a redacted snapshot a user can download from the integration/device
page and attach to a GitHub issue — so a bug report carries the exact provider,
its current state, the last error, and which fuels have data, without exposing
the API key or precise coordinates. No data leaves the user's machine unless
they choose to share the download.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntry

from .const import CONF_API_KEY, CONF_LATITUDE, CONF_LONGITUDE, DOMAIN
from .providers.base import FUEL_PRICE_KEYS

# Keys scrubbed from the config dump: the API key is a secret; exact lat/lng is
# personal location. The provider/country/station fields are kept (they're what
# a report needs).
_REDACT = {CONF_API_KEY, CONF_LATITUDE, CONF_LONGITUDE}


def _coordinator_snapshot(coordinator: Any) -> dict[str, Any]:
    """A privacy-safe view of the coordinator's current health + data shape."""
    data = coordinator.data or {}
    # Report which fuel keys currently have a numeric value vs are None/absent —
    # the useful signal for "is this provider returning prices" — without
    # dumping the full station payload. Restrict to actual fuel-price keys so
    # metadata capabilities (name, brand, address, lat/lng, lastupdated) are not
    # reported as if they were fuels.
    fuels = {
        k: (isinstance(v, (int, float)))
        for k, v in data.items()
        if k in coordinator.provider_capabilities and k in FUEL_PRICE_KEYS
    }
    return {
        "provider_key": coordinator.provider_key,
        "provider_label": coordinator.provider_label,
        "country": coordinator.provider_country,
        "currency": coordinator.provider_currency,
        "capabilities": sorted(coordinator.provider_capabilities),
        "last_update_success": coordinator.last_update_success,
        "last_successful_fetch": (
            coordinator.last_successful_fetch.isoformat()
            if coordinator.last_successful_fetch
            else None
        ),
        "last_exception": (
            str(coordinator.last_exception) if coordinator.last_exception else None
        ),
        "is_stale": coordinator.is_stale,
        "has_data": coordinator.data is not None,
        "fuels_with_value": fuels,
    }


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a config entry."""
    diag: dict[str, Any] = {
        "entry": {
            "title": entry.title,
            "data": async_redact_data(dict(entry.data), _REDACT),
            "options": async_redact_data(dict(entry.options), _REDACT),
        },
    }
    coordinator = hass.data.get(DOMAIN, {}).get(entry.entry_id)
    if coordinator is not None:
        snapshot = _coordinator_snapshot(coordinator)
        # Belt-and-braces: last_exception is free text that async_redact_data
        # can't reach. Every keyed provider is hardened not to echo its key in a
        # ProviderError, but scrub any configured key value (options AND data)
        # out of the exception text anyway so a future provider that forgets
        # can't leak it via diagnostics.
        exc = snapshot.get("last_exception")
        if isinstance(exc, str):
            for key in (
                entry.options.get(CONF_API_KEY),
                entry.data.get(CONF_API_KEY),
            ):
                if key and key in exc:
                    exc = exc.replace(key, "***")
            snapshot["last_exception"] = exc
        diag["coordinator"] = snapshot
    else:
        # Dead/legacy (ie_fuelcompare) or not-yet-loaded entry: no coordinator.
        diag["coordinator"] = None
    return diag


async def async_get_device_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry, device: DeviceEntry
) -> dict[str, Any]:
    """Return redacted diagnostics for a single station device.

    A station maps 1:1 to its config entry, so this is the entry diagnostics
    plus the device's identifiers for cross-reference.
    """
    diag = await async_get_config_entry_diagnostics(hass, entry)
    diag["device"] = {
        "name": device.name_by_user or device.name,
        "identifiers": sorted(str(i) for i in device.identifiers),
    }
    return diag
