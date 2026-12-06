"""Tests for AuSaProvider — South Australian SAFPIS API."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers.au_sa import (
    AuSaProvider,
    _build_station_data,
    _price_aud_per_litre,
)
from custom_components.fuelcompare_ie.providers.base import ProviderError

_TOKEN = "test-subscriber-token"

_BRANDS = {"Brands": [{"BrandId": 10, "Name": "Shell"}, {"BrandId": 20, "Name": "BP"}]}
_SITES = {
    "S": [
        {
            "S": 101,
            "N": "Shell Adelaide",
            "A": "1 King William St, Adelaide SA 5000",
            "B": 10,
            "Lat": -34.9285,
            "Lng": 138.6007,
        },
        {
            "S": 102,
            "N": "BP Far Away",
            "A": "9 Remote Rd",
            "B": 20,
            "Lat": -35.9,
            "Lng": 140.5,
        },
    ]
}
_PRICES = {
    "SitePrices": [
        {
            "SiteId": 101,
            "FuelId": 2,
            "Price": 1759,
            "TransactionDateUtc": "2026-12-06T08:00:00",
        },
        {
            "SiteId": 101,
            "FuelId": 3,
            "Price": 2110,
            "TransactionDateUtc": "2026-12-06T08:01:00",
        },
        {
            "SiteId": 101,
            "FuelId": 5,
            "Price": 1990,
            "TransactionDateUtc": "2026-12-06T08:00:00",
        },
        {
            "SiteId": 101,
            "FuelId": 8,
            "Price": 1950,
            "TransactionDateUtc": "2026-12-06T08:00:00",
        },
        {
            "SiteId": 101,
            "FuelId": 4,
            "Price": 9999,
            "TransactionDateUtc": "2026-12-06T08:00:00",
        },
    ]
}


def _make_mock_response(status: int = 200, json_data: object = None) -> AsyncMock:
    resp = AsyncMock()
    resp.status = status
    resp.json = AsyncMock(return_value=json_data if json_data is not None else {})
    resp.raise_for_status = MagicMock()
    resp.__aenter__ = AsyncMock(return_value=resp)
    resp.__aexit__ = AsyncMock(return_value=False)
    return resp


def _make_session(brands=_BRANDS, sites=_SITES, prices=_PRICES) -> MagicMock:
    """Session serving GetCountryBrands, GetFullSiteDetails, GetSitesPrices by URL."""

    def _get(url, **kw):
        if "GetCountryBrands" in url:
            return _make_mock_response(json_data=brands)
        if "GetFullSiteDetails" in url:
            return _make_mock_response(json_data=sites)
        if "GetSitesPrices" in url:
            return _make_mock_response(json_data=prices)
        return _make_mock_response(json_data={})

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    return session


def _provider(**kw) -> AuSaProvider:
    kw.setdefault("api_key", _TOKEN)
    return AuSaProvider("101", **kw)


# ── Metadata ──────────────────────────────────────────────────────────────


def test_provider_country() -> None:
    assert AuSaProvider.COUNTRY == "AU"


def test_provider_key() -> None:
    assert AuSaProvider.PROVIDER_KEY == "au_sa"


def test_provider_disabled_by_default() -> None:
    """Keyed provider ships DISABLED (no bundled token)."""
    assert AuSaProvider.DISABLED is True


def test_provider_requires_api_key() -> None:
    assert AuSaProvider.REQUIRES_API_KEY is True


def test_provider_registration_url_is_safpis() -> None:
    assert "safuelpricinginformation.com.au" in AuSaProvider.API_KEY_REGISTRATION_URL


def test_capabilities_fuels_and_identity() -> None:
    caps = AuSaProvider.CAPABILITIES
    for k in (
        "unleaded",
        "diesel",
        "lpg",
        "premium_unleaded",
        "premium_diesel",
        "e10",
        "e85",
    ):
        assert k in caps
    for k in (
        "name",
        "brand",
        "address",
        "latitude",
        "longitude",
        "county",
        "lastupdated",
    ):
        assert k in caps


def test_constructor_stores_api_key() -> None:
    assert _provider()._api_key == _TOKEN


def test_auth_header_carries_token() -> None:
    assert _provider()._headers["Authorization"] == f"FPDAPI SubscriberToken={_TOKEN}"


# ── _price_aud_per_litre ────────────────────────────────────────────────────


def test_price_converts_tenths_of_cent() -> None:
    assert _price_aud_per_litre(1759) == 1.759


def test_price_sentinel_is_none() -> None:
    assert _price_aud_per_litre(9999) is None


def test_price_nonpositive_is_none() -> None:
    assert _price_aud_per_litre(0) is None
    assert _price_aud_per_litre(-5) is None


def test_price_non_numeric_is_none() -> None:
    assert _price_aud_per_litre("x") is None
    assert _price_aud_per_litre(None) is None


# ── _build_station_data ─────────────────────────────────────────────────────


def test_build_maps_fuels_and_picks_cheaper_premium() -> None:
    """95 (1990) vs 98 (1950) both → premium_unleaded; cheaper (1950) wins."""
    site = {
        "name": "X",
        "brand": "Shell",
        "address": "A",
        "latitude": 1.0,
        "longitude": 2.0,
    }
    fuel_prices = {
        2: {"price": 1759, "ts": "2026-12-06T08:00:00"},
        5: {"price": 1990, "ts": "2026-12-06T08:00:00"},
        8: {"price": 1950, "ts": "2026-12-06T08:02:00"},
    }
    data = _build_station_data(site, fuel_prices)
    assert data["unleaded"] == 1.759
    assert data["premium_unleaded"] == 1.950
    assert data["county"] == "SA"
    assert data["lastupdated"] == "2026-12-06T08:02:00"


def test_build_drops_unavailable_and_unknown_fuels() -> None:
    site = {
        "name": "X",
        "brand": None,
        "address": None,
        "latitude": None,
        "longitude": None,
    }
    fuel_prices = {4: {"price": 9999, "ts": None}, 999: {"price": 1500, "ts": None}}
    data = _build_station_data(site, fuel_prices)
    assert data["lpg"] is None
    assert data["lastupdated"] is None


# ── async_fetch ─────────────────────────────────────────────────────────────


async def test_async_fetch_returns_station_data() -> None:
    data = await _provider().async_fetch(_make_session(), "101")
    assert data["unleaded"] == 1.759
    assert data["diesel"] == 2.110
    assert data["premium_unleaded"] == 1.950
    assert data["name"] == "Shell Adelaide"
    assert data["brand"] == "Shell"  # resolved from GetCountryBrands
    assert data["latitude"] == -34.9285


async def test_async_fetch_unknown_site_raises() -> None:
    with pytest.raises(ProviderError, match="not found"):
        await _provider().async_fetch(_make_session(), "999")


async def test_async_fetch_auth_failure_raises_provider_error() -> None:
    def _get(url, **kw):
        return _make_mock_response(status=401)

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    with pytest.raises(ProviderError, match="authentication failed"):
        await _provider().async_fetch(session, "101")


async def test_async_fetch_network_error_raises_provider_error() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("down"))
    with pytest.raises(ProviderError, match="request failed"):
        await _provider().async_fetch(session, "101")


async def test_async_fetch_bad_sites_shape_raises() -> None:
    session = _make_session(sites=["not", "a", "dict"])
    with pytest.raises(ProviderError, match="unexpected response shape"):
        await _provider().async_fetch(session, "101")


async def test_brand_fetch_failure_is_graceful() -> None:
    """A failing GetCountryBrands leaves brand None, fetch still succeeds."""

    def _get(url, **kw):
        if "GetCountryBrands" in url:
            return _make_mock_response(status=500)
        if "GetFullSiteDetails" in url:
            return _make_mock_response(json_data=_SITES)
        return _make_mock_response(json_data=_PRICES)

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    data = await _provider().async_fetch(session, "101")
    assert data["unleaded"] == 1.759
    assert data["brand"] is None


# ── async_list_stations ─────────────────────────────────────────────────────


async def test_list_stations_filters_by_radius() -> None:
    prov = _provider(latitude=-34.9285, longitude=138.6007, radius_km=5.0)
    stations = await prov.async_list_stations(
        session=_make_session(), lat=-34.9285, lng=138.6007, radius_km=5.0
    )
    ids = {sid for sid, _ in stations}
    assert "101" in ids  # Adelaide, within radius
    assert "102" not in ids  # ~150 km away, excluded


async def test_list_stations_without_latlng_returns_empty() -> None:
    assert await _provider().async_list_stations(session=_make_session()) == []


async def test_list_stations_graceful_on_fetch_error() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("down"))
    prov = _provider()
    out = await prov.async_list_stations(
        session=session, lat=-34.9, lng=138.6, radius_km=5.0
    )
    assert out == []


# ── async_fetch_station_name ────────────────────────────────────────────────


async def test_fetch_station_name_returns_brand_and_name() -> None:
    name = await _provider().async_fetch_station_name(_make_session(), "101")
    assert name == "Shell — Shell Adelaide"


async def test_fetch_station_name_none_on_error() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("down"))
    assert await _provider().async_fetch_station_name(session, "101") is None


async def test_fetch_station_name_missing_site_returns_none() -> None:
    """Unknown station id → name None (site-not-found branch)."""
    assert await _provider().async_fetch_station_name(_make_session(), "999") is None


async def test_fetch_station_name_name_only_when_no_brand() -> None:
    """A site with a name but no resolvable brand returns the bare name."""
    sites = {"S": [{"S": 101, "N": "Solo Servo", "B": 777, "Lat": -34.9, "Lng": 138.6}]}
    name = await _provider().async_fetch_station_name(_make_session(sites=sites), "101")
    assert name == "Solo Servo"  # brand 777 not in _BRANDS → name only


async def test_brands_non_dict_response_yields_empty() -> None:
    """GetCountryBrands returning a non-dict → no brands, fetch still works."""
    session = _make_session(brands=["bad"])
    data = await _provider().async_fetch(session, "101")
    assert data["brand"] is None


async def test_brands_entries_without_fields_skipped() -> None:
    """Brand entries missing BrandId/Name are skipped (not crashed on)."""
    session = _make_session(
        brands={
            "Brands": [
                {"BrandId": 10},
                {"Name": "NoId"},
                "junk",
                {"BrandId": 10, "Name": "Shell"},
            ]
        }
    )
    data = await _provider().async_fetch(session, "101")
    assert data["brand"] == "Shell"


async def test_sites_entries_without_s_key_skipped() -> None:
    """Site entries lacking the 'S' id key are skipped."""
    sites = {
        "S": [{"N": "no id"}, "junk", {"S": 101, "N": "Ok", "Lat": -34.9, "Lng": 138.6}]
    }
    data = await _provider().async_fetch(_make_session(sites=sites), "101")
    assert data["name"] == "Ok"


async def test_prices_bad_shape_raises() -> None:
    session = _make_session(prices=["not", "a", "dict"])
    with pytest.raises(ProviderError, match="unexpected response shape"):
        await _provider().async_fetch(session, "101")


async def test_prices_entries_skipped_when_malformed() -> None:
    """Non-dict price rows and rows missing SiteId/FuelId are skipped."""
    prices = {
        "SitePrices": [
            "junk",
            {"SiteId": 101},  # no FuelId
            {"FuelId": 2},  # no SiteId
            {"SiteId": 101, "FuelId": 2, "Price": 1759, "TransactionDateUtc": "t"},
        ]
    }
    data = await _provider().async_fetch(_make_session(prices=prices), "101")
    assert data["unleaded"] == 1.759


def test_build_station_data_skips_nonmapped_and_none_price() -> None:
    """Build skips fuels with no key mapping and None-priced entries."""
    site = {
        "name": "X",
        "brand": None,
        "address": None,
        "latitude": None,
        "longitude": None,
    }
    # fid 2 maps but price None (→ skip); fid 999 unmapped (→ skip)
    fuel_prices = {2: {"price": None, "ts": "t"}, 999: {"price": 1500, "ts": "t"}}
    data = _build_station_data(site, fuel_prices)
    assert data["unleaded"] is None
    assert data["lastupdated"] is None


def test_build_station_data_keeps_cheaper_premium_when_dearer_seen_second() -> None:
    """When a dearer same-key price is seen AFTER a cheaper one, it is NOT kept."""
    site = {
        "name": "X",
        "brand": None,
        "address": None,
        "latitude": None,
        "longitude": None,
    }
    # fid 8 (98) cheaper 1950 first, then fid 5 (95) dearer 1990 → keep 1950.
    fuel_prices = {
        8: {"price": 1950, "ts": "t1"},
        5: {"price": 1990, "ts": "t2"},
    }
    data = _build_station_data(site, fuel_prices)
    assert data["premium_unleaded"] == 1.950
