"""Tests for fuelcompare_ie diagnostics."""

from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock

from custom_components.fuelcompare_ie.const import (
    CONF_API_KEY,
    CONF_LATITUDE,
    CONF_LONGITUDE,
    CONF_PROVIDER,
    CONF_STATION_ID,
    DOMAIN,
)
from custom_components.fuelcompare_ie.coordinator import FuelCompareIECoordinator
from custom_components.fuelcompare_ie.diagnostics import (
    async_get_config_entry_diagnostics,
    async_get_device_diagnostics,
)


def _entry() -> MagicMock:
    e = MagicMock()
    e.entry_id = "abc"
    e.title = "Shell Dublin"
    e.data = {
        CONF_PROVIDER: "ie_fuelfinder",
        CONF_STATION_ID: "uuid-123",
        CONF_LATITUDE: 53.35,
        CONF_LONGITUDE: -6.26,
        CONF_API_KEY: "SECRET-TOKEN",
    }
    e.options = {CONF_API_KEY: "SECRET-TOKEN-2"}
    return e


def _coordinator(**over) -> MagicMock:
    c = MagicMock(spec=FuelCompareIECoordinator)
    c.provider_key = over.get("provider_key", "ie_fuelfinder")
    c.provider_label = "FuelFinder.ie"
    c.provider_country = "IE"
    c.provider_currency = "€"
    c.provider_capabilities = frozenset({"unleaded", "diesel", "name"})
    c.last_update_success = over.get("last_update_success", True)
    c.last_successful_fetch = over.get(
        "last_successful_fetch", datetime(2026, 12, 7, 9, 0, tzinfo=timezone.utc)
    )
    c.last_exception = over.get("last_exception", None)
    c.is_stale = over.get("is_stale", False)
    c.data = over.get("data", {"unleaded": 1.85, "diesel": None, "name": "Shell"})
    return c


def _hass(coordinator=None) -> MagicMock:
    h = MagicMock()
    h.data = {DOMAIN: {"abc": coordinator} if coordinator else {}}
    return h


# ── redaction ────────────────────────────────────────────────────────────────


async def test_api_key_and_coords_are_redacted() -> None:
    diag = await async_get_config_entry_diagnostics(_hass(_coordinator()), _entry())
    # api key never leaks (data + options), coords redacted
    dumped = str(diag)
    assert "SECRET-TOKEN" not in dumped
    assert "SECRET-TOKEN-2" not in dumped
    assert diag["entry"]["data"][CONF_API_KEY] != "SECRET-TOKEN"
    assert diag["entry"]["data"][CONF_LATITUDE] != 53.35
    # non-secret fields kept
    assert diag["entry"]["data"][CONF_PROVIDER] == "ie_fuelfinder"
    assert diag["entry"]["data"][CONF_STATION_ID] == "uuid-123"


# ── coordinator snapshot ───────────────────────────────────────────────────


async def test_coordinator_snapshot_reports_health_and_fuel_shape() -> None:
    diag = await async_get_config_entry_diagnostics(_hass(_coordinator()), _entry())
    c = diag["coordinator"]
    assert c["provider_key"] == "ie_fuelfinder"
    assert c["provider_label"] == "FuelFinder.ie"
    assert c["country"] == "IE"
    assert c["currency"] == "€"
    assert c["last_update_success"] is True
    assert c["last_successful_fetch"] == "2026-12-07T09:00:00+00:00"
    assert c["last_exception"] is None
    assert c["is_stale"] is False
    assert c["has_data"] is True
    # unleaded has a value, diesel is None → shape reflects that
    assert c["fuels_with_value"]["unleaded"] is True
    assert c["fuels_with_value"]["diesel"] is False
    # Non-fuel capability keys (e.g. "name") are NOT reported as fuels.
    assert "name" not in c["fuels_with_value"]


async def test_coordinator_snapshot_surfaces_last_exception() -> None:
    c = _coordinator(
        last_update_success=False,
        last_exception=RuntimeError("upstream 500"),
        is_stale=True,
        data=None,
    )
    diag = await async_get_config_entry_diagnostics(_hass(c), _entry())
    snap = diag["coordinator"]
    assert snap["last_exception"] == "upstream 500"
    assert snap["is_stale"] is True
    assert snap["has_data"] is False
    assert snap["fuels_with_value"] == {}


async def test_no_coordinator_dead_or_unloaded_entry() -> None:
    # dead/legacy entry: domain bucket has no coordinator
    diag = await async_get_config_entry_diagnostics(_hass(None), _entry())
    assert diag["coordinator"] is None
    # entry section still present + redacted
    assert "SECRET-TOKEN" not in str(diag)


# ── device diagnostics ─────────────────────────────────────────────────────


async def test_device_diagnostics_adds_device_block() -> None:
    device = MagicMock()
    device.name_by_user = None
    device.name = "Shell Dublin"
    device.identifiers = {(DOMAIN, "uuid-123")}
    diag = await async_get_device_diagnostics(_hass(_coordinator()), _entry(), device)
    assert diag["device"]["name"] == "Shell Dublin"
    assert diag["device"]["identifiers"] == [f"('{DOMAIN}', 'uuid-123')"]
    # still carries the entry + coordinator + redaction
    assert diag["coordinator"]["provider_key"] == "ie_fuelfinder"
    assert "SECRET-TOKEN" not in str(diag)


async def test_api_key_scrubbed_from_last_exception_text() -> None:
    """Belt-and-braces: if a provider ever leaked the key into its error text,
    diagnostics scrubs the configured key out of last_exception."""
    c = _coordinator(last_exception=RuntimeError("HTTP 500 for ...?code=SECRET-TOKEN"))
    diag = await async_get_config_entry_diagnostics(_hass(c), _entry())
    assert "SECRET-TOKEN" not in str(diag)
    assert "***" in diag["coordinator"]["last_exception"]
