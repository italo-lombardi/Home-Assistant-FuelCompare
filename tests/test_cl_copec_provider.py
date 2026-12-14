"""Tests for ClCopecProvider (Chile — Copec station feed)."""

from __future__ import annotations

import json
import threading
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientConnectionError, ClientResponseError

from custom_components.fuelcompare_ie.providers import cl_copec
from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.cl_copec import (
    ClCopecProvider,
    _parse,
    parse_coord,
    parse_price,
)

_SANTIAGO = (-33.4489, -70.6693)

_FEED = [
    {
        "CodEs": "60054",
        "Compania": "COPEC",
        "Comuna": "Santiago",
        "Direccion": "Av. Blanco Encalada 1899",
        "Region": "METROPOLITANA",
        "Latitud": "-33.4500",
        "Longitud": "-70.6700",
        "Prices": [
            {
                "CodPro": "3",
                "Fecha": "2026-12-14",
                "Precio": "1489",
                "Producto": "Diesel",
            },
            {
                "CodPro": "1",
                "Fecha": "2026-12-13",
                "Precio": "1556",
                "Producto": "Gasolina 93",
            },
            {
                "CodPro": "7",
                "Fecha": "2026-12-14",
                "Precio": "1595",
                "Producto": "Gasolina 95",
            },
            {
                "CodPro": "2",
                "Fecha": "2026-12-14",
                "Precio": "1635",
                "Producto": "Gasolina 97",
            },
            {
                "CodPro": "4",
                "Fecha": "2026-12-03",
                "Precio": "1459",
                "Producto": "Kerosene",
            },
            {"CodPro": "20", "Precio": "745", "Producto": "Bluemax"},
            {"CodPro": "5", "Fecha": "2026-12-14", "Precio": "906", "Producto": "GNC"},
            {"CodPro": "6", "Fecha": "2026-12-14", "Precio": "0", "Producto": "GLP"},
        ],
    },
    {
        "CodEs": "70001",
        "Compania": "Sin Bandera",
        "Comuna": "",
        "Direccion": "",
        "Latitud": "-33.4510",
        "Longitud": "-70.6650",
        "Prices": [],
    },
    {
        "CodEs": "10004",
        "Compania": "SHELL",
        "Comuna": "Antofagasta",
        "Direccion": "Av. Rendic 3855",
        "Latitud": "x",
        "Longitud": None,
        "Prices": None,
    },
    {"Compania": "NO CODE"},
    "not-a-dict",
]


def _body(data=None) -> bytes:
    return json.dumps(_FEED if data is None else data).encode()


def _resp(body: bytes = b"", exc: Exception | None = None) -> MagicMock:
    r = MagicMock()
    r.read = AsyncMock(return_value=body)
    r.raise_for_status = MagicMock(side_effect=exc)
    r.__aenter__ = AsyncMock(return_value=r)
    r.__aexit__ = AsyncMock(return_value=False)
    return r


def _session(*responses: MagicMock) -> MagicMock:
    s = MagicMock()
    s.get = MagicMock(side_effect=list(responses))
    return s


def _http_error(status: int) -> ClientResponseError:
    return ClientResponseError(MagicMock(), (), status=status)


def _provider(**kw) -> ClCopecProvider:
    return ClCopecProvider("60054", latitude=_SANTIAGO[0], longitude=_SANTIAGO[1], **kw)


# ── metadata ──────────────────────────────────────────────────────────────────


def test_identity() -> None:
    assert ClCopecProvider.COUNTRY == "CL"
    assert ClCopecProvider.PROVIDER_KEY == "cl_copec"
    assert ClCopecProvider.CURRENCY == "$"
    assert ClCopecProvider.DISABLED is False
    assert ClCopecProvider.REQUIRES_API_KEY is False
    assert ClCopecProvider.POLL_INTERVAL_SECONDS == 3600


# ── parse helpers ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "raw", [None, "", "abc", "0", "-1", "1", "1.0", "183", "10970", "100000"]
)
def test_parse_price_invalid(raw) -> None:
    # Includes the live feed's placeholder prices (1, 183, 10970, 100000).
    assert parse_price(raw) is None


@pytest.mark.parametrize(
    ("raw", "value"), [("1556", 1556.0), ("300", 300.0), ("5000", 5000.0)]
)
def test_parse_price_valid(raw, value) -> None:
    assert parse_price(raw) == value


@pytest.mark.parametrize("raw", [None, "x"])
def test_parse_coord_invalid(raw) -> None:
    assert parse_coord(raw) is None


def test_parse_maps_fuels_and_metadata() -> None:
    st = _parse(_body())["60054"]
    assert st["unleaded"] == 1556.0
    assert st["premium_unleaded"] == 1635.0
    assert st["products"] == {"Gasolina 95": 1595.0}
    assert st["diesel"] == 1489.0
    assert st["kerosene"] == 1459.0
    assert st["adblue"] == 745.0
    assert st["name"] == "COPEC Av. Blanco Encalada 1899"
    assert st["brand"] == "COPEC"
    assert st["address"] == "Av. Blanco Encalada 1899"
    assert st["county"] == "Santiago"
    assert st["latitude"] == pytest.approx(-33.45)
    # Date-only Fecha → midnight in Chile (UTC-3 in December), not UTC.
    assert st["lastupdated"] == "2026-12-14T00:00:00-03:00"
    assert st["source_station_id"] == "60054"
    assert "cng" not in st and "lpg" not in st


def test_lastupdated_chile_winter_offset_and_bad_dates() -> None:
    feed = [
        {
            "CodEs": "1",
            "Prices": [
                {"CodPro": "1", "Precio": "1500", "Fecha": "2026-07-01"},
                {"CodPro": "3", "Precio": "1400", "Fecha": "01-08-2026"},
                {"CodPro": "2", "Precio": "1600", "Fecha": 20260901},
            ],
        }
    ]
    st = _parse(_body(feed))["1"]
    assert st["lastupdated"] == "2026-07-01T00:00:00-04:00"
    assert st["diesel"] == 1400.0


def test_parse_skips_placeholder_prices() -> None:
    feed = [
        {
            "CodEs": "71312",
            "Prices": [
                {"CodPro": "1", "Precio": "100000", "Fecha": "2026-12-14"},
                {"CodPro": "3", "Precio": "1.0", "Fecha": "2026-12-14"},
            ],
        }
    ]
    st = _parse(_body(feed))["71312"]
    assert st["unleaded"] is None and st["diesel"] is None
    assert st["lastupdated"] is None


@pytest.mark.parametrize("prices", [{"CodPro": "1"}, ["junk", None, 3]])
def test_parse_ignores_malformed_prices(prices) -> None:
    st = _parse(_body([{"CodEs": "1", "Prices": prices}]))["1"]
    assert st["unleaded"] is None


def test_parse_station_without_prices() -> None:
    stations = _parse(_body())
    empty = stations["70001"]
    assert empty["unleaded"] is None
    assert empty["products"] is None
    assert empty["lastupdated"] is None
    assert empty["county"] is None
    assert empty["name"] == "Sin Bandera"
    assert stations["10004"]["latitude"] is None
    assert set(stations) == {"60054", "70001", "10004"}


@pytest.mark.parametrize(
    ("raw", "match"),
    [
        (b"<html>", "non-JSON"),
        (b'{"message": "Missing Authentication Token"}', "shape"),
        (b"[]", "no stations"),
    ],
)
def test_parse_errors(raw, match) -> None:
    with pytest.raises(ProviderError, match=match):
        _parse(raw)


# ── fetch + shared cache ──────────────────────────────────────────────────────


async def test_fetch_returns_station_and_caches() -> None:
    session = _session(_resp(_body()))
    data = await _provider().async_fetch(session, "60054")
    assert data["diesel"] == 1489.0
    # Second instance reuses the module cache: no second request.
    other = await ClCopecProvider("70001").async_fetch(session, "70001")
    assert other["brand"] == "Sin Bandera"
    assert session.get.call_count == 1
    data["diesel"] = 0  # caller mutation must not reach the cache
    assert (await _provider().async_fetch(session, "60054"))["diesel"] == 1489.0


async def test_cache_expires() -> None:
    session = _session(_resp(_body()), _resp(_body()))
    await _provider().async_fetch(session, "60054")
    with patch.object(cl_copec.time, "monotonic", return_value=1e12):
        await _provider().async_fetch(session, "60054")
    assert session.get.call_count == 2


async def test_parse_runs_off_event_loop() -> None:
    main = threading.get_ident()
    seen: list[int] = []
    real = cl_copec._parse

    def spy(raw):
        seen.append(threading.get_ident())
        return real(raw)

    with patch.object(cl_copec, "_parse", spy):
        await _provider().async_fetch(_session(_resp(_body())), "60054")
    assert seen and seen[0] != main


async def test_fetch_unknown_station_raises() -> None:
    with pytest.raises(ProviderError, match="99999"):
        await _provider().async_fetch(_session(_resp(_body())), "99999")


async def test_fetch_http_error_is_provider_error() -> None:
    session = _session(_resp(exc=_http_error(503)))
    with pytest.raises(ProviderError, match="HTTP 503"):
        await _provider().async_fetch(session, "60054")


async def test_fetch_network_error_propagates() -> None:
    session = _session(_resp(exc=ClientConnectionError("down")))
    with pytest.raises(ClientConnectionError):
        await _provider().async_fetch(session, "60054")


@pytest.mark.parametrize(
    "first", [_resp(exc=ClientConnectionError("down")), _resp(b"<html>")]
)
async def test_recent_failure_fails_fast_then_retries(first) -> None:
    session = _session(first, _resp(_body()))
    with pytest.raises((ClientConnectionError, ProviderError)):
        await _provider().async_fetch(session, "60054")
    # Within the backoff window: no new request.
    with pytest.raises(ProviderError, match="recent failure"):
        await _provider().async_fetch(session, "60054")
    assert session.get.call_count == 1
    # After it: download again, and success clears the failure.
    later = cl_copec.time.monotonic() + cl_copec._FAIL_FAST_SECONDS + 1
    with patch.object(cl_copec.time, "monotonic", return_value=later):
        assert (await _provider().async_fetch(session, "60054"))["diesel"] == 1489.0
    assert cl_copec._failed_at is None
    assert session.get.call_count == 2


async def test_http_error_also_fails_fast() -> None:
    session = _session(_resp(exc=_http_error(503)))
    with pytest.raises(ProviderError, match="HTTP 503"):
        await _provider().async_fetch(session, "60054")
    with pytest.raises(ProviderError, match="recent failure"):
        await _provider().async_fetch(session, "60054")
    assert session.get.call_count == 1


# ── station name ──────────────────────────────────────────────────────────────


async def test_station_name() -> None:
    session = _session(_resp(_body()))
    assert await _provider().async_fetch_station_name(session, "60054") == (
        "COPEC Av. Blanco Encalada 1899"
    )
    assert await _provider().async_fetch_station_name(session, "nope") is None


async def test_station_name_error_returns_none() -> None:
    session = _session(_resp(exc=_http_error(500)))
    assert await _provider().async_fetch_station_name(session, "60054") is None


# ── station list ──────────────────────────────────────────────────────────────


async def test_list_stations_within_radius() -> None:
    result = await _provider(radius_km=5.0).async_list_stations(
        _session(_resp(_body()))
    )
    assert result == [
        ("60054", "COPEC Av. Blanco Encalada 1899, Santiago (#60054)"),
        ("70001", "Sin Bandera (#70001)"),
    ]


async def test_list_stations_kwargs_override() -> None:
    provider = ClCopecProvider("")
    result = await provider.async_list_stations(
        _session(_resp(_body())), lat=-33.45, lng=-70.67, radius_km=0.3
    )
    assert [sid for sid, _ in result] == ["60054"]


async def test_list_stations_unnamed_label() -> None:
    feed = [{"CodEs": "1", "Latitud": "-33.45", "Longitud": "-70.67"}]
    result = await _provider().async_list_stations(_session(_resp(_body(feed))))
    assert result == [("1", "Station 1 (#1)")]


async def test_list_stations_without_coords_is_empty() -> None:
    assert await ClCopecProvider("").async_list_stations(MagicMock()) == []


async def test_list_stations_error_is_empty() -> None:
    session = _session(_resp(exc=_http_error(500)))
    assert await _provider().async_list_stations(session) == []


def test_returned_keys_match_capabilities() -> None:
    st = _parse(_body())["60054"]
    assert set(st) == ClCopecProvider.CAPABILITIES | {"source_station_id"}
