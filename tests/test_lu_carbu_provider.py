"""Tests for LuCarbuProvider (carbu.com Luxembourg, HTML listing scrape)."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY
from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.be_carbu import _LOCATION_URL
from custom_components.fuelcompare_ie.providers.lu_carbu import (
    _FUEL_SLUGS,
    _LU_CENTRE_LAT,
    _LU_CENTRE_LNG,
    LuCarbuProvider,
)

_LOCATION = [{"id": "LU_lx_2879", "ac": "LU_lx_2879", "n": "Luxembourg", "pc": "1009"}]
_LISTING_PREFIX = (
    "https://carbu.com/luxembourg/liste-stations-service/{slug}/luxembourg/1009/"
    "LU_lx_2879"
)

# Lux City centre
_LAT, _LNG = 49.6116, 6.1319


def _card(sid: str, name: str, price: str, lat: str, lng: str, addr: str) -> str:
    """Return one carbu.com station card in the live markup shape."""
    return (
        f'<div class="station-content col-xs-12">\n\t<div\n\tid="item_{sid}"\n'
        f'\tdata-lat="{lat}"\n\tdata-lng="{lng}"\n\tdata-id="{sid}"\n'
        f'\tdata-name="{name}"\n\tdata-price="{price}"\n'
        f'\tdata-address="{addr}"\n\tclass="stationItem panel panel-default">'
        "</div></div>"
    )


_ESSO = (
    "4373",
    "Esso Strassen",
    "49.6174",
    "6.0934",
    "Route d' Arlon 12<br/>8008 Strassen",
)
_ARAL = ("19440", "Aral Bereldange", "49.6517", "6.1279", "")
# ~25 km north: outside a 10 km radius
_FAR = ("9999", "Q8 Mersch", "49.7500", "6.1000", "Rue 1<br/>7500 Mersch")


def _html(*cards: tuple[tuple[str, str, str, str, str], str]) -> str:
    return (
        "<html>"
        + "".join(_card(c[0], c[1], price, c[2], c[3], c[4]) for c, price in cards)
        + "</html>"
    )


_LISTINGS = {
    "GO": _html((_ESSO, "1.748"), (_ARAL, "1.759"), (_FAR, "1.700")),
    "SP95": _html(
        (_ESSO, "1.591"), (("5555", "Shell Merl", "49.60", "6.11", ""), "1.600")
    ),
    "SP98": _html((_ESSO, "1.698")),
    "GPL": _html((_ESSO, "0.877")),
    "CNG": _html((_ARAL, "1.400")),
}


def _resp(*, json: object = None, text: str = "", error: Exception | None = None):
    resp = AsyncMock()
    resp.raise_for_status = MagicMock(side_effect=error)
    resp.json = AsyncMock(return_value=json)
    resp.text = AsyncMock(return_value=text)
    resp.__aenter__ = AsyncMock(return_value=resp)
    resp.__aexit__ = AsyncMock(return_value=False)
    return resp


def _session(
    listings: dict[str, str] | None = None,
    location: object = _LOCATION,
    location_error: Exception | None = None,
    listing_error: Exception | None = None,
) -> MagicMock:
    """Mock session routing the location resolver and per-slug listing URLs."""
    listings = _LISTINGS if listings is None else listings

    def _get(url: str, **kwargs):
        if url == _LOCATION_URL:
            return _resp(json=location, error=location_error)
        for slug, html in listings.items():
            if url == _LISTING_PREFIX.format(slug=slug):
                return _resp(text=html, error=listing_error)
        return _resp(text="<html>no stations</html>")

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    return session


# ── Metadata ───────────────────────────────────────────────────────────────────


def test_metadata() -> None:
    assert LuCarbuProvider.COUNTRY == "LU"
    assert LuCarbuProvider.PROVIDER_KEY == "lu_carbu"
    assert LuCarbuProvider.DISABLED is False
    assert LuCarbuProvider.CONFIG_MODE == "station_id"
    assert LuCarbuProvider.STATION_LOOKUP_MODE == "location_search"
    assert LuCarbuProvider.POLL_INTERVAL_SECONDS == 3600
    assert PROVIDER_REGISTRY["lu_carbu"] is LuCarbuProvider
    assert set(_FUEL_SLUGS) <= LuCarbuProvider.CAPABILITIES


def test_init_default_radius() -> None:
    assert LuCarbuProvider("x")._radius_km == 10.0
    assert LuCarbuProvider("x", radius_km=3.0)._radius_km == 3.0


# ── async_fetch ────────────────────────────────────────────────────────────────


async def test_async_fetch_merges_all_fuels() -> None:
    prov = LuCarbuProvider("4373", latitude=_LAT, longitude=_LNG)
    session = _session()
    data = await prov.async_fetch(session, "4373")
    assert data == {
        "unleaded": 1.591,
        "premium_unleaded": 1.698,
        "diesel": 1.748,
        "lpg": 0.877,
        "cng": None,
        "name": "Esso Strassen",
        "address": "Route d' Arlon 12, 8008 Strassen",
        "latitude": 49.6174,
        "longitude": 6.0934,
    }
    assert set(data) <= LuCarbuProvider.CAPABILITIES
    loc_call = session.get.call_args_list[0]
    assert loc_call.args[0] == _LOCATION_URL
    assert loc_call.kwargs["params"]["lat"] == str(_LAT)
    # 1 location lookup + 5 listings
    assert session.get.call_count == 6


async def test_async_fetch_caches_location() -> None:
    prov = LuCarbuProvider("4373", latitude=_LAT, longitude=_LNG)
    session = _session()
    await prov.async_fetch(session, "4373")
    await prov.async_fetch(session, "4373")
    assert session.get.call_count == 11


async def test_async_fetch_without_coords_uses_centre() -> None:
    prov = LuCarbuProvider("19440")
    session = _session()
    data = await prov.async_fetch(session, "19440")
    assert data["diesel"] == 1.759
    assert data["cng"] == 1.4
    assert data["address"] is None
    params = session.get.call_args_list[0].kwargs["params"]
    assert params["lat"] == str(_LU_CENTRE_LAT)
    assert params["lng"] == str(_LU_CENTRE_LNG)


async def test_async_fetch_station_not_found() -> None:
    prov = LuCarbuProvider("1", latitude=_LAT, longitude=_LNG)
    with pytest.raises(ProviderError, match="not found"):
        await prov.async_fetch(_session(), "1")


async def test_async_fetch_listing_errors_raise_site_down() -> None:
    """Every listing failing is reported as the site being down, not as a
    wrong station ID."""
    prov = LuCarbuProvider("4373", latitude=_LAT, longitude=_LNG)
    with pytest.raises(ProviderError, match="site may be down"):
        await prov.async_fetch(_session(listing_error=ClientError()), "4373")


@pytest.mark.parametrize(
    ("location", "error"),
    [(_LOCATION, ClientError("boom")), ([], None), ({"x": 1}, None)],
)
async def test_async_fetch_location_failure(location, error) -> None:
    prov = LuCarbuProvider("4373", latitude=_LAT, longitude=_LNG)
    with pytest.raises(ProviderError, match="location lookup failed"):
        await prov.async_fetch(
            _session(location=location, location_error=error), "4373"
        )


# ── async_fetch_station_name ───────────────────────────────────────────────────


async def test_station_name_from_diesel() -> None:
    prov = LuCarbuProvider("4373", latitude=_LAT, longitude=_LNG)
    assert await prov.async_fetch_station_name(_session(), "4373") == "Esso Strassen"


async def test_station_name_falls_back_to_unleaded() -> None:
    prov = LuCarbuProvider("5555", latitude=_LAT, longitude=_LNG)
    assert await prov.async_fetch_station_name(_session(), "5555") == "Shell Merl"


async def test_station_name_not_found() -> None:
    prov = LuCarbuProvider("1", latitude=_LAT, longitude=_LNG)
    assert await prov.async_fetch_station_name(_session(), "1") is None


async def test_station_name_location_error_returns_none() -> None:
    prov = LuCarbuProvider("4373", latitude=_LAT, longitude=_LNG)
    session = _session(location_error=ClientError())
    assert await prov.async_fetch_station_name(session, "4373") is None


# ── async_list_stations ────────────────────────────────────────────────────────


async def test_list_stations_merges_filters_and_sorts() -> None:
    prov = LuCarbuProvider("")
    result = await prov.async_list_stations(
        _session(), lat=_LAT, lng=_LNG, radius_km=10.0
    )
    assert result == [
        ("19440", "Aral Bereldange (#19440)"),
        ("4373", "Esso Strassen, Route d' Arlon 12, 8008 Strassen (#4373)"),
        ("5555", "Shell Merl (#5555)"),
    ]


async def test_list_stations_default_radius_and_no_coords_kept() -> None:
    nocoord = '<div id="item_7" data-id="7" data-name="X" data-price="1.5"></div>'
    prov = LuCarbuProvider("", radius_km=50.0)
    result = await prov.async_list_stations(
        _session(listings={"GO": _LISTINGS["GO"] + nocoord}), lat=_LAT, lng=_LNG
    )
    assert [sid for sid, _ in result] == ["19440", "4373", "9999", "7"]
    assert result[-1][1] == "X (#7)"


async def test_list_stations_unknown_name() -> None:
    card = '<div id="item_8" data-id="8" data-price="1.5"></div>'
    result = await LuCarbuProvider("").async_list_stations(
        _session(listings={"GO": card}), lat=_LAT, lng=_LNG
    )
    assert result == [("8", "Unknown (#8)")]


@pytest.mark.parametrize("kwargs", [{}, {"lat": _LAT}, {"lng": _LNG}])
async def test_list_stations_requires_lat_lng(kwargs) -> None:
    session = _session()
    assert await LuCarbuProvider("").async_list_stations(session, **kwargs) == []
    session.get.assert_not_called()


async def test_list_stations_location_error_returns_empty() -> None:
    session = _session(location_error=ClientError())
    assert (
        await LuCarbuProvider("").async_list_stations(session, lat=_LAT, lng=_LNG) == []
    )
