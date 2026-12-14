"""Tests for AuTasProvider — FuelCheck TAS (Tasmania, Australia)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers import PROVIDER_REGISTRY
from custom_components.fuelcompare_ie.providers import au_tas as mod
from custom_components.fuelcompare_ie.providers.au_tas import (
    _FUEL_CODES,
    AuTasProvider,
    _build_station_data,
    _coord,
    _day_window,
    _extract_prices,
    _opening_hours,
    _price_entries,
    _station_label,
    _to_24h,
)
from custom_components.fuelcompare_ie.providers.base import ProviderError

_HOBART = (-42.8821, 147.3272)


def _hours_24() -> list[dict]:
    return [
        {"Day": d, "IsOpen24Hours": True, "IsClose": False, "StartTime": ""}
        for d in mod._DAYS
    ]


# Hobart station selling U91 + DL; a diesel-only Hobart site; a far-away
# Launceston station selling U91 only.
_HOBART_STATION = {
    "ServiceStationID": 78,
    "Name": "United Hobart",
    "Brand": "United",
    "Address": "1 Main Road, HOBART TAS 7000",
    "Lat": -42.8800,
    "Long": 147.3300,
    "Prices": [
        {"FuelType": "U91", "Price": 189.5, "Unit": "litre"},
        {"FuelType": "DL", "Price": 239.5, "Unit": "litre"},
    ],
    "tradinghours": _hours_24(),
}
_DIESEL_ONLY = {
    "ServiceStationID": 90,
    "Name": "Marina Unmanned",
    "Brand": "Independent",
    "Address": "2 Wharf Road, HOBART TAS 7000",
    "Lat": -42.8850,
    "Long": 147.3350,
    "Prices": [{"FuelType": "DL", "Price": 245.0, "Unit": "litre"}],
    "tradinghours": [],
}
_FAR = {
    "ServiceStationID": 200,
    "Name": "BP Launceston",
    "Brand": "BP",
    "Address": "5 Long Road, LAUNCESTON TAS 7250",
    "Lat": -41.4332,
    "Long": 147.1441,
    "Prices": [{"FuelType": "U91", "Price": 185.0, "Unit": "litre"}],
    "tradinghours": [],
}


def _stations_for(fuel: str) -> list[dict]:
    stations = [_HOBART_STATION, _DIESEL_ONLY, _FAR]
    return [s for s in stations if fuel in [p["FuelType"] for p in s["Prices"]]]


def _make_response(status: int = 200, body: bytes = b"[]"):
    resp = AsyncMock()
    resp.status = status
    resp.read = AsyncMock(return_value=body)
    resp.__aenter__ = AsyncMock(return_value=resp)
    resp.__aexit__ = AsyncMock(return_value=False)
    return resp


def _make_session(router=None) -> MagicMock:
    """Serve the station list for the requested fuelType."""

    def _get(url, **kw):
        fuel = kw["params"]["fuelType"]
        if router is not None:
            return router(fuel)
        return _make_response(body=json.dumps(_stations_for(fuel)).encode())

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    return session


def _fuels_requested(session: MagicMock) -> list[str]:
    return [c.kwargs["params"]["fuelType"] for c in session.get.call_args_list]


# ── Metadata ──────────────────────────────────────────────────────────────


def test_metadata() -> None:
    assert AuTasProvider.COUNTRY == "AU"
    assert AuTasProvider.PROVIDER_KEY == "au_tas"
    assert AuTasProvider.TIMEZONE == "Australia/Hobart"
    assert AuTasProvider.CURRENCY == "A$"
    assert AuTasProvider.CONFIG_MODE == "location"
    assert AuTasProvider.STATION_LOOKUP_MODE == "location_search"
    assert AuTasProvider.POLL_INTERVAL_SECONDS == 3600
    assert AuTasProvider.DISABLED is False
    assert AuTasProvider.REQUIRES_API_KEY is False


def test_capabilities() -> None:
    caps = AuTasProvider.CAPABILITIES
    assert set(_FUEL_CODES.values()) <= caps
    for k in (
        "name",
        "brand",
        "county",
        "address",
        "latitude",
        "longitude",
        "opening_hours",
    ):
        assert k in caps
    assert "lastupdated" not in caps  # the feed has no price timestamp


def test_registered() -> None:
    assert PROVIDER_REGISTRY["au_tas"] is AuTasProvider


def test_default_radius() -> None:
    assert AuTasProvider("78")._radius_km == 10.0
    assert AuTasProvider("78", radius_km=3.0)._radius_km == 3.0


# ── Request shape ───────────────────────────────────────────────────────────


async def test_request_uses_own_ua_and_statewide_box() -> None:
    session = _make_session()
    await AuTasProvider("78")._fetch_fuel(session, "U91")
    call = session.get.call_args
    assert call.args[0] == mod._API_URL
    assert call.kwargs["headers"]["User-Agent"] == mod.UA_HEADER
    params = call.kwargs["params"]
    assert params["fuelType"] == "U91"
    for k in (
        "bottomLeftLatitude",
        "bottomLeftLongitude",
        "topRightLatitude",
        "topRightLongitude",
    ):
        assert k in params


# ── _fetch_fuel error handling ────────────────────────────────────────────


async def test_fetch_fuel_http_error() -> None:
    session = _make_session(lambda fuel: _make_response(status=503))
    with pytest.raises(ProviderError, match="HTTP 503"):
        await AuTasProvider("78")._fetch_fuel(session, "U91")


@pytest.mark.parametrize("exc", [ClientError("boom"), OSError("down")])
async def test_fetch_fuel_network_error(exc) -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=exc)
    with pytest.raises(ProviderError) as info:
        await AuTasProvider("78")._fetch_fuel(session, "U91")
    assert type(exc).__name__ in str(info.value)
    assert "boom" not in str(info.value)


async def test_fetch_fuel_non_json() -> None:
    session = _make_session(lambda fuel: _make_response(body=b"<html>"))
    with pytest.raises(ProviderError, match="non-JSON"):
        await AuTasProvider("78")._fetch_fuel(session, "U91")


async def test_fetch_fuel_not_a_list() -> None:
    session = _make_session(lambda fuel: _make_response(body=b'{"error": 1}'))
    with pytest.raises(ProviderError, match="unexpected response"):
        await AuTasProvider("78")._fetch_fuel(session, "U91")


async def test_fetch_fuel_skips_bad_rows() -> None:
    rows = [
        "junk",
        {"Name": "no id"},
        {"ServiceStationID": True},
        {"ServiceStationID": 5, "Name": "ok"},
    ]
    session = _make_session(lambda fuel: _make_response(body=json.dumps(rows).encode()))
    out = await AuTasProvider("5")._fetch_fuel(session, "U91")
    assert list(out) == ["5"]


# ── _fetch_all: merge + cache ─────────────────────────────────────────────


async def test_fetch_all_merges_every_fuel_and_caches() -> None:
    session = _make_session()
    prov = AuTasProvider("78")
    merged = await prov._fetch_all(session)
    # The diesel-only site is not in the U91 response, but is in the merge.
    assert set(merged) == {"78", "90", "200"}
    assert _fuels_requested(session) == list(_FUEL_CODES)

    await prov._fetch_all(session)  # within TTL → no new requests
    assert session.get.call_count == len(_FUEL_CODES)


async def test_fetch_all_refetches_after_ttl() -> None:
    session = _make_session()
    prov = AuTasProvider("78")
    with patch.object(mod.time, "monotonic", return_value=1000.0):
        await prov._fetch_all(session)
    with patch.object(
        mod.time, "monotonic", return_value=1000.0 + mod._FULL_CACHE_TTL + 1
    ):
        await prov._fetch_all(session)
    assert session.get.call_count == 2 * len(_FUEL_CODES)


# ── async_fetch ───────────────────────────────────────────────────────────


async def test_fetch_first_poll_full_then_single_request() -> None:
    session = _make_session()
    prov = AuTasProvider("78")
    data = await prov.async_fetch(session, "78")
    assert data["unleaded"] == pytest.approx(1.895)
    assert data["diesel"] == pytest.approx(2.395)
    assert data["e10"] is None
    assert data["opening_hours"] == "Mo-Su 00:00-24:00"
    assert data["source_station_id"] == "78"
    assert prov._probe_fuel == {"78": "U91"}

    session.get.reset_mock()
    again = await prov.async_fetch(session, "78")
    assert again == data
    assert _fuels_requested(session) == ["U91"]  # one request per poll


async def test_fetch_diesel_only_probe_is_diesel() -> None:
    session = _make_session()
    prov = AuTasProvider("90")
    data = await prov.async_fetch(session, "90")
    assert data["diesel"] == pytest.approx(2.45)
    assert data["unleaded"] is None
    assert prov._probe_fuel == {"90": "DL"}


async def test_fetch_probe_miss_falls_back_to_full_fetch() -> None:
    session = _make_session()
    prov = AuTasProvider("90")
    prov._probe_fuel["90"] = "U91"  # station no longer in the U91 list
    data = await prov.async_fetch(session, "90")
    assert data["diesel"] == pytest.approx(2.45)
    assert _fuels_requested(session) == ["U91", *_FUEL_CODES]
    assert prov._probe_fuel == {"90": "DL"}


async def test_fetch_station_without_known_fuel_sets_no_probe() -> None:
    odd = {"ServiceStationID": 7, "Name": "EV only", "Prices": [{"FuelType": "EV"}]}

    def router(fuel):
        return _make_response(body=json.dumps([odd]).encode())

    prov = AuTasProvider("7")
    data = await prov.async_fetch(_make_session(router), "7")
    assert data["name"] == "EV only"
    assert prov._probe_fuel == {}


async def test_fetch_unknown_station_raises() -> None:
    with pytest.raises(ProviderError, match="'999' not found"):
        await AuTasProvider("999").async_fetch(_make_session(), "999")


async def test_fetch_propagates_provider_error() -> None:
    session = _make_session(lambda fuel: _make_response(status=500))
    with pytest.raises(ProviderError, match="HTTP 500"):
        await AuTasProvider("78").async_fetch(session, "78")


# ── async_fetch_station_name ──────────────────────────────────────────────


async def test_station_name_found() -> None:
    assert (
        await AuTasProvider("78").async_fetch_station_name(_make_session(), "78")
        == "United Hobart"
    )


async def test_station_name_missing_or_blank() -> None:
    prov = AuTasProvider("78")
    session = _make_session()
    assert await prov.async_fetch_station_name(session, "999") is None
    prov._full_cache["78"] = {"ServiceStationID": 78, "Name": ""}
    assert await prov.async_fetch_station_name(session, "78") is None


async def test_station_name_error_returns_none() -> None:
    session = _make_session(lambda fuel: _make_response(status=500))
    assert await AuTasProvider("78").async_fetch_station_name(session, "78") is None


async def test_config_flow_calls_share_one_fetch() -> None:
    session = _make_session()
    prov = AuTasProvider("", latitude=_HOBART[0], longitude=_HOBART[1])
    await prov.async_list_stations(session, lat=_HOBART[0], lng=_HOBART[1])
    await prov.async_fetch_station_name(session, "78")
    assert session.get.call_count == len(_FUEL_CODES)


# ── async_list_stations ───────────────────────────────────────────────────


async def test_list_stations_filters_by_radius() -> None:
    result = await AuTasProvider("").async_list_stations(
        _make_session(), lat=_HOBART[0], lng=_HOBART[1], radius_km=5.0
    )
    ids = [sid for sid, _ in result]
    assert set(ids) == {"78", "90"}
    labels = [label for _, label in result]
    assert labels == sorted(labels)
    assert "United Hobart, 1 Main Road, HOBART TAS 7000 (#78)" in labels


async def test_list_stations_uses_instance_location() -> None:
    prov = AuTasProvider("", latitude=-41.4332, longitude=147.1441, radius_km=2.0)
    result = await prov.async_list_stations(_make_session())
    assert [sid for sid, _ in result] == ["200"]


async def test_list_stations_without_location() -> None:
    session = _make_session()
    assert await AuTasProvider("").async_list_stations(session) == []
    session.get.assert_not_called()


async def test_list_stations_error_returns_empty() -> None:
    session = _make_session(lambda fuel: _make_response(status=403))
    assert (
        await AuTasProvider("").async_list_stations(
            session, lat=_HOBART[0], lng=_HOBART[1]
        )
        == []
    )


# ── helpers ───────────────────────────────────────────────────────────────


def test_price_entries() -> None:
    assert _price_entries({}) == []
    assert _price_entries({"Prices": "x"}) == []
    assert _price_entries({"Prices": [1, {"FuelType": "U91"}]}) == [{"FuelType": "U91"}]


def test_extract_prices_rules() -> None:
    station = {
        "Prices": [
            {"FuelType": "U91", "Price": 190.0, "Unit": "litre"},
            {"FuelType": "U91", "Price": 185.0, "Unit": "litre"},  # lower wins
            {"FuelType": "U91", "Price": 199.0, "Unit": "litre"},  # higher ignored
            {"FuelType": "DL", "Price": 240.0},  # Unit missing → litre
            {"FuelType": "LPG", "Price": 99.0, "Unit": "kWh"},  # non-litre
            {"FuelType": "EV", "Price": 50.0, "Unit": "litre"},  # unmapped
            {"Price": 10.0},  # no fuel type
            {"FuelType": "P95", "Price": True},
            {"FuelType": "P98", "Price": "230"},
            {"FuelType": "E10", "Price": 0},
        ]
    }
    assert _extract_prices(station) == {"unleaded": 1.85, "diesel": 2.4}


def test_to_24h() -> None:
    assert _to_24h("06:00 AM") == "06:00"
    assert _to_24h("10:30 PM") == "22:30"
    assert _to_24h("12:00 AM") == "00:00"
    assert _to_24h("") is None
    assert _to_24h("   ") is None
    assert _to_24h(None) is None
    assert _to_24h("25:00") is None


def test_day_window() -> None:
    assert _day_window({"IsClose": True, "IsOpen24Hours": True}) == "closed"
    assert _day_window({"IsOpen24Hours": True}) == "00:00-24:00"
    assert (
        _day_window({"StartTime": "06:00 AM", "EndTime": "10:00 PM"}) == "06:00-22:00"
    )
    assert (
        _day_window({"StartTime": "12:00 AM", "EndTime": "11:59 PM"}) == "00:00-24:00"
    )
    assert (
        _day_window({"StartTime": "05:00 AM", "EndTime": "12:00 AM"}) == "05:00-24:00"
    )
    assert _day_window({"StartTime": "06:00 AM", "EndTime": ""}) is None
    assert _day_window({"StartTime": "", "EndTime": "06:00 PM"}) is None


def test_opening_hours() -> None:
    assert _opening_hours({}) is None
    assert _opening_hours({"tradinghours": "x"}) is None
    assert _opening_hours({"tradinghours": []}) is None
    week = [
        {"Day": d, "StartTime": "06:00 AM", "EndTime": "08:00 PM"}
        for d in mod._DAYS[:5]
    ]
    week.append({"Day": "saturday", "StartTime": "07:00 AM", "EndTime": "08:00 PM"})
    week.append({"Day": "SUNDAY", "IsClose": True})
    week.append("junk")
    assert (
        _opening_hours({"tradinghours": week})
        == "Mo-Fr 06:00-20:00; Sa 07:00-20:00; Su closed"
    )
    # A missing day is omitted.
    assert (
        _opening_hours(
            {"tradinghours": [{"Day": "MONDAY", "IsOpen24Hours": True}, {"Day": None}]}
        )
        == "Mo 00:00-24:00"
    )


def test_coord() -> None:
    assert _coord(-42.5) == -42.5
    assert _coord(147) == 147.0
    assert _coord(True) is None
    assert _coord("1.0") is None
    assert _coord(None) is None


def test_station_label() -> None:
    assert (
        _station_label("1", {"Name": "Ampol Hobart", "Brand": "Ampol", "Address": "A"})
        == "Ampol Hobart, A (#1)"
    )
    assert (
        _station_label("2", {"Name": "Hobart", "Brand": "BP", "Address": "B"})
        == "BP, Hobart, B (#2)"
    )
    assert _station_label("3", {"Name": "Solo"}) == "Solo (#3)"
    assert _station_label("4", {}) == "Unknown (#4)"


def test_build_station_data_shape() -> None:
    data = _build_station_data({"ServiceStationID": 5})
    assert set(data) == AuTasProvider.CAPABILITIES | {"source_station_id"}
    assert data["county"] == "TAS"
    assert data["name"] is None
    assert data["latitude"] is None
    assert data["opening_hours"] is None
    assert data["source_station_id"] == "5"
