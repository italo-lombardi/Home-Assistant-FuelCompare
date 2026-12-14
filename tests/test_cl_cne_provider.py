"""Tests for ClCneProvider (Chile — CNE API, account required)."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientConnectionError

from custom_components.fuelcompare_ie.providers import cl_cne
from custom_components.fuelcompare_ie.providers.base import (
    ProviderAuthError,
    ProviderError,
)
from custom_components.fuelcompare_ie.providers.cl_cne import (
    ClCneProvider,
    _lastupdated,
    _parse,
)

_EMAIL = "user@example.com"
_PASSWORD = "s3cret:with:colons"
_TOKEN = "tok-abc123"
_LOGIN_OK = {"token": _TOKEN}

_STATIONS = [
    {
        "codigo": "co110101",
        "distribuidor": {"marca": "COPEC"},
        "ubicacion": {
            "codigo_region": "13",
            "nombre_region": "Metropolitana",
            "codigo_comuna": "13101",
            "nombre_comuna": "Santiago",
            "direccion": "Alameda 100",
            "latitud": "-33.4500",
            "longitud": "-70.6700",
        },
        "precios": {
            "A93": {"precio": "1500", "unidad_cobro": "$/L"},
            "93": {
                "precio": "1556",
                "unidad_cobro": "$/L",
                "fecha_actualizacion": "2026-12-14",
                "hora_actualizacion": "08:15:00",
                "tipo_atencion": "Asistido",
            },
            "A95": {"precio": "1590", "unidad_cobro": "$/L"},
            "97": {"precio": "1635", "unidad_cobro": "$/L"},
            "ADI": {
                "precio": "1480",
                "unidad_cobro": "$/L",
                "fecha_actualizacion": "2026-12-13",
            },
            "GLP": {"precio": "900", "unidad_cobro": "$/m3"},
            "A97": {"precio": "1", "unidad_cobro": "$/m3"},  # not per litre
            "DI": {"precio": "0", "unidad_cobro": "$/L"},
            "KE": {"precio": "1400", "unidad_cobro": "$/L"},
            "93X": "not-a-dict",
        },
    },
    {"codigo": "sh2", "ubicacion": None, "precios": None, "distribuidor": None},
    {"no_codigo": True},
    "junk",
]


def _resp(status: int = 200, body: object = None) -> MagicMock:
    r = MagicMock()
    r.status = status
    raw = body if isinstance(body, bytes) else json.dumps(body).encode()
    r.read = AsyncMock(return_value=raw)
    r.json = AsyncMock(return_value=body)
    r.__aenter__ = AsyncMock(return_value=r)
    r.__aexit__ = AsyncMock(return_value=False)
    return r


def _session(gets=(), posts=()) -> MagicMock:
    s = MagicMock()
    s.get = MagicMock(side_effect=list(gets))
    s.post = MagicMock(side_effect=list(posts))
    return s


def _creds() -> ClCneProvider:
    return ClCneProvider(
        "co110101",
        api_key=f"{_EMAIL}:{_PASSWORD}",
        latitude=-33.45,
        longitude=-70.67,
    )


def _token() -> ClCneProvider:
    """A logged-in provider (token already obtained)."""
    provider = _creds()
    provider._token = _TOKEN
    return provider


_INVALID = {"status": "Token is Invalid"}


# ── metadata ──────────────────────────────────────────────────────────────────


def test_identity() -> None:
    assert ClCneProvider.COUNTRY == "CL"
    assert ClCneProvider.PROVIDER_KEY == "cl_cne"
    assert ClCneProvider.DISABLED is False
    assert ClCneProvider.REQUIRES_LOGIN is True
    assert ClCneProvider.REQUIRES_API_KEY is False
    assert ClCneProvider.API_KEY_REGISTRATION_URL == "https://api.cne.cl/register"
    assert ClCneProvider.CURRENCY == "$"


def test_repr_hides_secrets() -> None:
    text = repr(_creds()) + repr(_token())
    assert _PASSWORD not in text and _EMAIL not in text and _TOKEN not in text


# ── parsing ───────────────────────────────────────────────────────────────────


def test_parse_maps_codes_attended_first() -> None:
    st = _parse(json.dumps(_STATIONS).encode())["co110101"]
    assert st["unleaded"] == 1556.0  # attended 93 beats self-service A93
    assert st["products"] == {"Gasolina 95": 1590.0}  # self-service fallback
    assert st["premium_unleaded"] == 1635.0
    assert st["diesel"] == 1480.0  # DI is 0 → ADI fills in
    assert st["brand"] == "COPEC"
    assert st["name"] == "COPEC Alameda 100"
    assert st["county"] == "Santiago"
    assert st["latitude"] == pytest.approx(-33.45)
    assert st["lastupdated"] == "2026-12-14T08:15:00-03:00"
    assert "lpg" not in st and "kerosene" not in st


def test_parse_station_without_data() -> None:
    st = _parse(json.dumps(_STATIONS).encode())["sh2"]
    assert st["unleaded"] is None
    assert st["brand"] is None
    assert st["lastupdated"] is None


@pytest.mark.parametrize("wrapper", ["data", "estaciones"])
def test_parse_wrapped_list(wrapper) -> None:
    raw = json.dumps({wrapper: _STATIONS}).encode()
    assert set(_parse(raw)) == {"co110101", "sh2"}


def test_parse_status_object_is_auth_rejection() -> None:
    with pytest.raises(cl_cne._AuthRejected):
        _parse(json.dumps(_INVALID).encode())


@pytest.mark.parametrize(
    ("raw", "match"),
    [(b"<html>", "non-JSON"), (b'{"x": 1}', "shape"), (b"[]", "no stations")],
)
def test_parse_errors(raw, match) -> None:
    with pytest.raises(ProviderError, match=match):
        _parse(raw)


def test_lastupdated_variants() -> None:
    assert _lastupdated({}) is None
    assert _lastupdated({"fecha_actualizacion": "14-12-2026"}) is None
    assert _lastupdated({"fecha_actualizacion": "2026-07-01"}) == (
        "2026-07-01T00:00:00-04:00"
    )


# ── auth flows ────────────────────────────────────────────────────────────────


async def test_login_then_fetch() -> None:
    session = _session(
        gets=[_resp(body=_STATIONS)], posts=[_resp(body={"token": _TOKEN})]
    )
    data = await _creds().async_fetch(session, "co110101")
    assert data["unleaded"] == 1556.0
    assert session.post.call_args.kwargs["data"] == {
        "email": _EMAIL,
        "password": _PASSWORD,
    }
    assert session.get.call_args.kwargs["headers"]["Authorization"] == (
        f"Bearer {_TOKEN}"
    )


async def test_token_reused_and_cached() -> None:
    session = _session(gets=[_resp(body=_STATIONS)])
    provider = _token()
    await provider.async_fetch(session, "co110101")
    await provider.async_fetch(session, "sh2")
    session.post.assert_not_called()
    assert session.get.call_count == 1
    with patch.object(cl_cne.time, "monotonic", return_value=1e12):
        session.get.side_effect = [_resp(body=_STATIONS)]
        await provider.async_fetch(session, "co110101")
    assert session.get.call_count == 2


async def test_expired_token_relogs_once() -> None:
    provider = _creds()
    provider._token = "old"
    session = _session(
        gets=[_resp(body=_INVALID), _resp(body=_STATIONS)],
        posts=[_resp(body={"token": _TOKEN})],
    )
    data = await provider.async_fetch(session, "co110101")
    assert data["diesel"] == 1480.0
    assert session.post.call_count == 1


async def test_http_401_relogs_then_gives_up() -> None:
    provider = _creds()
    session = _session(
        gets=[_resp(status=401, body={}), _resp(body=_INVALID)],
        posts=[_resp(body={"token": "a"}), _resp(body={"token": "b"})],
    )
    with pytest.raises(ProviderError, match="fresh login") as exc:
        await provider.async_fetch(session, "co110101")
    assert _PASSWORD not in str(exc.value)
    assert session.post.call_count == 2


@pytest.mark.parametrize("status", [400, 401, 422])
async def test_login_bad_credentials(status: int) -> None:
    session = _session(
        posts=[_resp(status=status, body={"error": "invalid Credentials"})]
    )
    with pytest.raises(ProviderAuthError, match=f"HTTP {status}") as exc:
        await _creds().async_fetch(session, "co110101")
    assert _EMAIL not in str(exc.value) and _PASSWORD not in str(exc.value)


async def test_login_without_token_field() -> None:
    session = _session(posts=[_resp(body={"ok": True})])
    with pytest.raises(ProviderAuthError, match="login failed"):
        await _creds().async_fetch(session, "co110101")


@pytest.mark.parametrize("status", [503, 429, 403, 404, 302])
async def test_login_non_credential_status_is_not_auth(status: int) -> None:
    session = _session(posts=[_resp(status=status, body={})])
    with pytest.raises(ProviderError, match=f"HTTP {status}") as exc:
        await _creds().async_validate_login(session)
    assert not isinstance(exc.value, ProviderAuthError)


async def test_validate_login_keeps_token() -> None:
    provider = _creds()
    session = _session(gets=[_resp(body=_STATIONS)], posts=[_resp(body=_LOGIN_OK)])
    await provider.async_validate_login(session)
    await provider.async_fetch(session, "co110101")
    assert session.post.call_count == 1
    assert session.get.call_args.kwargs["headers"]["Authorization"] == (
        f"Bearer {_TOKEN}"
    )


async def test_login_network_error() -> None:
    session = MagicMock()
    session.post = MagicMock(side_effect=ClientConnectionError(_PASSWORD))
    with pytest.raises(ProviderError, match="ClientConnectionError") as exc:
        await _creds().async_fetch(session, "co110101")
    assert _PASSWORD not in str(exc.value)
    assert exc.value.__cause__ is None


@pytest.mark.parametrize("key", [None, "", ":", "user@example.com:", ":pw", "nocolon"])
async def test_incomplete_credentials(key) -> None:
    session = _session()
    with pytest.raises(ProviderAuthError, match="email or password is missing"):
        await ClCneProvider("x", api_key=key).async_fetch(session, "x")
    session.post.assert_not_called()


def test_password_split_on_first_colon() -> None:
    assert _creds()._login_form == {"email": _EMAIL, "password": _PASSWORD}


async def test_station_request_network_error() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientConnectionError(_TOKEN))
    with pytest.raises(ProviderError, match="ClientConnectionError") as exc:
        await _token().async_fetch(session, "x")
    assert _TOKEN not in str(exc.value)


async def test_station_request_http_error() -> None:
    session = _session(gets=[_resp(status=503, body={})])
    with pytest.raises(ProviderError, match="HTTP 503"):
        await _token().async_fetch(session, "x")


async def test_unknown_station_raises() -> None:
    session = _session(gets=[_resp(body=_STATIONS)])
    with pytest.raises(ProviderError, match="nope"):
        await _token().async_fetch(session, "nope")


# ── config-flow helpers ───────────────────────────────────────────────────────


async def test_station_name() -> None:
    session = _session(gets=[_resp(body=_STATIONS)])
    assert await _token().async_fetch_station_name(session, "co110101") == (
        "COPEC Alameda 100"
    )
    assert await _token().async_fetch_station_name(session, "nope") is None


async def test_station_name_error_returns_none() -> None:
    session = _session(gets=[_resp(status=500, body={})])
    assert await _token().async_fetch_station_name(session, "x") is None


async def test_list_stations() -> None:
    session = _session(
        gets=[_resp(body=_STATIONS)], posts=[_resp(body={"token": _TOKEN})]
    )
    result = await _creds().async_list_stations(session, radius_km=2.0)
    assert result == [("co110101", "COPEC Alameda 100, Santiago (#co110101)")]


async def test_list_stations_without_coords_is_empty() -> None:
    assert await ClCneProvider("x").async_list_stations(MagicMock()) == []


async def test_list_stations_error_is_empty() -> None:
    session = _session(gets=[_resp(status=500, body={})])
    provider = _token()
    assert await provider.async_list_stations(session) == []


def test_returned_keys_match_capabilities() -> None:
    st = _parse(json.dumps(_STATIONS).encode())["co110101"]
    assert set(st) == ClCneProvider.CAPABILITIES | {"source_station_id"}
