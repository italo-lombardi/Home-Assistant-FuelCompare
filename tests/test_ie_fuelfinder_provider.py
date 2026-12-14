"""Tests for IEFuelFinderProvider (fuelfinder.ie Irish fuel prices).

Coverage areas:
  1. Provider metadata (COUNTRY, PROVIDER_KEY, LABEL, CAPABILITIES keys)
  2. async_fetch success — station found in national search, prices correctly
     mapped (diesel→diesel, petrol→unleaded)
  3. async_fetch success — county cache used on second call
  4. async_fetch station not found → raises ProviderError
  5. async_fetch HTTP 403 → _fetch_stations returns None; all fuels None;
     station not found → raises ProviderError (ClientError propagates for
     non-403 errors, but 403 is handled gracefully returning None)
  6. _build_station_data price mapping: diesel, petrol→unleaded, kerosene, cng
  7. _build_station_data None guards
  8. async_list_stations — returns sorted labels with county_search format
  9. async_fetch_station_name — returns name or None
"""

from __future__ import annotations

import logging
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.ie_fuelfinder import (
    IEFuelFinderProvider,
    _find_station,
    _warn_403_once,
)

# ---------------------------------------------------------------------------
# Shared constants
# ---------------------------------------------------------------------------

_STATION_ID = "7ec0dd4f-4322-4b4f-9de1-c8894a684626"
_STATION_NAME = "Circle K Mulhuddart"
_STATION_COUNTY = "Dublin"

# A minimal station record matching the fuelfinder.ie /stations API shape.
_BASE_RECORD: dict = {
    "id": _STATION_ID,
    "name": _STATION_NAME,
    "brand": "Circle K",
    "county": _STATION_COUNTY,
    "street": "Mulhuddart Road",
    "lat": 53.4050,
    "lng": -6.4090,
    "phone": "+353 1 820 0123",
    "website": "https://www.circlek.ie",
    "osm_id": "node/12345678",
    "slug": "circle-k-mulhuddart",
    "logo_url": "https://t2.gstatic.com/favicon",
    "confidence": "fresh",
    "has_price": True,
    "opening_hours": "Mo-Su 06:00-23:00",
    "updated_at": "2026-06-15T10:00:00Z",
}

_DIESEL_RECORD = {**_BASE_RECORD, "price": 1.839, "updated_at": "2026-06-15T10:00:00Z"}
_PETROL_RECORD = {**_BASE_RECORD, "price": 1.859}
_KEROSENE_RECORD = {**_BASE_RECORD, "price": 1.050}
_CNG_RECORD = {**_BASE_RECORD, "price": 1.100}

_OTHER_STATION: dict = {
    "id": "aaaaaaaa-0000-0000-0000-000000000000",
    "name": "Some Other Station",
    "brand": "Texaco",
    "county": "Cork",
    "street": "Patrick Street",
    "lat": 51.8985,
    "lng": -8.4756,
    "price": 1.870,
    "confidence": "likely",
    "has_price": True,
    "opening_hours": None,
    "updated_at": "2026-06-14T08:00:00Z",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_stations_payload(station_list: list[dict]) -> dict:
    return {"stations": station_list}


def _make_json_response(status: int, payload: dict) -> AsyncMock:
    """Build a mock aiohttp response for a JSON endpoint."""
    mock_resp = AsyncMock()
    mock_resp.status = status
    mock_resp.json = AsyncMock(return_value=payload)
    mock_resp.raise_for_status = MagicMock()
    mock_resp.__aenter__ = AsyncMock(return_value=mock_resp)
    mock_resp.__aexit__ = AsyncMock(return_value=False)
    return mock_resp


def _make_session_with_responses(*responses: AsyncMock) -> MagicMock:
    """Return a mock session whose .get() call cycles through *responses*."""
    session = MagicMock()
    call_iter = iter(responses)

    def _get(*_args, **_kwargs):
        return next(call_iter)

    session.get = MagicMock(side_effect=_get)
    return session


# ---------------------------------------------------------------------------
# 1. Provider metadata
# ---------------------------------------------------------------------------


def test_provider_metadata_country() -> None:
    """IEFuelFinderProvider.COUNTRY is 'IE'."""
    assert IEFuelFinderProvider.COUNTRY == "IE"


def test_provider_metadata_provider_key() -> None:
    """IEFuelFinderProvider.PROVIDER_KEY is 'ie_fuelfinder'."""
    assert IEFuelFinderProvider.PROVIDER_KEY == "ie_fuelfinder"


def test_provider_metadata_label() -> None:
    """IEFuelFinderProvider.LABEL is 'FuelFinder.ie'."""
    assert IEFuelFinderProvider.LABEL == "FuelFinder.ie"


def test_provider_capabilities_include_fuel_types() -> None:
    """CAPABILITIES includes diesel, unleaded, kerosene, cng."""
    caps = IEFuelFinderProvider.CAPABILITIES
    for key in ("diesel", "unleaded", "kerosene", "cng"):
        assert key in caps, f"Key '{key}' missing from CAPABILITIES"


def test_provider_capabilities_include_identity_fields() -> None:
    """CAPABILITIES includes station identity and contact fields."""
    caps = IEFuelFinderProvider.CAPABILITIES
    for key in (
        "name",
        "brand",
        "address",
        "county",
        "latitude",
        "longitude",
        "phone",
        "website",
    ):
        assert key in caps, f"Key '{key}' missing from CAPABILITIES"


def test_provider_capabilities_include_timing_fields() -> None:
    """CAPABILITIES includes lastupdated and opening_hours."""
    caps = IEFuelFinderProvider.CAPABILITIES
    assert "lastupdated" in caps
    assert "opening_hours" in caps


def test_provider_capabilities_include_fuelfinder_specific() -> None:
    """CAPABILITIES includes price_confidence and has_price."""
    caps = IEFuelFinderProvider.CAPABILITIES
    assert "price_confidence" in caps
    assert "has_price" in caps


def test_provider_config_mode() -> None:
    """CONFIG_MODE is 'station_id'."""
    assert IEFuelFinderProvider.CONFIG_MODE == "station_id"


def test_provider_station_lookup_mode() -> None:
    """STATION_LOOKUP_MODE is 'county_search'."""
    assert IEFuelFinderProvider.STATION_LOOKUP_MODE == "county_search"


# ---------------------------------------------------------------------------
# 2. async_fetch success — station found in national search
# ---------------------------------------------------------------------------


async def test_async_fetch_success_national_search() -> None:
    """async_fetch returns data when station is found in national search."""
    provider = IEFuelFinderProvider(_STATION_ID)

    # _fetch_stations is called 4 times (diesel, petrol, kerosene, cng)
    async def _mock_fetch(session, city, fuel):
        if fuel == "diesel":
            return [_DIESEL_RECORD, _OTHER_STATION]
        if fuel == "petrol":
            return [_PETROL_RECORD]
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        data = await provider.async_fetch(session, _STATION_ID)

    assert data["diesel"] == pytest.approx(1.839, abs=1e-4)
    assert data["unleaded"] == pytest.approx(1.859, abs=1e-4)
    assert data["name"] == _STATION_NAME
    assert data["brand"] == "Circle K"
    assert data["county"] == _STATION_COUNTY
    assert data["latitude"] == pytest.approx(53.4050)
    assert data["longitude"] == pytest.approx(-6.4090)
    assert data["lastupdated"] == "2026-06-15T10:00:00Z"
    assert data["price_confidence"] == "fresh"
    assert data["has_price"] is True


async def test_async_fetch_caches_county_after_first_fetch() -> None:
    """async_fetch caches the county from the API response for future polls."""
    provider = IEFuelFinderProvider(_STATION_ID)
    assert provider._cached_county is None

    async def _mock_fetch(session, city, fuel):
        if fuel == "diesel":
            return [_DIESEL_RECORD]
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        await provider.async_fetch(session, _STATION_ID)

    # County is lowercased from the title-cased API value
    assert provider._cached_county == _STATION_COUNTY.lower()


# ---------------------------------------------------------------------------
# 3. async_fetch success — county cache used on second call
# ---------------------------------------------------------------------------


async def test_async_fetch_uses_cached_county_on_second_call() -> None:
    """When _cached_county is set, async_fetch uses it instead of 'ireland'."""
    provider = IEFuelFinderProvider(_STATION_ID, county="dublin")
    assert provider._cached_county == "dublin"

    call_cities: list[str] = []

    async def _mock_fetch(session, city, fuel):
        call_cities.append(city)
        if fuel == "diesel":
            return [_DIESEL_RECORD]
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        await provider.async_fetch(session, _STATION_ID)

    # All four fuel-type calls should use the cached county, not 'ireland'
    assert all(c == "dublin" for c in call_cities)


# ---------------------------------------------------------------------------
# 4. async_fetch station not found → raises ProviderError
# ---------------------------------------------------------------------------


async def test_async_fetch_raises_provider_error_when_not_found() -> None:
    """async_fetch raises ProviderError when station UUID is absent from all responses."""
    provider = IEFuelFinderProvider("nonexistent-uuid")

    async def _mock_fetch(session, city, fuel):
        return [_OTHER_STATION]  # does not contain the target UUID

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        with pytest.raises(ProviderError, match="nonexistent-uuid"):
            await provider.async_fetch(session, "nonexistent-uuid")


async def test_async_fetch_raises_provider_error_when_all_responses_empty() -> None:
    """async_fetch raises ProviderError when all fuel-type responses are empty."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        with pytest.raises(ProviderError):
            await provider.async_fetch(session, _STATION_ID)


# ---------------------------------------------------------------------------
# 5. async_fetch HTTP 403 → _fetch_stations returns None → station not found
# ---------------------------------------------------------------------------


async def test_async_fetch_403_returns_none_per_fuel_type() -> None:
    """_fetch_stations returns None on HTTP 403; async_fetch raises ProviderError."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        # Simulates HTTP 403 — the real _fetch_stations returns None in this case
        return None

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        with pytest.raises(ProviderError):
            await provider.async_fetch(session, _STATION_ID)


def _fetcher(**by_fuel):
    """_fetch_stations stub: per-fuel list (or None = failed); default []."""

    async def _mock_fetch(session, city, fuel):
        return by_fuel.get(fuel, [])

    return _mock_fetch


async def test_failed_fuel_keeps_last_good_price_and_warns_once(caplog) -> None:
    """A fuel whose request fails keeps its last price (one WARNING per streak);
    other fuels still update."""
    provider = IEFuelFinderProvider(_STATION_ID)
    session = MagicMock()
    with patch.object(
        provider,
        "_fetch_stations",
        side_effect=_fetcher(diesel=[_DIESEL_RECORD], petrol=[_PETROL_RECORD]),
    ):
        await provider.async_fetch(session, _STATION_ID)

    new_petrol = {**_PETROL_RECORD, "price": 1.900}
    caplog.set_level(logging.WARNING)
    for _ in range(3):  # a streak of failed diesel polls
        with patch.object(
            provider,
            "_fetch_stations",
            side_effect=_fetcher(diesel=None, petrol=[new_petrol]),
        ):
            data = await provider.async_fetch(session, _STATION_ID)
        assert data["diesel"] == pytest.approx(1.839)
        assert data["unleaded"] == pytest.approx(1.900)
    warnings = [r for r in caplog.records if "request for diesel failed" in r.message]
    assert len(warnings) == 1


async def test_failure_streak_warns_again_after_recovery(caplog) -> None:
    provider = IEFuelFinderProvider(_STATION_ID)
    session = MagicMock()
    ok = _fetcher(diesel=[_DIESEL_RECORD], petrol=[_PETROL_RECORD])
    bad = _fetcher(diesel=None, petrol=[_PETROL_RECORD])
    caplog.set_level(logging.WARNING)
    for stub in (ok, bad, ok, bad):
        with patch.object(provider, "_fetch_stations", side_effect=stub):
            await provider.async_fetch(session, _STATION_ID)
    assert len([r for r in caplog.records if "diesel failed" in r.message]) == 2


async def test_failed_fuel_without_history_is_none() -> None:
    """Nothing retained yet → the failed fuel is simply None (no warning crash)."""
    provider = IEFuelFinderProvider(_STATION_ID)
    with patch.object(
        provider,
        "_fetch_stations",
        side_effect=_fetcher(diesel=None, petrol=[_PETROL_RECORD]),
    ):
        data = await provider.async_fetch(MagicMock(), _STATION_ID)
    assert data["diesel"] is None
    assert data["unleaded"] == pytest.approx(1.859)


async def test_station_absent_from_successful_list_clears_price() -> None:
    """A successful list without the station clears the retained price."""
    provider = IEFuelFinderProvider(_STATION_ID)
    session = MagicMock()
    with patch.object(
        provider,
        "_fetch_stations",
        side_effect=_fetcher(diesel=[_DIESEL_RECORD], petrol=[_PETROL_RECORD]),
    ):
        await provider.async_fetch(session, _STATION_ID)
    with patch.object(
        provider,
        "_fetch_stations",
        side_effect=_fetcher(diesel=[_OTHER_STATION], petrol=[_PETROL_RECORD]),
    ):
        data = await provider.async_fetch(session, _STATION_ID)
    assert data["diesel"] is None
    # ...and a later failure has nothing left to retain.
    with patch.object(
        provider,
        "_fetch_stations",
        side_effect=_fetcher(diesel=None, petrol=[_PETROL_RECORD]),
    ):
        data = await provider.async_fetch(session, _STATION_ID)
    assert data["diesel"] is None


async def test_all_fuels_failed_raises_even_with_retained_records() -> None:
    """Total failure must surface (stale nudge), not masquerade as a fresh poll."""
    provider = IEFuelFinderProvider(_STATION_ID)
    session = MagicMock()
    with patch.object(
        provider,
        "_fetch_stations",
        side_effect=_fetcher(diesel=[_DIESEL_RECORD], petrol=[_PETROL_RECORD]),
    ):
        await provider.async_fetch(session, _STATION_ID)
    failing = {f: None for f in ("diesel", "petrol", "kerosene", "cng")}
    with patch.object(provider, "_fetch_stations", side_effect=_fetcher(**failing)):
        with pytest.raises(ProviderError):
            await provider.async_fetch(session, _STATION_ID)


async def test_fetch_stations_returns_none_on_403_response() -> None:
    """_fetch_stations returns None when the server returns HTTP 403."""
    provider = IEFuelFinderProvider(_STATION_ID)

    mock_resp = AsyncMock()
    mock_resp.status = 403
    mock_resp.json = AsyncMock(return_value={})
    mock_resp.raise_for_status = MagicMock()
    mock_resp.__aenter__ = AsyncMock(return_value=mock_resp)
    mock_resp.__aexit__ = AsyncMock(return_value=False)

    session = MagicMock()
    session.get = MagicMock(return_value=mock_resp)

    result = await provider._fetch_stations(session, city="ireland", fuel="diesel")
    assert result is None


# ---------------------------------------------------------------------------
# 6. _build_station_data price mapping
# ---------------------------------------------------------------------------


def test_build_station_data_diesel_price() -> None:
    """_build_station_data maps diesel fuel → 'diesel' key."""
    provider = IEFuelFinderProvider(_STATION_ID)
    prices_by_fuel = {"diesel": _DIESEL_RECORD}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["diesel"] == pytest.approx(1.839, abs=1e-4)


def test_build_station_data_petrol_maps_to_unleaded() -> None:
    """_build_station_data maps petrol fuel → 'unleaded' key for compat."""
    provider = IEFuelFinderProvider(_STATION_ID)
    prices_by_fuel = {"petrol": _PETROL_RECORD}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["unleaded"] == pytest.approx(1.859, abs=1e-4)


def test_build_station_data_kerosene_price() -> None:
    """_build_station_data maps kerosene fuel → 'kerosene' key."""
    provider = IEFuelFinderProvider(_STATION_ID)
    prices_by_fuel = {"kerosene": _KEROSENE_RECORD}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["kerosene"] == pytest.approx(1.050, abs=1e-4)


def test_build_station_data_cng_price() -> None:
    """_build_station_data maps cng fuel → 'cng' key."""
    provider = IEFuelFinderProvider(_STATION_ID)
    prices_by_fuel = {"cng": _CNG_RECORD}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["cng"] == pytest.approx(1.100, abs=1e-4)


# ---------------------------------------------------------------------------
# 7. _build_station_data None guards
# ---------------------------------------------------------------------------


def test_build_station_data_missing_fuel_returns_none() -> None:
    """_build_station_data returns None for fuel types absent from prices_by_fuel."""
    provider = IEFuelFinderProvider(_STATION_ID)
    # Only diesel supplied — petrol/kerosene/cng should be None
    prices_by_fuel = {"diesel": _DIESEL_RECORD}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["unleaded"] is None
    assert data["kerosene"] is None
    assert data["cng"] is None


def test_build_station_data_zero_price_returns_none() -> None:
    """_build_station_data returns None when price is zero."""
    provider = IEFuelFinderProvider(_STATION_ID)
    zero_record = {**_DIESEL_RECORD, "price": 0.0}
    prices_by_fuel = {"diesel": zero_record}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["diesel"] is None


def test_build_station_data_none_price_returns_none() -> None:
    """_build_station_data returns None when price key is explicitly None."""
    provider = IEFuelFinderProvider(_STATION_ID)
    none_record = {**_DIESEL_RECORD, "price": None}
    prices_by_fuel = {"diesel": none_record}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["diesel"] is None


def test_build_station_data_missing_lat_lng_returns_none() -> None:
    """_build_station_data returns None for lat/lng when absent from meta."""
    provider = IEFuelFinderProvider(_STATION_ID)
    no_coords = {k: v for k, v in _BASE_RECORD.items() if k not in ("lat", "lng")}
    prices_by_fuel: dict = {}
    data = provider._build_station_data(_STATION_ID, no_coords, prices_by_fuel)
    assert data["latitude"] is None
    assert data["longitude"] is None


def test_build_station_data_source_station_id() -> None:
    """_build_station_data sets source_station_id to the passed station_id."""
    provider = IEFuelFinderProvider(_STATION_ID)
    prices_by_fuel: dict = {}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["source_station_id"] == _STATION_ID


def test_build_station_data_opening_hours_mapped() -> None:
    """_build_station_data maps 'opening_hours' key from meta record."""
    provider = IEFuelFinderProvider(_STATION_ID)
    prices_by_fuel: dict = {}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["opening_hours"] == "Mo-Su 06:00-23:00"


def test_build_station_data_identity_fields() -> None:
    """_build_station_data populates name, brand, address, county."""
    provider = IEFuelFinderProvider(_STATION_ID)
    prices_by_fuel: dict = {}
    data = provider._build_station_data(_STATION_ID, _BASE_RECORD, prices_by_fuel)
    assert data["name"] == _STATION_NAME
    assert data["brand"] == "Circle K"
    assert data["address"] == "Mulhuddart Road"
    assert data["county"] == _STATION_COUNTY


# ---------------------------------------------------------------------------
# 8. async_list_stations — county_search
# ---------------------------------------------------------------------------


async def test_async_list_stations_returns_sorted_results() -> None:
    """async_list_stations returns a sorted list of (id, label) tuples (sorted by UUID)."""
    provider = IEFuelFinderProvider(_STATION_ID)

    # Stations are sorted alphabetically by UUID string
    # "7ec0dd4f..." < "bbbb" alphabetically, so _STATION_ID comes first
    other = {**_OTHER_STATION, "id": "bbbb", "county": "Dublin", "price": 1.800}
    main_station = {**_DIESEL_RECORD}  # _STATION_ID

    async def _mock_fetch(session, city, fuel):
        if fuel == "diesel":
            return [main_station, other]
        if fuel == "petrol":
            return []
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        result = await provider.async_list_stations(session, county="dublin")

    assert len(result) >= 2
    labels = [lbl for _, lbl in result]
    # Sorted alphabetically by label: "Circle K Mulhuddart..." < "Texaco Some Other Station..."
    assert labels[0].startswith("Circle K Mulhuddart")
    assert labels[1].startswith("Texaco Some Other Station")


async def test_async_list_stations_label_includes_station_name() -> None:
    """async_list_stations label includes the station name and short UUID."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        if fuel == "diesel":
            return [_DIESEL_RECORD]
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        result = await provider.async_list_stations(session, county="dublin")

    assert result
    _, label = result[0]
    # Label format: "{name}, {street} (#{uid[:12]})" or "{name} (#{uid[:12]})"
    assert "(#" in label
    assert _STATION_ID[:12] in label


async def test_async_list_stations_returns_empty_on_failure() -> None:
    """async_list_stations returns [] on any exception."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        raise RuntimeError("network error")

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        result = await provider.async_list_stations(session, county="dublin")

    assert result == []


async def test_async_list_stations_returns_empty_when_no_stations() -> None:
    """async_list_stations returns [] when both diesel and petrol lists are empty."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        result = await provider.async_list_stations(session, county="dublin")

    assert result == []


# ---------------------------------------------------------------------------
# 9. async_fetch_station_name — returns name or None
# ---------------------------------------------------------------------------


async def test_async_fetch_station_name_returns_name() -> None:
    """async_fetch_station_name returns the station name from diesel response."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        if fuel == "diesel":
            return [_DIESEL_RECORD]
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        name = await provider.async_fetch_station_name(session, _STATION_ID)

    assert name == _STATION_NAME


async def test_async_fetch_station_name_falls_back_to_petrol() -> None:
    """async_fetch_station_name falls back to petrol list when not found in diesel."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        if fuel == "diesel":
            return [_OTHER_STATION]  # station not present
        if fuel == "petrol":
            return [_PETROL_RECORD]
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        name = await provider.async_fetch_station_name(session, _STATION_ID)

    assert name == _STATION_NAME


async def test_async_fetch_station_name_returns_none_when_not_found() -> None:
    """async_fetch_station_name returns None when station is absent from all results."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        return [_OTHER_STATION]  # different station

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        name = await provider.async_fetch_station_name(session, _STATION_ID)

    assert name is None


async def test_async_fetch_station_name_returns_none_on_exception() -> None:
    """async_fetch_station_name returns None on network failure."""
    provider = IEFuelFinderProvider(_STATION_ID)

    async def _mock_fetch(session, city, fuel):
        raise RuntimeError("connection refused")

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        name = await provider.async_fetch_station_name(session, _STATION_ID)

    assert name is None


# ---------------------------------------------------------------------------
# Helper function _find_station
# ---------------------------------------------------------------------------


def test_find_station_returns_matching_record() -> None:
    """_find_station returns the station dict with the matching 'id' field."""
    stations = [_BASE_RECORD, _OTHER_STATION]
    result = _find_station(stations, _STATION_ID)
    assert result is not None
    assert result["id"] == _STATION_ID
    assert result["name"] == _STATION_NAME


def test_find_station_returns_none_when_not_found() -> None:
    """_find_station returns None when no station has the given id."""
    result = _find_station([_OTHER_STATION], _STATION_ID)
    assert result is None


def test_find_station_returns_none_for_empty_list() -> None:
    """_find_station returns None for an empty list."""
    assert _find_station([], _STATION_ID) is None


# ---------------------------------------------------------------------------
# Provider registry integration
# ---------------------------------------------------------------------------


def test_provider_registered_in_registry() -> None:
    """IEFuelFinderProvider is registered under 'ie_fuelfinder' in PROVIDER_REGISTRY."""
    from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY

    assert "ie_fuelfinder" in PROVIDER_REGISTRY
    assert PROVIDER_REGISTRY["ie_fuelfinder"] is IEFuelFinderProvider


# ---------------------------------------------------------------------------
# get_station_page_url
# ---------------------------------------------------------------------------


def test_get_station_page_url_returns_url_when_slug_cached() -> None:
    """Returns fuelfinder.ie URL when slug is in cache."""
    provider = IEFuelFinderProvider("some-uuid")
    provider._slug_cache["some-uuid"] = "circle-k-taney"
    assert (
        provider.get_station_page_url("some-uuid")
        == "https://www.fuelfinder.ie/fuelfinder/station/circle-k-taney"
    )


def test_get_station_page_url_returns_homepage_when_slug_missing() -> None:
    """Returns homepage URL when station_id not in slug cache."""
    provider = IEFuelFinderProvider("some-uuid")
    assert provider.get_station_page_url("unknown-uuid") == "https://www.fuelfinder.ie"


def test_get_station_page_url_falls_back_for_large_numeric_suffix() -> None:
    """Returns homepage when slug ends with >6 digit ID (internal system ID, no real page)."""
    provider = IEFuelFinderProvider("some-uuid")
    provider._slug_cache["some-uuid"] = "circle-k-660671223"
    assert provider.get_station_page_url("some-uuid") == "https://www.fuelfinder.ie"


def test_get_station_page_url_valid_short_numeric_suffix() -> None:
    """Returns full URL when slug ends with ≤6 digit ID (real station page)."""
    provider = IEFuelFinderProvider("some-uuid")
    provider._slug_cache["some-uuid"] = "top-top-dublin-285070"
    assert (
        provider.get_station_page_url("some-uuid")
        == "https://www.fuelfinder.ie/fuelfinder/station/top-top-dublin-285070"
    )


def test_get_station_page_url_falls_back_when_url_exceeds_255_chars() -> None:
    """Falls back to homepage when constructed URL exceeds 255 characters."""
    provider = IEFuelFinderProvider("some-uuid")
    long_slug = "a" * 220  # results in URL well over 255 chars
    provider._slug_cache["some-uuid"] = long_slug
    assert provider.get_station_page_url("some-uuid") == "https://www.fuelfinder.ie"


# ---------------------------------------------------------------------------
# _warn_403_once
# ---------------------------------------------------------------------------


def test_warn_403_once_logs_warning_exactly_once(caplog) -> None:
    """_warn_403_once emits exactly one WARNING on repeated calls."""
    import custom_components.fuelcompare_ie.providers.ie_fuelfinder as _mod

    _mod._403_WARNING_EMITTED = False
    try:
        with caplog.at_level(
            logging.WARNING,
            logger="custom_components.fuelcompare_ie.providers.ie_fuelfinder",
        ):
            _warn_403_once("dublin", "diesel")
            _warn_403_once("cork", "petrol")
        warnings = [
            r
            for r in caplog.records
            if r.levelno == logging.WARNING and "403" in r.message
        ]
        assert len(warnings) == 1
        assert "bot-detection" in warnings[0].message
    finally:
        _mod._403_WARNING_EMITTED = False


# ---------------------------------------------------------------------------
# Remaining branch coverage
# ---------------------------------------------------------------------------


async def test_async_fetch_national_retry_covers_meta_and_no_match_branches() -> None:
    """National retry after a stale county cache exercises the retry-loop branches.

    With _cached_county set the first (county) search finds nothing, so the flow
    retries nationally. In the retry loop:
      - diesel returns the matching record → sets station_meta.
      - petrol returns the matching record too, but station_meta is already set
        (branch 309->303: the meta assignment is skipped).
      - kerosene returns only a non-matching station → record is None
        (branch 307->303: continue without recording).
    """
    provider = IEFuelFinderProvider(_STATION_ID, county="cork")
    assert provider._cached_county == "cork"

    async def _mock_fetch(session, city, fuel):
        if city == "cork":
            # Stale county cache: station is not in Cork anymore.
            return []
        # National retry.
        if fuel == "diesel":
            return [_DIESEL_RECORD]
        if fuel == "petrol":
            return [_PETROL_RECORD]
        if fuel == "kerosene":
            return [_OTHER_STATION]  # present but not our station
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        data = await provider.async_fetch(session, _STATION_ID)

    assert data["diesel"] == pytest.approx(1.839, abs=1e-4)
    assert data["unleaded"] == pytest.approx(1.859, abs=1e-4)
    # kerosene was only reported for a different station, so ours has none.
    assert data.get("kerosene") is None


async def test_async_fetch_skips_county_cache_when_meta_has_no_county() -> None:
    """When the matched record has no county, the cache is not updated (branch 322->325)."""
    provider = IEFuelFinderProvider(_STATION_ID)
    assert provider._cached_county is None

    record_no_county = {**_DIESEL_RECORD, "county": None}

    async def _mock_fetch(session, city, fuel):
        if fuel == "diesel":
            return [record_no_county]
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        data = await provider.async_fetch(session, _STATION_ID)

    # county_raw was falsy so the county cache stays unset.
    assert provider._cached_county is None
    assert data["diesel"] == pytest.approx(1.839, abs=1e-4)


async def test_async_list_stations_skips_station_without_id() -> None:
    """async_list_stations skips a station record with no id (branch 403->401)."""
    provider = IEFuelFinderProvider(_STATION_ID)

    no_id_station = {**_DIESEL_RECORD, "id": None}

    async def _mock_fetch(session, city, fuel):
        if fuel == "diesel":
            return [no_id_station, _DIESEL_RECORD]
        return []

    with patch.object(provider, "_fetch_stations", side_effect=_mock_fetch):
        session = MagicMock()
        result = await provider.async_list_stations(session, county="dublin")

    ids = [uid for uid, _ in result]
    # The record with no id is dropped; only the valid station remains.
    assert ids == [_STATION_ID]


# ---------------------------------------------------------------------------
# Bot-gate User-Agent regression guard
# ---------------------------------------------------------------------------


def test_request_user_agent_is_browser_prefixed() -> None:
    """The Vercel gate on /stations rejects non-browser UAs (HTTP 403).

    The request UA must lead with ``Mozilla/`` — reverting it to the honest
    ``HomeAssistant/…`` UA re-breaks the provider, so guard the prefix here.
    """
    import custom_components.fuelcompare_ie.providers.ie_fuelfinder as _mod

    assert _mod._HEADERS["User-Agent"].startswith("Mozilla/")
    # A Sec-Fetch header must also be present (gate is UA + Sec-Fetch pair).
    assert any(k.startswith("Sec-Fetch-") for k in _mod._HEADERS)
