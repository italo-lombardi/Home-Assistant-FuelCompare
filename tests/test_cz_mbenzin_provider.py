"""Tests for CzMbenzinProvider — Czech mBenzin.cz per-station price map."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.cz_mbenzin import (
    CzMbenzinProvider,
    _build_station_data,
    _coord,
    _price,
    _station_id,
    _station_label,
)

_KEY = "test-mbenzin-klic"

# Prague + a far-away station. Marker per fuel keyed by trailing URL segment.
_PRAGUE = {
    "url": "/Ceny-benzinu-a-nafty/Praha/Shell-Evropska/101",
    "name": "Shell Evropská",
    "addr": "Evropská 100, Praha",
    "lat": 50.0960,
    "lng": 14.3920,
}
_FAR = {
    "url": "/Ceny-benzinu-a-nafty/Ostrava/OMV-Hlavni/202",
    "name": "OMV Hlavní",
    "addr": "Hlavní 1, Ostrava",
    "lat": 49.8209,
    "lng": 18.2625,
}


def _markers_for(fuel: str) -> list[dict]:
    """Return marker list per fuel code. Prague sells all; Ostrava only n95."""
    price = {
        "n95": 37.90,
        "benzinplus": 41.50,
        "diesel": 38.20,
        "dieselplus": 42.10,
        "lpg": 20.90,
        "cng": 32.00,
        "adblue": 15.50,
    }[fuel]
    out = [dict(_PRAGUE, price=price)]
    if fuel == "n95":
        out.append(dict(_FAR, price=38.50))
    return out


def _make_response(status: int = 200, json_data: object = None, raise_json=None):
    resp = AsyncMock()
    resp.status = status
    if raise_json is not None:
        resp.json = AsyncMock(side_effect=raise_json)
    else:
        resp.json = AsyncMock(return_value=json_data)
    resp.__aenter__ = AsyncMock(return_value=resp)
    resp.__aexit__ = AsyncMock(return_value=False)
    return resp


def _make_session(status: int = 200) -> MagicMock:
    """Serve {"markers": [...]} per fuel, reading the fuel from the params kw."""

    def _get(url, **kw):
        fuel = kw.get("params", {}).get("fuel", "n95")
        return _make_response(status=status, json_data={"markers": _markers_for(fuel)})

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    return session


def _provider(**kw) -> CzMbenzinProvider:
    kw.setdefault("api_key", _KEY)
    return CzMbenzinProvider("101", **kw)


# ── Metadata ──────────────────────────────────────────────────────────────


def test_provider_country() -> None:
    assert CzMbenzinProvider.COUNTRY == "CZ"


def test_provider_key() -> None:
    assert CzMbenzinProvider.PROVIDER_KEY == "cz_mbenzin"


def test_provider_disabled_by_default() -> None:
    assert CzMbenzinProvider.DISABLED is True


def test_provider_requires_api_key() -> None:
    assert CzMbenzinProvider.REQUIRES_API_KEY is True


def test_currency_is_koruna() -> None:
    assert CzMbenzinProvider.CURRENCY == "Kč"


def test_poll_interval_respects_rate_limit() -> None:
    """7 fuels/poll × this cadence must stay under ~20 pages/hour/key."""
    # 7 requests per poll; at 6h cadence that is ≈1.2 req/hour, well under 20.
    assert CzMbenzinProvider.POLL_INTERVAL_SECONDS >= 3600
    reqs_per_hour = 7 / (CzMbenzinProvider.POLL_INTERVAL_SECONDS / 3600)
    assert reqs_per_hour < 20


def test_capabilities_fuels_and_identity() -> None:
    caps = CzMbenzinProvider.CAPABILITIES
    for k in (
        "unleaded",
        "premium_unleaded",
        "diesel",
        "premium_diesel",
        "lpg",
        "cng",
        "adblue",
    ):
        assert k in caps
    for k in ("name", "address", "latitude", "longitude", "county"):
        assert k in caps


# ── helpers ──────────────────────────────────────────────────────────────


def test_station_id_trailing_segment() -> None:
    assert _station_id({"url": "/a/b/c/101"}) == "101"
    assert _station_id({"url": "/a/b/c/101/"}) == "101"


def test_station_id_missing_or_bad() -> None:
    assert _station_id({}) == ""
    assert _station_id({"url": 5}) == ""
    assert _station_id({"url": "noslash"}) == ""


def test_price_parses_positive_float() -> None:
    assert _price(37.9) == 37.9
    assert _price(38) == 38.0


def test_price_rejects_bool_nonpositive_nonnumeric() -> None:
    assert _price(True) is None
    assert _price(0) is None
    assert _price(-1) is None
    assert _price("x") is None
    assert _price(None) is None


def test_coord_parses_and_rejects() -> None:
    assert _coord(50.1) == 50.1
    assert _coord(14) == 14.0
    assert _coord(True) is None
    assert _coord("x") is None
    assert _coord(None) is None


def test_station_label_with_and_without_addr() -> None:
    assert _station_label(_PRAGUE) == "Shell Evropská, Evropská 100, Praha"
    assert _station_label({"url": "/a/b/c/9", "name": "Solo"}) == "Solo"


def test_build_station_data_maps_all_fuels() -> None:
    prices = {
        "unleaded": 37.90,
        "premium_unleaded": 41.50,
        "diesel": 38.20,
        "premium_diesel": 42.10,
        "lpg": 20.90,
        "cng": 32.00,
        "adblue": 15.50,
    }
    data = _build_station_data(_PRAGUE, prices)
    assert data["unleaded"] == 37.90
    assert data["premium_diesel"] == 42.10
    assert data["adblue"] == 15.50
    assert data["county"] == "CZ"
    assert data["latitude"] == 50.0960
    assert data["name"] == "Shell Evropská"


# ── async_fetch ─────────────────────────────────────────────────────────────


async def test_async_fetch_joins_fuels_for_station() -> None:
    data = await _provider().async_fetch(_make_session(), "101")
    assert data["unleaded"] == 37.90
    assert data["premium_unleaded"] == 41.50
    assert data["diesel"] == 38.20
    assert data["cng"] == 32.00
    assert data["name"] == "Shell Evropská"


async def test_async_fetch_station_selling_subset_of_fuels() -> None:
    """Ostrava (202) only appears in the n95 map → only unleaded set."""
    data = await _provider().async_fetch(_make_session(), "202")
    assert data["unleaded"] == 38.50
    assert data["diesel"] is None
    assert data["name"] == "OMV Hlavní"


async def test_async_fetch_present_marker_with_bad_price_skips_fuel() -> None:
    """A station present in a fuel map but with a None/zero price → that fuel
    key stays None (marker present, price rejected) while others still map."""

    def _get(url, **kw):
        fuel = kw.get("params", {}).get("fuel", "n95")
        markers = _markers_for(fuel)
        if fuel == "diesel":
            markers = [dict(_PRAGUE, price=None)]  # present, but no usable price
        return _make_response(json_data={"markers": markers})

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    data = await _provider().async_fetch(session, "101")
    assert data["unleaded"] == 37.90
    assert data["diesel"] is None  # marker present, price None → skipped


async def test_async_fetch_unknown_station_raises() -> None:
    with pytest.raises(ProviderError, match="not found"):
        await _provider().async_fetch(_make_session(), "999")


async def test_async_fetch_rate_limited_raises() -> None:
    with pytest.raises(ProviderError, match="rate limit"):
        await _provider().async_fetch(_make_session(status=429), "101")


async def test_async_fetch_auth_rejected_raises() -> None:
    with pytest.raises(ProviderError, match="rejected the access key"):
        await _provider().async_fetch(_make_session(status=401), "101")
    with pytest.raises(ProviderError, match="rejected the access key"):
        await _provider().async_fetch(_make_session(status=403), "101")


async def test_async_fetch_other_http_error_raises() -> None:
    with pytest.raises(ProviderError, match="request failed"):
        await _provider().async_fetch(_make_session(status=500), "101")


async def test_async_fetch_html_challenge_page_raises() -> None:
    """A non-JSON body (browser-verification page) → ProviderError, not empty."""

    def _get(url, **kw):
        return _make_response(raise_json=ValueError("not json"))

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    with pytest.raises(ProviderError, match="non-JSON|browser-verification"):
        await _provider().async_fetch(session, "101")


async def test_async_fetch_no_markers_list_raises() -> None:
    def _get(url, **kw):
        return _make_response(json_data={"not_markers": []})

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    with pytest.raises(ProviderError, match="no marker list"):
        await _provider().async_fetch(session, "101")


async def test_async_fetch_network_error_raises() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("down"))
    with pytest.raises(ProviderError, match="request failed"):
        await _provider().async_fetch(session, "101")


async def test_async_fetch_error_does_not_leak_api_key() -> None:
    """The key is a ?klic= query param; a ClientResponseError str embeds the
    request URL. The raised ProviderError must NOT carry the key."""
    from aiohttp import ClientResponseError
    from yarl import URL

    leaky = ClientResponseError(
        request_info=MagicMock(
            real_url=URL(
                f"https://www.mbenzin.cz/Mapa-cen/data?fuel=n95&ccs=0&klic={_KEY}"
            )
        ),
        history=(),
        status=500,
        message="Server Error",
    )
    session = MagicMock()
    session.get = MagicMock(side_effect=leaky)
    with pytest.raises(ProviderError) as excinfo:
        await _provider().async_fetch(session, "101")
    assert _KEY not in str(excinfo.value)
    assert _KEY not in repr(excinfo.value)


# ── async_list_stations ─────────────────────────────────────────────────────


async def test_list_stations_filters_by_radius() -> None:
    prov = _provider(latitude=50.0960, longitude=14.3920, radius_km=5.0)
    stations = await prov.async_list_stations(
        session=_make_session(), lat=50.0960, lng=14.3920, radius_km=5.0
    )
    ids = {sid for sid, _ in stations}
    assert "101" in ids  # Prague, within radius
    assert "202" not in ids  # Ostrava, ~280 km away


async def test_list_stations_without_latlng_returns_empty() -> None:
    assert await _provider().async_list_stations(session=_make_session()) == []


async def test_list_stations_graceful_on_error() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("down"))
    prov = _provider()
    out = await prov.async_list_stations(
        session=session, lat=50.0, lng=14.4, radius_km=5.0
    )
    assert out == []


# ── async_fetch_station_name ────────────────────────────────────────────────


async def test_fetch_station_name() -> None:
    name = await _provider().async_fetch_station_name(_make_session(), "101")
    assert name == "Shell Evropská, Evropská 100, Praha"


async def test_fetch_station_name_missing_returns_none() -> None:
    assert await _provider().async_fetch_station_name(_make_session(), "999") is None


async def test_fetch_station_name_none_on_error() -> None:
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("down"))
    assert await _provider().async_fetch_station_name(session, "101") is None


async def test_markers_skips_non_dict_entries() -> None:
    """Non-dict marker entries are dropped, not crashed on."""

    def _get(url, **kw):
        fuel = kw.get("params", {}).get("fuel", "n95")
        markers = ["junk", *_markers_for(fuel)]
        return _make_response(json_data={"markers": markers})

    session = MagicMock()
    session.get = MagicMock(side_effect=_get)
    data = await _provider().async_fetch(session, "101")
    assert data["unleaded"] == 37.90


# ── setup-burst rate cache ───────────────────────────────────────────────────


async def test_back_to_back_setup_calls_share_one_fetch(monkeypatch) -> None:
    """list_stations + the immediately-following name lookup must reuse one
    7-fuel fetch (not 14 requests) — mBenzin caps at ~20 pages/hour/key."""
    monkeypatch.setattr(
        "custom_components.fuelcompare_ie.providers.cz_mbenzin.time.monotonic",
        lambda: 1000.0,
    )
    session = _make_session()
    prov = _provider(latitude=50.0960, longitude=14.3920, radius_km=5.0)
    await prov.async_list_stations(
        session=session, lat=50.0960, lng=14.3920, radius_km=5.0
    )
    await prov.async_fetch_station_name(session, "101")
    # 7 fuels fetched once, reused for the second call → exactly 7 GETs.
    assert session.get.call_count == 7


async def test_cache_expires_after_ttl(monkeypatch) -> None:
    """After the TTL, a later call refetches (one poll must get fresh data)."""
    clock = {"t": 1000.0}
    monkeypatch.setattr(
        "custom_components.fuelcompare_ie.providers.cz_mbenzin.time.monotonic",
        lambda: clock["t"],
    )
    session = _make_session()
    prov = _provider()
    await prov.async_fetch(session, "101")
    assert session.get.call_count == 7
    clock["t"] += 121.0  # past the 120s TTL
    await prov.async_fetch(session, "101")
    assert session.get.call_count == 14
