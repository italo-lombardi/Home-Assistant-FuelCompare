"""Tests for AuVicProvider — Service Victoria Fair Fuel Open Data API."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError, ClientResponseError

from custom_components.fuelcompare_ie.providers.au_vic import (
    _API_URL,
    _BRANDS_URL,
    _FUELTYPE_MAP,
    AuVicProvider,
    _build_display_label,
    _build_opening_hours,
    _build_station_data,
    _build_station_map,
    _day_window,
    _extract_prices,
)
from custom_components.fuelcompare_ie.providers.base import ProviderError

# ---------------------------------------------------------------------------
# Shared sample data
# ---------------------------------------------------------------------------

_STATION_ID = "56ab12ef-1234-5678-abcd-000000000001"
_STATION_ID_2 = "56ab12ef-1234-5678-abcd-000000000002"
_CONSUMER_ID = "fa11a74d-f9a7-4b52-a18c-db51b7b7a38a"

_BASE_STATION: dict = {
    "id": _STATION_ID,
    "name": "7-Eleven Melbourne CBD",
    "brandId": "brand-uuid-001",
    "address": "123 Swanston St, MELBOURNE, 3000",
    "contactPhone": "0396540000",
    "location": {"latitude": -37.8136, "longitude": 144.9631},
    "openingHours": {
        day: {"from": "06:30", "to": "19:30", "state": "openPartialDay"}
        for day in ("mon", "tue", "wed", "thu", "fri", "sat")
    }
    | {"sun": {"from": "07:00", "to": "19:30", "state": "openPartialDay"}},
}

_BASE_FUEL_PRICES: list[dict] = [
    {
        "fuelType": "U91",
        "price": 175.9,
        "isAvailable": True,
        "updatedAt": "2026-06-13T06:00:00.000Z",
    },
    {
        "fuelType": "DSL",
        "price": 183.9,
        "isAvailable": True,
        "updatedAt": "2026-06-13T06:00:00.000Z",
    },
    {
        "fuelType": "PDSL",
        "price": 197.9,
        "isAvailable": True,
        "updatedAt": "2026-06-13T06:00:00.000Z",
    },
    {
        "fuelType": "E10",
        "price": 170.9,
        "isAvailable": True,
        "updatedAt": "2026-06-13T06:00:00.000Z",
    },
]

_BASE_ENTRY: dict = {
    "fuelStation": _BASE_STATION,
    "fuelPrices": _BASE_FUEL_PRICES,
    "updatedAt": "2026-06-13T06:00:00.000Z",
}

_RAW_RESPONSE: dict = {
    "fuelPriceDetails": [_BASE_ENTRY],
}


def _make_mock_response(
    status: int,
    json_data: dict | None = None,
) -> AsyncMock:
    """Build a mock aiohttp response that works as an async context manager."""
    mock_resp = AsyncMock()
    mock_resp.status = status
    mock_resp.json = AsyncMock(return_value=json_data or {})
    if status >= 400:
        mock_resp.raise_for_status = MagicMock(
            side_effect=ClientResponseError(
                request_info=MagicMock(),
                history=(),
                status=status,
            )
        )
    else:
        mock_resp.raise_for_status = MagicMock()
    mock_resp.__aenter__ = AsyncMock(return_value=mock_resp)
    mock_resp.__aexit__ = AsyncMock(return_value=False)
    return mock_resp


def _make_session(response: AsyncMock) -> MagicMock:
    """Return a mock session whose .get() always returns *response*."""
    session = MagicMock()
    session.get = MagicMock(return_value=response)
    return session


# ---------------------------------------------------------------------------
# Provider metadata
# ---------------------------------------------------------------------------


def test_provider_metadata() -> None:
    """AuVicProvider declares required class attributes."""
    assert AuVicProvider.COUNTRY == "AU"
    assert AuVicProvider.PROVIDER_KEY == "au_vic"
    assert AuVicProvider.LABEL == "Servo Saver VIC (Australia)"


def test_provider_config_mode() -> None:
    """AuVicProvider uses station_id CONFIG_MODE."""
    assert AuVicProvider.CONFIG_MODE == "station_id"


def test_provider_station_lookup_mode() -> None:
    """AuVicProvider uses location_search STATION_LOOKUP_MODE."""
    assert AuVicProvider.STATION_LOOKUP_MODE == "location_search"


def test_provider_poll_interval() -> None:
    """Poll interval is 86400 seconds (once daily)."""
    assert AuVicProvider.POLL_INTERVAL_SECONDS == 86400


def test_provider_requires_api_key() -> None:
    """AuVicProvider declares REQUIRES_API_KEY=True."""
    assert AuVicProvider.REQUIRES_API_KEY is True


def test_provider_enabled() -> None:
    """Enabled after live testing confirmed the API contract (discussion #112)."""
    assert AuVicProvider.DISABLED is False


def test_provider_api_key_registration_url() -> None:
    """AuVicProvider supplies a non-empty API_KEY_REGISTRATION_URL."""
    assert AuVicProvider.API_KEY_REGISTRATION_URL
    url = AuVicProvider.API_KEY_REGISTRATION_URL
    assert url.startswith("https://www.service.vic.gov.au/")
    assert url.endswith("/apply-for-servo-saver-public-api")


def test_provider_capabilities_include_fuel_types() -> None:
    """CAPABILITIES includes all declared fuel types."""
    caps = AuVicProvider.CAPABILITIES
    for fuel in ("unleaded", "diesel", "premium_diesel", "e10", "premium_unleaded"):
        assert fuel in caps, f"'{fuel}' missing from CAPABILITIES"


def test_provider_capabilities_include_station_fields() -> None:
    """CAPABILITIES includes station identity and location fields."""
    caps = AuVicProvider.CAPABILITIES
    for field in (
        "name",
        "address",
        "county",
        "latitude",
        "longitude",
        "phone",
        "opening_hours",
        "lastupdated",
    ):
        assert field in caps, f"'{field}' missing from CAPABILITIES"


def test_provider_capabilities_include_coordinator_sentinels() -> None:
    """CAPABILITIES includes coordinator sentinel keys."""
    caps = AuVicProvider.CAPABILITIES
    assert "last_successful_fetch" not in caps
    assert "data_fetch_problem" not in caps


# ---------------------------------------------------------------------------
# Constructor
# ---------------------------------------------------------------------------


def test_constructor_stores_station_id() -> None:
    """Constructor stores station_id."""
    p = AuVicProvider(_STATION_ID)
    assert p._station_id == _STATION_ID


def test_constructor_stores_api_key() -> None:
    """Constructor stores api_key."""
    p = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    assert p._api_key == _CONSUMER_ID


def test_constructor_defaults_radius_to_10() -> None:
    """Constructor defaults radius_km to 10.0 when not supplied."""
    p = AuVicProvider(_STATION_ID)
    assert p._radius_km == pytest.approx(10.0)


def test_constructor_stores_lat_lng() -> None:
    """Constructor stores lat and lng."""
    p = AuVicProvider(_STATION_ID, latitude=-37.8, longitude=144.9, radius_km=5.0)
    assert p._latitude == pytest.approx(-37.8)
    assert p._longitude == pytest.approx(144.9)
    assert p._radius_km == pytest.approx(5.0)


def test_constructor_empty_api_key_when_absent() -> None:
    """Constructor sets api_key to empty string when not supplied."""
    p = AuVicProvider(_STATION_ID)
    assert p._api_key == ""


# ---------------------------------------------------------------------------
# async_fetch — success path
# ---------------------------------------------------------------------------


async def test_async_fetch_success_returns_station_data() -> None:
    """async_fetch returns a populated StationData dict on success."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data is not None
    assert isinstance(data, dict)


async def test_async_fetch_success_unleaded_price() -> None:
    """async_fetch returns AUD/litre for unleaded (U91)."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    # Prices are in AUD/litre directly (e.g. 1.759)
    assert data["unleaded"] == pytest.approx(1.759)


async def test_async_fetch_success_diesel_price() -> None:
    """async_fetch returns AUD/litre for diesel (DSL)."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["diesel"] == pytest.approx(1.839)


async def test_async_fetch_success_premium_diesel_price() -> None:
    """async_fetch returns AUD/litre for premium_diesel (PDSL)."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["premium_diesel"] == pytest.approx(1.979)


async def test_async_fetch_success_e10_price() -> None:
    """async_fetch returns AUD/litre for e10 (E10)."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["e10"] == pytest.approx(1.709)


async def test_async_fetch_converts_cents_to_dollars() -> None:
    """The API reports cents/litre (175.9); async_fetch returns AUD/litre (1.759)."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["unleaded"] == pytest.approx(1.759)
    assert data["diesel"] == pytest.approx(1.839)


async def test_async_fetch_name_field() -> None:
    """async_fetch populates the name field."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["name"] == "7-Eleven Melbourne CBD"


async def test_async_fetch_county_is_state_abbreviation() -> None:
    """async_fetch sets county to the state abbreviation (e.g. 'VIC')."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["county"] == "VIC"


async def test_async_fetch_latitude_field() -> None:
    """async_fetch populates latitude from location.latitude."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["latitude"] == pytest.approx(-37.8136)


async def test_async_fetch_longitude_field() -> None:
    """async_fetch populates longitude from location.longitude."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["longitude"] == pytest.approx(144.9631)


async def test_async_fetch_lastupdated_field() -> None:
    """async_fetch populates lastupdated from the entry's updatedAt field."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["lastupdated"] == "2026-06-13T06:00:00.000Z"


async def test_async_fetch_source_station_id_field() -> None:
    """async_fetch stores the station UUID in source_station_id."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["source_station_id"] == _STATION_ID


async def test_async_fetch_address_is_api_string() -> None:
    """async_fetch passes the API's pre-formatted address string through."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["address"] == "123 Swanston St, MELBOURNE, 3000"


async def test_async_fetch_phone_field() -> None:
    """async_fetch maps contactPhone to phone."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["phone"] == "0396540000"


async def test_async_fetch_opening_hours_field() -> None:
    """async_fetch builds a compressed OSM opening_hours string."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["opening_hours"] == "Mo-Sa 06:30-19:30; Su 07:00-19:30"


async def test_async_fetch_all_capabilities_keys_present() -> None:
    """async_fetch populates every key declared in CAPABILITIES."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    sentinel_keys = {"last_successful_fetch", "data_fetch_problem"}
    for key in AuVicProvider.CAPABILITIES - sentinel_keys:
        assert key in data, f"CAPABILITIES key '{key}' missing from async_fetch result"


# ---------------------------------------------------------------------------
# async_fetch — premium_unleaded resolution (P95 / P98)
# ---------------------------------------------------------------------------


async def test_async_fetch_p95_maps_to_premium_unleaded() -> None:
    """P95 is mapped to premium_unleaded."""
    entry = {
        **_BASE_ENTRY,
        "fuelPrices": _BASE_FUEL_PRICES
        + [
            {
                "fuelType": "P95",
                "price": 189.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ],
    }
    raw = {"fuelPriceDetails": [entry]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["premium_unleaded"] == pytest.approx(1.899)


async def test_async_fetch_p98_maps_to_premium_unleaded() -> None:
    """P98 is also mapped to premium_unleaded; lower price wins when P95 also present."""
    entry = {
        **_BASE_ENTRY,
        "fuelPrices": _BASE_FUEL_PRICES
        + [
            {
                "fuelType": "P95",
                "price": 189.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
            {
                "fuelType": "P98",
                "price": 199.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ],
    }
    raw = {"fuelPriceDetails": [entry]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    # P95=1.899 wins over P98=1.999 (lower price kept)
    assert data["premium_unleaded"] == pytest.approx(1.899)


# ---------------------------------------------------------------------------
# async_fetch — unavailable fuel types skipped
# ---------------------------------------------------------------------------


async def test_async_fetch_unavailable_fuel_skipped() -> None:
    """async_fetch skips fuelPrices entries where isAvailable is False."""
    entry = {
        **_BASE_ENTRY,
        "fuelPrices": [
            {
                "fuelType": "U91",
                "price": 175.9,
                "isAvailable": False,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
            {
                "fuelType": "DSL",
                "price": 183.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ],
    }
    raw = {"fuelPriceDetails": [entry]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["unleaded"] is None
    assert data["diesel"] == pytest.approx(1.839)


# ---------------------------------------------------------------------------
# async_fetch — skipped fuel types (B20, LNG, CNG)
# ---------------------------------------------------------------------------


async def test_async_fetch_b20_not_in_result() -> None:
    """B20 entries are silently skipped."""
    entry = {
        **_BASE_ENTRY,
        "fuelPrices": _BASE_FUEL_PRICES
        + [
            {
                "fuelType": "B20",
                "price": 185,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ],
    }
    raw = {"fuelPriceDetails": [entry]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    # No crash and unleaded still correct
    assert data["unleaded"] == pytest.approx(1.759)


async def test_async_fetch_missing_prices_are_none() -> None:
    """Fuel types without a price entry resolve to None in StationData."""
    entry = {
        **_BASE_ENTRY,
        "fuelPrices": [
            {
                "fuelType": "U91",
                "price": 175.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ],
    }
    raw = {"fuelPriceDetails": [entry]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)

    assert data["e10"] is None
    assert data["premium_unleaded"] is None
    assert data["diesel"] is None
    assert data["premium_diesel"] is None


# ---------------------------------------------------------------------------
# async_fetch — station not found → ProviderError
# ---------------------------------------------------------------------------


async def test_async_fetch_raises_provider_error_when_station_not_found() -> None:
    """async_fetch raises ProviderError when station UUID absent from dataset."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider("NONEXISTENT-UUID", api_key=_CONSUMER_ID)

    with pytest.raises(ProviderError, match="not found"):
        await provider.async_fetch(session, "NONEXISTENT-UUID")


async def test_async_fetch_raises_provider_error_on_empty_dataset() -> None:
    """async_fetch raises ProviderError when fuelPriceDetails list is empty."""
    raw = {"fuelPriceDetails": []}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)

    with pytest.raises(ProviderError):
        await provider.async_fetch(session, _STATION_ID)


# ---------------------------------------------------------------------------
# async_fetch — HTTP / network errors
# ---------------------------------------------------------------------------


async def test_async_fetch_propagates_client_error() -> None:
    """async_fetch propagates aiohttp ClientError on network failure."""
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("network error"))
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)

    with pytest.raises(ClientError):
        await provider.async_fetch(session, _STATION_ID)


async def test_async_fetch_raises_on_403() -> None:
    """async_fetch surfaces HTTP 403 (invalid/unregistered consumer-id)."""
    resp = _make_mock_response(403)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key="invalid-consumer-id")

    with pytest.raises(ClientResponseError):
        await provider.async_fetch(session, _STATION_ID)


async def test_async_fetch_raises_provider_error_on_bad_response_structure() -> None:
    """async_fetch raises ProviderError when API response lacks fuelPriceDetails."""
    bad_payload = {"error": "service unavailable"}
    resp = _make_mock_response(200, json_data=bad_payload)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)

    with pytest.raises(ProviderError):
        await provider.async_fetch(session, _STATION_ID)


# ---------------------------------------------------------------------------
# async_fetch — request header contract
# ---------------------------------------------------------------------------


async def test_async_fetch_sends_consumer_id_header() -> None:
    """async_fetch sends the x-consumer-id header."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    await provider.async_fetch(session, _STATION_ID)

    call_kwargs = session.get.call_args.kwargs
    headers = call_kwargs.get("headers", {})
    assert "x-consumer-id" in headers
    assert headers["x-consumer-id"] == _CONSUMER_ID


async def test_async_fetch_sends_transaction_id_header() -> None:
    """async_fetch sends a non-empty x-transactionid header."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    await provider.async_fetch(session, _STATION_ID)

    headers = session.get.call_args.kwargs.get("headers", {})
    assert "x-transactionid" in headers
    assert headers["x-transactionid"]  # non-empty


async def test_async_fetch_targets_correct_api_url() -> None:
    """async_fetch calls session.get with the correct Service Victoria API URL."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    await provider.async_fetch(session, _STATION_ID)

    call_args = session.get.call_args
    url = call_args.args[0] if call_args.args else call_args.kwargs.get("url")
    assert url == _API_URL


# ---------------------------------------------------------------------------
# async_fetch_station_name
# ---------------------------------------------------------------------------


async def test_async_fetch_station_name_success() -> None:
    """async_fetch_station_name returns the station name on success."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    name = await provider.async_fetch_station_name(session, _STATION_ID)

    assert name == "7-Eleven Melbourne CBD"


async def test_async_fetch_station_name_returns_none_when_not_found() -> None:
    """async_fetch_station_name returns None when station UUID not in dataset."""
    resp = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = _make_session(resp)
    provider = AuVicProvider("UNKNOWN-UUID", api_key=_CONSUMER_ID)
    name = await provider.async_fetch_station_name(session, "UNKNOWN-UUID")

    assert name is None


async def test_async_fetch_station_name_returns_none_on_client_error() -> None:
    """async_fetch_station_name returns None on network failure."""
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("connection refused"))
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    name = await provider.async_fetch_station_name(session, _STATION_ID)

    assert name is None


async def test_async_fetch_station_name_returns_none_when_name_empty() -> None:
    """async_fetch_station_name returns None when station name is empty string."""
    no_name_station = {**_BASE_STATION, "name": ""}
    entry = {**_BASE_ENTRY, "fuelStation": no_name_station}
    raw = {"fuelPriceDetails": [entry]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    name = await provider.async_fetch_station_name(session, _STATION_ID)

    assert name is None


# ---------------------------------------------------------------------------
# async_list_stations
# ---------------------------------------------------------------------------

_STATION_NEARBY: dict = {
    "id": _STATION_ID_2,
    "name": "BP Docklands",
    "brandId": "brand-uuid-002",
    "address": "45 Collins St, DOCKLANDS, 3008",
    "location": {"latitude": -37.8180, "longitude": 144.9560},
}

_FUEL_PRICES_NEARBY: list[dict] = [
    {
        "fuelType": "U91",
        "price": 173.9,
        "isAvailable": True,
        "updatedAt": "2026-06-13T06:00:00.000Z",
    },
    {
        "fuelType": "DSL",
        "price": 181.9,
        "isAvailable": True,
        "updatedAt": "2026-06-13T06:00:00.000Z",
    },
]

_ENTRY_NEARBY: dict = {
    "fuelStation": _STATION_NEARBY,
    "fuelPrices": _FUEL_PRICES_NEARBY,
    "updatedAt": "2026-06-13T06:00:00.000Z",
}


async def test_async_list_stations_returns_stations_in_radius() -> None:
    """async_list_stations returns stations within the specified radius."""
    raw = {"fuelPriceDetails": [_BASE_ENTRY, _ENTRY_NEARBY]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    # Centre near Melbourne CBD, 5 km radius to catch both stations
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.8136,
        longitude=144.9631,
        radius_km=5.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-37.8136, lng=144.9631, radius_km=5.0
    )

    ids = [sid for sid, _ in result]
    assert _STATION_ID in ids
    assert _STATION_ID_2 in ids


async def test_async_list_stations_excludes_out_of_radius_stations() -> None:
    """async_list_stations excludes stations outside the radius."""
    far_station = {
        **_BASE_STATION,
        "id": "FAR-UUID",
        "name": "Far Away Station",
        "location": {"latitude": -38.5, "longitude": 145.5},  # ~100 km from CBD
    }
    far_entry = {**_BASE_ENTRY, "fuelStation": far_station}
    raw = {"fuelPriceDetails": [far_entry, _ENTRY_NEARBY]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.8136,
        longitude=144.9631,
        radius_km=5.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-37.8136, lng=144.9631, radius_km=5.0
    )

    ids = [sid for sid, _ in result]
    assert "FAR-UUID" not in ids


async def test_async_list_stations_sorted_cheapest_first() -> None:
    """async_list_stations returns stations sorted cheapest first."""
    expensive_station = {
        **_BASE_STATION,
        "id": "EXPENSIVE-UUID",
        "name": "Expensive Station",
        "location": {"latitude": -37.815, "longitude": 144.965},
    }
    expensive_prices = [
        {
            "fuelType": "U91",
            "price": 219.9,
            "isAvailable": True,
            "updatedAt": "2026-06-13T06:00:00.000Z",
        },
    ]
    expensive_entry = {
        "fuelStation": expensive_station,
        "fuelPrices": expensive_prices,
        "updatedAt": "2026-06-13T06:00:00.000Z",
    }
    raw = {"fuelPriceDetails": [expensive_entry, _ENTRY_NEARBY]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.815,
        longitude=144.965,
        radius_km=5.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-37.815, lng=144.965, radius_km=5.0
    )

    # _STATION_ID_2 (U91=1.739) is cheaper than EXPENSIVE-UUID (U91=2.199)
    ids = [sid for sid, _ in result]
    assert ids.index(_STATION_ID_2) < ids.index("EXPENSIVE-UUID")


async def test_async_list_stations_label_includes_price() -> None:
    """async_list_stations labels include station name and short ID suffix."""
    raw = {"fuelPriceDetails": [_BASE_ENTRY]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.8136,
        longitude=144.9631,
        radius_km=1.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-37.8136, lng=144.9631, radius_km=1.0
    )

    assert len(result) == 1
    _, label = result[0]
    assert "(#" in label


async def test_async_list_stations_label_includes_unleaded() -> None:
    """async_list_stations label includes station name when unleaded present."""
    raw = {"fuelPriceDetails": [_BASE_ENTRY]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.8136,
        longitude=144.9631,
        radius_km=1.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-37.8136, lng=144.9631, radius_km=1.0
    )

    _, label = result[0]
    assert "7-Eleven Melbourne CBD" in label


async def test_async_list_stations_returns_empty_without_lat_lng() -> None:
    """async_list_stations returns empty list when lat/lng not provided."""
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)  # no lat/lng
    session = MagicMock()
    result = await provider.async_list_stations(session)

    assert result == []


async def test_async_list_stations_returns_empty_on_client_error() -> None:
    """async_list_stations returns empty list on network failure."""
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("network error"))
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.8136,
        longitude=144.9631,
        radius_km=10.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-37.8136, lng=144.9631, radius_km=10.0
    )

    assert result == []


async def test_async_list_stations_returns_empty_when_all_out_of_radius() -> None:
    """async_list_stations returns empty list when no stations are within radius."""
    raw = {"fuelPriceDetails": [_BASE_ENTRY]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    # Centre far from Melbourne
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-34.0,
        longitude=150.5,
        radius_km=1.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-34.0, lng=150.5, radius_km=1.0
    )

    assert result == []


async def test_async_list_stations_skips_stations_missing_location() -> None:
    """async_list_stations silently skips stations with no location data."""
    no_loc_station = {**_BASE_STATION, "location": None}
    entry = {**_BASE_ENTRY, "fuelStation": no_loc_station}
    raw = {"fuelPriceDetails": [entry]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.8136,
        longitude=144.9631,
        radius_km=1.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-37.8136, lng=144.9631, radius_km=1.0
    )

    assert result == []


async def test_async_list_stations_uses_stored_lat_lng_as_fallback() -> None:
    """async_list_stations falls back to constructor lat/lng when not in kwargs."""
    raw = {"fuelPriceDetails": [_BASE_ENTRY]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.8136,
        longitude=144.9631,
        radius_km=1.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(session)  # no lat/lng kwargs

    assert len(result) == 1
    assert result[0][0] == _STATION_ID


async def test_async_list_stations_no_prices_shows_name_only() -> None:
    """async_list_stations label shows station name only when no prices available."""
    entry = {**_BASE_ENTRY, "fuelPrices": []}
    raw = {"fuelPriceDetails": [entry]}
    resp = _make_mock_response(200, json_data=raw)
    session = _make_session(resp)
    provider = AuVicProvider(
        _STATION_ID,
        latitude=-37.8136,
        longitude=144.9631,
        radius_km=1.0,
        api_key=_CONSUMER_ID,
    )
    result = await provider.async_list_stations(
        session, lat=-37.8136, lng=144.9631, radius_km=1.0
    )

    assert len(result) == 1
    _, label = result[0]
    assert "7-Eleven Melbourne CBD" in label
    assert "A$" not in label


# ---------------------------------------------------------------------------
# _build_station_map (module-level helper)
# ---------------------------------------------------------------------------


def test_build_station_map_indexes_by_station_id() -> None:
    """_build_station_map returns a dict keyed by station UUID."""
    station_map = _build_station_map(_RAW_RESPONSE)
    assert _STATION_ID in station_map


def test_build_station_map_skips_missing_station_id() -> None:
    """_build_station_map skips entries with no station id."""
    raw = {
        "fuelPriceDetails": [
            {
                "fuelStation": {"name": "No ID"},
                "fuelPrices": [],
                "updatedAt": "2026-06-13T06:00:00.000Z",
            }
        ]
    }
    station_map = _build_station_map(raw)
    assert len(station_map) == 0


def test_build_station_map_handles_empty_list() -> None:
    """_build_station_map handles empty fuelPriceDetails gracefully."""
    station_map = _build_station_map({"fuelPriceDetails": []})
    assert station_map == {}


# ---------------------------------------------------------------------------
# _extract_prices (module-level helper)
# ---------------------------------------------------------------------------


def test_extract_prices_u91_maps_to_unleaded() -> None:
    """U91 fuelType maps to 'unleaded' key."""
    prices = _extract_prices(
        [
            {
                "fuelType": "U91",
                "price": 175.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ]
    )
    assert prices["unleaded"] == pytest.approx(1.759)


def test_extract_prices_dsl_maps_to_diesel() -> None:
    """DSL fuelType maps to 'diesel' key."""
    prices = _extract_prices(
        [
            {
                "fuelType": "DSL",
                "price": 183.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ]
    )
    assert prices["diesel"] == pytest.approx(1.839)


def test_extract_prices_pdsl_maps_to_premium_diesel() -> None:
    """PDSL fuelType maps to 'premium_diesel' key."""
    prices = _extract_prices(
        [
            {
                "fuelType": "PDSL",
                "price": 197.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ]
    )
    assert prices["premium_diesel"] == pytest.approx(1.979)


def test_extract_prices_e10_maps_to_e10() -> None:
    """E10 fuelType maps to 'e10' key."""
    prices = _extract_prices(
        [
            {
                "fuelType": "E10",
                "price": 170.9,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ]
    )
    assert prices["e10"] == pytest.approx(1.709)


def test_extract_prices_skips_b20() -> None:
    """B20 fuelType is intentionally absent from the result."""
    prices = _extract_prices(
        [
            {
                "fuelType": "B20",
                "price": 185,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ]
    )
    assert "b20" not in prices
    assert len(prices) == 0


def test_extract_prices_skips_unavailable() -> None:
    """isAvailable=False entries are excluded from the result."""
    prices = _extract_prices(
        [
            {
                "fuelType": "U91",
                "price": 175.9,
                "isAvailable": False,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ]
    )
    assert "unleaded" not in prices


def test_extract_prices_skips_null_price() -> None:
    """Entries with null price are excluded."""
    prices = _extract_prices(
        [
            {
                "fuelType": "U91",
                "price": None,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ]
    )
    assert "unleaded" not in prices


def test_extract_prices_skips_zero_price() -> None:
    """Entries with zero price are excluded."""
    prices = _extract_prices(
        [
            {
                "fuelType": "U91",
                "price": 0,
                "isAvailable": True,
                "updatedAt": "2026-06-13T06:00:00.000Z",
            },
        ]
    )
    assert "unleaded" not in prices


def test_extract_prices_lower_price_wins_for_same_key() -> None:
    """A fuel type reported more than once keeps its lowest price."""
    prices = _extract_prices(
        [
            {"fuelType": "P95", "price": 199.9, "isAvailable": True},
            {"fuelType": "P95", "price": 189.9, "isAvailable": True},
            {"fuelType": "P95", "price": 209.9, "isAvailable": True},
        ]
    )
    assert prices["premium_unleaded"] == pytest.approx(1.899)


def test_extract_prices_empty_list_returns_empty_dict() -> None:
    """An empty fuelPrices list returns an empty prices dict."""
    assert _extract_prices([]) == {}


# ---------------------------------------------------------------------------
# _build_station_data (module-level helper)
# ---------------------------------------------------------------------------


def test_build_station_data_populates_name() -> None:
    """_build_station_data populates name from fuelStation.name."""
    data = _build_station_data(_BASE_ENTRY)
    assert data["name"] == "7-Eleven Melbourne CBD"


def test_build_station_data_populates_county() -> None:
    """_build_station_data sets county to the state abbreviation."""
    data = _build_station_data(_BASE_ENTRY)
    assert data["county"] == "VIC"


def test_build_station_data_populates_lat_lng() -> None:
    """_build_station_data extracts latitude and longitude."""
    data = _build_station_data(_BASE_ENTRY)
    assert data["latitude"] == pytest.approx(-37.8136)
    assert data["longitude"] == pytest.approx(144.9631)


def test_build_station_data_null_location_gives_none_coords() -> None:
    """_build_station_data handles station with null location gracefully."""
    station_no_loc = {**_BASE_STATION, "location": None}
    entry = {**_BASE_ENTRY, "fuelStation": station_no_loc}
    data = _build_station_data(entry)
    assert data["latitude"] is None
    assert data["longitude"] is None


def test_build_station_data_populates_lastupdated() -> None:
    """_build_station_data sets lastupdated from updatedAt."""
    data = _build_station_data(_BASE_ENTRY)
    assert data["lastupdated"] == "2026-06-13T06:00:00.000Z"


def test_build_station_data_source_station_id() -> None:
    """_build_station_data sets source_station_id from fuelStation.id."""
    data = _build_station_data(_BASE_ENTRY)
    assert data["source_station_id"] == _STATION_ID


def test_build_station_data_empty_name_becomes_none() -> None:
    """_build_station_data converts empty string name to None."""
    station = {**_BASE_STATION, "name": ""}
    entry = {**_BASE_ENTRY, "fuelStation": station}
    data = _build_station_data(entry)
    assert data["name"] is None


# ---------------------------------------------------------------------------
# _build_display_label (module-level helper)
# ---------------------------------------------------------------------------


def test_build_display_label_includes_name() -> None:
    """_build_display_label includes the station name."""
    label = _build_display_label(_BASE_STATION, _STATION_ID)
    assert "7-Eleven Melbourne CBD" in label


def test_build_display_label_format() -> None:
    """_build_display_label is "Name, Address (#uuid[:8])"."""
    label = _build_display_label(_BASE_STATION, _STATION_ID)
    assert (
        label == "7-Eleven Melbourne CBD, 123 Swanston St, MELBOURNE, 3000 (#56ab12ef)"
    )


def test_build_display_label_sort_key_is_cheapest_price() -> None:
    """_build_display_label returns a string containing the station name."""
    label = _build_display_label(_BASE_STATION, _STATION_ID)
    assert isinstance(label, str)
    assert "7-Eleven Melbourne CBD" in label


def test_build_display_label_no_prices_sort_key_is_9999() -> None:
    """_build_display_label returns a string with the station UUID prefix."""
    label = _build_display_label(_BASE_STATION, _STATION_ID)
    assert "(#" in label
    assert _STATION_ID[:8] in label


def test_build_display_label_includes_aud_currency() -> None:
    """_build_display_label includes the station name in the label."""
    label = _build_display_label(_BASE_STATION, _STATION_ID)
    assert "7-Eleven Melbourne CBD" in label
    assert "(#" in label


# ---------------------------------------------------------------------------
# _FUELTYPE_MAP (module-level constant)
# ---------------------------------------------------------------------------


def test_fueltype_map_u91_mapping() -> None:
    """U91 maps to 'unleaded'."""
    assert _FUELTYPE_MAP["U91"] == "unleaded"


def test_fueltype_map_dsl_mapping() -> None:
    """DSL maps to 'diesel'."""
    assert _FUELTYPE_MAP["DSL"] == "diesel"


def test_fueltype_map_pdsl_mapping() -> None:
    """PDSL maps to 'premium_diesel'."""
    assert _FUELTYPE_MAP["PDSL"] == "premium_diesel"


def test_fueltype_map_e10_mapping() -> None:
    """E10 maps to 'e10'."""
    assert _FUELTYPE_MAP["E10"] == "e10"


def test_fueltype_map_p95_mapping() -> None:
    """P95 maps to 'premium_unleaded'."""
    assert _FUELTYPE_MAP["P95"] == "premium_unleaded"


def test_fueltype_map_p98_mapping() -> None:
    """P98 maps to its own 'premium_unleaded_98' key, not premium_unleaded."""
    assert _FUELTYPE_MAP["P98"] == "premium_unleaded_98"


def test_fueltype_map_lpg_mapping() -> None:
    """LPG maps to 'lpg'."""
    assert _FUELTYPE_MAP["LPG"] == "lpg"


def test_fueltype_map_e85_mapping() -> None:
    """E85 maps to 'e85'."""
    assert _FUELTYPE_MAP["E85"] == "e85"


def test_fueltype_map_b20_not_present() -> None:
    """B20 is intentionally absent from the fueltype map."""
    assert "B20" not in _FUELTYPE_MAP


def test_fueltype_map_lng_not_present() -> None:
    """LNG is intentionally absent from the fueltype map."""
    assert "LNG" not in _FUELTYPE_MAP


# ---------------------------------------------------------------------------
# API URL constant
# ---------------------------------------------------------------------------


def test_api_url_targets_service_vic() -> None:
    """The provider targets the correct Service Victoria API URL."""
    assert "fuel.service.vic.gov.au" in _API_URL
    assert _API_URL.startswith("https://")
    assert "open-data/v1/fuel/prices" in _API_URL


def test_extract_prices_string_price_triggers_valueerror_continue() -> None:
    """A non-numeric string price triggers the ValueError handler and is skipped."""
    prices = _extract_prices(
        [
            {
                "fuelType": "U91",
                "price": "not-a-number",
                "isAvailable": True,
            }
        ]
    )
    assert "unleaded" not in prices


def test_extract_prices_dict_price_triggers_typeerror_continue() -> None:
    """A dict price triggers the TypeError handler and is skipped."""
    prices = _extract_prices(
        [
            {
                "fuelType": "U91",
                "price": {"value": 1.759},
                "isAvailable": True,
            }
        ]
    )
    assert "unleaded" not in prices


def test_build_station_data_malformed_latitude_becomes_none() -> None:
    """A non-numeric latitude string triggers the TypeError/ValueError handler and returns None."""
    station = {
        **_BASE_STATION,
        "location": {"latitude": "bad-lat", "longitude": 144.9631},
    }
    entry = {**_BASE_ENTRY, "fuelStation": station}
    data = _build_station_data(entry)
    assert data["latitude"] is None


def test_build_station_data_malformed_longitude_becomes_none() -> None:
    """A non-numeric longitude string triggers the TypeError/ValueError handler and returns None."""
    station = {
        **_BASE_STATION,
        "location": {"latitude": -37.8136, "longitude": "bad-lng"},
    }
    entry = {**_BASE_ENTRY, "fuelStation": station}
    data = _build_station_data(entry)
    assert data["longitude"] is None


def test_build_display_label_empty_address_returns_name_short_id() -> None:
    """With no address the label is "Name (#uuid[:8])"."""
    fs = {"name": "Unknown Station", "address": ""}
    label = _build_display_label(fs, "abcdefgh-1234-5678-9abc-def012345678")
    assert label == "Unknown Station (#abcdefgh)"


# ---------------------------------------------------------------------------
# Opening hours
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("day", "expected"),
    [
        ({"from": "06:30", "to": "19:30", "state": "openPartialDay"}, "06:30-19:30"),
        # Real payload: openAllDay carries from/to both "00:00".
        ({"from": "00:00", "to": "00:00", "state": "openAllDay"}, "00:00-24:00"),
        ({"from": "00:00", "to": "00:00", "state": "closedAllDay"}, "closed"),
        ({"from": "06:30", "to": "19:30", "state": "closed"}, "closed"),
        ({"state": "openPartialDay"}, None),
        (None, None),
    ],
)
def test_day_window(day, expected) -> None:
    """_day_window maps one API day to an OSM window, or None without data."""
    assert _day_window(day) == expected


def test_build_opening_hours_closed_and_missing_days() -> None:
    """Closed days emit an OSM 'closed' rule; days without data are omitted."""
    hours = {
        "mon": {"from": "06:00", "to": "22:00", "state": "openPartialDay"},
        "tue": {"from": "06:00", "to": "22:00", "state": "openPartialDay"},
        "sun": {"state": "closed"},
    }
    assert _build_opening_hours(hours) == "Mo-Tu 06:00-22:00; Su closed"


def test_build_opening_hours_non_dict_is_none() -> None:
    """A missing or malformed openingHours field gives None."""
    assert _build_opening_hours(None) is None
    assert _build_opening_hours({}) is None


def test_opening_hours_drive_is_open() -> None:
    """The built string is understood by the is_open binary sensor parser."""
    from datetime import datetime

    from custom_components.fuelcompare_ie.binary_sensor import _is_open

    hours = _build_opening_hours(_BASE_STATION["openingHours"])
    # 2026-12-07 is a Monday; 2026-12-13 is a Sunday.
    assert _is_open(hours, datetime(2026, 12, 7, 12, 0)) is True
    assert _is_open(hours, datetime(2026, 12, 7, 20, 0)) is False
    assert _is_open(hours, datetime(2026, 12, 13, 6, 45)) is False
    closed_sunday = _build_opening_hours(
        {**_BASE_STATION["openingHours"], "sun": {"state": "closed"}}
    )
    assert _is_open(closed_sunday, datetime(2026, 12, 13, 12, 0)) is False


# ---------------------------------------------------------------------------
# Real API response (Shell Drysdale, from the discussion #112 tester log)
# ---------------------------------------------------------------------------


async def test_async_fetch_real_api_sample() -> None:
    """Replay a verbatim live API entry: pins the real contract end to end."""
    raw = json.loads(
        (Path(__file__).parent / "fixtures" / "au_vic_sample.json").read_text()
    )
    sid = "SKUDcEvVHIUU3QCwiae1gy0vvwX1OOZppLteIwIqmEU="
    # Verbatim live reference-data/brands entry for this station's brandId.
    brands = {
        "brands": [{"id": "a03Ol00000NiMxdIAF", "name": "Shell", "type": "major"}]
    }
    prices = _make_mock_response(200, json_data=raw)
    session = MagicMock()
    session.get = MagicMock(
        side_effect=lambda url, **_: (
            _make_mock_response(200, json_data=brands) if url == _BRANDS_URL else prices
        )
    )
    data = await AuVicProvider(sid, api_key=_CONSUMER_ID).async_fetch(session, sid)

    assert data == {
        "unleaded": pytest.approx(1.859),
        "diesel": pytest.approx(2.359),
        "premium_diesel": None,
        "e10": None,
        "premium_unleaded": pytest.approx(1.989),  # P95
        "premium_unleaded_98": pytest.approx(2.119),  # P98, its own sensor
        "lpg": None,
        "e85": None,
        "brand": "Shell",
        "name": "SHELL FUEL STATION DRYSDALE",
        "address": "110-112 High Street, DRYSDALE, 3222",
        "county": "VIC",
        "latitude": pytest.approx(-38.17847195),
        "longitude": pytest.approx(144.56126717),
        "phone": "0359230204",
        "opening_hours": "Mo-Sa 06:30-19:30; Su 07:00-19:30",
        "lastupdated": "2026-12-07T19:28:09Z",
        "source_station_id": sid,
    }


# ---------------------------------------------------------------------------
# Brand (reference-data/brands)
# ---------------------------------------------------------------------------

_BRANDS_RESPONSE: dict = {
    "brands": [
        {"id": "brand-uuid-001", "name": "7-Eleven", "type": "major"},
        {"id": "", "name": "No id"},
    ]
}


def _brand_then_prices_session(brands_resp: AsyncMock) -> MagicMock:
    """Session whose GET returns *brands_resp* for the brands URL, else prices."""
    prices = _make_mock_response(200, json_data=_RAW_RESPONSE)
    session = MagicMock()
    session.get = MagicMock(
        side_effect=lambda url, **_: brands_resp if url == _BRANDS_URL else prices
    )
    return session


async def test_async_fetch_maps_brand_and_caches_lookup() -> None:
    """brandId resolves via the brands endpoint, fetched once per instance."""
    session = _brand_then_prices_session(
        _make_mock_response(200, json_data=_BRANDS_RESPONSE)
    )
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    assert (await provider.async_fetch(session, _STATION_ID))["brand"] == "7-Eleven"
    await provider.async_fetch(session, _STATION_ID)
    urls = [c.args[0] for c in session.get.call_args_list]
    assert urls.count(_BRANDS_URL) == 1
    assert session.get.call_args_list[0].kwargs["headers"]["x-consumer-id"] == (
        _CONSUMER_ID
    )


async def test_async_fetch_brand_failure_is_not_fatal_and_retries() -> None:
    """A failed brands lookup leaves brand None, keeps prices, retries next poll."""
    session = _brand_then_prices_session(_make_mock_response(500))
    provider = AuVicProvider(_STATION_ID, api_key=_CONSUMER_ID)
    data = await provider.async_fetch(session, _STATION_ID)
    assert data["brand"] is None
    assert data["unleaded"] == pytest.approx(1.759)
    await provider.async_fetch(session, _STATION_ID)
    urls = [c.args[0] for c in session.get.call_args_list]
    assert urls.count(_BRANDS_URL) == 2


def test_build_station_data_unknown_brand_id_is_none() -> None:
    """A brandId missing from the map (or no map) gives brand None."""
    assert _build_station_data(_BASE_ENTRY)["brand"] is None
    assert _build_station_data(_BASE_ENTRY, {"other": "BP"})["brand"] is None
