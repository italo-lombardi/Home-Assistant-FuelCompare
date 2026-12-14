"""Tests for the MxCreProvider (Mexico — CRE open-data feeds)."""

from __future__ import annotations

import threading
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers import mx_cre
from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.mx_cre import (
    MxCreProvider,
    _parse_places,
    _parse_price,
    _parse_prices,
)

_PLACES_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<places>
  <place place_id="2039">
    <name>ESTACION HIPODROMO SA DE CV</name>
    <cre_id>PL/658/EXP/ES/2015</cre_id>
    <location><x>-116.9214</x><y>32.47641</y></location>
  </place>
  <place place_id="2040">
    <name>LAS MEJORES ESTACIONES</name>
    <cre_id>PL/902/EXP/ES/2015</cre_id>
    <location><x>-99.74484</x><y>20.3037</y></location>
  </place>
  <place place_id="2041">
    <name>NO COORDS STATION</name>
    <location></location>
  </place>
  <place place_id="2042">
    <name>NO LOCATION ELEMENT</name>
  </place>
  <place place_id="2043">
    <name>BAD COORDS</name>
    <location><x>abc</x><y>def</y></location>
  </place>
  <place>
    <name>NO PLACE ID - SKIPPED</name>
    <location><x>-99</x><y>20</y></location>
  </place>
</places>
"""

# place_id 2040 spans multiple <place> blocks (one per fuel) — must aggregate.
_PRICES_XML = b"""<?xml version="1.0" encoding="utf-8"?>
<places>
  <place place_id="2039">
    <gas_price type="regular">21.99</gas_price>
    <gas_price type="premium">28.99</gas_price>
    <gas_price type="diesel">26.99</gas_price>
  </place>
  <place place_id="2040">
    <gas_price type="regular">22.50</gas_price>
  </place>
  <place place_id="2040">
    <gas_price type="diesel">27.00</gas_price>
  </place>
  <place place_id="2040">
    <gas_price type="regular">99.99</gas_price>
    <gas_price type="unknownfuel">1.00</gas_price>
    <gas_price type="premium">0</gas_price>
  </place>
  <place>
    <gas_price type="regular">10.00</gas_price>
  </place>
</places>
"""

_MEXICO_CITY = (19.4326, -99.1332)


def _resp(status: int = 200, body: bytes = b"") -> AsyncMock:
    r = AsyncMock()
    r.status = status
    r.read = AsyncMock(return_value=body)
    r.raise_for_status = MagicMock()
    r.__aenter__ = AsyncMock(return_value=r)
    r.__aexit__ = AsyncMock(return_value=False)
    return r


def _session(*responses: AsyncMock) -> MagicMock:
    s = MagicMock()
    it = iter(responses)
    s.get = MagicMock(side_effect=lambda *a, **k: next(it))
    return s


def _provider(station_id: str = "2039", **kw) -> MxCreProvider:
    kw.setdefault("latitude", 20.3)
    kw.setdefault("longitude", -99.74)
    kw.setdefault("radius_km", 50.0)
    return MxCreProvider(station_id=station_id, **kw)


# ── metadata ────────────────────────────────────────────────────────────────


def test_provider_identity() -> None:
    assert MxCreProvider.COUNTRY == "MX"
    assert MxCreProvider.PROVIDER_KEY == "mx_cre"
    assert MxCreProvider.CURRENCY == "$"
    assert MxCreProvider.STATION_LOOKUP_MODE == "location_search"


def test_capabilities() -> None:
    caps = MxCreProvider.CAPABILITIES
    assert {"unleaded", "premium_unleaded", "diesel"} <= caps
    assert {"latitude", "longitude", "name", "brand"} <= caps


# ── parse helpers ─────────────────────────────────────────────────────────────


def test_parse_price_valid() -> None:
    assert _parse_price("21.99") == pytest.approx(21.99)


@pytest.mark.parametrize("raw", [None, "0", "-1", "abc", ""])
def test_parse_price_invalid_is_none(raw) -> None:
    assert _parse_price(raw) is None


def test_parse_places_extracts_name_and_coords() -> None:
    places = _parse_places(_PLACES_XML)
    assert places["2039"]["name"] == "ESTACION HIPODROMO SA DE CV"
    assert places["2039"]["latitude"] == pytest.approx(32.47641)
    assert places["2039"]["longitude"] == pytest.approx(-116.9214)  # x = lng


def test_parse_places_missing_coords_is_none() -> None:
    places = _parse_places(_PLACES_XML)
    assert places["2041"]["latitude"] is None
    assert places["2041"]["longitude"] is None


def test_parse_places_no_location_element_is_none() -> None:
    places = _parse_places(_PLACES_XML)
    assert places["2042"]["latitude"] is None
    assert places["2042"]["longitude"] is None


def test_parse_places_non_numeric_coords_is_none() -> None:
    places = _parse_places(_PLACES_XML)
    assert places["2043"]["latitude"] is None
    assert places["2043"]["longitude"] is None


def test_parse_places_skips_place_without_id() -> None:
    places = _parse_places(_PLACES_XML)
    # The <place> with no place_id attribute is dropped entirely.
    assert all("NO PLACE ID" not in (p.get("name") or "") for p in places.values())


def test_parse_prices_skips_place_without_id() -> None:
    prices = _parse_prices(_PRICES_XML)
    # Only the keyed place_ids are present; the id-less block is dropped.
    assert set(prices) == {"2039", "2040"}


def test_parse_places_bad_xml_returns_empty() -> None:
    assert _parse_places(b"<not-xml") == {}


def test_parse_prices_aggregates_across_blocks() -> None:
    prices = _parse_prices(_PRICES_XML)
    # 2040 appears in 3 blocks; first value per fuel wins, unknown/zero skipped.
    assert prices["2040"] == {
        "unleaded": pytest.approx(22.50),  # first 'regular' wins (99.99 ignored)
        "diesel": pytest.approx(27.00),
    }
    assert "premium_unleaded" not in prices["2040"]  # premium was 0 → skipped
    assert "unknownfuel" not in prices["2040"]


def test_parse_prices_bad_xml_returns_empty() -> None:
    assert _parse_prices(b"<nope") == {}


# ── async_fetch ───────────────────────────────────────────────────────────────


async def test_async_fetch_joins_place_and_prices() -> None:
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    data = await _provider("2039").async_fetch(session, "2039")
    assert data["name"] == "ESTACION HIPODROMO SA DE CV"
    assert data["unleaded"] == pytest.approx(21.99)
    assert data["premium_unleaded"] == pytest.approx(28.99)
    assert data["diesel"] == pytest.approx(26.99)
    assert data["latitude"] == pytest.approx(32.47641)


async def test_fetch_feeds_parses_off_event_loop() -> None:
    main = threading.get_ident()
    seen: list[int] = []
    real = mx_cre._parse_feeds

    def spy(*args):
        seen.append(threading.get_ident())
        return real(*args)

    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    with patch.object(mx_cre, "_parse_feeds", spy):
        data = await _provider("2039").async_fetch(session, "2039")
    assert data["diesel"] == pytest.approx(26.99)
    assert seen and seen[0] != main


async def test_async_fetch_station_without_prices_has_none() -> None:
    # 2041 is in places (no coords) but absent from prices → prices all None.
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    data = await _provider("2041").async_fetch(session, "2041")
    assert data["name"] == "NO COORDS STATION"
    assert data["unleaded"] is None
    assert data["diesel"] is None


async def test_async_fetch_unknown_place_raises() -> None:
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    with pytest.raises(ProviderError, match="9999"):
        await _provider("9999").async_fetch(session, "9999")


async def test_async_fetch_empty_places_raises() -> None:
    session = _session(_resp(body=b"<places></places>"), _resp(body=_PRICES_XML))
    with pytest.raises(ProviderError, match="no stations"):
        await _provider("2039").async_fetch(session, "2039")


async def test_async_fetch_network_error_propagates() -> None:
    bad = _resp()
    bad.raise_for_status = MagicMock(side_effect=ClientError("boom"))
    session = _session(bad)
    with pytest.raises(ClientError):
        await _provider("2039").async_fetch(session, "2039")


# ── async_fetch_station_name ──────────────────────────────────────────────────


async def test_station_name_returns_name() -> None:
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    name = await _provider("2039").async_fetch_station_name(session, "2039")
    assert name == "ESTACION HIPODROMO SA DE CV"


async def test_station_name_on_error_returns_none() -> None:
    bad = _resp()
    bad.raise_for_status = MagicMock(side_effect=ClientError("boom"))
    session = _session(bad)
    assert await _provider("2039").async_fetch_station_name(session, "2039") is None


async def test_station_name_unknown_returns_none() -> None:
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    assert await _provider("9999").async_fetch_station_name(session, "9999") is None


# ── async_list_stations ───────────────────────────────────────────────────────


async def test_list_stations_filters_by_radius() -> None:
    # Centre near 2040 (20.30,-99.74); 2039 is in Baja (far) → excluded.
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    provider = _provider(latitude=20.3037, longitude=-99.74484, radius_km=10.0)
    result = await provider.async_list_stations(session)
    ids = [pid for pid, _ in result]
    assert "2040" in ids
    assert "2039" not in ids  # ~2000 km away


async def test_list_stations_label_contains_name_and_id() -> None:
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    provider = _provider(latitude=20.3037, longitude=-99.74484, radius_km=10.0)
    result = await provider.async_list_stations(session)
    _, label = next((p, lbl) for p, lbl in result if p == "2040")
    assert "LAS MEJORES" in label
    assert "#2040" in label


async def test_list_stations_no_coords_returns_empty() -> None:
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    provider = MxCreProvider(station_id="2039", latitude=None, longitude=None)
    assert await provider.async_list_stations(session) == []


async def test_list_stations_fetch_error_returns_empty() -> None:
    bad = _resp()
    bad.raise_for_status = MagicMock(side_effect=ClientError("boom"))
    session = _session(bad)
    provider = _provider(latitude=20.3, longitude=-99.7, radius_km=10.0)
    assert await provider.async_list_stations(session) == []


async def test_list_stations_kwargs_override_constructor() -> None:
    session = _session(_resp(body=_PLACES_XML), _resp(body=_PRICES_XML))
    provider = MxCreProvider(station_id="2039", latitude=None, longitude=None)
    result = await provider.async_list_stations(
        session, lat=20.3037, lng=-99.74484, radius_km=10.0
    )
    assert any(pid == "2040" for pid, _ in result)
