"""Tests for the RoMonitorulPreturilorProvider (Romania — Monitorul Prețurilor)."""

from __future__ import annotations

import ssl
from unittest.mock import AsyncMock, MagicMock

import pytest
from aiohttp import ClientError

from custom_components.fuelcompare_ie.providers.base import ProviderError
from custom_components.fuelcompare_ie.providers.ro_monitorulpreturilor import (
    _SSL_CONTEXT,
    RoMonitorulPreturilorProvider,
    _parse_float,
    _parse_items,
    _parse_price,
    _parse_uats,
    _split_station_id,
)

_NS = 'xmlns="http://schemas.datacontract.org/2004/07/pmonsvc.Models.Protos"'

_UAT_XML = f"""<?xml version="1.0"?>
<UATs {_NS}>
  <Items>
    <UAT><Id>179132</Id><Name>Municipiul Bucuresti, Bucuresti</Name></UAT>
    <UAT><Id>175957</Id><Name>Sector 1</Name></UAT>
    <UAT><Name>NO ID - SKIPPED</Name></UAT>
  </Items>
</UATs>""".encode()

_UAT_XML_EMPTY = f"<UATs {_NS}><Items/></UATs>".encode()
_UAT_XML_NO_ITEMS = f"<UATs {_NS}></UATs>".encode()

# One fuel category's items response: 2 stations, one priced, one without a
# price row, plus a malformed station (no Id) that must be skipped.
_ITEMS_11 = f"""<?xml version="1.0"?>
<GasItems {_NS}>
  <Stations>
    <GasStation>
      <Id>041B11</Id><Name>Vulcan Judetu</Name>
      <Network><Name>Rompetrol</Name></Network>
      <Addr><Addrstring>Sos. Mihai Bravu 396</Addrstring>
        <Location><Lat>44.4215</Lat><Lon>26.1366</Lon></Location></Addr>
      <Updatedate>07/12/2026 15:44 </Updatedate>
    </GasStation>
    <GasStation>
      <Id>R1008</Id><Name>Petrom Centru</Name>
      <Network><Name>PETROM</Name></Network>
      <Addr><Addrstring>Bd. Unirii 1</Addrstring>
        <Location><Lat>abc</Lat><Lon>bad</Lon></Location></Addr>
    </GasStation>
    <GasStation><Name>NO ID - SKIPPED</Name></GasStation>
  </Stations>
  <Products>
    <GasProduct><Catprod><Id>11</Id></Catprod><Price>8.92</Price>
      <Stationid>041B11</Stationid></GasProduct>
    <GasProduct><Catprod><Id>11</Id></Catprod><Price>0</Price>
      <Stationid>R1008</Stationid></GasProduct>
    <GasProduct><Catprod><Id>11</Id></Catprod><Price>9.10</Price>
      <Stationid>041B11</Stationid></GasProduct>
    <GasProduct><Catprod><Id>11</Id></Catprod><Price>7.00</Price></GasProduct>
  </Products>
</GasItems>""".encode()

# Diesel category: adds a diesel price for 041B11.
_ITEMS_21 = f"""<?xml version="1.0"?>
<GasItems {_NS}>
  <Stations>
    <GasStation><Id>041B11</Id><Name>Vulcan Judetu</Name>
      <Network><Name>Rompetrol</Name></Network>
      <Addr><Addrstring>Sos. Mihai Bravu 396</Addrstring>
        <Location><Lat>44.4215</Lat><Lon>26.1366</Lon></Location></Addr></GasStation>
  </Stations>
  <Products>
    <GasProduct><Catprod><Id>21</Id></Catprod><Price>9.50</Price>
      <Stationid>041B11</Stationid></GasProduct>
  </Products>
</GasItems>""".encode()

_ITEMS_EMPTY = f"<GasItems {_NS}><Stations/><Products/></GasItems>".encode()


def _session(get_bodies: list[bytes]) -> MagicMock:
    """A session whose consecutive GETs return the given bodies in order."""
    session = MagicMock()
    responses = []
    for body in get_bodies:
        resp = MagicMock()
        resp.raise_for_status = MagicMock()
        resp.read = AsyncMock(return_value=body)
        cm = MagicMock()
        cm.__aenter__ = AsyncMock(return_value=resp)
        cm.__aexit__ = AsyncMock(return_value=False)
        responses.append(cm)
    session.get = MagicMock(side_effect=responses)
    return session


# All 5 fuel GETs for one UAT, in _PRODUCT_KEYS order
# (11 unleaded, 12 premium_unleaded, 21 diesel, 22 premium_diesel, 31 lpg):
# GET 0 carries stations + the unleaded price; GET 2 (diesel) adds a price for
# 041B11; the rest are empty. The merge labels each GET's price by its POSITION
# in _PRODUCT_KEYS (live endpoint returns only the requested product per call).
def _uat_fetch_bodies() -> list[bytes]:
    return [_ITEMS_11, _ITEMS_EMPTY, _ITEMS_21, _ITEMS_EMPTY, _ITEMS_EMPTY]


# ── pure parsers ───────────────────────────────────────────────────────────


def test_parse_uats_items_wrapper() -> None:
    uats = _parse_uats(_UAT_XML)
    assert uats == [
        ("179132", "Municipiul Bucuresti, Bucuresti"),
        ("175957", "Sector 1"),
    ]


def test_parse_uats_empty_and_no_items_and_bad() -> None:
    assert _parse_uats(_UAT_XML_EMPTY) == []
    assert _parse_uats(_UAT_XML_NO_ITEMS) == []
    assert _parse_uats(b"not xml <<<") == []


def test_parse_items_stations_and_prices() -> None:
    stations, prices = _parse_items(_ITEMS_11)
    assert set(stations) == {"041B11", "R1008"}
    assert stations["041B11"]["brand"] == "Rompetrol"
    assert stations["041B11"]["latitude"] == 44.4215
    assert stations["R1008"]["latitude"] is None  # bad coords → None
    # 041B11 first price kept (8.92), zero-price R1008 skipped, no-stationid skipped
    assert prices == {"041B11": 8.92}


def test_parse_items_bad_xml() -> None:
    assert _parse_items(b"<<< bad") == ({}, {})


def test_parse_price_and_float_guards() -> None:
    assert _parse_price(None) is None
    assert _parse_price("0") is None
    assert _parse_price("-1") is None
    assert _parse_price("x") is None
    assert _parse_price("8.925") == 8.925
    assert _parse_float(None) is None
    assert _parse_float("x") is None
    assert _parse_float("1.5") == 1.5


def test_split_station_id() -> None:
    assert _split_station_id("179132:041B11") == ("179132", "041B11")
    assert _split_station_id("041B11") == (None, "041B11")
    assert _split_station_id(":041B11") == (None, "041B11")


async def test_get_rejects_off_host_url_ssrf() -> None:
    # Defensive host pin: _get refuses a URL whose host isn't the monitorul
    # host, so a future caller passing a feed-derived URL can't be steered
    # off-host. The session is never hit.
    p = RoMonitorulPreturilorProvider("")
    session = MagicMock()
    session.get = MagicMock()
    with pytest.raises(ProviderError, match="unexpected host"):
        await p._get(session, "https://evil.example/pmonsvc/Gas/GetUATByName")
    session.get.assert_not_called()


# ── async_fetch ──────────────────────────────────────────────────────────────


async def test_async_fetch_merges_fuels_across_gets() -> None:
    p = RoMonitorulPreturilorProvider("179132:041B11")
    session = _session(_uat_fetch_bodies())
    data = await p.async_fetch(session, "179132:041B11")
    assert data["name"] == "Vulcan Judetu"
    assert data["brand"] == "Rompetrol"
    assert data["latitude"] == 44.4215
    assert data["unleaded"] == 8.92
    assert data["diesel"] == 9.50
    assert data["premium_unleaded"] is None
    assert data["source_station_id"] == "041B11"
    assert session.get.call_count == 5  # one GET per fuel
    # Every request must carry the context that pins the missing Sectigo
    # intermediate, with verification still required.
    for call in session.get.call_args_list:
        assert call.kwargs["ssl"] is _SSL_CONTEXT
    assert _SSL_CONTEXT.verify_mode == ssl.CERT_REQUIRED


async def test_async_fetch_missing_uat_prefix() -> None:
    p = RoMonitorulPreturilorProvider("041B11")
    with pytest.raises(ProviderError, match="missing its locality"):
        await p.async_fetch(MagicMock(), "041B11")


async def test_async_fetch_station_not_in_uat() -> None:
    p = RoMonitorulPreturilorProvider("179132:NOPE")
    session = _session(_uat_fetch_bodies())
    with pytest.raises(ProviderError, match="not found"):
        await p.async_fetch(session, "179132:NOPE")


async def test_fetch_uat_empty_raises() -> None:
    p = RoMonitorulPreturilorProvider("179132:x")
    session = _session([_ITEMS_EMPTY] * 5)
    with pytest.raises(ProviderError, match="no stations"):
        await p.async_fetch(session, "179132:x")


# ── async_fetch_station_name ─────────────────────────────────────────────────


async def test_station_name_success() -> None:
    p = RoMonitorulPreturilorProvider("179132:041B11")
    session = _session(_uat_fetch_bodies())
    assert await p.async_fetch_station_name(session, "179132:041B11") == "Vulcan Judetu"


async def test_station_name_no_prefix_returns_none() -> None:
    p = RoMonitorulPreturilorProvider("041B11")
    assert await p.async_fetch_station_name(MagicMock(), "041B11") is None


async def test_station_name_absent_station_returns_none() -> None:
    # Valid prefix, UAT fetches, but the station id is not in it → falls
    # through to None (covers the `if meta` false arm).
    p = RoMonitorulPreturilorProvider("179132:GHOST")
    session = _session(_uat_fetch_bodies())
    assert await p.async_fetch_station_name(session, "179132:GHOST") is None


async def test_text_handles_missing_intermediate_element() -> None:
    # A station with no <Addr> element → _text(…, "Addr", "Location", "Lat")
    # hits the mid-path None return. Coords come back None, metadata intact.
    items_no_addr = (
        f"<GasItems {_NS}><Stations>"
        "<GasStation><Id>N1</Id><Name>No Addr</Name>"
        "<Network><Name>Brand</Name></Network></GasStation>"
        "</Stations><Products/></GasItems>"
    ).encode()
    p = RoMonitorulPreturilorProvider("179132:N1")
    session = _session(
        [items_no_addr, _ITEMS_EMPTY, _ITEMS_EMPTY, _ITEMS_EMPTY, _ITEMS_EMPTY]
    )
    data = await p.async_fetch(session, "179132:N1")
    assert data["name"] == "No Addr"
    assert data["latitude"] is None
    assert data["address"] is None


async def test_station_name_swallows_errors() -> None:
    p = RoMonitorulPreturilorProvider("179132:041B11")
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("boom"))
    assert await p.async_fetch_station_name(session, "179132:041B11") is None


# ── async_list_stations ──────────────────────────────────────────────────────


async def test_list_stations_resolves_locality_and_lists() -> None:
    p = RoMonitorulPreturilorProvider("")
    # 1 GET for GetUATByName, then 5 GETs for the one resolved UAT's fuels.
    session = _session(
        [
            _UAT_XML_EMPTY.replace(
                b"<Items/>",
                b"<Items><UAT><Id>179132</Id><Name>Bucuresti</Name></UAT></Items>",
            )
        ]
        + _uat_fetch_bodies()
    )
    result = await p.async_list_stations(session, county="Bucuresti")
    uids = [uid for uid, _ in result]
    assert "179132:041B11" in uids
    assert all(":" in uid for uid in uids)


async def test_list_stations_blank_locality() -> None:
    p = RoMonitorulPreturilorProvider("")
    assert await p.async_list_stations(MagicMock(), county="") == []
    assert await p.async_list_stations(MagicMock()) == []


async def test_list_stations_no_uats() -> None:
    p = RoMonitorulPreturilorProvider("")
    session = _session([_UAT_XML_EMPTY])
    assert await p.async_list_stations(session, county="Nowhere") == []


async def test_list_stations_resolve_raises_returns_empty() -> None:
    p = RoMonitorulPreturilorProvider("")
    session = MagicMock()
    session.get = MagicMock(side_effect=ClientError("boom"))
    assert await p.async_list_stations(session, county="Bucuresti") == []


async def test_list_stations_uat_fetch_raises_skips() -> None:
    p = RoMonitorulPreturilorProvider("")
    # Resolve returns one UAT, but its station fetch errors → skipped → [].
    uat_body = _UAT_XML_EMPTY.replace(
        b"<Items/>", b"<Items><UAT><Id>179132</Id><Name>B</Name></UAT></Items>"
    )
    session = MagicMock()
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.read = AsyncMock(return_value=uat_body)
    ok = MagicMock()
    ok.__aenter__ = AsyncMock(return_value=resp)
    ok.__aexit__ = AsyncMock(return_value=False)
    session.get = MagicMock(side_effect=[ok, ClientError("boom")])
    assert await p.async_list_stations(session, county="Bucuresti") == []


async def test_list_stations_dedups_station_across_uats() -> None:
    # GetUATByName resolves the SAME UAT id twice (a quirk of the substring
    # search); the second pass re-lists the same uids, so each hits the dedup
    # `continue`. 1 resolve GET + 5 fuel GETs per UAT × 2 = 11 GETs.
    dup_uats = (
        f"<UATs {_NS}><Items>"
        "<UAT><Id>179132</Id><Name>A</Name></UAT>"
        "<UAT><Id>179132</Id><Name>A dup</Name></UAT>"
        "</Items></UATs>"
    ).encode()
    p = RoMonitorulPreturilorProvider("")
    session = _session([dup_uats] + _uat_fetch_bodies() + _uat_fetch_bodies())
    result = await p.async_list_stations(session, county="Bucuresti")
    uids = [uid for uid, _ in result]
    # 041B11 under 179132 is listed exactly once despite the duplicate UAT.
    assert uids.count("179132:041B11") == 1
